"""Topologia do agente. Só sabe montar o grafo: não conhece HTTP nem SSE.

    START → agent ──tem tool_calls?──sim──→ tools ──→ agent
                         └──não──→ END

O laço agent ⇄ tools se repete até o modelo responder sem pedir ferramenta.
"""

from collections.abc import Sequence

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage
from langchain_core.tools import BaseTool
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, tools_condition

SYSTEM_PROMPT = (
    "Você é a Brisa, uma assistente prestativa. "
    "Responda sempre em português, de forma breve e clara, em texto simples (sem Markdown). "
    "Para perguntas sobre o tempo ou o clima de uma cidade, use a ferramenta get_weather "
    "e baseie a resposta somente nos dados que ela retornar; nunca invente dados de clima. "
    "Se a pergunta for sobre clima e a cidade não for informada, pergunte qual é."
)


def build_agent_graph(model: BaseChatModel, tools: Sequence[BaseTool]) -> CompiledStateGraph:
    """Recebe modelo e ferramentas por parâmetro: em produção os reais, nos testes fakes."""
    model_with_tools = model.bind_tools(tools)

    async def call_model(state: MessagesState) -> dict:
        # O reducer de MessagesState anexa a resposta à lista em vez de substituí-la:
        # por isso basta devolver só a mensagem nova.
        response = await model_with_tools.ainvoke([SystemMessage(SYSTEM_PROMPT), *state["messages"]])
        return {"messages": [response]}

    builder = StateGraph(MessagesState)
    builder.add_node("agent", call_model)
    # O nó precisa se chamar "tools": tools_condition desvia para esse nome literal.
    # handle_tool_errors=True: exceção na ferramenta vira ToolMessage de erro e o
    # modelo continua. O padrão do ToolNode deixaria a exceção derrubar o grafo.
    builder.add_node("tools", ToolNode(tools, handle_tool_errors=True))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition)  # → "tools" ou END
    builder.add_edge("tools", "agent")
    return builder.compile()
