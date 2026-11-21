"""WebSocket: autenticação, envio idempotente e entrega local (RF-06, RF-07, RF-12, RF-13)."""
import uuid
from contextlib import ExitStack, contextmanager

import pytest
from starlette.websockets import WebSocketDisconnect

from app import ws as ws_module


@contextmanager
def connected(client, make_token, user_id):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "auth", "token": make_token(user_id)})
        assert ws.receive_json()["type"] == "ready"
        yield ws


def new_group(client, auth):
    r = client.post(
        "/api/conversations/group", json={"name": "G", "member_ids": [2, 3]}, headers=auth(1)
    )
    return r.json()["id"]


def send(ws, conv, body, cid=None):
    cid = cid or str(uuid.uuid4())
    ws.send_json({"type": "send", "conversation_id": conv, "body": body, "client_msg_id": cid})
    return cid


def expect_close(ws, code):
    with pytest.raises(WebSocketDisconnect) as info:
        ws.receive_json()
    assert info.value.code == code


def test_token_invalido_fecha_com_4401(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "auth", "token": "lixo"})
        expect_close(ws, 4401)


def test_token_expirado_fecha_com_4401(client, make_token):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "auth", "token": make_token(1, expires_in=-10)})
        expect_close(ws, 4401)


def test_primeira_mensagem_precisa_ser_auth(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "ping"})
        expect_close(ws, 4401)


def test_ready_informa_usuario_e_replica(client, make_token):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "auth", "token": make_token(1)})
        ready = ws.receive_json()
    assert ready["type"] == "ready"
    assert ready["user"] == {"id": 1, "username": "alice"}
    assert ready["replica"]


def test_ping_devolve_pong(client, make_token):
    with connected(client, make_token, 1) as ws:
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_envio_devolve_ack_e_entrega_aos_membros_conectados(client, auth, make_token):
    g = new_group(client, auth)
    with ExitStack() as stack:
        alice = stack.enter_context(connected(client, make_token, 1))
        bob = stack.enter_context(connected(client, make_token, 2))
        carol = stack.enter_context(connected(client, make_token, 3))
        dave = stack.enter_context(connected(client, make_token, 4))  # não é membro

        cid = send(bob, g, "olá")
        ack = bob.receive_json()
        assert ack["type"] == "ack" and ack["duplicate"] is False
        assert ack["client_msg_id"] == cid and ack["message"]["seq"] == 1

        for ws in (alice, bob, carol):
            event = ws.receive_json()
            assert event["type"] == "message"
            assert event["message"]["body"] == "olá"
            assert event["message"]["sender_username"] == "bob"

        dave.send_json({"type": "ping"})  # a próxima coisa que dave recebe é o pong
        assert dave.receive_json() == {"type": "pong"}

    history = client.get(f"/api/conversations/{g}/messages", headers=auth(1)).json()
    assert [m["body"] for m in history] == ["olá"]


def test_reenvio_e_idempotente(client, auth, make_token):
    g = new_group(client, auth)
    with connected(client, make_token, 1) as ws:
        cid = send(ws, g, "uma vez")
        first = ws.receive_json()
        ws.receive_json()  # o evento message do próprio remetente
        send(ws, g, "uma vez", cid)
        again = ws.receive_json()
    assert again["type"] == "ack" and again["duplicate"] is True
    assert again["message"]["seq"] == first["message"]["seq"]
    history = client.get(f"/api/conversations/{g}/messages", headers=auth(1)).json()
    assert len(history) == 1


def test_mesmo_usuario_com_duas_conexoes_recebe_nas_duas(client, auth, make_token):
    g = new_group(client, auth)
    with connected(client, make_token, 1) as a1, connected(client, make_token, 1) as a2:
        send(a1, g, "oi")
        assert a1.receive_json()["type"] == "ack"
        assert a1.receive_json()["type"] == "message"
        assert a2.receive_json()["type"] == "message"


def test_nao_membro_recebe_forbidden_e_nada_e_gravado(client, auth, make_token):
    g = new_group(client, auth)
    with connected(client, make_token, 4) as ws:
        cid = send(ws, g, "intruso")
        err = ws.receive_json()
        assert err["type"] == "error" and err["code"] == "forbidden"
        assert err["client_msg_id"] == cid
        send(ws, 999999, "oi")
        assert ws.receive_json()["code"] == "forbidden"
    assert client.get(f"/api/conversations/{g}/messages", headers=auth(1)).json() == []


def test_entradas_invalidas_retornam_bad_request(client, auth, make_token):
    g = new_group(client, auth)
    with connected(client, make_token, 1) as ws:
        send(ws, g, "   ")
        assert ws.receive_json()["code"] == "bad_request"
        ws.send_json({"type": "send", "conversation_id": g, "body": "sem id"})
        assert ws.receive_json()["code"] == "bad_request"
        ws.send_text("{isto não é json")
        assert ws.receive_json()["code"] == "bad_request"
        ws.send_json({"type": "desconhecido"})
        assert ws.receive_json()["code"] == "bad_request"
        ws.send_json({"type": "ping"})  # a conexão continua utilizável
        assert ws.receive_json() == {"type": "pong"}


