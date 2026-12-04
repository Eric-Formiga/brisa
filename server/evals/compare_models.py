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
import math
import re
import time
from dataclasses import dataclass
from statistics import mean
from typing import Literal
from uuid import uuid4

from langgraph.graph.state import CompiledStateGraph

from app.agent.graph import build_agent_graph
from app.agent.model import create_chat_model
from app.agent.run_agent import run_agent
from app.config import Settings, export_env_file
from app.memory.store import InMemoryMemoryStore
from app.contract import RunCompleted, RunFailed, RunUsage, TextDelta, ToolStarted
from app.tools.weather import create_weather_tool, simulate_weather

# (modelo, esforço de raciocínio). Os preços vêm de app/agent/pricing.py, a mesma
# tabela que calcula o custo mostrado na interface.
CONFIGS = [
    ("gpt-6-luna", "none"),
    ("gpt-6-luna", "low"),
    ("gpt-6.1-terra", "low"),
]

# O resumo diz quantas perguntas cabem neste valor: mais fácil de comparar que frações de centavo.
BUDGET_USD = 5


@dataclass(frozen=True)
class Case:
    name: str
    question: str
    cities: tuple[str, ...]  # cidades que devem ser consultadas (vazio = não chamar ferramenta)
    # Que dado da ferramenta a resposta precisa usar: a temperatura, ou a condição
    # (quem pergunta de guarda-chuva quer saber se chove, não quantos graus faz).
    uses: Literal["temperature", "condition"] = "temperature"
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


@dataclass(frozen=True)
class Run:
    """O que uma pergunta produziu no stream, ainda sem julgamento."""

    answer: str
    cities_called: tuple[str, ...]  # na ordem em que a ferramenta foi chamada
    first_signal_s: float  # 1º texto ou início de ferramenta; sem nenhum dos dois, o tempo total
    total_s: float
    usage: RunUsage  # o mesmo consumo que a interface mostra
    failure: str | None  # mensagem do run.failed, se a execução falhou


# Uma tentativa: a execução e os problemas encontrados nela (lista vazia = acerto).
Attempt = tuple[Run, list[str]]


async def run_question(graph: CompiledStateGraph, question: str) -> Run:
    answer = ""
    cities_called: list[str] = []
    first_signal: float | None = None
    usage: RunUsage | None = None
    failure: str | None = None
    start = time.monotonic()

    async for event in run_agent(graph, str(uuid4()), question):
        if isinstance(event, (TextDelta, ToolStarted)) and first_signal is None:
            first_signal = time.monotonic() - start
        if isinstance(event, ToolStarted):
            cities_called.append(str(event.data.input.get("city", "")))
        elif isinstance(event, TextDelta):
            answer += event.data.text
        elif isinstance(event, (RunCompleted, RunFailed)):
            usage = event.data.usage
            if isinstance(event, RunFailed):
                failure = event.data.message
    total = time.monotonic() - start

    assert usage is not None, "run_agent sempre termina com um evento terminal com usage"
    return Run(
        answer=answer,
        cities_called=tuple(cities_called),
        first_signal_s=first_signal or total,
        total_s=total,
        usage=usage,
        failure=failure,
    )


def _normalize_city(name: str) -> str:
    # Espaços e caixa não distinguem cidades, como em simulate_weather.
    return " ".join(name.split()).casefold()


def find_problems(case: Case, run: Run) -> list[str]:
    problems: list[str] = []
    if run.failure is not None:
        problems.append(f"run.failed: {run.failure}")

    # 1) Chamou a ferramenta para as cidades certas (e só para elas)?
    if sorted(map(_normalize_city, run.cities_called)) != sorted(map(_normalize_city, case.cities)):
        problems.append(f"ferramenta: esperado {list(case.cities)}, chamou {list(run.cities_called)}")

    # 2) A resposta usa os dados que a ferramenta retornou?
    for city in case.cities:
        report = simulate_weather(city)
        if case.uses == "condition":
            if not re.search(CONDITION_WORDS[report.condition], run.answer, re.IGNORECASE):
                problems.append(f"resposta não menciona a condição '{report.condition_label}' de {city}")
        elif not re.search(rf"\b{round(report.temperature_c)}\b", run.answer):
            problems.append(f"resposta não cita {round(report.temperature_c)} °C de {city}")
    for snippet in case.must_contain:
        if snippet not in run.answer:
            problems.append(f"resposta não contém {snippet!r}")

    # 3) Texto simples, sem Markdown (pedido no prompt de sistema).
    if re.search(r"\*\*|^#{1,6} |^\s*[-*] ", run.answer, re.MULTILINE):
        problems.append("resposta usa Markdown")
    if not run.answer.strip():
        problems.append("sem texto de resposta")
    return problems


