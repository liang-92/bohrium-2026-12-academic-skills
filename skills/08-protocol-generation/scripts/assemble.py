#!/usr/bin/env python3
"""assemble.py — 把 fill.json 装配成 result.json（方案生成与优化题）。

模型只负责「判断与设计」：假设、变量、分组、步骤、参数、资源、判读、依据、风险、优化点。
脚本负责：归一化、六要素完整性、参数域、资源/样本算术、功效一致性、引句回验、契约覆盖、状态与报告。

用法：
  python3 assemble.py --index /app/work/case_index.json --skeleton /app/work/plan_skeleton.json \
      --fill /app/work/fill.json --consistency /app/work/consistency.json \
      --power /app/work/power.json --out /app/work/result.json
"""

import argparse
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import consistency as C  # noqa: E402

CONTRACT_KEYS = ["case_id", "status", "status_reason", "plan", "rationale", "risks",
                 "optimizations", "missing_info", "confirmations", "uncertainties", "checks"]
ALIAS = {
    "experiment_plan": "plan", "final_plan": "plan", "optimized_plan": "plan", "protocol": "plan",
    "plan_design": "plan", "scheme": "plan", "experiment_design": "plan", "study_design": "plan", "实验方案": "plan", "方案": "plan",
    "candidate_plans": "candidate_versions", "candidates": "candidate_versions", "候选方案": "candidate_versions",
    "missing": "missing_info", "missing_information": "missing_info", "gaps": "missing_info", "缺口": "missing_info",
    "uncertainty": "uncertainties", "risks_and_mitigation": "risks", "optimization": "optimizations",
    "power": "power_analysis", "sample_size": "power_analysis", "功效": "power_analysis",
}


def _fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def quantify_optimization(o, domains=None):
    """把结构化的 before/after 或参数域目标自动折成可测收益；没有数值就原样保留，不编造。"""
    if not isinstance(o, dict):
        return o
    gain = str(o.get("expected_gain") or o.get("gain") or "")
    if re.search(r"\d", gain):
        return o
    base = _fnum(o.get("before", o.get("baseline", o.get("from"))))
    target = _fnum(o.get("after", o.get("target", o.get("to"))))
    if "parameter" in o and base is not None and target is not None and domains:
        name = re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", str(o["parameter"]).lower())
        for d in domains:
            dn = re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", str(d.get("name") or "").lower())
            if not dn or (name != dn and name not in dn and dn not in name):
                continue
            lo, hi = _fnum(d.get("min")), _fnum(d.get("max"))
            capped = target
            if lo is not None and capped < lo:
                capped = lo
            if hi is not None and capped > hi:
                capped = hi
            if capped != target:
                lo_s = f"{lo:g}" if lo is not None else "-inf"
                hi_s = f"{hi:g}" if hi is not None else "+inf"
                o["domain_cap"] = f"target={target:g} 超出 [{lo_s}, {hi_s}]，按边界 {capped:g} 量化"
            target = capped
            break
    nums = {"before": base, "after": target, "delta": _fnum(o.get("delta"))}
    nums = {k: v for k, v in nums.items() if v is not None}
    if "before" in nums and "after" in nums:
        delta = nums["after"] - nums["before"]
        pct = (delta / nums["before"] * 100) if nums["before"] else None
        text = f"{nums['before']:g}→{nums['after']:g}（Δ={delta:+g}"
        text += f"，{pct:+.0f}%）" if pct is not None else "）"
        o["expected_gain"] = (gain + "：" if gain else "") + text
        o["quantified_by"] = "assemble:before_after"
    elif "delta" in nums:
        o["expected_gain"] = (gain + "：" if gain else "") + f"Δ={nums['delta']:+g}"
        o["quantified_by"] = "assemble:delta"
    return o


