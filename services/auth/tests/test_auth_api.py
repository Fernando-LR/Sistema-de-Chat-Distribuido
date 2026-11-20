import pytest

from app.deps import decode_token


async def make_user(client, username, password="segredo123"):
    r = await client.post(
        "/auth/register", json={"username": username, "password": password}
    )
    assert r.status_code == 201
    r = await client.post(
        "/auth/login", json={"username": username, "password": password}
    )
    return r.json()["access_token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


async def test_registro_ok_nao_expoe_senha(client):
    r = await client.post(
        "/auth/register", json={"username": "alice", "password": "segredo123"}
    )
    assert r.status_code == 201
    assert set(r.json()) == {"id", "username"}


async def test_registro_duplicado_retorna_409(client):
    await make_user(client, "alice")
    r = await client.post(
        "/auth/register", json={"username": "alice", "password": "outra12345"}
    )
    assert r.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"username": "ab", "password": "segredo123"},
        {"username": "nome invalido!", "password": "segredo123"},
        {"username": "alice", "password": "123"},
    ],
)
async def test_registro_rejeita_entrada_invalida(client, body):
    r = await client.post("/auth/register", json=body)
    assert r.status_code == 422


async def test_login_ok_devolve_token_valido(client):
    token = await make_user(client, "alice")
    user = decode_token(token)
    assert user.username == "alice"


async def test_login_senha_errada_retorna_401(client):
    await make_user(client, "alice")
    r = await client.post(
        "/auth/login", json={"username": "alice", "password": "errada123"}
    )
    assert r.status_code == 401


async def test_login_usuario_inexistente_retorna_401(client):
    r = await client.post(
        "/auth/login", json={"username": "fantasma", "password": "segredo123"}
    )
    assert r.status_code == 401


async def test_busca_exige_token(client):
    r = await client.get("/auth/users", params={"q": "a"})
    assert r.status_code == 401


async def test_busca_com_token_invalido_retorna_401(client):
    r = await client.get(
        "/auth/users", params={"q": "a"}, headers=auth("token.invalido.aqui")
    )
    assert r.status_code == 401


async def test_busca_por_prefixo_sem_diferenciar_maiusculas_e_sem_o_proprio_usuario(client):
    token = await make_user(client, "alice")
    await make_user(client, "alicia")
    await make_user(client, "bob")
    r = await client.get("/auth/users", params={"q": "ALI"}, headers=auth(token))
    assert r.status_code == 200
    assert [u["username"] for u in r.json()] == ["alicia"]


async def test_busca_nao_trata_underscore_como_curinga(client):
    token = await make_user(client, "zed")
    await make_user(client, "a_b")
    await make_user(client, "axb")
    r = await client.get("/auth/users", params={"q": "a_"}, headers=auth(token))
    assert [u["username"] for u in r.json()] == ["a_b"]


async def test_resolve_lista_de_ids(client):
    token = await make_user(client, "alice")
    await make_user(client, "bob")
    r = await client.get("/auth/users", params={"ids": "1,2"}, headers=auth(token))
    assert {u["username"] for u in r.json()} == {"alice", "bob"}


async def test_busca_sem_parametros_retorna_422(client):
    token = await make_user(client, "alice")
    r = await client.get("/auth/users", headers=auth(token))
    assert r.status_code == 422
