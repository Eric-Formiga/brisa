// Liga o transporte (streamChat) ao estado (chatReducer) dentro do React.
// A conversa (threadId) nasce na primeira pergunta, não ao abrir a página:
// recarregar sem perguntar nada não cria thread vazia no servidor. Recarregar
// a página começa uma conversa nova.
// `isRunning` é derivado do estado: não existe um booleano separado que possa
// ficar dessincronizado. O carregamento sempre termina, em sucesso ou erro,
// porque streamChat entrega um evento terminal; a exceção é o abort, que aqui
// só acontece quando o componente sai da tela.

import { useEffect, useReducer, useRef } from "react";
import { streamChat } from "@/lib/chat-client";
import { toChatRequest } from "@/state/chat-request";
import { chatReducer, initialChatState } from "@/state/chat-reducer";

export function useChat(apiUrl: string) {
  const [state, dispatch] = useReducer(chatReducer, initialChatState);
  const abortRef = useRef<AbortController | null>(null);
  const threadIdRef = useRef<string | null>(null);

  const isRunning = state.turns.some((t) => t.role === "assistant" && t.status === "streaming");

  // Sem useCallback: send depende de isRunning, que muda a cada resposta, e
  // nenhum componente que o recebe usa memo.
  async function send(text: string) {
    const content = text.trim();
    if (!content || isRunning) return;

    const assistantTurnId = crypto.randomUUID();
    threadIdRef.current ??= crypto.randomUUID();
    const request = toChatRequest(threadIdRef.current, content);
    dispatch({ type: "submitted", userTurnId: crypto.randomUUID(), assistantTurnId, text: content });

    const controller = new AbortController();
    abortRef.current = controller;
    for await (const event of streamChat(apiUrl, request, controller.signal)) {
      dispatch({ type: "received", assistantTurnId, event });
    }
  }

  // Ao sair da página, cancela o stream: o servidor percebe e para o agente.
  useEffect(() => () => abortRef.current?.abort(), []);

  return { turns: state.turns, isRunning, send };
}
