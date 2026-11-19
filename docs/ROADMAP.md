# ROADMAP.md — Sistema de Chat Distribuído

Última atualização: 19/11/2026. Entrega e apresentação: **segunda, 30/11/2026**.
Datas são **estimativas**, não compromissos. Os IDs são estáveis: novas tarefas ganham novos IDs, sem renumerar.

Status: Not started · Ready · In progress · Blocked · Completed · Deferred · Cancelled.
Prioridade: Crítica (bloqueia o resto) · Alta · Média · Baixa.

## Resumo de progresso
- Concluído: P0.T0 (ambiente WSL2 + Docker).
- Ativo: nenhum. Próxima tarefa: **P0.T1**.
- Bloqueado: P3.T1 e P3.T2 dependem da confirmação de D-009 (Q-01).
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
| P0.T1 | Repositório Git e GitHub; estrutura do monorepo; `.gitignore`; `.env.example`; README inicial | P0.T0 | Repositório com `services/`, `frontend/`, `infra/`, `tests/`, `docs/`; URL disponível | Not started |
| P0.T2 | Compose esqueleto: `postgres-auth`, `postgres-chat`, `redis`, `haproxy` com healthchecks e página de estatísticas | P0.T1 | `docker compose up` sobe tudo saudável | Not started |
| P0.T3 | Esqueleto FastAPI dos dois serviços (Dockerfile, `/health`, `/whoami` com hostname), 2 réplicas de cada atrás do HAProxy | P0.T2 | `curl` repetido em `/auth/whoami` e `/api/whoami` alterna entre réplicas | Not started |

**Entregável:** esqueleto reproduzível com balanceamento comprovado.

## P1 — Serviço de Autenticação (Sex 20 – Sáb 21) · Crítica

| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P1.T1 | Esquema `users` e acesso ao banco (SQLAlchemy async + script de criação) | P0.T3 | Tabela criada ao subir o serviço | Not started |
| P1.T2 | `POST /auth/register` e `POST /auth/login` (hash em thread pool) | P1.T1 | Registro e login funcionam; senha nunca em texto | Not started |
| P1.T3 | JWT RS256: par de chaves, assinatura no Auth, chave pública montada no Chat | P1.T2 | Token decodificável só com a chave pública; expira | Not started |
| P1.T4 | `GET /auth/users?q=` autenticado | P1.T3 | Retorna usuários sem dados sensíveis | Not started |
| P1.T5 | Testes unitários do Auth (credenciais, hash, JWT expirado/adulterado) | P1.T2, P1.T3 | pytest verde | Not started |

## P2 — Serviço de Chat: núcleo (Sáb 21 – Seg 23) · Crítica

| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P2.T1 | Esquema: `conversations`, `members`, `messages` (com `client_msg_id` único e índice `(conversation_id, id)`) | P0.T3 | Tabelas criadas; índice único do par 1:1 | Not started |
| P2.T2 | Validação do JWT como dependência FastAPI (REST e WebSocket) | P1.T3 | Token inválido → 401 | Not started |
| P2.T3 | REST: criar 1:1 e grupo, listar conversas, membros, histórico paginado | P2.T1, P2.T2 | Endpoints respondem; autorização por membro | Not started |
| P2.T4 | WebSocket: autenticar, receber mensagem, persistir de forma idempotente, devolver confirmação com `id` | P2.T2, P2.T3 | Mensagem aparece no banco; reenvio não duplica | Not started |
| P2.T5 | Entrega local: gerenciador de conexões por conversa na mesma réplica | P2.T4 | Dois clientes na mesma réplica conversam | Not started |
| P2.T6 | Testes unitários do Chat (persistência, autorização, idempotência) | P2.T4 | pytest verde | Not started |

## P3 — Distribuição entre réplicas (Seg 23 – Ter 24) · Crítica
**Objetivo:** o coração do trabalho. Depende da confirmação de D-009.

| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P3.T1 | Publicar evento no stream do Redis após persistir (`XADD` com `MAXLEN`) | P2.T4, Q-01 | Evento aparece no stream | Not started |
| P3.T2 | Consumidor em cada réplica (`XREAD` sem consumer group) que entrega às conexões locais | P3.T1 | Usuários em réplicas diferentes recebem a mensagem | Not started |
| P3.T3 | Replay na reconexão: cliente informa `last_id`; servidor lê do PostgreSQL | P2.T3 | Mensagens enviadas durante a queda chegam ao reconectar | Not started |
| P3.T4 | Compose com 2 e 4 réplicas do Chat; HAProxy `leastconn`, health checks ativos, `timeout tunnel` para WebSocket | P3.T2 | HAProxy distribui e marca réplica como DOWN | Not started |
| P3.T5 | Teste manual: dois clientes em réplicas diferentes; derrubar uma réplica | P3.T3, P3.T4 | Chat continua; nada se perde | Not started |

