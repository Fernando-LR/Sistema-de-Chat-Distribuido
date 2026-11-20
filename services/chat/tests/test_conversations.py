"""Conversas 1:1 e grupos (RF-04, RF-05, RF-10, RF-13)."""


def direct(client, auth, me, other):
    return client.post("/api/conversations/direct", json={"user_id": other}, headers=auth(me))


def group(client, auth, me, name, members):
    return client.post(
        "/api/conversations/group", json={"name": name, "member_ids": members}, headers=auth(me)
    )


def test_conversa_1a1_e_unica_por_par(client, auth):
    first = direct(client, auth, 1, 2)
    assert first.status_code == 201
    again = direct(client, auth, 1, 2)
    reverse = direct(client, auth, 2, 1)
    assert again.status_code == 200 and reverse.status_code == 200
    assert again.json()["id"] == reverse.json()["id"] == first.json()["id"]


def test_titulo_da_conversa_1a1_e_o_nome_do_outro(client, auth):
    assert direct(client, auth, 1, 2).json()["title"] == "bob"
    assert direct(client, auth, 2, 1).json()["title"] == "alice"


def test_conversa_consigo_mesmo_e_rejeitada(client, auth):
    assert direct(client, auth, 1, 1).status_code == 422


def test_conversa_com_usuario_inexistente_retorna_404(client, auth):
    assert direct(client, auth, 1, 9999).status_code == 404


def test_grupo_inclui_o_criador_e_os_membros(client, auth):
    r = group(client, auth, 1, "Estudos", [2, 3])
    assert r.status_code == 201
    body = r.json()
    assert body["type"] == "group" and body["title"] == "Estudos"
    assert sorted(m["username"] for m in body["members"]) == ["alice", "bob", "carol"]


def test_grupo_com_membro_inexistente_retorna_404(client, auth):
    assert group(client, auth, 1, "X", [2, 9999]).status_code == 404


def test_grupo_so_com_o_proprio_criador_e_rejeitado(client, auth):
    assert group(client, auth, 1, "X", [1]).status_code == 422


def test_grupo_com_nome_em_branco_e_rejeitado(client, auth):
    assert group(client, auth, 1, "   ", [2]).status_code == 422


def test_so_membro_ve_a_conversa(client, auth):
    cid = direct(client, auth, 1, 2).json()["id"]
    assert client.get(f"/api/conversations/{cid}", headers=auth(2)).status_code == 200
    assert client.get(f"/api/conversations/{cid}", headers=auth(3)).status_code == 403
    assert client.get("/api/conversations/9999", headers=auth(1)).status_code == 404


def test_lista_so_tem_as_conversas_do_usuario(client, auth):
    direct(client, auth, 1, 2)
    group(client, auth, 3, "Outro", [4])
    titles = [c["title"] for c in client.get("/api/conversations", headers=auth(1)).json()]
    assert titles == ["bob"]


def test_lista_ordena_pela_atividade_mais_recente(client, auth):
    d = direct(client, auth, 1, 2).json()["id"]
    g = group(client, auth, 1, "Estudos", [2, 3]).json()["id"]
    msg = lambda conv, text, cid: client.post(
        f"/api/conversations/{conv}/messages",
        json={"body": text, "client_msg_id": cid},
        headers=auth(1),
    )
    msg(d, "primeira", "00000000-0000-4000-8000-000000000001")
    msg(g, "segunda", "00000000-0000-4000-8000-000000000002")
    items = client.get("/api/conversations", headers=auth(1)).json()
    assert [c["title"] for c in items] == ["Estudos", "bob"]
    assert items[0]["last_message"]["body"] == "segunda"
