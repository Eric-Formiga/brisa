"""Inicialização dos recursos que o agente compartilha entre todos os pedidos.

A ordem importa, porque cada recurso depende dos anteriores:

    1. Redis (checkpointer)  — memória de curto prazo de cada thread, com TTL
    2. Postgres (pool)       — memória de longo prazo: sessões e resumos
    3. grafo compilado       — recebe o checkpointer e a memória

No desligamento, o AsyncExitStack fecha tudo na ordem inversa (graceful
shutdown): as conexões são devolvidas em vez de ficarem penduradas no servidor.
"""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from langgraph.checkpoint.redis.aio import AsyncRedisSaver
from langgraph.graph.state import CompiledStateGraph
from psycopg_pool import AsyncConnectionPool

from app.agent.graph import build_agent_graph
from app.agent.model import create_chat_model
from app.config import Settings
from app.memory.postgres import PostgresMemoryStore, create_schema
from app.memory.summarize import SummaryPolicy
from app.tools import default_tools


@asynccontextmanager
async def boot(settings: Settings) -> AsyncIterator[CompiledStateGraph]:
    async with AsyncExitStack() as stack:
        checkpointer = await stack.enter_async_context(
            AsyncRedisSaver.from_conn_string(
                settings.redis_url,
                # O checkpoint serve para retomar o que acabou de ser interrompido,
                # não para guardar a conversa para sempre: passado o TTL sem uso,
                # a thread some do Redis. refresh_on_read renova o prazo a cada leitura,
                # então só expira a conversa que ficou parada.
                ttl={"default_ttl": settings.checkpoint_ttl_minutes, "refresh_on_read": True},
            )
        )
        pool = await stack.enter_async_context(
            # open=False + async with: abre de forma assíncrona, dentro do event loop.
            AsyncConnectionPool(settings.database_url, min_size=1, max_size=10, open=False)
        )
        await create_schema(pool)
        yield build_agent_graph(
            create_chat_model(settings),
            default_tools(),
            memory=PostgresMemoryStore(pool),
            checkpointer=checkpointer,
            summary_policy=SummaryPolicy(settings.summary_trigger_tokens, settings.summary_keep_turns),
        )
