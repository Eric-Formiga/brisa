"""Preço por 1M de tokens (US$) dos modelos que usamos ou avaliamos.

Fonte: https://developers.openai.com/api/docs/pricing — consultado em 2026-11-28.
Preços mudam: confira a página ao trocar de modelo. Modelo fora da tabela →
custo desconhecido (None), em vez de um número errado.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Price:
    input: float
    cached_input: float
    output: float


PRICES: dict[str, Price] = {
    "gpt-6-luna": Price(input=0.10, cached_input=0.01, output=0.50),
    "gpt-6.1-terra": Price(input=1.00, cached_input=0.05, output=5.00),
    "gpt-6.2-sol": Price(input=2.00, cached_input=0.10, output=10.00),
    "gpt-5.4-mini": Price(input=0.75, cached_input=0.075, output=4.50),
    "gpt-5.5": Price(input=5.00, cached_input=0.50, output=30.00),
}

# Snapshots datados (ex.: "gpt-6-luna-2026-05-18") custam o mesmo que o modelo base.
_SNAPSHOT_SUFFIX = re.compile(r"-\d{4}-\d{2}-\d{2}$")


def price_for(model: str) -> Price | None:
    return PRICES.get(model) or PRICES.get(_SNAPSHOT_SUFFIX.sub("", model))


def cost_usd(model: str, *, input_tokens: int, cached_input_tokens: int, output_tokens: int) -> float | None:
    price = price_for(model)
    if price is None:
        return None
    uncached = input_tokens - cached_input_tokens
    return (
        uncached * price.input + cached_input_tokens * price.cached_input + output_tokens * price.output
    ) / 1_000_000
