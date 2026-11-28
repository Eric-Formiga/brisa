"""Montagem da aplicação.

- build_app(graph): monta o FastAPI a partir de dependências prontas (usado nos testes).
- create_app():     ponto de composição real — lê config, cria modelo e grafo.
                    É o que o uvicorn chama:  uvicorn app.main:create_app --factory
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.graph.state import CompiledStateGraph

from app.agent.graph import build_agent_graph
from app.agent.model import create_chat_model
from app.api.chat_route import build_chat_router
from app.api.rate_limit import RateLimiter
from app.config import Settings
from app.tools import default_tools


def build_app(
    graph: CompiledStateGraph,
    *,
    web_origin: str,
    rate_limiter: RateLimiter | None = None,
    trust_proxy_headers: bool = False,
) -> FastAPI:
    app = FastAPI(title="Chat com streaming e ferramentas")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[web_origin],
        allow_methods=["POST"],
        allow_headers=["Content-Type"],
        # Sem isso o navegador esconde o Retry-After do 429 e o cliente não sabe quanto esperar.
        expose_headers=["Retry-After"],
    )
    app.include_router(
        build_chat_router(graph, rate_limiter=rate_limiter, trust_proxy_headers=trust_proxy_headers)
    )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


def create_app() -> FastAPI:
    settings = Settings()  # falha cedo, na inicialização, se faltar configuração
    graph = build_agent_graph(create_chat_model(settings), default_tools())
    return build_app(
        graph,
        web_origin=settings.web_origin,
        rate_limiter=RateLimiter(settings.rate_limit_requests, settings.rate_limit_window_seconds),
        trust_proxy_headers=settings.trust_proxy_headers,
    )
