"""Deterministic Chinese-style lint for translated segments.

This is a *style* layer, not a fidelity layer: numbers, units, citations and
negation are already covered by consistency.py. Here we only flag things a
human reviewer would mark as sloppy Chinese, so the report stays explainable.

  python scripts/style_lint.py --result result.json
  python scripts/style_lint.py --result result.json --strict
  python scripts/style_lint.py --selftest
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

CJK = r"\u4e00-\u9fff"
HALF_PUNCT = {"，": ",", "。": ".", "；": ";", "：": ":", "？": "?", "！": "!"}
UNIT_AFTER_NUMBER = re.compile(r"(?<=\d)(?=(?:wt%|at%|vol%|mol%|kPa|MPa|GPa|mV|mA|nm|um|µm|mm|cm|kg|mg|mL|min|kJ|mol|K|h|s|Pa|V|A|W|Hz)\b)")
LATIN_RUN = re.compile(r"[A-Za-z][A-Za-z\-]*(?:\s+[A-Za-z][A-Za-z\-]*){7,}")
REPEATED = re.compile(r"(的的|了了|是是|在在|与与|和和|及及)")
LONG_SENT = re.compile(r"[^。；！？\n]{121,}")
BAD_SPACE = re.compile("[\u3000\u00a0\u200b]")
CJK_LATIN = re.compile(r"([%s])([A-Za-z0-9])" % CJK)
LATIN_CJK = re.compile(r"([A-Za-z0-9])([%s])" % CJK)
CJK_HALF_PUNCT = re.compile(r"([%s])\s*([,;:?!])\s*(?=[%s])" % (CJK, CJK))
DECIMAL = re.compile(r"\d\.\d")


def _sentences(text):
    return [part.strip() for part in re.split(r"(?<=[。；！？])", text) if part.strip()]


def lint_segment(text):
    """Return (errors, warnings) for one translated segment."""
    errors, warnings = [], []
    if not text or not text.strip():
        return errors, warnings

    for hit in REPEATED.findall(text):
        errors.append("repeated particle %r" % hit)
    if text.count("“") != text.count("”"):
        errors.append("unbalanced Chinese double quotes")
    if text.count("（") != text.count("）"):
        errors.append("unbalanced Chinese parentheses")
    if BAD_SPACE.search(text):
        errors.append("full-width/zero-width space present")

    stripped = DECIMAL.sub("0.0", text)
    for match in CJK_HALF_PUNCT.finditer(stripped):
        errors.append("half-width %r used between Chinese characters" % match.group(2))

    if re.search(r"(\d)\s*％", text):
        warnings.append("full-width percent sign ％ used; prefer %")

    for sentence in _sentences(text):
        if len(sentence) > 120:
            warnings.append("sentence longer than 120 chars (%d)" % len(sentence))

    if not re.search(r"[%s]" % CJK, text):
        pass
    elif LATIN_RUN.search(text):
        warnings.append("long Latin run without Chinese: %r" % LATIN_RUN.search(text).group(0)[:40])

    spaced = len(CJK_LATIN.findall(text)) + len(LATIN_CJK.findall(text))
    if spaced >= 6:
        warnings.append("%d places where Chinese and Latin/number touch without a space" % spaced)

    return errors, warnings


def lint(result):
    translation = result.get("translation") or []
    errors, warnings = [], []
    checked = 0
    for item in translation:
        if not isinstance(item, dict):
            continue
        target = (item.get("target_text") or "").strip()
        if not target:
            continue
        checked += 1
        seg_errors, seg_warnings = lint_segment(target)
        for message in seg_errors:
            errors.append("%s: %s" % (item.get("seg_id"), message))
        for message in seg_warnings:
            warnings.append("%s: %s" % (item.get("seg_id"), message))

    notes_missing = [item.get("seg_id") for item in translation
                     if isinstance(item, dict) and (item.get("target_text") or "").strip()
                     and not (item.get("notes") or "").strip()]
    if notes_missing:
        warnings.append("%d translated segment(s) without notes: %s"
                        % (len(notes_missing), notes_missing[:8]))
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "stats": {"segments_checked": checked, "errors": len(errors),
                  "warnings": len(warnings), "notes_missing": len(notes_missing)},
    }


def selftest():
    clean = "该催化剂在 200 h 后仍保持 98.2% 的转化率，选择性降至 86.5%。"
    half = "催化剂,在 200 h 后保持转化率，选择性降至 86.5%。"
    repeat = "该催化剂的的表面存在积碳。"
    cases = [("clean", clean, 0, 0), ("half_punct", half, 1, 0), ("repeat", repeat, 1, 0),
             ("long_sentence", "该" * 130 + "。", 0, 1)]
    failures = []
    for name, text, want_errors, want_warnings in cases:
        errs, warns = lint_segment(text)
        ok = (len(errs) >= want_errors if want_errors else not errs) and \
             (len(warns) >= want_warnings if want_warnings else True)
        print("[%s] errors=%d warnings=%d" % (name, len(errs), len(warns)))
        if not ok:
            failures.append(name)
    if failures:
        print("style selftest: %d case(s) failed: %s" % (len(failures), failures))
        return 1
    print("style selftest: all %d cases behaved as expected" % len(cases))
    return 0


def main():
    common.setup_stdout()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--result", default="")
    parser.add_argument("--report", default="")
    parser.add_argument("--strict", action="store_true",
                        help="treat style warnings as failures too")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()

    if args.selftest:
        return selftest()
    if not args.result:
        parser.error("--result is required (or use --selftest)")

    report = lint(common.load_json(args.result))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        common.dump_json(report, args.report)
    if not report["ok"]:
        return 1
    if args.strict and report["warnings"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
