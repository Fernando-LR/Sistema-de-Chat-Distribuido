# ROADMAP.md — Sistema de Chat Distribuído

Última atualização: 24/11/2026 (fim da P6). Entrega e apresentação: **segunda, 30/11/2026**.
Datas são **estimativas**, não compromissos. Os IDs são estáveis: novas tarefas ganham novos IDs, sem renumerar.

Status: Not started · Ready · In progress · Blocked · Completed · Deferred · Cancelled.
Prioridade: Crítica (bloqueia o resto) · Alta · Média · Baixa.

## Resumo de progresso
- Concluído: **P0 a P6 (P6.T3 adiada)** (a P4 e a P5 estavam previstas para Qua 25 a Sex 27 e terminaram em Sáb 21: cerca de 6 dias de folga). Auth completo (20 testes unitários); Chat com REST, WebSocket, distribuição por Redis Streams e replay por `seq` (50 testes unitários); testes pela borda em `tests/` (`ws_smoke.py`, `ws_cross.py`, `ws_failover.py`).
- Medição da P3: recuperação de uma réplica derrubada em **10,8 s** com o HAProxy original; **2,7 a 2,9 s** (3 rodadas, 1 tentativa cada) depois do ajuste de timeouts e health checks (D-025).
- Front-end (P4): Alpine.js sem build, tempo real por WebSocket com reconexão, `sync` e deduplicação; responsivo; indicador de réplica. Validado pelo autor no navegador em 21/11, incluindo queda de réplica.
- Medições da P5: 12 testes de integração passando; 27 execuções de carga (1, 2 e 4 réplicas × 3 perfis × 3 repetições) com 0 perdas, 0 duplicatas e 0 erros; ganho sub-linear (1→2 réplicas: +19% a +22% de vazão); carga do enunciado com p95 de 148 a 320 ms; falha de réplica sob carga recuperada em até 2,8 s sem perda de mensagens. Diagnóstico e correção de um defeito de balanceamento do HAProxy (D-028).
- P6: reinício automático validado (7 serviços reiniciam sozinhos em 5 a 11 s com `kill -9` no processo; `docker kill` não reinicia por ser parada manual para o Docker); roteiro e script de demonstração prontos (mantidos fora do repositório, por serem material de bastidor); diagrama de arquitetura em `docs/arquitetura.png`. A professora pediu foco em **escalabilidade, redundância e nos testes do PDF** (24/11).
- Ativo: **P7** (relatório) e **P8** (congelamento e ensaio).
- Bloqueado: nada.
- Calendário: Qui 19, Sex 20, Sáb 21, Dom 22, Seg 23, Ter 24, Qua 25, Qui 26, Sex 27, Sáb 28, Dom 29, **Seg 30**.

## Caminho crítico
P0 → P1 (Auth) → P2 (Chat núcleo) → P3 (distribuição) → P5 (testes e experimentos) → P8 (congelamento). O front-end (P4) e o relatório (P7) correm em paralelo depois de P2/P3.

## Regra de corte (se atrasar)
Cortar nesta ordem: S1 a S5 (opcionais) → P6.T4 (escala dinâmica) → polimento do front-end (P4.T5) → RF-16. **Nunca cortar:** P3 (distribuição), P5.T2 a P5.T4 (carga e falha), vídeo de reserva (P6.T3), relatório.

---

## P0 — Fundação (Qui 19 – Sex 20) · Crítica
**Objetivo:** ambiente e esqueleto que provam o balanceamento desde o primeiro dia.

| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P0.T0 | Ambiente: Ubuntu 24.04 em WSL2 + Docker Engine + Compose | — | `docker run hello-world` funcionando (evidência: saída do autor em 19/11) | Completed |
| P0.T1 | Repositório Git e GitHub; estrutura do monorepo; `.gitignore`; `.env.example`; README inicial | P0.T0 | Repositório com `services/`, `frontend/`, `infra/`, `tests/`, `docs/`; URL disponível (evidência: autor confirmou as pastas no GitHub em 19/11) | Completed |
| P0.T2 | Compose esqueleto: `postgres-auth`, `postgres-chat`, `redis`, `haproxy` com healthchecks e página de estatísticas | P0.T1 | `docker compose up` sobe tudo saudável; `docker-compose.yml` fica na raiz do repo e o `haproxy.cfg` em `infra/haproxy/` (evidência: 4 contêineres healthy, PONG do Redis, `select 1` nos dois Postgres, 503 do HAProxy sem backend e página de estatísticas em :8404, relatados pelo autor em 19/11) | Completed |
| P0.T3 | Esqueleto FastAPI dos dois serviços (Dockerfile, `/health`, `/whoami` com hostname), 2 réplicas de cada atrás do HAProxy | P0.T2 | `curl` repetido em `/auth/whoami` e `/api/whoami` alterna entre réplicas (evidência: autor mostrou 2 réplicas de cada serviço alternando no curl, queda e religação de chat-1 sem interrupção do serviço e `--scale chat=4` com 4 réplicas respondendo, em 19/11) | Completed |

