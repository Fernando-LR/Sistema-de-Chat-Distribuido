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
Cliente (navegador) → HAProxy → N réplicas de Auth e N réplicas de Chat (FastAPI). Auth usa PostgreSQL-auth; Chat usa PostgreSQL-chat e Redis Streams para propagar mensagens entre réplicas. JWT emitido pelo Auth e validado localmente pelo Chat. Tudo orquestrado por Docker Compose dentro do WSL2. O front-end (Alpine.js) é servido por um contêiner estático atrás do HAProxy, na mesma origem: `/` → front, `/auth/*` → Auth, `/ws` e `/api/*` → Chat. Fluxo de mensagem: cliente → réplica do Chat → persiste no PostgreSQL-chat → publica no stream global do Redis → todas as réplicas leem (XREAD) e entregam aos seus clientes conectados. Na reconexão, o cliente informa o último `id` recebido e recupera o que perdeu pelo banco.

## Restrições
- Prazo: 11 dias a partir de 19/11/2026
- Hardware: laptop i3-1215U (8 threads), 12 GB RAM, Windows 11; WSL2 limitado a cerca de 8 GB
- Testes de carga e demonstração na mesma máquina, na tomada e em modo desempenho

## Estado atual
Discovery concluída em 19/11/2026 (Blocos 1 e 2; decisões D-001 a D-018 em DECISIONS.md). Ambiente pronto: Ubuntu 24.04 em WSL2, Docker Engine e Compose funcionando.

## Handoff da sessão (19/11/2026)
1. **Estado:** discovery fechada; requisitos, riscos e roadmap documentados; nenhum código escrito ainda.
2. **Decisões confirmadas:** D-001 a D-008 e D-010 a D-018. D-009 (Redis Streams: stream global + XREAD sem consumer group) está Proposed, aguardando OK.
3. **Pendências:** confirmar D-009; definir se há slides; repositório GitHub (público/privado).
4. **Tarefa ativa:** P0.T1 — criar o repositório e a estrutura de monorepo.
5. **Próxima ação recomendada:** executar P0.T1 a P0.T3 (esqueleto com duas réplicas atrás do HAProxy, provando o balanceamento no primeiro dia).
