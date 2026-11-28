"""Executa uma rodada do agente (a resposta a um pedido) e produz eventos do contrato, em ordem.

Garantia: o primeiro evento é run.started e o último é exatamente um terminal
(run.completed ou run.failed). Não conhece HTTP nem o formato SSE.
"""

import logging
from collections.abc import AsyncIterator, Sequence
from uuid import uuid4

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.graph.state import CompiledStateGraph

from app.agent.model import describe_model_error
from app.contract import (
    ChatEvent,
    ChatMessage,
    RunCompleted,
    RunCompletedData,
    RunFailed,
    RunFailedData,
    RunStarted,
    RunStartedData,
)
from app.events.map_event import map_stream_event
from app.events.usage import UsageTally

logger = logging.getLogger(__name__)

# Cada volta agent → tools → agent gasta 2 passos. 10 permite até 4 rodadas de
# ferramentas antes de abortar, o que evita um modelo em laço gastando tokens.
RECURSION_LIMIT = 10


async def run_agent(
    graph: CompiledStateGraph, messages: Sequence[ChatMessage]
) -> AsyncIterator[ChatEvent]:
    usage = UsageTally()  # tokens e custo desta resposta, enviados no evento terminal
    yield RunStarted(data=RunStartedData(run_id=str(uuid4())))
    try:
        # v2: API estável de eventos. A v3 existe nesta versão, mas depende de
        # langchain-protocol 0.0.x (pré-estável). Só este módulo e map_event
        # mudariam numa migração.
        async for event in graph.astream_events(
            {"messages": _to_langchain(messages)},
            config={"recursion_limit": RECURSION_LIMIT},
            version="v2",
        ):
            usage.observe(event)
            if event["event"] == "on_tool_error":
                logger.warning("Ferramenta %s falhou: %r", event["name"], event["data"].get("error"))
            if (mapped := map_stream_event(event)) is not None:
                yield mapped
    except Exception as error:
        # Cliente desconectado gera CancelledError/GeneratorExit (BaseException):
        # não cai aqui, e a execução do grafo é cancelada junto.
        logger.exception("Falha na execução do agente")
        yield RunFailed(data=RunFailedData(message=describe_model_error(error), usage=usage.summary()))
        return
    yield RunCompleted(data=RunCompletedData(usage=usage.summary()))


def _to_langchain(messages: Sequence[ChatMessage]) -> list[BaseMessage]:
    return [
        HumanMessage(m.content) if m.role == "user" else AIMessage(m.content) for m in messages
    ]
