from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db.models import User, TrainingSession, TrainingScoreDetail
from app.dependencies import get_current_user
from app.schemas.common import ReportOut, DimScore
from app.services.scoring_service import compute_scores, write_total_score, ai_review_text, score_to_level

router = APIRouter()


def _own(session_id: int, user: User, db: Session) -> TrainingSession:
    sess = db.get(TrainingSession, session_id)
    if not sess: raise HTTPException(404, "session not found")
    if user.role == "student" and sess.user_id != user.id: raise HTTPException(403, "forbidden")
    return sess


@router.get("")
def list_reports(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = db.query(TrainingSession).filter(TrainingSession.phase.in_(["completed", "reset"]))
    if user.role == "student":
        q = q.filter_by(user_id=user.id)
    return [
        {
            "session_id": s.id, "case_id": s.case_id, "difficulty": s.difficulty,
            "total_score": s.total_score,
            "started_at": s.started_at.isoformat(),
            "ended_at": s.ended_at.isoformat() if s.ended_at else None,
        }
        for s in q.order_by(TrainingSession.started_at.desc()).all()
    ]


@router.post("/{session_id}/compute")
def compute(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _own(session_id, user, db)
    sess = db.get(TrainingSession, session_id)
    details = compute_scores(db, session_id)
    total = write_total_score(db, session_id, details)
    return {"total_score": total, "level": score_to_level(total)}


@router.get("/{session_id}", response_model=ReportOut)
def detail(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    sess = _own(session_id, user, db)
    total = sess.total_score
    if total is None and sess.phase in {"completed", "reset"}:
        details = compute_scores(db, session_id)
        total = write_total_score(db, session_id, details)
        sess.total_score = total
        db.commit()
    details = db.query(TrainingScoreDetail).filter_by(session_id=session_id).all()
    ai_review = ai_review_text(db, session_id, details) if details else ""
    dims = [DimScore(
        label=d.label, dimension=d.dimension, score=d.score, max_score=d.max_score,
        breakdown=(d.breakdown or "").split("\n") if d.breakdown else [],
    ) for d in details]
    return ReportOut(
        session_id=session_id, case_id=sess.case_id,
        total_score=total or 0, level=score_to_level(total or 0),
        dims=dims, ai_review=ai_review,
        started_at=sess.started_at.isoformat(),
        ended_at=sess.ended_at.isoformat() if sess.ended_at else None,
    )
