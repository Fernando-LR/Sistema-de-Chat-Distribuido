from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app import security
from app.config import JWT_ISSUER
from app.deps import decode_token


async def test_hash_nao_e_texto_puro_e_verifica():
    hashed = await security.hash_password("segredo123")
    assert hashed != "segredo123"
    assert hashed.startswith("$2b$")
    assert await security.verify_password("segredo123", hashed)
    assert not await security.verify_password("errada123", hashed)


async def test_mesma_senha_gera_hashes_diferentes():
    a = await security.hash_password("segredo123")
    b = await security.hash_password("segredo123")
    assert a != b


def _claims(**override):
    now = datetime.now(timezone.utc)
    base = {
        "iss": JWT_ISSUER,
        "sub": "7",
        "username": "alice",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    base.update(override)
    return base


def _sign(payload, key=None):
    return jwt.encode(payload, key or security._PRIVATE_KEY, algorithm="RS256")


def test_token_ida_e_volta():
    user = decode_token(security.create_token(7, "alice"))
    assert (user.id, user.username) == (7, "alice")


def test_token_expirado_e_rejeitado():
    token = _sign(_claims(exp=datetime.now(timezone.utc) - timedelta(minutes=1)))
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_token(token)


def test_token_assinado_com_outra_chave_e_rejeitado():
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = other.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    with pytest.raises(jwt.InvalidSignatureError):
        decode_token(_sign(_claims(), pem))


def test_emissor_errado_e_rejeitado():
    with pytest.raises(jwt.InvalidIssuerError):
        decode_token(_sign(_claims(iss="outro-emissor")))
