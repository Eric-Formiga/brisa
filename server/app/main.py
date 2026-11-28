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
from app.config import Settings
from app.tools import default_tools


def build_app(graph: CompiledStateGraph, *, web_origin: str) -> FastAPI:
    app = FastAPI(title="Chat com streaming e ferramentas")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[web_origin],
        allow_methods=["POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(build_chat_router(graph))

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


def create_app() -> FastAPI:
    settings = Settings()  # falha cedo, na inicialização, se faltar configuração
    graph = build_agent_graph(create_chat_model(settings), default_tools())
    return build_app(graph, web_origin=settings.web_origin)
