# HANDOFF.md — Sistema de Chat Distribuído

Atualizado ao final de cada passo. Última atualização: 20/11/2026, fim do passo P2.T1–T3 (P2.T4/T5 em andamento).

1. **Estado atual:** o sistema sobe com `docker compose up -d --build`: 2 réplicas de Auth e 2 de Chat atrás do HAProxy (entrada em :8080, estatísticas em :8404), dois PostgreSQL e Redis. O Auth está completo. O Chat tem esquema, validação do JWT, REST de conversas/mensagens e, em andamento, o WebSocket `/ws` (P2.T4/T5).
2. **Concluído:** P0 inteira; P1 inteira (20 testes unitários do Auth); P2.T1 a P2.T3 (tabelas `conversations`, `members`, `messages`; conversas 1:1 únicas por par; grupos; histórico por `seq`; envio REST idempotente; 403/401), todos testados via HAProxy em 20/11.
3. **Decisões confirmadas:** D-001 a D-018, D-020, D-021 e D-022 (protocolo do WebSocket). D-013 refinada: replay por `seq` por conversa. D-019 (fixar versões) em Proposed.
4. **Mudanças em relação ao plano:** `docker-compose.yml` na raiz; testes unitários ao lado de cada serviço; `GET /auth/users?ids=`; `seq` por conversa em vez de id global; `POST .../messages` (REST) adicionado; escala dinâmica antecipada.
5. **Pendências:** usuário do GitHub da professora e convite como colaboradora (P8.T4 confere); confirmar a limpeza de versões fixas/avisos do Auth (D-019).
6. **Tarefa ativa:** P2.T4 e P2.T5 (WebSocket com autenticação, envio idempotente, entrega local). Teste: `tests/ws_smoke.py` com o Chat em 1 réplica.
7. **Próxima ação recomendada:** rodar o teste, commitar; depois P2.T6 (testes unitários do Chat) e P3 (Redis Streams).
8. **Observações técnicas:** ids de usuário não são contíguos; mudanças de esquema do Chat exigem `docker compose down` e `docker volume rm chat-distribuido_pgdata-chat`; `.env` e `infra/keys` ficam fora do Git; em máquina nova rodar `infra/generate-keys.sh` e copiar `.env.example` para `.env`; até a P3, usuários em réplicas diferentes não recebem as mensagens uns dos outros (R-17).
