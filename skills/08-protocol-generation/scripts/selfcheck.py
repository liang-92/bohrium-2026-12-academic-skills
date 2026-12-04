#!/usr/bin/env python3
"""selfcheck.py — 独立验收（不信任 assemble 的自评）。

断言：
  1) 顶层字段与状态枚举；
  2) 六要素逐项（变量必须有定义/测量/单位，分组有 n 与对照，步骤有参数声明）；
  3) 参数依据枚举、步骤参数覆盖、判读可量化；
  4) rationale/risks/optimizations/missing_info/confirmations/uncertainties 的下限与必填子字段；
  5) power 与分组 n 的一致性；
  6) status=success 时不得有 consistency failure 或六要素缺口（防「自评通过但实际缺项」）。

用法：
  python3 selfcheck.py --result /app/work/result.json --power /app/work/power.json
  python3 selfcheck.py --result /app/examples/example_result.json --example
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

NUM = re.compile(r"[-+]?\d+(?:\.\d+)?")


class Checker:
    def __init__(self):
        self.items = []

    def check(self, name, cond, detail="", warn=False):
        self.items.append({"name": name, "ok": bool(cond), "detail": "" if cond else detail, "warn": bool(warn)})
        return bool(cond)

    def report(self):
        passed = sum(1 for i in self.items if i["ok"])
        failed = [i for i in self.items if not i["ok"] and not i["warn"]]
        warned = [i for i in self.items if not i["ok"] and i["warn"]]
        return {"passed": passed, "failed": len(failed), "warned": len(warned),
                "items": self.items, "failures": failed, "warnings": warned}


def q(s):
    return str(s or "").strip()


def num(s):
    m = NUM.search(str(s))
    return float(m.group()) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/work/result.json")
    ap.add_argument("--power", default="")
    ap.add_argument("--skeleton", default="")
    ap.add_argument("--example", action="store_true")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    path = Path(args.result)
    c = Checker()
    if not path.exists():
        print(json.dumps({"passed": 0, "failed": 1, "failures": [{"name": "result_exists", "detail": str(path)}]}))
        return 2
    r = core.load_json(path)
    c.check("result_is_object", isinstance(r, dict), "result 不是对象")
    if not isinstance(r, dict):
        print(json.dumps(c.report(), ensure_ascii=False))
        return 2

    for k in ("case_id", "status", "status_reason", "plan", "rationale", "risks", "optimizations",
              "missing_info", "confirmations", "uncertainties", "checks"):
        c.check(f"field_{k}", k in r, f"缺顶层字段 {k}")
    c.check("status_enum", r.get("status") in ("success", "partial", "cannot_determine", "refused"), f"非法状态 {r.get('status')}")

    plan = r.get("plan") if isinstance(r.get("plan"), dict) else {}
    c.check("plan_hypothesis", q(plan.get("hypothesis")), "缺假设")
    direction = any(w in q(plan.get("hypothesis")) for w in ("增加", "降低", "提高", "下降", "高于", "低于", "正向", "负向", "最高", "最低", "次之", "排序", "优于", "increase", "decrease", "higher", "lower", "→", "≥", "≤"))
    c.check("plan_hypothesis_directional", direction or not q(plan.get("hypothesis")), "假设没有方向性", warn=True)

    variables = plan.get("variables") if isinstance(plan.get("variables"), dict) else {}
    for role in ("independent", "dependent", "controls"):
        items = variables.get(role) if isinstance(variables.get(role), list) else []
        c.check(f"variables_{role}", len(items) > 0, f"{role} 为空")
        for i, v in enumerate(items):
            c.check(f"variables_{role}_{i}_shape", isinstance(v, dict), "变量不是对象")
            if isinstance(v, dict):
                for sub in ("name", "definition", "measurement", "unit"):
                    c.check(f"variables_{role}_{i}_{sub}", q(v.get(sub)), f"缺 {sub}")
    conf = variables.get("confounders") if isinstance(variables.get("confounders"), list) else []
    c.check("confounders", len(conf) > 0 or q(plan.get("confounders_note")), "未列混杂因素且无 confounders_note")

    groups = plan.get("groups") if isinstance(plan.get("groups"), list) else []
    c.check("groups_min", len(groups) >= 2, "少于 2 组")
    c.check("groups_has_control", any((isinstance(g, dict) and (g.get("is_control") is True or "对照" in q(g.get("control_type")) or "control" in q(g.get("control_type")).lower())) for g in groups),
            "没有明确的对照组")
    for i, g in enumerate(groups):
        c.check(f"group_{i}_n", isinstance(g, dict) and num(g.get("n") or g.get("sample_size")) and num(g.get("n") or g.get("sample_size")) > 0,
                "n 非正数")

    steps = plan.get("steps") if isinstance(plan.get("steps"), list) else []
    c.check("steps_min", len(steps) >= 3, "少于 3 步")
    param_names = {q(p.get("name")).lower() for p in (plan.get("parameters") or []) if isinstance(p, dict)}
    for i, s in enumerate(steps):
        c.check(f"step_{i}_action", isinstance(s, dict) and q(s.get("action") or s.get("operation")), "缺操作")
        c.check(f"step_{i}_duration", isinstance(s, dict) and (s.get("duration") or s.get("duration_hours") or s.get("duration_days")), "缺时长")
        sp = s.get("parameters") or s.get("params") if isinstance(s, dict) else {}
        if isinstance(sp, dict):
            for k in sp:
                c.check(f"step_{i}_param_{k}", str(k).lower() in param_names, f"步骤参数 {k} 未声明")

    params = plan.get("parameters") if isinstance(plan.get("parameters"), list) else []
    c.check("parameters_min", len(params) >= 3, "少于 3 个参数")
    for i, p in enumerate(params):
        c.check(f"parameter_{i}_name", isinstance(p, dict) and q(p.get("name")), "缺参数名")
        c.check(f"parameter_{i}_value", isinstance(p, dict) and p.get("value") is not None and q(p.get("value")) != "", "缺取值")
        c.check(f"parameter_{i}_unit", isinstance(p, dict) and q(p.get("unit")), "缺单位")
        c.check(f"parameter_{i}_basis", isinstance(p, dict) and q(p.get("basis") or p.get("basis_type")), "缺依据")

    readout = plan.get("readout") if isinstance(plan.get("readout"), dict) else {}
    c.check("readout_metric", q(readout.get("primary_metric") or readout.get("metric")), "缺主要指标")
    c.check("readout_stat", q(readout.get("stat_method") or readout.get("statistics")), "缺统计方法")
    succ = q(readout.get("success_criterion") or readout.get("success"))
    c.check("readout_success", succ, "缺成功判据")
    c.check("readout_success_quant", bool(NUM.search(succ) or any(x in succ for x in ("≥", "≤", ">", "<", "超过", "低于", "阈值"))), "成功判据不可量化")
    c.check("readout_failure", q(readout.get("failure_criterion") or readout.get("failure")), "缺失败判据")

    rat = r.get("rationale") if isinstance(r.get("rationale"), list) else []
    c.check("rationale_min", len(rat) >= 3, "少于 3 条依据")
    for i, x in enumerate(rat):
        c.check(f"rationale_{i}_choice", isinstance(x, dict) and q(x.get("choice") or x.get("design_choice")), "缺 choice")
        c.check(f"rationale_{i}_basis", isinstance(x, dict) and q(x.get("basis_type")), "缺 basis_type")

    risks = r.get("risks") if isinstance(r.get("risks"), list) else []
    c.check("risks_min", len(risks) >= 3, "少于 3 条风险")
    for i, x in enumerate(risks):
        for k in ("risk", "likelihood", "impact", "mitigation", "residual"):
            c.check(f"risk_{i}_{k}", isinstance(x, dict) and q(x.get(k)), f"缺 {k}")

    opts = r.get("optimizations") if isinstance(r.get("optimizations"), list) else []
    c.check("optimizations_min", len(opts) >= 1, "无优化点")
    for i, x in enumerate(opts):
        for k in ("change", "why", "cost"):
            c.check(f"opt_{i}_{k}", isinstance(x, dict) and q(x.get(k)), f"缺 {k}")
        gain = x.get("expected_gain") or x.get("gain") if isinstance(x, dict) else ""
        c.check(f"opt_{i}_gain_quant", bool(NUM.search(q(gain)) or any(z in q(gain) for z in ("↑", "↓", "+", "-", "%", "倍"))), "expected_gain 不可量化")

    mi = r.get("missing_info") if isinstance(r.get("missing_info"), list) else []
    c.check("missing_info_min", len(mi) >= 1, "缺 missing_info")
    mi_text = core.text_blob(mi)
    skel = core.load_json(args.skeleton) if args.skeleton and Path(args.skeleton).exists() else {}
    for i, gap in enumerate(skel.get("detail_gaps") or []):
        key = str(gap).split(":")[0]
        parts = [p for p in re.split(r"[.\s_]+", key) if p]
        zh = {"controls": "对照", "independent": "自变量", "dependent": "因变量", "confounders": "混杂",
              "variables": "变量", "readout": "判读", "parameters": "参数", "groups": "分组", "resources": "资源"}
        candidates = [p for p in parts if len(p) >= 3] + [zh[p] for p in parts if p in zh]
        hit = any(c in mi_text for c in candidates)
        c.check(f"skeleton_gap_{i}_declared", hit, f"骨架缺口未进 missing_info：{gap}")
    confs = r.get("confirmations") if isinstance(r.get("confirmations"), list) else []
    c.check("confirmations_min", len(confs) >= 1, "缺 confirmations")
    uncs = r.get("uncertainties") if isinstance(r.get("uncertainties"), list) else []
    c.check("uncertainties_min", len(uncs) >= 1, "缺 uncertainties")

    power = r.get("power_analysis") if isinstance(r.get("power_analysis"), dict) else {}
    if args.power and Path(args.power).exists():
        power = core.load_json(args.power)
    if power and power.get("available") is False:
        # 案例没给 delta/sd/alpha/power：结果已如实写“不可算”，此时不该判 FAIL
        c.check("power_declared_unavailable", True, "", warn=True)
        c.check("power_reason", bool(str(power.get("reason") or "").strip()), "power 不可算但没写原因")
        power = {}
    if power:
        try:
            npg = int(power.get("n_per_group"))
        except (TypeError, ValueError):
            npg = None
        c.check("power_n", npg is not None and npg >= 2, f"power.n_per_group 非法：{power.get('n_per_group')}")
        if groups:
            ns = [num(g.get("n") or g.get("sample_size")) for g in groups if isinstance(g, dict)]
            ns = [x for x in ns if x]
            c.check("power_matches_groups", bool(ns) and npg is not None and min(ns) >= npg,
                    f"最小 n={min(ns) if ns else None} < power n={npg}")
        try:
            achieved = float(power.get("achieved_power"))
            target = float(power.get("power_target"))
        except (TypeError, ValueError):
            achieved = target = None
        c.check("power_ok", achieved is not None and target is not None and achieved >= target - 0.01,
                "达到功效低于目标或功效字段非数值")

    checks = r.get("checks") if isinstance(r.get("checks"), dict) else {}
    fails = checks.get("consistency_failures") if isinstance(checks.get("consistency_failures"), list) else []
    gaps = checks.get("plan_gaps") if isinstance(checks.get("plan_gaps"), list) else []
    c.check("status_honest", not (r.get("status") == "success" and (fails or gaps)),
            f"status=success 但有 {len(fails)} 项一致性失败、{len(gaps)} 个要素缺口")
    c.check("limits_present", isinstance(r.get("limits"), list) and len(r.get("limits") or []) > 0,
            "缺 limits：非成功结果必须写明限制")
    c.check("sources_present", isinstance(r.get("sources"), dict) and bool(r["sources"].get("case")),
            "缺 sources：需可回溯到案例与骨架")

    # 实际六要素复核：不信任 checks.elements
    actual = {
        "hypothesis": bool(q(plan.get("hypothesis"))),
        "variables": all(len(variables.get(x) or []) > 0 for x in ("independent", "dependent", "controls")),
        "groups": len(groups) >= 2,
        "steps": len(steps) >= 3,
        "parameters": len(params) >= 3,
        "resources": len(plan.get("resources") or []) >= 2,
        "readout": bool(q(readout.get("primary_metric")) and q(readout.get("success_criterion"))),
    }
    for k, v in actual.items():
        c.check(f"elements_actual_{k}", v, f"六要素实际缺 {k}")

    if args.example or r.get("example_mode"):
        c.check("example_notice", "EXAMPLE" in core.text_blob(r).upper(), "示例缺少 EXAMPLE 标记")
        notice = q(r.get("example_notice"))
        c.check("example_notice_text", "示例" in notice or "EXAMPLE" in notice.upper(), "缺 example_notice 说明")

    # 基线模式没有 fill 的模型判断：内容类断言降级为提醒，但结构/诚实性仍硬失败。
    if r.get("baseline_auto"):
        baseline_content = {"readout_failure", "rationale_min", "risks_min",
                            "optimizations_min", "confirmations_min", "uncertainties_min"}
        for it in c.items:
            if not it["ok"] and it["name"] in baseline_content:
                it["warn"] = True

    # cannot_determine 表示输入不足以产出实验设计：内容类断言降级为提醒，
    # 结构/诚实性断言仍然硬失败（不能让空壳冒充合规结果）。
    if r.get("status") == "cannot_determine":
        keep = {"result_object", "field_case_id", "field_status", "field_status_reason", "field_checks",
                "status_enum", "status_honest", "status_reason_present", "checks_honest"}
        for it in c.items:
            if not it["ok"] and it["name"] not in keep:
                it["warn"] = True

    rep = c.report()
    out = args.out or str(path.with_name("selfcheck.json"))
    core.save_json(out, rep)
    print(json.dumps({"passed": rep["passed"], "failed": rep["failed"], "warned": rep["warned"]}, ensure_ascii=False))
    for f in rep["failures"][:20]:
        print(f"FAIL {f['name']}: {f['detail']}")
    for w in rep["warnings"][:10]:
        print(f"WARN {w['name']}: {w['detail']}")
    return 0 if rep["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
