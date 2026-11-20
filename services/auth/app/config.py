import os

# Ex.: postgresql+asyncpg://usuario:senha@postgres-auth:5432/authdb
DATABASE_URL = os.environ["DATABASE_URL"]

JWT_PRIVATE_KEY_PATH = os.getenv("JWT_PRIVATE_KEY_PATH", "/keys/jwt_private.pem")
JWT_TTL_MINUTES = int(os.getenv("JWT_TTL_MINUTES", "60"))
JWT_ISSUER = "chat-auth"

# Custo do bcrypt e quantos hashes podem rodar ao mesmo tempo em cada réplica
BCRYPT_ROUNDS = int(os.getenv("BCRYPT_ROUNDS", "12"))
HASH_CONCURRENCY = int(os.getenv("HASH_CONCURRENCY", "4"))
JWT_PUBLIC_KEY_PATH = os.getenv("JWT_PUBLIC_KEY_PATH", "/keys/jwt_public.pem")
