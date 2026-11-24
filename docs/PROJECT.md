# PROJECT.md — Sistema de Chat Distribuído

Disciplina: Sistemas Distribuídos (CEFET-MG, profa. Michelle Hanne, 2026/1). Individual. Entrega e apresentação em **30/11/2026**.

## Objetivo
Plataforma de chat em tempo real, distribuída, para demonstrar alta disponibilidade, baixa latência e escalabilidade horizontal. Entregáveis: código, relatório (máx. 10 páginas, com URL do repositório) e apresentação com demonstração ao vivo.

## Escopo mínimo (do enunciado)
- Dois microsserviços: Autenticação/Usuário e Mensagens/Chat
- WebSockets (ou similar) para tempo real
- Pelo menos um BD, com persistência de usuários, mensagens e histórico
- Réplicas atualizadas da aplicação e balanceamento de carga eficaz
- Mensagens 1:1 e 1:N, criação de grupos (nome, participantes, data/hora, mensagem)
- Front-end responsivo: lista de conversas e área de mensagens em tempo real
- Testes: unitários, integração (Auth→Chat e Front→Back) e carga (≥100 usuários simultâneos, ≥20 grupos)

## Arquitetura recomendada (provisória)
Cliente (navegador) → HAProxy → N réplicas de Auth e N réplicas de Chat (FastAPI). Auth usa PostgreSQL-auth; Chat usa PostgreSQL-chat e Redis Streams para propagar mensagens entre réplicas. JWT emitido pelo Auth e validado localmente pelo Chat. Tudo orquestrado por Docker Compose dentro do WSL2. O front-end (Alpine.js) é servido por um contêiner estático atrás do HAProxy, na mesma origem: `/` → front, `/auth/*` → Auth, `/ws` e `/api/*` → Chat. Fluxo de mensagem: cliente → réplica do Chat → persiste no PostgreSQL-chat → publica no stream global do Redis → todas as réplicas leem (XREAD) e entregam aos seus clientes conectados. Na reconexão, o cliente informa o último `seq` recebido de cada conversa e recupera o que perdeu pelo banco.

## Restrições
- Prazo: 11 dias a partir de 19/11/2026
- Hardware: laptop i3-1215U (8 threads), 12 GB RAM, Windows 11; WSL2 limitado a cerca de 8 GB
- Testes de carga e demonstração na mesma máquina, na tomada e em modo desempenho

## Estado atual
Discovery concluída em 19/11/2026 (decisões D-001 a D-029 em DECISIONS.md). Fases P0 a P3 concluídas em 20/11 (backend completo) e P4 concluída em 21/11 (front-end em Alpine.js: login, conversas, tempo real com reconexão e `sync`, responsivo, indicador de réplica; validado no navegador, incluindo queda de réplicas). P5 concluída em 21/11 (testes de integração, carga com 1, 2 e 4 réplicas e falha de réplica sob carga; 0 mensagens perdidas). P6 concluída em 24/11 (reinício automático validado; roteiro e script de demonstração; vídeo de reserva adiado). Próximas: P7 (relatório) e P8 (congelamento). Ambiente: Ubuntu 24.04 em WSL2, Docker Engine e Compose.

## Handoff
O estado detalhado de cada sessão fica em **HANDOFF.md**, atualizado ao final de cada fase.
