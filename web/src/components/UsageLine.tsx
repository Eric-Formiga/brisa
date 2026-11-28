import type { RunUsage } from "@chat/contract";
import { formatTokens, formatUsd, plural } from "@/lib/format";

/** Consumo de uma resposta, mostrado logo abaixo dela. */
export function UsageLine({ usage }: { usage: RunUsage }) {
  const calls = plural(usage.modelCalls, "chamada", "chamadas");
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
