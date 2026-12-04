"""Modelo de teste que segue um roteiro de respostas, transmitindo-as como o real.

Os fakes do langchain_core não transmitem tool_calls (o GenericFakeChatModel
falha com "No generations found in stream" quando a mensagem só tem
tool_calls). Este transmite o texto palavra a palavra e as chamadas de
ferramenta como tool_call_chunks, o que exercita o mesmo caminho do grafo que
o ChatOpenAI.
"""

import json
import re
from collections.abc import Iterator
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import PrivateAttr


class ScriptedChatModel(BaseChatModel):
    responses: list[AIMessage]
    fail_after_chunks: int | None = None  # simula falha do provedor no meio do stream
    model: str = "gpt-6-luna"  # vira ls_model_name nos eventos, como no ChatOpenAI
    _cursor: int = PrivateAttr(default=0)
    # O que o modelo recebeu em cada chamada, em ordem: é por aqui que os testes
    # de memória verificam o histórico que chegou ao modelo.
    _received: list[list[BaseMessage]] = PrivateAttr(default_factory=list)

    @property
    def received(self) -> list[list[BaseMessage]]:
        return self._received

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedChatModel":
        return self  # o roteiro já sabe quais ferramentas chamar

    def _next(self, messages: list[BaseMessage]) -> AIMessage:
        self._received.append(list(messages))
        message = self.responses[self._cursor]
        self._cursor += 1
        return message

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next(messages))])

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        message = self._next(messages)
        # Divide depois de cada espaço, que fica grudado na palavra anterior ("Olá! ", "Como "),
        # como os tokens de um modelo real.
        chunks = [AIMessageChunk(content=piece) for piece in re.split(r"(?<=\s)", str(message.content)) if piece]
        if message.tool_calls:
            chunks.append(
                AIMessageChunk(
                    content="",
                    tool_call_chunks=[
                        {"name": call["name"], "args": json.dumps(call["args"]), "id": call["id"], "index": i}
                        for i, call in enumerate(message.tool_calls)
                    ],
                )
            )
        if message.usage_metadata:
            # Como no provedor real: o consumo chega no último pedaço do stream.
            chunks.append(AIMessageChunk(content="", usage_metadata=message.usage_metadata))
        # Sem on_llm_new_token aqui: no astream_events v2 o BaseChatModel chama _stream sem
        # run_manager e emite o token ele mesmo.
        for index, message_chunk in enumerate(chunks):
            if index == self.fail_after_chunks:
                raise RuntimeError("falha simulada do modelo")
            yield ChatGenerationChunk(message=message_chunk)


# --- Fábricas de roteiro -----------------------------------------------------


def text_model(reply: str) -> ScriptedChatModel:
    """Modelo que só responde texto, transmitido palavra a palavra."""
    return ScriptedChatModel(responses=[AIMessage(reply)])


def failing_model(after_chunks: int) -> ScriptedChatModel:
    """Modelo que transmite alguns pedaços e então falha."""
    return ScriptedChatModel(
        responses=[AIMessage("resposta que vai ser interrompida no meio")],
        fail_after_chunks=after_chunks,
    )


def tool_call(name: str, *, text: str = "", call_id: str = "call_1", **args: Any) -> AIMessage:
    """Resposta do modelo que (opcionalmente) fala algo e pede uma ferramenta."""
    return AIMessage(content=text, tool_calls=[{"name": name, "args": args, "id": call_id}])


def usage_metadata(input_tokens: int, output_tokens: int, *, cached: int = 0, reasoning: int = 0) -> dict:
    """usage_metadata no formato que o ChatOpenAI devolve."""
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "input_token_details": {"cache_read": cached},
        "output_token_details": {"reasoning": reasoning},
    }
