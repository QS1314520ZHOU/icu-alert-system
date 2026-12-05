#!/usr/bin/env python3
"""ICU Alert System API test suite - runs against BASE_URL (default 127.0.0.1:8000)."""
from __future__ import annotations
import json, os, sys, traceback
import urllib.request, urllib.error
from dataclasses import dataclass, field

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
PID = os.environ.get("TEST_PATIENT_ID", "")

@dataclass
class Case:
    id: str
    module: str
    title: str
    method: str = "GET"
    path: str = ""
    body: dict | None = None
    expect_status: tuple[int, ...] = (200,)
    # custom assert: fn(data: dict) -> str | None (None=pass, str=fail reason)
    assert_fn: object = None

results: list[dict] = []

def req(method: str, path: str, body=None, timeout=20):
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            raw = resp.read()
            try:
                return resp.status, json.loads(raw)
            except Exception:
                return resp.status, {"_raw": raw[:200].decode("utf-8", "replace")}
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"_raw": raw[:200].decode("utf-8", "replace")}
    except Exception as e:
        return 0, {"_err": str(e)}

def run_case(c: Case):
    status, data = req(c.method, c.path, c.body)
    reasons = []
    if status not in c.expect_status:
        reasons.append(f"status={status} expect={c.expect_status} body={str(data)[:180]}")
    if not reasons and c.assert_fn:
        try:
            msg = c.assert_fn(data)
            if msg:
                reasons.append(msg)
        except Exception as e:
            reasons.append(f"assert exception: {e}")
    ok = not reasons
    row = {"id": c.id, "module": c.module, "title": c.title, "ok": ok, "status": status, "reason": "; ".join(reasons)}
    results.append(row)
    print(("PASS" if ok else "FAIL"), c.id, c.module, c.title, ("| " + row["reason"]) if reasons else "")
    return ok

# ---------- asserts ----------
def _dig(d, *keys, default=None):
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(k, default)
        if cur is default:
            return default
    return cur

def a_health(d):
    if d.get("status") not in ("ok", "degraded"):
        return f"status={d.get('status')}"
    mongo = _dig(d, "components", "mongo", "status")
    if mongo != "ok":
        return f"mongo={mongo}"
    redis = _dig(d, "components", "redis", "status")
    if redis != "ok":
        return f"redis={redis}"
    return None

def a_patients_list(d):
    rows = d.get("patients") or d.get("data") or []
    if not isinstance(rows, list):
        return "patients not list"
    if not rows:
        return "empty patients"
    names = [str(r.get("name") or "") for r in rows]
    if PID and not any(r.get("_id") == PID for r in rows):
        # id may be str
        if not any(str(r.get("_id")) == PID for r in rows):
            return f"TEST patient not in list ids sample={ [r.get('_id') for r in rows[:3]] }"
    return None

def a_priority(d):
    rows = d.get("data") or d.get("priority") or []
    if not isinstance(rows, list):
        return f"unexpected shape keys={list(d)[:8]}"
    return None

def a_clinical_summary(d):
    data = d.get("data") or d
    tp = data.get("top_problems") or []
    if not isinstance(tp, list) or not tp:
        return "top_problems empty"
    ev = tp[0].get("evidence") or []
    if not ev:
        return "evidence empty"
    # Chinese preferred for known keys
    joined = " ".join(str(x) for x in ev)
    if any(x in joined for x in ["sepsis_hour1", "deterioration_probability", "integrated_risk "]):
        return f"raw english keys still in evidence: {joined[:80]}"
    return None

def a_alerts(d):
    rows = d.get("records") or d.get("alerts") or d.get("data") or []
    if not isinstance(rows, list):
        return f"shape={list(d)[:8]}"
    return None

def a_similar(d):
    rev = d.get("review") or d
    summ = rev.get("summary") or {}
    mc = summ.get("matched_cases")
    if not isinstance(mc, int):
        return f"matched_cases={mc!r}"
    cases = rev.get("cases") or []
    if mc > 0 and not cases:
        return "matched_cases>0 but cases empty"
    if cases:
        c0 = cases[0]
        for k in ("patient_name", "similarity_score", "outcome"):
            if k not in c0:
                return f"case missing {k}; keys={list(c0)[:12]}"
    insight = rev.get("historical_case_insight")
    if not isinstance(insight, dict):
        return "historical_case_insight missing"
    return None

def a_risk(d):
    if "calculable" not in d:
        return f"missing calculable; keys={list(d)[:12]}"
    if "prediction_source" not in d and "risk_level" not in d:
        return "missing prediction_source/risk_level"
    hps = d.get("horizon_probabilities") or []
    for hp in hps:
        if hp.get("hours") is None and hp.get("horizon_hours") is None and hp.get("horizon") is None:
            return f"horizon entry missing hours field: {hp}"
    return None

