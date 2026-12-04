#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""compose.py (logic track) - merge rule findings and agent findings into result.json.

Drops findings whose quote cannot be located; records the drop in uncertainty.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_core import norm, quote_in_text, block_for_quote  # noqa: E402

SEV = ["critical", "major", "minor", "info"]
FACETS = ["claim_overreach", "citation_unsupported", "reasoning_gap", "section_mismatch",
          "fact_error", "norm", "norm_gap", "stats_report", "argument_jump"]
CORE = ["facts", "citation", "methods", "statistics", "argument", "norms"]
FACE_LABEL = {"facts": "事实核验", "citation": "引用支持", "methods": "方法设计",
              "statistics": "统计报告", "argument": "论证链", "norms": "学术规范"}
FACE_MAP = {"fact_error": "facts", "citation_unsupported": "citation",
            "section_mismatch": "argument", "claim_overreach": "argument",
            "reasoning_gap": "argument", "argument_jump": "argument",
            "norm": "norms", "norm_gap": "norms", "stats_report": "statistics"}
BAD_FIX = re.compile(r"(建议补充论证|建议加强|进一步完善|有待提高|需要更多研究|建议深入)")
REQUIRED_DEFAULT = ["case_id", "status", "main_result", "evidence", "uncertainty", "change_log"]


def load(path, default=None):
    if path and os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    return default


def contract_required(case):
    oc = (case or {}).get("output_contract") or {}
    holders = [oc, (oc.get("result_json") if isinstance(oc, dict) else None), case]
    for holder in holders:
        if not isinstance(holder, dict):
            continue
        for key in ("required_fields", "fields", "required"):
            fields = holder.get(key)
            if isinstance(fields, list) and fields and all(isinstance(x, str) for x in fields):
                return list(fields)
    return REQUIRED_DEFAULT


def quote_exists(blocks, quote):
    q = norm(quote)
    # CJK characters carry more meaning per character, so a shorter quote is still locatable
    if len(q) < (4 if re.search(r"[\u4e00-\u9fff]", q) else 8):
        return False, None
    pid = block_for_quote(blocks, q)
    return bool(pid), pid


def facet_of(f):
    """Keep rule facet names; accept a face name (facts/citation/...) from the model; else fall back."""
    fac = f.get("facet")
    if fac in FACETS:
        return fac
    if fac in FACE_LABEL:
        for rule_facet, face in FACE_MAP.items():
            if face == fac:
                return rule_facet
    return "argument_jump"


def normalize(items, blocks, source, dropped, start):
    out = []
    for f in items:
        loc = f.get("location") or {}
        quote = loc.get("quote") or f.get("quote") or ""
        ok, pid = quote_exists(blocks, quote)
        if not ok:
            dropped.append({"source": source, "quote": quote[:120], "why": "quote not found in source blocks"})
            continue
        if pid and loc.get("pid") != pid:
            loc["pid"] = pid
        block = next((b for b in blocks if b["pid"] == loc.get("pid")), None)
        if block:
            # rebuild the anchor from the block that really holds the quote
            loc["section"] = block.get("section")
            loc["page"] = block.get("page")
            loc["anchor"] = (("p%s / %s / %s" % (block.get("page"), block.get("section"), block["pid"]))
                             if block.get("page") else
                             ("%s / %s" % (block.get("section") or "Body", block["pid"])))
        sev = f.get("severity") if f.get("severity") in SEV else "minor"
        fix = (f.get("fix") or "").strip()
        if BAD_FIX.search(fix):
            fix += "（需给出可落地的改法：补什么证据、改哪一句、把哪个结论降级）"
        out.append({
            "id": "F%03d" % (start + len(out)),
            "facet": facet_of(f),
            "type": f.get("type") or "error",
            "severity": sev,
            "location": {"pid": loc.get("pid"), "section": loc.get("section"), "page": loc.get("page"),
                         "anchor": loc.get("anchor"), "quote": quote},
            "finding": (f.get("finding") or "").strip(),
            "basis": (f.get("basis") or "").strip(),
            "fix": fix,
            "confidence": f.get("confidence", 0.7),
            "source": source,
            "related_locations": f.get("related_locations") or [],
        })
    return out


THEMES = [
    ("overreach", ("越级", "超出设计", "overreach", "断言")),
    ("citation", ("悬空引用", "引用编号", "citation")),
    ("promise", ("承诺", "未交付", "promise")),
    ("numbers", ("数值", "不可复现")),
    ("hedge", ("模态", "强度不一致", "hedge")),
    ("table", ("图表编号", "图表引用", "不存在的表", "不存在的图")),
    ("refs", ("参考文献编号", "文献编号")),
    ("stats", ("统计报告", "效应量", "精确 p")),
]