def verify_evidence(items, case_obj, texts):
    """校验 rationale/optimizations 里可选的 evidence 引句。texts 为候选版本原文集合。"""
    stats = {"exact": 0, "near": 0, "missing": 0, "not_provided": 0}
    rows = []
    for i, item in enumerate(items or []):
        if not isinstance(item, dict):
            continue
        q = str(item.get("evidence") or item.get("quote") or "").strip()
        if not q:
            stats["not_provided"] += 1
            continue
        src = str(item.get("source") or "")
        pool = []
        if src.startswith("case:"):
            v = core.get_path(case_obj, src[5:])
            if v is not None:
                pool.append(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
        elif src.startswith("source:"):
            sid = src.split(":", 1)[1]
            for s in (case_obj.get("sources") or []) if isinstance(case_obj, dict) else []:
                if str(s.get("source_id") or s.get("id") or "") == sid:
                    pool.append(core.text_blob(s))
                    break
        pool.extend(texts)
        if not src:
            pool.append(core.text_blob(case_obj))
        status = "missing"
        # 字段引用写法：case 路径 = 值（数字字段无法当文本引句时的合法写法）
        m = re.match(r"^[\s`]*([A-Za-z0-9_\u4e00-\u9fff.\[\]-]+)[\s`]*[=:：][\s`]*(.+)$", q)
        if m:
            raw = core.get_path(case_obj, m.group(1).strip())
            if raw is not None:
                want, got = core.as_decimal(m.group(2)), core.as_decimal(raw)
                if want is not None and got is not None and want == got:
                    status = "exact"
                elif isinstance(raw, str) and core.norm(m.group(2)) in core.norm(raw):
                    status = "exact"
        for t in pool:
            s = core.verify_quote(q, t)
            s = s.get("status") if isinstance(s, dict) else s
            if s == "exact":
                status = "exact"
                break
            if s == "near" and status != "exact":
                status = "near"
        if status == "missing":
            s = core.verify_quote(q, core.text_blob(case_obj))
            s = s.get("status") if isinstance(s, dict) else s
            if s != "missing":
                status = s if s == "exact" else "near"
        stats[status] += 1
        rows.append({"index": i, "source": src, "status": status, "quote": q[:160]})
    return stats, rows


def contract_coverage(result, contract):
    if not contract:
        return {"source": "default", "expected": len(CONTRACT_KEYS), "present": len(CONTRACT_KEYS), "ratio": 1.0, "missing": []}
    for k in contract:
        if k in ("sample_size", "sample_size_total", "n_total", "total_n") and isinstance(result.get("power_analysis"), dict):
            v = result["power_analysis"].get("n_total")
            if isinstance(v, (int, float)):
                result[k] = v
                continue
        if k in ("n_per_group", "sample_size_per_group") and isinstance(result.get("power_analysis"), dict):
            v = result["power_analysis"].get("n_per_group")
            if isinstance(v, (int, float)):
                result[k] = v
                continue
        if k not in result and ALIAS.get(k) and ALIAS[k] in result:
            result[k] = result[ALIAS[k]]
    missing = [k for k in contract if k not in result]
    return {"source": "case", "expected": len(contract), "present": len(contract) - len(missing),
            "ratio": round((len(contract) - len(missing)) / max(1, len(contract)), 3), "missing": missing}


def plan_gaps(plan, fill):
    gaps = []
    if not plan["hypothesis"]:
        gaps.append("hypothesis")
    for role in ("independent", "dependent", "controls"):
        if not plan["variables"][role]:
            gaps.append(f"variables.{role}")
    if len(plan["groups"]) < 2:
        gaps.append("groups")
    if len(plan["steps"]) < 3:
        gaps.append("steps")
    if len(plan["parameters"]) < 3:
        gaps.append("parameters")
    if len(plan["resources"]) < 2:
        gaps.append("resources")
    ro = plan["readout"]
    if not ro.get("primary_metric"):
        gaps.append("readout.primary_metric")
    if not ro.get("success_criterion"):
        gaps.append("readout.success_criterion")
    if not (fill.get("rationale") or []):
        gaps.append("rationale")
    if not (fill.get("risks") or []):
        gaps.append("risks")
    if not (fill.get("optimizations") or []):
        gaps.append("optimizations")
    return gaps


def power_audit(plan, power):
    """n↔功效↔组数的机械互算；只报能确定的矛盾，不重算模型已给的模拟值。"""
    if not power:
        return {"available": False, "issues": []}
    issues = []
    npg = core.as_decimal(power.get("n_per_group"))
    total = core.as_decimal(power.get("n_total"))
    groups = [g for g in (plan.get("groups") or []) if isinstance(g, dict)]
    k = core.as_decimal(power.get("k")) or (Decimal(len(groups)) if groups else None)
    if npg is not None and total is not None and k and npg * k != total:
        issues.append(f"n_total={total} ≠ n_per_group({npg}) × k({k})")
    if npg is not None and groups:
        gs = [core.as_decimal(g.get("n") or g.get("sample_size")) for g in groups]
        gs = [x for x in gs if x is not None]
        if gs and min(gs) < npg:
            issues.append(f"最小分组 n={min(gs)} < 功效计算 n_per_group={npg}")
        if k and len(groups) != int(k):
            issues.append(f"方案分组数 {len(groups)} ≠ 功效设计 k={int(k)}")
    target = core.as_decimal(power.get("power_target"))
    achieved = core.as_decimal(power.get("achieved_power"))
    if target is not None and achieved is not None and achieved < target - Decimal("0.01"):
        issues.append(f"达到功效 {achieved} < 目标 {target}")
    analytic = core.as_decimal(power.get("analytic_n_per_group"))
    if analytic is not None and npg is not None and npg < analytic:
        issues.append(f"n_per_group={npg} < 解析下限 {analytic}")
    return {"available": True, "issues": issues,
            "values": {"n_per_group": str(npg) if npg is not None else "",
                       "n_total": str(total) if total is not None else "",
                       "k": str(k) if k is not None else "",
                       "achieved_power": str(achieved) if achieved is not None else "",
                       "power_target": str(target) if target is not None else ""}}


def resource_math(plan, power):
    """资源数量与样本量的机械核对：只检查能建立单位换算的项。"""
    rows, issues = [], []
    n_total = None
    if power and power.get("n_total"):
        n_total = core.as_decimal(power["n_total"])
    groups = plan.get("groups") or []
    if n_total is None:
        ns = [core.as_decimal(g.get("n") or g.get("sample_size")) for g in groups if isinstance(g, dict)]
        ns = [x for x in ns if x is not None]
        if ns:
            n_total = sum(ns)
    reps = None
    for p in plan.get("parameters") or []:
        if isinstance(p, dict) and "重复" in str(p.get("name", "")) or (isinstance(p, dict) and "replicate" in str(p.get("name", "")).lower()):
            reps = core.as_decimal(p.get("value"))
            break
    for i, r in enumerate(plan.get("resources") or []):
        if not isinstance(r, dict):
            continue
        qty = core.as_decimal(r.get("quantity") or r.get("qty"))
        unit = str(r.get("unit") or "")
        per = core.as_decimal(r.get("per_sample"))
        if qty is None:
            continue
        need = None
        if per is not None and n_total is not None:
            need = per * n_total * (reps if reps and reps > 0 else 1)
        elif unit in ("个", "支", "瓶", "孔", "片", "管", "份") and n_total is not None and str(r.get("item", "")).find("样本") >= 0:
            need = n_total * (reps if reps and reps > 0 else 1)
        elif unit in ("个", "瓶", "孔", "管", "支") and n_total is not None and any(
                w in str(r.get("item", "")) for w in ("摇瓶", "培养瓶", "培养板", "孔板", "试管", "发酵罐", "反应器")):
            need = n_total
        status = "ok"
        if need is not None:
            status = "ok" if qty >= need else "short"
            if status == "short":
                issues.append(f"{r.get('item')}: 数量 {qty} 不足以支撑 {need}（n_total={n_total}, 重复={reps}）")
        rows.append({"item": r.get("item") or r.get("name"), "quantity": str(qty), "unit": unit,
                     "need": str(need) if need is not None else "", "status": status})
    return rows, issues


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="/app/work/case_index.json")
    ap.add_argument("--skeleton", default="/app/work/plan_skeleton.json")
    ap.add_argument("--fill", default="/app/work/fill.json")
    ap.add_argument("--consistency", default="/app/work/consistency.json")
    ap.add_argument("--power", default="/app/work/power.json")
    ap.add_argument("--out", default="/app/work/result.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--example", action="store_true")
    args = ap.parse_args()

    index = core.load_json(args.index) if Path(args.index).exists() else {}
    skeleton = core.load_json(args.skeleton) if Path(args.skeleton).exists() else {}
    fill = core.load_json(args.fill) if Path(args.fill).exists() else {}
    cons = core.load_json(args.consistency) if Path(args.consistency).exists() else {}
    power = core.load_json(args.power) if Path(args.power).exists() else {}
    case = core.load_json(args.case) if Path(args.case).exists() else {}

    raw_plan = {}
    for k in ("plan", "final_plan", "optimized_plan", "experiment_plan", "protocol", "scheme",
              "plan_design", "experiment_design", "study_design", "实验方案", "方案"):
        v = fill.get(k)
        if isinstance(v, dict) and v:
            raw_plan = v
            break
    if raw_plan:
        plan = C.norm_plan(raw_plan)
    else:
        plan = C.norm_plan(skeleton.get("plan") or {})
        if plan.get("hypothesis") or plan.get("groups"):
            plan["auto_filled_from"] = "plan_skeleton.base_plan（fill 未给 plan，已回退到候选基底；须复核后使用）"
    # fill 里的非六要素元信息
    plan_meta = {k: fill.get(k) for k in ("base_plan_id", "changes_from_base", "confounders_note", "design_type") if fill.get(k)}
    if plan_meta:
        plan.update(plan_meta)

    rationale = fill.get("rationale") if isinstance(fill.get("rationale"), list) else []
    risks = fill.get("risks") if isinstance(fill.get("risks"), list) else []
    optimizations = [quantify_optimization(o, index.get("domains")) for o in fill.get("optimizations")] if isinstance(fill.get("optimizations"), list) else []
    missing_info = fill.get("missing_info") if isinstance(fill.get("missing_info"), list) else []
    confirmations = fill.get("confirmations") if isinstance(fill.get("confirmations"), list) else []
    uncertainties = fill.get("uncertainties") if isinstance(fill.get("uncertainties"), list) else []

    texts = []
    for p in (index.get("plans") or []):
        tp = p.get("text_path")
        if tp and Path(tp).exists():
            texts.append(core.read_text(tp))
    ev_stats, ev_rows = verify_evidence(rationale + optimizations, case, texts)

    rmath, rissues = resource_math(plan, power)
    for issue in rissues:
        cons.setdefault("failures", []).append("resource_math: " + issue)
        cons["checks"]["resource_math"] = False
    if not rissues:
        cons.setdefault("checks", {})["resource_math"] = True

    pa = power_audit(plan, power)
    cons.setdefault("checks", {})["power_consistency"] = not pa["issues"]
    for issue in pa["issues"]:
        cons.setdefault("failures", []).append("power_consistency: " + issue)

    # 假设型参数：必须进 uncertainties
    assumption_params = [p.get("name") for p in plan.get("parameters", []) if isinstance(p, dict)
                          and str(p.get("basis") or "").lower() in ("assumption", "假设")]
    unc_text = " ".join(str(u.get("uncertainty", u)) if isinstance(u, dict) else str(u) for u in uncertainties)
    assumption_declared = all(str(n) in unc_text for n in assumption_params) if assumption_params else True
    cons["checks"]["assumption_in_uncertainties"] = assumption_declared
    if not assumption_declared:
        cons["failures"].append("assumption_in_uncertainties: 假设型参数未在 uncertainties 说明：" + ", ".join(map(str, assumption_params)))

    if fill.get("baseline_auto"):
        content_prefixes = ("rationale_nonempty:", "optimizations_nonempty:", "risks_at_least_3:",
                            "readout_failure:", "confirmations_")
        hard, soft = [], []
        for f in cons.get("failures", []):
            (soft if str(f).startswith(content_prefixes) else hard).append(f)
        cons["failures"] = hard
        cons["warnings"] = soft

    gaps = plan_gaps(plan, fill)
    checks = {
        "elements": {k: not any(g == k or g.startswith(k + ".") for g in gaps) for k in
                     ["hypothesis", "variables", "groups", "steps", "parameters", "resources", "readout"]},
        "plan_gaps": gaps,
        "consistency_checks": cons.get("checks", {}),
        "consistency_failures": cons.get("failures", []),
        "consistency_warnings": cons.get("warnings", []),
        "evidence": ev_stats,
        "evidence_quotes_verified": int(ev_stats.get("missing") or 0) == 0,
        "evidence_rows": ev_rows,
        "resource_math": rmath,
        "power_audit": pa,
        "power": {k: power.get(k) for k in ("design", "n_per_group", "n_total", "achieved_power", "power_target", "sufficient", "analytic_n_per_group")} if power else {},
    }

    if not power:
        uncertainties.append({"uncertainty": "样本量未做功效计算：案例没给 delta/sd/alpha/power，也没有 power_spec.json",
                              "why": "缺少效应量与标准差，无法反推 n",
                              "next": "补文献/预实验的 delta 与 sd，或用 power_spec.json 显式给出"})
        power_out = {"available": False,
                     "reason": "案例未给 delta/sd/alpha/power，也未提供 power_spec.json；样本量只能引用原文"}
    else:
        power_out = power

    contract = index.get("output_contract") or []
    result = {
        "case_id": index.get("case_id") or fill.get("case_id") or core.case_id_of(case),
        "status": "success",
        "status_reason": "",
        "plan": plan,
        "rationale": rationale,
        "risks": risks,
        "optimizations": optimizations,
        "missing_info": missing_info,
        "confirmations": confirmations,
        "uncertainties": uncertainties,
        "candidate_versions": skeleton.get("candidates", []),
        "power_analysis": power_out,
        "checks": checks,
        "limits": [],
        "sources": {},
        "provenance": {"index": "plan_skeleton.json", "fill": "fill.json", "consistency": "consistency.json",
                       "power": "power.json" if power else "", "case": "case.json"},
    }
    if args.example:
        result["EXAMPLE"] = True
        result["example_mode"] = True
        result["example_notice"] = "EXAMPLE：本结果由合成示例案例生成，仅用于演示输出格式与自检流程，不得当作真实实验方案或文献依据。"
    if isinstance(fill, dict) and fill.get("baseline_auto"):
        result["baseline_auto"] = True
    coverage = contract_coverage(result, contract)
    result["contract_coverage"] = coverage
    checks["contract_coverage"] = coverage

    # 状态：六要素全 + 一致性全过 + 契约覆盖 ≥0.9 → success；核心缺失 → cannot_determine；其余 partial
    fails = cons.get("failures", [])
    ok_elements = len(gaps) == 0
    all_pass = len(fails) == 0
    if not plan.get("hypothesis") and len(plan.get("steps") or []) == 0:
        status = "cannot_determine"
        reason = "方案核心（假设/步骤）缺失：输入没有可执行的实验设计，不代拟假设与步骤"
    elif all_pass and ok_elements and coverage["ratio"] >= 0.9:
        status = "success"
        power_txt = (f"功效 n={power.get('n_per_group')}（达到 {power.get('achieved_power')}）"
                     if power.get("n_per_group") else "未做功效计算")
        reason = (f"六要素齐全，{len(cons.get('checks', {}))} 项一致性检查通过；"
                  f"{power_txt}；证据 {ev_stats['exact']} 条精确命中")
    elif all_pass and coverage["ratio"] < 0.9:
        status = "partial"
        reason = f"一致性通过，但输出契约缺字段：{', '.join(coverage['missing'])}"
    else:
        status = "partial"
        reason = f"有 {len(fails)} 项未通过：" + "; ".join(fails[:6])

    result["status"] = status
    result["status_reason"] = reason

    limits = []
    if not power:
        limits.append("未做功效计算：案例没给 delta/sd/alpha/power，也没有 power_spec.json；样本量只能引用原文，不反推")
    if gaps:
        limits.append(f"六要素有 {len(gaps)} 项缺口：" + "、".join(gaps[:8]))
    if fails:
        limits.append(f"一致性检查 {len(fails)} 项未通过：" + "; ".join(fails[:5]))
    ev_missing = int(ev_stats.get("missing") or 0)
    if ev_missing:
        limits.append(f"{ev_missing} 条证据引句未在原文命中，相关结论只能算待核")
    if coverage.get("missing"):
        limits.append(f"输出契约缺字段：{'、'.join(coverage['missing'])}")
    if not limits:
        limits.append("无：六要素齐全、一致性全过、契约覆盖完整")
    result["limits"] = limits
    result["contract_gaps"] = [{"field": k, "why": "本 Skill 未产出该字段，按输出契约保留 null 并在 limits 说明"}
                               for k in coverage.get("missing", [])]
    for k in coverage.get("missing", []):
        result.setdefault(k, None)
    case_path = str(index.get("case_path", "") or "")
    parts = Path(case_path).parts
    if "examples" in parts:
        case_path = "examples/" + "/".join(parts[parts.index("examples") + 1:])
    elif case_path:
        case_path = Path(case_path).name
    result["sources"] = {
        "case": case_path,
        "plan_skeleton": "plan_skeleton.json",
        "power": "power.json" if power else "",
        "quoted_fields": [r.get("source") for r in ev_rows if r.get("status") in ("exact", "near")],
    }

    core.save_json(args.out, result)

    report = render_report(result)
    core.write_text(Path(args.out).with_name("plan_report.md"), report)

    print(json.dumps({"status": status, "gaps": len(gaps), "failures": len(fails),
                      "evidence": ev_stats, "coverage": coverage["ratio"]}, ensure_ascii=False))
    print(f"result={args.out}")
    return 0


