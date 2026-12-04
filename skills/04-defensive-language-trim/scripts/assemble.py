# -*- coding: utf-8 -*-
"""Step 4: assemble the deliverable. Applies edits, runs the conservation
guard, mirrors every output_contract field, and writes:
  /app/output/result.json      machine result
  /app/output/revision.md      editable full revised discussion
  /app/output/edit-ledger.md   human-readable before/after/reason table

Usage:
  python3 assemble.py --case /input/case.json --work /app/work --out /app/output
"""
import argparse
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import rewrite_guard  # noqa: E402

ALIASES = {
    "result.text": "result.text",
    "text": "result.text", "revised_text": "result.text",
    "revision": "result.text", "final_text": "result.text",
    "cleaned_text": "result.text", "rewritten_text": "result.text",
    "trimmed_text": "result.text", "output_text": "result.text",
    "final_revision": "result.text",
    "revised": "result.text", "discussion": "result.text",
    "edits": "edits", "changes": "edits", "change_records": "edits",
    "edit_log": "edits", "edit_records": "edits", "modifications": "edits",
    "kept": "kept", "retained": "kept", "kept_hedges": "kept",
    "necessary_limits": "kept",
    "candidates": "candidates", "redundancies": "candidates",
    "protected": "protected", "kept_counterexamples": "kept_counterexamples",
    "counterexamples": "kept_counterexamples", "false_positives": "kept_counterexamples",
    "conservation": "conservation", "guard": "conservation",
    "evidence": "evidence", "sources": "evidence",
    "uncertainties": "uncertainties", "uncertainty": "uncertainties",
    "status": "status", "status_reason": "status_reason",
    "case_id": "case_id", "checks": "checks",
    "main_changes": "edits", "revision_notes": "edits",
}


def resolve(node, path):
    """Walk a dotted path into the result payload; return (value, found)."""
    cur = node
    for part in str(path).split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None, False
    return cur, True


