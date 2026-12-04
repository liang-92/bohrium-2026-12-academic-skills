#!/usr/bin/env python3
"""design_builder.py — 把案例目标/材料/约束/候选版本解析成方案骨架。

产出：
  <work>/plan_skeleton.json   六要素骨架（含每个候选版本的覆盖与缺口）
  <work>/plan_brief.md        写 fill.json 前的清单

原则：不从零编方案。有候选版本就先算六要素覆盖，选覆盖最全的作为基底（不代表科学最优），
缺什么在 skeleton.missing 里列出来，由模型补或标 missing_info。

用法：
  python3 design_builder.py --index /app/work/case_index.json --out /app/work/plan_skeleton.json
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

ELEMENTS = [
    ("hypothesis", "假设"),
    ("variables", "变量"),
    ("groups", "分组"),
    ("steps", "步骤"),
    ("parameters", "参数"),
    ("resources", "资源"),
    ("readout", "判读"),
]


def first_str(d, keys):
    for k in keys:
        v = d.get(k) if isinstance(d, dict) else None
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, list) and v and isinstance(v[0], str):
            return v[0].strip()
    return ""


def pick_value(plan, names):
    if not isinstance(plan, dict):
        return None
    for k in names:
        if k in plan:
            return plan[k]
    low = {str(k).lower(): v for k, v in plan.items()}
    for k in names:
        if k.lower() in low:
            return low[k.lower()]
    return None


def as_items(v):
    if isinstance(v, list):
        return v
    if isinstance(v, dict):
        return [{"name": k, **(x if isinstance(x, dict) else {"value": x})} for k, x in v.items()]
    if isinstance(v, str) and v.strip():
        return [v.strip()]
    return []


def norm_variables(plan):
    out = {"independent": [], "dependent": [], "controls": [], "confounders": []}
    v = plan.get("variables") if isinstance(plan, dict) else None
    if isinstance(v, dict):
        for role in out:
            for k in (role, role[:-1] if role.endswith("s") else role, {"independent": "自变量", "dependent": "因变量", "controls": "对照", "confounders": "混杂"}.get(role, role)):
                if k in v:
                    out[role] = v[k] if isinstance(v[k], list) else [v[k]]
                    break
    elif isinstance(v, list):
        for item in v:
            role = ""
            if isinstance(item, dict):
                role = str(item.get("role") or item.get("type") or "").lower()
                name = str(item.get("name") or item.get("variable") or "")
            else:
                name, role = str(item), ""
            if "indep" in role or "自" in role:
                out["independent"].append(item)
            elif "dep" in role or "因" in role:
                out["dependent"].append(item)
            elif "conf" in role or "混" in role:
                out["confounders"].append(item)
            elif "control" in role or "对" in role:
                out["controls"].append(item)
            elif name:
                out["independent"].append(item)
    elif isinstance(v, str) and v.strip():
        out["independent"] = [v.strip()]
    # 兼容独立键（independent_variables/control_groups 等）。
    aliases = {
        "independent": ("independent", "independent_variables", "independent_variable", "factors", "自变量"),
        "dependent": ("dependent", "dependent_variables", "dependent_variable", "outcomes", "因变量"),
        "controls": ("controls", "control_groups", "control", "对照"),
        "confounders": ("confounders", "confounding", "confounding_factors", "混杂"),
    }
    for role, names in aliases.items():
        if out[role]:
            continue
        v2 = pick_value(plan, names)
        out[role] = as_items(v2)
    return out


def norm_groups(plan):
    g = pick_value(plan, ("groups", "arms", "conditions", "treatments", "group_list", "分组", "组别"))
    if isinstance(g, list):
        return [x if isinstance(x, dict) else {"name": str(x)} for x in g]
    if isinstance(g, dict):
        return [{"group_id": k, **v} if isinstance(v, dict) else {"group_id": k, "name": str(v)} for k, v in g.items()]
    return []


def norm_steps(plan):
    s = pick_value(plan, ("steps", "procedure", "protocol", "workflow", "step_list", "步骤", "流程"))
    if isinstance(s, list):
        return [x if isinstance(x, dict) else {"action": str(x)} for x in s]
    if isinstance(s, dict):
        return [{"step_id": k, **v} if isinstance(v, dict) else {"step_id": k, "action": str(v)} for k, v in s.items()]
    return []


def norm_parameters(plan):
    p = pick_value(plan, ("parameters", "params", "settings", "parameter_set", "参数", "设置"))
    if isinstance(p, dict):
        out = []
        for k, v in p.items():
            if isinstance(v, dict):
                out.append({"name": k, **v})
            else:
                out.append({"name": k, "value": v})
        return out
    if isinstance(p, list):
        return [x if isinstance(x, dict) else {"name": str(x)} for x in p]
    return []


def norm_resources(plan):
    r = pick_value(plan, ("resources", "materials", "equipment", "reagents", "resource_list", "资源", "材料", "设备"))
    if isinstance(r, list):
        return [x if isinstance(x, dict) else {"item": str(x)} for x in r]
    if isinstance(r, dict):
        return [{"item": k, **(v if isinstance(v, dict) else {"spec": str(v)})} for k, v in r.items()]
    return []


def norm_readout(plan):
    r = pick_value(plan, ("readout", "readouts", "outcomes", "endpoints", "metrics", "analysis", "判读", "指标"))
    if isinstance(r, dict):
        return r
    if isinstance(r, list):
        return {"primary_metric": "; ".join(str(x) for x in r)}
    return {}


def extract(plan):
    # 兼容 {"plan_id": "...", "plan": {...六要素...}} 的包裹形态。
    if isinstance(plan, dict) and isinstance(plan.get("plan"), dict):
        plan = {**plan, **plan["plan"]}
    return {
        "hypothesis": first_str(plan, ["hypothesis", "hypotheses", "objective", "aim", "research_question", "假设", "研究目标", "goal"]),
        "variables": norm_variables(plan),
        "groups": norm_groups(plan),
        "steps": norm_steps(plan),
        "parameters": norm_parameters(plan),
        "resources": norm_resources(plan),
        "readout": norm_readout(plan),
    }


def completeness(ex):
    score, missing = 0, []
    if ex["hypothesis"]:
        score += 1
    else:
        missing.append("hypothesis")
    if any(ex["variables"].values()):
        score += 1
    else:
        missing.append("variables")
    if ex["groups"]:
        score += 1
    else:
        missing.append("groups")
    if ex["steps"]:
        score += 1
    else:
        missing.append("steps")
    if ex["parameters"]:
        score += 1
    else:
        missing.append("parameters")
    if ex["resources"]:
        score += 1
    else:
        missing.append("resources")
    if ex["readout"]:
        score += 1
    else:
        missing.append("readout")
    return score, missing


def gaps_in(ex):
    """比「有没有」更细的缺口：变量测法、参数依据、判读量化。"""
    gaps = []
    for role in ("independent", "dependent", "controls"):
        if not ex["variables"].get(role):
            gaps.append(f"variables.{role}: 未列该角色变量")
    if not ex["variables"].get("confounders"):
        gaps.append("variables.confounders: 未列混杂因素（若确实没有，需写 confounders_note）")
    for role, items in ex["variables"].items():
        for it in items:
            if isinstance(it, dict):
                if not str(it.get("measurement") or it.get("measure") or "").strip():
                    gaps.append(f"variables.{role}: 缺测量方式")
                if not str(it.get("unit") or "").strip():
                    gaps.append(f"variables.{role}: 缺单位")
            else:
                gaps.append(f"variables.{role}: 只有变量名，缺定义/测量方式/单位")
    for p in ex["parameters"]:
        if isinstance(p, dict) and not str(p.get("basis") or p.get("source") or "").strip():
            gaps.append(f"parameters.{p.get('name', '?')}: 缺取值依据")
    ro = ex["readout"]
    if ro and not str(ro.get("success_criterion") or ro.get("success") or "").strip():
        gaps.append("readout: 缺成功判据")
    if ro and not str(ro.get("stat_method") or ro.get("statistics") or "").strip():
        gaps.append("readout: 缺统计方法")
    return gaps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="/app/work/case_index.json")
    ap.add_argument("--out", default="/app/work/plan_skeleton.json")
    args = ap.parse_args()
    index = core.load_json(args.index)

    candidates = []
    for p in index.get("plans", []):
        ex = extract(p.get("raw", {}))
        score, missing = completeness(ex)
        candidates.append({
            "plan_id": p["plan_id"], "path": p["path"], "summary": p.get("summary", ""),
            "completeness": f"{score}/7", "score": score, "missing_elements": missing,
            "gaps": gaps_in(ex), "extracted": ex,
        })

    best = max(candidates, key=lambda c: (c["score"], c["plan_id"]), default=None)
    base = best["extracted"] if best else {k: [] for k, _ in ELEMENTS}
    if not best:
        base = {"hypothesis": "", "variables": {"independent": [], "dependent": [], "controls": [], "confounders": []},
                "groups": [], "steps": [], "parameters": [], "resources": [], "readout": {}}

    # 用参数域补默认参数骨架（只给候选名与区间，取值由模型定）
    domain_rows = [{"name": d["name"], "min": d["min"], "max": d["max"], "step": d["step"],
                    "unit": d["unit"], "source": d["source"] or d["path"]} for d in index.get("domains", [])]

    skeleton = {
        "case_id": index["case_id"],
        "goal": index.get("goal", ""),
        "base_plan_id": best["plan_id"] if best else "",
        "base_reason": ("六要素覆盖最全（%s）；同分取版本号最大者。不代表科学最优，需按 rationale 重新论证。" % best["completeness"]) if best else "无可用的候选版本，按目标生成。",
        "plan": base,
        "domain_candidates": domain_rows,
        "constraint_candidates": index.get("constraints", []),
        "missing": (best["missing_elements"] if best else [k for k, _ in ELEMENTS] + ["variables", "readout"]),
        "detail_gaps": best["gaps"] if best else [],
        "candidates": [{k: v for k, v in c.items() if k != "extracted"} for c in candidates],
    }
    core.save_json(args.out, skeleton)

    L = [f"# 方案骨架 {index['case_id']}", ""]
    L.append(f"研究目标：{index.get('goal', '未识别')}")
    L.append("")
    L.append("## 候选版本六要素覆盖")
    L.append("| 版本 | 覆盖 | 缺要素 | 细缺口 |")
    L.append("|---|---|---|---|")
    for c in candidates:
        L.append(f"| {c['plan_id']} | {c['completeness']} | {', '.join(c['missing_elements']) or '-'} | {'；'.join(c['gaps']) or '-'} |")
    L.append("")
    L.append(f"## 基底：{skeleton['base_plan_id'] or '无'}")
    L.append(skeleton["base_reason"])
    L.append("")
    L.append("## 参数域候选")
    for d in domain_rows:
        L.append(f"- {d['name']}：{d['min']}–{d['max']}，步长 {d['step'] or '-'}，单位 {d['unit'] or '-'}（{d['source']}）")
    L.append("")
    L.append("## 必须补齐的六要素")
    for m in skeleton["missing"]:
        L.append(f"- {m}")
    for g in skeleton["detail_gaps"]:
        L.append(f"- {g}")
    L.append("")
    L.append("下一步：写 `power_spec.json`，跑 `power.py` 定 n；再写 `fill.json`（plan + rationale + risks + optimizations + missing_info + confirmations）。")
    core.write_text(Path(args.out).with_name("plan_brief.md"), "\n".join(L))
    print(f"base={skeleton['base_plan_id'] or 'none'} candidates={len(candidates)} missing={len(skeleton['missing'])} gaps={len(skeleton['detail_gaps'])}")
    print(f"skeleton={args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
