import asyncio
import logging
from collections import defaultdict

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from sqlalchemy import select

from .config import REPLICA
from .db import SessionLocal
from .deps import CurrentUser, decode_token
from .messages import ClientMsgIdReused, save_message
from .models import Member
from .schemas import MessageIn, MessageOut

log = logging.getLogger("chat.ws")
router = APIRouter()

AUTH_TIMEOUT = 5  # segundos para o cliente enviar o token após conectar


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
    """Entrega uma mensagem já gravada aos membros conectados nesta réplica.
    Na P3, este mesmo ponto passa a ser chamado pelo consumidor do Redis."""
    await manager.send_to_users(member_ids, {"type": "message", "message": message})


async def _error(ws: WebSocket, code: str, detail: str, client_msg_id=None) -> None:
    payload = {"type": "error", "code": code, "detail": detail}
    if client_msg_id is not None:
        payload["client_msg_id"] = str(client_msg_id)
    await ws.send_json(payload)


async def _handle_send(ws: WebSocket, user: CurrentUser, data: dict) -> None:
    try:
        conversation_id = int(data["conversation_id"])
        msg_in = MessageIn(body=data.get("body", ""), client_msg_id=data.get("client_msg_id"))
    except (KeyError, TypeError, ValueError, ValidationError):
        await _error(ws, "bad_request", "Campos inválidos", data.get("client_msg_id"))
        return

    async with SessionLocal() as session:
        member_ids = list(
            (
                await session.scalars(
                    select(Member.user_id).where(Member.conversation_id == conversation_id)
                )
            ).all()
        )
        if user.id not in member_ids:
            await _error(ws, "forbidden", "Você não participa desta conversa", msg_in.client_msg_id)
            return
        try:
            message, created = await save_message(
                session, conversation_id, user, msg_in.body, msg_in.client_msg_id
            )
        except ClientMsgIdReused:
            await _error(ws, "conflict", "client_msg_id já usado em outra conversa", msg_in.client_msg_id)
            return

    out = MessageOut.model_validate(message).model_dump(mode="json")
    await ws.send_json(
        {"type": "ack", "client_msg_id": str(msg_in.client_msg_id), "duplicate": not created, "message": out}
    )
    if created:
        await deliver_local(out, member_ids)


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()

    # A autenticação vai na primeira mensagem (o token não fica na URL nem nos logs)
    try:
        first = await asyncio.wait_for(ws.receive_json(), timeout=AUTH_TIMEOUT)
        if first.get("type") != "auth":
            raise ValueError("primeira mensagem deve ser auth")
        user = decode_token(first["token"])
    except (asyncio.TimeoutError, WebSocketDisconnect):
        return
    except (jwt.PyJWTError, KeyError, ValueError, TypeError, AttributeError):
        await ws.close(code=4401)
        return

    manager.add(user.id, ws)
    try:
        await ws.send_json(
            {"type": "ready", "user": {"id": user.id, "username": user.username}, "replica": REPLICA}
        )
        while True:
            try:
                data = await ws.receive_json()
            except ValueError:
                await _error(ws, "bad_request", "JSON inválido")
                continue
            kind = data.get("type") if isinstance(data, dict) else None
            if kind == "send":
                await _handle_send(ws, user, data)
            elif kind == "ping":
                await ws.send_json({"type": "pong"})
            else:
                await _error(ws, "bad_request", "Tipo de mensagem desconhecido")
    except WebSocketDisconnect:
        pass
    finally:
        manager.remove(user.id, ws)
