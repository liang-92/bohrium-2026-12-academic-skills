#!/usr/bin/env python3
"""Assemble result.json from segments + glossary + translated fill, then audit it.

Two modes
  assemble : merge the agent-written translations into the final contract
  check    : recompute term consistency, coverage and conservation on a result

Fill file (written by the translating agent, not by this script):
{
  "case_id": "...",
  "status": "success|partial|cannot_determine|refused",
  "status_reason": "...",
  "translations": {"S0001": {"target_text": "...", "notes": "...", "locked_terms": ["..."]}},
  "glossary_targets": {"source term": "锁定译名"},
  "untranslated": [{"seg_id": "S0002", "reason": "no text layer"}],
  "uncertainties": [{"item": "...", "why": "...", "next": "..."}]
}
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

TYPE_BUCKETS = {
    "title": "paragraphs", "heading": "paragraphs", "abstract": "paragraphs",
    "body": "paragraphs", "figure_caption": "figure_captions",
    "table_caption": "table_headers", "table_header": "table_headers",
    "table_row": "table_headers",
    "equation": "equations", "reference": "references",
}


def source_location(seg):
    page = seg.get("page")
    if page is not None:
        return "p.%s / %s" % (page, seg.get("seg_id"))
    return "para:%s" % seg.get("seg_id")


def load_segments(path):
    payload = common.load_json(path)
    if isinstance(payload, list):
        return payload, []
    if not isinstance(payload, dict):
        raise SystemExit("segments file must be a JSON object with 'segments' or a list: %s" % path)
    segments = payload.get("segments", [])
    if not isinstance(segments, list):
        raise SystemExit("segments field must be a list: %s" % path)
    return segments, payload.get("warnings", []) or []


def load_glossary(path):
    payload = common.load_json(path)
    if isinstance(payload, list):
        return payload, []
    if not isinstance(payload, dict):
        raise SystemExit("glossary file must be a JSON object with 'entries' or a list: %s" % path)
    entries = payload.get("entries", [])
    if not isinstance(entries, list):
        raise SystemExit("glossary entries field must be a list: %s" % path)
    return entries, payload.get("conflicts", []) or []


def assemble(args):
    segments, seg_warnings = load_segments(args.segments)
    glossary_entries, glossary_seed_conflicts = load_glossary(args.glossary)
    fill = common.load_json(args.fill) if args.fill and os.path.exists(args.fill) else {}

    translations = fill.get("translations", {})
    if isinstance(translations, list):
        translations = {t.get("seg_id"): t for t in translations if isinstance(t, dict)}
    targets = {common.norm_key(k): v for k, v in (fill.get("glossary_targets") or {}).items()
               if isinstance(k, str)}
    untranslated_fill = {u.get("seg_id"): u.get("reason", "")
                        for u in fill.get("untranslated", []) if isinstance(u, dict)}

    translation = []
    pairs = []
    segment_conservation = []
    missing_targets = []
    for seg in segments:
        seg_id = seg.get("seg_id")
        item = translations.get(seg_id) or {}
        target = (item.get("target_text") or "").strip() if isinstance(item, dict) else ""
        if target:
            status = "partial" if item.get("partial") is True else "translated"
        else:
            status = "untranslated"
        if not target:
            missing_targets.append(seg_id)
        record = {
            "seg_id": seg_id,
            "seq": seg.get("seq"),
            "type": seg.get("type"),
            "section": seg.get("section"),
            "source_location": source_location(seg),
            "page": seg.get("page"),
            "source_text": seg.get("text", ""),
            "target_text": target,
            "notes": (item.get("notes") if isinstance(item, dict) else "") or "",
            "locked_terms": (item.get("locked_terms") if isinstance(item, dict) else []) or [],
            "translation_status": status,
            "flags": seg.get("flags", []),
        }
        translation.append(record)
        if target:
            pair = common.conservation_pair(seg.get("text", ""), target)
            pairs.append(pair)
            failed = [key for key, value in pair.items() if value.get("pass") is False]
            segment_conservation.append({"seg_id": seg_id, "failed": failed,
                                          "missing": {key: pair[key]["missing"]
                                                      for key in failed}})
        else:
            segment_conservation.append({"seg_id": seg_id, "failed": ["untranslated"],
                                          "missing": []})

    # glossary: skeleton terms + targets locked by the agent
    glossary = []
    known = {}
    fill_conflicts = []
    for entry in glossary_entries:
        source = entry.get("source_term", "")
        key = common.norm_key(source)
        target = (entry.get("target_term") or "").strip()
        fill_target = targets.get(key)
        if isinstance(fill_target, str) and fill_target.strip():
            if target and fill_target.strip() != target:
                fill_conflicts.append({
                    "source_term": source,
                    "target_terms": [target, fill_target.strip()],
                    "resolution": "kept the locked term %r; fill variant rejected" % target,
                    "resolved": True,
                })
            elif not target:
                target = fill_target.strip()
        basis = entry.get("basis") or ("locked during translation" if target else
                                       "pending: no target locked")
        item = {
            "source_term": source,
            "target_term": target or None,
            "category": entry.get("category", "term"),
            "first_occurrence": entry.get("first_occurrence"),
            "abbr": entry.get("abbr", ""),
            "basis": basis,
            "occurrences": entry.get("occurrences", 1),
            "status": "locked" if target else "pending",
        }
        glossary.append(item)
        known[key] = item
    # agent-added terms not present in the skeleton
    for key, value in targets.items():
        if key in known or not isinstance(value, str) or not value.strip():
            continue
        first_seg = next((s.get("seg_id") for s in segments
                          if common.norm_key(key) in common.norm_key(s.get("text", ""))), None)
        item = {"source_term": key, "target_term": value.strip(), "category": "agent_added",
                "first_occurrence": first_seg, "abbr": "", "basis": "locked during translation",
                "occurrences": 1, "status": "locked"}
        glossary.append(item)

    coverage = {}
    for bucket in ("paragraphs", "figure_captions", "table_headers", "equations", "references"):
        expected = sum(1 for s in segments if TYPE_BUCKETS.get(s.get("type")) == bucket)
        translated = sum(1 for t in translation
                         if TYPE_BUCKETS.get(t.get("type")) == bucket and t.get("target_text"))
        coverage[bucket] = {"expected": expected, "translated": translated}

    conservation = common.merge_conservation(pairs) if pairs else {
        key: {"expected": 0, "preserved": 0, "missing": [], "pass": "not_applicable"}
        for key in ("numbers", "units", "equation_numbers", "citation_markers",
                    "negation", "modality")
    }

    untranslated = []
    for seg_id in missing_targets:
        untranslated.append({"seg_id": seg_id,
                             "reason": untranslated_fill.get(seg_id) or "not translated"})
    for seg_id, reason in untranslated_fill.items():
        if seg_id not in missing_targets:
            untranslated.append({"seg_id": seg_id, "reason": reason or "reported by agent"})

    uncertainties = list(fill.get("uncertainties", []))
    warnings = list(seg_warnings)
    for warning in warnings:
        uncertainties.append({"item": "segmentation", "why": warning,
                              "next": "inspect the source file at the reported location"})
    if coverage["paragraphs"]["translated"] < coverage["paragraphs"]["expected"]:
        uncertainties.append({
            "item": "untranslated paragraphs",
            "why": "%d of %d paragraph units have no translation" % (
                coverage["paragraphs"]["expected"] - coverage["paragraphs"]["translated"],
                coverage["paragraphs"]["expected"]),
            "next": "translate the listed seg_ids before claiming full coverage",
        })
    conflicts = common.glossary_conflicts(glossary) + fill_conflicts
    for conflict in glossary_seed_conflicts:
        if isinstance(conflict, dict) and conflict.get("source_term"):
            conflicts.append({
                "source_term": conflict["source_term"],
                "target_terms": conflict.get("target_terms", []),
                "resolution": "kept the previously locked target",
                "resolved": True,
            })
    if conflicts:
        uncertainties.append({"item": "glossary conflict",
                              "why": "same source term has multiple targets: %s" % conflicts,
                              "next": "keep one locked target and re-apply it to all segments"})

    failed = [k for k, v in conservation.items() if v["pass"] is False]
    reason = fill.get("status_reason") or ""
    status = fill.get("status") or ("success" if not missing_targets else "partial")
    if status == "success" and missing_targets:
        status = "partial"
        reason = (reason + "; " if reason else "") + "%d segment(s) left untranslated" % len(missing_targets)
    partial_segments = [t["seg_id"] for t in translation if t["translation_status"] == "partial"]
    if status == "success" and partial_segments:
        status = "partial"
        reason = (reason + "; " if reason else "") + "segment(s) only partially translated: %s" % partial_segments
    if status == "success" and failed:
        status = "partial"
    if failed and "conservation" not in reason:
        reason = (reason + "; " if reason else "") + "conservation check failed: " + ", ".join(failed)

    result = {
        "case_id": fill.get("case_id") or case_id(args.case),
        "status": status,
        "status_reason": reason,
        "translation": translation,
        "result": {
            "translation": translation,
            "glossary": glossary,
            "coverage": coverage,
            "conservation": conservation,
            "untranslated": untranslated,
        },
        "glossary": glossary,
        "glossary_conflicts": conflicts,
        "coverage": coverage,
        "conservation": conservation,
        "untranslated": untranslated,
        "uncertainties": uncertainties,
        "checks": {},
        "provenance": {
            "inputs": [args.segments, args.glossary] + ([args.fill] if args.fill else [])
                      + list(fill.get("batch_files") or []),
            "scripts": ["scripts/prepare.py", "scripts/segment.py", "scripts/extract_terms.py",
                        "scripts/consistency.py", "scripts/selfcheck.py"],
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        },
        "evidence": [{"seg_id": t["seg_id"],
                      "source_location": t["source_location"],
                      "quote": t["source_text"][:120]}
                     for t in translation if t.get("source_text")],
    }
    report = common.result_checks(result, {"segments": segments})
    term_segments = common.term_check_segments(glossary, translation)
    protected_failed = []
    protected_checked = 0
    for item in translation:
        if not item.get("target_text"):
            continue
        protected_checked += 1
        guard = common.protected_tokens(item.get("source_text", ""), item["target_text"])
        if guard["pass"] is False:
            protected_failed.append({"seg_id": item.get("seg_id"),
                                     "missing": guard["missing"]})
    result["checks"] = {
        "segment_alignment": report["ok"],
        "conservation_pass": not failed,
        "coverage_declared": True,
        "conservation_segments": segment_conservation,
        "conservation_failed_segments": [s for s in segment_conservation
                                         if s["failed"] != ["untranslated"] and s["failed"]],
        "term_segment_pairs_checked": term_segments["pairs_checked"],
        "term_segment_violations": term_segments["violations"],
        "term_segment_pass": term_segments["pass"],
        "protected_tokens_checked": protected_checked,
        "protected_token_failures": protected_failed,
        "protected_tokens_pass": not protected_failed,
        "problems": report["problems"][:20],
    }
    if common.is_under_examples(args.out):
        # 输出落在 examples/ 下就一定是示例：fill 没写标记也要补上，否则 selfcheck 判"示例未标 EXAMPLE"
        result["EXAMPLE"] = bool(fill.get("EXAMPLE", True))
    else:
        result.pop("EXAMPLE", None)
        if fill.get("EXAMPLE"):
            print("NOTE fill 带 EXAMPLE 标记，正式产物已剥离；要交示例请把 --out 放到 examples/ 下")
    apply_contract(result, args.case)
    common.dump_json(result, args.out)
    print("assemble: %d segments (%d translated) -> %s" % (
        len(translation), len(translation) - len(missing_targets), args.out))
    print("coverage:", json.dumps(coverage, ensure_ascii=False))
    print("conservation failures:", failed or "none")
    print("term locks: %d segment pair(s), %d violation(s)" % (
        term_segments["pairs_checked"], len(term_segments["violations"])))
    print("protected tokens: %d segment(s), %d failure(s)" % (
        protected_checked, len(protected_failed)))
    if report["problems"]:
        print("problems:", report["problems"][:8])
    return 0 if report["ok"] else 1


def apply_contract(result, case_path):
    """按 case.json 的 output_contract 补齐必填字段，不留 null，映射记进 field_status。

    案例之间的契约字段名并不统一（translation / segments / target_text 等），
    缺字段会被判未完成，所以这里做一次语义映射而不是只输出固定键。
    """
    case = {}
    if case_path and os.path.exists(case_path):
        try:
            case = common.load_json(case_path) or {}
        except Exception:
            case = {}
    oc = case.get("output_contract") or {}
    if not isinstance(oc, dict):
        oc = {"raw": oc}
    rj = oc.get("result_json") or {}
    if not isinstance(rj, dict):
        rj = {}
    required = list(rj.get("required_fields") or oc.get("required_fields") or [])
    required = [str(x) for x in required if x]
    alias = {
        "translation": "translation", "translations": "translation",
        "segments": "translation", "translated_segments": "translation",
        "bilingual": "translation", "parallel_text": "translation",
        "target": "translation", "output": "result", "report": "result",
        "glossary": "glossary", "terms": "glossary", "terminology": "glossary",
        "coverage": "coverage", "completeness": "coverage",
        "conservation": "conservation", "consistency": "conservation",
        "untranslated": "untranslated", "missing": "untranslated",
        "checks": "checks", "qa": "checks", "quality": "checks",
        "evidence": "evidence", "sources": "evidence",
        "uncertainty": "uncertainties", "uncertainties": "uncertainties",
        "conflicts": "glossary_conflicts", "glossary_conflicts": "glossary_conflicts",
    }
    rows = []
    for key in required:
        if key in result and result[key] is not None:
            rows.append({"field": key, "source": "builtin"})
            continue
        target = alias.get(key, "result")
        result[key] = result.get(target) if result.get(target) is not None else result.get("result") or {}
        rows.append({"field": key, "mapped_to": target, "source": "alias",
                     "note": "契约字段名未预置，已映射到同义块"})
    result["output_contract"] = {"required_fields": required, "echo": oc}
    result["field_status"] = rows
    return result


def case_id(case_path):
    if case_path and os.path.exists(case_path):
        try:
            case = common.load_json(case_path)
            if isinstance(case, dict) and case.get("case_id"):
                return case["case_id"]
        except Exception:
            pass
    return "unknown"


def check(args):
    result = common.load_json(args.result)
    translation = result.get("translation", [])
    glossary = result.get("glossary", [])

    source_text = "\n".join(t.get("source_text", "") for t in translation)
    target_text = "\n".join(t.get("target_text", "") for t in translation)
    terms = common.term_check([e for e in glossary if e.get("target_term")],
                              source_text, target_text)

    pairs = [common.conservation_pair(t.get("source_text", ""), t.get("target_text", ""))
             for t in translation if t.get("target_text")]
    recomputed = common.merge_conservation(pairs)
    declared = result.get("conservation")
    declared_missing = []
    if not isinstance(declared, dict):
        declared_missing = list(recomputed.keys())
        declared = {}
    else:
        declared_missing = [key for key in recomputed if key not in declared]
    mismatches = []
    for key, item in recomputed.items():
        if key in declared and (declared[key].get("expected"), declared[key].get("preserved")) != (
                item.get("expected"), item.get("preserved")):
            mismatches.append({"check": key, "declared": declared[key], "recomputed": item})

    counts = {}
    for t in translation:
        bucket = TYPE_BUCKETS.get(t.get("type"))
        counts.setdefault(bucket, {"expected": 0, "translated": 0})
        counts[bucket]["expected"] += 1
        if t.get("target_text"):
            counts[bucket]["translated"] += 1
    coverage_ok = True
    declared_cov = result.get("coverage") or {}
    for bucket in ("paragraphs", "figure_captions", "table_headers", "equations", "references"):
        item = counts.get(bucket, {"expected": 0, "translated": 0})
        declared_bucket = declared_cov.get(bucket)
        if not isinstance(declared_bucket, dict):
            coverage_ok = False
            continue
        if declared_bucket.get("expected") != item["expected"] or \
                declared_bucket.get("translated") != item["translated"]:
            coverage_ok = False

    conflicts = common.glossary_conflicts(glossary)
    recorded_conflicts = result.get("glossary_conflicts") or []
    unresolved = [c for c in recorded_conflicts if not c.get("resolved")]
    term_segments = common.term_check_segments(glossary, translation)
    protected_failed = []
    for item in translation:
        if not item.get("target_text"):
            continue
        guard = common.protected_tokens(item.get("source_text", ""), item["target_text"])
        if guard["pass"] is False:
            protected_failed.append({"seg_id": item.get("seg_id"),
                                     "missing": guard["missing"]})
    untranslated_ids = [t.get("seg_id") for t in translation
                        if not (t.get("target_text") or "").strip()]
    status_alignment = not (result.get("status") == "success" and untranslated_ids)
    report = {
        "term_consistency_rate": terms["rate"],
        "terms_checked": len(terms["checked"]),
        "terms_missing": terms["missing"],
        "term_segment_violations": term_segments["violations"],
        "protected_token_failures": protected_failed,
        "glossary_conflicts": conflicts,
        "recorded_conflicts": recorded_conflicts,
        "unresolved_conflicts": unresolved,
        "conservation": recomputed,
        "conservation_declared_missing": declared_missing,
        "declaration_mismatches": mismatches,
        "coverage_recomputed": counts,
        "coverage_ok": coverage_ok,
        "untranslated": result.get("untranslated", []),
        "untranslated_seg_ids": untranslated_ids,
        "status_alignment": status_alignment,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    hard_fail = bool(terms["missing"] or conflicts or unresolved or mismatches or not coverage_ok)
    hard_fail = hard_fail or bool(declared_missing)
    hard_fail = hard_fail or any(v.get("pass") is False for v in recomputed.values())
    hard_fail = hard_fail or bool(protected_failed)
    hard_fail = hard_fail or not status_alignment
    if getattr(args, "strict_terms", False):
        hard_fail = hard_fail or bool(term_segments["violations"])
    return 1 if hard_fail else 0


def _cell(text, limit=0):
    text = str(text or "").replace("|", "\\|").replace("\r", " ").replace("\n", " ")
    text = " ".join(text.split())
    if limit and len(text) > limit:
        text = text[:limit] + "…"
    return text


def export_md(args):
    """Write a bilingual paragraph-aligned Markdown file for human review."""
    result = common.load_json(args.result)
    translation = result.get("translation", [])
    glossary = result.get("glossary", [])
    checks = result.get("checks") or {}
    flagged = {}
    for item in checks.get("conservation_failed_segments", []) or []:
        flagged.setdefault(item.get("seg_id"), []).append("守恒:" + ",".join(item.get("failed", [])))
    for item in (checks.get("term_segment_violations") or []):
        flagged.setdefault(item.get("seg_id"), []).append("术语未锁定")
    for item in (checks.get("protected_token_failures") or []):
        flagged.setdefault(item.get("seg_id"), []).append("公式/符号丢失")

    translated = sum(1 for t in translation if t.get("target_text"))
    lines = [
        "# 双语对照 / Bilingual alignment",
        "",
        "- 案例：`%s`" % result.get("case_id", "unknown"),
        "- 状态：`%s`%s" % (result.get("status"), ("（" + result.get("status_reason") + "）")
                            if result.get("status_reason") else ""),
        "- 段落：%d 段，已译 %d 段，未译 %d 段" % (
            len(translation), translated, len(translation) - translated),
        "- 术语条目：%d 条" % len(glossary),
        "",
        "> 本文件由 scripts/consistency.py export 生成；段号与原文一一对应，可逐段回查。",
        "",
        "| 段号 | 类型 | 位置 | 原文 | 译文 | 译法依据 | 校验 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in translation:
        seg_id = item.get("seg_id")
        mark = "；".join(flagged.get(seg_id, []))
        if not mark:
            mark = "通过" if item.get("target_text") else "未译"
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            _cell(seg_id), _cell(item.get("type")),
            _cell(item.get("source_location")),
            _cell(item.get("source_text"), args.source_limit),
            _cell(item.get("target_text"), args.target_limit) or "（未译）",
            _cell(item.get("notes"), 60),
            _cell(mark)))

    if glossary:
        lines += ["", "## 术语表 / Glossary", "",
                  "| 源术语 | 译名 | 类别 | 状态 |", "| --- | --- | --- | --- |"]
        for entry in glossary:
            lines.append("| %s | %s | %s | %s |" % (
                _cell(entry.get("source_term")), _cell(entry.get("target_term")) or "（待定）",
                _cell(entry.get("category")), _cell(entry.get("status"))))

    untranslated = result.get("untranslated") or []
    if untranslated:
        lines += ["", "## 未译段 / Untranslated", ""]
        for item in untranslated:
            lines.append("- `%s`：%s" % (item.get("seg_id"), _cell(item.get("reason"))))

    lines += ["", "## 校验摘要 / Checks", ""]
    for key in ("segment_alignment", "conservation_pass", "term_segment_pass",
                "protected_tokens_pass", "coverage_declared"):
        if key in checks:
            lines.append("- %s: `%s`" % (key, checks.get(key)))
    lines.append("")

    with open(args.out, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    print("export: %d segment(s) -> %s" % (len(translation), args.out))
    return 0


def main():
    common.setup_stdout()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_asm = sub.add_parser("assemble", help="build result.json from segments + glossary + fill")
    p_asm.add_argument("--segments", required=True)
    p_asm.add_argument("--glossary", required=True)
    p_asm.add_argument("--fill", required=True)
    p_asm.add_argument("--case", default="/input/case.json")
    p_asm.add_argument("--out", default="/app/output/result.json")
    p_asm.set_defaults(func=assemble)

    p_chk = sub.add_parser("check", help="audit an assembled result.json")
    p_chk.add_argument("--result", required=True)
    p_chk.add_argument("--strict-terms", action="store_true",
                       help="also fail when a locked term is missing from the segment where it occurs")
    p_chk.set_defaults(func=check)

    p_exp = sub.add_parser("export", help="write a bilingual Markdown view")
    p_exp.add_argument("--result", required=True)
    p_exp.add_argument("--out", default="/app/output/bilingual.md")
    p_exp.add_argument("--source-limit", type=int, default=0,
                       help="truncate source text to N characters (0 = full)")
    p_exp.add_argument("--target-limit", type=int, default=0,
                       help="truncate target text to N characters (0 = full)")
    p_exp.set_defaults(func=export_md)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
