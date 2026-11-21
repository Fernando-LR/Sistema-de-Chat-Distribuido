"""P5.T4 — Falha de uma réplica de Chat durante a carga.

Reaproveita a preparação do load.py (usuários, grupos) e usa clientes que se comportam como o front-end real:
reconectam com backoff e jitter, mandam `sync` com o cursor de cada conversa (cursor só avança sem lacunas),
reenviam as mensagens ainda sem ack com o mesmo client_msg_id e descartam repetidas por (conversa, seq).

Roteiro: carga normal -> no instante --kill-at derruba a réplica de Chat com mais conexões (docker kill = queda
abrupta, ou docker stop = parada com SIGTERM) -> opcionalmente religa depois de --restart-after segundos.
Mede: quantos clientes caíram, tempo até cada um voltar (reconexão + sync), mensagens perdidas ao vivo,
recuperadas pelo sync, perdidas de vez, repetições descartadas e a vazão por segundo ao redor da falha.

Uso (a partir de tests/, com o sistema no ar e o docker acessível):
    python failover.py --mode kill --tag falha_kill
"""
import argparse
import asyncio
import csv
import json
import os
import random
import time
import uuid
from collections import Counter
from datetime import datetime

import httpx
from websockets.asyncio.client import connect

from load import create_groups, groups_by_id, pct, setup_users
from wsutil import BASE, WS_URL


class Run:
    def __init__(self, run_id):
        self.run = run_id
        self.closing = False
        self.t0 = time.perf_counter()  # início do envio (referência da linha do tempo)
        self.sent = {}  # cid -> dict(sender, group, t0, ack_ms)
        self.live = []  # latências (ms) de entregas recebidas ao vivo
        self.via_sync = []  # latências (ms) de entregas recuperadas pelo sync
        self.redeliveries = 0  # repetidas descartadas por (conversa, seq)
        self.disconnects = 0
        self.connect_fail = 0
        self.recoveries = []  # (usuário, segundos entre cair e o sync terminar)
        self.errors = []
        self.replicas = Counter()
        self.timeline = Counter()  # segundo -> entregas
        self.ack_timeline = Counter()
        self.events = []  # (segundo, texto)

    def now(self):
        return time.perf_counter() - self.t0

    def event(self, text):
        self.events.append((round(self.now(), 1), text))
        print(f"[t={self.now():6.1f}s] {text}")


