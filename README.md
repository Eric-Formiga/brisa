# Brisa: chatbot com streaming e ferramentas

O frontend é em Next.js e o backend em FastAPI, com um agente LangGraph. A resposta chega aos poucos via SSE. O servidor guarda o histórico de cada conversa (thread) no Redis, e o cliente manda só a pergunta nova.

## Como rodar

Requisitos: Node 24, Python 3.12 (o `langgraph-checkpoint-redis` ainda não suporta 3.15) e Docker (ou OrbStack).

```bash
npm install            # frontend + contrato (npm workspaces)
npm run setup:server   # cria server/.venv e instala as dependências Python
docker compose up -d   # Redis (memória das conversas) e Postgres
```

Se o `python3` da máquina não for 3.12, crie o venv apontando para ele: `cd server && python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`.

Preencha `OPENAI_API_KEY` no arquivo `.env` da raiz. Os valores recomendados estão em `.env.example`: `OPENAI_MODEL=gpt-6-luna` e `OPENAI_REASONING_EFFORT=low`. Depois, em dois terminais:

```bash
npm run dev:server     # http://localhost:8000
npm run dev:web        # http://localhost:3000
```

Faça uma pergunta como "Como está o tempo em Recife?". Na tela aparecem, em ordem:
1. o card "Consultando o clima em Recife…" com o contador de segundos;
2. cerca de 5 s depois, o card com os dados da ferramenta;
3. o texto da resposta, chegando aos poucos;
4. embaixo da resposta, o consumo dela: chamadas ao modelo, tokens de entrada e saída e custo em US$.

No cabeçalho fica o total da sessão (respostas, tokens e custo). Recarregar a página começa uma conversa nova: o total zera e o agente não lembra a anterior.

A conversa fica no Redis enquanto estiver em uso e expira depois de `CHECKPOINT_TTL_MINUTES` minutos parada (padrão 60). Para ver a expiração acontecer, suba o servidor com `CHECKPOINT_TTL_MINUTES=1 npm run dev:server`, converse, espere um minuto e pergunte algo da conversa. Os botões acima do campo de texto enviam perguntas de exemplo.

Para ver os frames crus, sem o navegador:

```bash
curl -N -X POST http://localhost:8000/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"threadId":"3f12ca05-1c39-49d9-ae5a-e5e8da450fbc","message":"Como está o tempo em Recife?"}'
```

Repita com o mesmo `threadId` e uma pergunta de continuação ("E amanhã?"): o servidor usa o histórico daquela thread.

Testes (não precisam de chave; o backend usa um modelo roteirizado, `server/tests/scripted_model.py`, que transmite texto e chamadas de ferramenta como o real). Os testes de integração com o Redis são pulados se ele não estiver no ar:

```bash
npm test               # web (node:test) + server (pytest)
```

## Onde fica cada coisa

```
contract/                 contrato de eventos: fonte única (zod) + JSON Schema gerado
server/app/
├── main.py               montagem do FastAPI; create_app() é o ponto de composição
├── boot.py               inicialização no lifespan: Redis (checkpointer) → grafo
├── config.py             leitura do .env (falha cedo se faltar chave)
├── contract.py           espelho Pydantic do contrato (contract/src/events.ts)
├── api/chat_route.py     POST /api/chat: valida, aplica o limite por IP e transmite em SSE
├── api/rate_limit.py     limite de perguntas por IP (janela deslizante)
├── agent/graph.py        o grafo: nós agent e tools, aresta condicional, estado, checkpointer
├── agent/run_agent.py    executa uma rodada e garante início e fim dos eventos
├── agent/model.py        cria o ChatOpenAI e traduz os erros do provedor
├── agent/pricing.py      preço por modelo, para calcular o custo de cada resposta
├── events/map_event.py   tradução: evento do LangChain → evento do contrato
├── events/usage.py       soma os tokens de todas as chamadas ao modelo de uma resposta
└── tools/weather.py      ferramenta de clima simulada (5 s, dados por cidade)
server/tests/             pytest; helpers.py e scripted_model.py são a base dos testes
server/evals/             avaliação de modelos (usa a chave e custa centavos)
web/src/
├── lib/sse-parser.ts     bytes → frames SSE (frames e UTF-8 partidos entre chunks)
├── lib/chat-client.ts    fetch POST → eventos validados, sempre com um terminal
├── lib/format.ts         tokens, US$ e plural
├── state/chat-reducer.ts estado da conversa como função pura (glossário no topo)
├── state/chat-request.ts pedido de cada pergunta: threadId + mensagem
├── state/session-usage.ts consumo acumulado da sessão
├── hooks/use-chat.ts     liga cliente + reducer ao React
└── components/           só renderização; ChatView é a fronteira "use client"
    └── tools/            ToolCallCard (genérico) e WeatherCard (tudo do clima)
```

