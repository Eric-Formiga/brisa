import assert from "node:assert/strict";
import { test } from "node:test";
import { toChatRequest } from "../src/state/chat-history";
import type { AssistantPart, AssistantTurn, Turn, UserTurn } from "../src/state/chat-reducer";

const question = (id: string, text: string): UserTurn => ({ id, role: "user", text });

const answer = (
  id: string,
  parts: AssistantPart[],
  status: AssistantTurn["status"] = "completed",
): AssistantTurn => ({ id, role: "assistant", parts, status });

test("histórico enviado ao servidor leva só texto de respostas concluídas", () => {
  const turns: Turn[] = [
    question("u1", "Oi"),
    answer("a1", [
      { kind: "text", text: "Olá! " },
      { kind: "tool", callId: "c1", name: "get_weather", input: {}, status: "success", output: {} },
      { kind: "text", text: "Tudo bem?" },
    ]),
    question("u2", "E aí?"),
    answer("a2", [{ kind: "text", text: "Resposta pela met" }], "failed"),
  ];

  assert.deepEqual(toChatRequest(turns, "Tenta de novo").messages, [
    { role: "user", content: "Oi" },
    { role: "assistant", content: "Olá! Tudo bem?" },
    { role: "user", content: "E aí?" },
    { role: "user", content: "Tenta de novo" },
  ]);
});

test("o pedido leva no máximo 20 mensagens, já contando a pergunta nova", () => {
  const turns: Turn[] = Array.from({ length: 15 }, (_, i) => [
    question(`u${i}`, `pergunta ${i}`),
    answer(`a${i}`, [{ kind: "text", text: `resposta ${i}` }]),
  ]).flat();

  const { messages } = toChatRequest(turns, "nova");
  assert.equal(messages.length, 20);
  assert.deepEqual(messages.at(-1), { role: "user", content: "nova" });
  assert.deepEqual(messages[0], { role: "assistant", content: "resposta 5" }); // as 11 mais antigas saem
});
