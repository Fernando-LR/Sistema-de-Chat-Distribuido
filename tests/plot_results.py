"""P5.T5 — Gráficos e tabela dos experimentos de escalabilidade (lê results/summary.csv).

Uso (a partir de tests/, com o ambiente virtual ativo):
    pip install -r requirements-plot.txt     # matplotlib e pandas
    python plot_results.py                   # lê results/summary.csv
Saídas em results/figures/: escalabilidade.png, escalabilidade.svg e tabela_resultados.md.
Também confere os dados: perdas, duplicatas, erros e distribuição uniforme dos WebSockets entre as réplicas.
"""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

SRC = sys.argv[1] if len(sys.argv) > 1 else "results/summary.csv"
OUT = os.path.join(os.path.dirname(SRC) or ".", "figures")
os.makedirs(OUT, exist_ok=True)

# Paleta (rampa ordinal de um só matiz, validada: claro -> escuro = 1, 2 e 4 réplicas)
SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e3e2de"
RAMP = {1: "#86b6ef", 2: "#2a78d6", 4: "#104281"}

d = pd.read_csv(SRC)
d["n"] = d["tag"].str.rstrip("r").astype(int)

# ---------- conferência dos dados ----------
d["uniforme"] = d["ws_replicas"].apply(lambda s: (lambda v: max(v) - min(v) <= 1)(list(json.loads(s).values())))
d["n_ws"] = d["ws_replicas"].apply(lambda s: len(json.loads(s)))
problemas = []
if d["lost"].sum() or d["duplicates"].sum() or d["errors"].sum() or d["no_ack"].sum():
    problemas.append("há perdas, duplicatas, erros ou mensagens sem ack")
if not d["uniforme"].all() or not (d["n_ws"] == d["n"]).all():
    problemas.append("distribuição dos WebSockets entre as réplicas NÃO é uniforme em todas as linhas")
print(f"{len(d)} execuções | perdidas {d['lost'].sum()} | duplicadas {d['duplicates'].sum()} | erros {d['errors'].sum()} | sem ack {d['no_ack'].sum()}")
print("conferência:", "OK" if not problemas else "; ".join(problemas))

heavy = d[d["interval_s"] == 0.4]
light = d[(d["interval_s"] == 1.0) & (d["groups"] == 20)]
SIZES = [1, 2, 4]

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "text.color": INK, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.edgecolor": GRID, "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
    "svg.fonttype": "none",
})


def style(ax, ylabel, title, sub):
    ax.set_ylabel(ylabel)
    ax.yaxis.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="both", length=0)
    ax.text(0, 1.17, title, transform=ax.transAxes, fontsize=11.5, fontweight="bold", color=INK, va="bottom")
    ax.text(0, 1.06, sub, transform=ax.transAxes, fontsize=9, color=INK2, va="bottom")


def bars(ax, df, col, scale, positions, fmt, stat, pad):
    """Barra fina = média (vazão) ou mediana (latência) das repetições; círculos ao lado = cada repetição."""
    rng = np.random.default_rng(7)
    for (key, x) in positions.items():
        n = key[-1]
        v = df.query(key[0]).query(f"n == {n}")[col].to_numpy() / scale
        h = v.mean() if stat == "mean" else float(np.median(v))
        ax.bar(x, h, width=0.5, color=RAMP[n], zorder=2)
        jit = np.linspace(-0.07, 0.07, len(v)) if len(v) <= 3 else rng.uniform(-0.09, 0.09, len(v))
        ax.scatter(x + 0.40 + jit, v, s=24, color=SURFACE, edgecolor=INK, linewidth=0.9, zorder=3)
        ax.text(x, h + pad, fmt.format(h), ha="center", va="bottom", fontsize=9, color=INK, fontweight="bold")


fig, axes = plt.subplots(2, 2, figsize=(11, 8.4))
fig.subplots_adjust(hspace=0.78, wspace=0.28, top=0.81, left=0.08, right=0.98, bottom=0.09)

# posições: grupos (20 e 100) lado a lado, com 1, 2 e 4 réplicas em cada
pos_heavy = {}
for gi, g in enumerate([20, 100]):
    for si, n in enumerate(SIZES):
        pos_heavy[(f"groups == {g}", n)] = gi * 4 + si


def heavy_panel(ax, col, scale, ylabel, title, sub, fmt, pad, stat):
    bars(ax, heavy, col, scale, pos_heavy, fmt, stat, pad)
    ax.set_xticks(list(pos_heavy.values()), [str(k[1]) for k in pos_heavy], fontsize=9)
    ax.set_xlim(-0.7, 7.0)
    for gi, g in enumerate([20, 100]):
        ax.text(gi * 4 + 1, -0.115, f"{g} grupos", transform=ax.get_xaxis_transform(), ha="center", va="top",
                fontsize=9, color=INK2, fontweight="bold")
    ax.set_xlabel("réplicas de Auth e de Chat", labelpad=26)
    style(ax, ylabel, title, sub)


# 1) vazão com carga pesada (média)
ax = axes[0, 0]
ax.set_ylim(0, 1700)
heavy_panel(ax, "deliveries_per_s", 1, "entregas por segundo", "Vazão sob carga pesada",
            "≈ 220 msg/s oferecidas (intervalo 0,4 s); maior é melhor", "{:.0f}", 25, "mean")

