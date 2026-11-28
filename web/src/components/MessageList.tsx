"use client";

import { useEffect, useRef } from "react";
import type { Turn } from "@/state/chat-reducer";
import { AssistantMessage } from "./AssistantMessage";
import { UserMessage } from "./UserMessage";

export function MessageList({ turns }: { turns: Turn[] }) {
  const endRef = useRef<HTMLDivElement>(null);

  // Acompanha a resposta enquanto ela cresce.
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [turns]);

  if (turns.length === 0) {
    return (
      <main className="messages messages--empty">
        <p className="empty__title">Como posso ajudar?</p>
        <p className="empty__hint">Escreva uma pergunta abaixo. A resposta aparece enquanto é gerada.</p>
      </main>
    );
  }

  return (
    <main className="messages" aria-live="polite">
      {turns.map((turn) =>
        turn.role === "user" ? (
          <UserMessage key={turn.id} text={turn.text} />
        ) : (
          <AssistantMessage key={turn.id} turn={turn} />
        ),
      )}
      <div ref={endRef} />
    </main>
  );
}