def render_report(r):
    plan = r["plan"]
    L = [f"# 方案生成报告 {r['case_id']}", "", f"**状态**：{r['status']} — {r['status_reason']}", ""]
    L.append("## 1. 假设")
    L.append(plan.get("hypothesis") or "（空）")
    L.append("")
    L.append("## 2. 变量")
    for role, label in (("independent", "自变量"), ("dependent", "因变量"), ("controls", "对照变量"), ("confounders", "混杂因素")):
        vals = plan["variables"][role]
        L.append(f"- **{label}**：" + ("；".join(f"{v['name']}（{v['measurement']}，{v['unit']}）" for v in vals) if vals else "（未列）"))
    L.append("")
    L.append("## 3. 分组")
    L.append("| 组 | 处理 | 对照类型 | n |")
    L.append("|---|---|---|---|")
    for g in plan.get("groups", []):
        L.append(f"| {g.get('group_id') or g.get('name') or '-'} | {g.get('treatment') or g.get('condition') or '-'} | {g.get('control_type') or g.get('purpose') or '-'} | {g.get('n') or g.get('sample_size') or '-'} |")
    L.append("")
    L.append("## 4. 关键参数")
    L.append("| 参数 | 取值 | 单位 | 依据 |")
    L.append("|---|---|---|---|")
    for p in plan.get("parameters", []):
        L.append(f"| {p.get('name')} | {p.get('value')} | {p.get('unit')} | {p.get('basis') or p.get('basis_type')} |")
    L.append("")
    L.append("## 5. 功效与样本量")
    pw = r.get("power_analysis") or {}
    if pw:
        L.append(f"- {pw.get('design')}：每组 n={pw.get('n_per_group')}，总 n={pw.get('n_total')}，达到功效 {pw.get('achieved_power')}（目标 {pw.get('power_target')}），α={pw.get('alpha')}")
        L.append(f"- 公式：{pw.get('formula')}")
    else:
        L.append("- 未运行 power.py；样本量依据见 readout.sample_size_basis。")
    L.append("")
    L.append("## 6. 优化点")
    L.append("| 改动 | 为什么 | 预期收益 | 代价 |")
    L.append("|---|---|---|---|")
    for o in r.get("optimizations", []):
        L.append(f"| {o.get('change')} | {o.get('why')} | {o.get('expected_gain') or o.get('gain')} | {o.get('cost')} |")
    L.append("")
    L.append("## 7. 风险与残留")
    L.append("| 风险 | 可能性 | 影响 | 缓解 | 残留 |")
    L.append("|---|---|---|---|---|")
    for x in r.get("risks", []):
        L.append(f"| {x.get('risk')} | {x.get('likelihood')} | {x.get('impact')} | {x.get('mitigation')} | {x.get('residual')} |")
    L.append("")
    L.append("## 8. 检查")
    f = r["checks"]["consistency_failures"]
    L.append(f"- 一致性失败：{len(f)} 项" + ("：" + "；".join(f[:80] for f in f[:6]) if f else ""))
    L.append(f"- 证据：exact={r['checks']['evidence']['exact']} near={r['checks']['evidence']['near']} missing={r['checks']['evidence']['missing']}")
    L.append(f"- 契约覆盖：{r['contract_coverage']['ratio']}")
    L.append("")
    L.append("## 9. 仍需确认")
    for c in r.get("confirmations", []):
        L.append(f"- {c.get('item') or c}（{c.get('why') or ''}）")
    return "\n".join(L)


if __name__ == "__main__":
    raise SystemExit(main())
