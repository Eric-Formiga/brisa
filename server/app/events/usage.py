"""Soma o consumo de tokens de uma resposta (não da sessão) a partir dos eventos on_chat_model_end.

Separado de map_event porque não é tradução evento-a-evento: é um agregado de
todas as chamadas ao modelo da resposta (com ferramenta são 2: decidir e responder).
"""

from collections import defaultdict
from dataclasses import dataclass

from langchain_core.runnables.schema import StreamEvent

from app.agent.pricing import cost_usd
from app.contract import RunUsage


@dataclass
class _Tokens:
    calls: int = 0
    input: int = 0
    cached_input: int = 0
    output: int = 0
    reasoning: int = 0


class UsageTally:
    def __init__(self) -> None:
        self._by_model: dict[str, _Tokens] = defaultdict(_Tokens)

    def observe(self, event: StreamEvent) -> None:
        if event["event"] != "on_chat_model_end":
            return
        usage = getattr(event["data"].get("output"), "usage_metadata", None) or {}
        model = (event.get("metadata") or {}).get("ls_model_name") or "desconhecido"
        tokens = self._by_model[model]
        tokens.calls += 1
        tokens.input += usage.get("input_tokens", 0)
        tokens.cached_input += (usage.get("input_token_details") or {}).get("cache_read", 0)
        tokens.output += usage.get("output_tokens", 0)
        tokens.reasoning += (usage.get("output_token_details") or {}).get("reasoning", 0)

    def summary(self) -> RunUsage:
        total = _Tokens()
        costs: list[float | None] = []
        for model, tokens in self._by_model.items():
            total.calls += tokens.calls
            total.input += tokens.input
            total.cached_input += tokens.cached_input
            total.output += tokens.output
            total.reasoning += tokens.reasoning
            costs.append(
                cost_usd(
                    model,
                    input_tokens=tokens.input,
                    cached_input_tokens=tokens.cached_input,
                    output_tokens=tokens.output,
                )
            )
        # Se o preço de algum modelo não é conhecido, o custo total também não é.
        cost = None if None in costs else round(sum(c for c in costs if c is not None), 8)
        return RunUsage(
            model=", ".join(sorted(self._by_model)) or None,
            model_calls=total.calls,
            input_tokens=total.input,
            cached_input_tokens=total.cached_input,
            output_tokens=total.output,
            reasoning_tokens=total.reasoning,
            cost_usd=cost,
        )
