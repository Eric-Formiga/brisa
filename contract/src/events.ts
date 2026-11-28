// Contrato entre backend e frontend: fonte única da verdade.
//
// - O frontend importa daqui (tipos + validação em runtime de cada evento).
// - O backend Python (server/) espelha estes schemas em Pydantic e é testado contra o
//   JSON Schema gerado a partir deste arquivo (`npm run build:schema`).
//
// As seções seguem a ordem de leitura do protocolo: requisição, tipos compartilhados,
// eventos na ordem em que acontecem, a união dos eventos e as saídas de ferramentas.
// Documentação legível do protocolo: contract/README.md.

import { z } from "zod";

// ---------------------------------------------------------------------------
// Requisição: POST /api/chat
// ---------------------------------------------------------------------------

/** Tamanho máximo do `content` de cada mensagem. */
export const MAX_MESSAGE_CHARS = 8_000;
/** Máximo de mensagens no histórico enviado a cada pedido. */
export const MAX_MESSAGES = 50;

export const ChatMessageSchema = z.object({
  role: z.enum(["user", "assistant"]),
  content: z.string().min(1).max(MAX_MESSAGE_CHARS),
});

export const ChatRequestSchema = z.object({
  // O servidor é stateless: o cliente envia o histórico (só texto) a cada pedido.
  messages: z.array(ChatMessageSchema).min(1).max(MAX_MESSAGES),
});

export type ChatMessage = z.infer<typeof ChatMessageSchema>;
export type ChatRequest = z.infer<typeof ChatRequestSchema>;

// ---------------------------------------------------------------------------
// Tipos compartilhados pelos eventos.
// ---------------------------------------------------------------------------

/**
 * Consumo de uma resposta: soma de todas as chamadas ao modelo feitas nela
 * (uma pergunta com ferramenta costuma ter 2: decidir chamar e responder).
 */
export const RunUsageSchema = z.object({
  model: z.string().min(1).nullable(), // null se nenhuma chamada chegou a acontecer
  modelCalls: z.number().int().min(0),
  inputTokens: z.number().int().min(0),
  cachedInputTokens: z.number().int().min(0), // parte de inputTokens lida do cache (mais barata)
  outputTokens: z.number().int().min(0),
  reasoningTokens: z.number().int().min(0), // parte de outputTokens gasta em raciocínio
  costUsd: z.number().min(0).nullable(), // null quando o preço do modelo não é conhecido
});

export type RunUsage = z.infer<typeof RunUsageSchema>;

/** Identifica uma chamada de ferramenta em tool.started e tool.completed. */
const toolCallRef = {
  callId: z.string().min(1), // liga cada tool.started ao tool.completed correspondente
  name: z.string().min(1),
};

// ---------------------------------------------------------------------------
// Resposta: stream SSE de eventos, na ordem em que acontecem.
// Cada evento vira um frame:  event: <type>\ndata: <JSON de `data`>\n\n
// ---------------------------------------------------------------------------

/** Início do processamento. Sempre o primeiro evento do stream. */
export const RunStartedSchema = z.object({
  type: z.literal("run.started"),
  data: z.object({ runId: z.string().min(1) }),
});

/** Fragmento de texto da resposta do assistente. */
export const TextDeltaSchema = z.object({
  type: z.literal("text.delta"),
  data: z.object({ text: z.string().min(1) }),
});

/** Uma ferramenta começou a executar. */
export const ToolStartedSchema = z.object({
  type: z.literal("tool.started"),
  data: z.object({
    ...toolCallRef,
    input: z.record(z.string(), z.unknown()),
  }),
});

/**
 * Resultado de uma ferramenta. Falha de ferramenta não encerra a execução:
 * o modelo recebe o erro e continua respondendo.
 */
export const ToolCompletedSchema = z.object({
  type: z.literal("tool.completed"),
  data: z.discriminatedUnion("status", [
    z.object({
      ...toolCallRef,
      status: z.literal("success"),
      output: z.unknown(), // formato específico de cada ferramenta (ver "Saídas de ferramentas")
    }),
    z.object({
      ...toolCallRef,
      status: z.literal("error"),
      error: z.string(),
    }),
  ]),
});

/** Execução terminou com sucesso. Evento terminal. */
export const RunCompletedSchema = z.object({
  type: z.literal("run.completed"),
  data: z.object({ usage: RunUsageSchema }),
});

/** Execução falhou de forma fatal. Evento terminal. */
export const RunFailedSchema = z.object({
  type: z.literal("run.failed"),
  data: z.object({
    message: z.string().min(1),
    // O servidor sempre envia (tokens podem ter sido gastos antes da falha).
    // Ausente quando o próprio cliente sintetiza o evento (ex.: queda de rede).
    usage: RunUsageSchema.optional(),
  }),
});

// ---------------------------------------------------------------------------
// União dos eventos e predicados sobre ela.
// ---------------------------------------------------------------------------

export const ChatEventSchema = z.discriminatedUnion("type", [
  RunStartedSchema,
  TextDeltaSchema,
  ToolStartedSchema,
  ToolCompletedSchema,
  RunCompletedSchema,
  RunFailedSchema,
]);

export type ChatEvent = z.infer<typeof ChatEventSchema>;
export type ChatEventType = ChatEvent["type"];
export type ChatEventOf<T extends ChatEventType> = Extract<ChatEvent, { type: T }>;

export const CHAT_EVENT_TYPES = ChatEventSchema.options.map(
  (option) => option.shape.type.value,
) as readonly ChatEventType[];

/**
 * Diz se `name` é um evento do contrato. O cliente ignora nomes desconhecidos,
 * para que o servidor possa ganhar eventos novos sem quebrar clientes antigos.
 */
export function isChatEventType(name: string): name is ChatEventType {
  return (CHAT_EVENT_TYPES as readonly string[]).includes(name);
}

/** Todo stream termina com exatamente um destes. */
export function isTerminalEvent(
  event: ChatEvent,
): event is ChatEventOf<"run.completed" | "run.failed"> {
  return event.type === "run.completed" || event.type === "run.failed";
}

// ---------------------------------------------------------------------------
// Saídas de ferramentas (o `output` de tool.completed com status "success").
// A interface renderiza a partir destes dados, não do texto do modelo.
// ---------------------------------------------------------------------------

/** Saída de `get_weather`. */
export const WeatherReportSchema = z.object({
  city: z.string().min(1),
  temperatureC: z.number(),
  feelsLikeC: z.number(),
  condition: z.enum(["sunny", "partly_cloudy", "cloudy", "rain", "storm"]),
  conditionLabel: z.string().min(1), // pronto para exibir, ex.: "Parcialmente nublado"
  humidityPct: z.number().int().min(0).max(100),
  windKmh: z.number().min(0),
  simulated: z.boolean(),
});

export type WeatherReport = z.infer<typeof WeatherReportSchema>;
