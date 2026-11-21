# REQUIREMENTS.md — Sistema de Chat Distribuído

Última atualização: 21/11/2026 (fim da P4). Prioridade: Must (obrigatório), Should (importante), Could (opcional). Fonte E = enunciado; D = decisão (ver DECISIONS.md).
Metas numéricas marcadas com (*) são **suposições a calibrar** após a primeira medição; não são exigência da professora.

## Requisitos funcionais

| ID | Requisito | Prio | Fonte | Aceitação |
|---|---|---|---|---|
| RF-01 | Registrar usuário (nome de usuário + senha) | Must | E | Usuário novo é criado; nome duplicado é rejeitado |
| RF-02 | Login retorna JWT assinado com expiração curta | Must | E, D-007 | Credencial válida → token; inválida → 401; token expirado/alterado é rejeitado pelo Chat |
| RF-03 | Buscar usuários (autenticado) para iniciar conversas e montar grupos | Must | D-012 | Busca por prefixo retorna usuários sem expor hash |
| RF-04 | Criar conversa 1:1 (única por par de usuários) | Must | E | Segunda criação para o mesmo par devolve a conversa existente |
| RF-05 | Criar grupo (nome, participantes) e listar membros | Must | E | Grupo persistido com nome, membros e data de criação |
| RF-06 | Enviar mensagem a uma conversa (1:1 ou grupo) via WebSocket | Must | E | Mensagem persistida com conversa, remetente, texto e data/hora |
| RF-07 | Entregar a mensagem em tempo real a todos os membros conectados, em qualquer réplica | Must | E, D-002 | Dois usuários em réplicas diferentes recebem a mensagem sem recarregar a página (verificado no navegador em 21/11) |
| RF-08 | Persistir todas as mensagens no banco | Must | E | Mensagem sobrevive a reinício de réplicas e do banco |
| RF-09 | Histórico paginado por conversa | Must | E | Retorna mensagens em ordem, em páginas |
| RF-10 | Listar as conversas do usuário (com última mensagem) | Must | E | Lista coerente com as conversas das quais o usuário é membro |
| RF-11 | Reconexão automática do cliente e recuperação de mensagens perdidas pelo último `seq` recebido de cada conversa | Must | D-013 | Após derrubar a réplica, o cliente reconecta, envia `sync` com o último `seq` de cada conversa (D-023) e recebe tudo que perdeu, sem duplicatas (verificado no navegador em 21/11, derrubando uma e as duas réplicas) |
| RF-12 | Idempotência no envio (UUID gerado pelo cliente) | Must | D-013 | Reenvio da mesma mensagem não cria duplicata |
| RF-13 | Autorização: somente membros leem e enviam em uma conversa | Must | D | Não membro recebe 403 e nenhum evento |
| RF-14 | Front-end responsivo: login, lista de conversas, área de mensagens, criar conversa/grupo | Must | E, D-010 | Usável em tela de desktop e de celular (verificado em 21/11: desktop, 800 px e modo celular; sem rolagem horizontal de 320 a 1100 px nos testes automáticos) |
| RF-15 | Indicador visível da réplica que atendeu o usuário | Should | D-014 | Interface mostra o identificador da réplica (útil na demonstração) (verificado em 21/11: aparece na lista e, no celular, no cabeçalho da conversa; muda quando o cliente reconecta em outra réplica) |
| RF-16 | Confirmações de entrega/leitura (ticks) | Could | D-013 | Fora do escopo mínimo |

## Requisitos não funcionais

| ID | Requisito | Prio | Aceitação |
|---|---|---|---|
| RNF-01 | Pelo menos 2 réplicas de Auth e 2 de Chat atrás do HAProxy; Chat escalável a 4 | Must | `docker compose` sobe as réplicas; HAProxy distribui conexões entre elas |
| RNF-02 | Tolerância à falha de uma réplica | Must | Com uma réplica derrubada, o sistema segue operando; o HAProxy a marca como DOWN; clientes reconectam em ≤ 10 s (*) sem perda de mensagens. Medido em 20/11 (`ws_failover.py`): 2,7 a 2,9 s em 3 rodadas com 2 réplicas, 5 mensagens perdidas recuperadas sem lacunas (era 10,8 s antes do ajuste D-025) |
| RNF-03 | Carga: ≥ 100 usuários simultâneos e ≥ 20 grupos fazendo login e trocando mensagens | Must | Script de carga executa o cenário completo; 0 mensagens perdidas e 0 duplicadas; taxa de erro < 1% (*) |
| RNF-04 | Latência fim-a-fim (envio → recebimento em outra réplica) | Should | p95 < 500 ms (*) no cenário de 100 usuários com 4 réplicas |
| RNF-05 | Escalabilidade horizontal avaliada | Must | Tabela e gráfico com 1, 2 e 4 réplicas (vazão e latência p50/p95), 3 repetições cada. Ganho linear **não** é exigido, apenas medição honesta e análise dos limites (CPU compartilhada) |
| RNF-06 | Reprodutibilidade | Must | `docker compose up` sobe todo o sistema a partir de um clone limpo; README com instruções |
| RNF-07 | Segurança básica | Must | Senhas com hash (argon2/bcrypt); JWT validado; WebSocket autenticado; segredos fora do repositório (`.env` não versionado) |
| RNF-08 | Auto-recuperação | Should | `restart: unless-stopped` e healthchecks; contêiner derrubado volta sozinho |
| RNF-09 | Observabilidade mínima | Should | Página de estatísticas do HAProxy; logs com identificador da réplica |

## Requisitos de teste (enunciado)

| ID | Requisito | Prio | Aceitação |
|---|---|---|---|
| RT-01 | Testes unitários: validação de credenciais, persistência de mensagens, geração/validação de JWT | Must | Suíte pytest passa |
| RT-02 | Testes de integração: Auth→Chat (autenticar e enviar mensagem) e Front→Back (via HAProxy) | Must | Suíte pytest contra o Compose real passa |
| RT-03 | Teste de concorrência/carga com ≥ 100 usuários e ≥ 20 grupos, comparando réplicas | Must | Resultados e gráficos no relatório |

## Fora de escopo
Envio de arquivos/imagens, notificações push, recuperação de senha, busca em mensagens, criptografia ponta a ponta, replicação de Redis, HA do HAProxy. Replicação do PostgreSQL é meta opcional (ROADMAP S1).
