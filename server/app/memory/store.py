"""Repositório da memória de longo prazo: a interface entre o agente e o banco.

Três entidades, cada uma com a sua tabela:

- sessão (Session Registry): uma por thread, criada na primeira mensagem.
- transcript: cada mensagem completa da conversa, numerada desde o início
  (seq 1, 2, 3...). É o que permite reconstruir os turnos recentes quando o
  checkpoint expira, porque o checkpoint só guarda o que está quente.
- resumo (memory_summaries): vários por sessão, em ordem. Cada resumo novo
  cobre tudo o que os anteriores cobriam e mais um trecho; o mais recente é o
  que vai para o contexto, e os antigos ficam para auditoria.

O resumo não é uma coluna da sessão: memória é uma entidade própria, que pode
ganhar outros escopos (por usuário, por projeto) sem mexer na sessão.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from langchain_core.messages import BaseMessage, message_to_dict, messages_from_dict

# Só existe o front web por enquanto; o campo existe para a interface saber
# como renderizar uma conversa criada em outra plataforma.
WEB_PLATFORM = "web"
TITLE_MAX_CHARS = 80


@dataclass(frozen=True)
class Session:
    thread_id: str
    title: str
    platform: str
    created_at: datetime
    last_used_at: datetime


@dataclass(frozen=True)
class Summary:
    content: str
    messages_covered: int  # quantas mensagens da conversa, desde o início, este resumo cobre


class MemoryStore(Protocol):
    async def touch_session(self, thread_id: str, first_message: str, platform: str = WEB_PLATFORM) -> None:
        """Cria a sessão na primeira mensagem (título = começo dela) ou só atualiza last_used_at."""
        ...

    async def get_session(self, thread_id: str) -> Session | None: ...

    async def latest_summary(self, thread_id: str) -> Summary | None: ...

    async def save_summary(self, thread_id: str, summary: Summary) -> None: ...

    async def append_transcript(self, thread_id: str, entries: Sequence[tuple[int, BaseMessage]]) -> None:
        """Grava (seq, mensagem). Gravar de novo uma seq que já existe não muda nada."""
        ...

    async def transcript_after(self, thread_id: str, seq: int) -> list[BaseMessage]:
        """Mensagens com seq maior que `seq`, em ordem."""
        ...


def session_title(first_message: str) -> str:
    title = " ".join(first_message.split())
    return title if len(title) <= TITLE_MAX_CHARS else title[: TITLE_MAX_CHARS - 1] + "…"


@dataclass
class InMemoryMemoryStore:
    """Mesma interface, num dicionário do processo. Para testes e avaliações; some ao reiniciar."""

    sessions: dict[str, Session] = field(default_factory=dict)
    summaries: dict[str, list[Summary]] = field(default_factory=dict)
    # thread → {seq: mensagem serializada}. Guarda o dict, como o Postgres guarda
    # o jsonb, para a ida e volta passar pela mesma serialização.
    transcripts: dict[str, dict[int, dict]] = field(default_factory=dict)

    async def touch_session(self, thread_id: str, first_message: str, platform: str = WEB_PLATFORM) -> None:
        now = datetime.now(UTC)
        current = self.sessions.get(thread_id)
        if current is None:
            self.sessions[thread_id] = Session(thread_id, session_title(first_message), platform, now, now)
        else:
            self.sessions[thread_id] = Session(
                thread_id, current.title, current.platform, current.created_at, now
            )

    async def get_session(self, thread_id: str) -> Session | None:
        return self.sessions.get(thread_id)

    async def latest_summary(self, thread_id: str) -> Summary | None:
        history = self.summaries.get(thread_id)
        return history[-1] if history else None

    async def save_summary(self, thread_id: str, summary: Summary) -> None:
        self.summaries.setdefault(thread_id, []).append(summary)

    async def append_transcript(self, thread_id: str, entries: Sequence[tuple[int, BaseMessage]]) -> None:
        transcript = self.transcripts.setdefault(thread_id, {})
        for seq, message in entries:
            transcript.setdefault(seq, message_to_dict(message))

    async def transcript_after(self, thread_id: str, seq: int) -> list[BaseMessage]:
        transcript = self.transcripts.get(thread_id, {})
        return messages_from_dict([transcript[n] for n in sorted(transcript) if n > seq])
