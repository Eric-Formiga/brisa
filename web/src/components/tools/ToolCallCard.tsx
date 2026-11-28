"use client";

// Card genérico de uma execução de ferramenta: executando → resultado (ou erro).
// Ferramenta nova com visual próprio: um `if` em toolTitle e em ToolResult, delegando ao módulo dela.

import { useElapsedSeconds } from "@/hooks/use-elapsed-seconds";
import type { ToolPart } from "@/state/chat-reducer";
import { ToolJson } from "./ToolJson";
import { WeatherResult, weatherTitle } from "./WeatherCard";

export function ToolCallCard({ part }: { part: ToolPart }) {
  const running = part.status === "running";
  const elapsed = useElapsedSeconds(running);

  return (
    <section className={`tool tool--${part.status}`} aria-busy={running}>
      <header className="tool__header">
        <ToolStatusIcon status={part.status} />
        <span className="tool__title" role={running ? "status" : undefined}>
          {toolTitle(part)}
        </span>
        <span className="tool__meta">
          {running && elapsed > 0 && <span>{elapsed}s · </span>}
          <code>{part.name}</code>
        </span>
      </header>

      {part.status === "success" && <ToolResult name={part.name} output={part.output} />}
      {part.status === "error" && <p className="tool__error">{part.error}</p>}
    </section>
  );
}

function ToolStatusIcon({ status }: { status: ToolPart["status"] }) {
  if (status === "running") return <span className="tool__spinner" aria-hidden />;
  return (
    <span className="tool__badge" aria-hidden>
      {status === "success" ? "✓" : "!"}
    </span>
  );
}

function toolTitle(part: ToolPart): string {
  if (part.name === "get_weather") return weatherTitle(part.status, part.input);
  if (part.status === "running") return `Executando ${part.name}…`;
  return part.status === "success" ? `Resultado de ${part.name}` : `Falha em ${part.name}`;
}

function ToolResult({ name, output }: { name: string; output: unknown }) {
  if (name === "get_weather") return <WeatherResult output={output} />;
  return <ToolJson value={output} />;
}
