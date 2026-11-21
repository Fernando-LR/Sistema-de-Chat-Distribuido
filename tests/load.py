"""P5.T2 — Teste de carga do chat pela borda (HAProxy).

Cenário (padrão): 100 usuários fazem login ao mesmo tempo, entram em 20 grupos de 10 membros (cada usuário
fica em 2 grupos), conectam por WebSocket e enviam MSGS mensagens cada, com intervalo médio INTERVAL.
Mede: latência de login, de conexão, de confirmação (ack) e fim-a-fim (envio -> recebimento por outro
membro, em outra réplica ou não), além de mensagens perdidas, duplicadas e erros.

Uso (a partir de tests/, com o ambiente virtual ativo e o sistema no ar):
    python load.py --tag 2r --rep 1
Saída: results/<tag>_rep<rep>_<data>_latencias.csv (uma linha por ack/entrega) e uma linha em results/summary.csv.
Código de saída: 0 se nenhuma mensagem se perdeu nem duplicou e não houve erro; 1 caso contrário.

Observação: o gerador de carga roda na mesma máquina que o sistema e disputa CPU com ele (relatar no relatório).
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
from dataclasses import dataclass, field
from datetime import datetime

import httpx
from websockets.asyncio.client import connect

from wsutil import BASE, PASSWORD, WS_URL


def pct(values, p):
    if not values:
        return float("nan")
    s = sorted(values)
    return s[min(len(s) - 1, max(0, round(p / 100 * (len(s) - 1))))]


@dataclass
class User:
    idx: int
    name: str
    token: str = ""
    uid: int = 0
    login_ms: float = 0.0
    groups: list = field(default_factory=list)
    received: set = field(default_factory=set)


@dataclass
class Sent:
    sender: int
    group: int
    t0: float
    ack_ms: float | None = None


class Stats:
    def __init__(self, run):
        self.run = run
        self.sent: dict[str, Sent] = {}
        self.deliveries: list[float] = []
        self.dups = 0
        self.errors: list = []
        self.disconnects = 0
        self.send_fail = 0
        self.connect_ms: list[float] = []
        self.replicas: Counter = Counter()
        self.closing = False
        self.t_first_send = None
        self.t_last_send = None
        self.t_last_delivery = None


async def setup_users(http, a):
    users = [User(i, f"ld{i:04d}") for i in range(a.users)]
    sem = asyncio.Semaphore(a.login_concurrency)

    async def one(u):
        async with sem:
            r = await http.post("/auth/register", json={"username": u.name, "password": PASSWORD})
            if r.status_code not in (201, 409):
                raise RuntimeError(f"registro de {u.name}: {r.status_code} {r.text}")
            t0 = time.perf_counter()
            r = await http.post("/auth/login", json={"username": u.name, "password": PASSWORD})
            u.login_ms = (time.perf_counter() - t0) * 1000
            r.raise_for_status()
            data = r.json()
            u.token, u.uid = data["access_token"], data["user_id"]

    await asyncio.gather(*(one(u) for u in users))
    return users


async def create_groups(http, users, a, run):
    step = max(1, a.users // a.groups)
    sem = asyncio.Semaphore(10)
    groups = []

    async def one(g):
        members = [(g * step + k) % a.users for k in range(a.group_size)]
        members = list(dict.fromkeys(members))
        creator = users[members[0]]
        async with sem:
            r = await http.post(
                "/api/conversations/group",
                json={"name": f"carga-{run}-{g}", "member_ids": [users[m].uid for m in members[1:]]},
                headers={"Authorization": f"Bearer {creator.token}"},
            )
        r.raise_for_status()
        return {"id": r.json()["id"], "members": members}

    groups = await asyncio.gather(*(one(g) for g in range(a.groups)))
    for g in groups:
        for m in g["members"]:
            users[m].groups.append(g)
    return groups


async def open_socket(u, st):
    t0 = time.perf_counter()
    ws = await connect(WS_URL, max_size=2**20)
    await ws.send(json.dumps({"type": "auth", "token": u.token}))
    ready = json.loads(await asyncio.wait_for(ws.recv(), 15))
    if ready.get("type") != "ready":
        raise RuntimeError(f"{u.name}: esperava ready, veio {ready}")
    st.connect_ms.append((time.perf_counter() - t0) * 1000)
    st.replicas[ready["replica"]] += 1
    return ws


async def reader(u, ws, st):
    try:
        async for raw in ws:
            d = json.loads(raw)
            kind = d.get("type")
            if kind == "ack":
                s = st.sent.get(d["client_msg_id"])
                if s and s.ack_ms is None:
                    s.ack_ms = (time.perf_counter() - s.t0) * 1000
            elif kind == "message":
                m = d["message"]
                if m["sender_id"] == u.uid or not m["body"].startswith(st.run + "|"):
                    continue
                cid = m["client_msg_id"]
                if cid in u.received:
                    st.dups += 1
                    continue
                u.received.add(cid)
                now = time.time()
                st.deliveries.append((now - float(m["body"].rsplit("|", 1)[1])) * 1000)
                st.t_last_delivery = time.perf_counter()
            elif kind == "error":
                st.errors.append(d)
    except Exception as exc:  # conexão caiu
        if not st.closing:
            st.disconnects += 1
            st.errors.append({"type": "disconnect", "user": u.name, "error": repr(exc)})
    else:
        if not st.closing:
            st.disconnects += 1


async def sender(u, ws, st, a):
    if not u.groups:
        return
    await asyncio.sleep(random.uniform(0, a.interval))
    for n in range(a.msgs):
        g = random.choice(u.groups)
        cid = str(uuid.uuid4())
        body = f"{st.run}|{u.idx}-{n}|{time.time():.6f}"
        st.sent[cid] = Sent(u.idx, g["id"], time.perf_counter())
        if st.t_first_send is None:
            st.t_first_send = time.perf_counter()
        try:
            await ws.send(json.dumps({"type": "send", "conversation_id": g["id"], "body": body, "client_msg_id": cid}))
        except Exception:
            st.send_fail += 1
            return
        st.t_last_send = time.perf_counter()
        await asyncio.sleep(a.interval * random.uniform(0.5, 1.5))


async def main(a):
    run = datetime.now().strftime("%Y%m%d%H%M%S")
    st = Stats(run)
    print(f"Carga: {a.users} usuários, {a.groups} grupos de {a.group_size}, {a.msgs} msgs/usuário, intervalo {a.interval}s, {BASE}")
    async with httpx.AsyncClient(base_url=BASE, timeout=60, limits=httpx.Limits(max_connections=300)) as http:
        t = time.perf_counter()
        users = await setup_users(http, a)
        print(f"login de {a.users} usuários (simultâneos: {a.login_concurrency}) em {time.perf_counter()-t:.1f}s")
        groups = await create_groups(http, users, a, run)
        print(f"{len(groups)} grupos criados")

    # Deixa a CPU e os health checks do HAProxy se acalmarem depois da rajada de logins (bcrypt),
    # para os WebSockets não serem distribuídos enquanto uma réplica está marcada como DOWN.
    await asyncio.sleep(a.settle)

    socks = [None] * a.users
    sem = asyncio.Semaphore(25)

    async def conn(u):
        async with sem:
            socks[u.idx] = await open_socket(u, st)

    await asyncio.gather(*(conn(u) for u in users))
    print(f"{a.users} WebSockets conectados; réplicas: {dict(st.replicas)}")
    readers = [asyncio.create_task(reader(u, socks[u.idx], st)) for u in users]

    t_start = time.perf_counter()
    cpu_start = time.process_time()
    await asyncio.gather(*(sender(u, socks[u.idx], st, a) for u in users))
    t_end_send = time.perf_counter()

    acked = {c: s for c, s in st.sent.items()}
    expected = sum(len(groups_by_id(groups)[s.group]) - 1 for s in acked.values())
    deadline = time.perf_counter() + a.drain
    # espera a fila esvaziar: todos os acks e todas as entregas esperadas (de todas as mensagens enviadas)
    while time.perf_counter() < deadline and (
        len(st.deliveries) < expected or any(s.ack_ms is None for s in st.sent.values())
    ):
        await asyncio.sleep(0.2)
    t_done = time.perf_counter()
    gen_cpu = (time.process_time() - cpu_start) / max(1e-9, t_done - t_start) * 100  # ~100 = gerador saturado

    st.closing = True
    for w in socks:
        await w.close()
    await asyncio.gather(*readers, return_exceptions=True)

    # ---- contabilidade ----
    gm = groups_by_id(groups)
    sent = len(st.sent)
    acks = [s.ack_ms for s in st.sent.values() if s.ack_ms is not None]
    no_ack = sent - len(acks)
    lost = 0
    for cid, s in st.sent.items():
        if s.ack_ms is None:
            continue
        for r in gm[s.group]:
            if r != s.sender and cid not in users[r].received:
                lost += 1
    expected_acked = sum(len(gm[s.group]) - 1 for s in st.sent.values() if s.ack_ms is not None)
    delivered = len(st.deliveries)
    send_window = max(1e-9, (st.t_last_send or t_end_send) - (st.t_first_send or t_start))
    deliver_window = max(1e-9, (st.t_last_delivery or t_done) - (st.t_first_send or t_start))
    logins = [u.login_ms for u in users]

    row = {
        "tag": a.tag, "rep": a.rep, "run": run, "users": a.users, "groups": a.groups, "group_size": a.group_size,
        "interval_s": a.interval, "sent": sent, "acked": len(acks), "no_ack": no_ack,
        "expected_deliveries": expected_acked, "delivered": delivered, "lost": lost, "duplicates": st.dups,
        "errors": len(st.errors), "disconnects": st.disconnects, "drain_s": round(t_done - t_end_send, 1), "gen_cpu_pct": round(gen_cpu),
        "send_per_s": round(sent / send_window, 1), "deliveries_per_s": round(delivered / deliver_window, 1),
        "login_p50_ms": round(pct(logins, 50)), "login_p95_ms": round(pct(logins, 95)),
        "connect_p95_ms": round(pct(st.connect_ms, 95)),
        "ack_p50_ms": round(pct(acks, 50), 1), "ack_p95_ms": round(pct(acks, 95), 1), "ack_p99_ms": round(pct(acks, 99), 1),
        "e2e_p50_ms": round(pct(st.deliveries, 50), 1), "e2e_p95_ms": round(pct(st.deliveries, 95), 1),
        "e2e_p99_ms": round(pct(st.deliveries, 99), 1), "e2e_max_ms": round(max(st.deliveries, default=float("nan")), 1),
        "ws_replicas": json.dumps(dict(st.replicas), sort_keys=True),
    }

    os.makedirs(a.out, exist_ok=True)
    stem = os.path.join(a.out, f"{a.tag}_rep{a.rep}_{run}")
    with open(stem + "_latencias.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tipo", "ms"])
        w.writerows(("ack", round(v, 2)) for v in acks)
        w.writerows(("entrega", round(v, 2)) for v in st.deliveries)
    summary = os.path.join(a.out, "summary.csv")
    new = not os.path.exists(summary)
    with open(summary, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)

    print("\n=== Resultado ===")
    print(f"mensagens enviadas: {sent} (confirmadas {len(acks)}, sem ack {no_ack}) em {send_window:.1f}s -> {row['send_per_s']} msg/s")
    print(f"entregas: {delivered}/{expected_acked} esperadas ({row['deliveries_per_s']}/s); perdidas: {lost}; duplicadas: {st.dups}")
    print(f"login p50/p95: {row['login_p50_ms']}/{row['login_p95_ms']} ms | conexão WS p95: {row['connect_p95_ms']} ms")
    print(f"ack p50/p95/p99: {row['ack_p50_ms']}/{row['ack_p95_ms']}/{row['ack_p99_ms']} ms")
    print(f"fim-a-fim p50/p95/p99/máx: {row['e2e_p50_ms']}/{row['e2e_p95_ms']}/{row['e2e_p99_ms']}/{row['e2e_max_ms']} ms")
    print(f"CPU do gerador de carga: {round(gen_cpu)}% de um núcleo (perto de 100% = o gerador é o limite)")
    print(f"fila esvaziou {row['drain_s']}s depois do último envio")
    print(f"erros: {len(st.errors)} (desconexões {st.disconnects}); falhas de envio: {st.send_fail}")
    for e in st.errors[:5]:
        print("  erro:", e)
    print(f"arquivos: {stem}_latencias.csv e {summary}")
    ok = lost == 0 and st.dups == 0 and not st.errors and no_ack == 0 and st.send_fail == 0
    print("RESULTADO:", "tudo certo" if ok else "HOUVE PROBLEMAS")
    return 0 if ok else 1


def groups_by_id(groups):
    return {g["id"]: g["members"] for g in groups}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--users", type=int, default=100)
    p.add_argument("--groups", type=int, default=20)
    p.add_argument("--group-size", type=int, default=10)
    p.add_argument("--msgs", type=int, default=20, help="mensagens por usuário")
    p.add_argument("--interval", type=float, default=1.0, help="intervalo médio entre mensagens de um usuário (s)")
    p.add_argument("--login-concurrency", type=int, default=100)
    p.add_argument("--settle", type=float, default=8.0, help="pausa entre a preparação (logins) e a abertura dos WebSockets (s)")
    p.add_argument("--drain", type=float, default=60.0, help="espera máxima pelos últimos acks e entregas, depois do último envio (s)")
    p.add_argument("--tag", default="teste", help="rótulo do cenário, ex.: 1r, 2r, 4r")
    p.add_argument("--rep", type=int, default=1, help="número da repetição")
    p.add_argument("--out", default="results")
    raise SystemExit(asyncio.run(main(p.parse_args())))
