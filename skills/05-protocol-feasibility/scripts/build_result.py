#!/usr/bin/env python3
"""build_result.py — 把 fill.json 的判断装配成 result.json，并做机器可核验的交叉检查。

装配顺序：
1) 解析 fill.json（模型写的七类约束、算术规格、风险、确认项、缺口、版本差异）；
2) 算术：模型规格 + 契约自动核对 → 逐条 Decimal 计算，操作数回验来源；
3) feasibility.evaluate：七类矩阵、确定性评分、参数域审计、硬约束强制降级；
4) 引句回验：每条 evidence 回到方案原文或合同字段，记录 exact/near/missing；
5) 输出 result.json + constraint_matrix.md + review_report.md。

用法：
  python3 build_result.py --case /input/case.json --index /app/work/case_index.json \
      --fill /app/work/fill.json --work /app/work --out /app/output
"""

import argparse
import datetime
import hashlib
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import arithmetic  # noqa: E402
import feasibility  # noqa: E402

ALIAS = {
    "plans": "plans", "candidate_plans": "plans", "plan_versions": "plans", "versions": "plans",
    "arithmetic": "arithmetic", "calculations": "arithmetic", "calc": "arithmetic",
    "risks": "risks", "risk_register": "risks",
    "confirmations": "confirmations", "confirmation": "confirmations",
    "missing_info": "missing_info", "missing_information": "missing_info", "gaps": "missing_info",
    "version_diff": "version_diff", "version_differences": "version_diff",
    "uncertainties": "uncertainties", "uncertainty": "uncertainties",
    "checks": "checks", "self_check": "checks",
    "case_id": "case_id", "status": "status", "status_reason": "status_reason",
    "evidence": "evidence", "review": "review",
    "limits": "limits", "limitations": "limits", "限制": "limits",
    "sources": "sources", "来源": "sources",
    "resource_status": "resource_status", "resources": "resource_status", "资源状态": "resource_status",
}


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def sha256_file(path):
    p = Path(path)
    if not p.exists():
        return ""
    h = hashlib.sha256()
    h.update(p.read_bytes())
    return h.hexdigest()[:16]


def check_evidence(c, case, plan_raw, pool=""):
    """证据回验：优先按 location 解析字段；否则在方案原文里找回引句。"""
    ev = str(c.get("evidence", "")).strip()
    # 机器核对把结论拼在引句后面（"｜机器核对：…"），回验只认前面的人工引句
    raw_ev = ev
    ev = re.split(r"[｜|]\s*(机器核对|参数域审计)[:：]", ev)[0].strip()
    loc = str(c.get("location", "")).strip()
    if not ev:
        if re.search(r"[｜|]\s*(机器核对|参数域审计)[:：]", raw_ev):
            return {"status": "auto_note", "ratio": 0.0, "detail": "无人工引句，只有机器核对结论"}
        return {"status": "missing", "ratio": 0.0, "detail": "evidence 为空"}
    # not_stated 的 evidence 是「缺口说明」而不是原文引句，不应按引句回验
    if str(c.get("state")) == "not_stated" and re.search(r"(未|缺|没有|无|not\b|missing|absent)", ev, re.I):
        return {"status": "declared_gap", "ratio": 0.0, "detail": "not_stated 的缺口说明，已记录缺什么"}
    # 多条引句用分号连接：逐条回验，任一条不过整体不过
    if re.search(r"[;；]", ev):
        parts = [x.strip() for x in re.split(r"[;；]", ev) if len(x.strip()) >= 4]
        if len(parts) >= 2:
            rs = []
            for p in parts:
                cc = dict(c)
                cc["evidence"] = p
                rs.append(check_evidence(cc, case, plan_raw, pool))
            st = [r["status"] for r in rs]
            if all(s in ("exact", "field") for s in st):
                return {"status": "exact", "ratio": 1.0, "detail": f"{len(parts)} 段引句全部命中"}
            if any(s == "missing" for s in st):
                bad = [p for p, s in zip(parts, st) if s == "missing"]
                return {"status": "missing", "ratio": 0.0, "detail": "未命中：" + "；".join(bad)[:200]}
            return {"status": "near", "ratio": 0.8, "detail": "部分引句近似命中"}
    # 合同字段引用写法： contracts.budget_cny = 8000
    m = re.match(r"^[\s`]*([A-Za-z0-9_\u4e00-\u9fff.\[\]-]+)[\s`]*[=:：][\s`]*(.+)$", ev)
    if m:
        path = m.group(1).strip()
        raw = core.get_path(case, path)
        if raw is not None:
            want = core.as_decimal(m.group(2))
            got = core.as_decimal(raw)
            if want is not None and got is not None and want == got:
                return {"status": "field", "ratio": 1.0, "path": path, "detail": "合同/字段值与引用一致"}
            if isinstance(raw, str) and core.norm(m.group(2)) in core.norm(raw):
                return {"status": "field", "ratio": 1.0, "path": path, "detail": "字段文本包含引用值"}
    if loc:
        raw = core.get_path(case, loc)
        if raw is not None:
            r = core.verify_quote(ev, raw)
            if r["status"] != "missing":
                r["path"] = loc + (("." + r["path"]) if r.get("path") and not r["path"].startswith("<") else "")
                r["detail"] = "按 location 定位后回验"
                return r
    r = core.verify_quote(ev, plan_raw)
    if r["status"] == "missing":
        r2 = core.verify_quote(ev, core.text_blob(case))
        if r2["status"] != "missing":
            r2["detail"] = "按 case.json 全文字段回验（含 sources/materials）"
            return r2
        if pool:
            r3 = core.verify_quote(ev, pool)
            if r3["status"] != "missing":
                r3["detail"] = "按输入材料汇总逐字回验（source_pool）"
                return r3
    r["detail"] = "按方案原文回验"
    return r


