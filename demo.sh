#!/usr/bin/env bash
# Demonstração guiada do Sistema de Chat Distribuído, organizada em etapas.
# Uso:  ./demo.sh           roda tudo, etapa a etapa
#       ./demo.sh 2         roda só a etapa 2   (0 preparo, 1 arquitetura, 2 redundância,
#                                                3 escalabilidade, 4 testes, 5 limitações)
# Cada etapa mostra um título e uma descrição, espera [Enter], executa o comando (que aparece na tela)
# e espera [Enter] de novo para passar à etapa seguinte.
# Este arquivo fica FORA do repositório (por padrão em ~/demo.sh).

REPO="${REPO:-$HOME/Sistema-de-Chat-Distribuido}"
STATS="http://localhost:8404/;csv"

# Comandos dos testes unitários (a partir da raiz do repositório). Deixe vazio para pular.
UNIT_AUTH_CMD="(cd services/auth && .venv/bin/python -m pytest -q)"
UNIT_CHAT_CMD="(cd services/chat && .venv/bin/python -m pytest -q)"

B=$'\e[1m'; D=$'\e[2m'; G=$'\e[32m'; C=$'\e[36m'; RED=$'\e[31m'; X=$'\e[0m'
BLOCO=""
BG_PID=""
trap '[ -n "$BG_PID" ] && kill "$BG_PID" 2>/dev/null' EXIT

# ---------- apresentação ----------
pause() { read -r -p "${D}[Enter para ${1:-continuar}]${X} " _; }
bloco() { BLOCO="$1"; }
# etapa <número> <título> <linhas de descrição...>
etapa() {
  local id="$1" titulo="$2"; shift 2
  clear
  printf "%s%s%s\n" "$B$C" "$BLOCO" "$X"
  printf "%sEtapa %s  %s%s\n\n" "$B" "$id" "$titulo" "$X"
  local l; for l in "$@"; do printf "   %s\n" "$l"; done
  echo
}
run() { printf "%s\$ %s%s\n" "$G" "$1" "$X"; eval "${2:-$1}"; }          # mostra $1 e executa $2 (ou $1)
executa() { pause "executar"; run "$@"; echo; pause "a próxima etapa"; }   # Enter, comando, Enter
manual() { pause "a próxima etapa"; }                                       # etapa sem comando
aviso() { printf "%s%s%s\n" "$RED" "$1" "$X"; }

# ---------- funções de apoio ----------
haproxy_status() {   # servidores ativos de cada backend: estado e sessões abertas
  curl -s "$STATS" | awk -F, 'NR>1 && $2!="BACKEND" && $2!="FRONTEND" && $18 ~ /^(UP|DOWN)/ \
    {printf "  %-14s %-14s %-12s sessões=%s\n",$1,$2,$18,$5}' | sort
}
wait_up() {   # wait_up <backend> <quantidade exata de servidores UP> <timeout em s>
  local t=0 n
  while [ "$t" -lt "${3:-40}" ]; do
    n=$(curl -s "$STATS" | awk -F, -v b="$1" '$1==b && $2!="BACKEND" && $2!="FRONTEND" && $18 ~ /^UP/ {c++} END{print c+0}')
    [ "$n" -eq "$2" ] && return 0
    sleep 1; t=$((t+1))
  done
  return 1
}
# codigo <diretório ou arquivo> <regex do nome da função> [últimas N linhas]
# Mostra o código-fonte da primeira função de teste cujo nome casa com a regex (para o público ver o que o teste verifica).
codigo() {
  CODE_PATH="$1" CODE_RE="$2" CODE_TAIL="${3:-0}" python3 - <<'PY'
import ast, glob, os, re
p = os.environ["CODE_PATH"]; rx = re.compile(os.environ["CODE_RE"]); tail = int(os.environ["CODE_TAIL"])
files = sorted(glob.glob(p + "/test_*.py")) if os.path.isdir(p) else ([p] if os.path.isfile(p) else [])
for f in files:
    src = open(f, encoding="utf-8").read(); lines = src.splitlines()
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_") and rx.search(n.name):
            start = min([n.lineno] + [d.lineno for d in n.decorator_list]); body = lines[start-1:n.end_lineno]
            if tail: body = ["    ..."] + body[-tail:]
            print(f"\033[2m# {os.path.relpath(f)}\033[0m")
            print("\033[33m" + "\n".join(body) + "\033[0m\n")
            raise SystemExit
print("\033[2m(trecho não encontrado: %s)\033[0m" % os.environ["CODE_RE"])
PY
}
contagem() {   # contagem <diretório de testes>: quantos testes há em cada arquivo
  (cd "$1/.." && .venv/bin/python -m pytest --collect-only -q 2>/dev/null | grep '::' | cut -d: -f1 | sort | uniq -c | awk '{printf "  %3d testes  %s\n",$1,$2}')
}
open_win() { explorer.exe "$1" >/dev/null 2>&1 || true; }   # abre arquivo/URL no Windows (WSL2)
tabela_falha() {
  python - <<'PY'
import csv
rows = list(csv.DictReader(open("tests/results/falha_summary.csv")))
print("  modo    caíram   recuperação p50 / p95 / máx (s)   sem ack   perdidas de vez")
for r in rows:
    print(f"  {r['mode']:<6} {r['disconnected_clients']:>6}    {r['recovery_p50_s']:>6} / {r['recovery_p95_s']:>5} / {r['recovery_max_s']:>5}"
          f"          {r['no_ack']:>5}   {r['lost_final']:>9}")
PY
}

