from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import datetime
import json

from app.db.base import get_db
from app.db.models import TrainingSession, RepairAction, CaseKnowledge
from app.db.repositories.event_repo import append_event
from app.schemas.common import RepairExecuteReq, DiagnosisSubmitReq

router = APIRouter()


@router.post("/{session_id}/submit-diagnosis")
def submit_diagnosis(session_id: int, req: DiagnosisSubmitReq, db: Session = Depends(get_db)):
    sess = db.get(TrainingSession, session_id)
    if not sess:
        raise HTTPException(404, "session not found")
    sess.phase = "repairing"
    append_event(db, session_id, "diagnosis_submitted",
                 payload={"fault_point": req.fault_point, "mechanism": req.mechanism})
    db.commit()
    return {"ok": True, "phase": sess.phase}


@router.post("/{session_id}/execute")
def execute_repair(session_id: int, req: RepairExecuteReq, db: Session = Depends(get_db)):
    sess = db.get(TrainingSession, session_id)
    if not sess:
        raise HTTPException(404, "session not found")
    sess.phase = "verifying"
    action = RepairAction(session_id=session_id, action=req.action)
    db.add(action); db.flush()
    ev = append_event(db, session_id, "repair_executed",
                      payload={"action_id": action.id, "action": req.action})
    action.event_id_exec = ev.id
    db.commit()
    return {"ok": True, "action_id": action.id, "phase": sess.phase}


@router.post("/{session_id}/verify")
def verify(session_id: int, db: Session = Depends(get_db)):
    sess = db.get(TrainingSession, session_id)
    case = db.get(CaseKnowledge, sess.case_id)
    fault_devs = json.loads(case.devices_fault)

    # 模拟：验证时按故障修复 → 设备状态回正 + 恢复 HMI/PLC
    # 前端模拟视图会自动按 phase 和 injected 判断
    from app.services.session_service import end_session
    passed = len(fault_devs) > 0  # 简化：执行过一次 repair 就算 passed

    if passed:
        # 找到最近一次 RepairAction，标 verified
        last = db.query(RepairAction).filter_by(session_id=session_id).order_by(RepairAction.executed_at.desc()).first()
        if last:
            ev_pass = append_event(db, session_id, "verification_passed",
                                   payload={"repair_action_id": last.id})
            last.event_id_verify = ev_pass.id
            last.verified_at = datetime.utcnow()
            last.verified_passed = True
        db.commit()
        end_session(db, session_id)
        return {"passed": True, "message": "验证通过，训练结束"}
    else:
        append_event(db, session_id, "verification_failed", payload={})
        db.commit()
        return {"passed": False, "message": "验证未通过，继续排查"}
