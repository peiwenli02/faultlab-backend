from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db.models import User, TrainingSession, CollectedEvidence
from app.dependencies import get_current_user
from app.db.repositories.event_repo import append_event
from app.schemas.common import CollectEvidenceReq

router = APIRouter()

STUDENT_PHASES = {"checking", "reasoning", "repairing", "verifying"}


def _own(session_id: int, user: User, db: Session) -> TrainingSession:
    sess = db.get(TrainingSession, session_id)
    if not sess: raise HTTPException(404, "session not found")
    if user.role == "student" and sess.user_id != user.id: raise HTTPException(403, "forbidden")
    return sess


@router.get("/{session_id}")
def list_evidence(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _own(session_id, user, db)
    evs = db.query(CollectedEvidence).filter_by(session_id=session_id).all()
    return [{
        "id": e.id, "device_id": e.device_id, "device_label": e.device_label,
        "method": e.method, "content": e.content, "validity": e.validity,
        "created_at": e.created_at.isoformat(),
    } for e in evs]


@router.post("/{session_id}")
def collect(session_id: int, req: CollectEvidenceReq, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _own(session_id, user, db)
    ev = CollectedEvidence(
        session_id=session_id,
        device_id=req.device_id, device_label=req.device_label,
        method=req.method, content=req.content,
    )
    db.add(ev); db.flush()
    append_event(db, session_id, "evidence_collected",
                 payload={"evidence_id": ev.id, **req.model_dump()},
                 allowed_phases_for_student=STUDENT_PHASES)
    db.commit()
    return {"ok": True, "id": ev.id}
