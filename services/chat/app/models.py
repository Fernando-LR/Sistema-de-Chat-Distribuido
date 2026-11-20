import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(10))  # "direct" ou "group"
    name: Mapped[str | None] = mapped_column(String(50))
    # Só nas conversas 1:1: "menor_id:maior_id". O índice único impede duplicar o par.
    direct_key: Mapped[str | None] = mapped_column(String(40), unique=True)
    created_by: Mapped[int]
    # Último número de sequência usado nesta conversa (contador por conversa)
    last_seq: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Member(Base):
    __tablename__ = "members"

    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(primary_key=True, index=True)
    # Cópia do nome no momento da entrada (o Chat não tem a tabela de usuários)
    username: Mapped[str] = mapped_column(String(32))
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    seq: Mapped[int] = mapped_column(BigInteger)
    sender_id: Mapped[int]
    sender_username: Mapped[str] = mapped_column(String(32))
    body: Mapped[str] = mapped_column(Text)
    client_msg_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    __table_args__ = (
        # Ordem e histórico por conversa (também serve de índice para as consultas)
        UniqueConstraint("conversation_id", "seq", name="uq_message_conv_seq"),
        # Idempotência: o mesmo remetente não grava o mesmo client_msg_id duas vezes
        UniqueConstraint("sender_id", "client_msg_id", name="uq_message_sender_client"),
    )
