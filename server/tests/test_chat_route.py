"""Endpoint HTTP de ponta a ponta (ASGI em memória, modelo fake)."""

import json

import httpx
import jsonschema
import pytest
from helpers import graph_with, load_schema
from scripted_model import text_model

from app.contract import ChatRequest
from app.main import build_app

VALID_BODY = {"threadId": "3f12ca05-1c39-49d9-ae5a-e5e8da450fbc", "message": "Oi!"}


def client_for(reply: str) -> httpx.AsyncClient:
    app = build_app(graph_with(text_model(reply)), web_origin="http://localhost:3000")
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def parse_frames(body: str) -> list[tuple[str, dict]]:
    """Parser mínimo para o teste: frames separados por linha em branco."""
    frames = []
    for block in body.split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if not line.startswith(":"))
        if "data" in lines:
            frames.append((lines["event"], json.loads(lines["data"])))
    return frames


async def test_post_chat_streams_sse_frames_in_contract_order():
    async with client_for("Olá mundo") as client:
        response = await client.post("/api/chat", json=VALID_BODY)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    frames = parse_frames(response.text)
    names = [name for name, _ in frames]
    assert names[0] == "run.started" and names[-1] == "run.completed"
    assert set(names[1:-1]) == {"text.delta"}
    assert "runId" in frames[0][1], "chaves do payload em camelCase, como no contrato"
    assert "".join(data["text"] for name, data in frames if name == "text.delta") == "Olá mundo"


@pytest.mark.parametrize(
    "body",
    [
        {"message": "Oi!"},  # sem threadId
        {"threadId": "conversa-1", "message": "Oi!"},  # threadId que não é UUID
        {"threadId": VALID_BODY["threadId"], "message": ""},
        {"messages": [{"role": "user", "content": "Oi!"}]},  # formato antigo, com histórico
    ],
    ids=["sem-thread", "thread-invalida", "mensagem-vazia", "formato-antigo"],
)
async def test_invalid_body_is_rejected_before_streaming(body):
    async with client_for("não deve rodar") as client:
        response = await client.post("/api/chat", json=body)
    assert response.status_code == 422


async def test_cors_preflight_allows_the_web_origin():
    async with client_for("x") as client:
        response = await client.options(
            "/api/chat",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_valid_body_is_accepted_by_contract_and_request_model():
    jsonschema.validate(VALID_BODY, load_schema("chat-request.schema.json"))
    ChatRequest.model_validate(VALID_BODY)
