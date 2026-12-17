from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func
import json

from app.db.base import get_db
from app.db.models import User, TrainingSession, CaseKnowledge, TrainingScoreDetail, Class
from app.dependencies import require_teacher

router = APIRouter()


@router.get("/records")
def get_records(db: Session = Depends(get_db), teacher=Depends(require_teacher)):
    rows = (
        db.query(TrainingSession, User)
        .join(User, User.id == TrainingSession.user_id)
        .order_by(TrainingSession.started_at.desc())
        .limit(200)
        .all()
    )
    out = []
    for sess, user in rows:
        klass = db.get(Class, user.class_id) if user.class_id else None
        out.append({
            "session_id": sess.id,
            "student": user.name, "student_id": user.id,
            "class_name": klass.name if klass else None,
            "case_id": sess.case_id, "case_version": sess.case_version,
            "difficulty": sess.difficulty, "ai_mode": sess.ai_mode,
            "phase": sess.phase, "total_score": sess.total_score,
            "started_at": sess.started_at.isoformat(),
            "ended_at": sess.ended_at.isoformat() if sess.ended_at else None,
        })
    return out


@router.get("/analytics")
def analytics(db: Session = Depends(get_db), teacher=Depends(require_teacher)):
    total_sessions = db.query(func.count(TrainingSession.id)).scalar() or 0
    student_ids = db.query(func.count(func.distinct(TrainingSession.user_id))).scalar() or 0
    avg_score_row = db.query(func.avg(TrainingSession.total_score)).filter(TrainingSession.total_score.isnot(None)).scalar()
    avg_score = round(avg_score_row or 0, 1)
    pass_rate = round(100.0 * (db.query(TrainingSession).filter(TrainingSession.total_score >= 60).count()
                               / max(1, db.query(TrainingSession.total_score).filter(TrainingSession.total_score.isnot(None)).count())), 1)

    by_case = []
    for c in db.query(CaseKnowledge).all():
        total_case = db.query(TrainingSession).filter_by(case_id=c.id).count()
        avg_case = db.query(func.avg(TrainingSession.total_score)).filter(
            TrainingSession.case_id == c.id, TrainingSession.total_score.isnot(None)
        ).scalar() or 0
        by_case.append({"case_id": c.id, "name": c.name, "count": total_case, "avg_score": round(float(avg_case), 1)})

    by_dim = []
    for d in ["D1", "D2", "D3", "D4", "D5"]:
        row = db.query(
            TrainingScoreDetail.dimension,
            func.avg(TrainingScoreDetail.score),
            func.avg(TrainingScoreDetail.max_score),
        ).filter(TrainingScoreDetail.dimension == d).first()
        if row and row[2]:
            by_dim.append({
                "dimension": row[0],
                "avg_score": round(float(row[1] or 0), 1),
                "avg_max_score": round(float(row[2] or 0), 1),
            })

    return {
        "total_sessions": total_sessions,
        "total_students": student_ids,
        "avg_score": avg_score,
        "pass_rate": pass_rate,
        "by_case": by_case,
        "by_dim": by_dim,
    }


@router.get("/classes")
def list_classes(db: Session = Depends(get_db), teacher=Depends(require_teacher)):
    rows = db.query(Class).all()
    return [{"id": c.id, "name": c.name} for c in rows]
