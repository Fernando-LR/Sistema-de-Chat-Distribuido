# Sistema de Chat Distribuído

Trabalho final de Sistemas Distribuídos (CEFET-MG, profa. Michelle Hanne, 2026/1). Chat em tempo real com dois microsserviços (Autenticação e Chat), WebSockets, PostgreSQL, Redis Streams, HAProxy e Docker Compose. Conversas 1:1 e em grupo, réplicas atrás de um balanceador, front-end responsivo e testes unitários, de integração e de carga.

![Arquitetura](docs/arquitetura.png)

Fluxo de uma mensagem: o cliente envia por WebSocket a uma réplica do Chat, que grava no PostgreSQL (com um `seq` por conversa), confirma ao remetente (`ack`) e publica o evento em um stream global do Redis. Todas as réplicas leem o stream e entregam aos membros conectados nelas. Na reconexão, o cliente envia o último `seq` de cada conversa (`sync`) e recebe o que perdeu.

## Resultados em resumo

Medidos em um notebook (i3-1215U, 8 threads, 8 GB para o WSL2), com o gerador de carga na mesma máquina.

- **Carga do enunciado** (100 usuários, 20 grupos, ~90 mensagens/s): p95 fim a fim de 148, 320 e 217 ms com 1, 2 e 4 réplicas, sem mensagens perdidas nem duplicadas.
- **Escalabilidade sob sobrecarga** (~150 mensagens/s): de 1 para 2 réplicas, +19% a +22% de vazão; de 2 para 4, ~5%. Ganho real, mas sub-linear (gargalos compartilhados: commit no disco, trava por conversa, leitura global do stream, uma só CPU).
- **Redundância:** queda de uma réplica de Chat no meio da carga, com recuperação dos clientes em até 2,8 s e 0 mensagens perdidas. Todos os serviços reiniciam sozinhos (5 a 11 s).

Detalhes: `tests/results/figures/escalabilidade.png`, `tests/results/figures/tabela_resultados.md` e `docs/`.

![Escalabilidade](tests/results/figures/escalabilidade.png)

## Pré-requisitos

- Docker Engine com Docker Compose v2 e `openssl`.
- Python 3.12 com `venv` (no Ubuntu: `sudo apt install python3-venv`), só para rodar os testes fora dos contêineres.
- Testado em Ubuntu 24.04 dentro do WSL2 (Windows 11), com Docker 29.

## Como rodar

```bash
git clone https://github.com/Fernando-LR/Sistema-de-Chat-Distribuido.git
cd Sistema-de-Chat-Distribuido

cp .env.example .env          # 1. edite o .env: troque as duas senhas (ver abaixo)
bash infra/generate-keys.sh   # 2. gera o par de chaves RSA dos JWT em infra/keys (não vai para o Git)
docker compose up -d --build  # 3. sobe tudo; aguarde cerca de 30 s
docker compose ps             # todos os serviços devem estar "healthy"
```

No `.env`, `AUTH_DB_PASSWORD` e `CHAT_DB_PASSWORD` vêm como `troque-esta-senha`. Troque por senhas suas, usando só letras e números (as senhas entram em uma URL de conexão, e caracteres como `@`, `:`, `/` e `#` a quebram).

Depois de subir:

| O quê | Endereço |
| --- | --- |
| Aplicação (cadastro, login e chat) | http://localhost:8080 |
| Estatísticas do HAProxy (réplicas e conexões) | http://localhost:8404 |

Para testar o tempo real, abra duas janelas (uma anônima), crie dois usuários e converse. A interface mostra a réplica que atende cada usuário; ela muda quando o cliente reconecta em outra.

### Escalar réplicas

O padrão são 2 réplicas de Auth, Chat e front-end. O HAProxy descobre novas réplicas pelo DNS do Docker, sem editar configuração:

```bash
docker compose up -d --scale chat=4 --scale auth=4
docker compose up -d --scale chat=2 --scale auth=2   # volta a 2
```