def a_integrated(d):
    if d.get("error"):
        return f"error={d.get('error')}"
    # report may be null if no data - not a hard fail for empty DB
    if "report" not in d and "code" not in d:
        return f"keys={list(d)[:10]}"
    return None

def a_causal(d):
    if d.get("code") not in (0, None):
        return f"code={d.get('code')}"
    a = d.get("analysis") or d.get("data") or {}
    if not a:
        return "analysis empty"
    has = any(k in a for k in ("ate", "att", "candidate_causes", "finding_key"))
    if not has:
        return f"analysis keys={list(a)[:12]}"
    if a.get("candidate_causes") is None and a.get("ate") is None:
        return "no ate and no candidate_causes"
    return None

def a_whatif(d):
    if d.get("code") not in (0, None) and not d.get("simulation"):
        return f"code={d.get('code')} msg={d.get('message')}"
    sim = d.get("simulation")
    if not isinstance(sim, dict):
        return f"simulation={type(sim)}"
    for k in ("response_curve", "current_state", "delta"):
        if k not in sim:
            return f"missing {k}; keys={list(sim)[:15]}"
    return None

def a_knowledge_docs(d):
    docs = d.get("documents") or []
    if not isinstance(docs, list):
        return "documents not list"
    if not docs:
        return "no documents"  # hard fail - package should ship knowledge
    # chunk_count field present on docs
    missing = sum(1 for x in docs if "chunk_count" not in x and "document_count" not in x)
    if missing == len(docs):
        return "all docs missing chunk_count"
    return None

def a_reasoning(d):
    if d.get("code") not in (0, None) and not d.get("plan"):
        return f"code={d.get('code')}"
    plan = d.get("plan")
    if plan is None:
        return "plan null (may degrade)"
    return None

def a_forecast(d):
    if "series" not in d and "points" not in d and d.get("code") not in (0, None):
        return f"keys={list(d)[:10]}"
    return None

def a_handoff(d):
    return None  # any 200 ok

def a_runtime(d):
    return None

def a_200(d):
    return None

# ---------- resolve patient id ----------
if not PID:
    st, d = req("GET", "/api/patients?patient_scope=in_dept&limit=5")
    rows = (d or {}).get("patients") or []
    if rows:
        PID = str(rows[0].get("_id"))
    else:
        print("FATAL: no test patient; seed first")
        sys.exit(2)
print("TEST_PATIENT_ID=", PID)

