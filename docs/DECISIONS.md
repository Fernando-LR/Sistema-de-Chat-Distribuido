# DECISIONS.md — Sistema de Chat Distribuído

Registro de decisões. Última atualização: 19/11/2026 (fim do Bloco 1).

| ID | Decisão | Abordagem escolhida | Alternativas consideradas | Justificativa | Status |
|---|---|---|---|---|---|
| D-001 | Linguagem e stack | Python + FastAPI (WebSockets via Starlette/uvicorn) | Node/TS, Go, Java, poliglota | Linguagem que o autor domina; pytest e Locust na mesma linguagem; prazo de 11 dias | Confirmed |
| D-002 | Sincronização entre réplicas do Chat | Redis Streams | Redis Pub/Sub, NATS, RabbitMQ, LISTEN/NOTIFY | Entrega at-least-once, com possibilidade de replay; banco continua sendo a fonte da verdade | Confirmed |
| D-003 | Banco de dados | Dois PostgreSQL separados (Auth e Chat) | Postgres único, Postgres+Mongo, Mongo, Cassandra | Database per service com uma só tecnologia; baixo custo de RAM e de aprendizado | Confirmed |
| D-004 | Balanceador de carga | HAProxy | Nginx, Traefik, Envoy, DNS round-robin | Health checks ativos e página de estatísticas, úteis na demonstração ao vivo | Confirmed |
| D-005 | Infraestrutura | Docker Compose | Swarm, k3s/Kubernetes, processos nativos, duas VMs | Reprodutível com um comando; leve; adequado ao prazo | Confirmed |
| D-006 | Escopo de alta disponibilidade | Réplicas de Auth e Chat + reinício automático e health checks. Replicação do PostgreSQL apenas como meta opcional | HA completa (Patroni, Sentinel, keepalived), Redis Sentinel | Cumpre o requisito literal do enunciado; SPOFs restantes (HAProxy, Redis, bancos) documentados no relatório | Confirmed |
| D-007 | Autenticação entre serviços | JWT stateless (RS256 preferido) | Token opaco com introspecção, refresh+revogação, sessão em Redis, Keycloak | Chat valida localmente, sem chamada ao Auth no caminho crítico | Confirmed |
| D-008 | Ambiente de execução | Windows 11 + WSL2 (Ubuntu 24.04) + Docker Engine | VM VirtualBox com Fedora KDE 44 | Menos camadas, mais RAM e CPU disponíveis, sem fricção de Podman/SELinux | Confirmed (19/11: Ubuntu 24.04 em WSL2, Docker Engine e Compose v5.8.0 funcionando; hello-world OK) |
| D-009 | Desenho do consumo do Redis Streams | Um stream global de eventos; cada réplica lê com XREAD, sem consumer group, e entrega só aos seus clientes conectados | Consumer group por réplica; um stream por conversa | Todas as réplicas precisam receber todos os eventos (broadcast); consumer group único distribuiria mensagens entre réplicas, o que está errado aqui | Proposed (implementar assim, salvo objeção) |
| D-010 | Front-end | Alpine.js (sem build), servido por contêiner estático atrás do HAProxy, na mesma origem (`/` → front, `/auth/*` → Auth, `/ws` e `/api/*` → Chat) | JS puro, React/Vite, Vue, HTMX, Svelte | Reatividade sem pipeline de build; foco do trabalho é o backend; sem CORS | Confirmed |
| D-011 | Ferramenta de carga | Script próprio em Python asyncio (`websockets` + `httpx`), saída em CSV e gráficos com matplotlib. Locust como bônus opcional | Locust, k6, Artillery, JMeter | Mede latência fim-a-fim exata; reproduzível; domínio de Python | Confirmed |
| D-012 | Modelo de conversas | Unificado: `conversations(id, type, name)`, `members`, `messages`. 1:1 é conversa `direct` com 2 membros (índice único no par). "1:N" interpretado como mensagem enviada a um grupo de N destinatários (registrar a interpretação no relatório) | Tabelas separadas, lista de transmissão, salas públicas, event sourcing | Um único caminho de código; cobre grupos persistidos | Confirmed |
| D-013 | Entrega e reconexão | At-least-once com IDs do banco, deduplicação no cliente, reconexão automática com backoff e replay por `last_id`; chave de idempotência (UUID do cliente, índice único) no envio | Melhor esforço, acks por mensagem, relógios vetoriais | Nenhuma mensagem perdida nem duplicada durante falha de réplica | Confirmed |
| D-014 | Demonstração ao vivo | Roteiro enxuto: usuários em réplicas diferentes conversam; `docker stop` numa réplica com página de estatísticas do HAProxy; carga de 100 usuários/20 grupos. Vídeo gravado de reserva. Escala dinâmica (`--scale` + `server-template`) como meta opcional | Só slides, queda de Postgres/Redis ao vivo | Cobre os três pilares do enunciado com baixo risco | Confirmed |
| D-015 | Estrutura do repositório | Monorepo: `services/auth`, `services/chat`, `frontend`, `infra`, `tests`, `docs` | Repositórios separados | Um único link no relatório; simples | Confirmed |
| D-016 | Testes | pytest para unitários e integração; integração sobe o Compose real | — | Mesma linguagem do projeto | Confirmed |
| D-017 | Hash de senhas | argon2/bcrypt executado em thread pool | Hash no event loop | Evita travar o Auth em logins simultâneos | Confirmed |
| D-018 | Relatório | Google Docs, pouca formatação, máx. 10 páginas. Detalhes a combinar mais perto da fase de escrita | — | Preferência do autor | Confirmed (detalhes pendentes) |

## Questões em aberto
- D-009 aguarda confirmação explícita do autor.
- A apresentação exige slides? Duração? (a perguntar)
- Repositório GitHub: público ou privado com acesso para a professora?
- Autor nunca usou Docker Compose: explicar cada arquivo durante a criação.
