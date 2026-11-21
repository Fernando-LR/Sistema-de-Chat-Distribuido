import logging
from collections import defaultdict

from fastapi import WebSocket

log = logging.getLogger("chat.hub")


class ConnectionManager:
    """Conexões WebSocket abertas NESTA réplica, indexadas por usuário."""

    def __init__(self) -> None:
        self._by_user: dict[int, set[WebSocket]] = defaultdict(set)

    def add(self, user_id: int, ws: WebSocket) -> None:
        self._by_user[user_id].add(ws)

    def remove(self, user_id: int, ws: WebSocket) -> None:
        sockets = self._by_user.get(user_id)
        if sockets is not None:
            sockets.discard(ws)
            if not sockets:
                del self._by_user[user_id]

    @property
    def total(self) -> int:
        return sum(len(s) for s in self._by_user.values())

    async def send_to_users(self, user_ids: list[int], payload: dict) -> None:
        """Entrega o evento às conexões locais dos usuários indicados."""
        for uid in user_ids:
            for ws in list(self._by_user.get(uid, ())):
                try:
                    await ws.send_json(payload)
                except Exception:  # conexão morta: o handler dela faz a limpeza
                    log.debug("falha ao enviar para user=%s", uid)


manager = ConnectionManager()


async def deliver_local(message: dict, member_ids: list[int]) -> None:
    """Entrega uma mensagem já gravada aos membros conectados nesta réplica."""
    await manager.send_to_users(member_ids, {"type": "message", "message": message})