## P4 — Front-end (Ter 24 – Qua 25) · Alta · em paralelo com P3

| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P4.T1 | Contêiner estático (nginx) para o front e rota `/` no HAProxy | P0.T3 | Página carrega pela mesma origem | Not started |
| P4.T2 | Telas de registro e login (guarda o JWT) | P1.T3, P4.T1 | Login funciona pelo navegador | Not started |
| P4.T3 | Lista de conversas; criar 1:1 e grupo (busca de usuários) | P2.T3 | Fluxos completos na interface | Not started |
| P4.T4 | Área de mensagens via WebSocket; reconexão com backoff; deduplicação por `id`; envio com UUID | P2.T4, P3.T3 | Mensagens em tempo real e sobrevivem a queda | Not started |
| P4.T5 | CSS responsivo e indicador da réplica (RF-15) | P4.T4 | Usável em tela pequena; réplica visível | Not started |

## P5 — Testes e experimentos (Qua 25 – Sex 27) · Alta

| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P5.T1 | Testes de integração: Auth→Chat (login, token, enviar mensagem) e Front→Back (API via HAProxy) | P3.T4 | pytest contra o Compose passa | Not started |
| P5.T2 | Script de carga: 100 usuários, 20 grupos, login, N mensagens, latência fim-a-fim, perdas, duplicatas; saída CSV | P3.T4 | Execução completa reproduzível | Not started |
| P5.T3 | Experimentos com 1, 2 e 4 réplicas, 3 repetições cada, na tomada e em modo desempenho | P5.T2 | CSVs por cenário | Not started |
| P5.T4 | Cenário de falha: derrubar uma réplica durante a carga | P5.T2 | Perdas e tempo de recuperação medidos | Not started |
| P5.T5 | Gráficos e tabelas (matplotlib) para o relatório | P5.T3, P5.T4 | Figuras prontas | Not started |

## P6 — Resiliência e demonstração (Sex 27 – Sáb 28) · Média/Alta

| ID | Tarefa | Prio | Depende | Entrega / verificação | Status |
|---|---|---|---|---|---|
| P6.T1 | `restart: unless-stopped` e healthchecks em todos os serviços | Alta | P3.T4 | Contêiner derrubado volta sozinho | Not started |
| P6.T2 | Roteiro escrito da demonstração e ensaio completo | Alta | P5.T4 | Roteiro de 1 página; ensaio sem erros | Not started |
| P6.T3 | Vídeo de reserva da demonstração | Alta | P6.T2 | Arquivo de vídeo | Not started |
| P6.T4 | Escala dinâmica (`--scale` + `server-template` do HAProxy) | Baixa | P6.T1 | Novas réplicas entram sem editar o HAProxy | Not started |

## P7 — Relatório e apresentação (Qui 26 – Dom 29) · Alta · em paralelo

| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P7.T1 | Esqueleto do relatório no Google Docs (≤ 10 páginas), a partir de DECISIONS.md | P3.T2 | Estrutura e seções | Not started |
| P7.T2 | Seção de arquitetura e decisões de projeto (incluindo limites e SPOFs) | P7.T1 | Texto com diagrama | Not started |
| P7.T3 | Seção de testes e resultados (figuras do P5.T5) | P5.T5 | Tabelas e análise | Not started |
| P7.T4 | URL do repositório e revisão do limite de páginas | P7.T3 | Relatório final | Not started |
| P7.T5 | Slides (se necessários; ver Q-02) | P7.T3 | Apresentação | Not started |

## P8 — Congelamento e ensaio (Sáb 28 – Dom 29) · Crítica
| ID | Tarefa | Depende | Entrega / verificação | Status |
|---|---|---|---|---|
| P8.T1 | Congelar o código (tag `v1.0` no Git) em Sáb 28 à noite | P5, P6.T1 | Tag criada; nada novo depois | Not started |
| P8.T2 | Clone limpo + `docker compose up` do zero, seguindo o README | P8.T1 | Sistema sobe sem intervenção | Not started |
| P8.T3 | Ensaio da apresentação na tomada, com o laptop que será usado | P6.T2 | Demo sem falhas | Not started |

**Segunda 30/11:** entregar relatório e apresentar.

## Backlog opcional (Baixa)
| ID | Item | Observação |
|---|---|---|
| S1 | Replicação do PostgreSQL (primário + réplica streaming, failover manual) | D-006 meta opcional |
| S2 | Locust para gráficos ao vivo | Bônus (D-011) |
| S3 | Confirmações de entrega/leitura (RF-16) | |
| S4 | Demonstração de queda de Postgres/Redis | Mostra os SPOFs |
| S5 | Refresh token | |
