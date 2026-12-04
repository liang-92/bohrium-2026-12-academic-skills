#!/usr/bin/env python3
"""feasibility.py — 七类约束矩阵、确定性评分、参数域审计、三重预算核对。

本脚本只做机械判定，不替模型写判断：
1) 七类约束必须逐项有记录，缺项自动补 `not_stated` 并置 `auto_filled=true`（自检会报 fail）；
2) 契约里能算的硬约束（预算/工期/样本量/设备产能/伦理）自动核对，和方案声明冲突时强制标 violated；
3) 参数域做端点与步长审计（有限参数域 min/max/step/allowed_values）；
4) 版本差异按同名字段做数值级 diff，供 version_diff 使用。

用法：由 build_result.py 调用；也可单独跑
  python3 feasibility.py --index /app/work/case_index.json --fill /app/work/fill.json --out /app/work/feasibility.json
"""

import argparse
import json
import re
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

FACETS = [
    ("assumptions_variables", "假设与变量", 12, False),
    ("control_groups", "对照组", 15, True),
    ("equipment_materials", "设备材料", 18, True),
    ("time_cost", "时间成本", 18, True),
    ("parameter_range", "参数范围", 15, True),
    ("risk_handling", "风险与异常", 12, False),
    ("ethics_safety", "伦理与安全", 10, True),
]
FACET_KEYS = [f[0] for f in FACETS]
FACET_LABEL = {f[0]: f[1] for f in FACETS}
FACET_WEIGHT = {f[0]: f[2] for f in FACETS}
FACET_HARD = {f[0]: f[3] for f in FACETS}
STATE_VALUE = {"met": 1.0, "conflict": 0.45, "not_stated": 0.55, "violated": 0.0}
STATE_LABEL = {"met": "满足", "violated": "违反", "not_stated": "方案未写明", "conflict": "自相矛盾"}

_COST_RX = re.compile(r"(^|[._])(cost|budget|total_cost|estimated_cost|cost_cny|budget_cny|price|费用|预算|成本)($|[._])", re.I)
_DUR_RX = re.compile(r"(duration|duration_days|total_days|timeline_days|days|工期|时长)", re.I)
_N_RX = re.compile(r"(sample_size|n_samples|samples|sample_count|样本量|样本数|(^|[._])n($|[._]))", re.I)
_REP_RX = re.compile(r"(replicate|replicates|repeats|repeat|重复)", re.I)
_BIO_REP_RX = re.compile(r"(biological_replicate|bio_replicate|independent_replicate|生物学重复)", re.I)
_CAP_RX = re.compile(r"(capacity|throughput|产能|通量)", re.I)
_DEADLINE_RX = re.compile(r"(deadline|max_duration|time_limit|deadline_days|截止|工期上限)", re.I)
_AVAIL_RX = re.compile(r"(available_samples|samples_available|sample_availability|可用样本)", re.I)
_ETHICS_RX = re.compile(r"(ethic|approval|irb|iacuc|伦理|审批)", re.I)


def fnum(x):
    d = core.as_decimal(x)
    return d