### Simular falhas

```bash
docker ps --format '{{.Names}} {{.ID}}' | grep chat   # a interface mostra o ID da réplica do usuário
docker kill <id-da-réplica>      # queda abrupta; o HAProxy a marca DOWN e os clientes reconectam
docker start <id-da-réplica>     # religa
```

Atenção: `docker kill` e `docker stop` contam como parada manual para o Docker e **não** disparam o `restart: unless-stopped`. Para simular um crash que o Docker reinicia sozinho, mate o processo principal: `sudo kill -9 $(docker inspect -f '{{.State.Pid}}' <contêiner>)`.

### Parar e limpar

```bash
docker compose down        # para e remove os contêineres, mantém os dados
docker compose down -v     # CUIDADO: também apaga os bancos (volumes)
```

## Testes

Todos os comandos desta seção partem da raiz do repositório.

**Unitários** (cada serviço tem o próprio ambiente; não precisam do sistema no ar):

```bash
(cd services/auth && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest -q)   # 20 testes
(cd services/chat && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest -q)   # 50 testes (SQLite e Redis falso)
```

**Integração** (contra o sistema real, pela porta 8080; precisa do `docker compose up` feito): 12 testes de Auth→Chat e Front→Back, incluindo mensagem entre réplicas diferentes.

```bash
python3 -m venv tests/.venv && source tests/.venv/bin/activate
pip install -r tests/requirements.txt
(cd tests && python -m pytest)
```

Os comandos seguintes usam esse mesmo ambiente (`tests/.venv` ativo).

**Carga** (100 usuários, 20 grupos; leva cerca de 1 minuto). Use `--out` para não misturar com os resultados versionados em `tests/results`:

```bash
(cd tests && python load.py --tag teste --msgs 10 --out /tmp/carga)
```

**Falha sob carga** (derruba uma réplica de Chat durante a carga e mede recuperação e perdas; cerca de 1,5 minuto, usa `docker`):

```bash
(cd tests && python failover.py --mode kill --out /tmp/carga)      # ou --mode stop
```

**Experimento completo** (1, 2 e 4 réplicas × 3 perfis × 3 repetições; cerca de 1 hora; deixa o sistema com 2 réplicas) e gráficos:

```bash
bash tests/run_experiments.sh
pip install -r tests/requirements-plot.txt && (cd tests && python plot_results.py)
```

Os scripts `ws_smoke.py`, `ws_cross.py` e `ws_failover.py` são verificações manuais de WebSocket e exigem os usuários `alice`, `bob` e `carol` (senha de teste `segredo123`) criados antes.

## Estrutura do repositório

```
services/auth/      microsserviço de autenticação (FastAPI) + testes unitários
services/chat/      microsserviço de chat (FastAPI, REST e WebSocket) + testes unitários
frontend/           página estática (Alpine.js, sem build) servida por nginx
infra/haproxy/      configuração do balanceador
infra/generate-keys.sh   gera as chaves dos JWT (infra/keys fica fora do Git)
tests/              integração, carga, falha sob carga, gráficos
tests/results/      resultados das 27 execuções e da falha sob carga, com figuras
tests/evidencias/   rodadas descartadas e sondas do diagnóstico do balanceamento
docs/               projeto, requisitos, decisões, riscos, roadmap e diagrama
docker-compose.yml  orquestração
```

## Documentação do projeto

Na pasta `docs/`: `PROJECT.md`, `REQUIREMENTS.md`, `DECISIONS.md` (decisões com alternativas e justificativas), `RISKS.md` (riscos e limitações assumidas), `ROADMAP.md` e `HANDOFF.md`.

## Limitações conhecidas

Redis, HAProxy e os dois bancos têm uma instância só (reiniciam sozinhos); a escalabilidade foi medida em uma única máquina; o token não é renovado (a sessão volta ao login após 60 minutos). A lista completa está em `docs/RISKS.md`.
