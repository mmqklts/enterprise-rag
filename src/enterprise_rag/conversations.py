import json
import logging
from dataclasses import asdict
from typing import Annotated
from uuid import UUID, uuid4

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from enterprise_rag.auth_routes import get_current_user
from enterprise_rag.db import get_db
from enterprise_rag.models import ChatTurn as Turn
from enterprise_rag.models import User
from enterprise_rag.permissions import require_knowledge_base_access
from enterprise_rag.rate_limit import enforce_rate_limit, env_int

router = APIRouter(prefix="/knowledge-bases/{knowledge_base_id}/conversations")
DB = Annotated[Session, Depends(get_db)]
logger = logging.getLogger(__name__)


def access(db, uid, kb):
    require_knowledge_base_access(db, uid, kb, {"owner", "editor", "viewer"})


def owner(
    knowledge_base_id: int, db: DB, user: Annotated[User, Depends(get_current_user)]
):
    access(db, user.id, knowledge_base_id)
    return user.id


Owner = Annotated[int, Depends(owner)]


def scope(uid, kb):
    return Turn.user_id == uid, Turn.knowledge_base_id == kb


@router.get("")
def conversations(knowledge_base_id: int, uid: Owner, db: DB):
    latest = (
        select(Turn.conversation_id, func.max(Turn.id).label("last"))
        .where(*scope(uid, knowledge_base_id))
        .group_by(Turn.conversation_id)
        .subquery()
    )
    rows = db.execute(
        select(Turn.conversation_id, Turn.question)
        .join(latest, Turn.conversation_id == latest.c.conversation_id)
        .where(*scope(uid, knowledge_base_id), Turn.position == 1)
        .order_by(latest.c.last.desc())
    )
    return [{"id": cid, "title": question[:48]} for cid, question in rows]


class HistoryFilter(BaseModel):
    query: str = Field(default="", max_length=120)
    offset: int = Field(default=0, ge=0)


@router.post("/search")
def search_history(knowledge_base_id: int, payload: HistoryFilter, uid: Owner, db: DB):
    filters = scope(uid, knowledge_base_id)
    query = payload.query.strip()
    summary = select(
        Turn.conversation_id,
        func.max(Turn.id).label("last_id"),
        func.max(Turn.created_at).label("updated_at"),
        func.count().label("rounds"),
    ).where(*filters)
    if query:
        matches = select(Turn.conversation_id).where(
            *filters,
            or_(
                Turn.question.icontains(query, autoescape=True),
                Turn.result["answer"].as_string().icontains(query, autoescape=True),
            ),
        )
        summary = summary.where(Turn.conversation_id.in_(matches))
    grouped = summary.group_by(Turn.conversation_id).subquery()
    rows = db.execute(
        select(
            Turn.conversation_id, Turn.question, grouped.c.updated_at, grouped.c.rounds
        )
        .join(grouped, Turn.conversation_id == grouped.c.conversation_id)
        .where(*filters, Turn.position == 1)
        .order_by(grouped.c.last_id.desc())
        .offset(payload.offset)
        .limit(21)
    ).all()
    return {
        "items": [
            {
                "id": cid,
                "title": question[:100],
                "updated_at": updated,
                "rounds": rounds,
            }
            for cid, question, updated, rounds in rows[:20]
        ],
        "more": len(rows) > 20,
    }


@router.get("/{cid}")
def history(knowledge_base_id: int, cid: UUID, uid: Owner, db: DB):
    rows = db.scalars(
        select(Turn)
        .where(*scope(uid, knowledge_base_id), Turn.conversation_id == str(cid))
        .order_by(Turn.position)
    ).all()
    if not rows:
        raise HTTPException(404, "会话不存在")
    return [{"question": row.question, "result": row.result} for row in rows]


@router.delete("/{cid}", status_code=204)
def remove(knowledge_base_id: int, cid: UUID, uid: Owner, db: DB):
    removed = db.execute(
        delete(Turn).where(
            *scope(uid, knowledge_base_id), Turn.conversation_id == str(cid)
        )
    )
    if not removed.rowcount:
        raise HTTPException(404, "会话不存在")
    db.commit()


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    conversation_id: UUID | None = None


def event(kind, data):
    return (
        "data: " + json.dumps({"type": kind, "data": data}, ensure_ascii=False) + "\n\n"
    )


@router.post("/stream")
def stream(
    knowledge_base_id: int, payload: Question, request: Request, uid: Owner, db: DB
):
    from enterprise_rag.main import AgentChatResponse, get_agent

    enforce_rate_limit(
        request,
        bucket="agent-chat",
        limit=env_int("RATE_LIMIT_AGENT_PER_MINUTE", 10),
        window_seconds=60,
        subject=f"user:{uid}",
    )
    kb = knowledge_base_id
    cid = str(payload.conversation_id or uuid4())
    filters = (*scope(uid, kb), Turn.conversation_id == cid)
    rows = db.scalars(
        select(Turn).where(*filters).order_by(Turn.position.desc()).limit(5)
    ).all()
    if payload.conversation_id and not rows:
        raise HTTPException(404, "会话不存在")
    position = rows[0].position + 1 if rows else 1
    context = []
    for row in reversed(rows):
        if row.result["stop_reason"] != "blocked_request":
            context.extend(
                [
                    {"role": "user", "content": row.question[:800]},
                    {"role": "assistant", "content": row.result["answer"][:1200]},
                ]
            )
    db.rollback()

    async def generate():
        send, receive = anyio.create_memory_object_stream(64)

        def emit(kind, data):
            anyio.from_thread.run(send.send, (kind, data))

        def run():
            try:
                result = get_agent().run(
                    question=payload.question,
                    knowledge_base_id=str(kb),
                    history=context,
                    on_step=lambda step: emit("step", asdict(step)),
                    on_delta=lambda token: emit("delta", token),
                )
                emit(
                    "done",
                    AgentChatResponse.model_validate(
                        result, from_attributes=True
                    ).model_dump(mode="json"),
                )
            except (anyio.BrokenResourceError, anyio.ClosedResourceError):
                return
            except Exception:
                logger.exception("agent_stream_failed")
                emit("error", "问答暂时不可用，请稍后重试")

        async def producer():
            async with send:
                await anyio.to_thread.run_sync(run, abandon_on_cancel=True)

        def save(data):
            access(db, uid, kb)
            if (
                position > 1
                and db.scalar(
                    select(Turn.id)
                    .where(*filters, Turn.position == position - 1)
                    .with_for_update()
                )
                is None
            ):
                raise HTTPException(404, "会话已删除")
            db.add(
                Turn(
                    user_id=uid,
                    knowledge_base_id=kb,
                    conversation_id=cid,
                    position=position,
                    question=payload.question,
                    result=data,
                )
            )
            db.commit()

        yield event("start", cid)
        async with anyio.create_task_group() as group, receive:
            group.start_soon(producer)
            while True:
                try:
                    with anyio.move_on_after(12) as timer:
                        kind, data = await receive.receive()
                    if timer.cancel_called:
                        yield ": ping\n\n"
                        continue
                except anyio.EndOfStream:
                    break
                if kind == "done":
                    try:
                        await anyio.to_thread.run_sync(save, data)
                    except IntegrityError:
                        db.rollback()
                        yield event("error", "会话已有新回答，请重新打开会话")
                        break
                    except Exception:
                        logger.exception("turn_save_failed")
                        yield event("error", "无法保存回答，请刷新会话并检查权限")
                        break
                yield event(kind, data)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
