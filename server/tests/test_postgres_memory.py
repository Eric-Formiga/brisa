"""Memória de longo prazo no Postgres de verdade (docker compose up -d). Pulado se ele não estiver no ar."""

import os

import psycopg
import pytest
from helpers import collect, graph_with, new_thread
from langchain_core.messages import AIMessage, SystemMessage
from langgraph.checkpoint.memory import InMemorySaver
from psycopg_pool import AsyncConnectionPool
from scripted_model import ScriptedChatModel

from app.agent.run_agent import run_agent
from app.memory.postgres import PostgresMemoryStore, create_schema
from app.memory.store import Summary
from app.memory.summarize import SummaryPolicy

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://brisa:brisa@localhost:5432/brisa")


@pytest.fixture
async def store():
    try:
        await (await psycopg.AsyncConnection.connect(DATABASE_URL, connect_timeout=1)).close()
    except psycopg.OperationalError:
        pytest.skip(f"Postgres fora do ar em {DATABASE_URL} (rode: docker compose up -d)")
    async with AsyncConnectionPool(DATABASE_URL, min_size=1, max_size=2, open=False) as pool:
        await create_schema(pool)
        yield PostgresMemoryStore(pool)


async def test_schema_creation_can_run_on_every_boot(store):
    await create_schema(store._pool)  # já criado pela fixture: rodar de novo não pode falhar


async def test_session_keeps_title_and_platform_and_moves_last_used(store):
    thread = new_thread()
    await store.touch_session(thread, "Como está o tempo em Recife?")
    first = await store.get_session(thread)
    await store.touch_session(thread, "E amanhã?")
    second = await store.get_session(thread)

    assert (first.thread_id, first.title, first.platform) == (thread, "Como está o tempo em Recife?", "web")
    assert second.title == first.title and second.created_at == first.created_at
    assert second.last_used_at > first.last_used_at


async def test_summaries_accumulate_and_the_latest_wins(store):
    thread = new_thread()
    await store.touch_session(thread, "Meu nome é Ana")
    assert await store.latest_summary(thread) is None

    await store.save_summary(thread, Summary("A usuária se chama Ana.", 2))
    await store.save_summary(thread, Summary("A usuária se chama Ana e mora em Recife.", 4))

    assert await store.latest_summary(thread) == Summary("A usuária se chama Ana e mora em Recife.", 4)
    async with store._pool.connection() as conn:
        cursor = await conn.execute("SELECT count(*) FROM memory_summaries WHERE thread_id = %s", (thread,))
        assert (await cursor.fetchone())[0] == 2, "o resumo antigo fica, para auditoria"


async def test_summary_survives_the_checkpoint_expiring(store):
    thread = new_thread()
    first_model = ScriptedChatModel(
        responses=[AIMessage("Olá, Ana!"), AIMessage("A usuária se chama Ana."), AIMessage("Prazer!")]
    )
    policy = SummaryPolicy(trigger_tokens=1, keep_turns=1)
    graph = graph_with(first_model, memory=store, summary_policy=policy)
    await collect(run_agent(graph, thread, "Meu nome é Ana"))
    await collect(run_agent(graph, thread, "Tudo bem?"))

    # Checkpointer novo e vazio = o Redis depois do TTL. Só o Postgres sabe da conversa.
    later_model = ScriptedChatModel(responses=[AIMessage("Ana")])
    expired = graph_with(later_model, memory=store, checkpointer=InMemorySaver(), summary_policy=policy)
    await collect(run_agent(expired, thread, "Qual o meu nome?"))

    system = later_model.received[0][0]
    assert isinstance(system, SystemMessage) and "A usuária se chama Ana." in system.text
