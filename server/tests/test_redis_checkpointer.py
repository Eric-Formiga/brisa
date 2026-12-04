"""Checkpointer no Redis de verdade (docker compose up -d). Pulado se o Redis não estiver no ar."""

import asyncio
import os

import pytest
from helpers import collect, new_thread
from langchain_core.messages import AIMessage, SystemMessage
from langgraph.checkpoint.redis.aio import AsyncRedisSaver
from redis.asyncio import Redis
from scripted_model import ScriptedChatModel

from app.agent.graph import build_agent_graph
from app.agent.run_agent import run_agent
from app.memory.store import InMemoryMemoryStore

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")


async def redis_is_up() -> bool:
    client = Redis.from_url(REDIS_URL, socket_connect_timeout=0.5)
    try:
        return bool(await client.ping())
    except OSError:
        return False
    finally:
        await client.aclose()


@pytest.fixture
async def redis_required():
    if not await redis_is_up():
        pytest.skip(f"Redis fora do ar em {REDIS_URL} (rode: docker compose up -d)")


def history(model_input: list) -> list[str]:
    return [str(m.content) for m in model_input if not isinstance(m, SystemMessage)]


async def test_history_survives_between_requests_in_redis(redis_required):
    model = ScriptedChatModel(responses=[AIMessage("Olá, Ana!"), AIMessage("Ana")])
    thread = new_thread()

    async with AsyncRedisSaver.from_conn_string(REDIS_URL, ttl={"default_ttl": 1}) as saver:
        graph = build_agent_graph(model, [], memory=InMemoryMemoryStore(), checkpointer=saver)
        await collect(run_agent(graph, thread, "Meu nome é Ana"))
    # Outra conexão, como outro pedido (ou outra instância do servidor) faria.
    async with AsyncRedisSaver.from_conn_string(REDIS_URL, ttl={"default_ttl": 1}) as saver:
        graph = build_agent_graph(model, [], memory=InMemoryMemoryStore(), checkpointer=saver)
        await collect(run_agent(graph, thread, "Qual o meu nome?"))

    assert history(model.received[1]) == ["Meu nome é Ana", "Olá, Ana!", "Qual o meu nome?"]


async def test_thread_is_forgotten_after_the_ttl(redis_required):
    thread = new_thread()
    config = {"configurable": {"thread_id": thread}}
    one_second = 1 / 60  # o TTL do checkpointer é em minutos

    async with AsyncRedisSaver.from_conn_string(REDIS_URL, ttl={"default_ttl": one_second}) as saver:
        graph = build_agent_graph(
            ScriptedChatModel(responses=[AIMessage("Olá, Ana!")]), [], memory=InMemoryMemoryStore(), checkpointer=saver
        )
        await collect(run_agent(graph, thread, "Meu nome é Ana"))
        assert (await graph.aget_state(config)).values["messages"], "logo depois, a thread está no Redis"

        await asyncio.sleep(1.5)

        assert (await graph.aget_state(config)).values == {}, "passado o TTL, a thread sumiu"
