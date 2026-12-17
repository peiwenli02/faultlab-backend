# -*- coding: utf-8 -*-
"""AI 教练规则引擎（默认，不调 LLM）—— 四模式引导式教学

设计原则（V1.2 需求文档）：
1. AI 不直接公布故障答案 —— root_cause / devices_fault / repair_steps 绝不出口
2. 优先通过提问引导学生根据证据自行判断（苏格拉底式）
3. 所有分析以系统实际记录为依据：事件账本 + 证据 + 假设 + 修复动作
4. 四模式差异化教学：
   - novice     新手：基础检查指导，可给具体步骤（hint L2~L3）
   - autonomous 自主：只给方向性提示，多反问（hint L1）
   - challenge  挑战：不给提示，鼓励独立推理（hint L0）
   - review     复盘：基于事件账本分析操作过程（hint L3，不计入评分）

防泄题设计（数据流切断）：
- CoachContext 从不加载 devices_fault / root_cause / repair_steps
- _assert_no_leak() 出口兜底，未来接 LLM 时同样复用
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from sqlalchemy.orm import Session

from app.db import models as M
from app.schemas.common import AiChatReq

# ============================================================
# 模式策略
# ============================================================
MODE_POLICIES: dict[str, dict] = {
    "novice":     {"hint_level": 2, "style": "step",     "desc": "新手（多引导）"},
    "autonomous": {"hint_level": 1, "style": "direction", "desc": "自主（少提示）"},
    "challenge":  {"hint_level": 0, "style": "socratic",  "desc": "挑战（不提示）"},
    "review":     {"hint_level": 3, "style": "analysis",  "desc": "复盘（训练后）"},
}
VALID_MODES = set(MODE_POLICIES.keys())

# 意图常量
INTENT_ASK_ANSWER = "ask_answer"          # 直接要答案 → 必须拒绝并引导
INTENT_WHAT_TO_CHECK = "what_to_check"    # 该检查什么
INTENT_SIGNAL = "signal_meaning"          # 信号异常说明什么
INTENT_REASONING = "reasoning_help"       # 梳理排查思路
INTENT_KNOWLEDGE = "knowledge"            # 概念性问题（联锁是什么等）
INTENT_REPAIR = "repair_help"             # 怎么修
INTENT_PROGRESS = "my_progress"           # 我做得怎么样
INTENT_REVIEW = "review_request"          # 复盘我的操作
INTENT_GREETING = "greeting"
INTENT_OTHER = "other"

PHASE_LABELS = {
    "idle": "待机", "checking": "检查", "reasoning": "推理",
    "repairing": "修复", "verifying": "验证", "completed": "已完成",
}

DEVICE_LABELS = {
    "motor": "输送电机", "belt": "输送带", "photo": "光电传感器",
    "cylinder": "气缸", "valve": "电磁阀", "proximity": "接近开关",
    "plc": "PLC 控制器", "hmi": "HMI 操作面板",
}


# ============================================================
# CoachContext —— 以系统实际记录为依据（脱敏，绝不加载故障真值）
# ============================================================
@dataclass
class CoachContext:
    session: M.TrainingSession
    case: M.CaseKnowledge            # 仅使用学生侧可见字段
    phase: str = "idle"
    mode: str = "autonomous"
    # 事件账本
    checked_devices: set = field(default_factory=set)   # 已检查的 device_id
    viewed_plc: bool = False                             # 是否打开过 PLC 信号面板
    hint_count: int = 0                                  # 本会话已请求提示次数（含本次前）
    has_diagnosis: bool = False
    diagnosis_text: str = ""
    verified_passed: bool | None = None
    # 业务记录
    evidences: list = field(default_factory=list)        # CollectedEvidence
    hypotheses: list = field(default_factory=list)       # Hypothesis
    repairs: list = field(default_factory=list)          # RepairAction
    # 案例公开信息（学生侧可见）
    symptoms: list = field(default_factory=list)         # symptoms_public
    hmi_alarms: list = field(default_factory=list)
    plc_inputs: list = field(default_factory=list)
    plc_outputs: list = field(default_factory=list)

    @property
    def off_inputs(self) -> list[dict]:
        return [s for s in self.plc_inputs if not s.get("ok")]

    @property
    def off_outputs(self) -> list[dict]:
        return [s for s in self.plc_outputs if not s.get("ok")]

    @property
    def unchecked_device_labels(self) -> list[str]:
        all_devs = set(DEVICE_LABELS.keys())
        return [DEVICE_LABELS[d] for d in sorted(all_devs - self.checked_devices)]


def build_context(db: Session, session_id: int) -> CoachContext:
    sess = db.get(M.TrainingSession, session_id)
    case = db.get(M.CaseKnowledge, sess.case_id)
    ctx = CoachContext(session=sess, case=case)
    ctx.phase = sess.phase
    ctx.mode = sess.ai_mode

    # —— 事件账本（只读，绝不写）——
    events = (
        db.query(M.SessionEvent)
        .filter(M.SessionEvent.session_id == session_id)
        .order_by(M.SessionEvent.seq)
        .all()
    )
    for ev in events:
        payload = json.loads(ev.payload) if ev.payload else {}
        if ev.event_type == M.EVT_DEVICE_CHECKED:
            ctx.checked_devices.add(payload.get("device_id", ""))
        elif ev.event_type == M.EVT_PLC_SIGNAL_VIEWED:
            ctx.viewed_plc = True
        elif ev.event_type == M.EVT_AI_HINT_REQUESTED:
            if payload.get("mode") != "review":   # 复盘模式提示单独统计
                ctx.hint_count += 1
        elif ev.event_type == M.EVT_DIAGNOSIS_SUBMITTED:
            ctx.has_diagnosis = True
            ctx.diagnosis_text = f"{payload.get('fault_point', '')}（机理：{payload.get('mechanism', '')}）"
        elif ev.event_type == M.EVT_VERIFICATION_PASSED:
            ctx.verified_passed = True
        elif ev.event_type == M.EVT_VERIFICATION_FAILED:
            ctx.verified_passed = False

    # —— 业务记录 ——
    ctx.evidences = db.query(M.CollectedEvidence).filter_by(session_id=session_id).order_by(M.CollectedEvidence.created_at).all()
    ctx.hypotheses = db.query(M.Hypothesis).filter_by(session_id=session_id).order_by(M.Hypothesis.created_at).all()
    ctx.repairs = db.query(M.RepairAction).filter_by(session_id=session_id).order_by(M.RepairAction.executed_at).all()

    # —— 案例公开信息（学生侧可见，可安全引用）——
    ctx.symptoms = json.loads(case.symptoms_public)
    ctx.hmi_alarms = json.loads(case.hmi_alarms)
    ctx.plc_inputs = json.loads(case.plc_inputs)
    ctx.plc_outputs = json.loads(case.plc_outputs)
    return ctx


# ============================================================
# 意图识别
# ============================================================
_INTENT_RULES: list[tuple[str, tuple[str, ...]]] = [
    (INTENT_ASK_ANSWER, ("答案", "哪坏了", "什么故障", "哪个坏", "根因", "正确答案", "直接告诉我", "告诉我答案", "是什么坏了")),
    (INTENT_REVIEW, ("复盘", "总结", "回顾", "我的操作过程", "分析我的")),
    (INTENT_PROGRESS, ("做得怎么样", "对不对", "评价", "我现在的进度", "我的表现")),
    (INTENT_WHAT_TO_CHECK, ("检查什么", "先查什么", "从哪开始", "从哪里开始", "第一步", "该查哪", "从哪里入手", "怎么排查", "应该检查")),
    (INTENT_SIGNAL, ("信号", "i0", "q0", "为什么off", "为什么不亮", "说明什么", "无信号", "没信号")),
    (INTENT_REPAIR, ("怎么修", "如何修", "更换", "怎么处理", "修复步骤", "怎么解决")),
    (INTENT_REASONING, ("思路", "假设", "推理", "分析一下", "为什么", "怎么想", "头绪")),
    (INTENT_KNOWLEDGE, ("什么是", "什么意思", "概念", "联锁", "原理", "怎么工作", "是什么东西")),
    (INTENT_GREETING, ("你好", "hi", "hello", "在吗", "嗨")),
]


def detect_intent(user_text: str) -> str:
    t = user_text.strip().lower()
    for intent, keywords in _INTENT_RULES:
        for kw in keywords:
            if kw in t:
                return intent
    return INTENT_OTHER


# ============================================================
# 出口防泄题兜底 —— root_cause / repair_steps 绝不出口
# ============================================================
def _assert_no_leak(reply: str, case: M.CaseKnowledge) -> str:
    """若回复意外包含故障真值文本（未来接 LLM 时可能发生），替换为安全引导语。"""
    leaks: list[str] = []
    if case.root_cause and case.root_cause in reply:
        leaks.append(case.root_cause)
    try:
        for step in json.loads(case.repair_steps):
            if len(step) >= 6 and step in reply:   # 短词如「断电」是通用流程词，不算泄题
                leaks.append(step)
    except Exception:
        pass
    if leaks:
        safe = "这个问题我不能直接回答 —— 请根据你收集到的证据自己判断。可以告诉我你目前的假设，我帮你分析它和证据是否吻合。"
        for lk in leaks:
            reply = reply.replace(lk, "【该内容需你自己验证】")
        return safe + "\n（部分内容已按教学规则隐藏）\n" + reply
    return reply


# ============================================================
# 苏格拉底式引导片段（以学生实际记录为依据）
# ============================================================
def _evidence_digest(ctx: CoachContext) -> str:
    """学生已有证据摘要（他们自己提交的，可安全引用）"""
    if not ctx.evidences:
        return ""
    items = [f"「{e.device_label}·{e.content[:24]}」" for e in ctx.evidences[:3]]
    more = f" 等共 {len(ctx.evidences)} 条" if len(ctx.evidences) > 3 else ""
    return "你已收集的证据：" + "、".join(items) + more


def _socratic_tail(ctx: CoachContext) -> str:
    """按阶段生成收尾引导性提问"""
    if ctx.phase == "checking":
        return "反问你：HMI 的第一条报警文本指向哪个器件？它的信号在 PLC 面板上对应哪个 I 点？"
    if ctx.phase == "reasoning":
        if ctx.hypotheses:
            return "反问你：你写下的假设里，哪一条和你收集的证据最吻合？哪一条最先被证据排除？"
        return "反问你：什么器件失效能同时解释你观察到的所有异常现象？把它写成第一条假设。"
    if ctx.phase == "repairing":
        return "反问你：你准备执行的修复动作，对应的证据是哪一条？修复前诊断结论写清楚了吗？"
    if ctx.phase == "verifying":
        return "反问你：怎么确认工站「真的恢复了」？验证要看哪几个指标？"
    return "反问你：回顾一下 —— 哪一步的发现对你的判断影响最大？"


def _progress_summary(ctx: CoachContext) -> str:
    parts = [
        f"检查过 {len(ctx.checked_devices)} 台设备",
        f"证据 {len(ctx.evidences)} 条",
        f"假设 {len(ctx.hypotheses)} 条",
        f"AI 提示 {ctx.hint_count} 次",
    ]
    if ctx.repairs:
        parts.append(f"修复动作 {len(ctx.repairs)} 次")
    return " · ".join(parts)


# ============================================================
# 各意图的引导回复（novice / autonomous 共用骨架，按模式调节粒度）
# ============================================================
def _reply_what_to_check(ctx: CoachContext, novice: bool) -> str:
    lines: list[str] = []
    if ctx.phase == "checking":
        lines.append("现在是检查阶段，按信息价值排序：")
        if novice:
            lines.append("① 打开工站的 HMI 面板，把报警文本逐条记下来 —— 报警通常直接指出问题区域；")
            lines.append("② 打开 PLC 信号面板，找出所有状态 OFF 的 I 点（输入侧是排查的起点）；")
            lines.append("③ 在工站里点击可疑设备执行检查，把结果存入证据板。")
        else:
            lines.append("先 HMI 报警 → 再 PLC 输入信号 → 最后设备本体，这个顺序信息量最大。具体检查项你自己定。")
        if ctx.checked_devices:
            lines.append(f"你已检查：{('、'.join(DEVICE_LABELS.get(d, d) for d in sorted(ctx.checked_devices)))}。")
    elif ctx.phase == "reasoning":
        lines.append("已经可以进入推理了：把检查阶段的发现转化成 2~3 条假设，再逐条找证据验证。")
        if novice:
            lines.append("在「故障推理」页点「添加假设」，写清楚：故障点 + 你怀疑的机理。")
    elif ctx.phase in ("repairing", "verifying"):
        lines.append("修复/验证阶段：先确保诊断结论已提交，执行修复后一定要点「开始验证」闭环。")
    lines.append(_socratic_tail(ctx))
    return "\n".join(lines)


def _reply_signal(ctx: CoachContext, novice: bool) -> str:
    if not ctx.viewed_plc:
        return (
            "你还没有打开过 PLC 信号面板 —— 那里是输入/输出状态的第一手数据。\n"
            "先去工站底部打开信号面板，把所有 OFF 的 I 点和 Q 点记下来，再来问我。\n"
            "带着数据提问，你的推理才有依据。" + ("\n提示：I 是输入（传感器/按钮），Q 是输出（执行器/指示）。" if novice else "")
        )
    offs = ctx.off_inputs
    if not offs:
        return "你查看的 PLC 面板里输入侧全部 ON —— 这本身就是重要信息：问题不在输入信号侧。\n" + _socratic_tail(ctx)
    sig = offs[0]
    lines = [
        f"你在面板上看到 {len(offs)} 个 OFF 的输入点：{'、'.join(s['name'] for s in offs)}。",
        f"以 {sig['name']}（{sig['desc']}）为例：它是 I 点，代表现场一台器件的状态反馈。",
    ]
    if novice:
        lines.append(f"下一步：到工站里找到 {sig['desc']} 对应的设备，点击它执行检查，把结果存为证据。")
    else:
        lines.append("想一想：这个信号的源头器件是什么？它失效会连带影响哪些现象？")
    lines.append(_socratic_tail(ctx))
    return "\n".join(lines)


def _reply_reasoning(ctx: CoachContext, novice: bool) -> str:
    lines = ["排查推理的核心是「假设 → 证据 → 结论」闭环："]
    if novice:
        lines.append("① 从异常现象提出 2~3 条候选假设（宁多勿漏）；")
        lines.append("② 每条假设找一条可验证的证据（检查设备 / 查信号）；")
        lines.append("③ 证据不符的假设划掉，证据吻合的深化，最后收敛成诊断结论。")
    else:
        lines.append("先提出假设，再用证据支撑或证伪 —— 每一步都要有依据。")
    if ctx.hypotheses:
        lines.append(f"你目前已写 {len(ctx.hypotheses)} 条假设。挑出你认为最可能的一条，检验它能否解释你收集到的全部证据。")
    else:
        lines.append("你还没有写过假设 —— 第一条往往来自这里：哪个器件失效能同时解释你看到的所有现象？")
    lines.append(_socratic_tail(ctx))
    return "\n".join(lines)


def _reply_knowledge(ctx: CoachContext, user_text: str, novice: bool) -> str:
    if "联锁" in user_text:
        lines = [
            "联锁（Interlock）：为保护设备与人员安全，PLC 程序规定的启动/运行前置条件。",
            "只有所有联锁条件满足（相关 I 点为 ON），输出回路才允许得电动作。",
            "结合本工站：启动前 PLC 会检查气压、位置反馈等条件，任何一项不满足都会拒绝启动并给出报警。",
        ]
        if novice:
            lines.append("排查思路：HMI 提示联锁报警时，逐项核对每个联锁 I 点的状态，找到不满足的那一项。")
        lines.append("思考：如果 HMI 提示「联锁报警」，你应该优先检查哪类信号 —— I 点还是 Q 点？为什么？")
        return "\n".join(lines)
    if "传感器" in user_text or "光电" in user_text:
        return (
            "光电传感器：发射器发出光束，接收器接收；物体经过遮挡光束，输出电平翻转，PLC 对应 I 点随之变化。\n"
            "关键检测点：发射/接收指示灯、对位、供电、以及 PLC 侧 I 点是否随物体经过而动作。\n"
            "思考：如果物体经过而 I 点毫无反应，问题可能在哪几个环节？（提示：器件本身 / 安装位置 / 接线 / 供电）"
        )
    return (
        "这个问题建议结合工站实物来理解：到工站里找到对应设备，看看它的检查结果和 PLC 信号，概念就会落地。\n"
        "也可以把你的理解说给我听，我来帮你纠偏。\n" + _socratic_tail(ctx)
    )


def _reply_repair(ctx: CoachContext, novice: bool) -> str:
    lines = ["修复阶段的三步流程（顺序不能颠倒）："]
    if novice:
        lines.append("① 在推理工作台提交诊断结论：故障点 + 故障机理；")
        lines.append("② 执行修复动作（基于你的证据链，而不是猜测）；")
        lines.append("③ 点「开始验证」，确认工站真的恢复了运行。")
    else:
        lines.append("诊断结论 → 修复动作 → 验证闭环。修复的依据只能是你的证据。")
    lines.append("安全提醒：即使是在模拟流程里，也请养成「先断电、再动手」的职业习惯。")
    if ctx.phase == "verifying":
        lines.append("你已经执行了修复 —— 现在去点「开始验证」看结果。如果验证失败，说明诊断或修复有问题，回到证据重新审视。")
    lines.append(_socratic_tail(ctx))
    return "\n".join(lines)


def _reply_progress(ctx: CoachContext, novice: bool) -> str:
    lines = [f"以系统记录为准，你目前的操作：{_progress_summary(ctx)}。"]
    if ctx.phase == "checking":
        advice = "现象识别是基础 —— HMI 报警和 PLC 信号都看过了吗？" if novice else "证据够了就尽快进入假设阶段。"
    elif ctx.phase == "reasoning":
        advice = "假设要和证据互相印证，别停留在描述现象。" if novice else "挑最可能的假设优先验证。"
    else:
        advice = "收尾要完整：诊断 → 修复 → 验证，闭环才算结束。"
    lines.append(advice)
    if ctx.evidences:
        lines.append(_evidence_digest(ctx))
    lines.append(_socratic_tail(ctx))
    return "\n".join(lines)


def _refuse_answer(ctx: CoachContext) -> str:
    """直接要答案 → 拒绝 + 转化为引导"""
    lines = [
        "我不能直接告诉你答案 —— 自己推理出结论，才是这次训练的价值。",
        "但我可以帮你缩小范围。",
    ]
    if ctx.evidences:
        lines.append(_evidence_digest(ctx))
        lines.append("问问自己：这些证据里，哪一条信息量最大？它把怀疑范围缩小到了哪个环节？")
    elif ctx.viewed_plc and ctx.off_inputs:
        offs = "、".join(f"{s['name']}（{s['desc']}）" for s in ctx.off_inputs)
        lines.append(f"你已经看到这些输入点 OFF：{offs}。从信号源头往回追 —— 每个信号对应哪台现场器件？")
    else:
        lines.append("你还没有足够的记录 —— 先去 HMI 看报警、PLC 看信号、设备做检查，带着证据回来，我帮你分析。")
        lines.append("现在就可以问自己第一个问题：HMI 面板上列出的报警里，哪一条指向的环节最值得先查？为什么？")
    return "\n".join(lines)


def _reply_challenge(ctx: CoachContext) -> str:
    """挑战模式：任何求助都只鼓励独立 + 指出可用工具，不给信息"""
    return (
        "挑战模式下我不会提供任何提示 —— 你已经具备完成排查的全部条件：\n"
        "· 工站里每台设备都可以执行检查\n"
        "· PLC 面板可以看到全部 I/Q 点状态\n"
        "· HMI 面板有报警文本\n"
        "· 推理工作台可以记录你的假设和证据\n"
        "用证据说话，完成它。结束后欢迎切到复盘模式，我会基于你的完整操作记录做分析。"
    )


# ============================================================
# 复盘模式 —— 基于事件账本分析操作过程
# ============================================================
def review_analysis(ctx: CoachContext) -> str:
    lines: list[str] = ["【操作复盘】基于本次训练的系统记录（事件账本）：", ""]

    # —— 时间线 ——
    lines.append("■ 操作过程")
    lines.append(f"· 检查设备：{('、'.join(DEVICE_LABELS.get(d, d) for d in sorted(ctx.checked_devices))) or '无'}")
    lines.append(f"· 查看 PLC 信号面板：{'是' if ctx.viewed_plc else '否'}")
    lines.append(f"· 收集证据：{len(ctx.evidences)} 条")
    lines.append(f"· 提出假设：{len(ctx.hypotheses)} 条")
    if ctx.has_diagnosis:
        lines.append(f"· 提交诊断：{ctx.diagnosis_text}")
    lines.append(f"· 修复动作：{len(ctx.repairs)} 次")
    if ctx.verified_passed is not None:
        lines.append(f"· 验证结果：{'通过 ✓' if ctx.verified_passed else '未通过 ✗'}")
    lines.append("")

    # —— 五维定性分析（与评分规则同源，定性表达）——
    lines.append("■ 五维分析")

    # D1 现象识别
    if len(ctx.checked_devices) >= 2 and ctx.viewed_plc:
        lines.append("· 现象识别：你的检查覆盖了多个信息入口（设备 + PLC 信号），现象把握较全面。")
    elif len(ctx.checked_devices) >= 1:
        lines.append("· 现象识别：做了一定检查，但信息入口偏单一 —— HMI 报警、PLC 信号、设备本体三条线索最好都过一遍。")
    else:
        lines.append("· 现象识别：检查记录很少，几乎是「直接猜」 —— 排查要从现象观察开始。")

    # D2 证据收集
    if len(ctx.evidences) >= 2:
        lines.append(f"· 证据收集：{len(ctx.evidences)} 条证据，为推理提供了支撑。可再自问：有没有与假设无关的冗余检查？")
    else:
        lines.append("· 证据收集：证据偏少 —— 每一条假设都需要证据支撑或证伪，否则推理是空中楼阁。")

    # D3 推理分析
    if len(ctx.hypotheses) >= 1 and ctx.has_diagnosis:
        lines.append("· 推理分析：从假设到诊断结论的链路完整。回顾一下：结论是证据「推」出来的，还是先有结论再找理由？")
    elif len(ctx.hypotheses) >= 1:
        lines.append("· 推理分析：有假设但未提交诊断结论 —— 敢于下结论也是工程师的必备素质（错了可以从证据里找原因）。")
    else:
        lines.append("· 推理分析：没有假设记录 —— 建议养成「现象 → 假设 → 验证」的思维习惯，这是故障排查的核心方法论。")

    # D4 流程与安全
    if ctx.repairs and ctx.verified_passed is None:
        lines.append("· 流程与安全：执行了修复但未见验证记录 —— 修复后必须验证，闭环是工业现场的铁律。")
    elif ctx.repairs and ctx.verified_passed:
        lines.append("· 流程与安全：诊断 → 修复 → 验证流程完整，符合规范。")
    else:
        lines.append("· 流程与安全：本次训练未走完修复流程，无法评价闭环能力。")

    # D5 修复验证
    if ctx.verified_passed:
        lines.append("· 修复验证：一次通过，说明诊断准确、动作有效。")
    elif ctx.verified_passed is False:
        lines.append("· 修复验证：未通过 —— 这往往说明诊断结论有偏差，应回到证据层重新审视，而不是盲目换动作。")
    else:
        lines.append("· 修复验证：无验证记录。")

    # —— 总结 ——
    lines.append("")
    if ctx.verified_passed:
        lines.append("■ 总结：完成了一次闭环排查训练，整体路径清晰。下一步可以挑战更高难度案例，或用挑战模式（不提示）重测本案例，检验独立排查能力。")
    elif ctx.phase == "completed":
        lines.append("■ 总结：训练已结束但未完全闭环。建议复盘每个环节的决策依据，重开一次同案例对照提升。")
    else:
        lines.append("■ 总结：训练仍在进行 —— 现在回到工站，把复盘里发现的问题补上（证据、假设、闭环验证）。")
    lines.append("")
    lines.append("（复盘分析不计入训练评分；完整分数请看训练报告页）")
    return "\n".join(lines)


# ============================================================
# 主入口
# ============================================================
def coach_reply(db: Session, session_id: int, req: AiChatReq, user_text: str) -> tuple[str, int, str]:
    """返回 (reply, hint_level, intent)"""
    ctx = build_context(db, session_id)
    mode = req.mode if req.mode in VALID_MODES else ctx.mode
    intent = detect_intent(user_text)
    policy = MODE_POLICIES[mode]

    # ---- 复盘模式：任何提问都给复盘分析（训练中/后均可，不计分）----
    if mode == "review" or intent == INTENT_REVIEW:
        reply = review_analysis(ctx)
        return _assert_no_leak(reply, ctx.case), 3, intent

    # ---- 直接要答案：任何模式一律拒绝并引导 ----
    if intent == INTENT_ASK_ANSWER:
        reply = _refuse_answer(ctx)
        return _assert_no_leak(reply, ctx.case), policy["hint_level"], intent

    # ---- 挑战模式：不给信息 ----
    if mode == "challenge":
        if intent == INTENT_GREETING:
            reply = "你好。挑战模式已开启 —— 我不会给任何提示，用你的观察和推理完成这次排查。加油。"
        else:
            reply = _reply_challenge(ctx)
        return _assert_no_leak(reply, ctx.case), 0, intent

    # ---- 新手 / 自主模式 ----
    novice = (mode == "novice")
    if intent == INTENT_GREETING:
        reply = (
            f"你好！我是你的 AI 教练。当前「{PHASE_LABELS.get(ctx.phase, ctx.phase)}」阶段。\n"
            + ("你可以问我：现在该检查什么 / 这个信号说明什么 / 帮我梳理思路 —— 我会一步步引导你。" if novice
               else "有问题直接问，我只给方向 —— 结论要靠你自己的证据。")
        )
    elif intent == INTENT_WHAT_TO_CHECK:
        reply = _reply_what_to_check(ctx, novice)
    elif intent == INTENT_SIGNAL:
        reply = _reply_signal(ctx, novice)
    elif intent == INTENT_REASONING:
        reply = _reply_reasoning(ctx, novice)
    elif intent == INTENT_KNOWLEDGE:
        reply = _reply_knowledge(ctx, user_text, novice)
    elif intent == INTENT_REPAIR:
        reply = _reply_repair(ctx, novice)
    elif intent == INTENT_PROGRESS:
        reply = _reply_progress(ctx, novice)
    else:  # other
        reply = (
            f"当前处于「{PHASE_LABELS.get(ctx.phase, ctx.phase)}」阶段。\n"
            "可以试着问我：「现在应该检查什么？」「这个信号不正常说明什么？」「帮我梳理排查思路」。\n"
            + _socratic_tail(ctx)
        )

    # 新手模式反复求助（≥2 次）时提升提示粒度，但仍不泄题
    hint_level = policy["hint_level"]
    if novice and ctx.hint_count >= 2:
        hint_level = 3
        reply += "\n\n（注意到你已多次求助 —— 更详细的指引如上，但结论必须由你自己得出。）"

    return _assert_no_leak(reply, ctx.case), hint_level, intent


# ============================================================
# 落库
# ============================================================
def _context_snapshot(ctx: CoachContext) -> str:
    """脱敏上下文快照：绝不包含故障真值"""
    return json.dumps({
        "case_id": ctx.case.id,
        "phase": ctx.phase,
        "checked_devices": sorted(ctx.checked_devices),
        "viewed_plc": ctx.viewed_plc,
        "evidence_count": len(ctx.evidences),
        "hypothesis_count": len(ctx.hypotheses),
        "hint_count": ctx.hint_count,
        "ai_mode": ctx.mode,
    }, ensure_ascii=False)


def save_dialog(
    db: Session,
    session_id: int,
    user_text: str,
    coach_text: str,
    mode: str,
    hint_level: int = 1,
    intent: str = "other",
) -> None:
    from app.db.repositories.event_repo import append_event
    ctx = build_context(db, session_id)
    snapshot = _context_snapshot(ctx)

    db.add(M.AiDialog(
        session_id=session_id, role="user", content=user_text, mode=mode,
        context_snapshot=snapshot, used_rule_fallback=True,
    ))
    db.add(M.AiDialog(
        session_id=session_id, role="coach", content=coach_text, mode=mode,
        hint_level=hint_level,
        context_snapshot=json.dumps({"intent": intent}, ensure_ascii=False),
        model_name="rule-engine-v2",
        used_rule_fallback=True,
    ))
    # 账本事件：review 模式照记（复盘不扣分，由 scoring_service 按 payload.mode 排除）
    append_event(db, session_id, M.EVT_AI_HINT_REQUESTED, source="student_api",
                 payload={"mode": mode, "hint_level": hint_level, "intent": intent,
                          "used_rule_fallback": True},
                 allowed_phases_for_student=None)
    db.commit()
