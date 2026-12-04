#!/usr/bin/env python3
"""Normalise an input document into /app/work/source.txt.

- text / markdown: copied as-is
- PDF: extracts the text layer page by page (PyMuPDF -> pdfplumber -> pdftotext)
- a page without a text layer becomes [[page:N]] + [[no_text_layer]]

Usage
  python scripts/prepare.py --input /input/paper.pdf --out /app/work/source.txt
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402


def order_blocks(raw, page_width):
    """Order PDF text blocks, reading two-column pages column by column.

    A naive ``(y, x)`` sort interleaves the left and right columns line by
    line.  Full-width blocks (title, wide table, section banner) split the
    page into horizontal bands; inside a band the left column is read before
    the right column, which is what a human does on a two-column paper.
    Pages that do not look like two columns keep the plain top-to-bottom
    order, so single-column PDFs are unchanged.
    """
    entries = []
    for item in raw or []:
        if len(item) < 5:
            continue
        text = (item[4] or "").strip()
        if not text:
            continue
        try:
            x0, y0, x1, y1 = (float(v) for v in item[:4])
        except (TypeError, ValueError):
            continue
        entries.append({"text": text, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                        "cy": (y0 + y1) / 2.0})
    if len(entries) < 4 or page_width <= 0:
        return [e["text"] for e in sorted(entries, key=lambda e: (e["y0"], e["x0"]))]

    mid = page_width / 2.0
    left, right, full = [], [], []
    for entry in entries:
        width = entry["x1"] - entry["x0"]
        if width >= page_width * 0.55 or (entry["x0"] < mid - 10 and entry["x1"] > mid + 10):
            full.append(entry)
        elif entry["x1"] <= mid + 10:
            left.append(entry)
        elif entry["x0"] >= mid - 10:
            right.append(entry)
        else:
            full.append(entry)
    key = lambda e: (e["y0"], e["x0"])
    if len(left) < 2 or len(right) < 2:
        return [e["text"] for e in sorted(entries, key=key)]

    # Both columns must occupy the same vertical region; otherwise this is
    # probably a single column plus a sidebar, and plain order is safer.
    left_y = (min(e["y0"] for e in left), max(e["y1"] for e in left))
    right_y = (min(e["y0"] for e in right), max(e["y1"] for e in right))
    if max(left_y[0], right_y[0]) >= min(left_y[1], right_y[1]):
        return [e["text"] for e in sorted(entries, key=key)]

    left.sort(key=key)
    right.sort(key=key)
    full.sort(key=key)
    col_top = min(e["y0"] for e in left + right)
    col_bottom = max(e["y1"] for e in left + right)
    top, middle, bottom = [], [], []
    for entry in full:
        if entry["y1"] <= col_top + 2:
            top.append(entry)
        elif entry["y0"] >= col_bottom - 2:
            bottom.append(entry)
        else:
            middle.append(entry)

    ordered = list(top)
    remaining_left, remaining_right = list(left), list(right)
    for separator in middle:
        band_left = [e for e in remaining_left if e["cy"] < separator["y0"]]
        band_right = [e for e in remaining_right if e["cy"] < separator["y0"]]
        remaining_left = [e for e in remaining_left if e["cy"] >= separator["y0"]]
        remaining_right = [e for e in remaining_right if e["cy"] >= separator["y0"]]
        ordered.extend(band_left)
        ordered.extend(band_right)
        ordered.append(separator)
    ordered.extend(remaining_left)
    ordered.extend(remaining_right)
    ordered.extend(bottom)
    return [e["text"] for e in ordered]


def read_pdf(path):
    """Return (pages, engine) where pages is a list of page strings."""
    fitz = None
    try:
        import pymupdf as fitz  # preferred, no deprecation warning
    except Exception:
        try:
            import fitz  # older PyMuPDF
        except Exception:
            pass
    if fitz is not None:
        try:
            doc = fitz.open(path)
            pages = []
            for page in doc:
                raw = page.get_text("blocks") or []
                blocks = order_blocks(raw, page.rect.width)
                pages.append("\n\n".join(blocks))
            return pages, "pymupdf"
        except Exception:
            pass
    try:
        import pdfplumber

        with pdfplumber.open(path) as doc:
            pages = [page.extract_text() or "" for page in doc.pages]
        return pages, "pdfplumber"
    except Exception:
        pass
    if shutil.which("pdftotext"):
        proc = subprocess.run(["pdftotext", "-layout", path, "-"],
                              capture_output=True, text=True)
        if proc.returncode == 0:
            return proc.stdout.split("\f"), "pdftotext"
    raise RuntimeError("no PDF text extractor available (tried pymupdf, pdfplumber, pdftotext)")


def main():
    common.setup_stdout()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", default="/app/work/source.txt")
    args = parser.parse_args()

    lower = args.input.lower()
    if lower.endswith((".txt", ".md", ".markdown")):
        with open(args.input, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        if "[[page" in text or "<<page" in text:
            out_dir = os.path.dirname(os.path.abspath(args.out))
            if out_dir:
                os.makedirs(out_dir, exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as handle:
                handle.write(text)
            print("prepare: plain text with existing page markers -> %s" % args.out)
            return 0
        pages, engine = [text], "plain-text"
    elif lower.endswith(".pdf"):
        pages, engine = read_pdf(args.input)
    else:
        raise SystemExit("unsupported input type: %s" % args.input)

    no_text = [i + 1 for i, page in enumerate(pages) if not page.strip()]
    chunks = []
    for i, page in enumerate(pages, 1):
        chunks.append("[[page:%d]]" % i)
        if not page.strip():
            chunks.append("[[no_text_layer]]")
        else:
            chunks.append(page.strip())
    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        handle.write("\n\n".join(chunks) + "\n")

    print("prepare: %d page(s) via %s -> %s" % (len(pages), engine, args.out))
    if no_text:
        print("  pages without text layer (flagged, will stay untranslated):", no_text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