cases = [
    Case("S01", "冒烟", "健康检查", path="/health", assert_fn=a_health),
    Case("S02", "冒烟", "首页HTML", path="/", assert_fn=a_200),
    Case("S03", "冒烟", "vite.svg", path="/vite.svg", assert_fn=a_200),
    Case("S04", "冒烟", "患者总览页", path="/patients", assert_fn=a_200),

    Case("P01", "患者列表", "在科患者", path=f"/api/patients?patient_scope=in_dept&limit=20", assert_fn=a_patients_list),
    Case("P02", "患者列表", "全部患者", path="/api/patients?limit=20", assert_fn=a_patients_list),
    Case("P03", "患者列表", "优先级列表", path="/api/patients/priority?patient_scope=in_dept&limit=10", assert_fn=a_priority),
    Case("P04", "患者列表", "科室列表", path="/api/departments", assert_fn=a_200),

    Case("O01", "病情总览", "患者详情", path=f"/api/patients/{PID}", assert_fn=a_200),
    Case("O02", "病情总览", "临床摘要", path=f"/api/patients/{PID}/clinical-summary", assert_fn=a_clinical_summary),
    Case("O03", "病情总览", "患者预警", path=f"/api/patients/{PID}/alerts", assert_fn=a_alerts),
    Case("O04", "病情总览", "床旁卡", path=f"/api/patients/{PID}/bedcard", assert_fn=a_200),
    Case("O05", "病情总览", "生命体征", path=f"/api/patients/{PID}/vitals", assert_fn=a_200),
    Case("O06", "病情总览", "体征趋势24h", path=f"/api/patients/{PID}/vitals/trend?window=24h", assert_fn=a_200),
    Case("O07", "病情总览", "体征预测", path=f"/api/patients/{PID}/vitals/forecast?horizon_hours=6", assert_fn=a_forecast),

    Case("M01", "实时监测", "趋势6h", path=f"/api/patients/{PID}/vitals/trend?window=6h", assert_fn=a_200),
    Case("M02", "实时监测", "趋势48h", path=f"/api/patients/{PID}/vitals/trend?window=48h", assert_fn=a_200),

    Case("T01", "治疗护理", "脓毒症Bundle", path=f"/api/patients/{PID}/sepsis-bundle-status", assert_fn=a_200),
    Case("T02", "治疗护理", "撤机状态", path=f"/api/patients/{PID}/weaning-status", assert_fn=a_200),

    Case("A01", "临床预警", "最近预警", path="/api/alerts/recent?limit=50&patient_scope=in_dept", assert_fn=a_alerts),
    Case("A02", "临床预警", "患者预警", path=f"/api/patients/{PID}/alerts", assert_fn=a_alerts),

    Case("R01", "风险预测", "risk-forecast", path=f"/api/ai/risk-forecast/{PID}", assert_fn=a_risk),
    Case("R02", "风险预测", "轨迹预测公开配置", path="/api/runtime/public-config/trajectory", assert_fn=a_200),

    Case("I01", "综合风险", "integrated-risk", path=f"/api/ai/integrated-risk/{PID}", assert_fn=a_integrated),
    Case("I02", "综合风险", "clinical-reasoning", path=f"/api/ai/clinical-reasoning/{PID}", assert_fn=a_reasoning),
    Case("I03", "综合风险", "proactive-management", path=f"/api/ai/proactive-management/{PID}", assert_fn=a_200),

    Case("D01", "专项决策", "lab-summary", path=f"/api/ai/lab-summary/{PID}", assert_fn=a_200),
    Case("D02", "专项决策", "rule-recommendations", path=f"/api/ai/rule-recommendations/{PID}", assert_fn=a_200),
    Case("D03", "专项决策", "metabolic-phase", path=f"/api/ai/metabolic-phase/{PID}", assert_fn=a_200),
    Case("D04", "专项决策", "pics-risk", path=f"/api/ai/pics-risk/{PID}", assert_fn=a_200),

    Case("C01", "相似病例", "similar-case-outcomes", path=f"/api/patients/{PID}/similar-case-outcomes?limit=5", assert_fn=a_similar),
    Case("C02", "相似病例", "handoff-summary", path=f"/api/patients/{PID}/handoff-summary", assert_fn=a_handoff),

    Case("F01", "因果推断", "causal-analysis", method="POST", path=f"/api/ai/causal-analysis/{PID}",
         body={"abnormal_finding": "高剂量升压药", "outcome": "mortality"}, assert_fn=a_causal),
    Case("F02", "因果推断", "干预影响", path="/api/ai/intervention-effects?intervention=fluid_bolus", assert_fn=a_200),

    Case("W01", "What-if", "基线模拟", method="POST", path=f"/api/ai/what-if/{PID}",
         body={"intervention_type": "current_baseline", "intervention_label": "基线", "horizon_minutes": 30}, assert_fn=a_whatif),
    Case("W02", "What-if", "升压药模拟", method="POST", path=f"/api/ai/what-if/{PID}",
         body={"intervention_type": "vasopressor_up", "intervention_label": "升压+20%", "horizon_minutes": 30, "dose_delta_pct": 20}, assert_fn=a_whatif),

    Case("V01", "循证证据", "知识库文档", path="/api/knowledge/documents", assert_fn=a_knowledge_docs),
    Case("V02", "循证证据", "知识库状态", path="/api/knowledge/status", assert_fn=a_200),
    Case("V03", "循证证据", "临床推理计划", path=f"/api/ai/clinical-reasoning/{PID}", assert_fn=a_reasoning),

    Case("N01", "AI文书", "临床摘要(文书依赖)", path=f"/api/patients/{PID}/clinical-summary", assert_fn=a_clinical_summary),

    Case("U01", "随访", "随访用例列表", path="/api/followup_cases", assert_fn=a_200),

    Case("G01", "智能分析", "nursing-note-signals", path=f"/api/ai/nursing-note-signals/{PID}", assert_fn=a_200),
    Case("G02", "智能分析", "beta-blocker", path=f"/api/ai/beta-blocker-advisor/{PID}", assert_fn=a_200),

    Case("X01", "系统", "runtime-config", path="/api/admin/runtime-config", assert_fn=a_runtime),
    Case("X02", "系统", "监控metrics", path="/monitoring/metrics", assert_fn=a_200),
    Case("X03", "系统", "ready", path="/monitoring/ready", assert_fn=a_200),
]

print("=" * 60)
print(f"API TEST SUITE  base={BASE}  patient={PID}  cases={len(cases)}")
print("=" * 60)
failed = 0
for c in cases:
    try:
        if not run_case(c):
            failed += 1
    except Exception:
        failed += 1
        results.append({"id": c.id, "module": c.module, "title": c.title, "ok": False, "status": 0, "reason": traceback.format_exc()[-300:]})
        print("EXC", c.id, c.title)

print("=" * 60)
passed = sum(1 for r in results if r["ok"])
print(f"RESULT: {passed}/{len(results)} passed, {failed} failed")
if failed:
    print("FAILURES:")
    for r in results:
        if not r["ok"]:
            print(f"  [{r['id']}] {r['module']}/{r['title']}: {r['reason']}")
sys.exit(1 if failed else 0)
