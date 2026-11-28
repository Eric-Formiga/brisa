import assert from "node:assert/strict";
import { test } from "node:test";
import type { ChatEvent, RunUsage } from "@chat/contract";
import { formatUsd } from "../src/lib/format";
import { chatReducer, initialChatState, type ChatState } from "../src/state/chat-reducer";
import { sessionUsage } from "../src/state/session-usage";

const usage = (overrides: Partial<RunUsage> = {}): RunUsage => ({
  model: "gpt-6-luna",
  modelCalls: 2,
  inputTokens: 467,
  cachedInputTokens: 0,
  outputTokens: 63,
  reasoningTokens: 0,
  costUsd: 0.0000782,
  ...overrides,
});

function answer(state: ChatState, id: string, terminal: ChatEvent): ChatState {
  state = chatReducer(state, { type: "submitted", userTurnId: `u-${id}`, assistantTurnId: id, text: "pergunta" });
  return chatReducer(state, { type: "received", assistantTurnId: id, event: terminal });
}

test("cada resposta guarda o consumo que veio no evento terminal", () => {
  const state = answer(initialChatState, "a1", { type: "run.completed", data: { usage: usage() } });
  const turn = state.turns[1];
  assert.equal(turn?.role === "assistant" && turn.usage?.inputTokens, 467);
});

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

test("valores muito pequenos não viram US$ 0,00", () => {
  assert.equal(formatUsd(0.0000782).replace(/\s/g, " "), "US$ 0,000078");
  assert.equal(formatUsd(1.5).replace(/\s/g, " "), "US$ 1,50");
});
