import json
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool
from langgraph.graph.state import CompiledStateGraph
from scripted_model import ScriptedChatModel

from app.agent.graph import build_agent_graph
from app.events.contract import ChatEvent
from app.tools.weather import create_weather_tool

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "contract" / "schema"


def load_schema(name: str) -> dict[str, Any]:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def event_validator() -> jsonschema.Draft202012Validator:
    """Validador do contrato gerado a partir de contract/src/events.ts."""
    return jsonschema.Draft202012Validator(load_schema("chat-event.schema.json"))


@pytest.fixture(scope="session")
def weather_validator() -> jsonschema.Draft202012Validator:
    return jsonschema.Draft202012Validator(load_schema("weather-report.schema.json"))


def wire(event: ChatEvent) -> dict[str, Any]:
    """Forma exata do evento no fio: {type, data} com chaves camelCase."""
    return {"type": event.type, "data": json.loads(event.data.model_dump_json())}


def text_model(reply: str) -> ScriptedChatModel:
    """Modelo que só responde texto, transmitido palavra a palavra."""
    return ScriptedChatModel(responses=[AIMessage(reply)])


def failing_model(after_chunks: int) -> ScriptedChatModel:
    """Modelo que transmite alguns pedaços e então falha."""
    return ScriptedChatModel(
        responses=[AIMessage("resposta que vai ser interrompida no meio")],
        fail_after_chunks=after_chunks,
    )


def graph_with(model: ScriptedChatModel, tools: Sequence[BaseTool] | None = None) -> CompiledStateGraph:
    """Grafo real; por padrão com a ferramenta de clima real, sem a latência de 5 s."""
    return build_agent_graph(model, tools if tools is not None else [create_weather_tool(delay_seconds=0)])


async def collect(stream: AsyncIterator[ChatEvent]) -> list[ChatEvent]:
    return [event async for event in stream]


def compact_types(events: list[ChatEvent]) -> list[str]:
    """Tipos em ordem, colapsando repetições seguidas (vários text.delta viram um)."""
    types: list[str] = []
    for event in events:
        if not types or types[-1] != event.type:
            types.append(event.type)
    return types
