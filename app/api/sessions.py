from datetime import datetime
import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db.models import User, TrainingSession, SessionEvent
from app.dependencies import get_current_user
from app.schemas.common import SessionCreateReq, SessionOut, SessionBrief
from app.services.session_service import create_session, end_session, reset_session, get_device_state_for
from app.db.repositories.event_repo import append_event

router = APIRouter()


@router.post("", response_model=SessionOut)
def create(req: SessionCreateReq, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    sess = create_session(db, user, req.case_id, req.difficulty, req.ai_mode)
    return SessionOut(
        id=sess.id, case_id=sess.case_id, case_version=sess.case_version,
        difficulty=sess.difficulty, ai_mode=sess.ai_mode, phase=sess.phase,
        case_snapshot=json.loads(sess.case_snapshot),
        started_at=sess.started_at.isoformat(),
    )


@router.get("", response_model=list[SessionBrief])
def list_mine(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = db.query(TrainingSession)
    if user.role == "student":
        q = q.filter_by(user_id=user.id)
    return [
        SessionBrief(
            id=s.id, case_id=s.case_id, difficulty=s.difficulty,
            phase=s.phase, total_score=s.total_score,
            started_at=s.started_at.isoformat(),
            ended_at=s.ended_at.isoformat() if s.ended_at else None,
        )
        for s in q.order_by(TrainingSession.started_at.desc()).all()
    ]


@router.get("/{session_id}", response_model=SessionOut)
def get_one(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    sess = db.get(TrainingSession, session_id)
    if not sess:
        raise HTTPException(404, "session not found")
    if user.role == "student" and sess.user_id != user.id:
        raise HTTPException(403, "forbidden")
    return SessionOut(
        id=sess.id, case_id=sess.case_id, case_version=sess.case_version,
        difficulty=sess.difficulty, ai_mode=sess.ai_mode, phase=sess.phase,
        case_snapshot=json.loads(sess.case_snapshot),
        started_at=sess.started_at.isoformat(),
    )


@router.post("/{session_id}/end")
def finish(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    sess = db.get(TrainingSession, session_id)
    if not sess: raise HTTPException(404, "session not found")
    if user.role == "student" and sess.user_id != user.id: raise HTTPException(403, "forbidden")
    sess = end_session(db, session_id)
    return {"ok": True, "phase": sess.phase}


@router.post("/{session_id}/reset")
def reset(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    sess = db.get(TrainingSession, session_id)
    if not sess: raise HTTPException(404, "session not found")
    if user.role == "student" and sess.user_id != user.id: raise HTTPException(403, "forbidden")
    new_sess = reset_session(db, session_id)
    return {"ok": True, "new_session_id": new_sess.id}
