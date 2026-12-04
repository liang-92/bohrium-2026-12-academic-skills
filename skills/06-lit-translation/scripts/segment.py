#!/usr/bin/env python3
"""Segment a paper into stable, page-aware translation units.

Input is plain text or Markdown (use the harness pdf-text-tool first for PDFs).
Page boundaries are recovered from form feeds, [[page:N]] markers, or a
--page-map JSON.  Cross-page/cross-column broken paragraphs are merged and
the merge is recorded.

Output: segments.json
  {"source_file":..., "page_count":..., "segments":[{seg_id,type,section,page,
   text,char_count,merged_from,flags}], "counts":{...}, "warnings":[...]}
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

HEADING_WORDS = (
    "abstract", "introduction", "background", "related work", "methods",
    "method", "materials and methods", "experimental", "experiments", "results",
    "results and discussion", "discussion", "conclusion", "conclusions",
    "limitations", "references", "bibliography", "acknowledgements",
    "acknowledgments", "keywords", "appendix", "supplementary",
    "摘要", "引言", "前言", "方法", "材料与方法", "结果", "讨论", "结论",
    "参考文献", "致谢", "关键词", "附录",
)
HEADING_NUM_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?\s+[A-Z\u4e00-\u9fff]")
FIG_CAP_RE = re.compile(r"^\s*(?:Fig(?:ure)?\.?|图)\s*\d+[A-Za-z]?\s*[.:：]?", re.I)
TAB_CAP_RE = re.compile(r"^\s*(?:Table|表)\s*\d+[A-Za-z]?\s*[.:：]?", re.I)
EQ_ONLY_RE = re.compile(r"^\s*\(\s*\d+[a-z]?\s*\)\s*$")
EQ_LINE_RE = re.compile(r"=\s*[^=]{1,80}\(\s*\d+[a-z]?\s*\)\s*$")
REF_ITEM_RE = re.compile(r"^\s*(?:\[\d+\]|\d+\.)\s+[A-Z\u4e00-\u9fff]")
NO_TEXT_RE = re.compile(r"\[\[\s*no_text_layer(?:\s*[:=]\s*page\s*=\s*(\d+))?\s*\]\]", re.I)
PAGE_MARK_RE = re.compile(r"\[\[page\s*[:=]?\s*(\d+)\]\]|<<page\s*[:=]?\s*(\d+)>>", re.I)
SENT_END = ".?!。！？；;:"
HEAD_WORDS = {"abstract", "introduction", "background", "methods", "method",
              "materials", "results", "result", "discussion", "conclusion",
              "conclusions", "references", "bibliography", "acknowledgements",
              "acknowledgments", "appendix", "supporting information"}


def is_heading_line(line):
    stripped = line.strip()
    if not stripped or len(stripped) > 90:
        return False
    if stripped.startswith("#"):
        return True
    if re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Z]", stripped):
        return True
    words = stripped.strip(":").split()
    if len(words) <= 8 and not stripped.endswith((".", ",", ";", ":")):
        if stripped.lower().strip(":") in HEAD_WORDS:
            return True
        if stripped.isupper() and len(stripped) <= 90:
            return True
    return False


def split_pages(text):
    """Return list of (page_number_or_None, page_text)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if "\f" in text:
        return [(i + 1, part) for i, part in enumerate(text.split("\f"))]
    markers = list(PAGE_MARK_RE.finditer(text))
    if markers:
        pages = []
        preamble = text[:markers[0].start()]
        if preamble.strip():
            pages.append((1, preamble))
        for i, match in enumerate(markers):
            start = match.end()
            end = markers[i + 1].start() if i + 1 < len(markers) else len(text)
            number = int(match.group(1) or match.group(2))
            pages.append((number, text[start:end]))
        return pages
    return [(None, text)]


def drop_running_lines(pages):
    """Drop short lines repeated on >=40% of pages (headers/footers)."""
    if len(pages) < 3:
        return pages, []
    counts = {}
    page_lines = []
    for _, page_text in pages:
        lines = [l.strip() for l in page_text.split("\n")]
        page_lines.append(lines)
        seen = set()
        for line in lines:
            key = re.sub(r"\d+", "#", common.norm_key(line))
            if not key or len(line) > 90 or key in seen:
                continue
            seen.add(key)
            counts[key] = counts.get(key, 0) + 1
    repeated = {k for k, v in counts.items() if v >= max(3, int(0.4 * len(pages)))}
    dropped = []
    cleaned = []
    for (number, _), lines in zip(pages, page_lines):
        kept = []
        for line in lines:
            key = re.sub(r"\d+", "#", common.norm_key(line))
            if key in repeated:
                dropped.append({"page": number, "text": line})
            else:
                kept.append(line)
        cleaned.append((number, "\n".join(kept)))
    return cleaned, dropped


