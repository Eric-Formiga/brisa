"""Tradução StreamEvent (LangChain) → ChatEvent: função pura, testada com dicts."""

from langchain_core.messages import AIMessageChunk, ToolMessage

from app.contract import TextDelta, ToolCompleted, ToolStarted
from app.events.map_event import TOOL_ERROR_MESSAGE, map_stream_event


def stream_event(event: str, name: str = "x", run_id: str = "r1", **data) -> dict:
    return {"event": event, "name": name, "run_id": run_id, "tags": [], "metadata": {}, "data": data}


# --- Texto -------------------------------------------------------------------


def test_text_chunk_becomes_text_delta():
    mapped = map_stream_event(stream_event("on_chat_model_stream", chunk=AIMessageChunk(content="Olá")))
    assert mapped == TextDelta(data={"text": "Olá"})


def test_content_blocks_are_flattened_to_text_and_reasoning_is_ignored():
    chunk = AIMessageChunk(
        content=[
            {"type": "reasoning", "summary": [{"type": "summary_text", "text": "pensando"}]},
            {"type": "text", "text": "em blocos"},
        ]
    )
    mapped = map_stream_event(stream_event("on_chat_model_stream", chunk=chunk))
    assert mapped == TextDelta(data={"text": "em blocos"})


def test_chunk_without_text_is_ignored():
    chunk = AIMessageChunk(content="", tool_call_chunks=[{"name": "f", "args": "{", "id": "1", "index": 0}])
    assert map_stream_event(stream_event("on_chat_model_stream", chunk=chunk)) is None


# --- Ferramentas -------------------------------------------------------------


def test_tool_start_becomes_tool_started_with_run_id_as_call_id():
    mapped = map_stream_event(stream_event("on_tool_start", name="get_weather", run_id="abc", input={"city": "Recife"}))
    assert mapped == ToolStarted(data={"call_id": "abc", "name": "get_weather", "input": {"city": "Recife"}})


def test_tool_end_uses_the_artifact_as_output():
    message = ToolMessage(content='{"city":"Recife"}', artifact={"city": "Recife"}, tool_call_id="c1")
    mapped = map_stream_event(stream_event("on_tool_end", name="get_weather", run_id="abc", output=message))
    assert mapped == ToolCompleted(
        data={"call_id": "abc", "name": "get_weather", "status": "success", "output": {"city": "Recife"}}
    )


def test_tool_end_without_artifact_falls_back_to_content():
    message = ToolMessage(content="texto puro", tool_call_id="c1")
    mapped = map_stream_event(stream_event("on_tool_end", run_id="abc", output=message))
    assert mapped.data.output == "texto puro"


def test_tool_error_becomes_failed_completion_without_internal_details():
    mapped = map_stream_event(stream_event("on_tool_error", name="get_weather", run_id="abc", error=RuntimeError("senha=123")))
    assert mapped == ToolCompleted(
        data={"call_id": "abc", "name": "get_weather", "status": "error", "error": TOOL_ERROR_MESSAGE}
    )


def test_unrelated_events_are_ignored():
    for name in ("on_chain_start", "on_chain_end", "on_chat_model_start", "on_chat_model_end"):
        assert map_stream_event(stream_event(name)) is None


def test_tool_end_with_error_message_becomes_failed_completion():
    # Ferramenta que trata o próprio erro (handle_tool_error) devolve uma ToolMessage de erro.
    message = ToolMessage(content="cidade inválida", tool_call_id="c1", status="error")
    mapped = map_stream_event(stream_event("on_tool_end", name="get_weather", run_id="abc", output=message))
    assert mapped == ToolCompleted(
        data={"call_id": "abc", "name": "get_weather", "status": "error", "error": TOOL_ERROR_MESSAGE}
    )
