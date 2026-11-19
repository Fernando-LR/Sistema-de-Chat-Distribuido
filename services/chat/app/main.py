import socket

from fastapi import FastAPI

app = FastAPI(title="Chat")
REPLICA = socket.gethostname()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/whoami")
def whoami():
    return {"service": "chat", "replica": REPLICA}