def join_lines(lines):
    """Join physical lines into one paragraph, undoing end-of-line hyphenation."""
    text = ""
    joins = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if not text:
            text = line
            continue
        if text.endswith("-") and line[:1].islower():
            joins.append(text[-12:] + "|" + line[:12])
            text = text[:-1] + line
        elif re.match(r"^[a-z(]", line) and text[-1:] in ",;":
            text = text + " " + line
        else:
            text = text + " " + line
    return text, joins


def blockify(page_text):
    """Split a page into raw blocks by blank lines; keep table rows separate."""
    raw = re.split(r"\n[\t ]*\n", page_text)
    blocks = []
    for chunk in raw:
        lines = chunk.split("\n")
        buffer = []

        def flush():
            if buffer:
                joined, joins = join_lines(buffer)
                if joined.strip():
                    blocks.append({"text": joined.strip(), "joins": joins,
                                   "lines": len(buffer)})
                buffer.clear()

        for line in lines:
            stripped = line.strip()
            if is_heading_line(line):
                flush()
                blocks.append({"text": stripped, "joins": [], "lines": 1})
                continue
            is_row = stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2
            if is_row:
                flush()
                blocks.append({"text": stripped, "joins": [], "lines": 1})
            else:
                buffer.append(line)
        flush()
    return blocks


def split_long(text, limit=900):
    """Split an over-long block at sentence boundaries, never mid-sentence."""
    if len(text) <= limit:
        return [text]
    sentences = re.split(r"(?<=[.!?。！？])\s+", text)
    chunks = []
    current = ""
    for sentence in sentences:
        if not sentence:
            continue
        if current and len(current) + len(sentence) + 1 > limit:
            chunks.append(current.strip())
            current = sentence
        else:
            current = (current + " " + sentence).strip()
    if current:
        chunks.append(current.strip())
    return chunks or [text]


def classify(text, in_references, prev_type):
    stripped = text.strip()
    low = stripped.lower().strip("# ").strip()
    if stripped.startswith("#"):
        level = len(stripped) - len(stripped.lstrip("#"))
        title = stripped.lstrip("#").strip()
        return ("title" if level == 1 else "heading"), title
    if len(stripped) <= 90 and (EQ_ONLY_RE.match(stripped) or EQ_LINE_RE.search(stripped)):
        return "equation", None
    if FIG_CAP_RE.match(stripped):
        return "figure_caption", None
    if TAB_CAP_RE.match(stripped):
        return "table_caption", None
    if stripped.startswith("|"):
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if cells and all(cell == "" or re.fullmatch(r":?-{2,}:?", cell) for cell in cells):
            return "table_separator", None
        if prev_type in ("table_header", "table_row"):
            return "table_row", None
        return "table_header", None
    if in_references and REF_ITEM_RE.match(stripped):
        return "reference", None
    if len(stripped) <= 80 and not stripped.endswith(tuple(SENT_END)):
        if HEADING_NUM_RE.match(stripped):
            return "heading", stripped
        if low in HEADING_WORDS or (low.split(":")[0].strip() in HEADING_WORDS and len(low) < 60):
            return "heading", stripped
        if stripped.isupper() and len(stripped.split()) <= 10:
            return "heading", stripped.title()
    return "body", None


def merge_across(segments, warnings):
    """Merge a paragraph broken by a page/column boundary."""
    merged = []
    for seg in segments:
        if not merged:
            merged.append(seg)
            continue
        prev = merged[-1]
        prev_text = prev["text"].rstrip()
        next_text = seg["text"].lstrip()
        same_kind = prev["type"] in ("body", "table_header") and seg["type"] == prev["type"]
        broken_tail = (not prev_text.endswith(tuple(SENT_END))) and not prev_text.endswith("-")
        continuation = next_text[:1].islower() or next_text[:1] in ",;)]"
        hyphen_break = prev_text.endswith("-") and next_text[:1].islower()
        if same_kind and (continuation or hyphen_break) and (broken_tail or hyphen_break):
            if hyphen_break:
                prev["text"] = prev_text[:-1] + next_text
            else:
                prev["text"] = prev_text + " " + next_text
            prev["merged_from"].append(seg["seg_id"])
            prev["pages"] = sorted(set(prev["pages"] + seg["pages"]))
            prev["page"] = prev["pages"][0]
            prev["char_count"] = len(prev["text"])
            warnings.append("merged %s into %s across a page/column boundary" % (
                seg["seg_id"], prev["seg_id"]))
        else:
            merged.append(seg)
    return merged


