"""Compara modelos/configurações no fluxo REAL do app (run_agent + grafo + ferramenta).

Uso, na pasta server/:
    .venv/bin/python -m evals.compare_models            # 2 repetições por caso
    .venv/bin/python -m evals.compare_models --repeats 3

Usa a chave do .env e CUSTA DINHEIRO (centavos): casos × repetições × configurações,
cada caso com 1–2 chamadas ao modelo. A ferramenta roda sem a latência de 5 s.

Para cada configuração mede: acertos, tempo até o primeiro sinal visível
(texto ou início de ferramenta), tempo total, tokens e custo por pergunta.
"""

import argparse
import asyncio
import re
import time
from dataclasses import dataclass, field

from app.agent.graph import build_agent_graph
from app.agent.model import create_chat_model
from app.agent.run_agent import run_agent
from app.config import Settings
from app.events.contract import ChatMessage, RunCompleted, RunFailed, RunUsage, TextDelta, ToolStarted
from app.tools.weather import create_weather_tool, simulate_weather

# (modelo, esforço de raciocínio). Os preços vêm de app/agent/pricing.py, a mesma
# tabela que calcula o custo mostrado na interface.
CONFIGS = [
    ("gpt-6-luna", "none"),
    ("gpt-6-luna", "low"),
    ("gpt-6.1-terra", "low"),
]


@dataclass(frozen=True)
class Case:
    name: str
    question: str
    cities: tuple[str, ...]  # cidades que DEVEM ser consultadas (vazio = não chamar ferramenta)
    # Que dado da ferramenta a resposta precisa usar: a temperatura, ou a condição
    # (quem pergunta de guarda-chuva quer saber se chove, não quantos graus faz).
    uses: str = "temperature"
    must_contain: tuple[str, ...] = ()  # trechos obrigatórios na resposta


CASES = [
    Case("clima direto", "Como está o tempo em Recife?", ("Recife",)),
    Case("clima implícito", "Preciso levar guarda-chuva em Salvador hoje?", ("Salvador",), uses="condition"),
    Case("duas cidades", "Compare o clima de São Paulo e Curitiba agora.", ("São Paulo", "Curitiba")),
    Case("sem ferramenta", "Quanto é 12 vezes 7?", (), must_contain=("84",)),
]

# Radicais que indicam que a resposta mencionou a condição retornada.
CONDITION_WORDS = {
    "sunny": r"sol|ensolarad",
    "partly_cloudy": r"nublad|nuvens",
    "cloudy": r"nublad|nuvens",
    "rain": r"chuv|chov",
    "storm": r"tempestade|chuv|chov",
}


@dataclass
class Result:
    passed: bool
    problems: list[str]
    first_signal_s: float
    total_s: float
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    reasoning_tokens: int
    cost_usd: float


@dataclass
class Summary:
    results: list[Result] = field(default_factory=list)

    def avg(self, attr: str) -> float:
        return sum(getattr(r, attr) for r in self.results) / len(self.results)


