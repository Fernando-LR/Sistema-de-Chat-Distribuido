import socket
import os

# Ex.: postgresql+asyncpg://usuario:senha@postgres-chat:5432/chatdb
DATABASE_URL = os.environ["DATABASE_URL"]

# O Chat só tem a chave PÚBLICA: valida tokens, mas não consegue emitir
JWT_PUBLIC_KEY_PATH = os.getenv("JWT_PUBLIC_KEY_PATH", "/keys/jwt_public.pem")
JWT_ISSUER = "chat-auth"

# Chamada interna ao serviço de Auth (o DNS do Docker resolve "auth" para as réplicas)
AUTH_URL = os.getenv("AUTH_URL", "http://auth:8000")

# Identificador desta réplica (nome do contêiner), mostrado ao cliente
REPLICA = socket.gethostname()
