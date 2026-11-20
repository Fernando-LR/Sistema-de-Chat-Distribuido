"""Teste manual do WebSocket pela borda (HAProxy). Uso: tests/.venv/bin/python tests/ws_smoke.py"""
import asyncio
import json
import os
import uuid

import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

BASE = os.getenv("BASE", "http://localhost:8080")
WS_URL = BASE.replace("http", "ws", 1) + "/ws"
PASSWORD = "segredo123"  # senha dos usuários de teste criados antes (não é segredo real)
failures = 0


def check(label: str, ok: bool, extra: str = "") -> None:
    global failures
    failures += 0 if ok else 1
    print(f"[{'OK' if ok else 'FALHOU'}] {label} {extra}")


def login(http: httpx.Client, name: str) -> dict:
    r = http.post("/auth/login", json={"username": name, "password": PASSWORD})
    r.raise_for_status()
    return r.json()


async def open_ws(token: str):
    ws = await connect(WS_URL)
    await ws.send(json.dumps({"type": "auth", "token": token}))
    ready = json.loads(await ws.recv())
    assert ready["type"] == "ready", ready
    return ws, ready


async def recv(ws, timeout: float = 3):
    return json.loads(await asyncio.wait_for(ws.recv(), timeout))


async def silent(ws, secs: float = 1.0) -> bool:
    try:
        await asyncio.wait_for(ws.recv(), secs)
    except asyncio.TimeoutError:
        return True
    return False


async def send(ws, conv: int, body: str, cid: str | None = None) -> str:
    cid = cid or str(uuid.uuid4())
    await ws.send(json.dumps({"type": "send", "conversation_id": conv, "body": body, "client_msg_id": cid}))
    return cid


async def main() -> None:
    with httpx.Client(base_url=BASE, timeout=10) as http:
        a, b, c = login(http, "alice"), login(http, "bob"), login(http, "carol")
        auth = lambda t: {"Authorization": f"Bearer {t['access_token']}"}
        direct = http.post("/api/conversations/direct", json={"user_id": b["user_id"]}, headers=auth(a)).json()["id"]
        group = http.post(
            "/api/conversations/group",
            json={"name": "WS teste", "member_ids": [b["user_id"], c["user_id"]]},
            headers=auth(a),
        ).json()["id"]

        # 1. Token inválido é recusado com o código 4401
        bad = await connect(WS_URL)
        await bad.send(json.dumps({"type": "auth", "token": "lixo"}))
        try:
            await bad.recv()
            check("token inválido fecha a conexão", False)
        except ConnectionClosed as e:
            check("token inválido fecha a conexão com 4401", e.rcvd is not None and e.rcvd.code == 4401)

        wa, ra = await open_ws(a["access_token"])
        wb, rb = await open_ws(b["access_token"])
        wc, rc = await open_ws(c["access_token"])
        print("réplicas:", ra["replica"], rb["replica"], rc["replica"])
        if len({ra["replica"], rb["replica"], rc["replica"]}) > 1:
            print("AVISO: réplicas diferentes; a entrega entre elas só existe a partir da P3.")

        # 2. ping/pong
        await wa.send(json.dumps({"type": "ping"}))
        check("ping devolve pong", (await recv(wa))["type"] == "pong")

        # 3. Bob envia ao grupo: ack para ele; evento para os três
        cid = await send(wb, group, "Olá do WebSocket!")
        ack = await recv(wb)
        check("ack com seq", ack["type"] == "ack" and not ack["duplicate"], f"seq={ack['message']['seq']}")
        evs = [await recv(w) for w in (wa, wb, wc)]
        check(
            "alice, bob e carol receberam o evento",
            all(e["type"] == "message" and e["message"]["body"] == "Olá do WebSocket!" for e in evs),
        )

        # 4. Reenvio com o mesmo client_msg_id: ack duplicado, sem nova entrega
        await send(wb, group, "Olá do WebSocket!", cid)
        ack2 = await recv(wb)
        check(
            "reenvio devolve o mesmo seq e duplicate=true",
            ack2["duplicate"] and ack2["message"]["seq"] == ack["message"]["seq"],
        )
        check("reenvio não é entregue de novo", await silent(wa) and await silent(wc, 0.3))

        # 5. Carol não participa da conversa Alice-Bob
        await send(wc, direct, "intrusa")
        err = await recv(wc)
        check("não membro recebe forbidden", err["type"] == "error" and err["code"] == "forbidden")

        # 6. Corpo vazio e conversa inexistente
        await send(wa, group, "   ")
        check("corpo vazio é bad_request", (await recv(wa))["code"] == "bad_request")
        await send(wa, 999999, "oi")
        check("conversa inexistente é forbidden", (await recv(wa))["code"] == "forbidden")

        # 7. Rajada: 10 mensagens seguidas chegam em ordem, sem lacunas
        for i in range(10):
            await send(wa, group, f"rajada {i}")
        seqs = []
        while len(seqs) < 10:
            m = await recv(wb)
            if m["type"] == "message" and m["message"]["body"].startswith("rajada"):
                seqs.append(m["message"]["seq"])
        check("rajada em ordem e contígua", seqs == list(range(seqs[0], seqs[0] + 10)), str(seqs))

        # 8. O que foi enviado por WebSocket está no histórico REST
        hist = http.get(f"/api/conversations/{group}/messages?limit=200", headers=auth(a)).json()
        check("histórico REST contém as 11 mensagens", len(hist) == 11, f"({len(hist)})")

        for w in (wa, wb, wc):
            await w.close()

    print("\nRESULTADO:", "tudo certo" if failures == 0 else f"{failures} falha(s)")


asyncio.run(main())
