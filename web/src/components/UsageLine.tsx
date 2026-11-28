import type { RunUsage } from "@chat/contract";
import { formatTokens, formatUsd } from "@/lib/format";

/** Consumo de UMA resposta, mostrado logo abaixo dela. */
export function UsageLine({ usage }: { usage: RunUsage }) {
  const calls = usage.modelCalls === 1 ? "1 chamada" : `${usage.modelCalls} chamadas`;
  const cached = usage.cachedInputTokens > 0 ? ` (${formatTokens(usage.cachedInputTokens)} em cache)` : "";
  const reasoning = usage.reasoningTokens > 0 ? ` (${formatTokens(usage.reasoningTokens)} de raciocínio)` : "";

  return (
    <p className="usage" aria-label="Consumo desta resposta">
      {usage.model && <span>{usage.model}</span>}
      <span>{calls}</span>
      <span>
        {formatTokens(usage.inputTokens)} tokens de entrada{cached}
      </span>
      <span>
        {formatTokens(usage.outputTokens)} de saída{reasoning}
      </span>
      <span className="usage__cost">
        {usage.costUsd === null ? "custo desconhecido" : formatUsd(usage.costUsd)}
      </span>
    </p>
  );
}