def test_client_msg_id_em_outra_conversa_retorna_conflict(client, auth, make_token):
    g1, g2 = new_group(client, auth), new_group(client, auth)
    with connected(client, make_token, 1) as ws:
        cid = send(ws, g1, "a")
        ws.receive_json(), ws.receive_json()
        send(ws, g2, "a", cid)
        assert ws.receive_json()["code"] == "conflict"


def test_rajada_chega_em_ordem_e_sem_lacunas(client, auth, make_token):
    g = new_group(client, auth)
    with connected(client, make_token, 1) as alice, connected(client, make_token, 2) as bob:
        for i in range(10):
            send(alice, g, f"m{i}")
        seqs = []
        while len(seqs) < 10:
            event = bob.receive_json()
            assert event["type"] == "message"
            seqs.append(event["message"]["seq"])
    assert seqs == list(range(1, 11))


def test_conexoes_sao_removidas_ao_desconectar(client, make_token):
    with connected(client, make_token, 1):
        assert ws_module.manager.total == 1
    assert ws_module.manager.total == 0


# --- Replay na reconexão (sync) ---------------------------------------------------


def post_rest(client, auth, user, conv, body):
    r = client.post(
        f"/api/conversations/{conv}/messages",
        json={"body": body, "client_msg_id": str(uuid.uuid4())},
        headers=auth(user),
    )
    assert r.status_code == 201
    return r.json()


def test_sync_devolve_o_que_veio_depois_do_cursor_em_ordem(client, auth, make_token):
    g1, g2 = new_group(client, auth), new_group(client, auth)
    for i in range(1, 5):
        post_rest(client, auth, 1, g1, f"g1-{i}")
    for i in range(1, 3):
        post_rest(client, auth, 1, g2, f"g2-{i}")
    with connected(client, make_token, 2) as ws:
        ws.send_json({"type": "sync", "cursors": {str(g1): 2, str(g2): 2}})
        reply = ws.receive_json()
    assert reply["type"] == "sync" and reply["truncated"] == []
    assert [(m["conversation_id"], m["seq"]) for m in reply["messages"]] == [(g1, 3), (g1, 4)]
    assert [m["body"] for m in reply["messages"]] == ["g1-3", "g1-4"]


def test_sync_com_cursor_zero_devolve_tudo(client, auth, make_token):
    g = new_group(client, auth)
    for i in range(3):
        post_rest(client, auth, 1, g, f"m{i}")
    with connected(client, make_token, 3) as ws:
        ws.send_json({"type": "sync", "cursors": {str(g): 0}})
        assert [m["seq"] for m in ws.receive_json()["messages"]] == [1, 2, 3]


def test_sync_ignora_conversas_de_que_o_usuario_nao_participa(client, auth, make_token):
    g = new_group(client, auth)  # membros: 1, 2, 3
    post_rest(client, auth, 1, g, "segredo do grupo")
    with connected(client, make_token, 4) as ws:  # dave não participa
        ws.send_json({"type": "sync", "cursors": {str(g): 0}})
        reply = ws.receive_json()
    assert reply == {"type": "sync", "messages": [], "truncated": []}


def test_sync_sem_novidades_devolve_vazio(client, auth, make_token):
    g = new_group(client, auth)
    post_rest(client, auth, 1, g, "única")
    with connected(client, make_token, 2) as ws:
        ws.send_json({"type": "sync", "cursors": {str(g): 1}})
        assert ws.receive_json()["messages"] == []
        ws.send_json({"type": "sync", "cursors": {}})
        assert ws.receive_json()["messages"] == []


def test_sync_limita_por_conversa_e_avisa_truncated(client, auth, make_token, monkeypatch):
    monkeypatch.setattr(ws_module, "SYNC_PER_CONV", 3)
    g = new_group(client, auth)
    for i in range(5):
        post_rest(client, auth, 1, g, f"m{i}")
    with connected(client, make_token, 2) as ws:
        ws.send_json({"type": "sync", "cursors": {str(g): 0}})
        first = ws.receive_json()
        assert [m["seq"] for m in first["messages"]] == [1, 2, 3]
        assert first["truncated"] == [g]
        ws.send_json({"type": "sync", "cursors": {str(g): 3}})  # o cliente pede o resto
        second = ws.receive_json()
        assert [m["seq"] for m in second["messages"]] == [4, 5]
        assert second["truncated"] == []


def test_sync_com_cursors_invalidos_retorna_bad_request(client, make_token):
    with connected(client, make_token, 1) as ws:
        for bad in ({"type": "sync"}, {"type": "sync", "cursors": [1, 2]},
                    {"type": "sync", "cursors": {"abc": 1}}, {"type": "sync", "cursors": {"1": -5}}):
            ws.send_json(bad)
            assert ws.receive_json()["code"] == "bad_request"
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}
