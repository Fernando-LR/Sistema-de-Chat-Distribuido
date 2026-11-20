import os
import tempfile
from pathlib import Path

import pytest_asyncio
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# --- Ambiente de teste: definido ANTES de importar a aplicação ---
_tmp = Path(tempfile.mkdtemp())
_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
(_tmp / "private.pem").write_bytes(
    _key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
)
(_tmp / "public.pem").write_bytes(
    _key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
)
os.environ["JWT_PRIVATE_KEY_PATH"] = str(_tmp / "private.pem")
os.environ["JWT_PUBLIC_KEY_PATH"] = str(_tmp / "public.pem")
# URL fictícia: o engine só conecta quando usado, e os testes trocam a sessão por SQLite
os.environ["DATABASE_URL"] = "postgresql+asyncpg://teste:teste@localhost:5432/teste"
os.environ["BCRYPT_ROUNDS"] = "4"  # hash rápido nos testes


@pytest_asyncio.fixture
async def client():
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import StaticPool

    from app import models  # noqa: F401
    from app.db import Base, get_session
    from app.main import app

    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def override_session():
        async with maker() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
    await engine.dispose()
