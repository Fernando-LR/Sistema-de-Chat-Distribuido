"""Falha de réplica (P3.T5): derruba a réplica do bob, alice segue falando, bob reconecta
e recupera tudo pelo sync, sem perda e sem duplicata.
Uso: tests/.venv/bin/python tests/ws_failover.py   (abra http://localhost:8404 para ver o HAProxy)"""
import asyncio
import json
import os
import subprocess
import time

import httpx
from websockets.exceptions import ConnectionClosed

from wsutil import BASE, connect_on_other_replica, login, open_ws, recv, send

HOLD = float(os.getenv("HOLD", "10"))  # segundos com a réplica parada, para olhar a página do HAProxy
MISSED = 5
failures = 0


def check(label: str, ok: bool, extra: str = "") -> None:
    global failures
    failures += 0 if ok else 1
    print(f"[{'OK' if ok else 'FALHOU'}] {label} {extra}")


async def reconnect(token: str, limit: float = 30.0):
    """Reconexão com backoff, como o front-end fará."""
    start, delay, attempts = time.monotonic(), 0.2, 0
    while time.monotonic() - start < limit:
        attempts += 1
        try:
            ws, ready = await open_ws(token)
            return ws, ready, attempts
        except Exception:
            await asyncio.sleep(delay)
            delay = min(delay * 2, 2.0)
    raise TimeoutError("não reconectou a tempo")


async def main() -> None:
    with httpx.Client(base_url=BASE, timeout=10) as http:
        a, b = login(http, "alice"), login(http, "bob")
        auth = lambda t: {"Authorization": f"Bearer {t['access_token']}"}
        conv = http.post("/api/conversations/direct", json={"user_id": b["user_id"]}, headers=auth(a)).json()["id"]

    wb, rb = await open_ws(b["access_token"])
    wa, ra = await connect_on_other_replica(a["access_token"], rb["replica"])
    if wa is None:
        print("Não foi possível colocar alice e bob em réplicas diferentes (há só 1 réplica do Chat?).")
        return
    print(f"alice em {ra['replica']} | bob em {rb['replica']} (esta será derrubada)")

    # Mensagem antes da queda: o bob registra o último seq que viu (o cursor dele)
    await send(wa, conv, "antes da queda")
    await recv(wa), await recv(wa)  # ack e evento da alice
    last_seen = (await recv(wb))["message"]["seq"]

    # 1. Derruba a réplica do bob
    t0 = time.monotonic()
    subprocess.run(["docker", "stop", "-t", "1", rb["replica"]], check=True, capture_output=True)
    try:
        await asyncio.wait_for(wb.recv(), 10)
        check("bob percebe a queda da conexão", False)
    except ConnectionClosed:
        check("bob percebe a queda da conexão", True, f"({time.monotonic() - t0:.1f}s)")

    try:
        # 2. Alice continua conversando na outra réplica durante a queda
        for i in range(MISSED):
            await send(wa, conv, f"durante a queda {i}")
            ack = await recv(wa)
            await recv(wa)  # evento da própria alice
            if ack["type"] != "ack":
                check("alice envia durante a queda", False, str(ack))
                break
        else:
            check(f"alice enviou {MISSED} mensagens durante a queda", True)

        # 3. Bob reconecta (backoff) e pede o replay pelo último seq que viu
        wb2, rb2, attempts = await reconnect(b["access_token"])
        recovery = time.monotonic() - t0
        check("bob reconecta em outra réplica", rb2["replica"] != rb["replica"],
              f"({rb2['replica']}, {attempts} tentativa(s), {recovery:.1f}s)")
        await wb2.send(json.dumps({"type": "sync", "cursors": {str(conv): last_seen}}))
        got = {}
        while True:
            m = await recv(wb2)
            if m["type"] == "sync":
                for msg in m["messages"]:
                    got[msg["seq"]] = msg["body"]
                break
            if m["type"] == "message":  # entrega ao vivo durante o sync: também conta
                got[m["message"]["seq"]] = m["message"]["body"]
        expected = list(range(last_seen + 1, last_seen + 1 + MISSED))
        check("sync devolve exatamente as mensagens perdidas, sem lacunas", sorted(got) == expected, str(sorted(got)))
        check("conteúdo na ordem certa", [got[s] for s in sorted(got)] == [f"durante a queda {i}" for i in range(MISSED)])

        # 4. Depois da recuperação, a entrega ao vivo volta ao normal
        await send(wa, conv, "depois da recuperação")
        await recv(wa), await recv(wa)
        live = await recv(wb2)
        check("entrega ao vivo volta ao normal", live["type"] == "message" and live["message"]["body"] == "depois da recuperação")

        print(f"\nRéplica parada por mais {HOLD:.0f}s: olhe http://localhost:8404 (chat deve aparecer DOWN)...")
        await asyncio.sleep(HOLD)
        await wa.close()
        await wb2.close()
    finally:
        subprocess.run(["docker", "start", rb["replica"]], check=False, capture_output=True)
        print("Réplica religada (o HAProxy a marca UP em alguns segundos).")

    print("\nRESULTADO:", "tudo certo" if failures == 0 else f"{failures} falha(s)")


asyncio.run(main())