# 2) latência p95 fim-a-fim com carga pesada (mediana)
ax = axes[0, 1]
ax.set_ylim(0, 27)
heavy_panel(ax, "e2e_p95_ms", 1000, "segundos (p95 fim-a-fim)", "Latência sob carga pesada",
            "fila acumulada no servidor saturado; menor é melhor", "{:.1f}", 0.4, "median")

# 3) carga leve, 20 grupos (mediana)
ax = axes[1, 0]
pos_light = {("groups == 20", n): i for i, n in enumerate(SIZES)}
ax.set_ylim(0, 2600)
bars(ax, light, "e2e_p95_ms", 1, pos_light, "{:.0f}", "median", 35)
ax.axhline(500, color=INK2, lw=1.2, ls=(0, (4, 3)), zorder=1)
ax.text(-0.62, 530, "meta p95 < 500 ms", ha="left", va="bottom", fontsize=8.5, color=INK2)
ax.set_xticks(list(pos_light.values()), [str(n) for n in SIZES])
ax.set_xlim(-0.65, 2.75)
ax.set_xlabel("réplicas de Auth e de Chat")
style(ax, "milissegundos (p95 fim-a-fim)", "Latência com a carga do enunciado",
      "100 usuários, 20 grupos, ≈ 90 msg/s (intervalo 1,0 s)")

# 4) login simultâneo (mediana das 9 execuções por tamanho)
ax = axes[1, 1]
pos_login = {("groups > 0", n): i for i, n in enumerate(SIZES)}
ax.set_ylim(0, 10.5)
bars(ax, d, "login_p95_ms", 1000, pos_login, "{:.1f}", "median", 0.18)
ax.set_xticks(list(pos_login.values()), [str(n) for n in SIZES])
ax.set_xlim(-0.65, 2.75)
ax.set_xlabel("réplicas de Auth e de Chat")
style(ax, "segundos (p95 do login)", "Login de 100 usuários (50 simultâneos)",
      "bcrypt usa a CPU do notebook; menor é melhor")

# legenda (≥ 2 séries: sempre presente) e título geral
handles = [plt.Rectangle((0, 0), 1, 1, color=RAMP[n]) for n in SIZES]
fig.legend(handles, ["1 réplica", "2 réplicas", "4 réplicas"], loc="upper right", ncol=3, frameon=False,
           bbox_to_anchor=(0.98, 0.985), fontsize=10, labelcolor=INK)
fig.text(0.08, 0.965, "Escalabilidade horizontal do chat", fontsize=14, fontweight="bold", color=INK, va="center")
fig.text(0.08, 0.928, "Auth e Chat com 1, 2 e 4 réplicas. Barra = média (vazão) ou mediana (latência e login) das repetições;",
         fontsize=9.5, color=INK2, va="center")
fig.text(0.08, 0.904, "círculo = cada repetição. Nenhuma mensagem perdida ou duplicada nas 27 execuções.",
         fontsize=9.5, color=INK2, va="center")
fig.savefig(os.path.join(OUT, "escalabilidade.png"), dpi=200)
fig.savefig(os.path.join(OUT, "escalabilidade.svg"))
print("figuras em", OUT)

# ---------- tabela para o relatório ----------
rows = []
perfis = [("20 grupos, 1,0 s", 20, 1.0), ("20 grupos, 0,4 s", 20, 0.4), ("100 grupos, 0,4 s", 100, 0.4)]
for nome, g, iv in perfis:
    for n in SIZES:
        s = d[(d.groups == g) & (d.interval_s == iv) & (d.n == n)]
        rows.append({
            "Perfil": nome, "Réplicas": n,
            "Entregas/s": f"{s.deliveries_per_s.mean():.0f} ({s.deliveries_per_s.min():.0f}–{s.deliveries_per_s.max():.0f})",
            "ack p50 (ms)": f"{s.ack_p50_ms.median():.0f}",
            "fim-a-fim p95 (ms)": f"{s.e2e_p95_ms.median():.0f} ({s.e2e_p95_ms.min():.0f}–{s.e2e_p95_ms.max():.0f})",
            "Fila final (s)": f"{s.drain_s.mean():.1f}",
            "Perdidas": int(s.lost.sum()),
        })
t = pd.DataFrame(rows)
try:
    md = t.to_markdown(index=False)
except ImportError:
    cols = list(t.columns)
    md = "| " + " | ".join(cols) + " |\n|" + "|".join("---" for _ in cols) + "|\n"
    md += "\n".join("| " + " | ".join(str(v) for v in r) + " |" for r in t.itertuples(index=False))
nota = ("\n\nEntregas/s e Fila: média das 3 repetições (mín–máx entre parênteses). ack p50 e fim-a-fim p95: mediana das "
        "3 repetições (mín–máx). Cada execução: 100 usuários, 30 mensagens por usuário, grupos de 10 membros.\n")
with open(os.path.join(OUT, "tabela_resultados.md"), "w") as f:
    f.write(md + nota)
print(md)
