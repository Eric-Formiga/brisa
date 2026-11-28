const tokens = new Intl.NumberFormat("pt-BR");

export function formatTokens(value: number): string {
  return tokens.format(value);
}

/** Custos por resposta são frações de centavo: mostra dígitos significativos em vez de "US$ 0,00". */
export function formatUsd(value: number): string {
  const digits =
    value > 0 && value < 0.01
      ? { maximumSignificantDigits: 2 }
      : { minimumFractionDigits: 2, maximumFractionDigits: 4 };
  return new Intl.NumberFormat("pt-BR", { style: "currency", currency: "USD", ...digits }).format(value);
}
