"""Validação do JWT no Chat (RT-01: geração/validação de JWT)."""


def test_sem_token_retorna_401(client):
    r = client.get("/api/conversations")
    assert r.status_code == 401


def test_token_lixo_retorna_401(client):
    r = client.get("/api/conversations", headers={"Authorization": "Bearer lixo"})
    assert r.status_code == 401


def test_token_valido_e_aceito(client, auth):
    assert client.get("/api/conversations", headers=auth(1)).status_code == 200


def test_token_expirado_retorna_401(client, make_token):
    token = make_token(1, expires_in=-10)
    r = client.get("/api/conversations", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_token_assinado_por_outra_chave_retorna_401(client, make_token, other_key_pem):
    token = make_token(1, key=other_key_pem)
    r = client.get("/api/conversations", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_token_de_outro_emissor_retorna_401(client, make_token):
    token = make_token(1, issuer="outro-servico")
    r = client.get("/api/conversations", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