cd "$REPO" || { echo "Repositório não encontrado em $REPO"; exit 1; }
# shellcheck disable=SC1091
[ -f tests/.venv/bin/activate ] && source tests/.venv/bin/activate

# =====================================================================================================
b0() {
  bloco "PREPARO (antes de começar a apresentação)"
  etapa 0 "Subir o sistema e conferir" \
    "Sobe os contêineres, confere que há 2 réplicas de cada serviço e guarda a senha do sudo." \
    "Depois disso, abra: navegador A (alice), janela anônima B (bob) e http://localhost:8404."
  pause "executar"
  run "docker compose up -d"
  wait_up chat 2 60 || aviso "Atenção: menos de 2 réplicas de Chat UP."
  run "docker compose ps --format 'table {{.Service}}\t{{.Status}}'"
  echo; haproxy_status; echo
  run "sudo -v"
  echo; pause "terminar o preparo"
}

# =====================================================================================================
b1() {
  bloco "ETAPA 1 DE 5: ARQUITETURA"
  etapa 1.1 "Visão geral" \
    "Navegador -> HAProxy (balanceador) -> 2 réplicas de front-end, de Auth e de Chat." \
    "Dois PostgreSQL (um por serviço) e um Redis Streams que sincroniza as réplicas do Chat." \
    "Fluxo de uma mensagem: grava no banco, publica no stream e todas as réplicas a entregam aos seus clientes."
  executa "abrir docs/arquitetura.png" 'open_win "$(wslpath -w "$REPO/docs/arquitetura.png")"'

  etapa 1.2 "Serviços em execução" \
    "Todos os serviços têm healthcheck e reinício automático (restart: unless-stopped)." \
    "A coluna Status deve mostrar 'healthy' em cada réplica."
  executa "docker compose ps --format 'table {{.Service}}\t{{.Status}}'"

  etapa 1.3 "Painel do balanceador" \
    "O HAProxy distribui as requisições: / para o front-end, /auth para o Auth (roundrobin)," \
    "/api e /ws para o Chat (leastconn). Abaixo: cada réplica, seu estado e as conexões abertas."
  executa "abrir http://localhost:8404 e listar réplicas" 'open_win http://localhost:8404; haproxy_status'

  etapa 1.4 "O chat em funcionamento" \
    "Alice (navegador A) e bob (janela anônima B) conversam. O indicador no topo mostra" \
    "qual réplica atende cada um: são réplicas diferentes e as mensagens chegam em tempo real." \
    "Crie também um grupo com os dois."
  manual
}