class Client:
    def __init__(self, user, run, args):
        self.u, self.r, self.a = user, run, args
        self.ws = None
        self.replica = None
        self.cursor = {}
        self.above = {}
        self.seen = set()
        self.received = set()  # client_msg_id de mensagens de outros, para a contabilidade
        self.pending = {}  # cid -> frame ainda sem ack
        self.t_disc = None
        self.synced = asyncio.Event()
        self.first_ready = asyncio.Event()
        self.task = None

    # --- cursor sem lacunas, igual ao app.js ---
    def advance(self, conv, seq):
        cur = self.cursor.get(conv, 0)
        if seq <= cur:
            return
        ab = self.above.setdefault(conv, set())
        ab.add(seq)
        while cur + 1 in ab:
            cur += 1
            ab.discard(cur)
        self.cursor[conv] = cur

    def sync_frame(self, only=None):
        ids = only if only is not None else [g["id"] for g in self.u.groups]
        return json.dumps({"type": "sync", "cursors": {str(i): self.cursor.get(i, 0) for i in ids}})

    def on_message(self, m, via):
        key = (m["conversation_id"], m["seq"])
        if key in self.seen:
            if via == "live":
                self.r.redeliveries += 1
            return
        self.seen.add(key)
        self.advance(*key)
        if m["sender_id"] == self.u.uid or not m["body"].startswith(self.r.run + "|"):
            return
        self.received.add(m["client_msg_id"])
        lat = (time.time() - float(m["body"].rsplit("|", 1)[1])) * 1000
        (self.r.live if via == "live" else self.r.via_sync).append(lat)
        self.r.timeline[int(self.r.now())] += 1

    async def handle(self, d):
        kind = d.get("type")
        if kind == "ack":
            self.pending.pop(d["client_msg_id"], None)
            s = self.r.sent.get(d["client_msg_id"])
            if s and s["ack_ms"] is None:
                s["ack_ms"] = (time.perf_counter() - s["t0"]) * 1000
                self.r.ack_timeline[int(self.r.now())] += 1
            if d.get("message"):
                self.advance(d["message"]["conversation_id"], d["message"]["seq"])
        elif kind == "message":
            self.on_message(d["message"], "live")
        elif kind == "sync":
            for m in d["messages"]:
                self.on_message(m, "sync")
            if d.get("truncated"):
                await self.ws.send(self.sync_frame(d["truncated"]))
            else:
                if self.t_disc is not None:
                    self.r.recoveries.append((self.u.name, time.perf_counter() - self.t_disc))
                    self.t_disc = None
                self.synced.set()
        elif kind == "error":
            self.r.errors.append(d)

    async def run(self):
        attempt = 0
        while not self.r.closing:
            try:
                ws = await connect(WS_URL, max_size=2**20, open_timeout=8)
                await ws.send(json.dumps({"type": "auth", "token": self.u.token}))
                ready = json.loads(await asyncio.wait_for(ws.recv(), 8))
                if ready.get("type") != "ready":
                    raise RuntimeError(f"esperava ready: {ready}")
            except Exception:
                self.r.connect_fail += 1
                attempt += 1
                await self._backoff(attempt)
                continue
            attempt = 0
            self.ws, self.replica = ws, ready["replica"]
            if not self.first_ready.is_set():
                self.r.replicas[self.replica] += 1
                self.first_ready.set()
            self.synced.clear()
            try:
                await ws.send(self.sync_frame())
                for frame in list(self.pending.values()):  # reenvia o que ficou sem ack (mesmo client_msg_id)
                    await ws.send(json.dumps(frame))
                async for raw in ws:
                    await self.handle(json.loads(raw))
            except Exception:
                pass
            self.ws = None
            if self.r.closing:
                return
            self.r.disconnects += 1
            if self.t_disc is None:
                self.t_disc = time.perf_counter()
            attempt = 1
            await self._backoff(attempt)

    @staticmethod
    async def _backoff(attempt):
        base = min(8.0, 0.5 * 2 ** (attempt - 1))
        await asyncio.sleep(random.uniform(base / 2, base))

    async def send_message(self, group_id, body):
        cid = str(uuid.uuid4())
        frame = {"type": "send", "conversation_id": group_id, "body": body, "client_msg_id": cid}
        self.r.sent[cid] = {"sender": self.u.idx, "group": group_id, "t0": time.perf_counter(), "ack_ms": None}
        self.pending[cid] = frame
        if self.ws is not None:
            try:
                await self.ws.send(json.dumps(frame))
            except Exception:
                pass  # fica pendente; sai na reconexão

    async def sender(self):
        u = self.u
        if not u.groups:
            return
        await asyncio.sleep(random.uniform(0, self.a.interval))
        for n in range(self.a.msgs):
            g = random.choice(u.groups)
            await self.send_message(g["id"], f"{self.r.run}|{u.idx}-{n}|{time.time():.6f}")
            await asyncio.sleep(self.a.interval * random.uniform(0.5, 1.5))


