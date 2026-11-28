// Parser de Server-Sent Events (subconjunto da especificação WHATWG que usamos).
//
// Por que não EventSource? Ele só faz GET sem corpo, e o chat precisa de POST
// com o histórico. Então lemos o corpo da resposta do fetch e montamos os
// frames aqui. O ponto delicado: um frame pode chegar PARTIDO entre dois chunks
// da rede — o parser guarda o pedaço incompleto até o próximo chunk.

export interface SseFrame {
  event: string;
  data: string;
}

export function createSseParser() {
  let buffer = "";
  let eventName = "";
  let dataLines: string[] = [];

  function processLine(line: string, frames: SseFrame[]) {
    if (line === "") {
      // Linha em branco = fim do frame. Sem `data:`, a especificação manda descartar.
      if (dataLines.length > 0) {
        frames.push({ event: eventName || "message", data: dataLines.join("\n") });
      }
      eventName = "";
      dataLines = [];
      return;
    }
    if (line.startsWith(":")) return; // comentário (usado como keep-alive)

    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);

    if (field === "event") eventName = value;
    else if (field === "data") dataLines.push(value);
    // `id` e `retry` não são usados por este protocolo.
  }

  return {
    /** Recebe texto já decodificado e devolve os frames que ficaram completos. */
    push(chunk: string): SseFrame[] {
      let text = buffer + chunk;
      // Um "\r" no fim pode ser a primeira metade de "\r\n": espera o próximo chunk.
      let carry = "";
      if (text.endsWith("\r")) {
        carry = "\r";
        text = text.slice(0, -1);
      }
      const lines = text.split(/\r\n|\r|\n/);
      buffer = (lines.pop() ?? "") + carry; // última linha ainda pode estar incompleta

      const frames: SseFrame[] = [];
      for (const line of lines) processLine(line, frames);
      return frames;
    },
  };
}

/** Lê um corpo de resposta (bytes) e produz os frames SSE em ordem. */
export async function* readSseFrames(body: ReadableStream<Uint8Array>): AsyncGenerator<SseFrame> {
  const reader = body.getReader();
  // `stream: true` segura um caractere UTF-8 (ex.: "ã") partido entre chunks
  // de bytes até a outra metade chegar.
  const decoder = new TextDecoder();
  const parser = createSseParser();
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        // Frame incompleto no fim do stream é descartado (especificação).
        yield* parser.push(decoder.decode());
        return;
      }
      yield* parser.push(decoder.decode(value, { stream: true }));
    }
  } finally {
    await reader.cancel().catch(() => {}); // se o consumidor parou antes, solta a conexão
  }
}
