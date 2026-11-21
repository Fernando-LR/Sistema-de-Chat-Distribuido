"""Funções comuns dos scripts de teste de WebSocket (smoke, entre réplicas e, depois, carga)."""
import asyncio
import json
import os
import uuid

import httpx
from websockets.asyncio.client import connect

BASE = os.getenv("BASE", "http://localhost:8080")
WS_URL = BASE.replace("http", "ws", 1) + "/ws"
PASSWORD = "segredo123"  # senha dos usuários de teste criados antes (não é segredo real)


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


async def send(ws, conv: int, body: str, cid: str | None = None) -> str:
    cid = cid or str(uuid.uuid4())
    await ws.send(json.dumps({"type": "send", "conversation_id": conv, "body": body, "client_msg_id": cid}))
    return cid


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