**Entregável:** esqueleto reproduzível com balanceamento comprovado.

## P1 — Serviço de Autenticação (Sex 20 – Sáb 21) · Crítica

| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P1.T1 | Esquema `users` e acesso ao banco (SQLAlchemy async + script de criação) | P0.T3 | Tabela criada ao subir o serviço (com lock para as duas réplicas não criarem ao mesmo tempo) (evidência: `psql` mostrou a tabela `users` com a linha de alice; as duas réplicas subiram sem erro, em 19/11) | Completed |
| P1.T2 | `POST /auth/register` e `POST /auth/login` (hash em thread pool) | P1.T1 | Registro e login funcionam; senha nunca em texto (evidência: register 201, duplicado 409, login com token, senha errada 401 e hash `$2b$12$` no banco, em 19/11) | Completed |
| P1.T3 | JWT RS256: par de chaves, assinatura no Auth, chave pública montada no Chat | P1.T2 | Token decodificável só com a chave pública; expira (emissão confirmada: payload com iss, sub, username, iat e exp, validade de 3600 s; rejeição provada em P1.T5: token expirado, assinado com outra chave e emissor errado foram rejeitados nos testes) | Completed |
| P1.T4 | `GET /auth/users?q=` autenticado | P1.T3 | Retorna usuários sem dados sensíveis (evidência: busca com token retornou bob, sem token 401, e `ids` resolve usuários; também aceita `ids` para o Chat resolver nomes. Os ids de usuário não são contíguos: bob recebeu o id 3 porque o cadastro duplicado de alice consumiu o id 2) | Completed |
| P1.T5 | Testes unitários do Auth (credenciais, hash, JWT expirado/adulterado) | P1.T2, P1.T3 | pytest verde (evidência: 20 testes passaram em 1,44 s, em 19/11; ficam em `services/auth/tests`) | Completed |

## P2 — Serviço de Chat: núcleo (Sáb 21 – Seg 23) · Crítica

| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P2.T1 | Esquema: `conversations`, `members`, `messages` (com `client_msg_id` único e restrição única `(conversation_id, seq)`) | P0.T3 | Tabelas criadas; índice único do par 1:1 (evidência: `\dt` mostra as 3 tabelas e o segundo POST do mesmo par devolveu 200 com o mesmo id, 20/11) | Completed |
| P2.T2 | Validação do JWT como dependência FastAPI (REST e WebSocket) | P1.T3 | Token inválido → 401 (evidência: 401 sem token e 403 para não membro, 20/11) | Completed |
| P2.T3 | REST: criar 1:1 e grupo, listar conversas, membros, histórico paginado | P2.T1, P2.T2 | Endpoints respondem; autorização por membro (evidência: curl via HAProxy, 1:1 201/200, grupo, histórico com `after_seq`, lista de conversas, idempotência, 20/11). Inclui também `POST .../messages` (REST) | Completed |
| P2.T4 | WebSocket: autenticar, receber mensagem, persistir de forma idempotente, devolver confirmação com `id` | P2.T2, P2.T3 | Mensagem aparece no banco; reenvio não duplica. Protocolo em D-022; código em `services/chat/app/ws.py` (evidência: `tests/ws_smoke.py` com 11 verificações OK via HAProxy: autenticação 4401, ack com seq, reenvio idempotente, forbidden, bad_request, rajada de 10 em ordem, histórico REST; 20/11) | Completed |
| P2.T5 | Entrega local: gerenciador de conexões por conversa na mesma réplica | P2.T4 | Dois clientes na mesma réplica conversam (evidência: alice, bob e carol receberam o evento na mesma réplica, 20/11; a entrega entre réplicas diferentes é a P3) | Completed |
| P2.T6 | Testes unitários do Chat (persistência, autorização, idempotência) | P2.T4 | pytest verde (evidência: 39 testes passaram na máquina do autor em 20/11; 50 com os testes do `sync`) | Completed |

## P3 — Distribuição entre réplicas (Seg 23 – Ter 24) · Crítica
**Objetivo:** o coração do trabalho. D-009 confirmado em 19/11.

| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P3.T1 | Publicar evento no stream do Redis após persistir (`XADD` com `MAXLEN`) | P2.T4 | Evento aparece no stream (evidência: `xlen chat:events` = 57 e último item com a mensagem e `member_ids`, 20/11) | Completed |
| P3.T2 | Consumidor em cada réplica (`XREAD` sem consumer group) que entrega às conexões locais | P3.T1 | Usuários em réplicas diferentes recebem a mensagem (evidência: `tests/ws_cross.py` com 2 e com 4 réplicas, alice e bob em réplicas diferentes, 5 verificações OK; `ws_smoke.py` com 3 usuários em 3 réplicas; log sem erros após ajustar os timeouts do cliente Redis, D-024) | Completed |
| P3.T3 | Replay na reconexão: mensagem `sync` com o último `seq` de cada conversa; servidor lê do PostgreSQL (D-023) | P2.T3 | Mensagens enviadas durante a queda chegam ao reconectar (evidência: 6 testes unitários do `sync` e `ws_failover.py`: 5 mensagens perdidas recuperadas, sem lacunas, 20/11) | Completed |
| P3.T4 | Compose com 2 e 4 réplicas do Chat; HAProxy `leastconn`, health checks ativos, `timeout tunnel` para WebSocket | P3.T2 | HAProxy distribui e marca réplica como DOWN (evidência: 2 e 4 réplicas com WebSocket; `docker stop` derruba a réplica e o tráfego segue; timeouts e health checks ajustados em D-025, 20/11) | Completed |
| P3.T5 | Teste manual: dois clientes em réplicas diferentes; derrubar uma réplica | P3.T3, P3.T4 | Chat continua; nada se perde (evidência: `tests/ws_failover.py`, 3 rodadas, `RESULTADO: tudo certo`, recuperação em 2,7 a 2,9 s, 20/11) | Completed |

## P4 — Front-end (Ter 24 – Qua 25) · Alta · em paralelo com P3

| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P4.T1 | Contêiner estático (nginx) para o front e rota `/` no HAProxy | P0.T3 | Página carrega pela mesma origem (evidência: serviço `web` com 2 réplicas e healthcheck atrás do HAProxy, `localhost:8080` serve a página; autor, 21/11) | Completed |
| P4.T2 | Telas de registro e login (guarda o JWT) | P1.T3, P4.T1 | Login funciona pelo navegador (evidência: autor fez os 6 passos de teste em `localhost:8080`, 21/11; sessão em `sessionStorage`; 401 volta ao login) | Completed |
| P4.T3 | Lista de conversas; criar 1:1 e grupo (busca de usuários) | P2.T3 | Fluxos completos na interface (evidência: os 6 passos de teste passaram no navegador do autor, 21/11) | Completed |
| P4.T4 | Área de mensagens via WebSocket; reconexão com backoff; `sync` com cursores por conversa ao reconectar (e recarregar a lista de conversas); deduplicação por `(conversation_id, seq)`; envio com UUID | P2.T4, P3.T3 | Mensagens em tempo real e sobrevivem a queda (evidência: autor, 21/11, com duas janelas em réplicas diferentes: mensagens em tempo real, contador de não lidas, `docker stop` de uma réplica e das duas, reconexão e recebimento do que faltou, mensagem escrita offline enviada ao reconectar, "carregar mensagens anteriores" numa conversa longa. Testes automáticos no navegador, com servidor simulado: 9 cenários) | Completed |
| P4.T5 | CSS responsivo e indicador da réplica (RF-15) | P4.T4 | Usável em tela pequena; réplica visível (evidência: autor conferiu no modo celular do navegador e em 800 px, 21/11; indicador também no cabeçalho da conversa no celular; sem rolagem horizontal de 320 a 1100 px nos testes automáticos) | Completed |

## P5 — Testes e experimentos (Qua 25 – Sex 27) · Alta

| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P5.T1 | Testes de integração: Auth→Chat (login, token, enviar mensagem) e Front→Back (API via HAProxy) | P3.T4 | pytest contra o Compose passa | Completed. Evidência: 12 testes passam contra o Compose (`tests/test_integration.py`: Auth, Auth→Chat, Front→Back, WebSocket entre réplicas) |
| P5.T2 | Script de carga: 100 usuários, 20 grupos, login, N mensagens, latência fim-a-fim, perdas, duplicatas; saída CSV | P3.T4 | Execução completa reproduzível | Completed. Evidência: `tests/load.py`: 100 usuários, 20 grupos, 18.000/18.000 entregas, CSV de latências e `summary.csv` |
| P5.T3 | Experimentos com 1, 2 e 4 réplicas, 3 repetições cada, na tomada e em modo desempenho | P5.T2 | CSVs por cenário | Completed. Evidência: `tests/run_experiments.sh`: 27 execuções válidas em `tests/results/summary.csv`; evidências do diagnóstico em `tests/evidencias`; defeito do HAProxy corrigido (D-028) |
| P5.T4 | Cenário de falha: derrubar uma réplica durante a carga | P5.T2 | Perdas e tempo de recuperação medidos | Completed. Evidência: `tests/failover.py`: `docker kill` e `docker stop` sob carga; recuperação p95 2,7 s; 0 mensagens perdidas de vez (`tests/results/falha_summary.csv`) |
| P5.T5 | Gráficos e tabelas (matplotlib) para o relatório | P5.T3, P5.T4 | Figuras prontas | Completed. Evidência: `tests/plot_results.py`: `tests/results/figures/escalabilidade.png/.svg` e `tabela_resultados.md` |