def norm_risk(r, i):
    if isinstance(r, str):
        return {"risk": r, "trigger": "方案未给出触发条件", "mitigation": "", "residual": "未评估", "source": "fill"}
    return {
        "risk": str(r.get("risk") or r.get("item") or f"风险{i + 1}"),
        "trigger": str(r.get("trigger") or r.get("cause") or ""),
        "mitigation": str(r.get("mitigation") or r.get("action") or ""),
        "residual": str(r.get("residual") or ""),
        "likelihood": str(r.get("likelihood", "")),
        "impact": str(r.get("impact", "")),
        "source": "fill",
    }


def auto_risks(plan_evals):
    """从机器核对失败项合成风险，保证风险清单不是空的。"""
    rows = []
    for p in plan_evals:
        for c in p["auto_checks"]:
            if c.get("passed"):
                continue
            rows.append({
                "risk": f"{p['plan_id']} {c['note']}",
                "trigger": c["expression"],
                "mitigation": "按合同上限下调样本量/申请追加预算/改排期，或转专家确认后再开工",
                "residual": "未验证：需重新计算并更新方案",
                "likelihood": "high",
                "impact": "schedule/cost",
                "source": "auto:" + c["id"],
            })
        for a in p["domain_audit"]:
            if a.get("status") in ("malformed_domain", "invalid_domain"):
                rows.append({
                    "risk": f"{p['plan_id']} 参数域定义无效：{a['parameter']}",
                    "trigger": a.get("detail", ""),
                    "mitigation": "向案例方确认有效上下限/步长；确认前不得把该参数判为满足",
                    "residual": "参数域未修正前，相关参数约束只能按未写明处理",
                    "likelihood": "high", "impact": "validity",
                    "source": "auto:domain_audit",
                })
            elif a.get("status") in ("out_of_range", "off_grid"):
                rows.append({
                    "risk": f"{p['plan_id']} 参数越界：{a['parameter']}",
                    "trigger": f"{a.get('value')} {a.get('detail')}",
                    "mitigation": "把参数改到参数域内并记录依据，或先做预实验验证边界",
                    "residual": "越界条件下设备/试剂是否可承受仍待确认",
                    "likelihood": "high", "impact": "validity",
                    "source": "auto:domain_audit",
                })
    return rows


def norm_confirmation(c, i):
    if isinstance(c, str):
        return {"item": c, "required": True, "status": "待确认", "action": "", "source": "fill"}
    return {
        "item": str(c.get("item") or c.get("name") or f"确认项{i + 1}"),
        "required": bool(c.get("required", True)),
        "status": str(c.get("status") or c.get("current") or "待确认"),
        "action": str(c.get("action") or c.get("how") or ""),
        "source": "fill",
    }


def default_confirmations(plan_evals):
    items = []
    for p in plan_evals:
        for c in p["auto_checks"]:
            if c["kind"] == "ethics":
                items.append({"item": f"{p['plan_id']} 伦理/安全审批", "required": True,
                              "status": "未确认（合同未显示已批准）", "action": "提交伦理审查并获得批件后再执行",
                              "source": "auto"})
    items.append({"item": "设备可用性与排期", "required": True, "status": "待设备管理员确认", "action": "按合同 booking 字段锁定档期", "source": "auto"})
    items.append({"item": "专家复核关键参数依据", "required": True, "status": "待复核", "action": "由课题组长签字确认参数来源", "source": "auto"})
    return items


