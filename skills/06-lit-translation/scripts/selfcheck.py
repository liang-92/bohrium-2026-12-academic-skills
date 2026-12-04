#!/usr/bin/env python3
"""Contract and conservation checker for lit-translate.

Usage
  python scripts/selfcheck.py --result examples/example_result.json
  python scripts/selfcheck.py --result /app/output/result.json --segments /app/work/segments.json
  python scripts/selfcheck.py --selftest
"""
from __future__ import annotations

import argparse
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402
import style_lint  # noqa: E402

TYPE_BUCKETS = {
    "title": "paragraphs", "heading": "paragraphs", "abstract": "paragraphs",
    "body": "paragraphs", "figure_caption": "figure_captions",
    "table_caption": "table_headers", "table_header": "table_headers",
    "table_row": "table_headers",
    "equation": "equations", "reference": "references",
}
TOP = ("case_id", "status", "status_reason", "translation", "glossary",
       "coverage", "conservation", "untranslated", "uncertainties", "checks")
CONSERVATION_KEYS = ("numbers", "units", "equation_numbers", "citation_markers",
                     "negation", "modality")


def auto_segments(result_path):
    folder = os.path.dirname(os.path.abspath(result_path))
    candidates = [
        os.path.join(folder, "segments.json"),
        os.path.join(folder, "example-case", "segments.json"),
        os.path.join(os.path.dirname(folder), "work", "segments.json"),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def validate(result, segments=None, require_example=None, path=""):
    checks = {}
    errors = []
    warnings = []

    def mark(name, ok, detail=""):
        checks[name] = {"pass": bool(ok), "detail": detail}
        return ok

    if not isinstance(result, dict):
        return {"ok": False, "checks": {"result_is_object": {"pass": False}},
                "errors": ["top level is not an object"], "warnings": [], "stats": {}}

    missing = [f for f in TOP if f not in result]
    mark("top_fields", not missing, "missing: %s" % (", ".join(missing) if missing else "none"))
    if missing:
        errors.append("missing top-level fields: %s" % ", ".join(missing))

    status = result.get("status")
    mark("status_enum", status in common.RESULT_STATUS, "status=%r" % status)
    if status not in common.RESULT_STATUS:
        errors.append("status must be one of %s" % ", ".join(common.RESULT_STATUS))

    if require_example is None:
        require_example = common.is_under_examples(path) if path else False
    flag = result.get("EXAMPLE")
    if require_example:
        mark("example_flag", flag is True, "EXAMPLE=%r" % flag)
        if flag is not True:
            errors.append('example output must carry "EXAMPLE": true')
    else:
        mark("example_flag", flag is not True, "EXAMPLE=%r (must not be true in a formal run)" % flag)
        if flag is True:
            errors.append('formal output must not carry "EXAMPLE": true')

    translation = result.get("translation")
    ok_list = isinstance(translation, list) and len(translation) > 0
    mark("translation_list", ok_list, "%s entries" % (len(translation) if isinstance(translation, list) else "n/a"))
    if not ok_list:
        errors.append("translation must be a non-empty list")
        translation = []

    seg_list = segments.get("segments", []) if isinstance(segments, dict) else []
    seg_by_id = {s.get("seg_id"): s for s in seg_list}
    if seg_list:
        expected = [s.get("seg_id") for s in seg_list]
        got = [t.get("seg_id") for t in translation]
        mark("segment_alignment", got == expected,
             "segments=%d translation=%d" % (len(expected), len(got)))
        if got != expected:
            errors.append("seg_id sequence does not match segments.json (expected %d, got %d)" % (
                len(expected), len(got)))
    else:
        mark("segment_alignment", False, "segments.json not supplied: cannot verify one-to-one alignment")
        errors.append("segments.json not found; pass --segments so translation can be checked one-to-one")

    for item in translation:
        seg_id = item.get("seg_id")
        missing_fields = [f for f in ("seg_id", "source_location", "source_text",
                                      "target_text", "notes", "locked_terms", "translation_status")
                          if f not in item]
        if missing_fields:
            errors.append("%s: missing fields %s" % (seg_id, missing_fields))
        if not item.get("source_location"):
            errors.append("%s: source_location empty" % seg_id)
        if not item.get("source_text") and "no_text_layer" not in (item.get("flags") or []):
            errors.append("%s: source_text empty" % seg_id)
        if not item.get("target_text") and item.get("translation_status") != "untranslated":
            errors.append("%s: target_text empty but status is %r" % (
                seg_id, item.get("translation_status")))
        if item.get("translation_status") not in common.SEG_STATUS:
            errors.append("%s: translation_status %r not in %s" % (
                seg_id, item.get("translation_status"), ", ".join(common.SEG_STATUS)))
        if item.get("translation_status") == "untranslated" and (item.get("target_text") or "").strip():
            errors.append("%s: translation_status is untranslated but target_text is non-empty" % seg_id)
        if seg_id in seg_by_id and item.get("source_text"):
            if common.norm_space(item["source_text"]) != common.norm_space(seg_by_id[seg_id].get("text", "")):
                errors.append("%s: source_text differs from segments.json" % seg_id)

    if status == "success" and any(not t.get("target_text") for t in translation):
        errors.append("status is success but some segments are untranslated")
    partial_segments = [t.get("seg_id") for t in translation
                        if t.get("translation_status") == "partial"]
    if partial_segments:
        warnings.append("partially translated segments: %s" % partial_segments)
        if status == "success":
            errors.append("status is success but these segments are only partial: %s"
                          % partial_segments)

    coverage = result.get("coverage") or {}
    coverage_ok = True
    recomputed = {}
    for bucket in ("paragraphs", "figure_captions", "table_headers", "equations", "references"):
        expected = sum(1 for s in seg_list if TYPE_BUCKETS.get(s.get("type")) == bucket) if seg_list else None
        translated = sum(1 for t in translation
                         if TYPE_BUCKETS.get(t.get("type")) == bucket and t.get("target_text"))
        recomputed[bucket] = {"expected": expected, "translated": translated}
        item = coverage.get(bucket) if isinstance(coverage, dict) else None
        if not isinstance(item, dict):
            errors.append("coverage.%s missing" % bucket)
            coverage_ok = False
            continue
        if item.get("translated") != translated:
            errors.append("coverage.%s translated=%r but records show %d" % (
                bucket, item.get("translated"), translated))
            coverage_ok = False
        if expected is not None and item.get("expected") != expected:
            errors.append("coverage.%s expected=%r but segments show %d" % (
                bucket, item.get("expected"), expected))
            coverage_ok = False
    mark("coverage_consistent", coverage_ok, "checked five buckets")

    glossary = result.get("glossary")
    ok_gloss = isinstance(glossary, list) and len(glossary) > 0
    mark("glossary_nonempty", ok_gloss, "%s entries" % (len(glossary) if isinstance(glossary, list) else "n/a"))
    if not ok_gloss:
        errors.append("glossary must be a non-empty list")
        glossary = []
    for entry in glossary:
        if not isinstance(entry, dict):
            errors.append("glossary entry is not an object")
            continue
        if not entry.get("source_term"):
            errors.append("glossary entry without source_term")
        if not entry.get("category"):
            errors.append("glossary %r: category missing" % entry.get("source_term"))
        if not entry.get("basis"):
            errors.append("glossary %r: basis missing" % entry.get("source_term"))
        if not entry.get("first_occurrence"):
            errors.append("glossary %r: first_occurrence missing" % entry.get("source_term"))
        elif seg_list and entry.get("first_occurrence") not in seg_by_id:
            errors.append("glossary %r: first_occurrence %r is not a segment id" % (
                entry.get("source_term"), entry.get("first_occurrence")))
        if not entry.get("target_term") and entry.get("status") not in ("pending", "untranslated"):
            errors.append("glossary %r: target_term missing while status=%r" % (
                entry.get("source_term"), entry.get("status")))

    conflicts = common.glossary_conflicts(glossary)
    recorded = result.get("glossary_conflicts") or []
    mark("glossary_conflicts_recorded", not conflicts or bool(recorded),
         "%d live conflict(s), %d recorded" % (len(conflicts), len(recorded)))
    if conflicts and not recorded:
        errors.append("multi-target glossary conflicts exist but are not recorded")

    known = {common.norm_key(e.get("source_term", "")) for e in glossary
             if common.norm_key(e.get("source_term", ""))}
    locked_bad = False
    for item in translation:
        for term in item.get("locked_terms") or []:
            if common.norm_key(term) not in known:
                errors.append("%s: locked term %r not in glossary" % (item.get("seg_id"), term))
                locked_bad = True
    mark("locked_terms_valid", not locked_bad)

    source_all = "\n".join(t.get("source_text", "") for t in translation)
    target_all = "\n".join(t.get("target_text", "") for t in translation)
    term_report = common.term_check([e for e in glossary if e.get("target_term")],
                                    source_all, target_all)
    mark("term_consistency", not term_report["missing"],
         "rate=%s missing=%s" % (term_report["rate"], term_report["missing"]))
    if term_report["missing"]:
        errors.append("glossary terms missing from translation: %s" % term_report["missing"])

    declared_checks = result.get("checks") if isinstance(result.get("checks"), dict) else {}
    seg_violations = declared_checks.get("term_segment_violations")
    if isinstance(seg_violations, list):
        mark("term_segment_locks", not seg_violations,
             "%d segment-level lock violation(s)" % len(seg_violations))
        if seg_violations:
            warnings.append("locked term missing in its own segment: %s" % seg_violations[:5])
    guarded = declared_checks.get("protected_token_failures")
    if isinstance(guarded, list):
        mark("protected_tokens", not guarded, "%d segment(s) lost math/symbol tokens" % len(guarded))
        if guarded:
            errors.append("inline math or subscripted symbols lost: %s" % guarded[:5])

    conservation = result.get("conservation") or {}
    cons_ok = True
    for key in CONSERVATION_KEYS:
        item = conservation.get(key) if isinstance(conservation, dict) else None
        if not isinstance(item, dict):
            errors.append("conservation.%s missing" % key)
            cons_ok = False
            continue
        if item.get("pass") not in (True, "not_applicable"):
            errors.append("conservation.%s failed: %s" % (key, item.get("missing")))
            cons_ok = False
    mark("conservation_pass", cons_ok)

    pairs = [common.conservation_pair(t.get("source_text", ""), t.get("target_text", ""))
             for t in translation if t.get("target_text")]
    live = common.merge_conservation(pairs) if pairs else {
        k: {"expected": 0, "preserved": 0, "missing": [], "pass": "not_applicable"}
        for k in CONSERVATION_KEYS}
    mismatch = []
    for key in CONSERVATION_KEYS:
        item = conservation.get(key) or {}
        if (item.get("expected"), item.get("preserved")) != (live[key]["expected"], live[key]["preserved"]):
            mismatch.append(key)
    mark("conservation_recomputed", not mismatch, "mismatched: %s" % (mismatch or "none"))
    if mismatch:
        errors.append("conservation counts do not match recomputation: %s" % mismatch)

    untranslated = result.get("untranslated")
    ok_untr = isinstance(untranslated, list)
    mark("untranslated_list", ok_untr)
    if not ok_untr:
        errors.append("untranslated must be a list")
        untranslated = []
    for item in untranslated:
        if not isinstance(item, dict) or not item.get("reason"):
            errors.append("untranslated entry lacks reason")
    listed_gaps = {i.get("seg_id") for i in untranslated if isinstance(i, dict)}
    known_ids = {t.get("seg_id") for t in translation}
    unknown_gaps = [i.get("seg_id") for i in untranslated
                    if isinstance(i, dict) and i.get("seg_id") not in known_ids]
    for seg_id in unknown_gaps:
        errors.append("untranslated entry %r is not a translation seg_id" % seg_id)
    claimed_translated = [i.get("seg_id") for i in untranslated
                          if isinstance(i, dict) and i.get("seg_id") in known_ids
                          and next((t.get("target_text") for t in translation
                                    if t.get("seg_id") == i.get("seg_id")), "")]
    for seg_id in claimed_translated:
        errors.append("untranslated entry %r has a non-empty target_text" % seg_id)
    silent_gaps = [t.get("seg_id") for t in translation
                   if not (t.get("target_text") or "").strip() and t.get("seg_id") not in listed_gaps]
    mark("untranslated_complete", not silent_gaps,
         "silent gaps: %s" % (silent_gaps or "none"))
    if silent_gaps:
        errors.append("segments with empty target_text are not listed in untranslated: %s"
                      % silent_gaps)

    mark("uncertainties_list", isinstance(result.get("uncertainties"), list))
    mark("checks_object", isinstance(result.get("checks"), dict))
    if not isinstance(result.get("checks"), dict):
        errors.append("checks must be an object")

    checks_obj = result.get("checks") if isinstance(result.get("checks"), dict) else {}
    ledger = checks_obj.get("conservation_segments")
    if isinstance(ledger, list):
        ledger_ok = (len(ledger) == len(translation) and
                     [x.get("seg_id") for x in ledger if isinstance(x, dict)] ==
                     [t.get("seg_id") for t in translation])
        mark("conservation_ledger", ledger_ok,
             "%d records for %d segments" % (len(ledger), len(translation)))
        if not ledger_ok:
            errors.append("checks.conservation_segments does not align with translation")

    style_report = style_lint.lint(result)
    mark("style_lint", style_report["ok"],
         "%d error(s), %d warning(s)" % (len(style_report["errors"]), len(style_report["warnings"])))
    for message in style_report["errors"]:
        errors.append("style: " + message)
    for message in style_report["warnings"][:20]:
        warnings.append("style: " + message)

    recorded_conflicts = result.get("glossary_conflicts") or []
    stats = {"segments": len(seg_list) or len(translation),
             "translation": len(translation),
             "translated": sum(1 for t in translation if t.get("target_text")),
             "glossary": len(glossary),
             "untranslated": len(untranslated),
             "term_conflicts": len(conflicts) + len(recorded_conflicts),
             "notes_missing": style_report["stats"]["notes_missing"]}
    return {"ok": not errors, "checks": checks, "errors": errors,
            "warnings": warnings, "stats": stats, "coverage_recomputed": recomputed}


def fixture_result(translation, glossary, status="success", coverage=None):
    pairs = [common.conservation_pair(t["source_text"], t["target_text"]) for t in translation]
    return {
        "case_id": "selftest", "status": status, "status_reason": "fixture",
        "EXAMPLE": True,
        "translation": translation,
        "glossary": glossary,
        "glossary_conflicts": common.glossary_conflicts(glossary),
        "coverage": coverage or {"paragraphs": {"expected": len(translation),
                                                "translated": len(translation)},
                                 "figure_captions": {"expected": 0, "translated": 0},
                                 "table_headers": {"expected": 0, "translated": 0},
                                 "equations": {"expected": 0, "translated": 0},
                                 "references": {"expected": 0, "translated": 0}},
        "conservation": common.merge_conservation(pairs) if pairs else {
            k: {"expected": 0, "preserved": 0, "missing": [], "pass": "not_applicable"}
            for k in CONSERVATION_KEYS},
        "untranslated": [{"seg_id": t["seg_id"], "reason": "fixture"}
                         for t in translation if not t["target_text"]],
        "uncertainties": [], "checks": {},
    }


def selftest():
    failures = []
    fixtures = []

    def case(name, result, segments, expect):
        fixtures.append(name)
        report = validate(result, segments=segments, require_example=True, path="selftest/" + name)
        print("[%s] expected ok=%s got=%s (%d error(s))" % (
            name, expect, report["ok"], len(report["errors"])))
        if report["ok"] != expect:
            failures.append(name)
            for error in report["errors"]:
                print("    error:", error)

    def seg(seg_id, text, kind="body", flags=None):
        return {"seg_id": seg_id, "seq": int(seg_id[1:]), "type": kind,
                "section": None, "page": 1, "text": text, "flags": flags or []}

    def item(seg_id, source, target, kind="body", flags=None):
        return {"seg_id": seg_id, "type": kind, "source_location": "p.1 / %s" % seg_id,
                "source_text": source, "target_text": target, "notes": "",
                "locked_terms": [], "translation_status": "translated" if target else "untranslated",
                "flags": flags or []}

    term = {"source_term": "catalyst", "target_term": "催化剂", "category": "material",
            "first_occurrence": "S0001", "abbr": "", "basis": "fixture", "status": "locked"}

    # 1) formula with an equation number
    src1 = "The rate constant is k = 2.5 s-1 (1)."
    tgt1 = "速率常数 k = 2.5 s-1（1）。"
    r1 = fixture_result([item("S0001", src1, tgt1)], [term])
    case("formula_segment", r1, {"segments": [seg("S0001", src1)]}, True)

    # 2) citation marker must survive verbatim
    src2 = "As reported previously [12,14], the yield reaches 85%."
    tgt2 = "如先前报道 [12,14]，产率达到 85%。"
    r2 = fixture_result([item("S0001", src2, tgt2)], [term])
    case("citation_segment", r2, {"segments": [seg("S0001", src2)]}, True)

    # 3) one source term with two targets must be flagged as a conflict
    conflict_glossary = [dict(term), {"source_term": "catalyst", "target_term": "触媒",
                                      "category": "material", "first_occurrence": "S0001",
                                      "abbr": "", "basis": "fixture", "status": "locked"}]
    r3 = fixture_result([item("S0001", "The catalyst was reused.", "该催化剂（触媒）被重复使用。")],
                        conflict_glossary)
    report3 = validate(r3, segments={"segments": [seg("S0001", "The catalyst was reused.")]},
                       require_example=True, path="selftest/term_conflict")
    print("[term_conflict] conflicts=%d recorded=%d expect conflict flagged=%s" % (
        len(common.glossary_conflicts(conflict_glossary)),
        len(r3["glossary_conflicts"]), report3["ok"]))
    fixtures.append("term_conflict")
    if len(common.glossary_conflicts(conflict_glossary)) != 1 or not report3["ok"]:
        failures.append("term_conflict")

    # 4) scanned page with no text layer: honest partial, not invented text
    src4 = ""
    r4 = fixture_result([item("S0001", src4, "", flags=["no_text_layer"])],
                        [term], status="partial",
                        coverage={"paragraphs": {"expected": 1, "translated": 0},
                                  "figure_captions": {"expected": 0, "translated": 0},
                                  "table_headers": {"expected": 0, "translated": 0},
                                  "equations": {"expected": 0, "translated": 0},
                                  "references": {"expected": 0, "translated": 0}})
    r4["untranslated"] = [{"seg_id": "S0001", "reason": "no text layer; OCR not possible"}]
    case("scanned_no_text_layer", r4,
         {"segments": [seg("S0001", "", flags=["no_text_layer"])]}, True)

    # 5) missing translation but status claims success must fail
    r5 = fixture_result([item("S0001", "The catalyst was reused.", "")], [term],
                        status="success")
    case("missing_translation_claims_success", r5,
         {"segments": [seg("S0001", "The catalyst was reused.")]}, False)

    # 5b) an empty target that is not listed in untranslated hides a gap
    r5b = fixture_result([item("S0001", "The catalyst was reused.", "")], [term],
                         status="partial")
    r5b["untranslated"] = []
    case("untranslated_gap_hidden", r5b,
         {"segments": [seg("S0001", "The catalyst was reused.")]}, False)

    # 5c) a missing coverage bucket hides an unreported bucket
    r5c = fixture_result([item("S0001", "The catalyst was reused.", "该催化剂被重复使用。")], [term])
    r5c["coverage"].pop("equations")
    case("coverage_bucket_missing", r5c,
         {"segments": [seg("S0001", "The catalyst was reused.")]}, False)

    # 6) doc-level term check passes but one segment breaks the lock -> warn, not pass
    src6a = "The catalyst was reused for three cycles."
    src6b = "The catalyst loading was 1 wt%."
    r6 = fixture_result([item("S0001", src6a, "该催化剂重复使用三个循环。"),
                         item("S0002", src6b, "该触媒负载量为 1 wt%。")], [term])
    r6["checks"] = {"term_segment_violations": [{"seg_id": "S0002",
                                                 "source_term": "catalyst",
                                                 "locked_target": "催化剂"}]}
    segs6 = {"segments": [seg("S0001", src6a), seg("S0002", src6b)]}
    report6 = validate(r6, segments=segs6, require_example=True, path="selftest/term_lock_miss")
    locked_flag = report6["checks"].get("term_segment_locks", {}).get("pass")
    print("[term_lock_miss] ok=%s segment_lock_pass=%s warnings=%d" % (
        report6["ok"], locked_flag, len(report6["warnings"])))
    fixtures.append("term_lock_miss")
    if locked_flag is not False or not report6["ok"]:
        failures.append("term_lock_miss")

    # 7) inline math lost in translation must fail
    src7 = "The corrosion potential $E_{corr}$ shifted by 30 mV."
    r7 = fixture_result([item("S0001", src7, "腐蚀电位偏移了 30 mV。")], [term])
    r7["checks"] = {"protected_token_failures": [{"seg_id": "S0001",
                                                  "missing": ["$E_{corr}$"]}]}
    case("formula_token_lost", r7, {"segments": [seg("S0001", src7)]}, False)

    if failures:
        print("selftest: %d fixture(s) behaved unexpectedly: %s" % (len(failures), failures))
        return 1
    print("selftest: all %d fixtures behaved as expected" % len(fixtures))
    return 0


def expected_formula_problems(result, expected):
    """Assert a small fixture's formula/table preservation end to end."""
    problems = []
    translation = [item for item in result.get("translation", [])
                   if isinstance(item, dict)]
    by_id = {item.get("seg_id"): item for item in translation}
    if expected.get("segments_total") is not None and len(translation) != expected["segments_total"]:
        problems.append("segments_total: expected %r, got %d" % (
            expected["segments_total"], len(translation)))
    for seg_id in expected.get("must_be_translated") or []:
        item = by_id.get(seg_id)
        if not item:
            problems.append("missing segment %s" % seg_id)
        elif not str(item.get("target_text") or "").strip():
            problems.append("%s: target_text is empty" % seg_id)
    for seg_id in expected.get("equation_segments") or []:
        item = by_id.get(seg_id) or {}
        if item.get("type") != "equation":
            problems.append("%s: expected equation type, got %r" % (seg_id, item.get("type")))
        target = str(item.get("target_text") or "")
        for token in expected.get("formula_tokens") or []:
            if token not in target:
                problems.append("%s: formula token %r missing from target" % (seg_id, token))
        if expected.get("equation_target") and target.strip() != expected["equation_target"]:
            problems.append("%s: equation target changed" % seg_id)
    for seg_id in expected.get("table_rows") or []:
        item = by_id.get(seg_id) or {}
        if item.get("type") != "table_row":
            problems.append("%s: expected table_row, got %r" % (seg_id, item.get("type")))
        elif "|" not in str(item.get("target_text") or ""):
            problems.append("%s: table row lost its pipe structure" % seg_id)
    return problems


def main():
    common.setup_stdout()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--result", default="")
    parser.add_argument("--segments", default="")
    parser.add_argument("--report", default="")
    parser.add_argument("--expected", default="",
                        help="optional fixture expectation JSON for formula/table checks")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--strict-example", action="store_true")
    args = parser.parse_args()

    if args.selftest:
        return selftest()
    if not args.result:
        parser.error("--result is required (or use --selftest)")

    result = common.load_json(args.result)
    seg_path = args.segments or auto_segments(args.result)
    segments = common.load_json(seg_path) if seg_path else None
    require = True if args.strict_example else None
    report = validate(result, segments=segments, require_example=require, path=args.result)
    if args.expected:
        problems = expected_formula_problems(result, common.load_json(args.expected))
        report["checks"]["formula_expected"] = {
            "pass": not problems,
            "detail": "expected fixture checks: %d problem(s)" % len(problems),
        }
        if problems:
            report["errors"].extend(problems)
            report["ok"] = False

    print("== %s ==" % os.path.basename(args.result))
    print("ok:", report["ok"])
    for name, item in report["checks"].items():
        print("  [%s] %s %s" % ("PASS" if item["pass"] else "FAIL", name, item["detail"]))
    for warning in report["warnings"]:
        print("  warning:", warning)
    for error in report["errors"]:
        print("  error:", error)
    print("  stats:", report["stats"])
    if seg_path:
        print("segments:", seg_path)
    if args.report:
        common.dump_json(report, args.report)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
