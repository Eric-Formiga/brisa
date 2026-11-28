import { formatTokens, formatUsd, plural } from "@/lib/format";
import type { SessionUsage } from "@/state/session-usage";

/** Total acumulado da sessão (desta aba). Zera ao recarregar, junto com a conversa. */
export function SessionUsageBadge({ usage }: { usage: SessionUsage }) {
  if (usage.responses === 0) return null;
  const responses = plural(usage.responses, "resposta", "respostas");
  const total = usage.inputTokens + usage.outputTokens;
  const title = [
    `Entrada: ${formatTokens(usage.inputTokens)}`,
    `Saída: ${formatTokens(usage.outputTokens)}`,
    plural(usage.modelCalls, "chamada ao modelo", "chamadas ao modelo"),
  ].join(" · ");

  return (
    <p className="session-usage" title={title}>
      <span className="session-usage__label">Sessão</span>
      {responses} · {formatTokens(total)} tokens ·{" "}
      <strong>
        {formatUsd(usage.costUsd)}
        {usage.costIsPartial && "+"}
      </strong>
    </p>
  );
}
