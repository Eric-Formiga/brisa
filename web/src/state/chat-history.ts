// Histórico que vai ao servidor a cada pergunta. O servidor é stateless: o
// cliente reenvia a conversa a cada pedido, só com texto.

import { MAX_MESSAGE_CHARS, type ChatMessage, type ChatRequest } from "@chat/contract";
import type { Turn } from "./chat-reducer";

// O contrato aceita até MAX_MESSAGES (50), mas o histórico vai em cada pergunta
// e os tokens de entrada crescem com ele. Com 20 mensagens o custo fica baixo.
const MAX_HISTORY = 20;

/** Pedido para a pergunta `content`: histórico + pergunta, nas últimas 20 mensagens. */
export function toChatRequest(turns: Turn[], content: string): ChatRequest {
  const messages: ChatMessage[] = [...toMessages(turns), { role: "user", content: truncate(content) }];
  return { messages: messages.slice(-MAX_HISTORY) };
}

function toMessages(turns: Turn[]): ChatMessage[] {
  const messages: ChatMessage[] = [];
  for (const turn of turns) {
    if (turn.role === "user") {
      // A pergunta fica mesmo se a resposta falhou: ela continua na tela, e a
      // mensagem seguinte do usuário pode depender dela (ex.: "tenta de novo").
      messages.push({ role: "user", content: truncate(turn.text) });
    } else if (turn.status === "completed") {
      // Resposta que falhou fica de fora: o texto parcial chegaria ao modelo
      // como se fosse uma resposta inteira.
      const text = turn.parts.flatMap((p) => (p.kind === "text" ? [p.text] : [])).join("");
      if (text.trim()) messages.push({ role: "assistant", content: truncate(text) });
    }
  }
  return messages;
}

// O contrato recusa mensagem maior que isso, e uma resposta longa do assistente passaria.
function truncate(text: string): string {
  return text.slice(0, MAX_MESSAGE_CHARS);
}
