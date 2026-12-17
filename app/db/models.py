"""SQLAlchemy 模型 —— FaultLab 核心表

学生侧模型严格按 V1.2 需求文档：
- users, training_sessions, session_events（只追加、UNIQUE(session_id, seq)）
- collected_evidences, hypotheses, reasoning_tree_nodes, repair_actions
- ai_dialogs, training_score_details
- case_knowledge（后端 case truth，不下发学生侧）
- classes, training_tasks（教师扩展表）
"""
from __future__ import annotations
from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Text, Float, Boolean, DateTime, ForeignKey,
    UniqueConstraint, Index,
)
from sqlalchemy.orm import relationship

from app.db.base import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(256), nullable=False)
    name = Column(String(64), nullable=False)
    role = Column(String(16), nullable=False)  # 'student' | 'teacher'
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="SET NULL"), nullable=True)
    student_no = Column(String(32), nullable=True)
    phone = Column(String(32), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Class(Base):
    __tablename__ = "classes"
    id = Column(Integer, primary_key=True)
    name = Column(String(128), unique=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class CaseKnowledge(Base):
    """后端真相库 —— 故障真值、注入参数、正确排查路径等
    学生侧 API 不得直接返回。"""
    __tablename__ = "case_knowledge"
    id = Column(String(16), primary_key=True)  # C1~C6
    name = Column(String(128), nullable=False)
    difficulty = Column(String(16), nullable=False)  # basic/intermediate/advanced
    devices_fault = Column(Text, nullable=False)      # JSON list
    plc_inputs = Column(Text, nullable=False)         # JSON list
    plc_outputs = Column(Text, nullable=False)        # JSON list
    hmi_status = Column(String(64), nullable=False)
    hmi_alarms = Column(Text, nullable=False)         # JSON list
    symptoms_public = Column(Text, nullable=False)    # JSON list（学生侧可见）
    goal_public = Column(String(256), nullable=False)
    key_evidence_ids = Column(Text, nullable=False)   # JSON list：关键证据
    root_cause = Column(String(256), nullable=False)
    repair_steps = Column(Text, nullable=False)       # JSON list
    repair_validation = Column(String(256), nullable=False)
    version = Column(String(16), default="v1")
    created_at = Column(DateTime, default=datetime.utcnow)


class TrainingTask(Base):
    """教师配置的训练任务（P1，扩展表）"""
    __tablename__ = "training_tasks"
    id = Column(Integer, primary_key=True)
    title = Column(String(256), nullable=False)
    case_id = Column(String(16), ForeignKey("case_knowledge.id"), nullable=False)
    difficulty = Column(String(16), nullable=False)
    ai_mode = Column(String(16), nullable=False)
    class_id = Column(Integer, ForeignKey("classes.id"), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class TrainingSession(Base):
    """一次学生训练（主表）"""
    __tablename__ = "training_sessions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    case_id = Column(String(16), ForeignKey("case_knowledge.id"), nullable=False)
    case_version = Column(String(16), nullable=False)
    difficulty = Column(String(16), nullable=False)
    ai_mode = Column(String(16), nullable=False)
    phase = Column(String(16), nullable=False, default="idle")
    task_id = Column(Integer, ForeignKey("training_tasks.id"), nullable=True)
    case_snapshot = Column(Text, nullable=False)  # JSON（脱敏）
    total_score = Column(Float, nullable=True)
    started_at = Column(DateTime, default=datetime.utcnow)
    ended_at = Column(DateTime, nullable=True)

    # 所有子表用 backref 自动生成 .session
    events = relationship("SessionEvent", backref="session", order_by="SessionEvent.seq")
    evidences = relationship("CollectedEvidence", backref="session")
    hypotheses = relationship("Hypothesis", backref="session")
    reason_nodes = relationship("ReasoningTreeNode", backref="session")
    repairs = relationship("RepairAction", backref="session")
    ai_dialogs = relationship("AiDialog", backref="session")
    score_details = relationship("TrainingScoreDetail", backref="session")


# ============================================================
# 事件账本（只追加、UNIQUE(session_id, seq)）
# ============================================================
class SessionEvent(Base):
    """只追加事件账本 —— 评分唯一依据"""
    __tablename__ = "session_events"
    __table_args__ = (
        UniqueConstraint("session_id", "seq", name="uq_session_seq"),
        Index("ix_events_session_type_time", "session_id", "event_type", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("training_sessions.id", ondelete="CASCADE"), nullable=False)
    seq = Column(Integer, nullable=False)
    event_type = Column(String(32), nullable=False)
    source = Column(String(16), nullable=False)       # student_api / system / teacher
    payload = Column(Text, nullable=True)              # JSON
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


EVT_SESSION_START = "session_start"
EVT_FAULT_INJECTED = "fault_injected"
EVT_DEVICE_CHECKED = "device_checked"
EVT_PLC_SIGNAL_VIEWED = "plc_signal_viewed"
EVT_EVIDENCE_COLLECTED = "evidence_collected"
EVT_HYPOTHESIS_ADDED = "hypothesis_added"
EVT_HYPOTHESIS_UPDATED = "hypothesis_updated"
EVT_HYPOTHESIS_DELETED = "hypothesis_deleted"
EVT_REASON_NODE_ADDED = "reason_node_added"
EVT_REASON_NODE_UPDATED = "reason_node_updated"
EVT_REASON_NODE_DELETED = "reason_node_deleted"
EVT_AI_HINT_REQUESTED = "ai_hint_requested"
EVT_REPAIR_EXECUTED = "repair_executed"
EVT_DIAGNOSIS_SUBMITTED = "diagnosis_submitted"
EVT_VERIFICATION_PASSED = "verification_passed"
EVT_VERIFICATION_FAILED = "verification_failed"
EVT_SESSION_RESET = "session_reset"
EVT_SESSION_COMPLETED = "session_completed"
EVT_STATION_STARTED = "station_started"      # 学生点击启动按钮
EVT_STATION_STOPPED = "station_stopped"      # 学生点击停止按钮
EVT_STATION_RESET = "station_reset"          # 学生点击复位按钮
EVT_MANUAL_OP = "manual_op"                  # 手动操作（手动推料/手动触发等）


class CollectedEvidence(Base):
    __tablename__ = "collected_evidences"
    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("training_sessions.id", ondelete="CASCADE"), nullable=False)
    event_id = Column(Integer, ForeignKey("session_events.id"), nullable=True)
    device_id = Column(String(32), nullable=False)
    device_label = Column(String(64), nullable=False)
    method = Column(String(32), nullable=False)
    content = Column(Text, nullable=False)
    validity = Column(String(16), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Hypothesis(Base):
    __tablename__ = "hypotheses"
    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("training_sessions.id", ondelete="CASCADE"), nullable=False)
    content = Column(Text, nullable=False)
    status = Column(String(16), nullable=False, default="pending")
    parent_ids = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ReasoningTreeNode(Base):
    __tablename__ = "reasoning_tree_nodes"
    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("training_sessions.id", ondelete="CASCADE"), nullable=False)
    event_id = Column(Integer, ForeignKey("session_events.id"), nullable=True)
    node_type = Column(String(16), nullable=False)
    content = Column(Text, nullable=False)
    status = Column(String(16), nullable=False, default="pending")
    parent_ids = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class RepairAction(Base):
    __tablename__ = "repair_actions"
    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("training_sessions.id", ondelete="CASCADE"), nullable=False)
    event_id_exec = Column(Integer, ForeignKey("session_events.id"), nullable=True)
    event_id_verify = Column(Integer, ForeignKey("session_events.id"), nullable=True)
    action = Column(Text, nullable=False)
    executed_at = Column(DateTime, default=datetime.utcnow)
    executed_ok = Column(Boolean, nullable=True)
    verified_at = Column(DateTime, nullable=True)
    verified_passed = Column(Boolean, nullable=True)


class AiDialog(Base):
    __tablename__ = "ai_dialogs"
    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("training_sessions.id", ondelete="CASCADE"), nullable=False)
    role = Column(String(8), nullable=False)
    content = Column(Text, nullable=False)
    hint_level = Column(Integer, nullable=True)
    mode = Column(String(16), nullable=False)
    context_snapshot = Column(Text, nullable=True)
    model_name = Column(String(64), nullable=True)
    used_rule_fallback = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class TrainingScoreDetail(Base):
    __tablename__ = "training_score_details"
    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("training_sessions.id", ondelete="CASCADE"), nullable=False)
    dimension = Column(String(16), nullable=False)
    label = Column(String(32), nullable=False)
    score = Column(Float, nullable=False)
    max_score = Column(Float, nullable=False)
    breakdown = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


