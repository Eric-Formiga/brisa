"""MemoryStore no Postgres. As tabelas são criadas na inicialização (CREATE IF NOT EXISTS).

Sem ferramenta de migração por enquanto: o esquema só cresce com tabelas e
colunas novas. Quando precisar alterar o que existe, entra uma (ex.: Alembic).
"""

from collections.abc import Sequence
from uuid import UUID

from langchain_core.messages import BaseMessage, message_to_dict, messages_from_dict
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from app.memory.store import WEB_PLATFORM, Session, Summary, session_title

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    thread_id     uuid PRIMARY KEY,
    title         text        NOT NULL,
    platform      text        NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_used_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS memory_summaries (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    thread_id         uuid        NOT NULL REFERENCES sessions (thread_id) ON DELETE CASCADE,
    content           text        NOT NULL,
    messages_covered  integer     NOT NULL CHECK (messages_covered > 0),
    created_at        timestamptz NOT NULL DEFAULT now()
);

-- O acesso é sempre "o resumo mais recente desta thread".
CREATE INDEX IF NOT EXISTS memory_summaries_thread_latest ON memory_summaries (thread_id, id DESC);

-- Cada mensagem completa (nunca os deltas do streaming), na ordem da conversa.
-- message é o JSON que o LangChain produz (message_to_dict): ao reconstruir,
-- volta a ser a mesma mensagem, sem adaptador entre o banco e o agente.
-- A chave (thread_id, seq) também é o índice da consulta "depois da seq N".
CREATE TABLE IF NOT EXISTS transcript (
    thread_id   uuid        NOT NULL REFERENCES sessions (thread_id) ON DELETE CASCADE,
    seq         integer     NOT NULL CHECK (seq > 0),
    kind        text        NOT NULL,
    message     jsonb       NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (thread_id, seq)
);
"""


async def create_schema(pool: AsyncConnectionPool) -> None:
    async with pool.connection() as conn:
        await conn.execute(SCHEMA)


class PostgresMemoryStore:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def touch_session(self, thread_id: str, first_message: str, platform: str = WEB_PLATFORM) -> None:
        # Uma ida ao banco: cria na primeira mensagem; nas seguintes, título e
        # plataforma de origem ficam como estavam e só last_used_at muda.
        async with self._pool.connection() as conn:
            await conn.execute(
                """
                INSERT INTO sessions (thread_id, title, platform) VALUES (%s, %s, %s)
                ON CONFLICT (thread_id) DO UPDATE SET last_used_at = now()
                """,
                (UUID(thread_id), session_title(first_message), platform),
            )

    async def get_session(self, thread_id: str) -> Session | None:
        async with self._pool.connection() as conn:
            cursor = await conn.execute(
                "SELECT thread_id, title, platform, created_at, last_used_at FROM sessions WHERE thread_id = %s",
                (UUID(thread_id),),
            )
            row = await cursor.fetchone()
        return Session(str(row[0]), *row[1:]) if row else None

    async def latest_summary(self, thread_id: str) -> Summary | None:
        async with self._pool.connection() as conn:
            cursor = await conn.execute(
                """
                SELECT content, messages_covered FROM memory_summaries
                WHERE thread_id = %s ORDER BY id DESC LIMIT 1
                """,
                (UUID(thread_id),),
            )
            row = await cursor.fetchone()
        return Summary(*row) if row else None

    async def save_summary(self, thread_id: str, summary: Summary) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(
                "INSERT INTO memory_summaries (thread_id, content, messages_covered) VALUES (%s, %s, %s)",
                (UUID(thread_id), summary.content, summary.messages_covered),
            )

    async def append_transcript(self, thread_id: str, entries: Sequence[tuple[int, BaseMessage]]) -> None:
        if not entries:
            return
        thread = UUID(thread_id)
        async with self._pool.connection() as conn, conn.cursor() as cursor:
            # ON CONFLICT DO NOTHING: o mesmo trecho pode ser gravado de novo
            # (ex.: no começo do turno seguinte a uma rodada que falhou) sem duplicar.
            await cursor.executemany(
                """
                INSERT INTO transcript (thread_id, seq, kind, message) VALUES (%s, %s, %s, %s)
                ON CONFLICT (thread_id, seq) DO NOTHING
                """,
                [(thread, seq, message.type, Jsonb(message_to_dict(message))) for seq, message in entries],
            )

    async def transcript_after(self, thread_id: str, seq: int) -> list[BaseMessage]:
        async with self._pool.connection() as conn:
            cursor = await conn.execute(
                "SELECT message FROM transcript WHERE thread_id = %s AND seq > %s ORDER BY seq",
                (UUID(thread_id), seq),
            )
            rows = await cursor.fetchall()
        return messages_from_dict([row[0] for row in rows])
