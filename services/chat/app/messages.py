import uuid

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .deps import CurrentUser
from .models import Conversation, Message

_conversations = Conversation.__table__


class ClientMsgIdReused(Exception):
    """O mesmo client_msg_id já foi usado pelo remetente em outra conversa."""


async def _find_existing(
    session: AsyncSession, sender_id: int, client_msg_id: uuid.UUID, conversation_id: int
) -> Message | None:
    existing = await session.scalar(
        select(Message).where(
            Message.sender_id == sender_id, Message.client_msg_id == client_msg_id
        )
    )
    if existing is not None and existing.conversation_id != conversation_id:
        raise ClientMsgIdReused()
    return existing


async def save_message(
    session: AsyncSession,
    conversation_id: int,
    sender: CurrentUser,
    body: str,
    client_msg_id: uuid.UUID,
) -> tuple[Message, bool]:
    """Grava a mensagem de forma idempotente. Devolve (mensagem, foi_criada_agora)."""
    existing = await _find_existing(session, sender.id, client_msg_id, conversation_id)
    if existing is not None:
        return existing, False

    # Incrementa o contador da conversa. A linha fica travada até o commit, então
    # dois envios simultâneos na mesma conversa recebem seq diferentes e em ordem.
    seq = await session.scalar(
        update(_conversations)
        .where(_conversations.c.id == conversation_id)
        .values(last_seq=_conversations.c.last_seq + 1)
        .returning(_conversations.c.last_seq)
    )
    message = Message(
        conversation_id=conversation_id,
        seq=seq,
        sender_id=sender.id,
        sender_username=sender.username,
        body=body,
        client_msg_id=client_msg_id,
    )
    session.add(message)
    try:
        await session.commit()
    except IntegrityError:
        # Corrida: outra requisição gravou o mesmo client_msg_id um instante antes
        await session.rollback()
        existing = await _find_existing(session, sender.id, client_msg_id, conversation_id)
        if existing is not None:
            return existing, False
        raise
    return message, True
