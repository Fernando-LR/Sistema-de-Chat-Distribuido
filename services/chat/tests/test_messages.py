"""Persistência, idempotência, ordem por seq e histórico (RF-08, RF-09, RF-12, RF-13)."""
import uuid


def new_group(client, auth):
    r = client.post(
        "/api/conversations/group", json={"name": "G", "member_ids": [2, 3]}, headers=auth(1)
    )
    return r.json()["id"]


def post(client, auth, user, conv, body, cid=None):
    return client.post(
        f"/api/conversations/{conv}/messages",
        json={"body": body, "client_msg_id": cid or str(uuid.uuid4())},
        headers=auth(user),
    )


def test_mensagem_e_gravada_com_seq_crescente(client, auth):
    g = new_group(client, auth)
    first = post(client, auth, 1, g, "um")
    second = post(client, auth, 2, g, "dois")
    assert first.status_code == 201 and second.status_code == 201
    assert (first.json()["seq"], second.json()["seq"]) == (1, 2)
    assert first.json()["sender_username"] == "alice"


def test_reenvio_com_mesmo_client_msg_id_nao_duplica(client, auth):
    g = new_group(client, auth)
    cid = str(uuid.uuid4())
    first = post(client, auth, 1, g, "oi", cid)
    again = post(client, auth, 1, g, "oi", cid)
    assert first.status_code == 201 and again.status_code == 200
    assert again.json()["seq"] == first.json()["seq"]
    history = client.get(f"/api/conversations/{g}/messages", headers=auth(1)).json()
    assert len(history) == 1


def test_mesmo_client_msg_id_de_remetentes_diferentes_e_permitido(client, auth):
    g = new_group(client, auth)
    cid = str(uuid.uuid4())
    assert post(client, auth, 1, g, "a", cid).status_code == 201
    assert post(client, auth, 2, g, "b", cid).status_code == 201


def test_client_msg_id_reutilizado_em_outra_conversa_retorna_409(client, auth):
    g1, g2 = new_group(client, auth), new_group(client, auth)
    cid = str(uuid.uuid4())
    assert post(client, auth, 1, g1, "a", cid).status_code == 201
    assert post(client, auth, 1, g2, "a", cid).status_code == 409


def test_seq_e_independente_por_conversa(client, auth):
    g1, g2 = new_group(client, auth), new_group(client, auth)
    post(client, auth, 1, g1, "a")
    post(client, auth, 1, g1, "b")
    assert post(client, auth, 1, g2, "c").json()["seq"] == 1


def test_nao_membro_nao_envia_nem_le(client, auth):
    g = new_group(client, auth)
    assert post(client, auth, 4, g, "intruso").status_code == 403
    assert client.get(f"/api/conversations/{g}/messages", headers=auth(4)).status_code == 403


def test_corpo_em_branco_e_uuid_invalido_sao_rejeitados(client, auth):
    g = new_group(client, auth)
    assert post(client, auth, 1, g, "   ").status_code == 422
    bad = client.post(
        f"/api/conversations/{g}/messages",
        json={"body": "oi", "client_msg_id": "nao-e-uuid"},
        headers=auth(1),
    )
    assert bad.status_code == 422


def test_historico_vem_em_ordem_crescente_e_pagina(client, auth):
    g = new_group(client, auth)
    for i in range(1, 6):
        post(client, auth, 1, g, f"m{i}")
    get = lambda qs: client.get(f"/api/conversations/{g}/messages{qs}", headers=auth(2)).json()
    assert [m["seq"] for m in get("")] == [1, 2, 3, 4, 5]
    assert [m["seq"] for m in get("?limit=2")] == [4, 5]  # as mais recentes
    assert [m["seq"] for m in get("?before_seq=4&limit=2")] == [2, 3]
    assert [m["seq"] for m in get("?after_seq=3")] == [4, 5]  # usado na reconexão


def test_after_seq_e_before_seq_juntos_sao_rejeitados(client, auth):
    g = new_group(client, auth)
    r = client.get(f"/api/conversations/{g}/messages?after_seq=1&before_seq=5", headers=auth(1))
    assert r.status_code == 422
