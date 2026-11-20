import socket
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .db import init_db
from .routes import router

REPLICA = socket.gethostname()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(title="Chat", lifespan=lifespan)
app.include_router(router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/whoami")
def whoami():
    return {"service": "chat", "replica": REPLICA}
