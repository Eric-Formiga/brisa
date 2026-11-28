import assert from "node:assert/strict";
import { test } from "node:test";
import type { ChatEvent } from "@chat/contract";
import {
  chatReducer,
  initialChatState,
  toChatHistory,
  type AssistantTurn,
  type ChatState,
} from "../src/state/chat-reducer";

function run(events: ChatEvent[]): AssistantTurn {
  let state: ChatState = chatReducer(initialChatState, {
    type: "submitted",
    userTurnId: "u1",
    assistantTurnId: "a1",
    text: "Oi",
  });
  for (const event of events) state = chatReducer(state, { type: "received", assistantTurnId: "a1", event });
  return state.turns[1] as AssistantTurn;
}

const started: ChatEvent = { type: "run.started", data: { runId: "r1" } };
const delta = (text: string): ChatEvent => ({ type: "text.delta", data: { text } });
const usage = { model: "gpt-6-luna", modelCalls: 1, inputTokens: 100, cachedInputTokens: 0, outputTokens: 20, reasoningTokens: 0, costUsd: 0.00002 };
const completed: ChatEvent = { type: "run.completed", data: { usage } };

test("deltas consecutivos se juntam em uma única parte de texto", () => {
  const turn = run([started, delta("Olá"), delta(", tudo"), delta(" bem?"), completed]);
  assert.equal(turn.status, "done");
  assert.deepEqual(turn.parts, [{ kind: "text", text: "Olá, tudo bem?" }]);
});

test("texto → ferramenta → texto gera três partes, na ordem", () => {
  const turn = run([
    started,
    delta("Vou verificar."),
    { type: "tool.started", data: { callId: "c1", name: "get_weather", input: { city: "Recife" } } },
    { type: "tool.completed", data: { callId: "c1", name: "get_weather", status: "success", output: { tempC: 29 } } },
    delta("Faz 29 °C."),
    completed,
  ]);
  assert.deepEqual(
    turn.parts.map((p) => p.kind),
    ["text", "tool", "text"],
  );
  assert.deepEqual(turn.parts[1], {
    kind: "tool",
    callId: "c1",
    name: "get_weather",
    input: { city: "Recife" },
    status: "success",
    output: { tempC: 29 },
  });
});

test("run.failed encerra o carregamento e marca ferramenta pendente como erro", () => {
  const turn = run([
    started,
    { type: "tool.started", data: { callId: "c1", name: "get_weather", input: {} } },
    { type: "run.failed", data: { message: "Falhou." } },
  ]);
  assert.equal(turn.status, "error");
  assert.equal(turn.error, "Falhou.");
  assert.equal(turn.parts[0]?.kind === "tool" && turn.parts[0].status, "error");
});

test("eventos depois do terminal são ignorados", () => {
  const turn = run([started, delta("fim"), completed, delta(" extra")]);
  assert.deepEqual(turn.parts, [{ kind: "text", text: "fim" }]);
});

test("histórico enviado ao servidor leva só texto de respostas concluídas", () => {
  let state = chatReducer(initialChatState, { type: "submitted", userTurnId: "u1", assistantTurnId: "a1", text: "Oi" });
  for (const event of [started, delta("Olá!"), completed]) {
    state = chatReducer(state, { type: "received", assistantTurnId: "a1", event });
  }
  state = chatReducer(state, { type: "submitted", userTurnId: "u2", assistantTurnId: "a2", text: "E aí?" });
  state = chatReducer(state, { type: "received", assistantTurnId: "a2", event: { type: "run.failed", data: { message: "x" } } });

  assert.deepEqual(toChatHistory(state.turns), [
    { role: "user", content: "Oi" },
    { role: "assistant", content: "Olá!" },
    { role: "user", content: "E aí?" },
  ]);
});