# =====================================================================================================
b2() {
  bloco "ETAPA 2 DE 5: REDUNDÂNCIA"
  etapa 2.1 "Derrubar a réplica do bob durante o uso" \
    "Queda abrupta (docker kill) da réplica do Chat a que o bob está conectado." \
    "Esperado: o HAProxy marca a réplica como DOWN, o cliente do bob reconecta em outra réplica" \
    "e a mensagem que ele escrever durante a queda chega ao destino (reenvio idempotente + sync por seq)."
  read -r -p "ID da réplica do bob (aparece na interface): " RID
  if docker inspect "$RID" >/dev/null 2>&1; then
    executa "docker kill $RID"
    etapa 2.2 "Estado das réplicas após a queda" \
      "A réplica derrubada aparece como DOWN e as conexões passam para a que sobrou."
    executa "estado das réplicas de Chat no HAProxy" "sleep 3; haproxy_status | grep -i chat"
    etapa 2.3 "Religar a réplica" \
      "Com a réplica de volta, o HAProxy a inclui de novo na rotação (UP) em poucos segundos."
    executa "docker start $RID" "docker start $RID; wait_up chat 2 30; haproxy_status | grep -i chat"
  else
    aviso "Contêiner '$RID' não encontrado; pulando as etapas 2.1 a 2.3."; pause
  fi

  etapa 2.4 "Reinício automático após um crash" \
    "Simula um crash: mata o processo principal de uma réplica de Chat (kill -9), sem passar pelo Docker." \
    "O Docker reinicia o contêiner sozinho (restart: unless-stopped) e o healthcheck confirma." \
    "O tempo medido vai até a réplica voltar 'healthy'."
  pause "executar"
  local c pid before t0 st cnt
  c=$(docker compose ps -q chat | head -1)
  pid=$(docker inspect -f '{{.State.Pid}}' "$c")
  before=$(docker inspect -f '{{.RestartCount}}' "$c")
  t0=$(date +%s%N)
  printf "%s\$ sudo kill -9 <processo principal da réplica>%s\n" "$G" "$X"
  sudo kill -9 "$pid"
  while :; do
    st=$(docker inspect -f '{{.State.Health.Status}}' "$c" 2>/dev/null)
    cnt=$(docker inspect -f '{{.RestartCount}}' "$c" 2>/dev/null)
    if [ "$st" = "healthy" ] && [ "${cnt:-0}" -gt "$before" ]; then
      printf "%sReiniciou sozinho e voltou healthy em %s ms%s\n" "$G" "$(( ($(date +%s%N)-t0)/1000000 ))" "$X"; break
    fi
    [ $(( ($(date +%s%N)-t0)/1000000000 )) -ge 60 ] && { aviso "Não voltou em 60 s (estado: $st)"; break; }
    sleep 0.5
  done
  echo; pause "a próxima etapa"

  etapa 2.5 "Falha de réplica sob carga (medido)" \
    "100 usuários, 20 grupos e 5.000 mensagens; uma das 2 réplicas de Chat é derrubada no meio." \
    "Os clientes reconectam em até ~2,8 s e nenhuma mensagem se perde (kill = queda abrupta; stop = SIGTERM)."
  executa "resultados de tests/results/falha_summary.csv" "tabela_falha"
}

# =====================================================================================================
b3() {
  bloco "ETAPA 3 DE 5: ESCALABILIDADE"
  etapa 3.1 "Escalar de 2 para 4 réplicas" \
    "Sobe mais 2 réplicas de Chat e de Auth sem editar nenhuma configuração:" \
    "o HAProxy as descobre pelo DNS do Docker (server-template) e as inclui na rotação."
  executa "docker compose up -d --scale chat=4 --scale auth=4" \
    "docker compose up -d --scale chat=4 --scale auth=4; wait_up chat 4 45; wait_up auth 4 45; haproxy_status | grep -E 'chat|auth'"

  etapa 3.2 "Resultado dos experimentos: gráfico" \
    "Foi medido 1, 2 e 4 réplicas, 3 repetições cada (27 execuções), com 100 usuários e sem nenhuma mensagem perdida." \
    "Quatro painéis: vazão, latência p95 sob sobrecarga, latência na carga do enunciado (meta de 500 ms) e login."
  executa "abrir tests/results/figures/escalabilidade.png" 'open_win "$(wslpath -w "$REPO/tests/results/figures/escalabilidade.png")"'

  etapa 3.3 "Resultado dos experimentos: tabela" \
    "Carga do enunciado (~90 mensagens/s): p95 abaixo de 500 ms com 1, 2 e 4 réplicas." \
    "Sob sobrecarga (~150 mensagens/s): de 1 para 2 réplicas a vazão sobe cerca de 20% e o p95 cai 22% a 37%;" \
    "de 2 para 4, o ganho é pequeno. O ganho é real, mas sub-linear."
  executa "cat tests/results/figures/tabela_resultados.md"

  etapa 3.4 "Por que o ganho não é linear" \
    "O teto fica em ~1.300 a 1.400 entregas/s, com o sistema não fazendo uso completo dos 8 núcleos:" \
    "o limite são custos compartilhados por todas as réplicas, medidos em sondas:" \
    "commit com fsync no PostgreSQL, trava de linha por conversa e leitura global do stream no Redis." \
    "Além disso, tudo roda em uma única máquina, junto com o gerador de carga."
  manual

  etapa 3.5 "Voltar para 2 réplicas" \
    "Reduz de volta ao padrão. O HAProxy retira as réplicas removidas da rotação."
  executa "docker compose up -d --scale chat=2 --scale auth=2" \
    "docker compose up -d --scale chat=2 --scale auth=2; wait_up chat 2 45; wait_up auth 2 45; haproxy_status | grep -E 'chat|auth'"
}

