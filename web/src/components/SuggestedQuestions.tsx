const SUGGESTIONS = [
  "Como está o clima em São Paulo?",
  "Como está o clima no Rio de Janeiro?",
  "Compare o clima de Recife e Curitiba",
  "Preciso levar guarda-chuva em Salvador hoje?",
];

/** Atalhos de perguntas: um clique envia a pergunta, como se tivesse sido digitada. */
export function SuggestedQuestions({
  disabled,
  onPick,
}: {
  disabled: boolean;
  onPick: (question: string) => void;
}) {
  return (
    <div className="suggestions" role="group" aria-label="Perguntas sugeridas">
      {SUGGESTIONS.map((question) => (
        <button
          key={question}
          type="button"
          className="suggestions__chip"
          disabled={disabled}
          onClick={() => onPick(question)}
        >
          {question}
        </button>
      ))}
    </div>
  );
}
