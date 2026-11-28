"use client";

// Liga o transporte (streamChat) ao estado (chatReducer) dentro do React.
// `isRunning` é DERIVADO do estado — não existe um booleano separado que
// possa ficar dessincronizado. Como streamChat sempre entrega um evento
// terminal, o carregamento sempre termina, em sucesso ou erro.

import { useCallback, useEffect, useReducer, useRef } from "react";
import { streamChat } from "../lib/chat-client";
import { chatReducer, initialChatState, toChatHistory } from "../state/chat-reducer";

export function useChat(apiUrl: string) {
  const [state, dispatch] = useReducer(chatReducer, initialChatState);
  const abortRef = useRef<AbortController | null>(null);

  const isRunning = state.turns.some((t) => t.role === "assistant" && t.status === "streaming");

  const send = useCallback(
    async (text: string) => {
      const content = text.trim();
      if (!content || isRunning) return;

      const assistantTurnId = crypto.randomUUID();
      const request = { messages: [...toChatHistory(state.turns), { role: "user" as const, content }] };
      dispatch({ type: "submitted", userTurnId: crypto.randomUUID(), assistantTurnId, text: content });

      const controller = new AbortController();
      abortRef.current = controller;
      for await (const event of streamChat(apiUrl, request, controller.signal)) {
        dispatch({ type: "received", assistantTurnId, event });
      }
    },
    [apiUrl, isRunning, state.turns],
  );

  // Ao sair da página, cancela o stream: o servidor percebe e para o agente.
  useEffect(() => () => abortRef.current?.abort(), []);

  return { turns: state.turns, isRunning, send };
}