async def run_case(graph, case: Case) -> Result:
    problems: list[str] = []
    called: list[str] = []
    answer = ""
    first_signal = None
    usage: RunUsage | None = None
    start = time.monotonic()

    async for event in run_agent(graph, [ChatMessage(role="user", content=case.question)]):
        if isinstance(event, (TextDelta, ToolStarted)) and first_signal is None:
            first_signal = time.monotonic() - start
        if isinstance(event, ToolStarted):
            called.append(str(event.data.input.get("city", "")))
        elif isinstance(event, TextDelta):
            answer += event.data.text
        elif isinstance(event, (RunCompleted, RunFailed)):
            usage = event.data.usage  # o mesmo consumo que a interface mostra
            if isinstance(event, RunFailed):
                problems.append(f"run.failed: {event.data.message}")
    total = time.monotonic() - start

    # 1) Chamou a ferramenta para as cidades certas (e só para elas)?
    norm = lambda s: " ".join(s.split()).casefold()  # noqa: E731
    if sorted(map(norm, called)) != sorted(map(norm, case.cities)):
        problems.append(f"ferramenta: esperado {list(case.cities)}, chamou {called}")

    # 2) A resposta usa os dados que a ferramenta retornou?
    for city in case.cities:
        report = simulate_weather(city)
        if case.uses == "condition":
            if not re.search(CONDITION_WORDS[report.condition], answer, re.IGNORECASE):
                problems.append(f"resposta não menciona a condição '{report.condition_label}' de {city}")
        elif not re.search(rf"\b{round(report.temperature_c)}\b", answer):
            problems.append(f"resposta não cita {round(report.temperature_c)} °C de {city}")
    for snippet in case.must_contain:
        if snippet not in answer:
            problems.append(f"resposta não contém {snippet!r}")

    # 3) Texto simples, sem Markdown (pedido no prompt de sistema).
    if re.search(r"\*\*|^#{1,6} |^\s*[-*] ", answer, re.MULTILINE):
        problems.append("resposta usa Markdown")
    if not answer.strip():
        problems.append("sem texto de resposta")

    assert usage is not None, "run_agent sempre termina com um evento terminal com usage"
    return Result(
        passed=not problems,
        problems=problems,
        first_signal_s=first_signal or total,
        total_s=total,
        input_tokens=usage.input_tokens,
        cached_tokens=usage.cached_input_tokens,
        output_tokens=usage.output_tokens,
        reasoning_tokens=usage.reasoning_tokens,
        cost_usd=usage.cost_usd or 0.0,
    )


async def main(repeats: int) -> None:
    settings = Settings()
    tools = [create_weather_tool(delay_seconds=0)]
    summaries: dict[tuple[str, str], Summary] = {}

    for model_name, effort in CONFIGS:
        label = f"{model_name} / {effort}"
        model = create_chat_model(
            settings.model_copy(update={"openai_model": model_name, "openai_reasoning_effort": effort})
        )
        graph = build_agent_graph(model, tools)
        summary = summaries.setdefault((model_name, effort), Summary())
        for case in CASES:
            for attempt in range(1, repeats + 1):
                result = await run_case(graph, case)
                summary.results.append(result)
                status = "ok " if result.passed else "FALHOU"
                detail = "" if result.passed else "  ← " + "; ".join(result.problems)
                print(
                    f"[{label:22}] {case.name:16} #{attempt} {status} "
                    f"1º sinal {result.first_signal_s:4.1f}s  total {result.total_s:4.1f}s  "
                    f"US$ {result.cost_usd:.5f}{detail}",
                    flush=True,
                )

    print("\nResumo (médias por pergunta; tempo SEM os 5 s simulados da ferramenta)\n")
    header = f"{'configuração':24} {'acertos':>8} {'1º sinal':>9} {'total':>7} {'tok entrada':>12} {'tok saída (raciocínio)':>23} {'US$/pergunta':>13} {'perguntas c/ US$5':>18}"
    print(header)
    print("-" * len(header))
    for (model_name, effort), s in summaries.items():
        ok = sum(r.passed for r in s.results)
        per_question = s.avg("cost_usd")
        # Montado à parte: aninhar esta f-string na de baixo reusando as aspas
        # externas só é válido a partir do Python 3.12 (PEP 701).
        output_tokens = f"{s.avg('output_tokens'):.0f} ({s.avg('reasoning_tokens'):.0f})"
        print(
            f"{model_name + ' / ' + effort:24} {f'{ok}/{len(s.results)}':>8} {s.avg('first_signal_s'):8.1f}s "
            f"{s.avg('total_s'):6.1f}s {s.avg('input_tokens'):12.0f} "
            f"{output_tokens:>23} "
            f"{per_question:13.5f} {5 / per_question if per_question else float('inf'):18,.0f}"
        )
    total_cost = sum(r.cost_usd for s in summaries.values() for r in s.results)
    print(f"\nCusto total desta avaliação: US$ {total_cost:.4f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repeats", type=int, default=2, help="repetições por caso (padrão: 2)")
    asyncio.run(main(parser.parse_args().repeats))