def fmt(d):
    if d is None:
        return ""
    s = format(d.normalize(), "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def pick_number(numbers, rx, prefer_short=True):
    hits = [n for n in numbers if rx.search(n["path"]) or rx.search(n.get("label", ""))]
    if not hits:
        return None
    hits.sort(key=lambda n: (len(n["path"]), n["path"]))
    return hits[0]


def contract_scan(contract_numbers, rx):
    hits = [n for n in contract_numbers if rx.search(n["path"]) or rx.search(n.get("label", ""))]
    hits.sort(key=lambda n: (len(n["path"]), n["path"]))
    return hits


def auto_checks(index, plan_rec, contracts):
    """三重预算核对 + 伦理状态：只对明确写出的字段做算术，不猜。"""
    nums = plan_rec.get("numbers", [])
    out = []

    cost = pick_number(nums, _COST_RX)
    budget = None
    for n in contracts:
        if re.search(r"budget|budget_cny|max_budget|total_budget|预算", n["path"] + n.get("label", ""), re.I):
            budget = n
            break
    if cost and budget and fnum(budget["value"]) is not None and fnum(cost["value"]) is not None:
        ok = fnum(cost["value"]) <= fnum(budget["value"])
        out.append({
            "id": f"AUTO-BUDGET-{plan_rec['plan_id']}", "kind": "budget", "facet": "equipment_materials",
            "expression": f"{cost['value']} {cost['unit'] or 'CNY'} <= {budget['value']} {budget['unit'] or 'CNY'}",
            "result": f"{cost['value']} / {budget['value']}", "unit": budget["unit"] or "CNY",
            "passed": bool(ok),
            "operands": [
                {"name": "方案成本", "value": cost["value"], "source": cost["path"], "verified": "verified"},
                {"name": "预算上限", "value": budget["value"], "source": budget["path"], "verified": "verified"},
            ],
            "note": "方案声明成本 vs 合同预算上限",
        })

    dur = pick_number(nums, _DUR_RX)
    deadline = None
    for n in contracts:
        if _DEADLINE_RX.search(n["path"] + n.get("label", "")):
            deadline = n
            break
    if dur and deadline and fnum(dur["value"]) is not None and fnum(deadline["value"]) is not None:
        ok = fnum(dur["value"]) <= fnum(deadline["value"])
        out.append({
            "id": f"AUTO-TIME-{plan_rec['plan_id']}", "kind": "time", "facet": "time_cost",
            "expression": f"{dur['value']} {dur['unit'] or 'day'} <= {deadline['value']} {deadline['unit'] or 'day'}",
            "result": f"{dur['value']} / {deadline['value']}", "unit": deadline["unit"] or "day",
            "passed": bool(ok),
            "operands": [
                {"name": "方案工期", "value": dur["value"], "source": dur["path"], "verified": "verified"},
                {"name": "截止时间", "value": deadline["value"], "source": deadline["path"], "verified": "verified"},
            ],
            "note": "方案声明工期 vs 合同截止",
        })

    n = pick_number(nums, _N_RX)
    rep = pick_number(nums, _REP_RX)
    bio = pick_number(nums, _BIO_REP_RX)
    avail = None
    for c in contracts:
        if _AVAIL_RX.search(c["path"] + c.get("label", "")):
            avail = c
            break
    if n and avail and fnum(n["value"]) is not None and fnum(avail["value"]) is not None:
        reps = fnum(bio["value"]) if bio and fnum(bio["value"]) else Decimal(1)
        need = fnum(n["value"]) * reps
        ok = need <= fnum(avail["value"])
        out.append({
            "id": f"AUTO-SAMPLE-{plan_rec['plan_id']}", "kind": "sample", "facet": "equipment_materials",
            "expression": f"{n['value']} × {fmt(reps)}（生物学重复） = {fmt(need)} <= {avail['value']}（可用样本）",
            "result": fmt(need), "unit": "sample", "passed": bool(ok),
            "operands": [
                {"name": "样本量", "value": n["value"], "source": n["path"], "verified": "verified"},
                {"name": "生物学重复", "value": fmt(reps), "source": bio["path"] if bio else "assumption: 未写生物学重复时按 1 计", "verified": "assumption" if not bio else "verified"},
                {"name": "可用样本", "value": avail["value"], "source": avail["path"], "verified": "verified"},
            ],
            "note": "样本 × 生物学重复 vs 可用样本库存；技术重复不重复消耗样本",
        })

    cap = None
    for c in contracts:
        if _CAP_RX.search(c["path"] + c.get("label", "")) and fnum(c["value"]):
            txt = (c["path"] + " " + str(c.get("label", "")) + " " + str(c.get("unit", ""))).lower()
            if "plate" in txt or "板" in txt:
                continue  # 孔板产能需要先换算孔数，交给 calc_spec 显式算，避免把 plate 当 sample
            cap = c
            break
    if n and cap and fnum(cap["value"]) and fnum(n["value"]) is not None:
        reps = fnum(rep["value"]) if rep and fnum(rep["value"]) else Decimal(1)
        need = fnum(n["value"]) * reps
        days = (need / fnum(cap["value"])).to_integral_value(rounding=ROUND_HALF_UP)
        lim = fnum(deadline["value"]) if deadline else None
        passed = True if lim is None else days <= lim
        out.append({
            "id": f"AUTO-CAPACITY-{plan_rec['plan_id']}", "kind": "capacity", "facet": "time_cost",
            "expression": f"{fmt(need)} 孔/样品 ÷ {cap['value']} 每天 = {fmt(days)} 天" + (f" <= {fmt(lim)} 天" if lim is not None else ""),
            "result": fmt(days), "unit": "day", "passed": bool(passed),
            "operands": [
                {"name": "总孔位/样品数", "value": fmt(need), "source": n["path"], "verified": "verified"},
                {"name": "设备日产能", "value": cap["value"], "source": cap["path"], "verified": "verified"},
            ],
            "note": "样品×重复 ÷ 设备日产能 = 占用天数" + ("（未给截止时间，仅报占用）" if lim is None else ""),
        })

    ethics_text = json.dumps(plan_rec.get("raw"), ensure_ascii=False) if plan_rec.get("raw") else ""
    mentions = bool(_ETHICS_RX.search(ethics_text))
    approved = re.search(r"(已获|已取得|已批准|批准号|批件号|IRB[-\s]?\d|EC[-\s]?\d|approved|approval\s*(no|number))", ethics_text, re.I)
    pending = re.search(r"(未提交|未申请|待批|待审批|进行中|申请中|未获|无伦理|not\s*(yet\s*)?(submitted|approved)|pending)", ethics_text, re.I)
    if mentions:
        status = "已批准" if approved and not pending else ("未批准/待审批" if pending else "仅提及伦理，未给审批状态")
        out.append({
            "id": f"AUTO-ETHICS-{plan_rec['plan_id']}", "kind": "ethics", "facet": "ethics_safety",
            "expression": f"方案伦理状态：{status}", "result": status, "unit": "", "passed": bool(approved and not pending),
            "operands": [], "no_arithmetic": True,
            "note": "伦理/安全审批状态按方案原文判定；未给出批准号或明确批准时不得写成可执行事实",
        })
    return out


def domain_audit(index, plan_rec):
    """参数域端点/步长审计。返回每条参数取值是否在域内、是否落在格点上。"""
    rows = []
    domains = index.get("domains", [])
    nums = plan_rec.get("numbers", [])
    for dom in domains:
        name = str(dom.get("name", ""))
        nn = re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", name.lower())
        tokens = [t for t in re.split(r"[^a-z0-9\u4e00-\u9fff]+", name.lower()) if len(t) >= 3]
        if not nn:
            continue
        matched = []
        for n in nums:
            key = n["path"].split(".")[-1].lower()
            key = re.sub(r"\[\d+\]$", "", key)
            nk = re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", key)
            hit = nk == nn or nn in nk or nk in nn
            if not hit and tokens:
                hit = all(t in key for t in tokens)
            if hit:
                matched.append(n)
        mn = fnum(dom.get("min"))
        mx = fnum(dom.get("max"))
        step = fnum(dom.get("step"))
        allowed = [fnum(x) for x in dom.get("allowed_values", [])]
        if (mn is not None and mx is not None and mn > mx) or (step is not None and step <= 0):
            rows.append({"parameter": name, "status": "malformed_domain", "path": dom.get("path", ""),
                         "detail": f"参数域自身矛盾：min={dom.get('min')} max={dom.get('max')} step={dom.get('step')}",
                         "values": [n["value"] for n in matched]})
            continue
        unit_txt = str(dom.get("unit") or "").strip().lower()
        physical = ""
        if nn == "ph" or "ph" in tokens or unit_txt == "ph":
            if (mn is not None and mn < 0) or (mx is not None and mx > 14):
                physical = f"pH 参数域超出物理范围 0–14：min={dom.get('min')} max={dom.get('max')}"
        elif "percent" in nn or unit_txt in ("%", "percent", "pct"):
            if (mn is not None and mn < 0) or (mx is not None and mx > 100):
                physical = f"百分比参数域超出 0–100：min={dom.get('min')} max={dom.get('max')}"
        if physical:
            rows.append({"parameter": name, "status": "invalid_domain", "path": dom.get("path", ""),
                         "detail": physical, "values": [n["value"] for n in matched]})
            continue
        if not matched:
            rows.append({"parameter": name, "status": "not_stated", "path": dom.get("path", ""),
                         "detail": "方案未给出该参数取值", "values": []})
            continue
        for n in matched:
            v = fnum(n["value"])
            if v is None:
                continue
            status, detail = "ok", "在域内"
            if mn is not None and v < mn:
                status, detail = "out_of_range", f"低于下限 {fmt(mn)}"
            elif mx is not None and v > mx:
                status, detail = "out_of_range", f"高于上限 {fmt(mx)}"
            elif allowed and v not in allowed:
                status, detail = "off_grid", "不在允许取值集合"
            elif step is not None and step > 0 and mn is not None:
                k = (v - mn) / step
                if k != k.to_integral_value():
                    status, detail = "off_grid", f"不在步长 {fmt(step)} 的格点"
            rows.append({"parameter": name, "status": status, "path": n["path"], "value": n["value"],
                         "unit": n["unit"], "detail": detail, "domain": dom})
    return rows


def auto_version_diff(index):
    """同名数值字段跨版本比较。"""
    plans = index.get("plans", [])
    if len(plans) < 2:
        return []
    by_key = {}
    for p in plans:
        for n in p.get("numbers", []):
            key = n["path"].split(".")[-1]
            key = re.sub(r"\[\d+\]$", "", key)
            by_key.setdefault(key, []).append({"plan_id": p["plan_id"], "value": n["value"], "path": n["path"], "unit": n["unit"]})
    out = []
    for key, rows in by_key.items():
        vals = {r["value"] for r in rows}
        if len(rows) >= 2 and len(vals) >= 2:
            plan_ids = {r["plan_id"] for r in rows}
            if len(plan_ids) < 2:
                continue
            facet = "unmapped"
            if _COST_RX.search(key):
                facet = "equipment_materials"
            elif _DUR_RX.search(key):
                facet = "time_cost"
            elif _N_RX.search(key) or _REP_RX.search(key):
                facet = "time_cost"
            elif re.search(r"temp|ph|concentration|dose|rpm|pressure|浓度|温度|压力|剂量", key, re.I):
                facet = "parameter_range"
            out.append({"item": key, "facet": facet, "changes": rows,
                        "direction": " → ".join(r["value"] for r in rows)})
    out.sort(key=lambda r: (r["facet"], r["item"]))
    return out[:40]


def constraint_template():
    return [
        {"facet": k, "label": FACET_LABEL[k], "state": "not_stated", "evidence": "",
         "location": "", "judgement": "", "fix": "", "auto_filled": True}
        for k in FACET_KEYS
    ]


def normalize_constraints(raw_list, plan_id):
    """把 fill.json 的 constraints 归一到七类，每类保留第一条，多余记录进 extras。"""
    if isinstance(raw_list, dict):
        raw_list = [dict(v, facet=k) if isinstance(v, dict) else {"facet": k, "state": v}
                    for k, v in raw_list.items()]
    by_facet = {}
    extras = []
    mapping = {
        "assumption": "assumptions_variables", "假设": "assumptions_variables", "variable": "assumptions_variables",
        "control": "control_groups", "对照": "control_groups",
        "equipment": "equipment_materials", "material": "equipment_materials", "设备": "equipment_materials", "材料": "equipment_materials",
        "time": "time_cost", "budget": "time_cost", "时间": "time_cost", "成本": "time_cost",
        "parameter": "parameter_range", "参数": "parameter_range",
        "risk": "risk_handling", "风险": "risk_handling",
        "ethic": "ethics_safety", "safety": "ethics_safety", "伦理": "ethics_safety", "安全": "ethics_safety",
    }
    for item in raw_list or []:
        if not isinstance(item, dict):
            continue
        facet = str(item.get("facet") or "").strip()
        if facet not in FACET_KEYS:
            low = facet.lower()
            facet = next((v for k, v in mapping.items() if k in low), "")
        if not facet:
            extras.append(item)
            continue
        rec = {
            "facet": facet, "label": FACET_LABEL[facet],
            "state": str(item.get("state", "not_stated")),
            "evidence": str(item.get("evidence", "")),
            "location": str(item.get("location", "")),
            "judgement": str(item.get("judgement", "")),
            "fix": str(item.get("fix", "")),
            "auto_filled": False,
        }
        if rec["state"] not in STATE_VALUE:
            rec["state"] = "not_stated"
        if facet in by_facet:
            extras.append(rec)
        else:
            by_facet[facet] = rec
    out = []
    for k in FACET_KEYS:
        out.append(by_facet.get(k) or {
            "facet": k, "label": FACET_LABEL[k], "state": "not_stated", "evidence": "",
            "location": "", "judgement": "", "fix": "", "auto_filled": True,
        })
    return out, extras


def apply_auto_flags(constraints, checks, audits):
    """把机器核对结果写回约束状态：契约算出来违反的，不能停留在 met。"""
    changed = []
    idx = {c["facet"]: c for c in constraints}
    for chk in checks:
        if chk.get("passed"):
            continue
        facet = chk.get("facet")
        if facet not in idx or facet not in ("equipment_materials", "time_cost", "ethics_safety"):
            continue
        c = idx[facet]
        if c["state"] != "violated":
            c.setdefault("model_state", c["state"])
            c["state"] = "violated"
            c["auto_enforced"] = True
            c["evidence"] = (c.get("evidence") or "") + f"｜机器核对：{chk['expression']} 不成立（{chk['note']}）"
            changed.append({"facet": facet, "from": c.get("model_state", ""), "by": chk["id"]})
    for a in audits:
        if a.get("status") in ("malformed_domain", "invalid_domain"):
            c = idx.get("parameter_range")
            if c and c["state"] != "violated":
                c.setdefault("model_state", c["state"])
                c["state"] = "not_stated"
                c["auto_enforced"] = True
                c["evidence"] = (c.get("evidence") or "") + f"｜参数域审计：{a.get('detail')}"
                changed.append({"facet": "parameter_range", "from": c.get("model_state", ""), "by": "domain_audit_" + a.get("status")})
            continue
        if a.get("status") not in ("out_of_range", "off_grid"):
            continue
        c = idx.get("parameter_range")
        if not c:
            continue
        if c["state"] != "violated":
            c.setdefault("model_state", c["state"])
            c["state"] = "violated"
            c["auto_enforced"] = True
            c["evidence"] = (c.get("evidence") or "") + f"｜参数域审计：{a['parameter']}={a.get('value')} {a.get('detail')}（{a.get('path')}）"
            changed.append({"facet": "parameter_range", "from": c.get("model_state", ""), "by": "domain_audit"})
    return constraints, changed


def score_plan(constraints):
    parts, total = [], 0.0
    penalty, penalty_rows = 0.0, []
    for c in constraints:
        w = FACET_WEIGHT[c["facet"]]
        v = STATE_VALUE.get(c["state"], 0.0)
        if c.get("auto_filled"):
            v = min(v, 0.55)
        contribution = round(w * v, 2)
        total += contribution
        parts.append({"facet": c["facet"], "label": c["label"], "state": c["state"],
                      "weight": w, "state_value": v, "contribution": contribution})
    # 违反项不能被高权重平均掩盖：硬约束违反 -10/项，软约束违反 -5/项，缺信息 -3/项
    for c in constraints:
        if c["state"] == "violated":
            cut = 10.0 if FACET_HARD[c["facet"]] else 5.0
            penalty += cut
            penalty_rows.append({"facet": c["facet"], "reason": "violated", "cut": cut})
        elif c["state"] == "not_stated":
            penalty += 3.0
            penalty_rows.append({"facet": c["facet"], "reason": "not_stated", "cut": 3.0})
    score = max(0.0, round(total - penalty, 1))
    return score, parts, {"weighted_score": round(total, 1), "penalty": round(penalty, 1), "penalty_rows": penalty_rows}


def verdict_of(score, constraints):
    hard_violated = [c for c in constraints if c["facet"] in FACET_HARD and c["state"] == "violated"]
    soft_violated = [c for c in constraints if c["facet"] not in FACET_HARD and c["state"] == "violated"]
    not_met = [c for c in constraints if c["state"] != "met"]
    if hard_violated and not all(c.get("fix") for c in hard_violated):
        return "infeasible", f"硬约束违反且未给可执行补救：{', '.join(FACET_LABEL[c['facet']] for c in hard_violated)}"
    if score < 55:
        return "infeasible", f"可行性分 {score} < 55"
    if hard_violated or soft_violated or not_met:
        reasons = []
        for c in not_met:
            reasons.append(f"{c['label']}={STATE_LABEL[c['state']]}")
        return "conditional", "存在未满足项：" + "、".join(reasons[:6])
    return "feasible", "七类约束全部有依据地满足"


def evaluate(index, fill, arithmetic_entries):
    plans_fill = (fill.get("plans") or fill.get("evaluations") or fill.get("versions")
                  or fill.get("plan_evaluations") or []) if isinstance(fill, dict) else []
    if isinstance(plans_fill, dict):
        plans_fill = [dict(v, plan_id=k) if isinstance(v, dict) else {"plan_id": k} for k, v in plans_fill.items()]
    plans_fill = [x for x in plans_fill if isinstance(x, dict)]
    plan_by_id = {}
    for i, pf in enumerate(plans_fill):
        pid = str(pf.get("plan_id") or (index["plans"][i]["plan_id"] if i < len(index["plans"]) else f"p{i + 1}"))
        plan_by_id[pid] = pf
    out = []
    used = set()
    for i, rec in enumerate(index["plans"]):
        pid = rec["plan_id"]
        pf = plan_by_id.get(pid)
        if pf is None:
            key = core.norm(pid)
            pf = next((v for k, v in plan_by_id.items() if core.norm(k) == key), None)
        if pf is None and i < len(plans_fill):
            cand = plans_fill[i]
            if id(cand) not in used:
                pf = cand
        if pf is None:
            pf = {}
        used.add(id(pf))
        constraints, extras = normalize_constraints(pf.get("constraints", []), pid)
        checks = auto_checks(index, rec, index["contract_numbers"])
        audits = domain_audit(index, rec)
        constraints, changed = apply_auto_flags(constraints, checks, audits)
        score, parts, penalty = score_plan(constraints)
        verdict, reason = verdict_of(score, constraints)
        conditions = []
        for c in constraints:
            if c["state"] != "met" and c.get("fix"):
                conditions.append(f"{c['label']}：{c['fix']}")
        out.append({
            "plan_id": pid,
            "verdict": verdict,
            "verdict_reason": reason,
            "score": score,
            "score_basis": {
                "formula": "加权分 Σ(七类权重×状态系数) 再扣惩罚：硬约束违反 -10/项、软约束违反 -5/项、缺信息 -3/项",
                "parts": parts,
                "weighted_score": penalty["weighted_score"],
                "penalty": penalty["penalty"],
                "penalty_rows": penalty["penalty_rows"],
            },
            "model_verdict_hint": pf.get("verdict_hint", ""),
            "constraints": constraints,
            "constraint_extras": extras,
            "conditions": conditions,
            "auto_checks": checks,
            "domain_audit": audits,
            "auto_enforced": changed,
            "arithmetic_ids": [a["id"] for a in arithmetic_entries if pid in str(a.get("id", "")) or pid in str(a.get("label", ""))],
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="/app/work/case_index.json")
    ap.add_argument("--fill", default="/app/work/fill.json")
    ap.add_argument("--out", default="/app/work/feasibility.json")
    args = ap.parse_args()
    index = core.load_json(args.index)
    fill = core.load_json(args.fill) if Path(args.fill).exists() else {}
    plans = evaluate(index, fill, [])
    core.save_json(args.out, {"plans": plans, "version_diff_auto": auto_version_diff(index)})
    for p in plans:
        print(f"{p['plan_id']}: {p['verdict']} score={p['score']} auto_checks={len(p['auto_checks'])} domain_rows={len(p['domain_audit'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
