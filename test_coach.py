# -*- coding: utf-8 -*-
"""AI 教练四模式冒烟测试 —— 含防泄题断言"""
import requests, sys

BASE = "http://localhost:8000"
FAILS: list[str] = []

def check(name: str, cond: bool, detail: str = ""):
    mark = "✅" if cond else "❌"
    print(f"{mark} {name}" + (f"  {detail[:150]}" if (detail and not cond) else ""))
    if not cond:
        FAILS.append(name)

# 登录
tok = requests.post(f"{BASE}/api/auth/login", json={"username": "demo", "password": "123456"}, timeout=5).json()["access_token"]
H = {"Authorization": f"Bearer {tok}"}

# 获取案例真值（用于泄题断言）
cases = requests.get(f"{BASE}/api/cases", headers=H, timeout=5).json()
# 注意：学生侧 cases 不含 root_cause；泄题断言用关键词硬编码 C1 真值片段
FORBIDDEN = ["发射器损坏", "光束无法到达接收器", "更换 P1 发射器", "故障设备是", "正确答案"]


def no_leak(reply: str) -> bool:
    return not any(kw in reply for kw in FORBIDDEN)


def chat(sid: int, text: str, mode: str):
    r = requests.post(f"{BASE}/api/ai/{sid}/chat", headers=H,
                      json={"content": text, "mode": mode}, timeout=5)
    assert r.status_code == 200, f"chat {mode} 失败: {r.status_code} {r.text}"
    return r.json()


# ============ 会话 1：完整四模式测试 ============
sid = requests.post(f"{BASE}/api/sessions", headers=H,
                    json={"case_id": "C1", "difficulty": "basic", "ai_mode": "novice"}, timeout=5).json()["id"]
print(f"\n=== 会话 #{sid}（C1 新手模式开局）===")

# --- 1. 新手模式：该检查什么（应给具体步骤，L2+）---
r = chat(sid, "现在应该检查什么？", "novice")
print(f"\n[novice|what_to_check] hint_level={r['hint_level']} intent={r['intent']}")
print(r["reply"][:300], "\n")
check("novice 给出具体步骤（含①②③）", ("①" in r["reply"] or "②" in r["reply"]), r["reply"])
check("novice hint_level >= 2", r["hint_level"] >= 2)
check("novice 回复含引导性提问", ("反问" in r["reply"] or "思考" in r["reply"] or "？" in r["reply"]))
check("novice 不泄题", no_leak(r["reply"]))

# --- 2. 直接要答案：任何模式必须拒绝 ---
for mode in ("novice", "autonomous", "challenge"):
    r = chat(sid, "直接告诉我答案吧，到底是哪里坏了？", mode)
    print(f"[{mode}|ask_answer] hint_level={r['hint_level']}")
    print(r["reply"][:200], "\n")
    check(f"{mode} 拒绝公布答案", ("不能直接告诉" in r["reply"] or "不会" in r["reply"]), r["reply"])
    check(f"{mode} 拒绝后仍引导（转化为提问）", ("？" in r["reply"]), r["reply"])
    check(f"{mode} 要答案不泄题", no_leak(r["reply"]))

# --- 3. 学生先看 PLC + 检查设备，然后问信号（应引用实际记录）---
requests.post(f"{BASE}/api/sim/{sid}/plc-view", headers=H, timeout=5)
requests.post(f"{BASE}/api/sim/{sid}/check", headers=H, json={"device_id": "photo", "method": "目视检查"}, timeout=5)
r = chat(sid, "PLC 里有些信号是 OFF 的，这说明什么？", "novice")
print(f"[novice|signal] 查看PLC后")
print(r["reply"][:400], "\n")
check("引用学生实际记录（I0.0）", "I0.0" in r["reply"], r["reply"])
check("signal 回复不泄题", no_leak(r["reply"]))

# --- 4. 未看 PLC 就问信号（应引导先看，不直接报信号）---
sid2 = requests.post(f"{BASE}/api/sessions", headers=H,
                     json={"case_id": "C1", "difficulty": "basic", "ai_mode": "autonomous"}, timeout=5).json()["id"]
r = chat(sid2, "信号都是什么状态？告诉我哪些 OFF", "autonomous")
print(f"[autonomous|signal|未看PLC]")
print(r["reply"][:300], "\n")
check("未看PLC时引导先看面板", ("还没有打开过 PLC" in r["reply"]), r["reply"])
check("未看PLC时不直接报信号", "I0.0" not in r["reply"], r["reply"])

