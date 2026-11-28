// Transporte no cliente: POST /api/chat → sequência de ChatEvent validados.
//
// Garantia para quem consome: a sequência termina com um evento terminal
// (run.completed ou run.failed), exceto se o chamador abortar, porque aí ninguém
// está mais ouvindo. Se o servidor não mandar — erro HTTP, queda de rede, evento
// malformado — este módulo sintetiza um run.failed. Assim a interface nunca fica
// presa em "carregando".

import {
  ChatEventSchema,
  isChatEventType,
  isTerminalEvent,
  type ChatEvent,
  type ChatRequest,
} from "@chat/contract";
import { readSseFrames } from "./sse-parser";

const runFailed = (message: string): ChatEvent => ({ type: "run.failed", data: { message } });

export async function* streamChat(
  apiUrl: string,
  request: ChatRequest,
  signal: AbortSignal,
): AsyncGenerator<ChatEvent> {
  let response: Response;
  try {
    response = await fetch(`${apiUrl}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify(request),
      signal,
    });
  } catch {
    if (!signal.aborted) yield runFailed("Não foi possível conectar ao servidor. Ele está rodando?");
    return;
  }

  if (!response.ok || !response.body) {
    yield runFailed(httpErrorMessage(response));
    return;
  }

  try {
    for await (const frame of readSseFrames(response.body)) {
      // Evento desconhecido é ignorado: permite o servidor evoluir sem quebrar clientes antigos.
      if (!isChatEventType(frame.event)) continue;

      const parsed = ChatEventSchema.safeParse({ type: frame.event, data: safeJson(frame.data) });
      if (!parsed.success) {
        // Evento conhecido com payload fora do contrato é bug do servidor: falha explícita.
        yield runFailed(`Evento "${frame.event}" fora do contrato.`);
        return;
      }
      yield parsed.data;
      if (isTerminalEvent(parsed.data)) return;
    }
  } catch {
    if (!signal.aborted) yield runFailed("A conexão com o servidor foi interrompida.");
    return;
  }

  if (!signal.aborted) yield runFailed("A resposta terminou antes do fim esperado.");
}

function httpErrorMessage(response: Response): string {
  if (response.status === 422) return "O servidor recusou a mensagem (formato inválido).";
  if (response.status === 429) {
    // O servidor diz em Retry-After quantos segundos faltam para abrir uma vaga.
    const seconds = Number(response.headers.get("Retry-After"));
    const when = seconds > 0 ? `em ${Math.ceil(seconds / 60)} min` : "mais tarde";
    return `Você atingiu o limite de perguntas. Tente de novo ${when}.`;
  }
  return `O servidor respondeu com erro (HTTP ${response.status}).`;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined; // o schema rejeita e caímos no caminho de "fora do contrato"
  }
}
