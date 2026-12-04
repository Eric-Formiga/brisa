import assert from "node:assert/strict";
import { test } from "node:test";
import { ChatRequestSchema, MAX_MESSAGE_CHARS } from "@chat/contract";
import { toChatRequest } from "../src/state/chat-request";

const THREAD = "3f12ca05-1c39-49d9-ae5a-e5e8da450fbc";

test("o pedido leva só a conversa e a mensagem nova, sem histórico", () => {
  const request = toChatRequest(THREAD, "Qual o meu nome?");

  assert.deepEqual(request, { threadId: THREAD, message: "Qual o meu nome?" });
  assert.ok(ChatRequestSchema.safeParse(request).success);
});

test("mensagem acima do limite do contrato é cortada no limite", () => {
  const { message } = toChatRequest(THREAD, "a".repeat(MAX_MESSAGE_CHARS + 10));
  assert.equal(message.length, MAX_MESSAGE_CHARS);
});