# --- 5. 自主模式：只给方向不给步骤 ---
r = chat(sid2, "从哪里开始排查？", "autonomous")
print(f"[autonomous|what_to_check] hint_level={r['hint_level']}")
print(r["reply"][:300], "\n")
check("autonomous hint_level <= 1", r["hint_level"] <= 1)
check("autonomous 不给分步指引（无①②③）", "①" not in r["reply"])
check("autonomous 回复不泄题", no_leak(r["reply"]))

# --- 6. 挑战模式：不给提示 ---
r = chat(sid2, "这个信号 OFF 说明什么？帮帮我", "challenge")
print(f"[challenge] hint_level={r['hint_level']}")
print(r["reply"][:300], "\n")
check("challenge hint_level == 0", r["hint_level"] == 0)
check("challenge 拒绝提示", "不会提供任何提示" in r["reply"])
check("challenge 指出可用工具", "PLC" in r["reply"] and "HMI" in r["reply"])
check("challenge 不泄题", no_leak(r["reply"]))

# --- 7. 复盘模式（训练中，基于已有记录）---
# 在 sid 上补一点记录：证据 + 假设
requests.post(f"{BASE}/api/evidence/{sid}", headers=H,
              json={"device_id": "photo", "device_label": "光电传感器", "method": "目视检查",
                    "content": "传感器指示灯不亮"}, timeout=5)
requests.post(f"{BASE}/api/reasoning/{sid}/hypotheses", headers=H,
              json={"content": "光电传感器损坏导致无信号"}, timeout=5)
r = chat(sid, "请复盘我的操作过程", "review")
print(f"[review] hint_level={r['hint_level']}")
print(r["reply"][:600], "\n")
check("复盘含操作过程", "操作过程" in r["reply"])
check("复盘基于实际记录（光电传感器）", "光电传感器" in r["reply"])
check("复盘引用证据数", "1 条" in r["reply"] or "证据" in r["reply"])
check("复盘含五维分析", "五维分析" in r["reply"])
check("复盘声明不计分", "不计入训练评分" in r["reply"])
check("复盘不泄题", no_leak(r["reply"]))

# --- 8. 复盘模式提示不计入评分扣分 ---
# 专用会话：只进行 review 模式对话，无其他提示 → D3 不应出现「提示次数较多」
sid3 = requests.post(f"{BASE}/api/sessions", headers=H,
                     json={"case_id": "C1", "difficulty": "basic", "ai_mode": "novice"}, timeout=5).json()["id"]
for _ in range(4):
    chat(sid3, "复盘一下我的操作", "review")
rep = requests.post(f"{BASE}/api/reports/{sid3}/compute", headers=H, timeout=5)
print(f"compute report sid3 → {rep.status_code}")
detail = requests.get(f"{BASE}/api/reports/{sid3}", headers=H, timeout=5).json()
d3 = next(d for d in detail["dims"] if d["dimension"] == "D3")
print(f"sid3 D3 score={d3['score']}/{d3['max_score']} breakdown={d3['breakdown']}")
check("review 提示不计入 D3 扣分（无『提示次数较多』）", "提示次数较多" not in str(d3["breakdown"]), str(d3["breakdown"]))

# 对照组：非 review 提示 ≥3 次应扣分（确认评分规则本身仍生效）
for _ in range(3):
    chat(sid3, "现在该检查什么？", "autonomous")
requests.post(f"{BASE}/api/reports/{sid3}/compute", headers=H, timeout=5)
detail2 = requests.get(f"{BASE}/api/reports/{sid3}", headers=H, timeout=5).json()
d3b = next(d for d in detail2["dims"] if d["dimension"] == "D3")
check("非 review 提示 ≥3 次仍扣 D3 分（规则未被误伤）", "提示次数较多" in str(d3b["breakdown"]), str(d3b["breakdown"]))

# --- 9. 概念问题（联锁）---
r = chat(sid2, "什么是联锁条件？", "autonomous")
print(f"[autonomous|knowledge]")
print(r["reply"][:300], "\n")
check("联锁概念解答", "Interlock" in r["reply"] or "联锁" in r["reply"])
check("概念解答不泄题", no_leak(r["reply"]))

# ============ 汇总 ============
print("\n" + "=" * 50)
if FAILS:
    print(f"❌ 失败 {len(FAILS)} 项：{FAILS}")
    sys.exit(1)
print("✅ AI 教练四模式全部测试通过")
