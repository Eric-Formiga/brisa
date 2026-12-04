# Contrato de eventos (backend → frontend)

Fonte da verdade: [`src/events.ts`](src/events.ts) (schemas zod).
O backend Python espelha os schemas em [`server/app/contract.py`](../server/app/contract.py)
e os testes dele validam cada evento contra o JSON Schema gerado em [`schema/`](schema/).

## Requisição

`POST /api/chat` com `Content-Type: application/json`:

```json
{ "threadId": "3f12ca05-1c39-49d9-ae5a-e5e8da450fbc", "message": "Como está o tempo em Recife?" }
```

- `threadId`: UUID da conversa. O cliente gera na primeira pergunta e repete nas seguintes.
- `message`: a pergunta nova, de 1 a 8000 caracteres. O histórico nunca vai no pedido: o servidor guarda o estado de cada thread e reconstrói o contexto a partir dele.
- Corpo inválido → `422` com JSON, **antes** de abrir o stream. O cliente trata qualquer status diferente de 2xx como falha.
- Limite por IP estourado (padrão: 30 perguntas por hora) → `429`, também antes do stream, com o cabeçalho `Retry-After` em segundos. O cliente transforma isso em "Tente de novo em N min".

## Resposta: `text/event-stream`

Cada evento é um frame SSE. `data` é sempre JSON numa única linha:

```
event: text.delta
data: {"text":"Olá"}

```

| Evento | Quando | `data` |
|---|---|---|
| `run.started` | início do processamento (sempre o 1º) | `{ runId }` |
| `text.delta` | fragmento de texto da resposta | `{ text }` |
| `tool.started` | uma ferramenta começou | `{ callId, name, input }` |
| `tool.completed` | resultado da ferramenta | `{ callId, name, status: "success", output }` ou `{ callId, name, status: "error", error }` |
| `run.completed` | fim com sucesso (terminal) | `{ usage }` |
| `run.failed` | erro fatal (terminal) | `{ message, usage? }` |

Linhas que começam com `:` (ex.: `: ping`) são keep-alive e o cliente as ignora.

### `usage`: consumo de uma resposta

É a soma de **todas** as chamadas ao modelo feitas na resposta. Uma pergunta com ferramenta costuma ter duas: uma para decidir chamar a ferramenta e outra para responder.

```json
{
  "model": "gpt-6-luna",
  "modelCalls": 2,
  "inputTokens": 472,
  "cachedInputTokens": 0,
  "outputTokens": 71,
  "reasoningTokens": 0,
  "costUsd": 0.0000827
}
```

- `cachedInputTokens` é a parte de `inputTokens` lida do cache, que é cobrada mais barato.
- `reasoningTokens` é a parte de `outputTokens` gasta em raciocínio.
- `costUsd` vem da tabela em [`server/app/agent/pricing.py`](../server/app/agent/pricing.py). Fica `null` quando o modelo não está na tabela: preferimos isso a mostrar um número errado.
- `model` fica `null` quando nenhuma chamada ao modelo aconteceu.
- No `run.failed`, o servidor sempre envia `usage`, porque uma resposta pode ter gastado tokens antes de falhar. O campo só falta quando o próprio cliente cria o evento (ex.: queda de rede).

## Regras

1. **Ordem.** O stream começa com um `run.started` e termina com **exatamente um** evento terminal (`run.completed` ou `run.failed`). Depois disso a conexão fecha.
2. **Fim do carregamento.** O cliente encerra o carregamento quando recebe o evento terminal. Se a conexão cair sem ele, o cliente sintetiza um `run.failed`.
3. **Falha de ferramenta não é falha da execução.** Quando uma ferramenta falha, o servidor emite `tool.completed` com `status: "error"` e o modelo continua respondendo. `run.failed` fica só para erro fatal: chave inválida, API fora do ar, exceção no grafo.
4. **`callId`** liga cada `tool.started` ao seu `tool.completed`.
5. **Compatibilidade.**
   - Evento com **nome desconhecido**: o cliente ignora. Assim o servidor pode ganhar eventos novos sem quebrar clientes antigos.
   - Evento **conhecido com payload inválido**: é bug do servidor, e o cliente encerra a execução com `run.failed`.
6. **`run.failed`, e não `error`.** O nome evita confusão com o evento `error` de conexão do `EventSource`.

## Como os eventos do LangChain viram eventos do contrato

Quem faz a tradução é [`server/app/events/map_event.py`](../server/app/events/map_event.py), usando `astream_events(version="v2")`:

| LangChain (v2) | Contrato |
|---|---|
| `on_chat_model_stream` com texto | `text.delta` |
| `on_tool_start` | `tool.started` (`callId` = `run_id`, `input` = argumentos) |
| `on_tool_end` | `tool.completed` com `status: "success"` e `output` = `ToolMessage.artifact` |
| `on_tool_error` | `tool.completed` com `status: "error"` e uma mensagem genérica (o detalhe vai para o log) |
| início / fim / exceção da execução | `run.started` / `run.completed` / `run.failed` (emitidos por `run_agent.py`) |
| `on_chat_model_end` (`usage_metadata` de cada chamada) | somado em `usage` por [`usage.py`](../server/app/events/usage.py) e enviado no evento terminal |
| demais (`on_chain_*`, `on_chat_model_start`…) | ignorados |

## Saída das ferramentas

O `output` de `tool.completed` depende da ferramenta. A interface renderiza o card a partir desse JSON, e não do texto do modelo.

`get_weather`, definida em `WeatherReportSchema`:

```json
{
  "city": "Recife",
  "temperatureC": 30,
  "feelsLikeC": 29,
  "condition": "cloudy",
  "conditionLabel": "Nublado",
  "humidityPct": 35,
  "windKmh": 24,
  "simulated": true
}
```

- `condition` pode ser `sunny`, `partly_cloudy`, `cloudy`, `rain` ou `storm`. A interface usa esse campo para escolher o ícone.
- `conditionLabel` é o texto pronto para exibir.

## Como mudar o contrato

1. Edite `src/events.ts`.
2. Rode `npm run build:schema`, que regenera `schema/*.json` (eventos, requisição e `weather-report`).
3. Atualize `server/app/contract.py` (o limite `MAX_MESSAGE_CHARS` também existe lá, com o mesmo nome).
4. Rode `npm test`. O teste `test_every_event_matches_the_shared_contract` falha se os dois lados divergirem.
