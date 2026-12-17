from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.schemas.common import AiChatReq
from app.engines.ai.coach import coach_reply, save_dialog, VALID_MODES

router = APIRouter()


@router.post("/{session_id}/chat")
def chat(session_id: int, req: AiChatReq, db: Session = Depends(get_db)):
    text = req.content.strip()
    reply, hint_level, intent = coach_reply(db, session_id, req, text)
    mode = req.mode if req.mode in VALID_MODES else "autonomous"
    save_dialog(db, session_id, text, reply, mode=mode, hint_level=hint_level, intent=intent)
    return {
        "reply": reply,
        "hint_level": hint_level,
        "intent": intent,
        "mode": mode,
        "engine": "rule-engine-v2",
    }


@router.get("/{session_id}/history")
def history(session_id: int, db: Session = Depends(get_db)):
    from app.db.models import AiDialog
    rows = db.query(AiDialog).filter_by(session_id=session_id).order_by(AiDialog.created_at).all()
    return [{
        "role": r.role, "content": r.content, "mode": r.mode,
        "hint_level": r.hint_level, "created_at": r.created_at.isoformat(),
        "used_rule_fallback": r.used_rule_fallback,
        "model_name": r.model_name,
    } for r in rows]