O grafo:

```
START → agent ──tem tool_calls?──sim──→ tools ──→ agent
                     └──não──→ END
```

Regra de dependência: cada camada conhece apenas a vizinha.
- **Grafo:** não sabe nada de HTTP.
- **Rota HTTP:** não sabe nada de LangChain.
- **Componentes:** não sabem nada de rede.

O protocolo completo está em [`contract/README.md`](contract/README.md).

## Decisões

- **`astream_events` v2.** A v3 existe, mas depende de `langchain-protocol` 0.0.x, que ainda é pré-estável. Uma migração mexeria só em `run_agent.py` e `map_event.py`.
- **Grafo montado à mão** (`StateGraph` + `MessagesState`), sem o agente pronto da biblioteca, para que a topologia fique explícita.
- **SSE nativo do FastAPI** (`EventSourceResponse`). Ele cuida do enquadramento dos frames e do keep-alive (`: ping` a cada 15 s).
- **`POST` + `fetch` no cliente.** O `EventSource` só faz `GET` sem corpo.
- **Cancelamento.** Se o cliente fecha a conexão, a geração do modelo é cancelada.
- **Histórico no servidor, por thread.** O cliente gera o `threadId` na primeira pergunta (não ao abrir a página, para recarregar não criar conversa vazia) e manda só `{threadId, message}`. O checkpointer do LangGraph no Redis guarda o estado da thread e o grafo recebe só a mensagem nova. O cliente não decide o que o modelo vê.
- **Redis com TTL como memória de curto prazo.** O checkpoint serve para continuar uma conversa em uso e retomar uma execução interrompida, não para guardar a conversa para sempre. `refresh_on_read` renova o prazo a cada leitura, então só expira a conversa parada.
- **Pedido de ferramenta sem resposta é fechado antes de ir ao modelo.** Se a execução é cortada entre os nós agent e tools (aba fechada, limite de recursão), o histórico salvo fica com um tool_call órfão, que a OpenAI recusa. O grafo acrescenta uma resposta sintética só no que vai ao modelo, sem reescrever o estado salvo.
- **`content_and_artifact` na ferramenta.** O modelo lê o JSON como texto, e a interface recebe o objeto estruturado (o `artifact`) para montar o card.
- **`handle_tool_errors=True` no `ToolNode`.** Sem isso, uma exceção na ferramenta derrubaria o grafo inteiro. Com ele, o modelo recebe o erro e continua a resposta.
- **`recursion_limit=10`.** Permite no máximo 4 rodadas de ferramenta, o que evita um modelo preso em laço gastando tokens.
- **Limite de 30 perguntas por hora por IP.** A API é pública e usa a sua chave: o limite barra um script em loop, e quem passa dele recebe `429` com o tempo de espera. A contagem fica em memória, então numa hospedagem serverless ela é por instância e não exata; o teto de gasto de verdade é o limite configurado no painel da OpenAI. Configurável por `RATE_LIMIT_REQUESTS` e `RATE_LIMIT_WINDOW_SECONDS` (veja `.env.example`).

## Modelo e avaliação

Para comparar modelos no fluxo real do app (mesmo grafo, mesma ferramenta), rode:

```bash
cd server && .venv/bin/python -m evals.compare_models --repeats 3
```

Resultado em 28/11/2026, com 4 casos × 3 repetições. Os tempos não incluem os 5 s simulados da ferramenta.

| Configuração | Acertos | 1º sinal | Total | US$/pergunta | Perguntas com US$ 5 |
|---|---|---|---|---|---|
| **`gpt-6-luna` / `low`** (padrão) | 12/12 | 0,9 s | 1,9 s | 0,00007 | ~68.000 |
| `gpt-6-luna` / `none` | 12/12 | 1,0 s | 2,0 s | 0,00007 | ~68.000 |
| `gpt-6.1-terra` / `low` | 12/12 | 1,4 s | 2,8 s | 0,00072 | ~6.900 |

## Status

- [x] Etapa 1: arquitetura e contrato
- [x] Etapa 2: texto em streaming de ponta a ponta
- [x] Etapa 3: ferramenta de clima simulada (5 s) e card na interface
