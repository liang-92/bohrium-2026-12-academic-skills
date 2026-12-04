#!/usr/bin/env python3
"""consistency.py — 六要素与内部一致性检查。

检查的不是「写得像不像」，而是可机械判定的缺口：
  1) 六要素非空；2) 变量有定义/测量方式/单位；3) 分组有 n 与对照类型；
  4) 步骤里出现的参数都在 parameters[]；5) 资源数量支撑 n 与重复；
  6) 判读标准可量化；7) 参数在参数域内；8) rationale 来源可解析；
  9) 优化点可量化；10) 样本量与 power.json 对得上。

用法：
  python3 consistency.py --index /app/work/case_index.json --skeleton /app/work/plan_skeleton.json \
      --fill /app/work/fill.json --power /app/work/power.json --out /app/work/consistency.json
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

ELEMENT_KEYS = ["hypothesis", "variables", "groups", "steps", "parameters", "resources", "readout"]
NUM_RX = re.compile(r"[-+]?\d+(?:\.\d+)?")
BASIS_TYPES = {"literature", "pre_experiment", "device_manual", "constraint", "assumption", "文献", "预实验", "设备手册", "约束", "假设"}


def norm_variable(v):
    if isinstance(v, str):
        return {"name": v, "definition": "", "measurement": "", "unit": ""}
    if not isinstance(v, dict):
        return {"name": str(v), "definition": "", "measurement": "", "unit": ""}
    return {
        "name": str(v.get("name") or v.get("variable") or ""),
        "definition": str(v.get("definition") or v.get("operational_definition") or ""),
        "measurement": str(v.get("measurement") or v.get("measure") or v.get("assay") or ""),
        "unit": str(v.get("unit") or ""),
        "role": str(v.get("role") or ""),
    }


def norm_plan(raw):
    raw = raw if isinstance(raw, dict) else {}
    variables = raw.get("variables") if isinstance(raw.get("variables"), dict) else {}
    extra = {k: raw[k] for k in ("ethics_status", "ethics_note", "confounders_note", "design_type") if raw.get(k)}
    plan = {
        "hypothesis": str(raw.get("hypothesis") or "").strip(),
        "variables": {
            "independent": [norm_variable(x) for x in (variables.get("independent") or [])],
            "dependent": [norm_variable(x) for x in (variables.get("dependent") or [])],
            "controls": [norm_variable(x) for x in (variables.get("controls") or [])],
            "confounders": [norm_variable(x) for x in (variables.get("confounders") or [])],
        },
        "groups": raw.get("groups") if isinstance(raw.get("groups"), list) else [],
        "steps": raw.get("steps") if isinstance(raw.get("steps"), list) else [],
        "parameters": raw.get("parameters") if isinstance(raw.get("parameters"), list) else [],
        "resources": raw.get("resources") if isinstance(raw.get("resources"), list) else [],
        "readout": raw.get("readout") if isinstance(raw.get("readout"), dict) else {},
    }
    plan.update(extra)
    return plan


def has_quant(s):
    s = str(s)
    return bool(NUM_RX.search(s)) or any(x in s for x in ("≥", "≤", ">", "<", "超过", "低于", "阈值"))


def check_plan(plan, index, power, case_text="", confirmations=None):
    fails, notes, checks = [], [], {}

    def ck(name, cond, detail=""):
        checks[name] = bool(cond)
        if not cond:
            fails.append(f"{name}: {detail}")
        return bool(cond)

    ck("hypothesis_present", plan["hypothesis"], "假设为空，需写成「自变量→因变量方向性预期」")
    if plan["hypothesis"]:
        direction = any(w in plan["hypothesis"] for w in ("增加", "降低", "提高", "下降", "高于", "低于", "正向", "负向", "最高", "最低", "次之", "排序", "优于", "increase", "decrease", "higher", "lower", "→", "≥", "≤"))
        ck("hypothesis_directional", direction, "假设没有方向性预期（增加/降低/高于/低于…）")

    for role in ("independent", "dependent", "controls"):
        items = plan["variables"][role]
        ck(f"variables_{role}_nonempty", len(items) > 0, f"{role} 为空")
        for i, v in enumerate(items):
            ck(f"variables_{role}_{i}_name", v["name"], "变量缺名称")
            ck(f"variables_{role}_{i}_definition", v["definition"], f"{v['name'] or role} 缺操作定义")
            ck(f"variables_{role}_{i}_measurement", v["measurement"], f"{v['name'] or role} 缺测量方式")
            ck(f"variables_{role}_{i}_unit", v["unit"], f"{v['name'] or role} 缺单位")
    ck("confounders_present", len(plan["variables"]["confounders"]) > 0 or bool(plan.get("confounders_note")),
       "未列混杂因素；若确实没有，写 confounders_note='none identified'")

    ck("groups_nonempty", len(plan["groups"]) >= 2, "至少要有对照+处理两组")
    ck("groups_has_control", any(
        isinstance(g, dict) and (g.get("is_control") is True or "对照" in str(g.get("control_type") or "")
                                 or "control" in str(g.get("control_type") or "").lower())
        for g in plan["groups"]), "没有明确的对照组（阴性/阳性/空白/溶剂对照）")
    group_ns = []
    for i, g in enumerate(plan["groups"]):
        if not isinstance(g, dict):
            fails.append(f"groups_{i}: 不是对象")
            continue
        n = core.as_decimal(g.get("n") or g.get("sample_size"))
        group_ns.append(n)
        ck(f"groups_{i}_id", bool(g.get("group_id") or g.get("name")), "组别缺 id/name")
        ck(f"groups_{i}_n", n is not None and n > 0, "每组 n 必须为正数")
        ck(f"groups_{i}_treatment", bool(str(g.get("treatment") or g.get("condition") or "").strip()), "缺处理/条件")
        ck(f"groups_{i}_control_type", bool(str(g.get("control_type") or g.get("purpose") or "").strip()) or g.get("is_control") is True,
           "缺对照类型或该组用途")
        is_control = (g.get("is_control") is True or "对照" in str(g.get("control_type") or "")
                      or "control" in str(g.get("control_type") or "").lower())
        if is_control:
            cf = str(g.get("controls_for") or g.get("confounder") or "").strip()
            conf_names = [str(v.get("name") or "") for v in plan["variables"].get("confounders", [])]
            mapped = bool(cf) and any(cf in n or n in cf for n in conf_names if n)
            explained = any(w in str(g.get("purpose") or "") for w in ("排除", "控制", "抵消", "基线"))
            ck(f"groups_{i}_control_maps", mapped or explained,
               "对照组未写 controls_for（对应哪个混杂因素），purpose 也没说明排除什么")

    ck("steps_nonempty", len(plan["steps"]) >= 3, "步骤少于 3 步，通常不足以执行")
    param_names = {str(p.get("name", "")).strip().lower() for p in plan["parameters"] if isinstance(p, dict)}
    for i, s in enumerate(plan["steps"]):
        if not isinstance(s, dict):
            fails.append(f"steps_{i}: 不是对象")
            continue
        ck(f"steps_{i}_action", bool(str(s.get("action") or s.get("operation") or "").strip()), "缺操作")
        ck(f"steps_{i}_duration", bool(s.get("duration") or s.get("duration_hours") or s.get("duration_days")), "缺时长")
        sp = s.get("parameters") or s.get("params") or {}
        if isinstance(sp, dict):
            for k in sp:
                ck(f"steps_{i}_param_{k}_declared", str(k).lower() in param_names, f"步骤参数 {k} 未在 parameters[] 声明")

    ck("parameters_nonempty", len(plan["parameters"]) >= 3, "关键参数少于 3 个")
    for i, p in enumerate(plan["parameters"]):
        if not isinstance(p, dict):
            fails.append(f"parameters_{i}: 不是对象")
            continue
        name = str(p.get("name") or "")
        val = p.get("value")
        ck(f"parameters_{i}_name", bool(name), "缺参数名")
        ck(f"parameters_{i}_value", val is not None and str(val).strip() != "", f"{name} 缺取值")
        ck(f"parameters_{i}_unit", bool(str(p.get("unit") or "").strip()), f"{name} 缺单位")
        basis = str(p.get("basis") or p.get("basis_type") or "").strip().lower()
        ck(f"parameters_{i}_basis", bool(basis), f"{name} 缺取值依据（文献/预实验/设备手册/约束/假设）")
        ck(f"parameters_{i}_basis_type", (basis in BASIS_TYPES) or any(b in basis for b in BASIS_TYPES), f"{name} 依据类型不在枚举内：{basis}")
        if str(p.get("source") or "").startswith("case:"):
            ck(f"parameters_{i}_source_path", core.get_path(index.get("_case_obj"), str(p["source"])[5:]) is not None,
               f"{name} 的 source 路径不存在")

    ck("resources_nonempty", len(plan["resources"]) >= 2, "资源少于 2 项")
    for i, r in enumerate(plan["resources"]):
        if not isinstance(r, dict):
            fails.append(f"resources_{i}: 不是对象")
            continue
        ck(f"resources_{i}_item", bool(str(r.get("item") or r.get("name") or "").strip()), "缺资源名")
        ck(f"resources_{i}_spec", bool(str(r.get("spec") or r.get("specification") or "").strip()), "缺规格")
        ck(f"resources_{i}_qty", core.as_decimal(r.get("quantity") or r.get("qty")) is not None, "缺数量")
        ck(f"resources_{i}_unit", bool(str(r.get("unit") or "").strip()), "缺单位")
        ck(f"resources_{i}_source", bool(str(r.get("source") or "").strip()), "缺来源（合同/库存/采购）")

    ro = plan["readout"]
    ck("readout_metric", bool(str(ro.get("primary_metric") or ro.get("metric") or "").strip()), "缺主要判读指标")
    ck("readout_unit", bool(str(ro.get("unit") or "").strip()), "判读指标缺单位")
    ck("readout_stat", bool(str(ro.get("stat_method") or ro.get("statistics") or "").strip()), "缺统计方法")
    ck("readout_success", bool(str(ro.get("success_criterion") or ro.get("success") or "").strip()), "缺成功判据")
    ck("readout_success_quant", has_quant(ro.get("success_criterion") or ro.get("success") or ""), "成功判据不可量化（需数值/阈值/比较符）")
    ck("readout_failure", bool(str(ro.get("failure_criterion") or ro.get("failure") or "").strip()), "缺失败判据")

    # 样本量与 power 对得上
    if power and group_ns:
        req = core.as_decimal(power.get("n_per_group"))
        if req is not None:
            min_n = min([x for x in group_ns if x is not None], default=None)
            ck("power_n_matches", min_n is not None and min_n >= req, f"最小每组 n={min_n} 小于功效计算要求 {req}")
            notes.append(f"power: 要求每组 n≥{req}，方案最小 n={min_n}")
    else:
        basis = str(ro.get("sample_size_basis") or "")
        ck("sample_size_basis", bool(basis), "缺样本量依据（跑 power.py 或引用文献 n）")

    # 伦理/安全：只在案例或方案触及时要求确认，不能假设已批准
    triggers = ("伦理", "IRB", "IACUC", "动物实验", "人体", "临床", "生物安全", "重组DNA", "基因改造", "病原", "放射性")
    plan_text = core.text_blob(plan)
    if any(w in (case_text + " " + plan_text) for w in triggers):
        conf_text = core.text_blob(confirmations or [])
        ck("ethics_confirmation", any(w in conf_text for w in ("伦理", "IRB", "IACUC", "生物安全", "审批", "备案")),
           "案例触及伦理/安全，但 confirmations 没有伦理审批或安全备案确认项")
        status = str(plan.get("ethics_status") or "").strip()
        if status:
            ck("ethics_status_not_assumed", not (any(w in status for w in ("已批准", "approved", "豁免"))
                and not any(w in (status + conf_text) for w in ("批件", "IRB-", "IACUC-", "批准号", "备案号"))),
               "声称已批准/豁免但没写批件号或备案号，属于假设审批状态")
        else:
            ck("ethics_status_declared", False, "未写 ethics_status（未提交/审批中/不适用）")
    else:
        checks["ethics_confirmation"] = True

    return checks, fails, notes


def domain_check(plan, index):
    rows = []
    for p in plan.get("parameters", []):
        if not isinstance(p, dict):
            continue
        name = str(p.get("name") or "")
        v = core.as_decimal(p.get("value"))
        for dom in index.get("domains", []):
            nn = re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", dom["name"].lower())
            nk = re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", name.lower())
            if not (nk == nn or nn in nk or nk in nn):
                continue
            mn, mx = core.as_decimal(dom.get("min")), core.as_decimal(dom.get("max"))
            step = core.as_decimal(dom.get("step"))
            status, detail = "ok", "在参数域内"
            if v is None:
                status, detail = "not_stated", "未给数值"
            elif mn is not None and v < mn:
                status, detail = "violated", f"低于下限 {mn}"
            elif mx is not None and v > mx:
                status, detail = "violated", f"高于上限 {mx}"
            elif step and step > 0 and mn is not None and ((v - mn) / step) != ((v - mn) / step).to_integral_value():
                status, detail = "off_grid", f"不在步长 {step} 格点"
            rows.append({"parameter": name, "value": str(v) if v is not None else "", "domain": dom["name"],
                         "range": [dom.get("min"), dom.get("max")], "step": dom.get("step"),
                         "status": status, "detail": detail, "path": dom.get("path")})
            break
    return rows


def check_rationale(fill, index):
    fails, checks = [], {}
    items = fill.get("rationale") if isinstance(fill.get("rationale"), list) else []
    checks["rationale_nonempty"] = len(items) >= 3
    if not items:
        fails.append("rationale_nonempty: 至少 3 条关键设计选择要有依据")
    sources = {str(s.get("source_id") or s.get("id") or "") for s in (index.get("_sources") or [])}
    for i, r in enumerate(items):
        if not isinstance(r, dict):
            continue
        ck = f"rationale_{i}"
        checks[ck + "_choice"] = bool(str(r.get("choice") or r.get("design_choice") or "").strip())
        if not checks[ck + "_choice"]:
            fails.append(f"{ck}: 缺 choice")
        basis = str(r.get("basis_type") or r.get("basis") or "").strip().lower()
        checks[ck + "_basis_type"] = bool(basis)
        if not checks[ck + "_basis_type"]:
            fails.append(f"{ck}: 缺 basis_type（文献/预实验/设备手册/约束/假设）")
        src = str(r.get("source") or "").strip()
        checks[ck + "_source"] = bool(src) or basis in ("assumption", "假设")
        if not checks[ck + "_source"]:
            fails.append(f"{ck}: source 为空且不是 assumption")
        if src.startswith("case:"):
            okp = core.get_path(index.get("_case_obj"), src[5:]) is not None
            checks[ck + "_source_path"] = okp
            if not okp:
                fails.append(f"{ck}: source 路径不存在 {src}")
        elif src.startswith("source:"):
            sid = src.split(":", 1)[1]
            checks[ck + "_source_id"] = sid in sources
            if not checks[ck + "_source_id"]:
                fails.append(f"{ck}: 引用的 source_id 不存在 {sid}")
    return checks, fails


def check_optimizations(fill):
    fails, checks = [], {}
    items = fill.get("optimizations") if isinstance(fill.get("optimizations"), list) else []
    checks["optimizations_nonempty"] = len(items) >= 1
    if not items:
        fails.append("optimizations_nonempty: 至少 1 条可量化优化")
    for i, o in enumerate(items):
        if not isinstance(o, dict):
            continue
        for k in ("change", "why", "cost"):
            checks[f"opt_{i}_{k}"] = bool(str(o.get(k) or "").strip())
            if not checks[f"opt_{i}_{k}"]:
                fails.append(f"opt_{i}: 缺 {k}")
        gain = str(o.get("expected_gain") or o.get("gain") or "")
        checks[f"opt_{i}_gain_quant"] = has_quant(gain)
        if not checks[f"opt_{i}_gain_quant"]:
            fails.append(f"opt_{i}: expected_gain 不可量化（写时间↓x%、成本↓y、功效↑z 或具体数值）")
    return checks, fails


def check_risks(fill):
    fails, checks = [], {}
    items = fill.get("risks") if isinstance(fill.get("risks"), list) else []
    checks["risks_at_least_3"] = len(items) >= 3
    if len(items) < 3:
        fails.append(f"risks_at_least_3: 只有 {len(items)} 条")
    for i, r in enumerate(items):
        if not isinstance(r, dict):
            continue
        for k in ("risk", "likelihood", "impact", "mitigation", "residual"):
            checks[f"risk_{i}_{k}"] = bool(str(r.get(k) or "").strip())
            if not checks[f"risk_{i}_{k}"]:
                fails.append(f"risk_{i}: 缺 {k}")
    return checks, fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="/app/work/case_index.json")
    ap.add_argument("--skeleton", default="/app/work/plan_skeleton.json")
    ap.add_argument("--fill", default="/app/work/fill.json")
    ap.add_argument("--power", default="/app/work/power.json")
    ap.add_argument("--out", default="/app/work/consistency.json")
    ap.add_argument("--case", default="/input/case.json")
    args = ap.parse_args()

    index = core.load_json(args.index) if Path(args.index).exists() else {}
    fill = core.load_json(args.fill) if Path(args.fill).exists() else {}
    power = core.load_json(args.power) if Path(args.power).exists() else {}
    skeleton = core.load_json(args.skeleton) if Path(args.skeleton).exists() else {}
    case = core.load_json(args.case) if Path(args.case).exists() else {}
    index["_case_obj"] = case
    index["_sources"] = case.get("sources") if isinstance(case, dict) else []

    raw_plan = {}
    if isinstance(fill, dict):
        for k in ("plan", "final_plan", "optimized_plan", "experiment_plan", "protocol", "scheme",
                  "plan_design", "experiment_design", "study_design", "实验方案", "方案"):
            v = fill.get(k)
            if isinstance(v, dict) and v:
                raw_plan = v
                break
    plan = norm_plan(raw_plan)
    case_text = core.text_blob(case)
    checks, fails, notes = check_plan(plan, index, power, case_text,
                                     fill.get("confirmations") if isinstance(fill, dict) else [])
    rc, rf = check_rationale(fill if isinstance(fill, dict) else {}, index)
    checks.update(rc)
    fails.extend(rf)
    oc, of = check_optimizations(fill if isinstance(fill, dict) else {})
    checks.update(oc)
    fails.extend(of)
    rk, rkf = check_risks(fill if isinstance(fill, dict) else {})
    checks.update(rk)
    fails.extend(rkf)

    domains = domain_check(plan, index)
    bad = [d for d in domains if d["status"] in ("violated", "off_grid")]
    checks["parameters_in_domain"] = not bad
    if bad:
        fails.append("parameters_in_domain: " + "; ".join(f"{d['parameter']}={d['value']} {d['detail']}" for d in bad))

    skel_gaps = skeleton.get("detail_gaps") or []
    missing = fill.get("missing_info") if isinstance(fill.get("missing_info"), list) else []
    checks["missing_info_nonempty"] = len(missing) > 0
    if not missing:
        fails.append("missing_info_nonempty: 至少写 1 条方案本身缺的信息")
    checks["gaps_declared"] = all(any(str(g).split(":")[0].split(".")[0] in str(m) for m in missing) for g in skel_gaps) if skel_gaps else True
    if skel_gaps and not checks["gaps_declared"]:
        notes.append("骨架缺口未全部进 missing_info：" + "; ".join(skel_gaps))

    out = {
        "checks": checks,
        "failures": fails,
        "notes": notes,
        "plan": plan,
        "domain_checks": domains,
        "all_pass": len(fails) == 0,
    }
    core.save_json(args.out, out)
    print(json.dumps({"checks": len(checks), "failed": len(fails), "domain_rows": len(domains)}, ensure_ascii=False))
    for f in fails:
        print("FAIL " + f)
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
