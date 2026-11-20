import socket
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .config import JWT_TTL_MINUTES
from .db import get_session, init_db
from .deps import CurrentUser, get_current_user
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


@app.get("/auth/users", response_model=list[UserOut])
async def search_users(
    q: str | None = Query(default=None, min_length=1, max_length=32),
    ids: str | None = Query(default=None, max_length=500),
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Busca por prefixo do nome (q) ou resolve uma lista de ids (ids=1,2,3)."""
    if q is None and ids is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Informe q ou ids")

    stmt = select(User).order_by(User.username).limit(50)
    if ids is not None:
        try:
            id_list = [int(x) for x in ids.split(",") if x.strip()]
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "ids inválidos")
        stmt = stmt.where(User.id.in_(id_list[:50]))
    else:
        # autoescape: "_" e "%" são tratados como letras comuns, não como curingas do LIKE
        stmt = stmt.where(
            User.username.istartswith(q, autoescape=True), User.id != current.id
        )

    result = await session.execute(stmt)
    return result.scalars().all()
