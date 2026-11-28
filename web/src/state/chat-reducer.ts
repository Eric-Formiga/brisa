// Estado da conversa como função pura: (estado, ação) → novo estado.
// Não conhece rede nem React — por isso é testado isoladamente.
//
// Glossário:
// - Turn: item da conversa na tela (pergunta do usuário ou resposta do assistente).
// - Part: pedaço ordenado de uma resposta (texto ou ferramenta).
// - ChatMessage (do contrato): o que vai ao servidor; montado em chat-history.ts.
//
// Status: AssistantTurn vai de streaming para completed ou failed, como
// run.completed/run.failed. ToolPart vai de running para success ou error,
// espelhando o `status` de tool.completed.
//
// A resposta do assistente é uma lista ordenada de partes. Um text.delta que
// chega depois de uma ferramenta abre uma nova parte de texto; é isso que
// produz na tela: texto → card da ferramenta → texto continuando.

import type { ChatEvent, ChatEventOf, RunUsage } from "@chat/contract";

export type TextPart = { kind: "text"; text: string };

export type ToolPart = {
  kind: "tool";
  callId: string;
  name: string;
  input: Record<string, unknown>;
  status: "running" | "success" | "error";
  output?: unknown;
  error?: string;
};

export type AssistantPart = TextPart | ToolPart;

export type UserTurn = { id: string; role: "user"; text: string };

export type AssistantTurn = {
  id: string;
  role: "assistant";
  parts: AssistantPart[];
  status: "streaming" | "completed" | "failed";
  error?: string;
  usage?: RunUsage; // tokens e custo desta resposta, vindos do evento terminal
};

export type Turn = UserTurn | AssistantTurn;

export type ChatState = { turns: Turn[] };

export type ChatAction =
  | { type: "submitted"; userTurnId: string; assistantTurnId: string; text: string }
  | { type: "received"; assistantTurnId: string; event: ChatEvent };

export const initialChatState: ChatState = { turns: [] };

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case "submitted":
      return {
        turns: [
          ...state.turns,
          { id: action.userTurnId, role: "user", text: action.text },
          { id: action.assistantTurnId, role: "assistant", parts: [], status: "streaming" },
        ],
      };
    case "received":
      return {
        turns: state.turns.map((turn) =>
          turn.id === action.assistantTurnId && turn.role === "assistant"
            ? applyEvent(turn, action.event)
            : turn,
        ),
      };
  }
}

function applyEvent(turn: AssistantTurn, event: ChatEvent): AssistantTurn {
  if (turn.status !== "streaming") return turn; // nada muda depois de um evento terminal

  switch (event.type) {
    case "run.started":
      return turn;
    case "text.delta":
      return { ...turn, parts: appendText(turn.parts, event.data.text) };
    case "tool.started":
      return {
        ...turn,
        parts: [
          ...turn.parts,
          { kind: "tool", ...event.data, status: "running" },
        ],
      };
    case "tool.completed":
      return {
        ...turn,
        parts: turn.parts.map((part) =>
          part.kind === "tool" && part.callId === event.data.callId
            ? completeTool(part, event.data)
            : part,
        ),
      };
    case "run.completed":
      return { ...turn, status: "completed", usage: event.data.usage };
    case "run.failed":
      return {
        ...turn,
        status: "failed",
        error: event.data.message,
        usage: event.data.usage, // falha também pode ter gastado tokens
        // Ferramenta que ainda "girava" não vai mais terminar.
        parts: turn.parts.map((part) =>
          part.kind === "tool" && part.status === "running"
            ? { ...part, status: "error", error: "Execução interrompida." }
            : part,
        ),
      };
  }
}

function appendText(parts: AssistantPart[], text: string): AssistantPart[] {
  const last = parts.at(-1);
  if (last?.kind === "text") return [...parts.slice(0, -1), { kind: "text", text: last.text + text }];
  return [...parts, { kind: "text", text }];
}

function completeTool(part: ToolPart, data: ChatEventOf<"tool.completed">["data"]): ToolPart {
  return data.status === "success"
    ? { ...part, status: "success", output: data.output }
    : { ...part, status: "error", error: data.error };
}
