"""Limite de perguntas por IP: janela deslizante, IP do cliente e resposta HTTP 429."""

import httpx
import pytest
from fastapi import Request
from helpers import graph_with
from langchain_core.messages import AIMessage
from scripted_model import ScriptedChatModel

from app.api.rate_limit import RateLimiter, client_ip
from app.main import build_app


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


# --- Janela deslizante ----------------------------------------------------------


def test_allows_up_to_the_limit_then_blocks_with_the_wait():
    clock = FakeClock()
    limiter = RateLimiter(max_requests=3, window_seconds=3600, clock=clock)

    assert [limiter.retry_after("1.1.1.1") for _ in range(3)] == [None, None, None]
    clock.now += 600
    assert limiter.retry_after("1.1.1.1") == pytest.approx(3000)  # a 1ª sai da janela em 50 min


def test_slot_opens_when_the_oldest_question_leaves_the_window():
    clock = FakeClock()
    limiter = RateLimiter(max_requests=2, window_seconds=60, clock=clock)
    limiter.retry_after("ip")
    clock.now += 30
    limiter.retry_after("ip")

    clock.now += 30  # a 1ª completou 60 s
    assert limiter.retry_after("ip") is None
    assert limiter.retry_after("ip") is not None  # 2ª e 3ª ainda estão na janela


def test_blocked_attempts_do_not_extend_the_wait():
    clock = FakeClock()
    limiter = RateLimiter(max_requests=1, window_seconds=60, clock=clock)
    limiter.retry_after("ip")
    for _ in range(10):
        clock.now += 5
        limiter.retry_after("ip")  # barradas: não entram na conta

    clock.now += 10  # 60 s desde a única pergunta aceita
    assert limiter.retry_after("ip") is None


def test_each_ip_has_its_own_count():
    limiter = RateLimiter(max_requests=1, window_seconds=60, clock=FakeClock())
    assert limiter.retry_after("1.1.1.1") is None
    assert limiter.retry_after("2.2.2.2") is None
    assert limiter.retry_after("1.1.1.1") is not None


# --- IP do cliente ----------------------------------------------------------------


def request_from(peer: str, forwarded_for: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", forwarded_for.encode())] if forwarded_for else []
    return Request({"type": "http", "headers": headers, "client": (peer, 5000)})


def test_without_a_trusted_proxy_the_connection_ip_is_used():
    # Sem proxy, X-Forwarded-For vem do próprio cliente e não vale nada.
    request = request_from("10.0.0.7", forwarded_for="9.9.9.9")
    assert client_ip(request, trust_proxy_headers=False) == "10.0.0.7"


def test_behind_a_trusted_proxy_the_last_forwarded_ip_is_used():
    # O cliente tenta se passar por 1.1.1.1; o proxy acrescenta o IP que viu de fato.
    request = request_from("10.0.0.1", forwarded_for="1.1.1.1, 203.0.113.9")
    assert client_ip(request, trust_proxy_headers=True) == "203.0.113.9"


def test_trusted_proxy_without_the_header_falls_back_to_the_connection_ip():
    assert client_ip(request_from("10.0.0.1"), trust_proxy_headers=True) == "10.0.0.1"


# --- HTTP -------------------------------------------------------------------------

BODY = {"threadId": "3f12ca05-1c39-49d9-ae5a-e5e8da450fbc", "message": "Oi!"}


def client_with_limit(max_requests: int) -> httpx.AsyncClient:
    model = ScriptedChatModel(responses=[AIMessage(f"resposta {i}") for i in range(max_requests)])
    app = build_app(
        graph_with(model),
        web_origin="http://localhost:3000",
        rate_limiter=RateLimiter(max_requests=max_requests, window_seconds=3600),
    )
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_question_over_the_limit_gets_429_with_retry_after_before_streaming():
    async with client_with_limit(2) as client:
        statuses = [(await client.post("/api/chat", json=BODY)).status_code for _ in range(2)]
        blocked = await client.post("/api/chat", json=BODY, headers={"Origin": "http://localhost:3000"})

    assert statuses == [200, 200]
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["retry-after"]) <= 3600
    assert "retry-after" in blocked.headers["access-control-expose-headers"].lower()
    assert not blocked.headers["content-type"].startswith("text/event-stream")


async def test_health_is_not_limited():
    async with client_with_limit(1) as client:
        responses = [await client.get("/health") for _ in range(5)]
    assert {r.status_code for r in responses} == {200}
