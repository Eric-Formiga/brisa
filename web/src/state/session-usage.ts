// Consumo acumulado da sessão (desta aba): soma o `usage` de cada resposta.
// Derivado das turns — não é guardado à parte, então nunca fica dessincronizado.

import type { Turn } from "./chat-reducer";

export type SessionUsage = {
  responses: number;
  modelCalls: number;
  inputTokens: number;
  outputTokens: number;
  costUsd: number;
  /** Alguma resposta usou um modelo sem preço conhecido: o custo total é parcial. */
  costIsPartial: boolean;
};

export function sessionUsage(turns: Turn[]): SessionUsage {
  const total: SessionUsage = {
    responses: 0,
    modelCalls: 0,
    inputTokens: 0,
    outputTokens: 0,
    costUsd: 0,
    costIsPartial: false,
  };
  for (const turn of turns) {
    if (turn.role !== "assistant" || !turn.usage) continue;
    total.responses += 1;
    total.modelCalls += turn.usage.modelCalls;
    total.inputTokens += turn.usage.inputTokens;
    total.outputTokens += turn.usage.outputTokens;
    if (turn.usage.costUsd === null) total.costIsPartial = true;
    else total.costUsd += turn.usage.costUsd;
  }
  return total;
}
