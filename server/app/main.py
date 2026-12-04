"""Montagem da aplicação.

- build_app(graph): monta o FastAPI a partir de dependências prontas (usado nos testes).
- create_app():     ponto de composição real — lê a config e, no lifespan, abre
                    as conexões e compila o grafo (veja app/boot.py).
                    É o que o uvicorn chama:  uvicorn app.main:create_app --factory
"""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Callable

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.graph.state import CompiledStateGraph

from app.api.chat_route import build_chat_router
from app.api.rate_limit import RateLimiter
from app.boot import boot
from app.config import Settings, export_env_file

Lifespan = Callable[[FastAPI], AbstractAsyncContextManager[None]]


def build_app(
    graph: CompiledStateGraph | None = None,
    *,
    web_origin: str,
    rate_limiter: RateLimiter | None = None,
    trust_proxy_headers: bool = False,
    lifespan: Lifespan | None = None,
) -> FastAPI:
    """Sem `graph`, quem o coloca em app.state.graph é o `lifespan`, antes do primeiro pedido."""
    app = FastAPI(title="Chat com streaming e ferramentas", lifespan=lifespan)
    if graph is not None:
        app.state.graph = graph
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[web_origin],
        allow_methods=["POST"],
        allow_headers=["Content-Type"],
        # Sem isso o navegador esconde o Retry-After do 429 e o cliente não sabe quanto esperar.
        expose_headers=["Retry-After"],
    )
    app.include_router(build_chat_router(rate_limiter=rate_limiter, trust_proxy_headers=trust_proxy_headers))

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


def create_app() -> FastAPI:
    export_env_file()  # antes de tudo: o tracing do LangSmith lê o ambiente do processo
    settings = Settings()  # falha cedo, na inicialização, se faltar configuração

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with boot(settings) as graph:
            app.state.graph = graph
            yield

    return build_app(
        web_origin=settings.web_origin,
        rate_limiter=RateLimiter(settings.rate_limit_requests, settings.rate_limit_window_seconds),
        trust_proxy_headers=settings.trust_proxy_headers,
        lifespan=lifespan,
    )
