from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db.models import User, TrainingSession
from app.dependencies import get_current_user
from app.services.session_service import get_device_state_for
from app.db.repositories.event_repo import append_event
from app.schemas.common import CheckDeviceReq, DeviceStateOut, StationControlReq

router = APIRouter()

STUDENT_PHASES = {"checking", "reasoning", "repairing", "verifying"}


def _get_own_session(session_id: int, user: User, db: Session) -> TrainingSession:
    sess = db.get(TrainingSession, session_id)
    if not sess: raise HTTPException(404, "session not found")
    if user.role == "student" and sess.user_id != user.id: raise HTTPException(403, "forbidden")
    return sess


@router.get("/{session_id}/state", response_model=DeviceStateOut)
def get_state(session_id: int, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    _get_own_session(session_id, user, db)
    data = get_device_state_for(db, session_id)
    # get_device_state_for 返回的 dict key 与 DeviceStateOut 完全匹配
    return DeviceStateOut(**data)


@router.post("/{session_id}/check")
def check_device(session_id: int, req: CheckDeviceReq,
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    _get_own_session(session_id, user, db)
    append_event(db, session_id, "device_checked",
                 payload={"device_id": req.device_id, "method": req.method},
                 allowed_phases_for_student=STUDENT_PHASES)
    db.commit()
    return {"ok": True}


@router.post("/{session_id}/plc-view")
def view_plc(session_id: int, db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    _get_own_session(session_id, user, db)
    append_event(db, session_id, "plc_signal_viewed",
                 payload={}, allowed_phases_for_student=None)
    db.commit()
    return {"ok": True}


_CONTROL_EVENT_MAP = {
    "start": "station_started",
    "stop": "station_stopped",
    "reset": "station_reset",
    "manual": "manual_op",
}


@router.post("/{session_id}/control")
def control(session_id: int, req: StationControlReq,
            db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    """工站操作：启动/停止/复位/手动 —— 写事件账本，学生操作留痕（用于流程评分）"""
    _get_own_session(session_id, user, db)
    if req.action not in _CONTROL_EVENT_MAP:
        raise HTTPException(400, f"bad action: {req.action}")
    append_event(db, session_id, _CONTROL_EVENT_MAP[req.action],
                 payload={"device_id": req.device_id} if req.device_id else {},
                 allowed_phases_for_student=None)
    db.commit()
    return {"ok": True, "action": req.action}
