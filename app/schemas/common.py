"""Schema（DTO）"""
from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Any


# ---------- Auth ----------
class RegisterReq(BaseModel):
    username: str = Field(..., min_length=4, max_length=16, pattern=r"^[A-Za-z0-9_]+$")
    password: str = Field(..., min_length=6, max_length=64)
    name: str = Field(..., min_length=2, max_length=32)
    role: str = Field(..., pattern=r"^(student|teacher)$")
    class_id: int | None = None
    student_no: str | None = None
    phone: str | None = None


class LoginReq(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    name: str
    role: str
    class_id: int | None
    student_no: str | None

    class Config:
        from_attributes = True


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------- Case ----------
class CaseOut(BaseModel):
    id: str
    name: str
    difficulty: str
    symptoms: list[str]       # public
    goal: str                  # public
    devices: list[str]         # public（不标记哪些故障）

    class Config:
        from_attributes = True


# ---------- Session ----------
class SessionCreateReq(BaseModel):
    case_id: str
    difficulty: str = "intermediate"
    ai_mode: str = "autonomous"


class SessionOut(BaseModel):
    id: int
    case_id: str
    case_version: str
    difficulty: str
    ai_mode: str
    phase: str
    case_snapshot: dict[str, Any]
    started_at: str

    class Config:
        from_attributes = True


class SessionBrief(BaseModel):
    id: int
    case_id: str
    difficulty: str
    phase: str
    total_score: float | None
    started_at: str
    ended_at: str | None

    class Config:
        from_attributes = True


# ---------- Device / Simulation ----------
class DeviceItem(BaseModel):
    device_id: str
    device_label: str
    state: str        # on / off / fault


class DeviceStateOut(BaseModel):
    devices: list[DeviceItem]
    plc_inputs: list[dict[str, Any]]
    plc_outputs: list[dict[str, Any]]
    hmi_status: str
    hmi_alarms: list[str]
    hmi_key_line: str | None = None
    case_id: str
    phase: str


class CheckDeviceReq(BaseModel):
    device_id: str
    method: str         # 目视观察 / 仪表测量 / PLC 信号


class StationControlReq(BaseModel):
    action: str         # start / stop / reset / manual
    device_id: str | None = None   # manual 操作时指定设备


class CollectEvidenceReq(BaseModel):
    device_id: str
    device_label: str
    method: str
    content: str


# ---------- Hypothesis ----------
class HypothesisIn(BaseModel):
    content: str
    parent_ids: list[str] = []


class HypothesisUpdate(BaseModel):
    content: str | None = None
    status: str | None = None


# ---------- Reasoning ----------
class ReasonNodeIn(BaseModel):
    node_type: str      # symptom/hypothesis/check/evidence/conclusion/fix
    content: str
    parent_ids: list[str] = []
    status: str = "pending"


# ---------- Repair ----------
class RepairExecuteReq(BaseModel):
    action: str


class DiagnosisSubmitReq(BaseModel):
    fault_point: str
    mechanism: str


# ---------- AI ----------
class AiChatReq(BaseModel):
    mode: str | None = None   # 可选覆盖 session.ai_mode（复盘阶段）
    content: str


# ---------- Score / Report ----------
class DimScore(BaseModel):
    label: str
    dimension: str
    score: float
    max_score: float
    breakdown: list[str] = []


class ReportOut(BaseModel):
    session_id: int
    case_id: str
    total_score: float
    level: str
    dims: list[DimScore]
    ai_review: str
    started_at: str
    ended_at: str | None


# ---------- Teacher ----------
class TeacherAnalytics(BaseModel):
    total_sessions: int
    total_students: int
    avg_score: float
    pass_rate: float
    by_case: list[dict[str, Any]]
    by_dim: list[dict[str, Any]]
