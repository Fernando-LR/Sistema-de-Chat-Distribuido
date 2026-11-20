from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import JWT_ISSUER, JWT_PUBLIC_KEY_PATH

with open(JWT_PUBLIC_KEY_PATH, "rb") as f:
    _PUBLIC_KEY = f.read()

_bearer = HTTPBearer(auto_error=False)


@dataclass
class CurrentUser:
    id: int
    username: str
    token: str  # guardado para repassar ao Auth nas chamadas internas


def decode_token(token: str) -> CurrentUser:
    """Valida assinatura (RS256), emissor e expiração. Lança jwt.PyJWTError se inválido."""
    payload = jwt.decode(
        token,
        _PUBLIC_KEY,
        algorithms=["RS256"],
        issuer=JWT_ISSUER,
        options={"require": ["exp", "sub", "iss"]},
    )
    return CurrentUser(id=int(payload["sub"]), username=payload["username"], token=token)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> CurrentUser:
    headers = {"WWW-Authenticate": "Bearer"}
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token ausente", headers=headers)
    try:
        return decode_token(credentials.credentials)
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Token inválido ou expirado", headers=headers
        )
