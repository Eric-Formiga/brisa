"use client";

// Representa UMA execução de ferramenta: executando → resultado (ou erro).
// Ferramenta nova com visual próprio = um `case` em describe/ToolOutput + um componente.

import { WeatherReportSchema } from "@chat/contract";
import { useEffect, useState } from "react";
import type { ToolPart } from "@/state/chat-reducer";
import { WeatherCard } from "./WeatherCard";

export function ToolCallCard({ part }: { part: ToolPart }) {
  const running = part.status === "running";
  const elapsed = useElapsedSeconds(running);

  return (
    <section className={`tool tool--${part.status}`} aria-busy={running}>
      <header className="tool__header">
        {running ? (
          <span className="tool__spinner" aria-hidden />
        ) : (
          <span className="tool__badge" aria-hidden>
            {part.status === "success" ? "✓" : "!"}
          </span>
        )}
        <span className="tool__title" role={running ? "status" : undefined}>
          {describe(part)}
        </span>
        <span className="tool__meta">
          {running && elapsed > 0 && <span>{elapsed}s · </span>}
          <code>{part.name}</code>
        </span>
      </header>

      {part.status === "success" && <ToolOutput name={part.name} output={part.output} />}
      {part.status === "error" && <p className="tool__error">{part.error}</p>}
    </section>
  );
}

function describe(part: ToolPart): string {
  if (part.name === "get_weather") {
    const city = typeof part.input.city === "string" ? ` em ${part.input.city}` : "";
    if (part.status === "running") return `Consultando o clima${city}…`;
    if (part.status === "success") return `Clima${city}`;
    return `Não foi possível consultar o clima${city}`;
  }
  if (part.status === "running") return `Executando ${part.name}…`;
  return part.status === "success" ? `Resultado de ${part.name}` : `Falha em ${part.name}`;
}

function ToolOutput({ name, output }: { name: string; output: unknown }) {
  if (name === "get_weather") {
    const report = WeatherReportSchema.safeParse(output);
    if (report.success) return <WeatherCard report={report.data} />;
  }
  // Ferramenta sem visual próprio (ou saída inesperada): mostra o JSON.
  return <pre className="tool__json">{JSON.stringify(output, null, 2)}</pre>;
}

/** Segundos desde que `active` ficou verdadeiro; deixa visível a espera da ferramenta. */
function useElapsedSeconds(active: boolean): number {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    if (!active) return;
    const startedAt = Date.now();
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - startedAt) / 1000)), 250);
    return () => clearInterval(timer);
  }, [active]);
  return seconds;
}
