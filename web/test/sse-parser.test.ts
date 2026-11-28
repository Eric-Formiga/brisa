import assert from "node:assert/strict";
import { test } from "node:test";
import { createSseParser, readSseFrames } from "../src/lib/sse-parser";

const STREAM =
  'event: run.started\ndata: {"runId":"r1"}\n\n' +
  ": ping\n\n" +
  'event: text.delta\ndata: {"text":"Olá, João"}\n\n' +
  "event: run.completed\ndata: {}\n\n";

const EXPECTED = [
  { event: "run.started", data: '{"runId":"r1"}' },
  { event: "text.delta", data: '{"text":"Olá, João"}' },
  { event: "run.completed", data: "{}" },
];

test("lê frames completos e ignora comentários de keep-alive", () => {
  assert.deepEqual(createSseParser().push(STREAM), EXPECTED);
});

test("frame partido entre dois chunks, em QUALQUER ponto, dá o mesmo resultado", () => {
  for (let cut = 1; cut < STREAM.length; cut++) {
    const parser = createSseParser();
    const frames = [...parser.push(STREAM.slice(0, cut)), ...parser.push(STREAM.slice(cut))];
    assert.deepEqual(frames, EXPECTED, `corte na posição ${cut}`);
  }
});

test("aceita CRLF, inclusive com \\r e \\n em chunks diferentes", () => {
  const crlf = STREAM.replaceAll("\n", "\r\n");
  for (let cut = 1; cut < crlf.length; cut++) {
    const parser = createSseParser();
    const frames = [...parser.push(crlf.slice(0, cut)), ...parser.push(crlf.slice(cut))];
    assert.deepEqual(frames, EXPECTED, `corte na posição ${cut}`);
  }
});

test("frame sem linha em branco final não é emitido (ainda incompleto)", () => {
  assert.deepEqual(createSseParser().push('event: text.delta\ndata: {"text":"a"}\n'), []);
});

test("readSseFrames lida com caractere UTF-8 partido entre chunks de bytes", async () => {
  const bytes = new TextEncoder().encode(STREAM);
  const accented = bytes.indexOf(0xc3); // primeiro byte de "á"
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(bytes.slice(0, accented + 1)); // corta no meio do "á"
      controller.enqueue(bytes.slice(accented + 1));
      controller.close();
    },
  });

  const frames = [];
  for await (const frame of readSseFrames(body)) frames.push(frame);
  assert.deepEqual(frames, EXPECTED);
});
