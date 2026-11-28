"""Espelho em Pydantic do contrato definido em contract/src/events.ts.

A fonte da verdade é o arquivo TypeScript; este espelho é mantido à mão. O teste
tests/test_run_agent.py::test_every_event_matches_the_shared_contract valida,
contra o JSON Schema gerado a partir dele (contract/schema/), os eventos que o
servidor emite nos cenários testados. Ele só garante que o que sai daqui é aceito
pelo schema; não compara os dois lados campo a campo, então uma diferença no que
o servidor só recebe (como os limites da requisição) ou em algo que nenhum
cenário emite passa despercebida.

No fio os nomes são camelCase (runId, callId); em Python usamos snake_case e
o alias faz a conversão. `serialize_by_alias=True` é necessário porque o SSE
nativo do FastAPI serializa `data` com `model_dump_json()` sem `by_alias`.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class _Wire(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        validate_by_name=True,
        serialize_by_alias=True,
        frozen=True,
    )


NonEmpty = Annotated[str, Field(min_length=1)]

# --- Requisição: POST /api/chat ---------------------------------------------

# Mesmos nomes e valores das constantes do contrato TypeScript; mantenha iguais.
MAX_MESSAGE_CHARS = 8_000
MAX_MESSAGES = 50


class ChatMessage(_Wire):
    role: Literal["user", "assistant"]
    content: Annotated[str, Field(min_length=1, max_length=MAX_MESSAGE_CHARS)]


class ChatRequest(_Wire):
    # Servidor stateless: o cliente envia o histórico (só texto) a cada pedido.
    messages: Annotated[list[ChatMessage], Field(min_length=1, max_length=MAX_MESSAGES)]


# --- Eventos do stream SSE ----------------------------------------------------


class RunStartedData(_Wire):
    run_id: NonEmpty


class RunStarted(_Wire):
    """Início do processamento. Sempre o primeiro evento."""

    type: Literal["run.started"] = "run.started"
    data: RunStartedData


class TextDeltaData(_Wire):
    text: NonEmpty


class TextDelta(_Wire):
    """Fragmento de texto da resposta."""

    type: Literal["text.delta"] = "text.delta"
    data: TextDeltaData


class ToolStartedData(_Wire):
    call_id: NonEmpty
    name: NonEmpty
    input: dict[str, Any]


class ToolStarted(_Wire):
    """Uma ferramenta começou a executar."""

    type: Literal["tool.started"] = "tool.started"
    data: ToolStartedData


class ToolSucceededData(_Wire):
    call_id: NonEmpty
    name: NonEmpty
    status: Literal["success"] = "success"
    output: Any


class ToolFailedData(_Wire):
    call_id: NonEmpty
    name: NonEmpty
    status: Literal["error"] = "error"
    error: str


class ToolCompleted(_Wire):
    """Resultado de uma ferramenta. Falha aqui não encerra a execução: o modelo recebe o erro e segue."""

    type: Literal["tool.completed"] = "tool.completed"
    data: Annotated[ToolSucceededData | ToolFailedData, Field(discriminator="status")]


class RunUsage(_Wire):
    """Consumo de uma resposta, não da sessão: soma de todas as chamadas ao modelo feitas nela."""

    model: NonEmpty | None  # None se nenhuma chamada chegou a acontecer
    model_calls: Annotated[int, Field(ge=0)]
    input_tokens: Annotated[int, Field(ge=0)]
    cached_input_tokens: Annotated[int, Field(ge=0)]  # parte da entrada lida do cache
    output_tokens: Annotated[int, Field(ge=0)]
    reasoning_tokens: Annotated[int, Field(ge=0)]  # parte da saída gasta em raciocínio
    cost_usd: Annotated[float, Field(ge=0)] | None  # None quando o preço não é conhecido


class RunCompletedData(_Wire):
    usage: RunUsage


class RunCompleted(_Wire):
    """Execução terminou com sucesso. Evento terminal."""

    type: Literal["run.completed"] = "run.completed"
    data: RunCompletedData


class RunFailedData(_Wire):
    message: NonEmpty
    usage: RunUsage  # opcional no contrato (o cliente sintetiza sem), mas o servidor sempre envia


class RunFailed(_Wire):
    """Execução falhou de forma fatal. Evento terminal."""

    type: Literal["run.failed"] = "run.failed"
    data: RunFailedData


ChatEvent = Annotated[
    RunStarted | TextDelta | ToolStarted | ToolCompleted | RunCompleted | RunFailed,
    Field(discriminator="type"),
]


# --- Saídas de ferramentas (o `output` de tool.completed) ----------------------


class WeatherReport(_Wire):
    """Saída de get_weather. A interface renderiza o card a partir destes dados."""

    city: NonEmpty
    temperature_c: float
    feels_like_c: float
    condition: Literal["sunny", "partly_cloudy", "cloudy", "rain", "storm"]
    condition_label: NonEmpty
    humidity_pct: Annotated[int, Field(ge=0, le=100)]
    wind_kmh: Annotated[float, Field(ge=0)]
    simulated: bool