def theme_of(f):
    text = (f.get("finding") or "").lower()
    for name, keys in THEMES:
        if any(k.lower() in text for k in keys):
            return name
    return None


def dedupe(findings):
    rank = {s: i for i, s in enumerate(SEV)}
    best, order_keys = {}, []
    for f in findings:
        key = (f["location"].get("pid"), norm(f["location"].get("quote"))[:50], f["facet"])
        if key not in best:
            best[key] = f
            order_keys.append(key)
            continue
        old = best[key]
        better = (rank.get(f["severity"], 9) < rank.get(old["severity"], 9) or
                  (rank.get(f["severity"], 9) == rank.get(old["severity"], 9) and
                   len(f.get("finding") or "") > len(old.get("finding") or "")))
        if better:
            f["related_locations"] = (f.get("related_locations") or []) + (old.get("related_locations") or [])
            best[key] = f
        else:
            old.setdefault("related_locations", []).extend(f.get("related_locations") or [])
    out = [best[k] for k in order_keys]
    # second pass: same defect theme across facets, merged into one row with related locations
    keep, merged = [], {}
    for f in out:
        theme = theme_of(f)
        if not theme:
            keep.append(f)
            continue
        if theme not in merged:
            keep.append(f)
            merged[theme] = f
            continue
        cur = merged[theme]
        better = (rank.get(f["severity"], 9) < rank.get(cur["severity"], 9) or
                  (rank.get(f["severity"], 9) == rank.get(cur["severity"], 9) and
                   len(f.get("finding") or "") > len(cur.get("finding") or "")))
        note = {"pid": f["location"].get("pid"), "quote": f["location"].get("quote"),
                "anchor": f["location"].get("anchor"), "note": f["finding"][:80]}
        if better:
            f["related_locations"] = (f.get("related_locations") or []) + [
                {"pid": cur["location"].get("pid"), "quote": cur["location"].get("quote"),
                 "anchor": cur["location"].get("anchor"), "note": cur["finding"][:80]}]
            keep[keep.index(cur)] = f
            merged[theme] = f
        else:
            cur["related_locations"] = (cur.get("related_locations") or []) + [note]
    out = keep
    out.sort(key=lambda f: (rank.get(f["severity"], 9), f["location"].get("pid") or ""))
    for i, f in enumerate(out, 1):
        f["id"] = "F%03d" % i
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="/app/work/index.json")
    ap.add_argument("--rule", default="/app/work/rule_findings.json")
    ap.add_argument("--agent", default="/app/work/agent_findings.json")
    ap.add_argument("--seed", default="/app/work/claims_seed.json")
    ap.add_argument("--out", default="/app/output/result.json")
    args = ap.parse_args(argv)

    index = json.load(open(args.index, encoding="utf-8"))
    blocks = index["blocks"]
    case = index.get("case") or {}
    rule = load(args.rule, {}) or {}
    agent = load(args.agent, {}) or {}

    rule_items = rule.get("rule_findings") or []
    agent_items = agent.get("agent_findings") or []
    dropped = []
    findings = normalize(rule_items, blocks, "rule", dropped, 0)
    findings += normalize(agent_items, blocks, "agent", dropped, len(findings))
    findings = dedupe(findings)

    checks = agent.get("facet_checks") or {}
    coverage = {k: {"label": FACE_LABEL[k], "checked": bool(checks.get(k)), "findings": 0,
                    "items_reviewed": int(checks.get(k + "_n", 0) or 0)} for k in CORE}
    for f in findings:
        face = FACE_MAP.get(f["facet"], "argument")
        f["face"] = face
        coverage[face]["findings"] += 1
        coverage[face]["checked"] = True
    unchecked = [k for k in CORE if not coverage[k]["checked"]]
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in SEV}
    reasons = []
    if unchecked:
        reasons.append("未覆盖: " + ", ".join(unchecked))
    if dropped:
        reasons.append("%d 条候选引句无法回查" % len(dropped))
    # a clean manuscript can legitimately produce zero findings; coverage gaps alone block success
    status = "success" if not reasons else ("partial" if blocks else "unable")

    claims = agent.get("claims") or []
    if not claims:
        seed = load(args.seed, {}) or {}
        claims = seed.get("claims") or []
    state_summary = {
        "passed": [k for k in CORE if coverage[k]["checked"] and coverage[k]["findings"] == 0],
        "problems": [f["id"] for f in findings if f["type"] in ("error", "norm_violation")],
        "to_verify": [f["id"] for f in findings if f["type"] == "insufficient_evidence"],
        "suggestions": [f["id"] for f in findings if f["type"] == "suggestion"],
        "not_checked": unchecked,
        "label": {"passed": "通过", "problems": "问题", "to_verify": "待复核",
                  "suggestions": "建议", "not_checked": "未检查"},
    }
    summary = agent.get("summary") or (
        "按主张—证据—推理链—章节一致性审查，共 %d 条问题（critical %d / major %d / minor %d）。" % (
            len(findings), counts["critical"], counts["major"], counts["minor"]))
    main_result = {
        "review_scope": agent.get("review_scope") or "摘要、引言、方法、结果、讨论（块级索引）",
        "summary": summary,
        "claims": claims,
        "state_summary": state_summary,
        "findings": findings,
        "cross_section": agent.get("cross_section") or [
            {"from_pid": f["location"].get("pid"), "to_pid": r.get("pid"),
             "issue": (f.get("finding") or "")[:80]}
            for f in findings for r in (f.get("related_locations") or [])][:6],
        "coverage": coverage,
        "checked_notes": agent.get("checked_notes") or {},
        "facet_ledger": [{"face": k, "label": FACE_LABEL[k], "checked": coverage[k]["checked"],
                          "findings": coverage[k]["findings"]} for k in CORE],
        "unchecked": unchecked,
        "severity_counts": counts,
        "next_actions": agent.get("next_actions") or [f["fix"] for f in findings[:3] if f.get("fix")],
    }
    evidence = [{"anchor": f["location"].get("anchor"), "quote": f["location"]["quote"],
                 "note": "%s｜%s｜%s" % (f["id"], f["facet"], f["finding"][:60])} for f in findings]
    uncertainty = list(agent.get("uncertainties") or [])
    if dropped:
        uncertainty.append({"item": "被丢弃的候选结论", "why": "引句无法回查", "next": "人工核对原文", "dropped": dropped})
    if unchecked:
        uncertainty.append({"item": "未覆盖", "why": "预算内未审查", "next": ", ".join(unchecked)})

    change_log = [
        {"step": "1", "action": "build_index", "detail": "%d blocks" % len(blocks)},
        {"step": "2", "action": "check_logic", "detail": "%d rule findings" % len(rule_items)},
        {"step": "3", "action": "agent_review", "detail": "%d agent findings" % len(agent_items)},
        {"step": "4", "action": "compose", "detail": "%d merged, %d dropped" % (len(findings), len(dropped))},
    ]
    required = contract_required(case)
    result = {"case_id": index.get("case_id") or case.get("case_id") or "unknown-case", "status": status}
    payload = {"main_result": main_result, "evidence": evidence, "uncertainty": uncertainty,
               "change_log": change_log, "sources": index.get("sources", []),
               "summary": main_result["summary"]}
    alias = {"result": "main_result", "review": "main_result", "output": "main_result",
             "review_report": "main_result", "report": "main_result",
             "source": "sources", "inputs": "sources", "files": "sources"}
    subfields = {
        "findings": main_result["findings"], "issues": main_result["findings"],
        "problems": main_result["findings"], "summary": main_result["summary"],
        "claims": main_result["claims"], "claim_stat_matrix": main_result["claims"],
        "severity_counts": counts, "cross_section": main_result["cross_section"],
        "next_actions": main_result["next_actions"], "coverage": coverage,
        "state_summary": state_summary, "unchecked": unchecked,
    }
    field_status = []
    for key in required:
        if key in result:
            field_status.append({"field": key, "mapped_to": key, "source": "builtin"})
            continue
        if key in payload:
            result[key] = payload[key]
            field_status.append({"field": key, "mapped_to": key, "source": "payload"})
            continue
        if key in subfields:
            result[key] = subfields[key]
            field_status.append({"field": key, "mapped_to": "main_result." + key, "source": "subfield"})
            continue
        target = alias.get(key, "main_result")
        result[key] = payload[target]
        field_status.append({"field": key, "mapped_to": target, "source": "alias",
                             "note": "契约字段名未预置，已映射为同名语义块"})
    # auditability is not optional: keep the audit block even when required_fields omit it
    for key in ("evidence", "uncertainty", "change_log"):
        if key not in result:
            result[key] = payload[key]
            field_status.append({"field": key, "mapped_to": key, "source": "always_on"})
    result["output_contract"] = {"required_fields": required, "echo": case.get("output_contract")}
    result["field_status"] = field_status
    result["checks"] = {"blocks": len(blocks), "findings": len(findings), "dropped": len(dropped),
                        "unchecked": unchecked,
                        "contract_filled": len(field_status)}
    result["provenance"] = {"inputs": index.get("sources", []),
                            "scripts": ["build_index.py", "check_logic.py", "claims_seed.py", "compose.py"]}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(result, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"status": status, "findings": len(findings), "dropped": len(dropped),
                      "severities": counts, "unchecked": unchecked}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
