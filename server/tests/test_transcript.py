"""Transcript: cada mensagem completa vai para a memória de longo prazo, numerada desde o início.

É o que permite reconstruir os turnos recentes (os que o resumo ainda não
cobre) quando o checkpoint expira.
"""

from helpers import collect, graph_with, new_thread
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.memory import InMemorySaver
from scripted_model import ScriptedChatModel, failing_model, tool_call

from app.agent.graph import SYSTEM_PROMPT
from app.agent.run_agent import run_agent
from app.memory.store import InMemoryMemoryStore, Summary
from app.memory.summarize import SummaryPolicy

ALWAYS = SummaryPolicy(trigger_tokens=1, keep_turns=1)


def kinds(memory: InMemoryMemoryStore, thread: str) -> list[tuple[int, str]]:
    return [(seq, data["type"]) for seq, data in sorted(memory.transcripts.get(thread, {}).items())]


def texts(model_input: list) -> list[str]:
    return [m.text for m in model_input if not isinstance(m, SystemMessage)]


# --- Gravação ---------------------------------------------------------------------


async def test_every_message_of_a_turn_is_recorded_in_order():
    model = ScriptedChatModel(
        responses=[tool_call("get_weather", city="Recife"), AIMessage("Em Recife faz sol."), AIMessage("De nada!")]
    )
    memory = InMemoryMemoryStore()
    graph, thread = graph_with(model, memory=memory), new_thread()

    await collect(run_agent(graph, thread, "Tempo em Recife?"))
    await collect(run_agent(graph, thread, "Obrigada"))

    assert kinds(memory, thread) == [(1, "human"), (2, "ai"), (3, "tool"), (4, "ai"), (5, "human"), (6, "ai")]
    recorded = await memory.transcript_after(thread, 0)
    assert recorded[1].tool_calls[0]["args"] == {"city": "Recife"}, "a mensagem volta inteira, não só o texto"


async def test_numbering_stays_contiguous_when_old_messages_are_summarized():
    model = ScriptedChatModel(
        responses=[
            AIMessage("Olá, Ana!"),
            AIMessage("A usuária se chama Ana."),
            AIMessage("Que bom!"),
            AIMessage("Ana mora em Recife."),
            AIMessage("Recife"),
        ]
    )
    memory = InMemoryMemoryStore()
    graph, thread = graph_with(model, memory=memory, summary_policy=ALWAYS), new_thread()

    for message in ["Meu nome é Ana", "Moro em Recife", "Onde eu moro?"]:
        await collect(run_agent(graph, thread, message))

    assert [seq for seq, _ in kinds(memory, thread)] == [1, 2, 3, 4, 5, 6]
    assert [m.text for m in await memory.transcript_after(thread, 0)] == [
        "Meu nome é Ana", "Olá, Ana!", "Moro em Recife", "Que bom!", "Onde eu moro?", "Recife",
    ]


async def test_question_is_recorded_even_when_the_model_fails():
    memory = InMemoryMemoryStore()
    graph, thread = graph_with(failing_model(after_chunks=1), memory=memory), new_thread()

    events = await collect(run_agent(graph, thread, "Tempo em Recife?"))

    assert events[-1].type == "run.failed"
    assert kinds(memory, thread) == [(1, "human")]


async def test_turn_after_a_failure_continues_the_numbering_without_gaps():
    memory, saver, thread = InMemoryMemoryStore(), InMemorySaver(), new_thread()
    # Mesmo checkpointer e mesma thread: só o modelo muda entre os turnos.
    failing = graph_with(failing_model(after_chunks=0), memory=memory, checkpointer=saver)
    working = graph_with(ScriptedChatModel(responses=[AIMessage("Agora foi.")]), memory=memory, checkpointer=saver)

    await collect(run_agent(failing, thread, "Tempo em Recife?"))
    await collect(run_agent(working, thread, "Tenta de novo"))

    assert kinds(memory, thread) == [(1, "human"), (2, "human"), (3, "ai")]


# --- Thread fria: reconstrução ---------------------------------------------------------


