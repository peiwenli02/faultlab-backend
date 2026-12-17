"""五维评分规则引擎（纯函数，输入事件账本，输出 score_details）

固定总分 100：
  D1 故障现象识别 15 分
  D2 证据收集     20 分
  D3 推理分析     25 分
  D4 流程与安全   20 分
  D5 修复验证     20 分
"""
from __future__ import annotations
import json
from sqlalchemy.orm import Session

from app.db import models as M


def _load_events(db: Session, session_id: int) -> list[M.SessionEvent]:
    return (
        db.query(M.SessionEvent)
        .filter(M.SessionEvent.session_id == session_id)
        .order_by(M.SessionEvent.seq)
        .all()
    )


def _ev_count(events: list[M.SessionEvent], *types: str) -> int:
    return sum(1 for e in events if e.event_type in types)


def _ev_first_ts(events: list[M.SessionEvent], etype: str) -> float | None:
    for e in events:
        if e.event_type == etype:
            return e.created_at.timestamp()
    return None


def compute_scores(db: Session, session_id: int) -> list[M.TrainingScoreDetail]:
    events = _load_events(db, session_id)
    sess = db.get(M.TrainingSession, session_id)
    case = db.get(M.CaseKnowledge, sess.case_id)
    key_ev_ids = json.loads(case.key_evidence_ids)

    checks = _ev_count(events, M.EVT_DEVICE_CHECKED, M.EVT_PLC_SIGNAL_VIEWED)
    evidences = _ev_count(events, M.EVT_EVIDENCE_COLLECTED)
    hypotheses = _ev_count(events, M.EVT_HYPOTHESIS_ADDED, M.EVT_REASON_NODE_ADDED)
    # 复盘模式的 AI 提示不计入（V1.2：复盘训练中可选、不评分）
    ai_hints = sum(
        1 for e in events
        if e.event_type == M.EVT_AI_HINT_REQUESTED
        and (json.loads(e.payload) if e.payload else {}).get("mode") != "review"
    )
    diagnosis = _ev_first_ts(events, M.EVT_DIAGNOSIS_SUBMITTED)
    repaired = _ev_count(events, M.EVT_REPAIR_EXECUTED)
    verified_ok = _ev_count(events, M.EVT_VERIFICATION_PASSED)

    # --------- D1 故障现象识别 (15) ---------
    d1 = 15.0
    breakdown_d1: list[str] = []
    # 每漏一个现象点（以 checks 设备数判断）扣 2 分
    if checks < 2:
        d1 -= 6
        breakdown_d1.append("设备检查覆盖不足，现象识别不全 (-6)")
    d1 = max(0, min(15, d1))

    # --------- D2 证据收集 (20) ---------
    d2 = 20.0
    breakdown_d2: list[str] = []
    if evidences < 2:
        d2 -= 8
        breakdown_d2.append("收集的证据数量过少 (-8)")
    # 过多无关检查
    if checks >= 6:
        d2 -= 4
        breakdown_d2.append("检查过多疑似无关项 (-4)")
    d2 = max(0, min(20, d2))

    # --------- D3 推理分析 (25) ---------
    d3 = 25.0
    breakdown_d3: list[str] = []
    if hypotheses == 0:
        d3 -= 10
        breakdown_d3.append("未提出故障假设 (-10)")
    if diagnosis is None:
        d3 -= 8
        breakdown_d3.append("未提交诊断结论 (-8)")
    if ai_hints >= 3:
        d3 -= 4
        breakdown_d3.append("AI 提示次数较多，独立推理偏弱 (-4)")
    d3 = max(0, min(25, d3))

    # --------- D4 流程与安全 (20) ---------
    d4 = 20.0
    breakdown_d4: list[str] = []
    # 简化：有修复无验证 = 流程不完整
    if repaired > 0 and verified_ok == 0:
        d4 -= 8
        breakdown_d4.append("执行修复但未通过验证 (-8)")
    # 一次修复都没做就结束 = 流程缺失
    if repaired == 0:
        d4 -= 6
        breakdown_d4.append("未执行任何修复操作 (-6)")
    d4 = max(0, min(20, d4))

    # --------- D5 修复验证 (20) ---------
    d5 = 0.0
    breakdown_d5: list[str] = []
    if verified_ok > 0:
        d5 = 20.0
        breakdown_d5.append("修复后通过验证 (+20)")
    elif repaired > 0:
        d5 = 8.0
        breakdown_d5.append("执行了修复但未通过验证 (+8)")
    else:
        d5 = 0.0
        breakdown_d5.append("未执行修复 (-20)")

    # --------- 汇总 ---------
    rows = [
        ("D1", "故障现象识别", d1, 15, breakdown_d1),
        ("D2", "证据收集", d2, 20, breakdown_d2),
        ("D3", "推理分析", d3, 25, breakdown_d3),
        ("D4", "流程与安全", d4, 20, breakdown_d4),
        ("D5", "修复验证", d5, 20, breakdown_d5),
    ]
    details: list[M.TrainingScoreDetail] = []
    for dim, label, score, max_s, breakdown in rows:
        details.append(M.TrainingScoreDetail(
            session_id=session_id,
            dimension=dim,
            label=label,
            score=round(score, 1),
            max_score=float(max_s),
            breakdown=json.dumps(breakdown, ensure_ascii=False),
        ))
    return details


