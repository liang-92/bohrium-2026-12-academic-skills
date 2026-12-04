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
    "task": "task", "task_description": "task", "instruction": "task",
    "main_changes": "edits", "revision_notes": "edits",
}


def read_task(input_dir):
    """Return the original task text, if the harness provided one."""
    for name in ("task.md", "TASK.md", "instruction.md"):
        path = os.path.join(input_dir, name)
        if os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read()
    return ""


def _dict(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


def _text(value):
    """Coerce a case/draft text field without leaking Python reprs."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(str(x) for x in value if x is not None)
    return "" if value is None else str(value)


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
    """Collect declared output fields from any plausible contract shape.

    Handles: {output_contract: {fields: [...]}}, {output_contract: [...]},
    {output_contract: "a,b"}, {required_fields: ...}, and nested schemas.
    """
    found = []

    def find(node, depth=0):
        if depth > 8:
            return
        if isinstance(node, dict):
            for k, v in node.items():
                if str(k).lower() in ("output_contract", "output_schema",
                                      "contract", "required_fields",
                                      "output_fields", "expected_fields"):
                    found.append(v)
                find(v, depth + 1)
        elif isinstance(node, list):
            for v in node:
                find(v, depth + 1)

    find(case)
    names = []
    for obj in found:
        items = []
        if isinstance(obj, dict):
            for key in ("fields", "required", "properties", "keys", "items"):
                if isinstance(obj.get(key), list):
                    items = obj[key]
                    break
                if isinstance(obj.get(key), dict):
                    items = list(obj[key].keys())
                    break
                if isinstance(obj.get(key), str):
                    items = re.split(r"[,;\s]+", obj[key])
                    break
            if not items:
                items = [k for k in obj.keys()
                         if k not in ("description", "notes", "version")]
        elif isinstance(obj, list):
            items = obj
        elif isinstance(obj, str):
            items = re.split(r"[,;\s]+", obj)
        for it in items:
            if isinstance(it, str):
                names.append(it.strip())
            elif isinstance(it, dict):
                n = it.get("name") or it.get("field") or it.get("key") or it.get("id")
                if isinstance(n, str):
                    names.append(n.strip())
    seen, out = set(), []
    for n in names:
        if n and n not in seen and not n.startswith("#"):
            seen.add(n)
            out.append(n)
    return out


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

    draft_obj = _dict(common.read_json(os.path.join(args.work, "draft.json"), {}))
    edits_path = os.path.join(args.work, "edits.json")
    edits_obj = _dict(common.read_json(edits_path, {}))
    # An explicit empty edit list is a real decision ("the draft is already
    # accurate"), not a missing file.  Only fall back to suggest.py when the
    # caller did not provide an edits decision at all.
    edits_declared = os.path.isfile(edits_path) and ("edits" in edits_obj)
    scan = _dict(common.read_json(os.path.join(args.work, "scan.json"), {}))
    case = _dict(common.read_json(args.case, {})) if os.path.isfile(args.case) else {}
    case_id = _text(draft_obj.get("case_id") or case.get("case_id") or case.get("id") or "unknown")
    task = read_task(os.path.dirname(os.path.abspath(args.case)) if args.case else "/input")

    original = _text(draft_obj.get("text"))
    input_shape_bad = []
    if "edits" in edits_obj and not isinstance(edits_obj.get("edits"), list):
        input_shape_bad.append("edits 不是列表")
    if "kept" in edits_obj and not isinstance(edits_obj.get("kept"), list):
        input_shape_bad.append("kept 不是列表")
    if "uncertainties" in edits_obj and not isinstance(edits_obj.get("uncertainties"), list):
        input_shape_bad.append("uncertainties 不是列表")
    if not original:
        fields = contract_fields(case)
        result = {
            "case_id": case_id, "status": "cannot_determine",
            "status_reason": "没有可用原稿；未生成改写稿",
            "task": task,
            "result": {"text": ""}, "edits": [], "kept": [],
            "conservation": None, "uncertainties": [], "checks": {},
            "contract_coverage": {"declared": fields, "mapped": {},
                                  "missing": fields},
            "output_contract": {f: None for f in fields},
        }
        common.write_json(os.path.join(args.out, "result.json"), result)
        print("ASSEMBLE cannot_determine: no original")
        return 0

    edits = _list(edits_obj.get("edits"))
    kept = _list(edits_obj.get("kept"))
    user_unc = _list(edits_obj.get("uncertainties"))
    explicit_status = _text(edits_obj.get("status")).strip()
    edits_source = "model" if edits else "none"
    if any(not isinstance(e, dict) for e in edits):
        input_shape_bad.append("有 edit 不是对象")
        edits = [e for e in edits if isinstance(e, dict)]
    if any(not isinstance(k, dict) for k in kept):
        input_shape_bad.append("有 kept 记录不是对象")
        kept = [k for k in kept if isinstance(k, dict)]
    user_unc = [u for u in user_unc if isinstance(u, dict)]
    for item in input_shape_bad:
        user_unc.append({
            "item": "edits.json 字段类型不合规",
            "why": item,
            "next": "按 schema 写成 edits[] / kept[] / uncertainties[]；本轮已忽略不合规项"})
    if not edits and not args.no_auto and not edits_declared:
        # No hand-written edit list: apply the conservative rule-generated one
        # rather than shipping the draft untouched.
        import suggest
        scan = _dict(common.read_json(os.path.join(args.work, "scan.json"), {}))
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
    # An explicit zero-edit decision with no kept list still deserves the
    # protected-sentence record; an explicit kept:[] is respected as-is.
    if not edits and not kept and edits_declared and "kept" not in edits_obj:
        import suggest
        kept = suggest.kept_from_scan(scan)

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
        "input_shape_valid": not input_shape_bad,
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
    materials = _list(draft_obj.get("materials"))
    if not materials or not any(
            isinstance(m, dict) and m.get("role") in ("record", "paper")
            for m in materials):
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
    for ev in _list(edits_obj.get("evidence")):
        if isinstance(ev, dict) and ev.get("claim"):
            evidence.append(ev)

    status, reason = "success", ""
    if explicit_status in ("refused", "cannot_determine", "partial"):
        status = explicit_status
        reason = edits_obj.get("status_reason") or "调用方显式声明的状态"
    elif input_shape_bad:
        status = "partial"
        reason = "edits.json 字段类型不合规：%s；已忽略不合规项" % "、".join(input_shape_bad)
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
        "task": task,
        "edits": edits, "kept": kept,
        "edits_source": edits_source,
        "conservation": guard, "guard": guard, "evidence": evidence,
        "candidates": _list(scan.get("candidates")),
        "protected": _list(scan.get("protected")),
        "kept_counterexamples": _list(scan.get("kept_counterexamples")),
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
        "candidates": _list(scan.get("candidates")),
        "protected": _list(scan.get("protected")),
        "kept_counterexamples": _list(scan.get("kept_counterexamples")),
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
