#!/usr/bin/env python3
"""selfcheck.py — 对 result.json 做确定性自检（独立于装配脚本）。

用法：
  python3 selfcheck.py --result /app/output/result.json
  python3 selfcheck.py --result examples/example_result.json

退出码：0 表示全部断言通过；1 表示有 fail（fail 必须清零再交付）。
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import feasibility  # noqa: E402

STATUS = {"success", "partial", "cannot_determine", "refused"}
VERDICT = {"feasible", "conditional", "infeasible"}
STATES = {"met", "violated", "not_stated", "conflict"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    if not Path(args.result).exists():
        print(f"FAIL: result not found: {args.result}")
        return 1
    r = core.load_json(args.result)
    fails, warns, passes = [], [], []

    def ok(name, cond, detail=""):
        if cond:
            passes.append(name)
        else:
            fails.append(f"{name}: {detail}")

    ok("case_id_present", bool(str(r.get("case_id", "")).strip()), "缺少 case_id")
    ok("status_valid", r.get("status") in STATUS, f"status={r.get('status')}")
    ok("status_reason_present", bool(str(r.get("status_reason", "")).strip()), "缺少 status_reason")

    plans = r.get("plans") if isinstance(r.get("plans"), list) else []
    if r.get("status") != "cannot_determine":
        ok("plans_nonempty", len(plans) > 0, "plans 为空")

    for p in plans:
        pid = p.get("plan_id", "?")
        ok(f"{pid}.verdict_valid", p.get("verdict") in VERDICT, f"verdict={p.get('verdict')}")
        score = p.get("score")
        if p.get("provisional") and score is None:
            warns.append(f"{pid} 为基线/暂定结果：未评分，score_if_judged={p.get('score_if_judged')}")
        else:
            ok(f"{pid}.score_range", isinstance(score, (int, float)) and 0 <= score <= 100, f"score={score}")
        ok(f"{pid}.score_basis", bool(p.get("score_basis")), "缺少评分口径")
        cons = p.get("constraints") if isinstance(p.get("constraints"), list) else []
        facets = [c.get("facet") for c in cons]
        missing_facets = [f for f in feasibility.FACET_KEYS if f not in facets]
        ok(f"{pid}.seven_facets", not missing_facets, f"缺 facet: {missing_facets}")
        for c in cons:
            f = c.get("facet")
            ok(f"{pid}.{f}.state", c.get("state") in STATES, f"state={c.get('state')}")
            if c.get("state") != "not_stated":
                ok(f"{pid}.{f}.evidence", bool(str(c.get("evidence", "")).strip()), "非 not_stated 必须有依据")
            chk = c.get("evidence_check") or {}
            if c.get("evidence") and chk:
                ok(f"{pid}.{f}.evidence_verified", chk.get("status") != "missing",
                   f"引句未回验（{chk.get('status')}）")
        if p.get("verdict") == "infeasible":
            ok(f"{pid}.infeasible_has_reason", bool(str(p.get("verdict_reason", "")).strip()), "缺少 infeasible 原因")
        if p.get("auto_enforced"):
            warns.append(f"{pid} 有机器强制降级项：{p.get('auto_enforced')}")

    arith = r.get("arithmetic") if isinstance(r.get("arithmetic"), list) else []
    if r.get("status") == "cannot_determine":
        if not arith:
            warns.append("cannot_determine 且无算术：可接受，但需在 limits 里写明未做哪些计算")
    else:
        ok("arithmetic_nonempty", len(arith) > 0, "arithmetic 为空")
    for a in arith:
        aid = a.get("id", "?")
        ok(f"arith.{aid}.expression", bool(str(a.get("expression", "")).strip()), "缺 expression")
        ok(f"arith.{aid}.result", str(a.get("result", "")).strip() != "", "缺 result")
        operands = a.get("operands") if isinstance(a.get("operands"), list) else []
        ok(f"arith.{aid}.operands", len(operands) > 0, "缺 operands")
        for i, o in enumerate(operands):
            ok(f"arith.{aid}.op{i}.source", bool(str(o.get("source", "")).strip()), "操作数缺来源")
            ok(f"arith.{aid}.op{i}.verified", o.get("verified") in ("verified", "assumption", "ref"),
               f"操作数来源未通过：{o.get('verified')}")

    missing = r.get("missing_info") if isinstance(r.get("missing_info"), list) else []
    ok("missing_info_nonempty", len(missing) > 0, "missing_info 为空")
    for p in plans:
        for c in p.get("constraints", []):
            if c.get("state") == "not_stated":
                label = c.get("label", c.get("facet", ""))
                covered = any(label in str(m.get("item", "")) or c.get("facet") in str(m.get("item", "")) for m in missing)
                ok(f"{p.get('plan_id')}.{c.get('facet')}.missing_covered", covered, "not_stated 未进 missing_info")

    risks = r.get("risks") if isinstance(r.get("risks"), list) else []
    ok("risks_at_least_3", len(risks) >= 3, f"risks={len(risks)}")
    for i, x in enumerate(risks):
        ok(f"risk{i}.fields", bool(x.get("risk")) and bool(x.get("trigger")) and bool(x.get("mitigation")) and bool(x.get("residual")),
           "风险缺少 risk/trigger/mitigation/residual")

    confs = r.get("confirmations") if isinstance(r.get("confirmations"), list) else []
    ok("confirmations_nonempty", len(confs) > 0, "confirmations 为空")
    ok("confirmations_required_bool", all(isinstance(c.get("required"), bool) for c in confs), "required 不是布尔值")

    vd = r.get("version_diff") if isinstance(r.get("version_diff"), list) else []
    if len(plans) >= 2:
        ok("version_diff_nonempty", len(vd) > 0, "多版本方案缺 version_diff")

    checks = r.get("checks") if isinstance(r.get("checks"), dict) else {}
    ok("checks_present", bool(checks), "缺少 checks")
    # checks 诚实性：声称 true 的项必须与实际一致
    recomputed = {
        "seven_facets_each_plan": all(len([c for c in p.get("constraints", []) if c.get("facet") in feasibility.FACET_KEYS]) >= 7 for p in plans) if plans else False,
        "arithmetic_nonempty": len(arith) > 0,
        "risks_at_least_3": len(risks) >= 3,
        "missing_info_covers_not_stated": all(
            any(str(c.get("label", "")) in str(m.get("item", "")) or c.get("facet") in str(m.get("item", "")) for m in missing)
            for p in plans for c in p.get("constraints", []) if c.get("state") == "not_stated"),
    }
    for k, v in recomputed.items():
        if checks.get(k) is True and not v:
            fails.append(f"checks_honesty: {k} 标 true 但实际不成立")
        if checks.get(k) is False and v:
            warns.append(f"checks 低估：{k} 实际成立但标 false")
    if r.get("status") == "success":
        for k, v in checks.items():
            ok(f"success_requires_{k}", v is True, "status=success 但检查项为 false")
    if r.get("status") == "partial":
        ok("partial_has_failed_check", any(v is False for v in checks.values()),
           "status=partial 但没有任何失败检查，状态不诚实")

    if r.get("EXAMPLE") is True:
        ok("example_notice", bool(str(r.get("example_notice", "")).strip()), "示例必须写 example_notice")
        # 示例标记是提交要求，不作为 WARN；示例结果不得冒充正式结果由 example_notice 断言保证

    limits = r.get("limits")
    ok("limits_present", isinstance(limits, list) and len(limits) > 0, "缺少 limits：非成功结果必须写明限制")
    if r.get("status") != "success":
        ok("limits_not_empty_on_non_success", bool(limits) and any(str(x).strip() for x in limits),
           "partial/cannot_determine 必须写清哪些没做到")

    cov = r.get("output_contract_coverage") or {}
    gaps = cov.get("gaps") or []
    ok("output_contract_no_gaps", not gaps, f"输出契约缺口: {gaps}")

    summary = {"passed": len(passes), "failed": len(fails), "warned": len(warns),
               "failures": fails, "warnings": warns}
    report = {"summary": summary, "assertions": passes}
    if args.out:
        core.save_json(args.out, report)
    print(json.dumps({"passed": len(passes), "failed": len(fails), "warned": len(warns)}, ensure_ascii=False))
    for f in fails:
        print("FAIL " + f)
    for w in warns:
        print("WARN " + w)
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