def write_total_score(db: Session, session_id: int, details: list[M.TrainingScoreDetail]) -> float:
    sess = db.get(M.TrainingSession, session_id)
    total = round(sum(d.score for d in details), 1)
    sess.total_score = total
    # 清除旧明细
    db.query(M.TrainingScoreDetail).filter_by(session_id=session_id).delete()
    db.add_all(details)
    db.commit()
    return total


def ai_review_text(db: Session, session_id: int, details: list[M.TrainingScoreDetail]) -> str:
    """生成 AI 教练文字点评（规则引擎降级版，无需调用 LLM）"""
    scores = {d.dimension: d.score for d in details}
    max_scores = {d.dimension: d.max_score for d in details}
    total = sum(scores.values())

    lines: list[str] = []
    if total >= 90:
        lines.append(f"本次训练总分 {total}，表现优秀。你能快速锁定关键证据并形成正确假设，修复验证一次通过。")
    elif total >= 75:
        lines.append(f"本次训练总分 {total}，整体良好。")
    elif total >= 60:
        lines.append(f"本次训练总分 {total}，达到合格水平，仍有提升空间。")
    else:
        lines.append(f"本次训练总分 {total}，建议多观察现象、多收集证据后再做出结论。")

    # 最弱维度建议
    weakest = min(scores, key=lambda k: scores[k] / max_scores[k])
    mapping = {
        "D1": "故障现象识别是排查的起点 —— 养成先观察再动手的习惯，留意 HMI 报警、设备指示灯、PLC 信号等多个入口。",
        "D2": "证据收集要「精准」 —— 优先收集那些与当前假设相关的、对判断有关键影响的证据，避免浪费时间在无关检查上。",
        "D3": "推理分析的关键在于「假设-证据」的联动 —— 每提出一条假设，都要找证据去支撑或证伪。",
        "D4": "排查一定要走完流程 —— 修复后务必做恢复验证，闭环是工业现场最重要的习惯之一。",
        "D5": "修复验证环节直接关系到训练效果 —— 修复后确认设备确实恢复正常，才算真的解决了故障。",
    }
    lines.append("")
    lines.append(f"改进建议（{weakest} 维度）：{mapping.get(weakest, '')}")

    return "\n".join(lines)


def score_to_level(total: float) -> str:
    if total >= 90: return "优秀"
    if total >= 75: return "良好"
    if total >= 60: return "合格"
    return "需加强"
