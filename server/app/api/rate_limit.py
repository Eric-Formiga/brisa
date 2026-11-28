"""Limite de perguntas por IP, em janela deslizante.

A contagem fica em memória: barra abuso simples (um script em loop), mas não é
um limite global. Em hospedagem serverless cada instância conta sozinha e
esquece tudo quando é reciclada; um limite exato exigiria um armazenamento
compartilhado (ex.: Redis). O teto de gasto de verdade fica no painel da OpenAI.
"""

import time
from collections import deque
from collections.abc import Callable

from fastapi import Request

# Acima disso, IPs sem tentativas na janela atual são esquecidos (memória limitada).
_MAX_TRACKED_IPS = 10_000


class RateLimiter:
    def __init__(
        self,
        max_requests: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}

    def retry_after(self, key: str) -> float | None:
        """Registra uma tentativa de `key`.

        Devolve None se ela pode seguir, ou quantos segundos faltam para abrir
        uma vaga. Tentativa barrada não conta: insistir não prolonga a espera.
        """
        now = self._clock()
        if len(self._hits) > _MAX_TRACKED_IPS:
            self._forget_idle(now)

        hits = self._hits.setdefault(key, deque())
        while hits and now - hits[0] >= self.window_seconds:
            hits.popleft()
        if len(hits) >= self.max_requests:
            return self.window_seconds - (now - hits[0])
        hits.append(now)
        return None

    def _forget_idle(self, now: float) -> None:
        idle = [key for key, hits in self._hits.items() if not hits or now - hits[-1] >= self.window_seconds]
        for key in idle:
            del self._hits[key]


def client_ip(request: Request, *, trust_proxy_headers: bool) -> str:
    """IP de quem fez a pergunta.

    Atrás de um proxy confiável (Vercel), o IP real vem em X-Forwarded-For. Usamos
    o último da lista: é o que o proxy viu; os anteriores podem ter sido enviados
    pelo próprio cliente para falsificar o IP. Sem proxy, vale o IP da conexão.
    """
    if trust_proxy_headers:
        last = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        if last:
            return last
    return request.client.host if request.client else "desconhecido"
