from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .auth_client import resolve_users
from .db import get_session
from .deps import CurrentUser, get_current_user
from .events import publish_message
from .messages import ClientMsgIdReused, save_message
from .models import Conversation, Member, Message
from .schemas import (
    ConversationOut,
    DirectRequest,
    GroupRequest,
    MemberOut,
    MessageIn,
    MessageOut,
)

router = APIRouter(prefix="/api")


def _title(conv: Conversation, members: list[Member], me_id: int) -> str:
    if conv.type == "group":
        return conv.name or "Grupo"
    others = [m.username for m in members if m.user_id != me_id]
    return others[0] if others else "Conversa"


def _out(
    conv: Conversation, members: list[Member], me_id: int, last: Message | None = None
) -> ConversationOut:
    return ConversationOut(
        id=conv.id,
        type=conv.type,
        name=conv.name,
        title=_title(conv, members, me_id),
        members=[MemberOut(user_id=m.user_id, username=m.username) for m in members],
        last_message=MessageOut.model_validate(last) if last else None,
        created_at=conv.created_at,
    )


async def _members(session: AsyncSession, conversation_id: int) -> list[Member]:
    result = await session.execute(
        select(Member)
        .where(Member.conversation_id == conversation_id)
        .order_by(Member.username)
    )
    return list(result.scalars().all())


async def _require_member(
    session: AsyncSession, conversation_id: int, user_id: int
) -> Conversation:
    conv = await session.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(404, "Conversa não encontrada")
    is_member = await session.scalar(
        select(Member.user_id).where(
            Member.conversation_id == conversation_id, Member.user_id == user_id
        )
    )
    if is_member is None:
        raise HTTPException(403, "Você não participa desta conversa")
    return conv


@router.post("/conversations/direct", response_model=ConversationOut)
async def create_direct(
    data: DirectRequest,
    response: Response,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    if data.user_id == user.id:
        raise HTTPException(422, "Não é possível criar uma conversa consigo mesmo")
    key = f"{min(user.id, data.user_id)}:{max(user.id, data.user_id)}"

    conv = await session.scalar(select(Conversation).where(Conversation.direct_key == key))
    if conv is not None:
        response.status_code = 200
    else:
        names = await resolve_users([user.id, data.user_id], user.token)
        if data.user_id not in names:
            raise HTTPException(404, "Usuário não encontrado")
        conv = Conversation(type="direct", direct_key=key, created_by=user.id)
        session.add(conv)
        await session.flush()
        session.add_all(
            [
                Member(conversation_id=conv.id, user_id=user.id, username=user.username),
                Member(
                    conversation_id=conv.id,
                    user_id=data.user_id,
                    username=names[data.user_id],
                ),
            ]
        )
        try:
            await session.commit()
            response.status_code = 201
        except IntegrityError:
            # Corrida: o outro usuário criou a mesma conversa ao mesmo tempo
            await session.rollback()
            conv = await session.scalar(
                select(Conversation).where(Conversation.direct_key == key)
            )
            if conv is None:
                raise
            response.status_code = 200

    return _out(conv, await _members(session, conv.id), user.id)


@router.post("/conversations/group", response_model=ConversationOut, status_code=201)
async def create_group(
    data: GroupRequest,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    ids = sorted(set(data.member_ids) - {user.id})
    if not ids:
        raise HTTPException(422, "Inclua ao menos um participante além de você")
    names = await resolve_users(ids, user.token)
    missing = [i for i in ids if i not in names]
    if missing:
        raise HTTPException(404, f"Usuários não encontrados: {missing}")

    conv = Conversation(type="group", name=data.name, created_by=user.id)
    session.add(conv)
    await session.flush()
    members = [Member(conversation_id=conv.id, user_id=user.id, username=user.username)]
    members += [
        Member(conversation_id=conv.id, user_id=i, username=names[i]) for i in ids
    ]
    session.add_all(members)
    await session.commit()
    members.sort(key=lambda m: m.username)
    return _out(conv, members, user.id)


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Conversas do usuário, da atividade mais recente para a mais antiga."""
    stmt = (
        select(Conversation, Message)
        .select_from(Conversation)
        .join(Member, Member.conversation_id == Conversation.id)
        .outerjoin(
            Message,
            and_(
                Message.conversation_id == Conversation.id,
                Message.seq == Conversation.last_seq,
            ),
        )
        .where(Member.user_id == user.id)
        .order_by(func.coalesce(Message.created_at, Conversation.created_at).desc())
    )
    rows = (await session.execute(stmt)).all()

    members_by_conv: dict[int, list[Member]] = defaultdict(list)
    ids = [conv.id for conv, _ in rows]
    if ids:
        result = await session.execute(
            select(Member).where(Member.conversation_id.in_(ids)).order_by(Member.username)
        )
        for member in result.scalars():
            members_by_conv[member.conversation_id].append(member)

    return [_out(conv, members_by_conv[conv.id], user.id, last) for conv, last in rows]


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
async def get_conversation(
    conversation_id: int,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    conv = await _require_member(session, conversation_id, user.id)
    return _out(conv, await _members(session, conv.id), user.id)


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
async def history(
    conversation_id: int,
    after_seq: int | None = Query(default=None, ge=0),
    before_seq: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Sem parâmetros: as últimas mensagens. before_seq: página anterior.
    after_seq: tudo o que veio depois (usado na reconexão). Sempre em ordem crescente."""
    if after_seq is not None and before_seq is not None:
        raise HTTPException(422, "Use after_seq ou before_seq, não os dois")
    await _require_member(session, conversation_id, user.id)

    stmt = select(Message).where(Message.conversation_id == conversation_id)
    if after_seq is not None:
        stmt = stmt.where(Message.seq > after_seq).order_by(Message.seq.asc()).limit(limit)
        return (await session.scalars(stmt)).all()

    if before_seq is not None:
        stmt = stmt.where(Message.seq < before_seq)
    stmt = stmt.order_by(Message.seq.desc()).limit(limit)
    rows = (await session.scalars(stmt)).all()
    return list(reversed(rows))


@router.post("/conversations/{conversation_id}/messages", response_model=MessageOut)
async def post_message(
    conversation_id: int,
    data: MessageIn,
    response: Response,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await _require_member(session, conversation_id, user.id)
    try:
        message, created = await save_message(
            session, conversation_id, user, data.body, data.client_msg_id
        )
    except ClientMsgIdReused:
        raise HTTPException(409, "client_msg_id já foi usado em outra conversa")
    if created:
        member_ids = list(
            (
                await session.scalars(
                    select(Member.user_id).where(Member.conversation_id == conversation_id)
                )
            ).all()
        )
        await publish_message(MessageOut.model_validate(message).model_dump(mode="json"), member_ids)
    response.status_code = 201 if created else 200
    return message