async def test_cold_thread_gets_the_summary_and_the_turns_it_does_not_cover():
    """O caso da viagem: o nome está no resumo; a viagem, só nos últimos turnos."""
    memory = InMemoryMemoryStore()
    model = ScriptedChatModel(
        responses=[
            AIMessage("Oi, Ana!"),  # turno 1
            AIMessage("Ana mora em Recife."),  # resumo no turno 2
            AIMessage("Boa viagem!"),  # turno 2
        ]
    )
    graph, thread = graph_with(model, memory=memory, summary_policy=ALWAYS), new_thread()
    await collect(run_agent(graph, thread, "Sou a Ana, de Recife"))
    await collect(run_agent(graph, thread, "Sexta vou para Salvador"))

    later = ScriptedChatModel(responses=[AIMessage("Salvador")])
    expired = graph_with(later, memory=memory, checkpointer=InMemorySaver())  # o Redis depois do TTL
    await collect(run_agent(expired, thread, "Para onde eu vou viajar?"))

    system = later.received[0][0].text
    assert "<resumo_da_conversa>\nAna mora em Recife.\n</resumo_da_conversa>" in system
    assert texts(later.received[0]) == ["Sexta vou para Salvador", "Boa viagem!", "Para onde eu vou viajar?"]


async def test_cold_thread_without_summary_gets_the_whole_conversation_back():
    memory = InMemoryMemoryStore()
    model = ScriptedChatModel(responses=[AIMessage("Oi, Ana!")])
    thread = new_thread()
    await collect(run_agent(graph_with(model, memory=memory), thread, "Meu nome é Ana"))

    later = ScriptedChatModel(responses=[AIMessage("Ana")])
    expired = graph_with(later, memory=memory, checkpointer=InMemorySaver())
    await collect(run_agent(expired, thread, "Qual o meu nome?"))

    assert later.received[0][0].text == SYSTEM_PROMPT
    assert texts(later.received[0]) == ["Meu nome é Ana", "Oi, Ana!", "Qual o meu nome?"]


async def test_rebuilt_thread_continues_numbering_and_state_where_it_stopped():
    memory, thread = InMemoryMemoryStore(), new_thread()
    await collect(run_agent(graph_with(ScriptedChatModel(responses=[AIMessage("Oi!")]), memory=memory), thread, "Oi"))

    expired = graph_with(ScriptedChatModel(responses=[AIMessage("Tudo.")]), memory=memory, checkpointer=InMemorySaver())
    await collect(run_agent(expired, thread, "Tudo bem?"))

    assert kinds(memory, thread) == [(1, "human"), (2, "ai"), (3, "human"), (4, "ai")]
    state = (await expired.aget_state({"configurable": {"thread_id": thread}})).values
    assert [m.text for m in state["messages"]] == ["Oi", "Oi!", "Tudo bem?", "Tudo."]
    assert state["transcript_seq"] == 4


async def test_rebuilt_thread_over_the_limit_is_summarized_in_the_same_turn():
    # Postgres como fica depois de dois turnos: seqs 1-2 cobertas pelo resumo, 3-4 a cauda.
    memory, thread = InMemoryMemoryStore(), new_thread()
    await memory.touch_session(thread, "Meu nome é Ana")
    await memory.save_summary(thread, Summary("A usuária se chama Ana.", messages_covered=2))
    await memory.append_transcript(
        thread,
        [
            (1, HumanMessage("Meu nome é Ana")),
            (2, AIMessage("Oi, Ana!")),
            (3, HumanMessage("Moro em Recife")),
            (4, AIMessage("Que bom!")),
        ],
    )

    model = ScriptedChatModel(responses=[AIMessage("A usuária se chama Ana e mora em Recife."), AIMessage("Recife")])
    graph = graph_with(model, memory=memory, checkpointer=InMemorySaver(), summary_policy=ALWAYS)
    await collect(run_agent(graph, thread, "Onde eu moro?"))

    summarizer_input = model.received[0][1].text
    assert "<resumo_anterior>\nA usuária se chama Ana.\n</resumo_anterior>" in summarizer_input
    assert "Usuário: Moro em Recife" in summarizer_input
    assert texts(model.received[1]) == ["Onde eu moro?"]
    assert await memory.latest_summary(thread) == Summary("A usuária se chama Ana e mora em Recife.", 4)
    assert [seq for seq, _ in kinds(memory, thread)] == [1, 2, 3, 4, 5, 6]