## P6 — Resiliência e demonstração (Sex 27 – Sáb 28) · Média/Alta

| ID | Tarefa | Prio | Depende | Entrega / verificação | Status |
|---|---|---|---|---|---|
| P6.T1 | `restart: unless-stopped` e healthchecks em todos os serviços | Alta | P3.T4 | Contêiner derrubado volta sozinho | Completed. Evidência: `restart: unless-stopped` em todos os serviços (inclui `web`); `kill -9` no processo: chat 6,1 s, auth 6,7 s, web 10,7 s, redis 5,9 s, postgres-chat 5,4 s, postgres-auth 6,7 s, haproxy 5,9 s até `healthy`; sistema íntegro depois (12 testes de integração e `ws_cross.py` passam) |
| P6.T2 | Roteiro escrito da demonstração e ensaio completo | Alta | P5.T4 | Roteiro de 1 página que caiba em 10 a 15 min (sem slides: a demonstração e a página de estatísticas do HAProxy são o material visual); ensaio sem erros | Completed. Evidência: roteiro de 13 min e script guiado `demo.sh`, fora do repositório (bastidor); a validação final é o ensaio P8.T3 |
| P6.T3 | Vídeo de reserva da demonstração | Alta | P6.T2 | Arquivo de vídeo | Deferred. Vídeo de reserva adiado por decisão do autor (24/11); retomar se sobrar tempo |
| P6.T4 | Escala dinâmica (`--scale` + `server-template` do HAProxy) | Baixa | P6.T1 | Novas réplicas entram sem editar o HAProxy. Antecipada: o `server-template` já entra em P0.T2, porque os experimentos com 1/2/4 réplicas (P5.T3) dependem disso; validado para HTTP em 19/11 (`--scale chat=4` e de volta a 2; 4 réplicas responderam); revalidado com WebSocket em 20/11 (`ws_cross.py` e `ws_smoke.py` com 4 réplicas) | Completed |

## P7 — Relatório e apresentação (Qui 26 – Dom 29) · Alta · em paralelo

| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P7.T1 | Esqueleto do relatório no Google Docs (≤ 10 páginas), a partir de DECISIONS.md | P3.T2 | Estrutura e seções | Not started |
| P7.T2 | Seção de arquitetura e decisões de projeto (incluindo limites e SPOFs) | P7.T1 | Texto com diagrama | Not started |
| P7.T3 | Seção de testes e resultados (figuras do P5.T5) | P5.T5 | Tabelas e análise | Not started |
| P7.T4 | URL do repositório e revisão do limite de páginas | P7.T3 | Relatório final | Not started |
| P7.T5 | Slides (cancelada: sem slides, apresentação de 10 a 15 min; decisão D-020) | — | — | Cancelled |

## P8 — Congelamento e ensaio (Sáb 28 – Dom 29) · Crítica
| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P8.T1 | Congelar o código (tag `v1.0` no Git) em Sáb 28 à noite | P5, P6.T1 | Tag criada; nada novo depois | Not started |
| P8.T2 | Clone limpo + `docker compose up` do zero, seguindo o README | P8.T1 | Sistema sobe sem intervenção | Not started |
| P8.T3 | Ensaio da apresentação na tomada, com o laptop que será usado | P6.T2 | Demo sem falhas | Not started |
| P8.T4 | Conferir que a professora tem acesso ao repositório privado (convite aceito; abrir o link do relatório com a conta dela ou em janela anônima) | P0.T1 | Link abre para a professora | Not started |

**Segunda 30/11:** entregar relatório e apresentar.

## Backlog opcional (Baixa)
| ID | Item | Observação |
|---|---|---|
| S1 | Replicação do PostgreSQL (primário + réplica streaming, failover manual) | D-006 meta opcional |
| S2 | Locust para gráficos ao vivo | Bônus (D-011) |
| S3 | Confirmações de entrega/leitura (RF-16) | |
| S4 | Demonstração de queda de Postgres/Redis | Mostra os SPOFs |
| S5 | Refresh token | |
