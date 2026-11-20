import asyncio
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from .config import (
    BCRYPT_ROUNDS,
    HASH_CONCURRENCY,
    JWT_ISSUER,
    JWT_PRIVATE_KEY_PATH,
    JWT_TTL_MINUTES,
)

# Limita quantos hashes rodam ao mesmo tempo nesta réplica (bcrypt gasta muita CPU)
_hash_slots = asyncio.Semaphore(HASH_CONCURRENCY)

with open(JWT_PRIVATE_KEY_PATH, "rb") as f:
    _PRIVATE_KEY = f.read()


async def hash_password(password: str) -> str:
    async with _hash_slots:
        hashed = await asyncio.to_thread(
            bcrypt.hashpw, password.encode(), bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
        )
    return hashed.decode()


async def verify_password(password: str, password_hash: str) -> bool:
    async with _hash_slots:
        return await asyncio.to_thread(
            bcrypt.checkpw, password.encode(), password_hash.encode()
        )


def create_token(user_id: int, username: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "iss": JWT_ISSUER,
        "sub": str(user_id),
        "username": username,
        "iat": now,
        "exp": now + timedelta(minutes=JWT_TTL_MINUTES),
    }
    return jwt.encode(payload, _PRIVATE_KEY, algorithm="RS256")
