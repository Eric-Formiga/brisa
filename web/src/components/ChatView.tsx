"use client"; // fronteira cliente: tudo que ele importa roda no navegador

import { useChat } from "@/hooks/use-chat";
import { sessionUsage } from "@/state/session-usage";
import { Composer } from "./Composer";
import { MessageList } from "./MessageList";
import { SessionUsageBadge } from "./SessionUsageBadge";
import { SuggestedQuestions } from "./SuggestedQuestions";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export function ChatView() {
  const { turns, isRunning, send } = useChat(API_URL);

  return (
    <div className="chat">
      <header className="chat__header">
        <span className="chat__logo" aria-hidden>
          ◐
        </span>
        <h1 className="chat__title">Brisa</h1>
        <span className="chat__subtitle">assistente com ferramentas</span>
        <SessionUsageBadge usage={sessionUsage(turns)} />
      </header>
      <MessageList turns={turns} />
      <footer className="chat__footer">
        <SuggestedQuestions disabled={isRunning} onPick={send} />
        <Composer disabled={isRunning} onSend={send} />
      </footer>
    </div>
  );
}
