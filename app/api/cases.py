from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
import json

from app.db.base import get_db
from app.db.models import CaseKnowledge, User
from app.dependencies import get_current_user
from app.schemas.common import CaseOut

DEVICES_MAP = {
    "photo": "光电传感器", "motor": "输送电机", "belt": "输送带",
    "cylinder": "气缸", "valve": "电磁阀", "proximity": "接近开关",
    "plc": "PLC 控制器", "hmi": "HMI 操作面板",
}

# 各案例的重点排查对象（含故障设备及其关联链路设备，不直接暴露哪一台为故障件）
CASE_FOCUS_DEVICES = {
    "C1": ["photo", "plc", "hmi"],             # 光电检测信号链
    "C2": ["motor", "belt", "plc"],            # 电机启动控制链
    "C3": ["valve", "cylinder", "plc"],        # 气路执行链
    "C4": ["valve", "cylinder", "plc"],        # 电磁阀控制链
    "C5": ["proximity", "cylinder", "plc"],    # 位置反馈链
    "C6": ["plc", "proximity", "cylinder", "valve"],  # 联锁条件相关
}


def _focus_devices(case_id: str) -> list[str]:
    keys = CASE_FOCUS_DEVICES.get(case_id)
    if keys:
        return [DEVICES_MAP[k] for k in keys]
    return list(DEVICES_MAP.values())

router = APIRouter()


@router.get("", response_model=list[CaseOut])
def list_cases(db: Session = Depends(get_db), _current: User = Depends(get_current_user)):
    cases = db.query(CaseKnowledge).all()
    items = []
    for c in cases:
        items.append(CaseOut(
            id=c.id,
            name=c.name,
            difficulty=c.difficulty,
            symptoms=json.loads(c.symptoms_public),
            goal=c.goal_public,
            devices=_focus_devices(c.id),  # 该案例的重点排查对象，不暴露故障真值
        ))
    return items


@router.get("/{case_id}", response_model=CaseOut)
def get_case(case_id: str, db: Session = Depends(get_db), _current: User = Depends(get_current_user)):
    c = db.get(CaseKnowledge, case_id)
    if not c:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="case not found")
    return CaseOut(
        id=c.id, name=c.name, difficulty=c.difficulty,
        symptoms=json.loads(c.symptoms_public), goal=c.goal_public,
        devices=_focus_devices(c.id),
    )