def norm_missing(m):
    if isinstance(m, str):
        return {"item": m, "why": "方案未写明", "impact": "", "how_to_resolve": "", "source": "fill"}
    return {
        "item": str(m.get("item") or m.get("missing") or ""),
        "why": str(m.get("why") or m.get("reason") or ""),
        "impact": str(m.get("impact") or ""),
        "how_to_resolve": str(m.get("how") or m.get("next") or ""),
        "source": "fill",
    }


def norm_uncertainty(u):
    if isinstance(u, str):
        return {"item": u, "why": "未验证", "next": ""}
    return {"item": str(u.get("item") or ""), "why": str(u.get("why") or u.get("reason") or ""),
            "next": str(u.get("next") or u.get("action") or "")}


def norm_version_diff(v):
    if isinstance(v, str):
        return {"item": v, "change": "", "impact_facet": "", "evidence": ""}
    return {"item": str(v.get("item") or v.get("field") or ""),
            "change": str(v.get("change") or v.get("difference") or ""),
            "impact_facet": str(v.get("impact_facet") or v.get("facet") or ""),
            "evidence": str(v.get("evidence") or ""),
            "source": v.get("source", "fill")}


def auto_arith_from_checks(plan_evals):
    rows = []
    for p in plan_evals:
        for c in p["auto_checks"]:
            if c.get("no_arithmetic"):
                continue
            rows.append({
                "id": c["id"], "label": f"{p['plan_id']} {c['note']}", "op": "auto",
                "expression": c["expression"], "operands": c["operands"],
                "result": c["result"], "unit": c["unit"],
                "ok": all(o.get("verified") in ("verified", "assumption", "ref") for o in c["operands"]),
                "compare": {"op": "<=", "limit": "", "passed": bool(c["passed"])},
                "note": c["note"],
            })
    return rows


