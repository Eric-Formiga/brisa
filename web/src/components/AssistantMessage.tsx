import type { AssistantTurn } from "@/state/chat-reducer";
import { ToolCallCard } from "./tools/ToolCallCard";
import { UsageLine } from "./UsageLine";

export function AssistantMessage({ turn }: { turn: AssistantTurn }) {
  const streaming = turn.status === "streaming";
  const lastIndex = turn.parts.length - 1;

  return (
    <div className="msg msg--assistant">
      {turn.parts.length === 0 && streaming && <ThinkingIndicator />}

      {turn.parts.map((part, index) => {
        if (part.kind === "text") {
          const isTail = streaming && index === lastIndex;
          return (
            <p key={index} className={isTail ? "msg__text msg__text--streaming" : "msg__text"}>
              {part.text}
            </p>
          );
        }
        return <ToolCallCard key={part.callId} part={part} />;
      })}

      {turn.status === "failed" && (
        <p className="msg__error" role="alert">
          {turn.error}
        </p>
      )}

      {turn.usage && <UsageLine usage={turn.usage} />}
    </div>
  );
}

/** Ocupa o lugar da resposta até chegar a primeira parte (texto ou ferramenta). */
function ThinkingIndicator() {
  return (
    <p className="thinking" role="status">
      <span className="thinking__dot" />
      <span className="thinking__dot" />
      <span className="thinking__dot" />
      <span className="sr-only">Pensando…</span>
    </p>
  );
}
