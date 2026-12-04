"""Transporte HTTP: valida a requisição, aplica o limite por IP e entrega os eventos como SSE.

Não interpreta eventos do LangChain: só repassa o que run_agent produz. Pega o
grafo compilado em app.state (posto lá pelo lifespan ou por build_app) apenas
para entregá-lo a run_agent. O enquadramento dos
frames (event:/data:/linha em branco) e o keep-alive ficam com o SSE nativo
do FastAPI (EventSourceResponse + ServerSentEvent).
"""

import math
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent
from langgraph.graph.state import CompiledStateGraph

from app.agent.run_agent import run_agent
from app.api.rate_limit import RateLimiter, client_ip
from app.contract import ChatRequest


def current_graph(http: Request) -> CompiledStateGraph:
    return http.app.state.graph


def build_chat_router(
    *,
    rate_limiter: RateLimiter | None = None,
    trust_proxy_headers: bool = False,
) -> APIRouter:
    router = APIRouter()

    async def enforce_rate_limit(request: Request) -> None:
        if rate_limiter is None:
            return
        wait = rate_limiter.retry_after(client_ip(request, trust_proxy_headers=trust_proxy_headers))
        if wait is not None:
            # 429 antes de abrir o stream; Retry-After diz ao cliente quanto esperar.
            raise HTTPException(
                status_code=429,
                detail=f"Limite de {rate_limiter.max_requests} perguntas atingido. Tente de novo mais tarde.",
                headers={"Retry-After": str(math.ceil(wait))},
            )

    # Corpo inválido → 422, e limite estourado → 429, ambos antes de abrir o stream.
    @router.post("/api/chat", response_class=EventSourceResponse, dependencies=[Depends(enforce_rate_limit)])
    async def chat(
        request: ChatRequest, graph: CompiledStateGraph = Depends(current_graph)
    ) -> AsyncIterator[ServerSentEvent]:
        async for event in run_agent(graph, str(request.thread_id), request.message):
            # Frame: event: <type>\ndata: <JSON de data em uma linha>\n\n
            yield ServerSentEvent(event=event.type, data=event.data)

    return router
