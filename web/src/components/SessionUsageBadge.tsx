import { formatTokens, formatUsd } from "@/lib/format";
import type { SessionUsage } from "@/state/session-usage";

/** Total acumulado da sessão (desta aba). Zera ao recarregar, junto com a conversa. */
export function SessionUsageBadge({ usage }: { usage: SessionUsage }) {
  if (usage.responses === 0) return null;
  const responses = usage.responses === 1 ? "1 resposta" : `${usage.responses} respostas`;
  const total = usage.inputTokens + usage.outputTokens;

  return (
    <p
      className="session-usage"
      title={`Entrada: ${formatTokens(usage.inputTokens)} · Saída: ${formatTokens(usage.outputTokens)} · ${usage.modelCalls} chamadas ao modelo`}
    >
      <span className="session-usage__label">Sessão</span>
      {responses} · {formatTokens(total)} tokens ·{" "}
      <strong>
        {formatUsd(usage.costUsd)}
        {usage.costIsPartial && "+"}
      </strong>
    </p>
  );
}