async def docker(*cmd):
    p = await asyncio.create_subprocess_exec("docker", *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    out, _ = await p.communicate()
    return p.returncode, out.decode().strip()


async def chaos(run, clients, args):
    await asyncio.sleep(args.kill_at)
    counts = Counter(c.replica for c in clients if c.replica)
    target, n = counts.most_common(1)[0]
    run.event(f"derrubando a réplica {target} ({n} conexões; distribuição {dict(counts)}) com docker {args.mode}")
    t_kill = time.perf_counter()
    rc, out = await docker(args.mode, target)
    run.t_kill = t_kill
    run.target = target
    run.event(f"docker {args.mode} terminou (rc={rc}) em {time.perf_counter()-t_kill:.1f}s")
    if rc != 0:
        run.errors.append({"type": "docker", "out": out})
        return
    if args.restart_after > 0:
        await asyncio.sleep(args.restart_after)
        rc, out = await docker("start", target)
        run.event(f"réplica {target} religada (rc={rc})")


async def main(a):
    run_id = datetime.now().strftime("%Y%m%d%H%M%S")
    run = Run(run_id)
    run.t_kill = None
    run.target = None
    print(f"Falha sob carga: {a.users} usuários, {a.groups} grupos, {a.msgs} msgs/usuário, intervalo {a.interval}s, modo {a.mode}")
    async with httpx.AsyncClient(base_url=BASE, timeout=60, limits=httpx.Limits(max_connections=300)) as http:
        users = await setup_users(http, a)
        groups = await create_groups(http, users, a, run_id)
    await asyncio.sleep(a.settle)

    clients = [Client(u, run, a) for u in users]
    sem = asyncio.Semaphore(25)

    async def start(c):
        async with sem:
            c.task = asyncio.create_task(c.run())
            await asyncio.wait_for(c.first_ready.wait(), 30)

    await asyncio.gather(*(start(c) for c in clients))
    await asyncio.gather(*(c.synced.wait() for c in clients))
    print(f"{a.users} clientes conectados; réplicas: {dict(run.replicas)}")

    run.t0 = time.perf_counter()
    chaos_task = asyncio.create_task(chaos(run, clients, a))
    await asyncio.gather(*(c.sender() for c in clients))
    t_send_end = run.now()
    run.event("último envio feito")
    await chaos_task

    gm = groups_by_id(groups)
    deadline = time.perf_counter() + a.drain

    def missing_live():
        return sum(
            1 for cid, s in run.sent.items() for r in gm[s["group"]]
            if r != s["sender"] and cid not in clients[r].received
        )

    while time.perf_counter() < deadline and (
        any(s["ack_ms"] is None for s in run.sent.values()) or missing_live() > 0
    ):
        await asyncio.sleep(0.5)
    no_ack = sum(1 for s in run.sent.values() if s["ack_ms"] is None)
    lost_before_final = missing_live()
    live_n, sync_n = len(run.live), len(run.via_sync)

    # Sync final de todos (equivale ao usuário recarregar a página): o que ainda faltar foi perdido de vez
    if lost_before_final:
        run.event(f"{lost_before_final} entregas ainda faltando; sync final de todos os clientes")
        for c in clients:
            c.synced.clear()
            if c.ws is not None:
                await c.ws.send(c.sync_frame())
        await asyncio.wait_for(asyncio.gather(*(c.synced.wait() for c in clients)), 30)
    lost_final = missing_live()
    t_done = run.now()

    run.closing = True
    for c in clients:
        if c.ws is not None:
            await c.ws.close()
    await asyncio.gather(*(c.task for c in clients), return_exceptions=True)

    acks = [s["ack_ms"] for s in run.sent.values() if s["ack_ms"] is not None]
    rec = sorted(t for _, t in run.recoveries)
    all_lat = run.live + run.via_sync
    expected = sum(len(gm[s["group"]]) - 1 for s in run.sent.values())
    row = {
        "tag": a.tag, "run": run_id, "mode": a.mode, "users": a.users, "groups": a.groups, "interval_s": a.interval,
        "kill_at_s": a.kill_at, "restart_after_s": a.restart_after, "sent": len(run.sent), "no_ack": no_ack,
        "expected_deliveries": expected, "delivered_live": live_n, "recovered_by_sync": sync_n,
        "lost_before_final_sync": lost_before_final, "lost_final": lost_final, "redeliveries_filtered": run.redeliveries,
        "disconnected_clients": len(rec), "recovery_p50_s": round(pct(rec, 50), 2), "recovery_p95_s": round(pct(rec, 95), 2),
        "recovery_max_s": round(max(rec, default=float("nan")), 2), "connect_failures": run.connect_fail,
        "ack_p50_ms": round(pct(acks, 50), 1), "ack_p95_ms": round(pct(acks, 95), 1), "ack_max_ms": round(max(acks, default=float("nan")), 1),
        "e2e_p50_ms": round(pct(all_lat, 50), 1), "e2e_p95_ms": round(pct(all_lat, 95), 1), "e2e_max_ms": round(max(all_lat, default=float("nan")), 1),
        "errors": len(run.errors), "ws_replicas": json.dumps(dict(run.replicas), sort_keys=True),
    }
    os.makedirs(a.out, exist_ok=True)
    stem = os.path.join(a.out, f"{a.tag}_{run_id}")
    with open(stem + "_linha_do_tempo.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["segundo", "entregas", "acks"])
        for s in range(0, int(t_done) + 1):
            w.writerow([s, run.timeline.get(s, 0), run.ack_timeline.get(s, 0)])
    summary = os.path.join(a.out, "falha_summary.csv")
    new = not os.path.exists(summary)
    with open(summary, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)

    print("\n=== Resultado ===")
    print(f"mensagens: {row['sent']} enviadas, {no_ack} sem ack no fim")
    print(f"entregas esperadas {expected}: {live_n} ao vivo + {sync_n} recuperadas pelo sync; "
          f"faltando antes do sync final: {lost_before_final}; perdidas de vez: {lost_final}")
    print(f"repetições descartadas pelo cliente (at-least-once): {run.redeliveries}")
    print(f"clientes que caíram: {len(rec)} | tempo de recuperação p50/p95/máx: {row['recovery_p50_s']}/{row['recovery_p95_s']}/{row['recovery_max_s']} s "
          f"| falhas de conexão durante o backoff: {run.connect_fail}")
    print(f"ack p50/p95/máx: {row['ack_p50_ms']}/{row['ack_p95_ms']}/{row['ack_max_ms']} ms | fim-a-fim p50/p95/máx: {row['e2e_p50_ms']}/{row['e2e_p95_ms']}/{row['e2e_max_ms']} ms")
    if run.t_kill is not None:
        k = int(run.t_kill - run.t0)
        print(f"\nentregas por segundo ao redor da queda (t={k}s):")
        print("  seg:  " + " ".join(f"{s - k:+4d}" for s in range(k - 3, k + 13)))
        print("  ent.: " + " ".join(f"{run.timeline.get(s, 0):4d}" for s in range(k - 3, k + 13)))
    for e in run.errors[:5]:
        print("  erro:", e)
    print(f"arquivos: {stem}_linha_do_tempo.csv e {summary}")
    ok = lost_final == 0 and no_ack == 0 and not run.errors
    print("RESULTADO:", "nenhuma mensagem perdida de vez" if ok else "HOUVE PERDA OU ERRO")
    return 0 if ok else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--users", type=int, default=100)
    p.add_argument("--groups", type=int, default=20)
    p.add_argument("--group-size", type=int, default=10)
    p.add_argument("--msgs", type=int, default=50)
    p.add_argument("--interval", type=float, default=1.0)
    p.add_argument("--login-concurrency", type=int, default=50)
    p.add_argument("--settle", type=float, default=8.0)
    p.add_argument("--drain", type=float, default=60.0)
    p.add_argument("--mode", choices=["kill", "stop"], default="kill", help="kill = queda abrupta (SIGKILL); stop = SIGTERM")
    p.add_argument("--kill-at", type=float, default=15.0, help="segundos depois do início do envio")
    p.add_argument("--restart-after", type=float, default=20.0, help="religa a réplica depois de N s (0 = não religa)")
    p.add_argument("--tag", default="falha")
    p.add_argument("--out", default="results")
    raise SystemExit(asyncio.run(main(p.parse_args())))
