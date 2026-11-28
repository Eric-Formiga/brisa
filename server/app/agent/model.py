"""Cria o modelo de chat e traduz os erros do provedor de LLM para o usuário.

Os preços por modelo do provedor ficam em pricing.py.
"""

import openai
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from app.config import Settings


def create_chat_model(settings: Settings) -> BaseChatModel:
    # Não é preciso `streaming=True`: dentro de astream_events o LangChain
    # transmite os tokens de `ainvoke` automaticamente.
    return ChatOpenAI(
        model=settings.openai_model,
        api_key=settings.openai_api_key,
        # Esforço de raciocínio: menos esforço = primeiro token mais cedo e menos
        # tokens de saída cobrados. Passar `reasoning` também faz o ChatOpenAI
        # usar a Responses API, exigida para tool calling nos modelos gpt-6.
        reasoning={"effort": settings.openai_reasoning_effort},
    )


def describe_model_error(error: Exception) -> str:
    """Mensagem segura para o usuário. O detalhe técnico fica só no log do servidor."""
    if isinstance(error, openai.AuthenticationError):
        return "Chave da OpenAI inválida. Confira OPENAI_API_KEY no .env."
    if isinstance(error, openai.NotFoundError):
        return "Modelo não encontrado. Confira OPENAI_MODEL no .env."
    if isinstance(error, openai.RateLimitError):
        return "Limite de uso da OpenAI atingido. Tente novamente em instantes."
    if isinstance(error, openai.APIConnectionError):
        return "Não foi possível falar com a OpenAI (falha de rede)."
    return "Não foi possível gerar a resposta. Veja o log do servidor."
