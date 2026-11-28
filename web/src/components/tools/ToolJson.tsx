/** Saída de ferramenta sem visual próprio (ou fora do formato esperado): o JSON formatado. */
export function ToolJson({ value }: { value: unknown }) {
  return <pre className="tool__json">{JSON.stringify(value, null, 2)}</pre>;
}
