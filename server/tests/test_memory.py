"""Memória de curto prazo: o histórico de cada thread fica no checkpointer, não no pedido."""

import httpx
from helpers import collect, graph_with, new_thread
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from scripted_model import ScriptedChatModel, tool_call

from app.agent.graph import INTERRUPTED_TOOL_RESULT, close_dangling_tool_calls
from app.agent.run_agent import run_agent
from app.main import build_app


def conversation(model_input: list) -> list[tuple[str, str]]:
    """O que chegou ao modelo, sem o system prompt: [(tipo, texto)]."""
    return [(m.type, m.content) for m in model_input if not isinstance(m, SystemMessage)]


def two_replies() -> ScriptedChatModel:
    return ScriptedChatModel(responses=[AIMessage("Olá, Ana!"), AIMessage("Ana")])


async def test_same_thread_remembers_the_previous_turn():
    model = two_replies()
    graph, thread = graph_with(model), new_thread()

    await collect(run_agent(graph, thread, "Meu nome é Ana"))
    await collect(run_agent(graph, thread, "Qual o meu nome?"))

    # O pedido levou só "Qual o meu nome?"; o resto veio do checkpointer.
    assert conversation(model.received[1]) == [
        ("human", "Meu nome é Ana"),
        ("ai", "Olá, Ana!"),
        ("human", "Qual o meu nome?"),
    ]


async def test_another_thread_does_not_see_the_conversation():
    model = two_replies()
    graph = graph_with(model)

    await collect(run_agent(graph, new_thread(), "Meu nome é Ana"))
    await collect(run_agent(graph, new_thread(), "Qual o meu nome?"))

    assert conversation(model.received[1]) == [("human", "Qual o meu nome?")]


async def test_http_requests_with_the_same_thread_id_share_the_history():
    model = two_replies()
    app = build_app(graph_with(model), web_origin="http://localhost:3000")
    thread = new_thread()

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for message in ["Meu nome é Ana", "Qual o meu nome?"]:
            response = await client.post("/api/chat", json={"threadId": thread, "message": message})
            assert response.status_code == 200

    assert [text for _, text in conversation(model.received[1])] == ["Meu nome é Ana", "Olá, Ana!", "Qual o meu nome?"]


# --- Rodada interrompida no meio ------------------------------------------------


def test_orphan_tool_call_gets_a_synthetic_answer_right_after_it():
    asked = tool_call("get_weather", city="Recife", call_id="c1")
    history = [HumanMessage("Tempo em Recife?"), asked, HumanMessage("E aí?")]

    closed = close_dangling_tool_calls(history)

    assert closed[:2] == history[:2] and closed[-1] == history[-1]
    synthetic = closed[2]
    assert isinstance(synthetic, ToolMessage)
    assert (synthetic.tool_call_id, synthetic.status, synthetic.content) == ("c1", "error", INTERRUPTED_TOOL_RESULT)


def test_answered_tool_calls_are_left_alone():
    history = [
        HumanMessage("Tempo em Recife?"),
        tool_call("get_weather", city="Recife", call_id="c1"),
        ToolMessage("{}", tool_call_id="c1"),
        AIMessage("Faz sol."),
    ]
    assert close_dangling_tool_calls(history) == history


async def test_conversation_continues_after_a_round_cut_between_agent_and_tools():
    # Estado salvo como fica quando o cliente fecha a aba durante a ferramenta:
    # o pedido de ferramenta está no histórico, a resposta dela não.
    model = ScriptedChatModel(responses=[AIMessage("Desculpe, vamos de novo.")])
    graph, thread = graph_with(model), new_thread()
    config = {"configurable": {"thread_id": thread}}
    await graph.aupdate_state(
        config,
        {"messages": [HumanMessage("Tempo em Recife?"), tool_call("get_weather", city="Recife", call_id="c1")]},
        as_node="agent",
    )

    events = await collect(run_agent(graph, thread, "Oi?"))

    assert events[-1].type == "run.completed"
    sent = conversation(model.received[0])
    assert sent[2] == ("tool", INTERRUPTED_TOOL_RESULT), "o modelo recebe o pedido órfão já respondido"
    # O estado salvo não foi reescrito: a resposta sintética só existe no que vai ao modelo.
    saved = (await graph.aget_state(config)).values["messages"]
    assert not any(isinstance(m, ToolMessage) for m in saved)
