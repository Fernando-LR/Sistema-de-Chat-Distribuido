"""P5.T1 — Testes de integração pela borda (HAProxy), contra o Compose em execução.

Pré-requisito: `docker compose up -d` com o sistema saudável (padrão: http://localhost:8080;
outra URL: BASE=http://host:porta). Cada execução cria usuários novos (prefixo "it" + 8 hex),
então pode ser repetida sem limpar o banco.

Grupos:
  Auth -> Chat: registro, login, token RS256 aceito/recusado pelo Chat, conversas, mensagens.
  Front -> Back: o front-end e todas as rotas chegam pela mesma origem; o balanceador alterna réplicas.
  Tempo real: mensagem entre réplicas diferentes pelo WebSocket.
"""
import asyncio
import os
import uuid

import httpx
import pytest

from wsutil import BASE, connect_on_other_replica, open_ws, recv, send

PASSWORD = "segredo123"  # senha dos usuários de teste (não é segredo real)


def new_name() -> str:
    return "it" + uuid.uuid4().hex[:8]


def bearer(login: dict) -> dict:
    return {"Authorization": f"Bearer {login['access_token']}"}


@pytest.fixture(scope="module")
def http():
    with httpx.Client(base_url=BASE, timeout=10) as client:
        try:
            client.get("/auth/whoami")
        except httpx.HTTPError as exc:
            pytest.exit(f"Sistema não responde em {BASE}: {exc}. Suba com `docker compose up -d`.", returncode=2)
        yield client


def make_user(http: httpx.Client) -> dict:
    name = new_name()
    r = http.post("/auth/register", json={"username": name, "password": PASSWORD})
    assert r.status_code == 201, r.text
    r = http.post("/auth/login", json={"username": name, "password": PASSWORD})
    assert r.status_code == 200, r.text
    data = r.json()
    data["username"] = name
    return data


@pytest.fixture(scope="module")
def alice(http):
    return make_user(http)


@pytest.fixture(scope="module")
def bob(http):
    return make_user(http)


@pytest.fixture(scope="module")
def carol(http):
    return make_user(http)


# ---------------------------------------------------------------- Auth

def test_registro_duplicado_e_login(http):
    name = new_name()
    assert http.post("/auth/register", json={"username": name, "password": PASSWORD}).status_code == 201
    assert http.post("/auth/register", json={"username": name, "password": PASSWORD}).status_code == 409
    assert http.post("/auth/login", json={"username": name, "password": "senha-errada"}).status_code == 401
    assert http.post("/auth/login", json={"username": "ninguem" + name, "password": PASSWORD}).status_code == 401
    ok = http.post("/auth/login", json={"username": name, "password": PASSWORD})
    assert ok.status_code == 200
    assert ok.json()["access_token"].count(".") == 2  # JWT: cabeçalho.corpo.assinatura


def test_busca_de_usuarios_exige_token_e_nao_expoe_hash(http, alice, bob):
    assert http.get("/auth/users", params={"q": bob["username"]}).status_code == 401
    r = http.get("/auth/users", params={"q": bob["username"]}, headers=bearer(alice))
    assert r.status_code == 200
    found = [u for u in r.json() if u["username"] == bob["username"]]
    assert len(found) == 1 and found[0]["id"] == bob["user_id"]
    assert not any("password" in k or "hash" in k for k in found[0])


# ---------------------------------------------------------------- Auth -> Chat

def test_chat_recusa_sem_token_e_com_token_invalido(http):
    assert http.get("/api/conversations").status_code == 401
    assert http.get("/api/conversations", headers={"Authorization": "Bearer lixo"}).status_code == 401
    forjado = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiIxIn0.assinatura-falsa"
    assert http.get("/api/conversations", headers={"Authorization": f"Bearer {forjado}"}).status_code == 401


def test_token_do_auth_e_aceito_pelo_chat(http, alice):
    r = http.get("/api/conversations", headers=bearer(alice))
    assert r.status_code == 200 and r.json() == []


def test_conversas_direta_e_grupo(http, alice, bob, carol):
    d1 = http.post("/api/conversations/direct", json={"user_id": bob["user_id"]}, headers=bearer(alice))
    assert d1.status_code == 201
    d2 = http.post("/api/conversations/direct", json={"user_id": bob["user_id"]}, headers=bearer(alice))
    assert d2.status_code == 200 and d2.json()["id"] == d1.json()["id"]  # 1:1 única por par
    d3 = http.post("/api/conversations/direct", json={"user_id": alice["user_id"]}, headers=bearer(bob))
    assert d3.json()["id"] == d1.json()["id"]  # o mesmo par, visto do outro lado

    g = http.post("/api/conversations/group", json={"name": "Grupo IT", "member_ids": [bob["user_id"], carol["user_id"]]}, headers=bearer(alice))
    assert g.status_code == 201
    assert {m["username"] for m in g.json()["members"]} == {alice["username"], bob["username"], carol["username"]}

    ids = {c["id"] for c in http.get("/api/conversations", headers=bearer(alice)).json()}
    assert {d1.json()["id"], g.json()["id"]} <= ids
    assert http.post("/api/conversations/direct", json={"user_id": alice["user_id"]}, headers=bearer(alice)).status_code == 422
    assert http.post("/api/conversations/group", json={"name": "x", "member_ids": [999999999]}, headers=bearer(alice)).status_code == 404


