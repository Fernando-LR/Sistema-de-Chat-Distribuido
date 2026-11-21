#!/usr/bin/env bash
# P5.T3 — Experimentos de escalabilidade: 1, 2 e 4 réplicas (Auth e Chat), 3 repetições por cenário.
#
# Uso (da raiz do repositório, na tomada e em modo desempenho; não use o computador durante a execução):
#   bash tests/run_experiments.sh
# Variáveis opcionais:
#   SIZES="1 2 4"      números de réplicas a testar
#   PROFILES="20:1.0 20:0.4 100:0.4"  perfis de carga "grupos:intervalo" (intervalo médio entre mensagens de cada
#                      usuário, em s: menor = carga maior; mais grupos = menos disputa por conversa)
#   REPS=3             repetições por cenário
#   LOGIN_CONC=50      logins simultâneos na preparação
#   MSGS=30            mensagens por usuário
# Saídas em tests/results/: summary.csv (uma linha por execução), *_latencias.csv e stats_*.csv (CPU por contêiner).
# Ao final, o sistema volta a 2 réplicas de Auth e de Chat.
set -u
TESTS="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$TESTS")"
SIZES="${SIZES:-1 2 4}"
PROFILES="${PROFILES:-20:1.0 20:0.4 100:0.4}"
REPS="${REPS:-3}"
LOGIN_CONC="${LOGIN_CONC:-50}"
MSGS="${MSGS:-30}"
STATS_URL="${STATS_URL:-http://localhost:8404/;csv}"
OUT="$TESTS/results"
mkdir -p "$OUT"

dc() { (cd "$ROOT" && docker compose "$@"); }

# Quantos servidores do backend $1 o HAProxy considera UP (coluna 18 do CSV de estatísticas)
up_count() {
  curl -fsS --max-time 3 "$STATS_URL" 2>/dev/null |
    awk -F, -v b="$1" '$1==b && $2!="FRONTEND" && $2!="BACKEND" && $18=="UP" {n++} END {print n+0}'
}

wait_ready() {
  local n=$1
  for _ in $(seq 60); do
    if [ "$(up_count auth)" = "$n" ] && [ "$(up_count chat)" = "$n" ]; then
      sleep 3
      [ "$(up_count auth)" = "$n" ] && [ "$(up_count chat)" = "$n" ] && return 0
    fi
    sleep 2
  done
  echo "ERRO: o HAProxy não chegou a $n servidores UP em Auth e Chat" >&2
  return 1
}

sample_stats() {
  echo "t,container,cpu,mem" > "$1"
  while true; do
    docker stats --no-stream --format '{{.Name}},{{.CPUPerc}},{{.MemUsage}}' 2>/dev/null |
      while IFS= read -r line; do echo "$(date +%s),$line" >> "$1"; done
    sleep 2
  done
}

for n in $SIZES; do
  echo; echo "=================== $n réplica(s) de Auth e de Chat ==================="
  dc up -d --no-build --scale auth="$n" --scale chat="$n" || exit 1
  wait_ready "$n" || exit 1
  sleep 5
  for profile in $PROFILES; do
    g="${profile%%:*}"; iv="${profile##*:}"
    for rep in $(seq "$REPS"); do
      echo; echo "--- ${n} réplica(s), ${g} grupos, intervalo ${iv}s, repetição ${rep}/${REPS} ---"
      stats="$OUT/stats_${n}r_g${g}_i${iv}_rep${rep}.csv"
      sample_stats "$stats" & spid=$!
      (cd "$TESTS" && .venv/bin/python load.py --tag "${n}r" --rep "$rep" --groups "$g" --interval "$iv" --msgs "$MSGS" --login-concurrency "$LOGIN_CONC")
      kill "$spid" 2>/dev/null; wait "$spid" 2>/dev/null
      sleep 10
    done
  done
done

echo; echo "Restaurando 2 réplicas de Auth e de Chat..."
dc up -d --no-build --scale auth=2 --scale chat=2
echo "Concluído. Resultados em $OUT/summary.csv"
