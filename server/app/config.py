"""Leitura centralizada da configuração.

Só os pontos de entrada (main.create_app e evals/compare_models.py) instanciam
Settings; o resto do código recebe valores por parâmetro, então testes rodam sem
chave de API.
"""

from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# server/app/config.py → raiz do projeto, onde fica o .env
ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


def export_env_file(path: Path = ROOT_ENV) -> None:
    """Copia as variáveis do .env para o ambiente do processo, sem sobrescrever as que já existem.

    Settings lê o .env só para dentro de si. Bibliotecas que leem os.environ
    direto, como o LangSmith (LANGSMITH_TRACING, LANGSMITH_API_KEY,
    LANGSMITH_PROJECT), não enxergariam o que está lá. Variável definida no
    ambiente (ex.: na hospedagem) continua valendo sobre o arquivo.
    """
    load_dotenv(path, override=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_ENV, env_file_encoding="utf-8", extra="ignore")

    # SecretStr: não aparece em logs nem em repr por acidente.
    openai_api_key: SecretStr
    openai_model: str = Field(min_length=1)
    openai_reasoning_effort: Literal["none", "low", "medium", "high", "xhigh", "max"] = "low"
    web_origin: str = "http://localhost:3000"

    # Memória de curto prazo: o checkpointer do LangGraph no Redis.
    redis_url: str = "redis://localhost:6379"
    # Minutos sem uso até a thread expirar. Use 1 localmente para ver a expiração acontecer.
    checkpoint_ttl_minutes: float = Field(default=60, gt=0)

    # Memória de longo prazo: sessões e resumos no Postgres.
    database_url: str = "postgresql://brisa:brisa@localhost:5432/brisa"
    # Acima de tantos tokens (estimados) no histórico, as mensagens antigas viram
    # um resumo. Use algo bem baixo (ex.: 100) para ver a compactação acontecer.
    summary_trigger_tokens: int = Field(default=2_000, ge=1)
    # Turnos mais recentes que ficam inteiros no histórico depois de compactar.
    summary_keep_turns: int = Field(default=2, ge=1)

    # Limite por IP: até N perguntas em qualquer janela de W segundos (padrão: 30 por hora).
    rate_limit_requests: int = Field(default=30, ge=1)
    rate_limit_window_seconds: int = Field(default=3600, ge=1)
    # Só ligue atrás de um proxy que sobrescreve X-Forwarded-For (ex.: Vercel);
    # sem proxy, o cliente poderia inventar o próprio IP nesse cabeçalho.
    trust_proxy_headers: bool = False

    @field_validator("openai_api_key")
    @classmethod
    def _not_blank(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("OPENAI_API_KEY está vazia: preencha o .env na raiz do projeto")
        return value