def test_mensagens_idempotencia_historico_e_autorizacao(http, alice, bob, carol):
    conv = http.post("/api/conversations/direct", json={"user_id": bob["user_id"]}, headers=bearer(alice)).json()["id"]
    cid = str(uuid.uuid4())
    m1 = http.post(f"/api/conversations/{conv}/messages", json={"body": "olá", "client_msg_id": cid}, headers=bearer(alice))
    assert m1.status_code == 201
    again = http.post(f"/api/conversations/{conv}/messages", json={"body": "olá", "client_msg_id": cid}, headers=bearer(alice))
    assert again.status_code == 200 and again.json()["id"] == m1.json()["id"]  # reenvio não duplica
    m2 = http.post(f"/api/conversations/{conv}/messages", json={"body": "tudo bem?", "client_msg_id": str(uuid.uuid4())}, headers=bearer(bob))
    assert m2.json()["seq"] == m1.json()["seq"] + 1

    hist = http.get(f"/api/conversations/{conv}/messages", headers=bearer(bob)).json()
    assert [m["body"] for m in hist] == ["olá", "tudo bem?"]
    assert [m["sender_username"] for m in hist] == [alice["username"], bob["username"]]
    after = http.get(f"/api/conversations/{conv}/messages", params={"after_seq": m1.json()["seq"]}, headers=bearer(alice)).json()
    assert [m["body"] for m in after] == ["tudo bem?"]

    # quem não é membro não lê nem escreve
    assert http.get(f"/api/conversations/{conv}/messages", headers=bearer(carol)).status_code == 403
    assert http.post(f"/api/conversations/{conv}/messages", json={"body": "x", "client_msg_id": str(uuid.uuid4())}, headers=bearer(carol)).status_code == 403
    # corpo em branco é recusado
    assert http.post(f"/api/conversations/{conv}/messages", json={"body": "   ", "client_msg_id": str(uuid.uuid4())}, headers=bearer(alice)).status_code == 422


# ---------------------------------------------------------------- Front -> Back

def test_front_end_servido_pela_mesma_origem(http):
    page = http.get("/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert "Chat Distribuído" in page.text
    for path, kind in [("/app.js", "javascript"), ("/socket.js", "javascript"), ("/style.css", "css"), ("/vendor/alpine.min.js", "javascript")]:
        r = http.get(path)
        assert r.status_code == 200 and kind in r.headers["content-type"], path


def test_rotas_pela_borda(http):
    assert http.get("/auth/whoami").json()["service"] == "auth"
    assert http.get("/api/whoami").json()["service"] == "chat"


@pytest.mark.parametrize("path,service", [("/auth/whoami", "auth"), ("/api/whoami", "chat")])
def test_balanceador_alterna_replicas(http, path, service):
    replicas = {http.get(path).json()["replica"] for _ in range(30)}
    if len(replicas) < 2:
        pytest.skip(f"só uma réplica de {service} respondeu; suba pelo menos 2 para este teste")
    assert len(replicas) >= 2


# ---------------------------------------------------------------- Tempo real

def test_websocket_recusa_token_invalido():
    async def run():
        from websockets.asyncio.client import connect
        from websockets.exceptions import ConnectionClosed
        import json
        from wsutil import WS_URL
        ws = await connect(WS_URL)
        await ws.send(json.dumps({"type": "auth", "token": "lixo"}))
        try:
            await asyncio.wait_for(ws.recv(), 3)
        except ConnectionClosed as exc:
            return exc.rcvd.code
        return None
    assert asyncio.run(run()) == 4401


def test_mensagem_chega_entre_replicas_diferentes(http, alice, bob):
    conv = http.post("/api/conversations/direct", json={"user_id": bob["user_id"]}, headers=bearer(alice)).json()["id"]

    async def run():
        wa, ra = await open_ws(alice["access_token"])
        wb, rb = await connect_on_other_replica(bob["access_token"], avoid=ra["replica"])
        try:
            if wb is None:
                return None
            cid = await send(wa, conv, "pela borda, entre réplicas")
            ack = await recv(wa)
            got = await recv(wb)
            while got["type"] != "message":
                got = await recv(wb)
            return ra["replica"], rb["replica"], cid, ack, got
        finally:
            await wa.close()
            if wb is not None:
                await wb.close()

    result = asyncio.run(run())
    if result is None:
        pytest.skip("o balanceador não colocou o segundo usuário em outra réplica (há só uma réplica do Chat?)")
    ra_name, rb_name, cid, ack, got = result
    assert ra_name != rb_name
    assert ack["type"] == "ack" and ack["client_msg_id"] == cid
    assert got["message"]["body"] == "pela borda, entre réplicas" and got["message"]["client_msg_id"] == cid
    # a mensagem entregue ao vivo também está no histórico (persistida)
    hist = http.get(f"/api/conversations/{conv}/messages", headers=bearer(bob)).json()
    assert any(m["client_msg_id"] == cid for m in hist)
