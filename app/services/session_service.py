"""Session service：创建会话 → 自动注入故障 → 生成 case_snapshot（脱敏）"""
from __future__ import annotations
import json
from sqlalchemy.orm import Session

from app.db import models as M
from app.db.repositories.event_repo import append_event

DEVICES_LABELS = {
    "motor": "输送电机", "belt": "输送带", "photo": "光电传感器",
    "cylinder": "气缸", "valve": "电磁阀", "proximity": "接近开关",
    "plc": "PLC 控制器", "hmi": "HMI 操作面板",
}


def _build_case_snapshot(case: M.CaseKnowledge) -> dict:
    """公开信息脱敏快照 —— 绝对不能包含 fault truth 或 repair 细节"""
    return {
        "case_id": case.id,
        "case_name": case.name,
        "symptoms": json.loads(case.symptoms_public),
        "goal": case.goal_public,
    }


def create_session(
    db: Session,
    user: M.User,
    case_id: str,
    difficulty: str,
    ai_mode: str,
    task_id: int | None = None,
) -> M.TrainingSession:
    case = db.get(M.CaseKnowledge, case_id)
    if not case:
        raise ValueError(f"case {case_id} not found")
    if difficulty not in {"basic", "intermediate", "advanced"}:
        raise ValueError("bad difficulty")
    if ai_mode not in {"novice", "autonomous", "challenge", "review"}:
        raise ValueError("bad ai_mode")

    sess = M.TrainingSession(
        user_id=user.id,
        case_id=case.id,
        case_version=case.version,
        difficulty=difficulty,
        ai_mode=ai_mode,
        phase="idle",
        task_id=task_id,
        case_snapshot=json.dumps(_build_case_snapshot(case), ensure_ascii=False),
    )
    db.add(sess)
    db.flush()

    # 自动写入 session_start + fault_injected 事件（source=system）
    append_event(db, sess.id, M.EVT_SESSION_START, source="system",
                 payload={"case_id": case.id, "difficulty": difficulty, "ai_mode": ai_mode, "user_id": user.id})
    append_event(db, sess.id, M.EVT_FAULT_INJECTED, source="system",
                 payload={"devices_fault": json.loads(case.devices_fault)})
    sess.phase = "checking"
    db.commit()
    db.refresh(sess)
    return sess


def end_session(db: Session, session_id: int) -> M.TrainingSession:
    sess = db.get(M.TrainingSession, session_id)
    if not sess:
        raise ValueError("session not found")
    if sess.phase == "completed":
        return sess
    sess.phase = "completed"
    from datetime import datetime
    sess.ended_at = datetime.utcnow()
    append_event(db, sess.id, M.EVT_SESSION_COMPLETED, source="system",
                 payload={"duration_sec": (sess.ended_at - sess.started_at).total_seconds()})
    db.commit()
    db.refresh(sess)
    return sess


def reset_session(db: Session, session_id: int) -> M.TrainingSession:
    """重置 = 封存当前会话 + 新建同 case 新会话（不删历史）"""
    old = db.get(M.TrainingSession, session_id)
    if not old:
        raise ValueError("session not found")
    old.phase = "reset"
    from datetime import datetime
    old.ended_at = datetime.utcnow()
    append_event(db, old.id, M.EVT_SESSION_RESET, source="system")
    db.commit()
    # 新建
    new = create_session(db, old.user, old.case_id, old.difficulty, old.ai_mode, old.task_id)
    return new


def get_device_state_for(db: Session, session_id: int) -> dict:
    """按 case_knowledge 组装设备状态（学生侧模拟视图，已脱敏）"""
    sess = db.get(M.TrainingSession, session_id)
    case = db.get(M.CaseKnowledge, sess.case_id)
    fault_devs = json.loads(case.devices_fault)

    devices: list[dict] = []
    for did, dlabel in DEVICES_LABELS.items():
        state = "fault" if did in fault_devs else ("on" if sess.phase != "reset" else "off")
        devices.append({"device_id": did, "device_label": dlabel, "state": state})

    return {
        "devices": devices,
        "plc_inputs": json.loads(case.plc_inputs),
        "plc_outputs": json.loads(case.plc_outputs),
        "hmi_status": case.hmi_status,
        "hmi_alarms": json.loads(case.hmi_alarms),
        "hmi_key_line": None,
        "case_id": case.id,
        "phase": sess.phase,
    }
