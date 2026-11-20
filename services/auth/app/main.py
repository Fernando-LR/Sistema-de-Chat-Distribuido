import socket
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .config import JWT_TTL_MINUTES
from .db import get_session, init_db
from .models import User
from .schemas import Credentials, TokenResponse, UserOut
from .security import create_token, hash_password, verify_password

REPLICA = socket.gethostname()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(title="Auth", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/auth/whoami")
def whoami():
    return {"service": "auth", "replica": REPLICA}


@app.post("/auth/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(data: Credentials, session: AsyncSession = Depends(get_session)):
    user = User(
        username=data.username, password_hash=await hash_password(data.password)
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Nome de usuário já existe")
    return user


@app.post("/auth/login", response_model=TokenResponse)
async def login(data: Credentials, session: AsyncSession = Depends(get_session)):
    result = await session.execute(select(User).where(User.username == data.username))
    user = result.scalar_one_or_none()
    if user is None or not await verify_password(data.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuário ou senha inválidos")
    return TokenResponse(
        access_token=create_token(user.id, user.username),
        expires_in=JWT_TTL_MINUTES * 60,
        user_id=user.id,
        username=user.username,
    )
