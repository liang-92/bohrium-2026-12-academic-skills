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
            pages = [page.get_text("text") for page in doc]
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
