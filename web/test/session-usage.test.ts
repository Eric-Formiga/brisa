import assert from "node:assert/strict";
import { test } from "node:test";
import type { ChatEvent } from "@chat/contract";
import { chatReducer, initialChatState, type ChatState } from "../src/state/chat-reducer";
import { sessionUsage } from "../src/state/session-usage";
import { usage } from "./fixtures";

function answer(state: ChatState, id: string, terminal: ChatEvent): ChatState {
  state = chatReducer(state, { type: "submitted", userTurnId: `u-${id}`, assistantTurnId: id, text: "pergunta" });
  return chatReducer(state, { type: "received", assistantTurnId: id, event: terminal });
}

test("a sessão soma todas as respostas, inclusive as que falharam", () => {
  let state = answer(initialChatState, "a1", { type: "run.completed", data: { usage: usage() } });
  state = answer(state, "a2", {
    type: "run.failed",
    data: { message: "falhou", usage: usage({ modelCalls: 1, inputTokens: 186, outputTokens: 19, costUsd: 0.0000281 }) },
  });
  state = answer(state, "a3", { type: "run.failed", data: { message: "sem conexão" } }); // sintetizado pelo cliente

  const total = sessionUsage(state.turns);
  assert.equal(total.responses, 2);
  assert.equal(total.modelCalls, 3);
  assert.equal(total.inputTokens, 467 + 186);
  assert.equal(total.outputTokens, 63 + 19);
  assert.ok(Math.abs(total.costUsd - (0.0000782 + 0.0000281)) < 1e-12);
  assert.equal(total.costIsPartial, false);
});

test("modelo sem preço conhecido marca o custo da sessão como parcial", () => {
  const state = answer(initialChatState, "a1", { type: "run.completed", data: { usage: usage({ costUsd: null }) } });
  assert.equal(sessionUsage(state.turns).costIsPartial, true);
});
