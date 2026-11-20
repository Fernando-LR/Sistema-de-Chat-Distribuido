import httpx
from fastapi import HTTPException

from .config import AUTH_URL


async def resolve_users(user_ids: list[int], token: str) -> dict[int, str]:
    """Pergunta ao Auth quais ids existem e devolve {id: username}."""
    if not user_ids:
        return {}
    ids = ",".join(str(i) for i in sorted(set(user_ids)))
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(
                f"{AUTH_URL}/auth/users",
                params={"ids": ids},
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError:
        raise HTTPException(502, "Serviço de autenticação indisponível")
    if r.status_code != 200:
        raise HTTPException(502, "Falha ao consultar o serviço de autenticação")
    return {u["id"]: u["username"] for u in r.json()}
