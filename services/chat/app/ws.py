import asyncio
import logging

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from sqlalchemy import select

from .config import REPLICA
from .db import SessionLocal
from .deps import CurrentUser, decode_token
from .events import publish_message
from .hub import manager
from .messages import ClientMsgIdReused, save_message
from .models import Member, Message
from .schemas import MessageIn, MessageOut

log = logging.getLogger("chat.ws")
router = APIRouter()

AUTH_TIMEOUT = 5  # segundos para o cliente enviar o token após conectar
SYNC_PER_CONV = 200  # máximo de mensagens devolvidas por conversa em cada sync
SYNC_MAX_CONVS = 100  # máximo de conversas por pedido de sync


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
        await publish_message(out, member_ids)


async def _handle_sync(ws: WebSocket, user: CurrentUser, data: dict) -> None:
    """Replay na reconexão (RF-11): o cliente informa o último seq que viu em cada
    conversa e recebe do PostgreSQL tudo o que veio depois."""
    cursors = data.get("cursors")
    try:
        if not isinstance(cursors, dict) or len(cursors) > SYNC_MAX_CONVS:
            raise ValueError
        wanted = {int(k): int(v) for k, v in cursors.items()}
        if any(v < 0 for v in wanted.values()):
            raise ValueError
    except (TypeError, ValueError):
        await _error(ws, "bad_request", "cursors inválido")
        return

    messages: list[dict] = []
    truncated: list[int] = []
    if wanted:
        async with SessionLocal() as session:
            allowed = set(
                (
                    await session.scalars(
                        select(Member.conversation_id).where(
                            Member.user_id == user.id, Member.conversation_id.in_(list(wanted))
                        )
                    )
                ).all()
            )  # conversas de que o usuário não participa são ignoradas
            for conv_id in sorted(allowed):
                rows = (
                    await session.scalars(
                        select(Message)
                        .where(Message.conversation_id == conv_id, Message.seq > wanted[conv_id])
                        .order_by(Message.seq.asc())
                        .limit(SYNC_PER_CONV + 1)
                    )
                ).all()
                if len(rows) > SYNC_PER_CONV:
                    truncated.append(conv_id)
                    rows = rows[:SYNC_PER_CONV]
                messages.extend(MessageOut.model_validate(m).model_dump(mode="json") for m in rows)
    await ws.send_json({"type": "sync", "messages": messages, "truncated": truncated})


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
            elif kind == "sync":
                await _handle_sync(ws, user, data)
            elif kind == "ping":
                await ws.send_json({"type": "pong"})
            else:
                await _error(ws, "bad_request", "Tipo de mensagem desconhecido")
    except WebSocketDisconnect:
        pass
    finally:
        manager.remove(user.id, ws)
