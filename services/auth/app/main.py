import socket

from fastapi import FastAPI

app = FastAPI(title="Auth")
REPLICA = socket.gethostname()  # dentro do contêiner, é o ID da réplica


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/auth/whoami")
def whoami():
    return {"service": "auth", "replica": REPLICA}