def contract_fields(case):
    """output_contract may be a dict, a list, or {'fields': [...]}."""
    obj = None

    def find(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "output_contract":
                    return v
                got = find(v)
                if got is not None:
                    return got
        elif isinstance(node, list):
            for v in node:
                got = find(v)
                if got is not None:
                    return got
        return None

    obj = find(case)
    if obj is None:
        return []
    if isinstance(obj, dict):
        if isinstance(obj.get("fields"), list):
            items = obj["fields"]
        else:
            items = list(obj.keys())
    elif isinstance(obj, list):
        items = obj
    else:
        items = []
    names = []
    for it in items:
        if isinstance(it, str):
            names.append(it)
        elif isinstance(it, dict):
            n = it.get("name") or it.get("field") or it.get("key")
            if n:
                names.append(n)
    return [n for n in names if isinstance(n, str)]


def kept_valid(kept):
    bad = []
    for i, k in enumerate(kept):
        if not (k.get("text") or "").strip():
            bad.append({"i": i, "code": "empty_text"})
        if k.get("criterion") not in rewrite_guard.KEPT_CRITERIA:
            bad.append({"i": i, "code": "bad_criterion",
                        "criterion": k.get("criterion")})
        if not (k.get("basis") or "").strip():
            bad.append({"i": i, "code": "empty_basis"})
        if not (k.get("location") or "").strip():
            bad.append({"i": i, "code": "empty_location"})
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--example", action="store_true")
    ap.add_argument("--no-auto", action="store_true",
                    help="do not fall back to rule-generated edits")
    args = ap.parse_args(argv)

    draft_obj = common.read_json(os.path.join(args.work, "draft.json"), {}) or {}
    edits_obj = common.read_json(os.path.join(args.work, "edits.json"), {}) or {}
    scan = common.read_json(os.path.join(args.work, "scan.json"), {}) or {}
    case = common.read_json(args.case, {}) if os.path.isfile(args.case) else {}
    case_id = str(draft_obj.get("case_id") or case.get("case_id") or case.get("id") or "unknown")

    original = draft_obj.get("text", "")
    if not original:
        fields = contract_fields(case)
        result = {
            "case_id": case_id, "status": "cannot_determine",
            "status_reason": "没有可用原稿；未生成改写稿",
            "result": {"text": ""}, "edits": [], "kept": [],
            "conservation": None, "uncertainties": [], "checks": {},
            "contract_coverage": {"declared": fields, "mapped": {},
                                  "missing": fields},
            "output_contract": {f: None for f in fields},
        }
        common.write_json(os.path.join(args.out, "result.json"), result)
        print("ASSEMBLE cannot_determine: no original")
        return 0

    edits = edits_obj.get("edits") or []
    kept = edits_obj.get("kept") or []
    user_unc = edits_obj.get("uncertainties") or []
    explicit_status = (edits_obj.get("status") or "").strip()
    edits_source = "model"
    if not edits and not args.no_auto:
        # No hand-written edit list: apply the conservative rule-generated one
        # rather than shipping the draft untouched.
        import suggest
        scan = common.read_json(os.path.join(args.work, "scan.json"), {}) or {}
        auto = suggest.prune(common.canon(original),
                             suggest.build(common.canon(original), scan))
        if auto:
            edits, edits_source = auto, "auto-suggest"
            if not kept:
                kept = suggest.kept_from_scan(scan)
            user_unc = list(user_unc) + [{
                "item": "改稿由规则自动生成（未人工逐条复核）",
                "why": "work/edits.json 缺失，assemble 用了 suggest.py 的保守删除",
                "next": "如需更高把握，按 work/scan.json 复核后再写 edits.json"}]
    if isinstance(edits, list):
        for i, ed in enumerate(edits, 1):
            ed.setdefault("id", "e%02d" % i)

    revised, applied, apply_problems = rewrite_guard._apply_edits(
        common.canon(original), edits)
    length_just = (edits_obj.get("length_justification") or "").strip()
    min_ratio = 0.65 if length_just else 0.75
    guard = rewrite_guard.check(original, revised, edits, min_ratio=min_ratio)

    # kept[] 是可核验记录：原句若已被部分改写，就不能再声称“原样保留”。
    if kept:
        flat = common.canon(revised)
        stale = [k for k in kept
                 if common.canon(str(k.get("text") or "")) not in flat]
        if stale:
            kept = [k for k in kept if k not in stale]
            user_unc = list(user_unc) + [{
                "item": "部分 kept 句已随改稿变动",
                "why": "%d 条保护句被局部改写，已从 kept 移除，避免记录与正文不符"
                       % len(stale),
                "next": "如需保留整句，撤销该句内的删除；否则按新正文复核"}]

    bad_kept = kept_valid(kept)
    checks = {
        "draft_found": True,
        "edits_applied": not apply_problems,
        "edits_traceable": guard["edits_traceable"]["ok"],
        "numbers_preserved": guard["numbers"]["ok"],
        "units_preserved": guard["units"]["ok"],
        "citations_preserved": guard["citations"]["ok"],
        "figure_refs_preserved": guard["figure_table_refs"]["ok"],
        "negation_modal_preserved": guard["negation_modal"]["ok"],
        "causal_scope_preserved": guard["causal_scope"]["ok"],
        "length_in_range": guard["length"]["ok"],
        "kept_items_valid": not bad_kept,
        "conservation_all_pass": guard["all_pass"],
    }

    uncertainties = list(user_unc)
    if not draft_obj.get("materials") or not any(
            m.get("role") in ("record", "paper") for m in draft_obj.get("materials", [])):
        uncertainties.append({
            "item": "研究记录缺失或未被识别",
            "why": "输入中没有可读的研究记录/论文材料，必要限定的判定只能依据原稿内部一致性",
            "next": "提供研究记录文件，或由作者确认哪句限定有材料依据"})
    if bad_kept:
        uncertainties.append({"item": "kept[] 字段不合规", "why": bad_kept,
                              "next": "补齐 criterion/basis/location"})

    # evidence: kept items always; edits can add their own evidence list
    evidence = []
    for k in kept:
        evidence.append({
            "claim": "保留必要限定（%s）" % k.get("criterion", "other"),
            "location": k.get("location", ""),
            "quote": (k.get("text") or "")[:300],
        })
    for ev in (edits_obj.get("evidence") or []):
        if isinstance(ev, dict) and ev.get("claim"):
            evidence.append(ev)

    status, reason = "success", ""
    if explicit_status in ("refused", "cannot_determine", "partial"):
        status = explicit_status
        reason = edits_obj.get("status_reason") or "调用方显式声明的状态"
    elif apply_problems or bad_kept or not guard["all_pass"]:
        status = "partial"
        bits = []
        if apply_problems:
            bits.append("%d 条 edit 无法落地" % len(apply_problems))
        if bad_kept:
            bits.append("%d 条 kept 记录不合规" % len(bad_kept))
        if not guard["all_pass"]:
            bits.append("守恒校验未全通过: %s"
                        % ", ".join(i["code"] for i in guard["issues"])[:160])
        reason = "；".join(bits)
    else:
        reason = ("原稿已符合编辑要求，保持原样（0 处修改，%d 句必要限定有判据）"
                  % len(kept)) if not edits else (
                  "完成逐句最小修改：%d 处改动、%d 句必要限定保留，守恒校验全通过"
                  % (len(edits), len(kept)))

    # output_contract mirror
    fields = contract_fields(case)
    payload = {
        "result": {"text": revised}, "output": {"text": revised},
        "edits": edits, "kept": kept,
        "edits_source": edits_source,
        "conservation": guard, "guard": guard, "evidence": evidence,
        "candidates": scan.get("candidates") or [],
        "protected": scan.get("protected") or [],
        "kept_counterexamples": scan.get("kept_counterexamples") or [],
        "uncertainties": uncertainties, "status": status,
        "status_reason": reason, "case_id": case_id, "checks": checks,
    }
    contract_out, coverage = {}, {"declared": fields, "mapped": {}, "missing": []}
    for f in fields:
        target = ALIASES.get(f) or f
        val, ok = resolve(payload, target)
        if ok and val is not None:
            contract_out[f] = val
            coverage["mapped"][f] = target
        else:
            contract_out[f] = None
            coverage["missing"].append(f)
    if fields and not coverage["missing"]:
        checks["contract_full"] = True
    elif fields:
        checks["contract_full"] = False
        if status == "success":
            status, reason = "partial", "output_contract 有字段无法映射，已置 null 并说明"

    result = {
        "case_id": case_id,
        "status": status,
        "status_reason": reason,
        "result": {"text": revised},
        "edits": edits,
        "kept": kept,
        "conservation": guard,
        "evidence": evidence,
        "candidates": scan.get("candidates") or [],
        "protected": scan.get("protected") or [],
        "kept_counterexamples": scan.get("kept_counterexamples") or [],
        "uncertainties": uncertainties,
        "checks": checks,
        "edits_source": edits_source,
        "contract_coverage": coverage,
        "output_contract": contract_out if fields else {},
        "length_justification": length_just or (
            "未提供人工精简说明：保留比 %.4f（%d→%d 字符），高于阈值 %.2f，按无实质删减处理"
            % (guard["length"].get("ratio") or 0.0,
               guard["length"].get("before_chars") or 0,
               guard["length"].get("after_chars") or 0,
               guard["length"].get("min_ratio") or min_ratio)),
        "source_snapshot": {
            "source": draft_obj.get("source"),
            "chars": len(common.canon(original)),
            "sha256": common.sha256_text(common.canon(original)),
            "text": common.canon(original),
        },
        "provenance": {
            "inputs": [] if args.example else (
                [args.case] if os.path.isfile(args.case) else []),
            "work": ["work/draft.json", "work/edits.json"],
            "scripts": ["scripts/defensive_scan.py", "scripts/rewrite_guard.py",
                        "scripts/suggest.py", "scripts/assemble.py",
                        "scripts/selfcheck.py"],
            "edits_source": edits_source,
            "guard_version": "conservation-1.0",
        },
        "EXAMPLE": bool(args.example),
    }
    common.write_json(os.path.join(args.out, "result.json"), result)

    # editable markdown deliverable
    title = case.get("title") or "修订稿"
    md = ["# %s" % title, "",
          "> 本文件由 defensive-redundancy-trimmer 生成：逐句最小修改，守恒校验见 result.json。", "",
          revised, ""]
    with open(os.path.join(args.out, "revision.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md))

    # human-readable ledger
    with open(os.path.join(args.out, "edit-ledger.md"), "w", encoding="utf-8") as fh:
        fh.write("# 修改账（before → after → reason）\n\n")
        fh.write("| id | 位置 | 类型 | 原句 | 改句 | 理由 | 风险 |\n")
        fh.write("|---|---|---|---|---|---|---|\n")
        for ed in edits:
            row = [ed.get("id", ""), ed.get("location", ""), ed.get("kind", ""),
                   (ed.get("before") or "").replace("|", "\\|"),
                   (ed.get("after") or "").replace("|", "\\|"),
                   (ed.get("reason") or "").replace("|", "\\|"),
                   str(ed.get("risk", ""))]
            fh.write("| " + " | ".join(row) + " |\n")
        fh.write("\n## 保留的必要限定\n\n")
        for k in kept:
            fh.write("- **%s** %s — %s（%s）\n" % (
                k.get("location", ""), k.get("criterion", ""),
                (k.get("text") or "")[:160], k.get("basis", "")))

    print("ASSEMBLE %s | edits=%d kept=%d ratio=%.3f issues=%d"
          % (status, len(edits), len(kept), guard["length"]["ratio"],
             len(guard["issues"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
