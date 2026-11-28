import assert from "node:assert/strict";
import { test } from "node:test";
import type { ChatEvent } from "@chat/contract";
import {
  chatReducer,
  initialChatState,
  type AssistantTurn,
  type ChatState,
} from "../src/state/chat-reducer";
import { usage } from "./fixtures";

/** Envia uma pergunta e aplica os eventos à resposta; devolve a resposta. */
function replay(events: ChatEvent[]): AssistantTurn {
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
const completed: ChatEvent = { type: "run.completed", data: { usage: usage() } };

test("deltas consecutivos se juntam em uma única parte de texto", () => {
  const turn = replay([started, delta("Olá"), delta(", tudo"), delta(" bem?"), completed]);
  assert.equal(turn.status, "completed");
  assert.deepEqual(turn.parts, [{ kind: "text", text: "Olá, tudo bem?" }]);
});

test("texto → ferramenta → texto gera três partes, na ordem", () => {
  const turn = replay([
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
  const turn = replay([
    started,
    { type: "tool.started", data: { callId: "c1", name: "get_weather", input: {} } },
    { type: "run.failed", data: { message: "Falhou." } },
  ]);
  assert.equal(turn.status, "failed");
  assert.equal(turn.error, "Falhou.");
  const tool = turn.parts[0];
  assert.ok(tool?.kind === "tool");
  assert.equal(tool.status, "error");
});

test("eventos depois do terminal são ignorados", () => {
  const turn = replay([started, delta("fim"), completed, delta(" extra")]);
  assert.deepEqual(turn.parts, [{ kind: "text", text: "fim" }]);
});

test("cada resposta guarda o consumo que veio no evento terminal", () => {
  const turn = replay([started, completed]);
  assert.deepEqual(turn.usage, usage());
});
