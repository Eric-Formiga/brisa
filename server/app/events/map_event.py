"""Tradução: evento do LangChain (astream_events v2) → evento do contrato.

Função pura, sem I/O: recebe um StreamEvent e devolve um ChatEvent, ou None
quando o evento não interessa à interface (on_chain_*, on_chat_model_start...).
Os eventos de ciclo de vida (run.started/completed/failed) não saem daqui:
quem os emite é run_agent, que sabe quando a execução começa e termina.
"""

from typing import Any

from langchain_core.messages import ToolMessage
from langchain_core.runnables.schema import StreamEvent

from app.contract import (
    ChatEvent,
    TextDelta,
    TextDeltaData,
    ToolCompleted,
    ToolFailedData,
    ToolStarted,
    ToolStartedData,
    ToolSucceededData,
)
from app.memory.summarize import SUMMARY_TAG

TOOL_ERROR_MESSAGE = "A ferramenta falhou ao executar."


def map_stream_event(event: StreamEvent) -> ChatEvent | None:
    if SUMMARY_TAG in event.get("tags", []):
        # A chamada que compacta a conversa também transmite tokens, mas o resumo
        # é interno: vai para o system prompt, não para a tela. (O consumo dela
        # continua contado em usage.py: é custo desta resposta.)
        return None
    data = event["data"]
    # O run_id de uma execução de ferramenta é o mesmo no start e no end/error,
    # então serve como callId para ligar os dois eventos.
    call_id, name = event["run_id"], event["name"]

    match event["event"]:
        case "on_chat_model_stream":
            text = _text_of(data.get("chunk"))
            # Chunks que só carregam pedaços de tool_call vêm sem texto: ignorados.
            return TextDelta(data=TextDeltaData(text=text)) if text else None

        case "on_tool_start":
            return ToolStarted(
                data=ToolStartedData(call_id=call_id, name=name, input=_as_dict(data.get("input")))
            )

        case "on_tool_end":
            output = data.get("output")
            # Só ferramenta com handle_tool_error próprio cai aqui; exceção e validação vêm como on_tool_error.
            if isinstance(output, ToolMessage) and output.status == "error":
                return _tool_failed(call_id, name)
            return ToolCompleted(
                data=ToolSucceededData(call_id=call_id, name=name, output=_tool_output(output))
            )

        case "on_tool_error":
            # O detalhe da exceção não vai para a interface (pode expor internos);
            # run_agent registra no log do servidor.
            return _tool_failed(call_id, name)

        case _:
            return None


def _tool_failed(call_id: str, name: str) -> ToolCompleted:
    return ToolCompleted(data=ToolFailedData(call_id=call_id, name=name, error=TOOL_ERROR_MESSAGE))


def _text_of(chunk: Any) -> str:
    # `.text` junta só os blocos de texto, tanto de conteúdo string quanto de
    # lista de blocos (Responses API), e ignora blocos de raciocínio.
    text = getattr(chunk, "text", "")
    return text if isinstance(text, str) else ""


def _tool_output(output: Any) -> Any:
    # Ferramentas com response_format="content_and_artifact" põem os dados
    # estruturados no artifact; as demais só têm content.
    if isinstance(output, ToolMessage):
        return output.artifact if output.artifact is not None else output.content
    return output


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {"input": value}
