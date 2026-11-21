# RISKS.md — Riscos, suposições e questões em aberto

Última atualização: 21/11/2026 (fim da P4). Probabilidade (P) e impacto (I): B/M/A.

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
| R-15 | Versões flutuantes das dependências quebram o build no dia da demonstração | B | A | Fixar versões exatas (D-019); construir as imagens antes do ensaio e não reconstruir depois do congelamento |
| R-16 | Professora sem acesso ao repositório privado no dia da entrega | M | A | Convidá-la como colaboradora cedo; conferir o acesso (P8.T4); plano B: tornar o repositório público na entrega ou anexar um .zip |
| R-17 | Usuários em réplicas diferentes não se recebiam (resolvido na P3: Redis Streams + `sync`, testado com 2 e 4 réplicas). Resta: o token não é revalidado em conexões WebSocket longas (expira em 60 min, mas a conexão continua aberta) | B | M | Aceitar no escopo; o cliente reautentica ao reconectar; registrar a limitação no relatório |
| R-18 | O Redis é ponto único de falha: se cair, cada réplica só entrega às suas próprias conexões e as demais recuperam pelo `sync` ao reconectar | M | M | Fallback local implementado (D-024); documentar como SPOF no relatório; demonstração opcional (S4) |

| R-19 | Conversa criada por outra pessoa só aparece para o destinatário na próxima mensagem ou ao recarregar a lista (não há evento de "conversa nova") | M | B | Aceitar; a lista é recarregada a cada reconexão e quando chega mensagem de conversa desconhecida; registrar como limitação. Opcional: evento `conversation` no WebSocket |
| R-20 | Token expira em 60 min e não há refresh token: a sessão volta ao login | B | B | Aceito no escopo (S5 é opcional); o cliente trata o 401 voltando ao login; demonstração dura 10 a 15 min |

## Suposições

| ID | Suposição | Confiança | Validação |
|---|---|---|---|
| A-01 | A demonstração ao vivo pesa mais na avaliação que o relatório | Média | Perguntar à professora, se possível |
| A-02 | Réplicas na mesma máquina são aceitas como "escalabilidade horizontal" | Média | Registrar limitação no relatório; perguntar à professora |
| A-03 | O laptop do autor será usado na apresentação | Alta | Confirmar antes de 29/11 |
| A-04 | Metas numéricas (*) de RNF-02/03/04 são razoáveis | Baixa | RNF-02 calibrada em 20/11 (2,7 a 2,9 s, meta ≤ 10 s); RNF-03/04 serão calibradas na P5 |
| A-05 | Sem exigência de slides separados | Alta | Confirmado pelo autor em 19/11: sem slides, apresentação de 10 a 15 min |

## Questões em aberto

| ID | Questão | Bloqueia |
|---|---|---|
| Q-01 | D-009 confirmado pelo autor em 19/11 (resolvida) | — |
| Q-02 | Sem slides; apresentação de 10 a 15 min (resolvida em 19/11) | — |
| Q-03 | Repositório privado: dar acesso à professora antes da entrega (aberta) | Entrega do relatório |
| Q-04 | Detalhes do formato do relatório no Google Docs | P7 |
