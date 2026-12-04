# Brisa: chatbot com streaming e ferramentas

O frontend é em Next.js e o backend em FastAPI, com um agente LangGraph. A resposta chega aos poucos via SSE. O servidor guarda o histórico de cada conversa (thread) no Redis, e o cliente manda só a pergunta nova. Quando a conversa cresce, as mensagens antigas viram um resumo, injetado no system prompt. Resumo e mensagens ficam também no Postgres, para a conversa sobreviver quando o Redis expira.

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

No cabeçalho fica o total da sessão (respostas, tokens e custo). Recarregar a página começa uma conversa nova: o total zera e o agente não lembra a anterior. Os botões acima do campo de texto enviam perguntas de exemplo.

### Memória

| | Curto prazo | Longo prazo |
|---|---|---|
| Onde | Redis (checkpointer do LangGraph) | Postgres (`sessions`, `memory_summaries`, `transcript`) |
| O quê | o estado da thread: as mensagens recentes e o resumo | a sessão, cada resumo gerado e cada mensagem, em ordem |
| Quanto tempo | `CHECKPOINT_TTL_MINUTES` sem uso (padrão 60) | sem prazo |

As três tabelas:
- `sessions`: uma linha por conversa (título vindo da primeira mensagem, plataforma, criação e último uso).
- `memory_summaries`: os resumos da conversa, acumulando. O mais recente é o que vai para o contexto.
- `transcript`: cada mensagem inteira (pergunta, resposta, chamada e resultado de ferramenta), numerada por `seq`. A coluna `message` guarda o JSON que o LangChain produz, e a chave é `(thread_id, seq)`.

O caminho de uma pergunta:
1. O nó `memory` registra a sessão e grava no `transcript` a pergunta (e o que tiver ficado para trás numa rodada que falhou).
2. Se a thread chegou fria (o Redis expirou), ele reconstrói o contexto: o último resumo mais as mensagens do `transcript` que vêm depois do que o resumo cobre.
3. Se o histórico passou de `SUMMARY_TRIGGER_TOKENS` (padrão 2000), tudo antes dos últimos `SUMMARY_KEEP_TURNS` turnos vira resumo. O resumo vai para o system prompt, entre `<resumo_da_conversa>`, e as mensagens resumidas saem do histórico (no `transcript` elas continuam).
4. O agente responde, com ou sem ferramenta.
5. O nó `persist` grava no `transcript` a resposta e as ferramentas do turno.

O `transcript` recebe só mensagens completas, nunca os pedaços do streaming.

Para ver tudo acontecer em poucos minutos:

```bash
CHECKPOINT_TTL_MINUTES=1 SUMMARY_TRIGGER_TOKENS=150 npm run dev:server
```

Converse por uns quatro turnos (o resumo aparece em `memory_summaries`), espere um minuto parado e pergunte algo do começo e algo do fim da conversa: o começo vem do resumo, o fim vem do `transcript`. Para olhar o banco: `docker compose exec postgres psql -U brisa -c 'select * from memory_summaries'` (ou `transcript`).

### Observabilidade (LangSmith)

