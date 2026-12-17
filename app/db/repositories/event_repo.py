"""事件账本 Repo —— 只追加、事务内生成 seq、禁止 UPDATE/DELETE、phase 归属校验"""
from __future__ import annotations
import json
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.db import models as M


def append_event(
    db: Session,
    session_id: int,
    event_type: str,
    source: str = "student_api",
    payload: dict | None = None,
    # 归属校验：若指定，session phase 不在此列表则拒绝 student_api 写入
    allowed_phases_for_student: list[str] | None = None,
) -> M.SessionEvent:
    """原子：在事务里拿到当前最大 seq + 1，插入"""
    sess = db.get(M.TrainingSession, session_id)
    if not sess:
        raise ValueError("session not found")

    # phase 归属校验（student_api 写入时）
    if source == "student_api" and allowed_phases_for_student is not None:
        if sess.phase not in allowed_phases_for_student:
            raise PermissionError(
                f"event {event_type} rejected in phase {sess.phase} (allowed: {allowed_phases_for_student})"
            )

    next_seq = (
        db.query(func.max(M.SessionEvent.seq))
        .filter(M.SessionEvent.session_id == session_id)
        .scalar()
    )
    seq = (next_seq or 0) + 1

    ev = M.SessionEvent(
        session_id=session_id,
        seq=seq,
        event_type=event_type,
        source=source,
        payload=json.dumps(payload or {}, ensure_ascii=False),
    )
    db.add(ev)
    db.flush()  # 拿 id 但不 commit
    return ev


def get_events_for_session(db: Session, session_id: int) -> list[M.SessionEvent]:
    return (
        db.query(M.SessionEvent)
        .filter(M.SessionEvent.session_id == session_id)
        .order_by(M.SessionEvent.seq)
        .all()
    )
