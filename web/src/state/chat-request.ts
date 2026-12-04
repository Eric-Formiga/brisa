// Pedido de uma pergunta: só a mensagem nova e a conversa (threadId) a que ela
// pertence. O histórico fica no servidor, que reconstrói o contexto da thread a
// cada pedido; o cliente não decide o que o modelo vê.

import { MAX_MESSAGE_CHARS, type ChatRequest } from "@chat/contract";

export function toChatRequest(threadId: string, content: string): ChatRequest {
  // O contrato recusa mensagem maior que isso.
  return { threadId, message: content.slice(0, MAX_MESSAGE_CHARS) };
}
