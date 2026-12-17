from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
import json

from app.db.base import get_db
from app.db.models import TrainingSession, Hypothesis, ReasoningTreeNode
from app.db.repositories.event_repo import append_event
from app.schemas.common import HypothesisIn, HypothesisUpdate, ReasonNodeIn

router = APIRouter()

STUDENT_PHASES = {"checking", "reasoning", "repairing", "verifying"}
PHASES_ANY = None  # 全 phase 允许


# ============ 故障假设 ============
@router.get("/{session_id}/hypotheses")
def list_hypotheses(session_id: int, db: Session = Depends(get_db)):
    hs = db.query(Hypothesis).filter_by(session_id=session_id).all()
    return [{
        "id": h.id, "content": h.content, "status": h.status,
        "parent_ids": json.loads(h.parent_ids or "[]"),
        "created_at": h.created_at.isoformat(),
        "updated_at": h.updated_at.isoformat(),
    } for h in hs]


@router.post("/{session_id}/hypotheses")
def add_hypothesis(session_id: int, req: HypothesisIn, db: Session = Depends(get_db)):
    h = Hypothesis(
        session_id=session_id, content=req.content,
        parent_ids=json.dumps(req.parent_ids, ensure_ascii=False),
        status="pending",
    )
    db.add(h); db.flush()
    append_event(db, session_id, "hypothesis_added",
                 payload={"hypothesis_id": h.id, "content": req.content},
                 allowed_phases_for_student=PHASES_ANY)
    db.commit()
    return {"ok": True, "id": h.id}


@router.patch("/{session_id}/hypotheses/{hypo_id}")
def update_hypothesis(session_id: int, hypo_id: int, req: HypothesisUpdate, db: Session = Depends(get_db)):
    h = db.get(Hypothesis, hypo_id)
    if not h or h.session_id != session_id:
        raise HTTPException(404, detail="hypothesis not found")
    if req.content is not None: h.content = req.content
    if req.status is not None:
        if req.status not in {"pending", "verified", "excluded", "confirmed"}:
            raise HTTPException(400, detail="bad status")
        h.status = req.status
    append_event(db, session_id, "hypothesis_updated",
                 payload={"hypothesis_id": h.id, "status": h.status})
    db.commit()
    return {"ok": True}


@router.delete("/{session_id}/hypotheses/{hypo_id}")
def del_hypothesis(session_id: int, hypo_id: int, db: Session = Depends(get_db)):
    h = db.get(Hypothesis, hypo_id)
    if not h or h.session_id != session_id:
        raise HTTPException(404, detail="hypothesis not found")
    append_event(db, session_id, "hypothesis_deleted",
                 payload={"hypothesis_id": h.id, "content": h.content})
    db.delete(h)
    db.commit()
    return {"ok": True}


# ============ 推理树 ============
@router.get("/{session_id}/nodes")
def list_nodes(session_id: int, db: Session = Depends(get_db)):
    ns = db.query(ReasoningTreeNode).filter_by(session_id=session_id).order_by(ReasoningTreeNode.created_at).all()
    return [{
        "id": n.id, "node_type": n.node_type, "content": n.content, "status": n.status,
        "parent_ids": json.loads(n.parent_ids or "[]"),
        "created_at": n.created_at.isoformat(),
    } for n in ns]


@router.post("/{session_id}/nodes")
def add_node(session_id: int, req: ReasonNodeIn, db: Session = Depends(get_db)):
    if req.node_type not in {"symptom", "hypothesis", "check", "evidence", "conclusion", "fix"}:
        raise HTTPException(400, detail="bad node_type")
    n = ReasoningTreeNode(
        session_id=session_id, node_type=req.node_type, content=req.content,
        status=req.status, parent_ids=json.dumps(req.parent_ids, ensure_ascii=False),
    )
    db.add(n); db.flush()
    append_event(db, session_id, "reason_node_added",
                 payload={"node_id": n.id, **req.model_dump()})
    db.commit()
    return {"ok": True, "id": n.id}


@router.patch("/{session_id}/nodes/{node_id}")
def update_node(session_id: int, node_id: int, req: ReasonNodeIn, db: Session = Depends(get_db)):
    n = db.get(ReasoningTreeNode, node_id)
    if not n or n.session_id != session_id:
        raise HTTPException(404, detail="node not found")
    n.content = req.content; n.status = req.status
    n.parent_ids = json.dumps(req.parent_ids, ensure_ascii=False)
    append_event(db, session_id, "reason_node_updated",
                 payload={"node_id": n.id, "content": req.content, "status": req.status})
    db.commit()
    return {"ok": True}


@router.delete("/{session_id}/nodes/{node_id}")
def del_node(session_id: int, node_id: int, db: Session = Depends(get_db)):
    n = db.get(ReasoningTreeNode, node_id)
    if not n or n.session_id != session_id:
        raise HTTPException(404, detail="node not found")
    append_event(db, session_id, "reason_node_deleted",
                 payload={"node_id": n.id})
    db.delete(n); db.commit()
    return {"ok": True}