def build(text, source_file):
    pages = split_pages(text)
    pages, dropped_headers = drop_running_lines(pages)
    raw = []
    for page_number, page_text in pages:
        no_text = bool(NO_TEXT_RE.search(page_text))
        if no_text:
            page_text = NO_TEXT_RE.sub("", page_text)
            raw.append({"text": "", "page": page_number, "joins": [], "no_text": True})
        for block in blockify(page_text):
            for piece in split_long(block["text"]):
                raw.append({"text": piece, "page": page_number,
                            "joins": block["joins"] if piece == block["text"] else []})

    segments = []
    in_references = False
    section = None
    prev_type = None
    for item in raw:
        if item.get("no_text"):
            kind, heading = "body", None
        else:
            kind, heading = classify(item["text"], in_references, prev_type)
        if kind == "table_separator":
            continue
        if kind == "heading":
            section = heading
            low = (heading or "").lower()
            if low.strip("# ").strip() in ("references", "bibliography", "参考文献"):
                in_references = True
            elif in_references and low and not low.startswith(("references", "bibliography")):
                in_references = False
        elif kind == "title":
            section = section or item["text"]
        text_value = item["text"].lstrip("#").strip() if kind in ("title", "heading") else item["text"]
        seg = {
            "seg_id": None,
            "type": kind,
            "section": section,
            "page": item["page"],
            "pages": [item["page"]] if item["page"] is not None else [],
            "text": text_value,
            "char_count": len(text_value),
            "merged_from": [],
            "flags": [],
        }
        if item["joins"]:
            seg["flags"].append("hyphen_joined")
        if item.get("no_text"):
            seg["flags"].append("no_text_layer")
        segments.append(seg)
        prev_type = kind

    merge_warnings = []
    segments = merge_across(segments, merge_warnings)
    warnings = list(merge_warnings)
    for i, seg in enumerate(segments, 1):
        seg["seg_id"] = "S%04d" % i
        seg["seq"] = i

    if all(p is None for p, _ in pages):
        warnings.append("no page markers found: source_location uses paragraph id only")
    if dropped_headers:
        warnings.append("dropped %d repeated header/footer line(s)" % len(dropped_headers))
    for seg in segments:
        if seg["char_count"] > 2500:
            warnings.append("%s is very long (%d chars); consider splitting manually" % (
                seg["seg_id"], seg["char_count"]))
    if not segments:
        warnings.append("no text block found; input may be empty or image-only")

    counts = {}
    for seg in segments:
        counts[seg["type"]] = counts.get(seg["type"], 0) + 1
    return {
        "source_file": source_file,
        "page_count": len([p for p in pages if p[0] is not None]) or None,
        "has_page_numbers": any(p is not None for p, _ in pages),
        "segments": segments,
        "counts": counts,
        "dropped_headers": dropped_headers,
        "warnings": warnings,
    }


def main():
    common.setup_stdout()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--text", required=True, help="plain text / markdown file")
    parser.add_argument("--out", default="/app/work/segments.json")
    parser.add_argument("--encoding", default="utf-8")
    args = parser.parse_args()

    with open(args.text, "r", encoding=args.encoding, errors="replace") as handle:
        text = handle.read()
    # 只写相对路径：提交包里的示例不能带本机绝对路径
    source_ref = os.path.basename(args.text)
    if os.path.isdir("/input"):
        try:
            rel = os.path.relpath(os.path.abspath(args.text), "/input")
            if not rel.startswith(".."):
                source_ref = rel.replace("\\", "/")
        except ValueError:
            pass
    payload = build(text, source_ref)
    common.dump_json(payload, args.out)
    print("segment: %d segments %s; pages=%s" % (
        len(payload["segments"]), payload["counts"], payload["page_count"]))
    for warning in payload["warnings"]:
        print("  warning:", warning)
    return 0


if __name__ == "__main__":
    sys.exit(main())