# =====================================================================================================
b4() {
  bloco "ETAPA 4 DE 5: TESTES"
  etapa 4.1 "Testes unitários do Auth" \
    "Testa o serviço isolado: cadastro, login, hash de senha (bcrypt) e JWT RS256." \
    "Exemplos do que é verificado (código real do repositório):"
  codigo services/auth/tests 'expir|adulter|tamper|forj|invalid'
  codigo services/auth/tests 'hash|senha|password|bcrypt'
  executa "contagem services/auth/tests; $UNIT_AUTH_CMD" "echo 'testes por arquivo:'; contagem services/auth/tests; $UNIT_AUTH_CMD"

  etapa 4.2 "Testes unitários do Chat" \
    "Banco SQLite em memória e Redis falso (fakeredis): rápidos e sem precisar do sistema no ar." \
    "Exemplos: reenviar a mesma mensagem não duplica (idempotência) e token expirado é recusado:"
  codigo services/chat/tests 'reenvio_com_mesmo_client_msg_id'
  codigo services/chat/tests 'token_expirado'
  executa "contagem services/chat/tests; $UNIT_CHAT_CMD" "echo 'testes por arquivo:'; contagem services/chat/tests; $UNIT_CHAT_CMD"

  etapa 4.3 "Testes de integração: Auth -> Chat e Front -> Back" \
    "Rodam contra o sistema real pela porta 8080 (HAProxy), com HTTP e WebSocket de verdade." \
    "Exemplos: um token forjado é recusado pelo Chat (Auth -> Chat) e a mensagem do usuário A" \
    "chega ao usuário B conectado em OUTRA réplica (final do teste):"
  codigo tests 'chat_recusa_sem_token'
  codigo tests 'entre_replicas' 7
  executa "(cd tests && python -m pytest -v)" "wait_up chat 2 30; (cd tests && python -m pytest -v -rs)"

  etapa 4.4 "Teste de carga: 100 usuários e 20 grupos" \
    "100 usuários fazem login ao mesmo tempo, entram em 20 grupos de 10 membros e trocam mensagens." \
    "Enquanto roda, o terminal mostra cada fase (login, grupos, WebSockets) e as conexões por réplica." \
    "No final: mensagens enviadas e entregues, perdidas, duplicadas e latência p95."
  pause "executar"
  local out; out=$(mktemp -d)
  printf "%s\$ python tests/load.py --users 100 --groups 20 --msgs 10%s\n" "$G" "$X"
  (cd tests && python -u load.py --tag demo --msgs 10 --settle 8 --login-concurrency 50 --out "$out") >"$out/log.txt" 2>&1 &
  BG_PID=$!
  local shown=0 total
  while true; do
    total=$(wc -l <"$out/log.txt")                       # mostra as linhas novas do gerador de carga
    [ "$total" -gt "$shown" ] && sed -n "$((shown+1)),${total}p" "$out/log.txt" && shown=$total
    kill -0 "$BG_PID" 2>/dev/null || break
    printf "%s[%s] conexões WebSocket por réplica:%s %s\n" "$D" "$(date +%T)" "$X" \
      "$(haproxy_status | grep -i chat | awk '{split($3,a,"=");printf "%s ",$2"="substr($0,index($0,"sessões=")+8)}')"
    sleep 3
  done
  BG_PID=""
  total=$(wc -l <"$out/log.txt"); [ "$total" -gt "$shown" ] && sed -n "$((shown+1)),${total}p" "$out/log.txt"
  echo; pause "a próxima etapa"
}

# =====================================================================================================
b5() {
  bloco "ETAPA 5 DE 5: LIMITAÇÕES ASSUMIDAS"
  etapa 5.1 "Limitações conhecidas" \
    "- Redis, HAProxy e os dois bancos têm uma instância só (reiniciam sozinhos em 5 a 11 s)." \
    "- A escalabilidade foi medida em uma única máquina, que divide a CPU com o gerador de carga." \
    "- Os gargalos que limitam o ganho foram medidos, não eliminados." \
    "- O token não é renovado: a sessão volta ao login após 60 minutos."
  manual
}


case "${1:-all}" in
  0) b0 ;; 1) b1 ;; 2) b2 ;; 3) b3 ;; 4) b4 ;; 5) b5 ;;
  all) b0; b1; b2; b3; b4; b5 ;;
  *) echo "Uso: $0 [0|1|2|3|4|5]"; exit 1 ;;
esac
clear
printf "%sFim da demonstração.%s\n" "$B" "$X"
