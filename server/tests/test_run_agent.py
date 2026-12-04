"""Fluxo agente → eventos do contrato, com modelo roteirizado (sem rede, sem chave)."""

import time

import pytest
from helpers import collect, compact_types, graph_with, new_thread, wire
from langchain_core.messages import AIMessage
from langchain_core.tools import tool
from scripted_model import ScriptedChatModel, failing_model, text_model, tool_call

from app.agent.run_agent import run_agent
from app.contract import (
    RunCompleted,
    RunFailed,
    RunStarted,
    TextDelta,
    ToolCompleted,
    ToolStarted,
)
from app.tools.weather import create_weather_tool, simulate_weather

GREETING = "Oi!"
WEATHER_QUESTION = "Como está o tempo em Recife?"


def weather_model() -> ScriptedChatModel:
    return ScriptedChatModel(
        responses=[
            tool_call("get_weather", text="Vou consultar o clima. ", city="Recife"),
            AIMessage("Em Recife o tempo está assim agora."),
        ]
    )


# --- Texto -------------------------------------------------------------------


async def test_streams_text_between_start_and_completed():
    events = await collect(run_agent(graph_with(text_model("Olá! Como posso ajudar hoje?")), new_thread(), GREETING))

    assert compact_types(events) == ["run.started", "text.delta", "run.completed"]
    deltas = [e for e in events if isinstance(e, TextDelta)]
    assert len(deltas) > 1, "o texto deve chegar em vários fragmentos, não de uma vez"
    assert "".join(d.data.text for d in deltas) == "Olá! Como posso ajudar hoje?"


async def test_model_failure_ends_with_run_failed_after_partial_text():
    events = await collect(run_agent(graph_with(failing_model(after_chunks=3)), new_thread(), GREETING))

    assert isinstance(events[0], RunStarted)
    assert isinstance(events[-1], RunFailed)
    assert any(isinstance(e, TextDelta) for e in events), "texto parcial chega antes da falha"
    assert "Veja o log do servidor" in events[-1].data.message  # sem vazar detalhes internos


# --- Ferramenta ---------------------------------------------------------------


async def test_weather_question_streams_text_then_tool_then_text():
    events = await collect(run_agent(graph_with(weather_model()), new_thread(), WEATHER_QUESTION))

    assert compact_types(events) == [
        "run.started",
        "text.delta",  # "Vou consultar o clima."
        "tool.started",
        "tool.completed",
        "text.delta",  # a resposta continua depois da ferramenta
        "run.completed",
    ]
    started = next(e for e in events if isinstance(e, ToolStarted))
    completed = next(e for e in events if isinstance(e, ToolCompleted))
    assert started.data.name == "get_weather"
    assert started.data.input == {"city": "Recife"}
    assert completed.data.call_id == started.data.call_id
    assert completed.data.status == "success"
    # A interface recebe os dados estruturados da ferramenta, não texto.
    assert completed.data.output == simulate_weather("Recife").model_dump(mode="json")


async def test_tool_started_is_emitted_before_the_tool_finishes():
    graph = graph_with(weather_model(), [create_weather_tool(delay_seconds=0.3)])

    arrivals: dict[str, float] = {}
    async for event in run_agent(graph, new_thread(), WEATHER_QUESTION):
        arrivals.setdefault(event.type, time.monotonic())

    assert arrivals["tool.completed"] - arrivals["tool.started"] >= 0.3


async def test_tool_failure_does_not_fail_the_run():
    @tool
    async def get_weather(city: str) -> str:
        """Clima de uma cidade."""
        raise RuntimeError("serviço de clima fora do ar")

    model = ScriptedChatModel(
        responses=[tool_call("get_weather", city="Recife"), AIMessage("Não consegui consultar agora.")]
    )
    events = await collect(run_agent(graph_with(model, [get_weather]), new_thread(), WEATHER_QUESTION))

    completed = next(e for e in events if isinstance(e, ToolCompleted))
    assert completed.data.status == "error"
    assert "fora do ar" not in completed.data.error, "detalhe interno não vai para a interface"
    assert compact_types(events)[-2:] == ["text.delta", "run.completed"], "o modelo continua respondendo"


# --- Invariantes do contrato --------------------------------------------------


@pytest.mark.parametrize(
    "model",
    [text_model("tudo certo"), failing_model(after_chunks=0), weather_model()],
    ids=["texto", "falha-do-modelo", "clima"],
)
async def test_exactly_one_terminal_event(model):
    events = await collect(run_agent(graph_with(model), new_thread(), WEATHER_QUESTION))
    terminals = [e for e in events if isinstance(e, (RunCompleted, RunFailed))]
    assert len(terminals) == 1 and events[-1] is terminals[0]


@pytest.mark.parametrize(
    "model",
    [text_model("um dois três"), failing_model(after_chunks=2), weather_model()],
    ids=["texto", "falha-do-modelo", "clima"],
)
async def test_every_event_matches_the_shared_contract(model, event_validator, weather_validator):
    for event in await collect(run_agent(graph_with(model), new_thread(), WEATHER_QUESTION)):
        event_validator.validate(wire(event))
        if isinstance(event, ToolCompleted) and event.data.status == "success":
            weather_validator.validate(event.data.output)
