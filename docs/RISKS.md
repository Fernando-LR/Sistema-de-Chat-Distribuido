# RISKS.md — Riscos, suposições e questões em aberto

Última atualização: 19/11/2026. Probabilidade (P) e impacto (I): B/M/A.

## Riscos

| ID | Risco | P | I | Mitigação |
|---|---|---|---|---|
| R-01 | Prazo curto (11 dias) e atraso acumulado | A | A | Caminho crítico curto (P0→P3); regra de corte do ROADMAP; congelar código em 28/11 |
| R-02 | Demonstração falha ao vivo | M | A | Ensaios; vídeo de reserva (D-014); roteiro escrito |
| R-03 | Testes de carga e réplicas disputam a mesma CPU (8 threads, chip de 15 W com throttling) | A | M | Rodar na tomada em modo desempenho; 3 repetições por cenário; gerador leve; registrar a limitação no relatório |
| R-04 | Pouco ou nenhum ganho de vazão ao adicionar réplicas | M | M | Medir também latência e disponibilidade; discutir CPU compartilhada; evidenciar o ganho onde há gargalo por processo (Python/GIL) |
| R-05 | WebSockets derrubados pelo HAProxy por timeout | M | A | Configurar `timeout tunnel`; ping/pong periódico do cliente e do servidor; testar cedo (P3.T4) |
| R-06 | Falha na reconexão causa mensagens perdidas ou duplicadas | M | A | Replay por `last_id`, deduplicação no cliente e UUID de idempotência; teste automatizado na fase P5 |
| R-07 | Hash de senha (argon2/bcrypt) satura CPU no login em massa | M | M | Thread pool; custo moderado documentado; réplicas do Auth; logar os 100 usuários de forma escalonada se necessário |
| R-08 | Aprendizado de Docker Compose consome tempo | M | M | Esqueleto guiado em P0; arquivos explicados passo a passo |
| R-09 | WSL2 consome memória e deixa o Windows lento | B | M | `.wslconfig` com 8 GB (já aplicado); fechar apps pesados durante testes |
| R-10 | Redis, HAProxy e bancos são pontos únicos de falha | A | B | Aceito (D-006); documentar no relatório com mitigação por reinício automático |
| R-11 | Perda de dados por volume do Docker apagado | B | M | Volumes nomeados; nunca usar `down -v` sem intenção; script de seed para repopular |
| R-12 | Relatório de 10 páginas escrito tarde demais | M | A | Começar o esqueleto em 24/11 usando DECISIONS.md como base |
| R-13 | Ambiguidade de "1:N" | B | M | Interpretação registrada (D-012); perguntar à professora se possível |
| R-14 | Falta de tempo para testes de integração | M | M | Priorizar fluxo Auth→Chat; reutilizar o Compose do desenvolvimento |

## Suposições

| ID | Suposição | Confiança | Validação |
|---|---|---|---|
| A-01 | A demonstração ao vivo pesa mais na avaliação que o relatório | Média | Perguntar à professora, se possível |
| A-02 | Réplicas na mesma máquina são aceitas como "escalabilidade horizontal" | Média | Registrar limitação no relatório; perguntar à professora |
| A-03 | O laptop do autor será usado na apresentação | Alta | Confirmar antes de 29/11 |
| A-04 | Metas numéricas (*) de RNF-02/03/04 são razoáveis | Baixa | Calibrar com a primeira medição (P5) |
| A-05 | Sem exigência de slides separados | Baixa | Perguntar ao autor |

## Questões em aberto

| ID | Questão | Bloqueia |
|---|---|---|
| Q-01 | D-009 (Redis Streams: stream global + XREAD) confirmado? | P3.T1, P3.T2 |
| Q-02 | Haverá slides? Duração da apresentação? | P7.T6 |
| Q-03 | Repositório GitHub público ou privado? | P0.T1, entrega do relatório |
| Q-04 | Detalhes do formato do relatório no Google Docs | P7 |
