from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from .config import DATABASE_URL

engine = create_async_engine(
    DATABASE_URL, pool_size=10, max_overflow=10, pool_pre_ping=True
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_session():
    async with SessionLocal() as session:
        yield session


async def init_db():
    """Cria as tabelas. O lock impede que as duas réplicas criem ao mesmo tempo."""
    from . import models  # noqa: F401  (registra os modelos em Base.metadata)

    async with engine.begin() as conn:
        await conn.execute(text("SELECT pg_advisory_xact_lock(1001)"))
        await conn.run_sync(Base.metadata.create_all)
