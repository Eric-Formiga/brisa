// O cliente precisa terminar com um evento terminal mesmo quando o servidor
// falha de formas diferentes. Testado com um fetch falso.

import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import type { ChatEvent } from "@chat/contract";
import { streamChat } from "../src/lib/chat-client";
import { sseFrame, usage } from "./fixtures";

const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

function respondWith(body: string | null, status = 200, headers: Record<string, string> = {}) {
  globalThis.fetch = async () =>
    new Response(body, { status, headers: { "Content-Type": "text/event-stream", ...headers } });
}

const runStarted = sseFrame("run.started", { runId: "r" });
const textDelta = sseFrame("text.delta", { text: "oi" });
const runCompleted = sseFrame("run.completed", { usage: usage() });

async function collect(): Promise<ChatEvent[]> {
  const events: ChatEvent[] = [];
  const request = { threadId: "3f12ca05-1c39-49d9-ae5a-e5e8da450fbc", message: "Oi" };
  for await (const e of streamChat("http://api", request, new AbortController().signal)) events.push(e);
  return events;
}

test("stream normal termina no run.completed do servidor", async () => {
  respondWith(runStarted + textDelta + runCompleted);
  const types = (await collect()).map((e) => e.type);
  assert.deepEqual(types, ["run.started", "text.delta", "run.completed"]);
});

test("conexão que cai sem evento terminal vira run.failed", async () => {
  respondWith(runStarted + textDelta);
  assert.equal((await collect()).at(-1)?.type, "run.failed");
});

test("erro HTTP vira run.failed", async () => {
  respondWith(JSON.stringify({ detail: "x" }), 422);
  const events = await collect();
  assert.equal(events.length, 1);
  assert.equal(events[0]?.type, "run.failed");
});

test("limite de perguntas (429) diz quanto tempo esperar", async () => {
  respondWith(JSON.stringify({ detail: "limite" }), 429, { "Retry-After": "570" });
  const [event] = await collect();
  assert.ok(event?.type === "run.failed");
  assert.equal(event.data.message, "Você atingiu o limite de perguntas. Tente de novo em 10 min.");
});

test("429 sem Retry-After pede para tentar mais tarde", async () => {
  respondWith(JSON.stringify({ detail: "limite" }), 429);
  const [event] = await collect();
  assert.ok(event?.type === "run.failed");
  assert.equal(event.data.message, "Você atingiu o limite de perguntas. Tente de novo mais tarde.");
});

test("servidor fora do ar vira run.failed", async () => {
  globalThis.fetch = async () => {
    throw new TypeError("fetch failed");
  };
  assert.equal((await collect()).at(-1)?.type, "run.failed");
});

test("evento conhecido com payload fora do contrato vira run.failed", async () => {
  respondWith(runStarted + sseFrame("text.delta", { texto: "errado" }));
  const last = (await collect()).at(-1);
  assert.equal(last?.type, "run.failed");
});

test("evento desconhecido é ignorado (compatibilidade futura)", async () => {
  respondWith(runStarted + sseFrame("novo.evento", {}) + runCompleted);
  assert.deepEqual((await collect()).map((e) => e.type), ["run.started", "run.completed"]);
});