def _known_costs(runs: list[Run]) -> list[float]:
    # Custo None é preço desconhecido, não grátis: tratá-lo como 0 baratearia a média.
    costs = [run.usage.cost_usd for run in runs]
    return [cost for cost in costs if cost is not None]


def _usd(value: float | None, decimals: int) -> str:
    return "?" if value is None else f"{value:.{decimals}f}"


def print_attempt(label: str, case: Case, repeat: int, run: Run, problems: list[str]) -> None:
    status = "FALHOU" if problems else "ok "
    detail = ("  ← " + "; ".join(problems)) if problems else ""
    print(
        f"[{label:22}] {case.name:16} #{repeat} {status} "
        f"1º sinal {run.first_signal_s:4.1f}s  total {run.total_s:4.1f}s  "
        f"US$ {_usd(run.usage.cost_usd, 5)}{detail}",
        flush=True,
    )


def _summary_row(label: str, attempts: list[Attempt]) -> list[str]:
    runs = [run for run, _ in attempts]
    passed = sum(not problems for _, problems in attempts)
    output_tokens = mean(run.usage.output_tokens for run in runs)
    reasoning_tokens = mean(run.usage.reasoning_tokens for run in runs)

    known = _known_costs(runs)
    per_question = mean(known) if known else None
    partial = "*" if 0 < len(known) < len(runs) else " "  # o espaço mantém as casas decimais alinhadas
    return [
        label,
        f"{passed}/{len(runs)}",
        f"{mean(run.first_signal_s for run in runs):.1f}s",
        f"{mean(run.total_s for run in runs):.1f}s",
        f"{mean(run.usage.input_tokens for run in runs):.0f}",
        f"{output_tokens:.0f} ({reasoning_tokens:.0f})",
        _usd(per_question, 5) + partial,
        _questions_per_budget(per_question),
    ]


def _questions_per_budget(per_question: float | None) -> str:
    if per_question is None:
        return "?"
    count = BUDGET_USD / per_question if per_question else math.inf  # custo 0: nenhuma chamada ao modelo
    return f"{count:,.0f}"


def _print_table(header: list[str], rows: list[list[str]]) -> None:
    # Cada coluna fica da largura do seu maior valor; só a primeira (texto) alinha à esquerda.
    widths = [max(len(row[i]) for row in [header, *rows]) for i in range(len(header))]

    def line(cells: list[str]) -> str:
        first, *rest = cells
        return "  ".join([first.ljust(widths[0]), *(c.rjust(w) for c, w in zip(rest, widths[1:]))])

    print(line(header))
    print("-" * len(line(header)))
    for row in rows:
        print(line(row))


def print_summary(results: dict[str, list[Attempt]]) -> None:
    print("\nResumo (médias por pergunta; tempo SEM os 5 s simulados da ferramenta)\n")
    header = [
        "configuração",
        "acertos",
        "1º sinal",
        "total",
        "tok entrada",
        "tok saída (rac.)",
        "US$/pergunta",
        f"perg. c/ US${BUDGET_USD}",
    ]
    _print_table(header, [_summary_row(label, attempts) for label, attempts in results.items()])

    runs = [run for attempts in results.values() for run, _ in attempts]
    known = _known_costs(runs)
    print(f"\nCusto total desta avaliação: US$ {_usd(sum(known) if known else None, 4)}")
    if len(known) < len(runs):
        unknown = len(runs) - len(known)
        print(f"Aviso: {unknown} de {len(runs)} perguntas sem preço conhecido ficaram fora do custo.")
        print("  ? = nenhum preço conhecido; * = média só das perguntas com preço (app/agent/pricing.py)")


async def main(repeats: int) -> None:
    export_env_file()  # o tracing do LangSmith, se ligado no .env, lê o ambiente do processo
    settings = Settings()
    tools = [create_weather_tool(delay_seconds=0)]
    results: dict[str, list[Attempt]] = {}

    for model_name, effort in CONFIGS:
        label = f"{model_name} / {effort}"
        overrides = {"openai_model": model_name, "openai_reasoning_effort": effort}
        graph = build_agent_graph(
            create_chat_model(settings.model_copy(update=overrides)), tools, memory=InMemoryMemoryStore()
        )
        attempts: list[Attempt] = []
        results[label] = attempts
        for case in CASES:
            for repeat in range(1, repeats + 1):
                run = await run_question(graph, case.question)
                problems = find_problems(case, run)
                attempts.append((run, problems))
                print_attempt(label, case, repeat, run, problems)

    print_summary(results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repeats", type=int, default=2, help="repetições por caso (padrão: 2)")
    asyncio.run(main(parser.parse_args().repeats))
