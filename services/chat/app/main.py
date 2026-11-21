import asyncio
import contextlib
from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from fastapi import FastAPI

from . import events
from .config import REDIS_URL, REPLICA
from .db import init_db
from .routes import router
from .ws import router as ws_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    # Duas conexões: o consumidor fica bloqueado até 5 s em cada XREAD, então o timeout
    # de socket dele precisa ser maior que isso; o publicador falha rápido (3 s).
    publisher = aioredis.from_url(REDIS_URL, decode_responses=True, socket_timeout=3)
    subscriber = aioredis.from_url(REDIS_URL, decode_responses=True, socket_timeout=15)
    events.set_client(publisher)
    consumer = asyncio.create_task(events.consume(subscriber))
    try:
        yield
    finally:
        consumer.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await consumer
        events.set_client(None)
        await publisher.aclose()
        await subscriber.aclose()


app = FastAPI(title="Chat", lifespan=lifespan)
app.include_router(router)
app.include_router(ws_router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/whoami")
def whoami():
    return {"service": "chat", "replica": REPLICA}
