import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _not_blank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("não pode ficar em branco")
    return value


class DirectRequest(BaseModel):
    user_id: int


class GroupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    member_ids: list[int] = Field(min_length=1, max_length=49)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        return _not_blank(value)


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    client_msg_id: uuid.UUID

    @field_validator("body")
    @classmethod
    def _check_body(cls, value: str) -> str:
        return _not_blank(value)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    conversation_id: int
    seq: int
    sender_id: int
    sender_username: str
    body: str
    client_msg_id: uuid.UUID
    created_at: datetime


class MemberOut(BaseModel):
    user_id: int
    username: str


class ConversationOut(BaseModel):
    id: int
    type: str
    name: str | None
    title: str
    members: list[MemberOut]
    last_message: MessageOut | None = None
    created_at: datetime
