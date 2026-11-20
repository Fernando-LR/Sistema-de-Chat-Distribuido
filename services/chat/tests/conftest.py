"""Fixtures do Chat. Os testes rodam em SQLite em memória, sem Postgres, Redis ou Auth:
o Auth é substituído por um dicionário de usuários falsos e os tokens são assinados
com um par de chaves RSA temporário."""
import os
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIVATE_PEM = _KEY.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
)
_pub_path = Path(tempfile.mkdtemp()) / "jwt_public.pem"
_pub_path.write_bytes(
    _KEY.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
)

# Antes de importar o app: o módulo config lê estas variáveis ao ser importado
os.environ["DATABASE_URL"] = "postgresql+asyncpg://teste:teste@localhost/teste"  # não é usado
os.environ["JWT_PUBLIC_KEY_PATH"] = str(_pub_path)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import models  # noqa: E402,F401
from app import routes as routes_module  # noqa: E402
from app import ws as ws_module  # noqa: E402
from app.db import Base, get_session  # noqa: E402

USERS = {1: "alice", 2: "bob", 3: "carol", 4: "dave"}


def _token(user_id, *, expires_in=3600, key=None, issuer="chat-auth"):
    now = int(time.time())
    payload = {
        "iss": issuer,
        "sub": str(user_id),
        "username": USERS.get(user_id, "x"),
        "iat": now,
        "exp": now + expires_in,
    }
    return jwt.encode(payload, key or _PRIVATE_PEM, algorithm="RS256")


@pytest.fixture
def make_token():
    return _token


@pytest.fixture
def other_key_pem():
    """Uma chave RSA diferente da que o Chat conhece (para simular token adulterado)."""
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return other.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


@pytest.fixture
def auth():
    def _auth(user_id):
        return {"Authorization": f"Bearer {_token(user_id)}"}

    return _auth


@pytest.fixture
def client(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override_session():
        async with session_factory() as session:
            yield session

    async def fake_resolve_users(user_ids, token):
        return {i: USERS[i] for i in user_ids if i in USERS}

    @asynccontextmanager
    async def lifespan(_app):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield
        await engine.dispose()

    application = FastAPI(lifespan=lifespan)
    application.include_router(routes_module.router)
    application.include_router(ws_module.router)
    application.dependency_overrides[get_session] = override_session
    monkeypatch.setattr(routes_module, "resolve_users", fake_resolve_users)
    monkeypatch.setattr(ws_module, "SessionLocal", session_factory)

    with TestClient(application) as test_client:
        yield test_client
