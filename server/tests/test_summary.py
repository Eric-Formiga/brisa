"""Memória de longo prazo: compactação em resumo, resumo no system prompt e thread fria.

Com SummaryPolicy(trigger_tokens=1, keep_turns=1), qualquer conversa com mais
de um turno é compactada: no começo de cada turno, tudo antes da pergunta
atual vira resumo. A chamada de sumarização consome uma resposta do roteiro do
modelo, antes da resposta do agente.
"""

from helpers import collect, graph_with, new_thread
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from scripted_model import ScriptedChatModel, tool_call

from app.agent.graph import SYSTEM_PROMPT
from app.agent.run_agent import run_agent
from app.contract import RunCompleted, TextDelta
from app.memory.store import TITLE_MAX_CHARS, InMemoryMemoryStore, Summary
from app.memory.summarize import SUMMARIZE_PROMPT, SummaryPolicy

ALWAYS = SummaryPolicy(trigger_tokens=1, keep_turns=1)


def system_prompt(model_input: list) -> str:
    return str(model_input[0].content)


def conversation(model_input: list) -> list[str]:
    return [str(m.text) for m in model_input if not isinstance(m, SystemMessage)]


async def state_of(graph, thread: str) -> dict:
    return (await graph.aget_state({"configurable": {"thread_id": thread}})).values


# --- Abaixo do limite ---------------------------------------------------------------


async def test_short_conversation_is_not_summarized():
    model = ScriptedChatModel(responses=[AIMessage("Olá, Ana!"), AIMessage("Ana")])
    memory = InMemoryMemoryStore()
    graph, thread = graph_with(model, memory=memory), new_thread()

    await collect(run_agent(graph, thread, "Meu nome é Ana"))
    await collect(run_agent(graph, thread, "Qual o meu nome?"))

    assert len(model.received) == 2, "só as duas respostas do agente; nenhuma chamada de resumo"
    assert system_prompt(model.received[1]) == SYSTEM_PROMPT
    assert await memory.latest_summary(thread) is None


# --- Compactação --------------------------------------------------------------------


def ana_model() -> ScriptedChatModel:
    return ScriptedChatModel(
        responses=[
            AIMessage("Olá, Ana!"),  # turno 1: agente
            AIMessage("A usuária se chama Ana."),  # turno 2: resumo
            AIMessage("Ana"),  # turno 2: agente
        ]
    )


async def test_old_messages_become_a_summary_in_the_system_prompt():
    model, memory = ana_model(), InMemoryMemoryStore()
    graph, thread = graph_with(model, memory=memory, summary_policy=ALWAYS), new_thread()

    await collect(run_agent(graph, thread, "Meu nome é Ana"))
    await collect(run_agent(graph, thread, "Qual o meu nome?"))

    summarizer_input, agent_input = model.received[1], model.received[2]
    # O resumidor recebe o prompt de compactação e a conversa antiga, delimitada.
    assert system_prompt(summarizer_input) == SUMMARIZE_PROMPT
    assert "<conversa>\nUsuário: Meu nome é Ana\nBrisa: Olá, Ana!\n</conversa>" in summarizer_input[1].text
    # O agente recebe o resumo no system prompt e, no histórico, só a pergunta atual.
    assert "<resumo_da_conversa>\nA usuária se chama Ana.\n</resumo_da_conversa>" in system_prompt(agent_input)
    assert conversation(agent_input) == ["Qual o meu nome?"]


async def test_summarized_messages_leave_the_saved_state():
    model = ana_model()
    graph, thread = graph_with(model, summary_policy=ALWAYS), new_thread()

    await collect(run_agent(graph, thread, "Meu nome é Ana"))
    await collect(run_agent(graph, thread, "Qual o meu nome?"))

    state = await state_of(graph, thread)
    assert [m.text for m in state["messages"]] == ["Qual o meu nome?", "Ana"]
    assert state["summary"] == "A usuária se chama Ana."
    assert state["summarized_messages"] == 2


async def test_summary_is_saved_in_the_long_term_memory():
    model, memory = ana_model(), InMemoryMemoryStore()
    graph, thread = graph_with(model, memory=memory, summary_policy=ALWAYS), new_thread()

    await collect(run_agent(graph, thread, "Meu nome é Ana"))
    await collect(run_agent(graph, thread, "Qual o meu nome?"))

    assert await memory.latest_summary(thread) == Summary("A usuária se chama Ana.", messages_covered=2)


