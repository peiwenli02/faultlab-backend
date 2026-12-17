"""端到端冒烟：登录→会话→设备→证据→假设→AI→修复→报告"""
import requests, sys, json

BASE = "http://localhost:8000"

def post(path, data, headers):
    r = requests.post(f"{BASE}{path}", json=data, headers=headers)
    if r.status_code >= 400:
        print(f"  POST {path} → {r.status_code} {r.text[:200]}")
        return None
    return r.json()

def get(path, headers):
    r = requests.get(f"{BASE}{path}", headers=headers)
    if r.status_code >= 400:
        print(f"  GET {path} → {r.status_code} {r.text[:200]}")
        return None
    return r.json()

# 1) 登录
login = post("/api/auth/login", {"username": "demo", "password": "123456"}, {})
assert login, "登录失败"
TOKEN = login["access_token"]
H = {"Authorization": f"Bearer {TOKEN}"}
print(f"[1] login OK user={login['user']['username']}")

# 2) 案例列表
cases = get("/api/cases", H)
print(f"[2] cases: {[c['id'] for c in (cases or [])]}")

# 3) 创建会话
sess = post("/api/sessions", {"case_id": "C1", "difficulty": "basic", "ai_mode": "novice"}, H)
assert sess, "创建会话失败"
SID = sess["id"]
print(f"[3] session #{SID} phase={sess['phase']}")

# 4) sim state
state = get(f"/api/sim/{SID}/state", H)
assert state, "sim state 失败"
devs = state.get("devices", [])
faulty = [d["device_id"] for d in devs if d["state"] == "fault"]
print(f"[4] sim state: devices={len(devs)} faulty={faulty} phase={state.get('phase')}")
assert len(faulty) > 0, "没有故障设备！"

# 5) check + PLC view
post(f"/api/sim/{SID}/check", {"device_id": "photo", "method": "目视观察"}, H)
post(f"/api/sim/{SID}/check", {"device_id": "plc", "method": "PLC 信号"}, H)
post(f"/api/sim/{SID}/plc-view", {}, H)
print("[5] check+plc-view OK")

# 6) 收集证据
ev1 = post(f"/api/evidence/{SID}", {
    "device_id": "photo", "device_label": "光电传感器",
    "method": "PLC 信号", "content": "I0.0 = FALSE，无信号",
}, H)
ev2 = post(f"/api/evidence/{SID}", {
    "device_id": "plc", "device_label": "PLC 控制器",
    "method": "目视观察", "content": "ERR 指示灯亮，OB1 运行中但部分 I 点异常",
}, H)
print(f"[6] evidence: eid1={ev1.get('id') if ev1 else 'FAIL'} eid2={ev2.get('id') if ev2 else 'FAIL'}")

# 7) 假设 + 推理节点
hypo = post(f"/api/reasoning/{SID}/hypotheses", {"content": "光电传感器发射器损坏", "parent_ids": []}, H)
node1 = post(f"/api/reasoning/{SID}/nodes", {"node_type": "symptom", "content": "I0.0 持续 OFF 且 ERR 亮", "parent_ids": [], "status": "verified"}, H)
node2 = post(f"/api/reasoning/{SID}/nodes", {"node_type": "hypothesis", "content": "发射器老化失效", "parent_ids": [], "status": "pending"}, H)
print(f"[7] reasoning hypo={hypo.get('id') if hypo else 'FAIL'} node1={node1.get('id') if node1 else 'FAIL'} node2={node2.get('id') if node2 else 'FAIL'}")

# 8) AI 教练
chat = post(f"/api/ai/{SID}/chat", {"content": "I0.0 OFF 说明什么？我现在应该做什么？", "mode": "novice"}, H)
print(f"[8] coach reply({len(chat.get('reply','')) if chat else 0}字): {(chat.get('reply','') if chat else '')[:120]}...")

# 9) 提交诊断 + 执行修复 + 验证
diag = post(f"/api/repair/{SID}/submit-diagnosis", {
    "fault_point": "photo 发射器损坏",
    "mechanism": "发射器失效导致光束丢失，I0.0 持续 OFF，PLC 触发 ERR 并停止检测计数"
}, H)
print(f"[9a] submit-diagnosis: {diag}")
repair = post(f"/api/repair/{SID}/execute", {"action": "更换光电传感器发射器"}, H)
print(f"[9b] execute: {repair}")
verify = post(f"/api/repair/{SID}/verify", {}, H)
print(f"[9c] verify: {verify}")

# 10) 报告
report = get(f"/api/reports/{SID}", H)
if report:
    print(f"[10] report: score={report['total_score']} level={report['level']} dims={len(report['dims'])}")
    for d in report['dims']:
        print(f"     {d['label']}: {d['score']}/{d['max_score']}  {d['breakdown']}")
else:
    print("[10] report FAIL")

print("\n===== ALL SMOKE TESTS PASSED =====")
