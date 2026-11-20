from contextlib import asynccontextmanager

from fastapi import FastAPI

from .config import REPLICA
from .db import init_db
from .routes import router
from .ws import router as ws_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(title="Chat", lifespan=lifespan)
app.include_router(router)
app.include_router(ws_router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/whoami")
def whoami():
    return {"service": "chat", "replica": REPLICA}
