#!/usr/bin/env python3
"""Assertions for the PDF translation example.

A PDF path is only credible if the page boundary and the no-text page survive
segmentation.  This checker verifies exactly that, plus the formula/table
buckets that a text-only fixture cannot prove.

Usage
  python scripts/pdf_check.py \
    --segments examples/pdf-case/segments.json \
    --result examples/pdf-case/example_result.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--segments", required=True)
    parser.add_argument("--result", required=True)
    args = parser.parse_args()

    seg = common.load_json(args.segments)
    result = common.load_json(args.result)
    segments = seg.get("segments", [])
    problems = []

    if len(segments) != 22:
        problems.append("expected 22 segments, got %d" % len(segments))
    counts = seg.get("counts", {})
    for kind, want in (("equation", 1), ("table_header", 1), ("table_row", 2)):
        if counts.get(kind) != want:
            problems.append("%s: expected %d, got %r" % (kind, want, counts.get(kind)))
    if seg.get("page_count") != 2:
        problems.append("page_count: expected 2, got %r" % seg.get("page_count"))

    for index, item in enumerate(segments, 1):
        want_page = 1 if index <= 21 else 2
        if item.get("page") != want_page:
            problems.append("%s: expected page %d, got %r" % (
                item.get("seg_id"), want_page, item.get("page")))
    if segments:
        last = segments[-1]
        if last.get("text"):
            problems.append("%s: scanned page should have empty text" % last.get("seg_id"))
        if "no_text_layer" not in (last.get("flags") or []):
            problems.append("%s: missing no_text_layer flag" % last.get("seg_id"))

    coverage = result.get("coverage") or {}
    equations = coverage.get("equations") or {}
    if equations.get("expected") != 1 or equations.get("translated") != 1:
        problems.append("coverage.equations: expected 1/1, got %r" % equations)
    gaps = {item.get("seg_id") for item in result.get("untranslated", [])
            if isinstance(item, dict)}
    if "S0022" not in gaps:
        problems.append("untranslated must list S0022 (no text layer)")

    if problems:
        for problem in problems:
            print("PDF_CHECK FAIL:", problem)
        return 1
    print("pdf_check: OK 22 segments / page 1-2 boundary / equation 1 / table rows 2 / no-text page")
    return 0


if __name__ == "__main__":
    sys.exit(main())
