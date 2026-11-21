"""Prova a entrega ENTRE réplicas (P3): alice e bob conectados em réplicas diferentes.
Uso: tests/.venv/bin/python tests/ws_cross.py"""
import asyncio
import uuid

import httpx

from wsutil import BASE, login, open_ws, recv, send

failures = 0


def check(label: str, ok: bool, extra: str = "") -> None:
    global failures
    failures += 0 if ok else 1
    print(f"[{'OK' if ok else 'FALHOU'}] {label} {extra}")


async def connect_on_other_replica(token: str, avoid: str, tries: int = 12):
    """Abre conexões até o HAProxy colocar uma em réplica diferente de `avoid`."""
    spare = []
    try:
        for _ in range(tries):
            ws, ready = await open_ws(token)
            if ready["replica"] != avoid:
                return ws, ready
            spare.append(ws)
    finally:
        for w in spare:
            await w.close()
    return None, None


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
        print(f"alice em {ra['replica']} | bob em {rb['replica']}")

        # 1. alice -> bob, réplicas diferentes
        await send(wa, conv, "de alice para bob")
        ack = await recv(wa)
        check("alice recebe o ack", ack["type"] == "ack")
        got = await recv(wb)
        check("bob (outra réplica) recebe a mensagem", got["type"] == "message" and got["message"]["body"] == "de alice para bob")
        own = await recv(wa)
        check("alice também recebe o evento", own["type"] == "message")

        # 2. bob -> alice
        await send(wb, conv, "de bob para alice")
        await recv(wb)  # ack
        got = await recv(wa)
        check("alice recebe a resposta do bob", got["type"] == "message" and got["message"]["body"] == "de bob para alice")
        await recv(wb)  # evento do próprio bob

        # 3. Envio por REST também chega pelo WebSocket
        http.post(
            f"/api/conversations/{conv}/messages",
            json={"body": "via REST", "client_msg_id": str(uuid.uuid4())},
            headers=auth(a),
        ).raise_for_status()
        got = await recv(wb)
        check("mensagem enviada por REST chega ao bob pelo WebSocket", got["message"]["body"] == "via REST")
        await recv(wa)

        # 4. Rajada entre réplicas: ordem e sem perdas
        for i in range(20):
            await send(wa, conv, f"rajada {i}")
        seqs = []
        while len(seqs) < 20:
            m = await recv(wb)
            if m["type"] == "message" and m["message"]["body"].startswith("rajada"):
                seqs.append(m["message"]["seq"])
        check("rajada de 20 chega ao bob em ordem, sem perdas", seqs == list(range(seqs[0], seqs[0] + 20)))

        await wa.close()
        await wb.close()
    print("\nRESULTADO:", "tudo certo" if failures == 0 else f"{failures} falha(s)")


asyncio.run(main())
