const tokenFormat = new Intl.NumberFormat("pt-BR");

export function formatTokens(value: number): string {
  return tokenFormat.format(value);
}

/** Quantidade seguida da palavra que concorda com ela: plural(1, "resposta", "respostas") → "1 resposta". */
export function plural(n: number, singular: string, pluralForm: string): string {
  return `${n} ${n === 1 ? singular : pluralForm}`;
}

/** Custos por resposta são frações de centavo: mostra dígitos significativos em vez de "US$ 0,00". */
export function formatUsd(value: number): string {
  const digits =
    value > 0 && value < 0.01
      ? { maximumSignificantDigits: 2 }
      : { minimumFractionDigits: 2, maximumFractionDigits: 4 };
  return new Intl.NumberFormat("pt-BR", { style: "currency", currency: "USD", ...digits }).format(value);
}
