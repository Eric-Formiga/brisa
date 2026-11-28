"use client";

import { useState, type FormEvent, type KeyboardEvent } from "react";

const MAX_LENGTH = 8_000; // espelha o limite do contrato

export function Composer({ disabled, onSend }: { disabled: boolean; onSend: (text: string) => void }) {
  const [text, setText] = useState("");
  const canSend = !disabled && text.trim().length > 0;

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!canSend) return;
    onSend(text);
    setText("");
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter envia; Shift+Enter quebra linha; não interfere na composição de acentos (IME).
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) submit(event);
  }

  return (
    <form className="composer" onSubmit={submit}>
      <textarea
        className="composer__input"
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={onKeyDown}
        placeholder="Pergunte algo…"
        rows={1}
        maxLength={MAX_LENGTH}
        aria-label="Mensagem"
        autoFocus
      />
      <button className="composer__send" type="submit" disabled={!canSend}>
        {disabled ? "Respondendo…" : "Enviar"}
      </button>
    </form>
  );
}
