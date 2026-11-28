"""Transporte HTTP: valida a requisição e entrega os eventos como SSE.

Não interpreta eventos do LangChain: só repassa o que run_agent produz. Recebe
o grafo compilado apenas para entregá-lo a run_agent. O enquadramento dos
frames (event:/data:/linha em branco) e o keep-alive ficam com o SSE nativo
do FastAPI (EventSourceResponse + ServerSentEvent).
"""

from collections.abc import AsyncIterator

from fastapi import APIRouter
from fastapi.sse import EventSourceResponse, ServerSentEvent
from langgraph.graph.state import CompiledStateGraph

from app.agent.run_agent import run_agent
from app.contract import ChatRequest


def build_chat_router(graph: CompiledStateGraph) -> APIRouter:
    router = APIRouter()

    # Corpo inválido → 422 antes de abrir o stream (o cliente trata como falha).
    @router.post("/api/chat", response_class=EventSourceResponse)
    async def chat(request: ChatRequest) -> AsyncIterator[ServerSentEvent]:
        async for event in run_agent(graph, request.messages):
            # Frame: event: <type>\ndata: <JSON de data em uma linha>\n\n
            yield ServerSentEvent(event=event.type, data=event.data)

    return router