async def test_summary_text_never_reaches_the_chat_but_its_cost_does():
    model = ana_model()
    graph, thread = graph_with(model, summary_policy=ALWAYS), new_thread()
    await collect(run_agent(graph, thread, "Meu nome é Ana"))

    events = await collect(run_agent(graph, thread, "Qual o meu nome?"))

    assert "".join(e.data.text for e in events if isinstance(e, TextDelta)) == "Ana"
    completed = events[-1]
    assert isinstance(completed, RunCompleted)
    assert completed.data.usage.model_calls == 2, "o resumo é uma chamada ao modelo desta resposta"


async def test_next_summary_builds_on_the_previous_one_and_both_are_kept():
    model = ScriptedChatModel(
        responses=[
            AIMessage("Olá, Ana!"),
            AIMessage("A usuária se chama Ana."),
            AIMessage("Que bom!"),
            AIMessage("A usuária se chama Ana e mora em Recife."),
            AIMessage("Recife"),
        ]
    )
    memory = InMemoryMemoryStore()
    graph, thread = graph_with(model, memory=memory, summary_policy=ALWAYS), new_thread()

    for message in ["Meu nome é Ana", "Moro em Recife", "Onde eu moro?"]:
        await collect(run_agent(graph, thread, message))

    second_summarizer_input = model.received[3][1].text
    assert "<resumo_anterior>\nA usuária se chama Ana.\n</resumo_anterior>" in second_summarizer_input
    assert "Usuário: Moro em Recife" in second_summarizer_input
    assert "Meu nome é Ana" not in second_summarizer_input, "o que já foi resumido não volta"
    assert memory.summaries[thread] == [
        Summary("A usuária se chama Ana.", messages_covered=2),
        Summary("A usuária se chama Ana e mora em Recife.", messages_covered=4),
    ]


async def test_cut_never_separates_a_tool_call_from_its_result():
    model = ScriptedChatModel(
        responses=[
            tool_call("get_weather", city="Recife"),
            AIMessage("Em Recife faz sol."),
            AIMessage("A usuária perguntou o clima de Recife: sol."),
            AIMessage("De nada!"),
        ]
    )
    graph, thread = graph_with(model, summary_policy=ALWAYS), new_thread()

    await collect(run_agent(graph, thread, "Tempo em Recife?"))
    await collect(run_agent(graph, thread, "Obrigada"))

    summarizer_input = model.received[2][1].text
    assert "Brisa consultou get_weather({'city': 'Recife'})" in summarizer_input
    assert "Resultado de get_weather:" in summarizer_input
    remaining = (await state_of(graph, thread))["messages"]
    assert isinstance(remaining[0], HumanMessage)
    assert not any(isinstance(m, ToolMessage) for m in remaining)


# --- Thread fria: o checkpoint expirou ----------------------------------------------


async def test_cold_thread_is_rebuilt_from_the_stored_summary():
    memory, thread = InMemoryMemoryStore(), new_thread()
    await memory.touch_session(thread, "Meu nome é Ana")
    await memory.save_summary(thread, Summary("A usuária se chama Ana.", messages_covered=4))
    model = ScriptedChatModel(responses=[AIMessage("Ana")])
    # Checkpointer vazio: é como o Redis fica depois do TTL.
    graph = graph_with(model, memory=memory, checkpointer=InMemorySaver())

    await collect(run_agent(graph, thread, "Qual o meu nome?"))

    assert "A usuária se chama Ana." in system_prompt(model.received[0])
    state = await state_of(graph, thread)
    assert (state["summary"], state["summarized_messages"]) == ("A usuária se chama Ana.", 4)


async def test_new_thread_without_summary_starts_with_the_plain_prompt():
    model = ScriptedChatModel(responses=[AIMessage("Oi!")])
    await collect(run_agent(graph_with(model), new_thread(), "Oi"))
    assert system_prompt(model.received[0]) == SYSTEM_PROMPT


# --- Sessão (Session Registry) ------------------------------------------------------


async def test_session_is_created_on_the_first_message_and_touched_on_the_next():
    model = ScriptedChatModel(responses=[AIMessage("Olá!"), AIMessage("Sol.")])
    memory = InMemoryMemoryStore()
    graph, thread = graph_with(model, memory=memory), new_thread()

    await collect(run_agent(graph, thread, "Como está o tempo em Recife?"))
    first = await memory.get_session(thread)
    await collect(run_agent(graph, thread, "E amanhã?"))
    second = await memory.get_session(thread)

    assert (first.title, first.platform) == ("Como está o tempo em Recife?", "web")
    assert second.title == first.title, "o título vem da primeira mensagem e não muda"
    assert second.created_at == first.created_at
    assert second.last_used_at >= first.last_used_at


async def test_long_first_message_becomes_a_short_title():
    memory, thread = InMemoryMemoryStore(), new_thread()
    await memory.touch_session(thread, "palavra " * 50)
    title = (await memory.get_session(thread)).title
    assert len(title) == TITLE_MAX_CHARS and title.endswith("…")
