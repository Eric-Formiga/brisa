"""Consumo de tokens e custo por resposta."""

import pytest
from helpers import collect, graph_with, stream_event
from langchain_core.messages import AIMessage
from scripted_model import ScriptedChatModel, tool_call, usage_metadata

from app.agent.pricing import cost_usd, price_for
from app.agent.run_agent import run_agent
from app.contract import ChatMessage, RunCompleted
from app.events.usage import UsageTally


def test_sums_every_model_call_of_the_response():
    luna = {"ls_model_name": "gpt-6-luna"}
    first = AIMessage(content="", usage_metadata=usage_metadata(186, 19))
    second = AIMessage(content="", usage_metadata=usage_metadata(281, 44, cached=100, reasoning=5))

    tally = UsageTally()
    tally.observe(stream_event("on_chat_model_end", metadata=luna, output=first))
    tally.observe(stream_event("on_chat_model_end", metadata=luna, output=second))
    tally.observe(stream_event("on_tool_end"))

    summary = tally.summary()

    assert summary.model == "gpt-6-luna"
    assert summary.model_calls == 2
    assert (summary.input_tokens, summary.cached_input_tokens) == (467, 100)
    assert (summary.output_tokens, summary.reasoning_tokens) == (63, 5)
    # (367 sem cache × 0,10 + 100 em cache × 0,01 + 63 saída × 0,50) / 1M
    assert summary.cost_usd == pytest.approx((367 * 0.10 + 100 * 0.01 + 63 * 0.50) / 1_000_000)


def test_unknown_model_price_gives_unknown_cost_not_a_wrong_number():
    reply = AIMessage(content="", usage_metadata=usage_metadata(10, 5))
    tally = UsageTally()
    tally.observe(stream_event("on_chat_model_end", metadata={"ls_model_name": "modelo-sem-preco"}, output=reply))
    assert tally.summary().cost_usd is None
    assert tally.summary().input_tokens == 10


def test_no_model_calls_means_zero_usage():
    summary = UsageTally().summary()
    assert (summary.model, summary.model_calls, summary.input_tokens, summary.cost_usd) == (None, 0, 0, 0.0)


def test_dated_snapshot_costs_the_same_as_the_base_model():
    assert price_for("gpt-6-luna-2026-05-18") == price_for("gpt-6-luna")
    assert price_for("gpt-5.5-pro") is None  # outro modelo, não um snapshot
    assert cost_usd("gpt-6-luna", input_tokens=1_000_000, cached_input_tokens=0, output_tokens=0) == pytest.approx(0.10)


async def test_run_completed_carries_the_usage_of_the_whole_response():
    model = ScriptedChatModel(
        responses=[
            tool_call("get_weather", city="Recife").model_copy(update={"usage_metadata": usage_metadata(186, 19)}),
            AIMessage("Em Recife faz calor.", usage_metadata=usage_metadata(281, 44)),
        ]
    )
    question = [ChatMessage(role="user", content="Como está o tempo em Recife?")]

    events = await collect(run_agent(graph_with(model), question))

    completed = events[-1]
    assert isinstance(completed, RunCompleted)
    assert completed.data.usage.model_calls == 2
    assert completed.data.usage.input_tokens == 186 + 281
    assert completed.data.usage.output_tokens == 19 + 44
    assert completed.data.usage.cost_usd == pytest.approx((467 * 0.10 + 63 * 0.50) / 1_000_000)