# ========= 初始化 =========
def init_db() -> None:
    from app.db.base import engine as _engine, SessionLocal
    import json
    from passlib.context import CryptContext

    Base.metadata.create_all(bind=_engine)

    db = SessionLocal()
    try:
        # 种子：班级
        if db.query(Class).count() == 0:
            for name in ["机电一体化 1班", "机电一体化 2班", "自动化技术 1班"]:
                db.add(Class(name=name))
            db.commit()

        # 种子：演示用户
        if db.query(User).count() == 0:
            ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")
            c2 = db.query(Class).filter_by(name="机电一体化 2班").first()
            class_id = c2.id if c2 else None
            for uname, nm, role, cid, sno in [
                ("demo", "演示学生", "student", class_id, "2024001"),
                ("teacher", "演示教师", "teacher", None, None),
            ]:
                db.add(User(
                    username=uname, password_hash=ctx.hash("123456"),
                    name=nm, role=role, class_id=cid, student_no=sno,
                ))

        # 种子：6 个案例
        if db.query(CaseKnowledge).count() == 0:
            for c in _load_case_seeds():
                db.add(CaseKnowledge(**c))

        db.commit()
    finally:
        db.close()


def _load_case_seeds() -> list[dict]:
    import json
    return [
        {
            "id": "C1", "name": "光电传感器检测异常", "difficulty": "basic",
            "devices_fault": json.dumps(["photo"]),
            "plc_inputs": json.dumps([
                {"name": "I0.0", "desc": "光电传感器 P1", "ok": False},
                {"name": "I0.1", "desc": "接近开关 S1", "ok": True},
                {"name": "I0.2", "desc": "启动按钮", "ok": True},
                {"name": "I0.3", "desc": "气缸到位", "ok": True},
                {"name": "I0.4", "desc": "气压开关", "ok": True},
            ]),
            "plc_outputs": json.dumps([
                {"name": "Q0.0", "desc": "输送电机 M1", "ok": True},
                {"name": "Q0.1", "desc": "电磁阀 V1 左", "ok": True},
                {"name": "Q0.2", "desc": "电磁阀 V1 右", "ok": False},
                {"name": "Q0.3", "desc": "运行指示灯", "ok": True},
                {"name": "Q0.4", "desc": "检测计数脉冲", "ok": False},
            ]),
            "hmi_status": "故障运行中",
            "hmi_alarms": json.dumps(["I0.0 光电传感器无信号", "工件经过未触发检测", "检测计数停止更新"]),
            "symptoms_public": json.dumps(["传感器指示灯不亮", "工件经过无检测信号", "HMI 检测计数不更新"]),
            "goal_public": "掌握光电传感器信号测量与 PLC I 点映射排查",
            "key_evidence_ids": json.dumps(["photo_light_off", "plc_i00_off"]),
            "root_cause": "光电传感器 P1 发射器损坏，光束无法到达接收器",
            "repair_steps": json.dumps(["断电", "更换 P1 发射器", "检查发射器是否亮灯", "确认 I0.0 信号恢复", "工件触发，验证 HMI 计数"]),
            "repair_validation": "I0.0 恢复 ON + HMI 计数继续增加 + 工站恢复自动流程",
        },
        {
            "id": "C2", "name": "输送电机无法启动", "difficulty": "intermediate",
            "devices_fault": json.dumps(["plc"]),
            "plc_inputs": json.dumps([
                {"name": "I0.0", "desc": "光电传感器 P1", "ok": True},
                {"name": "I0.1", "desc": "接近开关 S1", "ok": True},
                {"name": "I0.2", "desc": "启动按钮", "ok": True},
                {"name": "I0.3", "desc": "气缸到位", "ok": True},
                {"name": "I0.4", "desc": "气压开关", "ok": True},
            ]),
            "plc_outputs": json.dumps([
                {"name": "Q0.0", "desc": "输送电机 M1", "ok": False},
                {"name": "Q0.1", "desc": "电磁阀 V1 左", "ok": True},
                {"name": "Q0.2", "desc": "电磁阀 V1 右", "ok": False},
                {"name": "Q0.3", "desc": "运行指示灯", "ok": False},
                {"name": "Q0.4", "desc": "报警指示灯", "ok": True},
            ]),
            "hmi_status": "待机（启动被拒绝）",
            "hmi_alarms": json.dumps(["点击启动按钮电机无响应", "Q0.0 电机输出无电压", "ERR 灯常亮"]),
            "symptoms_public": json.dumps(["点击启动按钮电机不运转", "PLC 输出 Q 点无响应", "输送带静止不动"]),
            "goal_public": "从 PLC 联锁条件出发，沿控制路径逐层排查",
            "key_evidence_ids": json.dumps(["plc_interlock_blocking"]),
            "root_cause": "PLC 程序中 M1 启动的联锁条件被隐藏 I 点 OFF 阻断",
            "repair_steps": json.dumps(["读 PLC 程序", "定位联锁分支", "排查阻断 I 点", "修复后 Q0.0 恢复 ON"]),
            "repair_validation": "Q0.0 变 ON + 电机转动 + 输送带动 + 工站进入运行中",
        },
        {
            "id": "C3", "name": "气源压力不足", "difficulty": "basic",
            "devices_fault": json.dumps(["valve"]),
            "plc_inputs": json.dumps([
                {"name": "I0.0", "desc": "光电传感器 P1", "ok": True},
                {"name": "I0.1", "desc": "接近开关 S1", "ok": True},
                {"name": "I0.2", "desc": "启动按钮", "ok": True},
                {"name": "I0.3", "desc": "气缸到位", "ok": False},
                {"name": "I0.4", "desc": "气压开关", "ok": False},
            ]),
            "plc_outputs": json.dumps([
                {"name": "Q0.0", "desc": "输送电机 M1", "ok": True},
                {"name": "Q0.1", "desc": "电磁阀 V1 左", "ok": True},
                {"name": "Q0.2", "desc": "电磁阀 V1 右", "ok": True},
                {"name": "Q0.3", "desc": "运行指示灯", "ok": True},
                {"name": "Q0.4", "desc": "报警指示灯", "ok": True},
            ]),
            "hmi_status": "故障运行中（气压报警）",
            "hmi_alarms": json.dumps(["气压报警：0.32MPa（低）", "气缸动作缓慢，到位超时", "电磁阀频繁动作但执行无力"]),
            "symptoms_public": json.dumps(["HMI 显示气压报警", "气缸动作缓慢或不到位", "电磁阀频繁换向但执行无力"]),
            "goal_public": "理解气压信号与气动回路在工站联锁中的作用",
            "key_evidence_ids": json.dumps(["pressure_low"]),
            "root_cause": "气源减压阀设定过低或脏堵，气压不足以驱动气缸到位",
            "repair_steps": json.dumps(["检查气源压力表", "清理减压阀", "重新设定气压 >= 0.5MPa", "确认 I0.4 恢复 ON"]),
            "repair_validation": "气压恢复 + I0.4 ON + 气缸动作顺畅 + 到位 I0.3 ON",
        },
        {
            "id": "C4", "name": "电磁阀控制异常", "difficulty": "intermediate",
            "devices_fault": json.dumps(["valve"]),
            "plc_inputs": json.dumps([
                {"name": "I0.0", "desc": "光电传感器 P1", "ok": True},
                {"name": "I0.1", "desc": "接近开关 S1", "ok": True},
                {"name": "I0.2", "desc": "启动按钮", "ok": True},
                {"name": "I0.3", "desc": "气缸到位", "ok": False},
                {"name": "I0.4", "desc": "气压开关", "ok": True},
            ]),
            "plc_outputs": json.dumps([
                {"name": "Q0.0", "desc": "输送电机 M1", "ok": True},
                {"name": "Q0.1", "desc": "电磁阀 V1 左", "ok": False},
                {"name": "Q0.2", "desc": "电磁阀 V1 右", "ok": False},
                {"name": "Q0.3", "desc": "运行指示灯", "ok": True},
                {"name": "Q0.4", "desc": "报警指示灯", "ok": True},
            ]),
            "hmi_status": "故障运行中",
            "hmi_alarms": json.dumps(["V1 电磁阀换向异常", "气缸方向与指令相反", "或气缸无动作"]),
            "symptoms_public": json.dumps(["气缸方向与指令相反", "电磁阀不吸合", "气缸无动作"]),
            "goal_public": "排查电磁阀线圈、接线与 PLC 输出的映射关系",
            "key_evidence_ids": json.dumps(["valve_coil_open"]),
            "root_cause": "电磁阀 V1 线圈烧断，换向失败",
            "repair_steps": json.dumps(["断电", "通断档测线圈电阻找烧断线圈", "更换线圈或整阀", "确认 Q0.1/Q0.2 可驱动"]),
            "repair_validation": "双线圈正常吸合 + 气缸方向正确切换",
        },
        {
            "id": "C5", "name": "气缸位置反馈异常", "difficulty": "advanced",
            "devices_fault": json.dumps(["proximity"]),
            "plc_inputs": json.dumps([
                {"name": "I0.0", "desc": "光电传感器 P1", "ok": True},
                {"name": "I0.1", "desc": "接近开关 S1", "ok": False},
                {"name": "I0.2", "desc": "启动按钮", "ok": True},
                {"name": "I0.3", "desc": "气缸到位", "ok": False},
                {"name": "I0.4", "desc": "气压开关", "ok": True},
            ]),
            "plc_outputs": json.dumps([
                {"name": "Q0.0", "desc": "输送电机 M1", "ok": True},
                {"name": "Q0.1", "desc": "电磁阀 V1 左", "ok": True},
                {"name": "Q0.2", "desc": "电磁阀 V1 右", "ok": True},
                {"name": "Q0.3", "desc": "运行指示灯", "ok": True},
                {"name": "Q0.4", "desc": "报警指示灯", "ok": True},
            ]),
            "hmi_status": "故障运行中",
            "hmi_alarms": json.dumps(["S1 接近开关信号抖动", "气缸时序卡死", "动作无法自动继续"]),
            "symptoms_public": json.dumps(["气缸到位后动作不继续", "接近开关信号抖动", "动作时序错乱"]),
            "goal_public": "理解位置反馈在工站动作链中的闭环作用",
            "key_evidence_ids": json.dumps(["proximity_s1_jitter"]),
            "root_cause": "接近开关 S1 安装位置偏移，气缸到位时无法稳定触发",
            "repair_steps": json.dumps(["观察气缸伸出位置", "对比 S1 与目标位置", "微调 S1 安装高度/前后位置", "确认 I0.1 稳定 ON"]),
            "repair_validation": "I0.1 稳定 ON + 气缸到位后工站自动推进下一动作",
        },
        {
            "id": "C6", "name": "工站联锁条件不满足", "difficulty": "advanced",
            "devices_fault": json.dumps([]),
            "plc_inputs": json.dumps([
                {"name": "I0.0", "desc": "光电传感器 P1", "ok": True},
                {"name": "I0.1", "desc": "接近开关 S1", "ok": False},
                {"name": "I0.2", "desc": "启动按钮", "ok": True},
                {"name": "I0.3", "desc": "气缸到位", "ok": False},
                {"name": "I0.4", "desc": "气压开关", "ok": False},
            ]),
            "plc_outputs": json.dumps([
                {"name": "Q0.0", "desc": "输送电机 M1", "ok": False},
                {"name": "Q0.1", "desc": "电磁阀 V1 左", "ok": False},
                {"name": "Q0.2", "desc": "电磁阀 V1 右", "ok": False},
                {"name": "Q0.3", "desc": "运行指示灯", "ok": False},
                {"name": "Q0.4", "desc": "联锁报警指示灯", "ok": True},
            ]),
            "hmi_status": "待机（联锁拒绝启动）",
            "hmi_alarms": json.dumps(["联锁报警：I0.4 气压开关 OFF", "联锁报警：I0.1 接近开关 OFF", "启动被拒绝，请逐项排查联锁条件"]),
            "symptoms_public": json.dumps(["启动按钮按下后 HMI 提示联锁报警", "多个 I 点状态异常", "工站无法进入运行态"]),
            "goal_public": "理解工业自动化系统的联锁设计理念与排查方法",
            "key_evidence_ids": json.dumps(["interlock_multiple_off"]),
            "root_cause": "气源压力不足 + S1 偏移 + 气缸未归位，三处联锁同时不满足",
            "repair_steps": json.dumps(["逐项排查 HMI 列出的联锁 I 点", "先解决 I0.4 气压", "再解决 I0.1 接近开关", "确认气缸归位 I0.3 ON"]),
            "repair_validation": "所有联锁 I 点 ON + 启动按钮按下后工站进入运行中",
        },
    ]