def build_report(index, plans, arithmetic_rows, risks, confirmations, missing, version_diff, checks, status, reason, resource_rows=None):
    L = [f"# 实验方案可行性审查报告（{index['case_id']}）", ""]
    L.append(f"状态：**{status}**（{reason}）")
    L.append("")
    L.append("## 一、约束矩阵（行=七类约束，列=方案版本）")
    L.append("")
    header = "| 约束类别 | " + " | ".join(p["plan_id"] for p in plans) + " |"
    sep = "|---|" + "---|" * len(plans)
    L.append(header)
    L.append(sep)
    for facet in feasibility.FACET_KEYS:
        cells = []
        for p in plans:
            c = next((x for x in p["constraints"] if x["facet"] == facet), None)
            cells.append(feasibility.STATE_LABEL.get(c["state"], c["state"]) if c else "-")
        L.append(f"| {feasibility.FACET_LABEL[facet]} | " + " | ".join(cells) + " |")
    L.append("")
    L.append("## 二、结论与评分")
    L.append("")
    L.append("| 方案 | 结论 | 可行性分 | 主要依据 |")
    L.append("|---|---|---|---|")
    for p in plans:
        L.append(f"| {p['plan_id']} | {p['verdict']} | {p['score']} | {p['verdict_reason']} |")
    L.append("")
    L.append("评分口径：加权分 Σ(七类权重 × 状态系数) 再扣惩罚（硬约束违反 -10/项、软约束违反 -5/项、缺信息 -3/项）；"
             "状态系数 met=1.0 / conflict=0.45 / not_stated=0.55 / violated=0；权重 "
             + "、".join(f"{feasibility.FACET_LABEL[k]}={feasibility.FACET_WEIGHT[k]}" for k in feasibility.FACET_KEYS) + "。")
    L.append("")
    L.append("## 三、逐项判断（每条带原文/合同依据）")
    L.append("")
    for p in plans:
        L.append(f"### {p['plan_id']}（{p['verdict']}，{p['score']}）")
        L.append("")
        L.append("| 约束 | 状态 | 判断 | 依据 | 补救 |")
        L.append("|---|---|---|---|---|")
        for c in p["constraints"]:
            ev = (c.get("evidence") or "").replace("|", "/")[:180]
            jd = (c.get("judgement") or "").replace("|", "/")[:160]
            fx = (c.get("fix") or "").replace("|", "/")[:120]
            flag = "（自动补）" if c.get("auto_filled") else ("（机器强制）" if c.get("auto_enforced") else "")
            L.append(f"| {c['label']}{flag} | {feasibility.STATE_LABEL.get(c['state'], c['state'])} | {jd} | {ev} | {fx} |")
        L.append("")
        if p["domain_audit"]:
            L.append("参数域审计：")
            for a in p["domain_audit"]:
                L.append(f"- {a['parameter']}：{a.get('value', '-')}，{a['detail']}（{a['path'] or a.get('path', '')}）")
            L.append("")
    L.append("## 四、真实算术（Decimal，操作数带来源）")
    L.append("")
    L.append("| 编号 | 表达式 | 结果 | 单位 | 结论 | 操作数来源 |")
    L.append("|---|---|---|---|---|---|")
    for a in arithmetic_rows:
        srcs = "; ".join(f"{o.get('value')}←{o.get('source')}" for o in a.get("operands", []))
        L.append(f"| {a['id']} | {a.get('expression', '')} | {a.get('result', '')} | {a.get('unit', '')} | "
                 f"{'通过' if a.get('ok') else '不通过'} | {srcs[:220]} |")
    L.append("")
    if resource_rows:
        L.append("### 4.1 资源与货期四态")
        L.append("")
        L.append("| 资源 | 合同状态 | 归类 | 已预约 | 货期/截止(天) | 货期可行 | 来源 |")
        L.append("|---|---|---|---|---|---|---|")
        for r in resource_rows:
            days = (f"{r.get('lead_time_days') or '-'}/{r.get('deadline_days') or '-'}")
            tk = "是" if r.get("time_ok") is True else ("否" if r.get("time_ok") is False else "不适用")
            L.append(f"| {r.get('item')} | {r.get('declared_status') or '未给出'} | {r.get('classification')} | "
                     f"{'是' if r.get('scheduled') else '否'} | {days} | {tk} | {r.get('source', '')} |")
        L.append("")
    L.append("## 五、版本差异（改了什么，影响哪条约束）")
    L.append("")
    L.append("| 项目 | 差异 | 影响约束 |")
    L.append("|---|---|---|")
    for d in version_diff:
        L.append(f"| {d['item']} | {d.get('change', '')} | {d.get('impact_facet', '')} |")
    L.append("")
    L.append("## 六、风险与异常处置")
    L.append("")
    L.append("| 风险 | 触发条件 | 处置 | 残余风险 |")
    L.append("|---|---|---|---|")
    for r in risks:
        L.append(f"| {r['risk']} | {r.get('trigger', '')} | {r.get('mitigation', '')} | {r.get('residual', '')} |")
    L.append("")
    L.append("## 七、确认项（未经确认不得写成可执行事实）")
    L.append("")
    L.append("| 确认项 | 必需 | 现状 | 下一步 |")
    L.append("|---|---|---|---|")
    for c in confirmations:
        L.append(f"| {c['item']} | {'是' if c['required'] else '否'} | {c['status']} | {c.get('action', '')} |")
    L.append("")
    L.append("## 八、方案本身缺失的信息")
    L.append("")
    for m in missing:
        L.append(f"- {m['item']}：{m.get('why', '')}；影响：{m.get('impact', '') or '未评估'}；补法：{m.get('how_to_resolve', '') or '需方案作者补充'}")
    L.append("")
    L.append("## 九、机器检查")
    L.append("")
    for k, v in checks.items():
        L.append(f"- {k}: {'pass' if v else 'FAIL'}")
    L.append("")
    return "\n".join(L)


