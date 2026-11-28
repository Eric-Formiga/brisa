// O cliente precisa SEMPRE terminar com um evento terminal, mesmo quando o
// servidor falha de formas diferentes. Testado com um fetch falso.

import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import type { ChatEvent } from "@chat/contract";
import { streamChat } from "../src/lib/chat-client";

const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

function respondWith(body: string | null, status = 200) {
  globalThis.fetch = async () =>
    new Response(body, { status, headers: { "Content-Type": "text/event-stream" } });
}

async function collect(): Promise<ChatEvent[]> {
  const events: ChatEvent[] = [];
  const request = { messages: [{ role: "user" as const, content: "Oi" }] };
  for await (const e of streamChat("http://api", request, new AbortController().signal)) events.push(e);
  return events;
}

test("stream normal termina no run.completed do servidor", async () => {
  respondWith('event: run.started\ndata: {"runId":"r"}\n\nevent: text.delta\ndata: {"text":"oi"}\n\nevent: run.completed\ndata: {"usage":{"model":"gpt-6-luna","modelCalls":1,"inputTokens":100,"cachedInputTokens":0,"outputTokens":20,"reasoningTokens":0,"costUsd":0.00002}}\n\n');
  const types = (await collect()).map((e) => e.type);
  assert.deepEqual(types, ["run.started", "text.delta", "run.completed"]);
});

test("conexão que cai sem evento terminal vira run.failed", async () => {
  respondWith('event: run.started\ndata: {"runId":"r"}\n\nevent: text.delta\ndata: {"text":"oi"}\n\n');
  assert.equal((await collect()).at(-1)?.type, "run.failed");
});

test("erro HTTP vira run.failed", async () => {
  respondWith('{"detail":"x"}', 422);
  const events = await collect();
  assert.equal(events.length, 1);
  assert.equal(events[0]?.type, "run.failed");
});

test("servidor fora do ar vira run.failed", async () => {
  globalThis.fetch = async () => {
    throw new TypeError("fetch failed");
  };
  assert.equal((await collect()).at(-1)?.type, "run.failed");
});

test("evento conhecido com payload fora do contrato vira run.failed", async () => {
  respondWith('event: run.started\ndata: {"runId":"r"}\n\nevent: text.delta\ndata: {"texto":"errado"}\n\n');
  const last = (await collect()).at(-1);
  assert.equal(last?.type, "run.failed");
});

test("evento desconhecido é ignorado (compatibilidade futura)", async () => {
  respondWith('event: run.started\ndata: {"runId":"r"}\n\nevent: novo.evento\ndata: {}\n\nevent: run.completed\ndata: {"usage":{"model":"gpt-6-luna","modelCalls":1,"inputTokens":100,"cachedInputTokens":0,"outputTokens":20,"reasoningTokens":0,"costUsd":0.00002}}\n\n');
  assert.deepEqual((await collect()).map((e) => e.type), ["run.started", "run.completed"]);
});
