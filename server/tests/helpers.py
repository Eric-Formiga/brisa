"""Funções que os testes importam. Ficam fora do conftest.py, que só tem fixtures."""

import json
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any
from uuid import uuid4

from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph.state import CompiledStateGraph
from scripted_model import ScriptedChatModel

from app.agent.graph import build_agent_graph
from app.memory.store import InMemoryMemoryStore
from app.contract import ChatEvent
from app.tools.weather import create_weather_tool

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "contract" / "schema"


def load_schema(name: str) -> dict[str, Any]:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


def graph_with(
    model: ScriptedChatModel,
    tools: Sequence[BaseTool] | None = None,
    *,
    memory: InMemoryMemoryStore | None = None,
    **options: Any,
) -> CompiledStateGraph:
    """Grafo real com checkpointer e memória em memória; por padrão com a ferramenta de clima real, sem a latência de 5 s."""
    return build_agent_graph(
        model,
        tools if tools is not None else [create_weather_tool(delay_seconds=0)],
        memory=memory if memory is not None else InMemoryMemoryStore(),
        checkpointer=options.pop("checkpointer", InMemorySaver()),
        **options,
    )


def new_thread() -> str:
    """Id de uma conversa nova, no formato que o cliente gera (UUID)."""
    return str(uuid4())


async def collect(stream: AsyncIterator[ChatEvent]) -> list[ChatEvent]:
    return [event async for event in stream]


def compact_types(events: list[ChatEvent]) -> list[str]:
    """Tipos em ordem, colapsando repetições seguidas (vários text.delta viram um)."""
    types: list[str] = []
    for event in events:
        if not types or types[-1] != event.type:
            types.append(event.type)
    return types


def wire(event: ChatEvent) -> dict[str, Any]:
    """Forma exata do evento no fio: {type, data} com chaves camelCase."""
    return {"type": event.type, "data": json.loads(event.data.model_dump_json())}


def stream_event(
    event: str, name: str = "x", run_id: str = "r1", *, metadata: dict[str, Any] | None = None, **data: Any
) -> dict[str, Any]:
    """StreamEvent montado à mão, no formato do astream_events v2; os kwargs restantes viram o campo data."""
    return {"event": event, "name": name, "run_id": run_id, "tags": [], "metadata": metadata or {}, "data": data}