def resource_audit(index):
    """把资源清单归到四态：已具备 / 可外协 / 需采购 / 不具备；并核对货期是否赶得上截止。"""
    rows = index.get("resources") or []
    deadline = None
    for n in index.get("contract_numbers") or []:
        if re.search(r"deadline|截止|工期上限|time_limit|max_days|最长工期", str(n.get("path", "")) + str(n.get("label", "")), re.I):
            deadline = core.as_decimal(n.get("value"))
            break
    out = []
    for r in rows:
        txt = core.norm(r.get("status") or "")
        if re.search(r"(不具备|不可用|故障|维修|停机|无货|缺货|unavailable|out\s*of\s*stock|broken)", txt, re.I):
            cls = "不具备"
        elif re.search(r"(外协|外包|委托|第三方|outsourc|contract\s*lab)", txt, re.I):
            cls = "可外协"
        elif re.search(r"(需采购|待采购|采购中|下单|purchase|order|to\s*be\s*procured)", txt, re.I):
            cls = "需采购"
        elif re.search(r"(已具备|已有|可用|在库|库存充足|available|in\s*stock|ready|booked|已预约|排满)", txt, re.I):
            cls = "已具备"
        else:
            cls = "未说明"
        lead = core.as_decimal(r.get("lead_time_days"))
        time_ok = None
        if cls == "需采购" and lead is not None and deadline is not None:
            time_ok = lead <= deadline
        out.append({
            "item": r.get("item"),
            "declared_status": r.get("status") or "",
            "classification": cls,
            "scheduled": bool(re.search(r"(booked|已预约|排满|占用)", txt, re.I)),
            "lead_time_days": str(lead) if lead is not None else "",
            "deadline_days": str(deadline) if deadline is not None else "",
            "time_ok": time_ok,
            "source": r.get("path", ""),
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--index", default="/app/work/case_index.json")
    ap.add_argument("--fill", default="/app/work/fill.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--sleep-seconds", type=int, default=0)
    args = ap.parse_args()

    if not Path(args.case).exists() or not Path(args.index).exists():
        print("ERROR: case.json 或 case_index.json 不存在；先跑 parse_case.py", file=sys.stderr)
        return 2
    case = core.load_json(args.case)
    index = core.load_json(args.index)
    fill = core.load_json(args.fill) if Path(args.fill).exists() else {}
    work = Path(args.work)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1) 算术
    spec_entries = []
    if isinstance(fill, dict):
        spec_entries = fill.get("arithmetic_spec") or []
    if not spec_entries and (work / "calc_spec.json").exists():
        spec = core.load_json(work / "calc_spec.json")
        spec_entries = spec.get("entries", spec) if isinstance(spec, dict) else spec
    arith_model = arithmetic.run_entries(case, spec_entries) if spec_entries else []

    # 2) 先算自动核对（依赖 case_index）
    pre_plans = feasibility.evaluate(index, fill, [])
    arith_auto = auto_arith_from_checks(pre_plans)
    arithmetic_rows = arith_model + arith_auto
    resource_rows = resource_audit(index)
    for a in arithmetic_rows:
        a.pop("result_dec", None)

    # 3) 正式评估（把算术 id 关联回方案）
    plan_evals = feasibility.evaluate(index, fill, arithmetic_rows)

    # 3b) 基线模式：没有模型判断时不得下可行/不可行结论，只保留可核验的事实
    baseline_mode = bool(isinstance(fill, dict) and fill.get("baseline_auto"))
    if baseline_mode:
        for p in plan_evals:
            p["score_if_judged"] = p["score"]
            p["score"] = None
            p["score_basis"]["not_scored_reason"] = "基线模式：未获得七类判断，评分不成立；score_if_judged 仅是若全部按 not_stated 计的参考值"
            p["verdict"] = "conditional"
            p["verdict_reason"] = "基线模式：七类约束未获人工/模型判定，不能给出可行或不可行结论；需按 fix 补齐后重跑"
            p["provisional"] = True

    # 4) 证据回验
    evidence_rows = []
    exact = near = ev_missing = 0
    pool_text = ""
    pool_path = index.get("source_pool") or ""
    if pool_path and Path(pool_path).exists():
        pool_text = core.read_text(Path(pool_path))
    for p in plan_evals:
        rec = next((x for x in index["plans"] if x["plan_id"] == p["plan_id"]), None)
        plan_raw = rec["raw"] if rec else {}
        for c in p["constraints"]:
            chk = check_evidence(c, case, plan_raw, pool_text)
            c["evidence_check"] = chk
            if chk["status"] in ("exact", "field"):
                exact += 1
            elif chk["status"] in ("near", "auto_note"):
                near += 1
                if chk["status"] == "near":
                    c["evidence_check"]["note"] = "近似命中：建议改成逐字引句"
            elif chk["status"] == "declared_gap":
                pass  # 缺口说明不是引句，不计 near/missing
            else:
                ev_missing += 1
            if c.get("evidence"):
                evidence_rows.append({
                    "claim": c.get("judgement") or c["label"],
                    "location": c.get("location") or chk.get("path", ""),
                    "quote": c.get("evidence"),
                    "verified": chk["status"],
                })

    # 5) 风险 / 确认项 / 缺口 / 版本差异
    risks = [norm_risk(r, i) for i, r in enumerate(fill.get("risks", []) if isinstance(fill, dict) else [])]
    auto_r = auto_risks(plan_evals)
    for r in auto_r:
        if r.get("source") == "auto:domain_audit" and "参数域定义无效" in r.get("risk", ""):
            if not any(x.get("risk") == r["risk"] for x in risks):
                risks.append(r)
    if len(risks) < 3:
        risks.extend(auto_r[: 3 - len(risks)])
    if len(risks) < 3:
        risks.extend([
            {"risk": "设备档期与材料货期不同步", "trigger": "排期在等待期内开始", "mitigation": "先锁定设备档期再下材料订单", "residual": "排期顺延", "source": "default"},
            {"risk": "样本量不足导致统计功效不够", "trigger": "可用样本低于设计 n×重复", "mitigation": "先做功效计算再定 n，或减少组数", "residual": "结论只能作探索性", "source": "default"},
            {"risk": "关键参数缺少依据", "trigger": "参数超出设备量程或文献区间", "mitigation": "查设备手册/预实验，越界即降级", "residual": "需专家复核", "source": "default"},
        ])
    auto_risk_n = sum(1 for r in risks if r.get("source") in ("auto", "default"))
    confirmations = [norm_confirmation(c, i) for i, c in enumerate(fill.get("confirmations", []) if isinstance(fill, dict) else [])]
    for d in default_confirmations(plan_evals):
        if not any(d["item"].split(" ")[-1] in c["item"] for c in confirmations):
            confirmations.append(d)
    missing = [norm_missing(m) for m in (fill.get("missing_info", []) if isinstance(fill, dict) else [])]
    auto_added_missing = 0
    for p in plan_evals:
        for c in p["constraints"]:
            if c["state"] == "not_stated":
                key = c["label"]
                if not any(key in m["item"] or c["facet"] in m["item"] for m in missing):
                    missing.append({
                        "item": f"{p['plan_id']}：{key}未写明",
                        "why": "方案原文没有给出该 facet 的取值或做法，不能默认满足",
                        "impact": "该项无法判定，需补充材料或按未满足处理",
                        "how_to_resolve": "由方案作者补充原文位置或实测数据",
                        "source": "auto",
                    })
                    auto_added_missing += 1
    uncertainties = [norm_uncertainty(u) for u in (fill.get("uncertainties", []) if isinstance(fill, dict) else [])]
    for c in [c for p in plan_evals for c in p["constraints"] if c.get("evidence_check", {}).get("status") == "missing" and c.get("evidence")]:
        uncertainties.append({"item": f"引句未能回验：{c['label']}", "why": "evidence 在方案原文中找不到逐字对应", "next": "改为原文逐字引句或删去该判断"})

    version_diff = [norm_version_diff(v) for v in (fill.get("version_diff", []) if isinstance(fill, dict) else [])]
    auto_diff = feasibility.auto_version_diff(index)
    covered = {d["item"] for d in version_diff}
    for d in auto_diff:
        if d["item"] not in covered:
            version_diff.append({
                "item": d["item"],
                "change": d.get("direction", ""),
                "impact_facet": feasibility.FACET_LABEL.get(d.get("facet"), d.get("facet", "")),
                "evidence": "; ".join(f"{c['plan_id']}={c['value']}" for c in d["changes"]),
                "source": "auto",
            })

    # 6) 检查项
    checks = {}
    checks["seven_facets_each_plan"] = bool(plan_evals) and all(len(p["constraints"]) >= 7 for p in plan_evals)
    checks["no_auto_filled_constraints"] = bool(plan_evals) and all(not c.get("auto_filled") for p in plan_evals for c in p["constraints"])
    checks["arithmetic_nonempty"] = len(arithmetic_rows) > 0
    checks["arithmetic_all_operands_sourced"] = all(
        o.get("verified") in ("verified", "assumption", "ref") for a in arithmetic_rows for o in a.get("operands", [])
    ) if arithmetic_rows else False
    checks["arithmetic_all_ok"] = all(a.get("ok") for a in arithmetic_rows) if arithmetic_rows else False
    checks["evidence_quotes_verified"] = ev_missing == 0
    checks["missing_info_covers_not_stated"] = all(
        any(c["label"] in m["item"] or c["facet"] in m["item"] for m in missing)
        for p in plan_evals for c in p["constraints"] if c["state"] == "not_stated"
    )
    checks["missing_info_items_sourced"] = all(m.get("source") in ("fill", "auto") for m in missing)
    checks["version_diff_nonempty"] = (len(version_diff) > 0) if len(plan_evals) >= 2 else True
    checks["risks_at_least_3"] = len(risks) >= 3
    checks["confirmations_have_required"] = all(isinstance(c.get("required"), bool) for c in confirmations) and len(confirmations) > 0
    checks["every_plan_has_verdict"] = bool(plan_evals) and all(p["verdict"] in ("feasible", "conditional", "infeasible") for p in plan_evals)
    auto_filled_total = sum(1 for p in plan_evals for c in p["constraints"] if c.get("auto_filled"))
    checks["judgement_present"] = bool(plan_evals) and not baseline_mode
    checks["resources_classified"] = all(r["classification"] != "未说明" for r in resource_rows if r["declared_status"].strip())
    checks["domain_definitions_valid"] = all(
        a.get("status") not in ("malformed_domain", "invalid_domain") for p in plan_evals for a in p["domain_audit"])

    # 7) 输出契约覆盖
    contract = index.get("output_contract", [])
    payload = {
        "case_id": index["case_id"],
        "status": "",
        "status_reason": "",
        "plans": [{k: v for k, v in p.items() if k != "constraint_extras"} for p in plan_evals],
        "arithmetic": arithmetic_rows,
        "resource_status": resource_rows,
        "limits": [],
        "sources": {},
        "risks": risks,
        "confirmations": confirmations,
        "missing_info": missing,
        "version_diff": version_diff,
        "uncertainties": uncertainties,
        "evidence": evidence_rows,
        "checks": checks,
        "constraint_matrix": {
            "facets": [{"key": k, "label": feasibility.FACET_LABEL[k], "weight": feasibility.FACET_WEIGHT[k]} for k in feasibility.FACET_KEYS],
            "plans": [{"plan_id": p["plan_id"], "verdict": p["verdict"], "score": p["score"],
                       "states": {c["facet"]: c["state"] for c in p["constraints"]}} for p in plan_evals],
        },
        "score_rubric": {
            "formula": "加权分 Σ(七类权重×状态系数) 再扣惩罚：硬约束违反 -10/项、软约束违反 -5/项、缺信息 -3/项；met=1.0, conflict=0.45, not_stated=0.55, violated=0",
            "weights": {k: feasibility.FACET_WEIGHT[k] for k in feasibility.FACET_KEYS},
            "verdict_rule": "硬约束违反且无补救，或可行性分<55 → infeasible；存在未满足项 → conditional；七类全满足 → feasible",
        },
    }
    covered_fields, gaps = [], []
    for field in contract:
        key = ALIAS.get(field.lower(), "")
        if key and key in payload:
            covered_fields.append(field)
        else:
            payload[field] = None
            gaps.append({"field": field, "reason": "case.json 的输出契约字段未在本 Skill 的字段表中定义，按 null 保留，需人工映射"})
    if contract:
        checks["output_contract_covered"] = len(gaps) == 0
    else:
        checks["output_contract_covered"] = True

    status = "success" if all(checks.values()) else "partial"
    if not index.get("plans"):
        status = "cannot_determine"
        missing.append({
            "item": "未在 case.json 中识别到候选方案列表",
            "why": "顶层字段为：" + "、".join(f"{k['key']}({k['type']})" for k in (index.get("top_keys") or [])[:12]),
            "impact": "无法逐方案做七类约束审查；只能报告可读到的合同数值与字段结构",
            "how_to_resolve": "把方案列表放到 plans/candidate_plans/候选方案 之下，或用 --plans-path 指定 JSON 路径",
            "source": "auto",
        })
    reason_map = {
        "success": "七类约束逐项有记录，算术与引句均通过机器回验",
        "partial": "已有完整结构，但存在未通过的机器检查：" + "、".join(k for k, v in checks.items() if not v),
        "cannot_determine": "未识别到候选方案；已保留可读字段与合同数值，不做无依据的可行性判断",
    }
    payload["status"] = status
    payload["status_reason"] = reason_map[status]
    if isinstance(fill, dict) and fill.get("status_reason"):
        payload["status_reason"] += "；" + str(fill["status_reason"])[:300]

    payload["provenance"] = {
        "inputs": [index["case_path"], index.get("task_path", "")],
        "case_sha256_16": sha256_file(index["case_path"]),
        "scripts": ["parse_case.py", "arithmetic.py", "feasibility.py", "build_result.py", "selfcheck.py"],
        "skill_version": "1.0.0",
        "generated_at": now(),
    }
    if isinstance(case, dict) and case.get("EXAMPLE") is True:
        payload["EXAMPLE"] = True
        payload["example_notice"] = str(case.get("example_notice") or "示例：合成数据，仅用于演示接口与自检，不是正式案例结果。")
        payload["provenance"]["inputs"] = ["examples/example_case.json"]
        payload["provenance"]["note"] = "示例输入为合成数据，价格/样本量/审批状态均不代表真实实验室"
    payload["change_log"] = [{"change": "由 fill.json 装配为 result.json；机器自动核对与参数域审计结果一并写入", "at": now()}]
    limits = []
    if baseline_mode:
        limits.insert(0, "基线模式：未获得模型判断，七类约束全部按 not_stated 处理，结论不具判定效力")
    if not plan_evals:
        limits.append("未识别到候选方案列表：未做任何逐方案可行性判断，需按 case.json 的实际结构补 plans 路径")
    if not index.get("contract_numbers"):
        limits.append("未识别到合同/价格/排期数值：预算、工期、样本量未做自动核对")
    if not index.get("domains"):
        limits.append("未识别到参数域（min/max/step/values）：参数越界只能按原文与设备量程判断")
    if ev_missing:
        limits.append(f"{ev_missing} 条判断的引句未能在原文逐字回验，已列入 uncertainties")
    if auto_filled_total:
        limits.append(f"{auto_filled_total} 条约束因方案未写明而自动补为 not_stated，已同步写入 missing_info")
    if auto_risk_n:
        limits.append(f"risks 中 {auto_risk_n} 条由约束状态机械派生（source=auto/default），非模型撰写")
    if auto_added_missing:
        limits.append(f"{auto_added_missing} 条 missing_info 由未写明的 facet 机械派生（source=auto），非模型补写")
    bad_res = [r for r in resource_rows if r["classification"] in ("不具备", "未说明")]
    if bad_res:
        limits.append("资源状态非「已具备」：" + "；".join(f"{r['item']}={r['classification']}" for r in bad_res[:6]))
    late_res = [r for r in resource_rows if r["time_ok"] is False]
    if late_res:
        limits.append("采购货期晚于截止：" + "；".join(f"{r['item']} {r['lead_time_days']}>{r['deadline_days']} 天" for r in late_res[:6]))
    if any(g for g in (index.get("output_contract") or []) if g not in payload):
        limits.append("输出契约中存在本 Skill 未定义字段，已按 null 保留并记录在 contract_gaps")
    payload["limits"] = limits or ["无：本案例的输入与输出契约均被完整覆盖"]

    def _rel(p):
        parts = Path(str(p or "")).parts
        if "examples" in parts:
            return "examples/" + "/".join(parts[parts.index("examples") + 1:])
        return Path(str(p)).name if p else ""

    payload["sources"] = {
        "case": _rel(index.get("case_path", "")),
        "task": _rel(index.get("task_path", "")),
        "quoted_fields": exact + near,
        "contract_numbers_used": len(index.get("contract_numbers") or []),
        "domains_used": len(index.get("domains") or []),
    }
    if index.get("source_pool"):
        payload["sources"]["materials"] = {
            "files": len(index.get("input_files") or []),
            "chars": index.get("source_chars") or 0,
            "note": "输入材料已汇总为 source_pool，用于引句逐字回验；不把材料当合同数值来源",
        }
    payload["contract_gaps"] = gaps
    payload["output_contract_coverage"] = {"fields": contract, "covered": covered_fields, "gaps": [g["field"] for g in gaps]}
    payload["result"] = {
        "plans": payload["plans"], "arithmetic": payload["arithmetic"], "resource_status": payload["resource_status"],
        "risks": payload["risks"],
        "confirmations": payload["confirmations"], "missing_info": payload["missing_info"],
        "version_diff": payload["version_diff"], "uncertainties": payload["uncertainties"],
        "checks": payload["checks"],
    }

    core.save_json(out_dir / "result.json", payload)
    core.write_text(out_dir / "constraint_matrix.md", build_report(
        index, plan_evals, arithmetic_rows, risks, confirmations, missing, version_diff, checks, status,
        payload["status_reason"], resource_rows))
    core.write_text(out_dir / "review_report.md", build_report(
        index, plan_evals, arithmetic_rows, risks, confirmations, missing, version_diff, checks, status,
        payload["status_reason"], resource_rows))
    core.save_json(work / "feasibility.json", {"plans": plan_evals, "version_diff_auto": auto_diff})

    print(f"status={status} plans={len(plan_evals)} arithmetic={len(arithmetic_rows)} "
          f"evidence(exact/near/missing)={exact}/{near}/{ev_missing} checks_fail={sum(1 for v in checks.values() if not v)}")
    print(f"result={out_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
