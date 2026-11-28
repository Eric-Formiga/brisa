// Dados de teste usados em mais de um arquivo.

import type { RunUsage } from "@chat/contract";

/** Consumo de uma resposta com valores típicos; o teste sobrescreve só o que importa. */
export function usage(overrides: Partial<RunUsage> = {}): RunUsage {
  return {
    model: "gpt-6-luna",
    modelCalls: 2,
    inputTokens: 467,
    cachedInputTokens: 0,
    outputTokens: 63,
    reasoningTokens: 0,
    costUsd: 0.0000782,
    ...overrides,
  };
}

/**
 * Um frame SSE como o servidor manda. `type` e `data` são livres para que os
 * testes também montem eventos desconhecidos ou fora do contrato.
 */
export function sseFrame(type: string, data: unknown): string {
  return `event: ${type}\ndata: ${JSON.stringify(data)}\n\n`;
}
