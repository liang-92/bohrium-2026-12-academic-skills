#!/usr/bin/env python3
"""Assertions for the PDF example case.

The PDF path is easy to fake with a single page of concatenated text.  This
checker verifies the parts that must survive PDF extraction:

  1. two source PDFs were indexed through a real PDF engine;
  2. each source has page 1/2 blocks in the expected order;
  3. every graph node/edge paragraph_id exists in the PDF-derived index.

Usage
  python scripts/pdf_check.py \
    --index examples/pdf-case/paragraph-index.json \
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
    parser.add_argument("--index", required=True)
    parser.add_argument("--result", required=True)
    args = parser.parse_args()

    index = common.load_json(args.index)
    result = common.load_json(args.result)
    sources = {s.get("source_id"): s for s in index.get("sources", [])}
    problems = []
    for source_id in ("primary", "secondary"):
        meta = (sources.get(source_id) or {}).get("meta") or {}
        if meta.get("pdf_engine") not in ("pymupdf", "pdfplumber", "pdftotext"):
            problems.append("%s: no PDF engine recorded" % source_id)
        if meta.get("pages") != 2:
            problems.append("%s: expected 2 PDF pages, got %r" % (source_id, meta.get("pages")))

    paragraphs = {p.get("paragraph_id"): p for p in index.get("paragraphs", [])}
    expected_pages = {
        "primary-p001": 1, "primary-p002": 1,
        "primary-p003": 2, "primary-p004": 2,
        "secondary-p001": 1, "secondary-p002": 1,
        "secondary-p003": 2, "secondary-p004": 2,
    }
    for pid, page in expected_pages.items():
        item = paragraphs.get(pid)
        if not item:
            problems.append("missing PDF paragraph %s" % pid)
        elif item.get("page") != page:
            problems.append("%s: expected page %d, got %r" % (pid, page, item.get("page")))

    graph = result.get("graph") or {}
    for kind in ("nodes", "edges"):
        for item in graph.get(kind, []):
            pid = item.get("paragraph_id")
            if pid not in paragraphs:
                problems.append("%s %s references unknown PDF paragraph %r" % (
                    kind[:-1], item.get("id"), pid))

    if problems:
        for problem in problems:
            print("PDF_CHECK FAIL:", problem)
        return 1
    print("pdf_check: OK 2 PDFs / 2 pages each / 8 paragraphs / %d nodes / %d edges" % (
        len(graph.get("nodes", [])), len(graph.get("edges", []))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