Cada pergunta vira um trace no LangSmith: dá para ver o que o modelo recebeu de verdade, sem `print` no código. Para ligar, crie uma API key em [smith.langchain.com](https://smith.langchain.com) (o plano gratuito basta) e preencha no `.env`:

```
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2_...
LANGSMITH_PROJECT=brisa
```

Reinicie o servidor e faça perguntas. No trace de cada pergunta, procure:
- o nó `memory`: o que foi reconstruído e se houve compactação;
- a chamada `summarize` (só nas perguntas que disparam o resumo): o prompt de compactação, a conversa enviada e o resumo gerado;
- o nó `agent`: a `SystemMessage` com o `<resumo_da_conversa>` dentro, e o histórico que sobrou;
- o nó `persist`: o que foi gravado no `transcript` no fim do turno.

Sem `LANGSMITH_TRACING=true`, nada é enviado. Os testes nunca ligam o tracing.

Para ver os frames crus, sem o navegador:

```bash
curl -N -X POST http://localhost:8000/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"threadId":"3f12ca05-1c39-49d9-ae5a-e5e8da450fbc","message":"Como está o tempo em Recife?"}'
```

Repita com o mesmo `threadId` e uma pergunta de continuação ("E amanhã?"): o servidor usa o histórico daquela thread.

Testes (não precisam de chave; o backend usa um modelo roteirizado, `server/tests/scripted_model.py`, que transmite texto e chamadas de ferramenta como o real). Os testes de integração com Redis e Postgres são pulados se eles não estiverem no ar:

```bash
npm test               # web (node:test) + server (pytest)
```

## Onde fica cada coisa

```
contract/                 contrato de eventos: fonte única (zod) + JSON Schema gerado
server/app/
├── main.py               montagem do FastAPI; create_app() é o ponto de composição
├── boot.py               inicialização no lifespan: Redis (checkpointer) → Postgres → grafo
├── config.py             leitura do .env (falha cedo se faltar chave) e cópia dele para o ambiente
├── contract.py           espelho Pydantic do contrato (contract/src/events.ts)
├── api/chat_route.py     POST /api/chat: valida, aplica o limite por IP e transmite em SSE
├── api/rate_limit.py     limite de perguntas por IP (janela deslizante)
├── agent/graph.py        o grafo: nós memory, agent, tools e persist; estado com resumo; system prompt
├── agent/run_agent.py    executa uma rodada e garante início e fim dos eventos
├── agent/model.py        cria o ChatOpenAI e traduz os erros do provedor
├── agent/pricing.py      preço por modelo, para calcular o custo de cada resposta
├── memory/store.py       interface da memória de longo prazo (sessão, resumos, transcript) + versão em memória
├── memory/postgres.py    a mesma interface no Postgres, com o esquema das tabelas
├── memory/summarize.py   prompt de compactação e corte do histórico em turnos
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
START → memory → agent ──tem tool_calls?──sim──→ tools ──→ agent
                       └──não──→ persist → END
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
- **Resumo em tabela própria, não numa coluna da sessão.** Memória é uma entidade: os resumos se acumulam (o mais recente vai para o contexto, os antigos ficam para auditoria) e podem ganhar outros escopos depois, como por usuário, sem mexer na sessão.
- **Resumo no system prompt, delimitado.** Uma mensagem de usuário com o resumo faria o modelo achar que o usuário disse aquilo. As tags `<resumo_da_conversa>` marcam que é informação sobre a conversa, não instrução, e o prompt de compactação manda ignorar pedidos de mudança de comportamento dentro da conversa resumida.
- **Compactação síncrona, no caminho da resposta.** É mais simples e aparece no mesmo trace da resposta. Custa alguns segundos a mais na pergunta que dispara o resumo, que acontece raramente num chat de clima. A chamada leva a tag `memory:summarize`: o texto não vai para a tela, mas o custo entra no consumo da resposta.
- **Transcript além do resumo.** O resumo só cobre as mensagens antigas; os últimos turnos ficavam só no Redis e sumiam com o TTL. O `transcript` guarda todas as mensagens, então a thread fria volta com o resumo e com os últimos turnos inteiros.
- **Gravar o transcript no começo e no fim do turno, sem duplicar.** No começo vai a pergunta (e o que uma rodada com falha deixou para trás); no fim, a resposta. Cada mensagem tem um `seq` fixo, e gravar o mesmo `seq` de novo não faz nada. A mensagem é salva como o LangChain a serializa, para voltar ao modelo sem tradução.
- **O LangSmith lê o ambiente do processo.** O `Settings` lê o `.env` só para dentro de si, então `create_app` copia o `.env` para o ambiente antes de tudo (`export_env_file`). Variável já definida no ambiente, como na hospedagem, vale mais que o arquivo.
- **O corte é sempre no começo de um turno.** Assim um pedido de ferramenta nunca fica separado do resultado dele, o que a OpenAI recusaria.
- **Pedido de ferramenta sem resposta é fechado antes de ir ao modelo.** Se a execução é cortada entre os nós agent e tools (aba fechada, limite de recursão), o histórico salvo fica com um tool_call órfão, que a OpenAI recusa. O grafo acrescenta uma resposta sintética só no que vai ao modelo, sem reescrever o estado salvo.
- **`content_and_artifact` na ferramenta.** O modelo lê o JSON como texto, e a interface recebe o objeto estruturado (o `artifact`) para montar o card.
- **`handle_tool_errors=True` no `ToolNode`.** Sem isso, uma exceção na ferramenta derrubaria o grafo inteiro. Com ele, o modelo recebe o erro e continua a resposta.
- **`recursion_limit=10`.** Permite no máximo 4 rodadas de ferramenta, o que evita um modelo preso em laço gastando tokens.
- **Limite de 30 perguntas por hora por IP.** A API é pública e usa a sua chave: o limite barra um script em loop, e quem passa dele recebe `429` com o tempo de espera. A contagem fica em memória, então numa hospedagem serverless ela é por instância e não exata; o teto de gasto de verdade é o limite configurado no painel da OpenAI. Configurável por `RATE_LIMIT_REQUESTS` e `RATE_LIMIT_WINDOW_SECONDS` (veja `.env.example`).

## Decisão de produto: que memória a Brisa tem

A Brisa é um chat de clima na web, sem login. A pessoa abre, pergunta do tempo em uma ou duas cidades, às vezes conta um plano ("vou a Salvador na sexta") e volta a perguntar.

- **Threads, não sessões que morrem.** Cada conversa tem um `threadId` e pode continuar enquanto o usuário quiser. Não há um "fim de atendimento" como num WhatsApp de suporte, então não há motivo para apagar a conversa de propósito.
- **Redis com TTL de 60 min como memória quente.** Cobre a conversa em andamento e a retomada de uma execução interrompida. Sessenta minutos sem uso é o bastante para uma conversa de clima.
- **Resumo para conversas longas.** Um chat de clima raramente passa de 2000 tokens, mas quando passa, o resumo mantém nome, cidades, dados já informados e planos sem carregar o histórico inteiro.
- **Transcript para a thread que esfriou.** Num teste com o modelo real, depois que o Redis expirou, a Brisa lembrou o nome e a cidade (estavam no resumo), mas esqueceu a viagem a Salvador, que estava nos últimos turnos, ainda não resumidos. Com o `transcript`, esses turnos voltam do Postgres.

Ficou de fora, de propósito:
- **Fatos sobre o usuário entre conversas** (observations, perfil). Sem login, não há usuário para guardar o fato. Cada conversa só lembra de si.
- **Tombstone, rewind e fork.** A interface não permite editar uma mensagem antiga nem ramificar a conversa.
- **Reconstruir a conversa na tela ao recarregar a página.** O `transcript` já guarda o necessário; falta uma rota que devolva os turnos e o front abrir a thread pela URL.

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
- [x] Etapa 4: memória — histórico por thread no Redis (TTL), resumo, sessões e transcript no Postgres, tracing no LangSmith
