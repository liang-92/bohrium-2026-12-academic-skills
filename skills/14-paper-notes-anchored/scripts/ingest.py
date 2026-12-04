#!/usr/bin/env python3
"""Turn a case package into a paragraph index with stable, verifiable anchors.

Supported inputs (auto-detected): PDF, Markdown, plain text, JSON paragraph
collections, JATS/XML, DOCX, HTML.  The index is the single factual substrate
used by scan / read / check / pack; nothing downstream re-parses the paper.

Design rules:
  * keep the paper's own section order; never invent a section that is absent;
  * every paragraph gets a stable pid; supplied paragraph ids are preserved;
  * page numbers only when the source really has pages (PDF);
  * table rows become first-class paragraphs so a quote can come from a row.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import subprocess
import warnings
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

import common as C

HEADING_NUMBER = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,3})[.)]?\s+(\S.{1,110})$")
ROMAN_HEADING = re.compile(r"^\s*([IVX]{1,5})[.)]\s+(\S.{1,110})$")
CN_HEADING = re.compile(r"^\s*([一二三四五六七八九十百]+)[、.)]\s*(\S.{1,110})$")
CAPTION = re.compile(r"^\s*(Table|Tab\.|Fig(?:ure)?\.?)\s*([0-9]{1,3}[A-Za-z]?)[.:]?\s*(.*)$", re.I)


def _norm_object(label: str, number: str) -> str:
    label = (label or "").lower()
    prefix = "Table" if label.startswith("tab") else "Fig."
    return "%s %s" % (prefix, number)


def _block(text, kind="body", page=None, level=0, size=None, bold=False,
           source_id="S1", object_id=None, provided_pid=None):
    return {
        "text": C.norm(text),
        "kind": kind,
        "page": page,
        "level": int(level or 0),
        "size": size,
        "bold": bool(bold),
        "source_id": source_id,
        "object": object_id,
        "provided_pid": provided_pid,
    }


# --------------------------------------------------------------------------
# Markdown / plain text
# --------------------------------------------------------------------------

def _table_row_to_text(line: str) -> str:
    line = line.strip()
    if line.startswith("|"):
        cells = [c.strip() for c in line.strip("|").split("|")]
        return " | ".join(cells)
    return re.sub(r"\s{2,}", " | ", line).strip()


def _table_like(line: str) -> bool:
    if "|" in line:
        return True
    return len(re.findall(r"\s{2,}", line)) >= 2 and len(line) < 400


def parse_markdown(text, source_id):
    blocks = []
    para = []
    table = []
    last_object = None
    in_fence = False

    def flush_para():
        nonlocal para
        if para:
            joined = C.dehyphenate(" ".join(para))
            blocks.append(_block(joined, "body", source_id=source_id))
            para = []

    def flush_table():
        nonlocal table
        for row in table:
            row_text = _table_row_to_text(row)
            if row_text and not re.fullmatch(r"[\s|:\-]+", row_text):
                blocks.append(_block(row_text, "table_row", source_id=source_id, object_id=last_object))
        table = []

    for raw in text.splitlines():
        line = raw.rstrip()
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        heading = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", line)
        if heading:
            flush_para(); flush_table()
            blocks.append(_block(heading.group(2), "heading", level=len(heading.group(1)),
                                 source_id=source_id))
            last_object = None
            continue
        if re.match(r"^\s*\|.*\|\s*$", line):
            flush_para()
            table.append(line)
            continue
        if not line.strip():
            flush_para(); flush_table()
            continue
        flush_table()
        if not blocks and line.strip().startswith("**") and line.strip().endswith("**"):
            title = line.strip().strip("*").strip()
            if len(title) >= 8:
                blocks.append(_block(title, "heading", level=1, source_id=source_id))
                continue
        cap_line = re.sub(r"^\s*\*\*(.+?)\*\*\s*", r"\1 ", line).strip()
        cap = CAPTION.match(cap_line)
        if cap:
            flush_para()
            obj = _norm_object(cap.group(1), cap.group(2))
            last_object = obj
            kind = "table_caption" if obj.startswith("Table") else "figure_caption"
            blocks.append(_block(cap_line, kind, source_id=source_id, object_id=obj))
            continue
        para.append(line.strip())
    flush_para(); flush_table()
    return blocks


def parse_plain(text, source_id):
    blocks = []
    para = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            if para:
                blocks.append(_block(C.dehyphenate(" ".join(para)), "body", source_id=source_id))
                para = []
            continue
        if _looks_heading(line, None, False, None):
            if para:
                blocks.append(_block(C.dehyphenate(" ".join(para)), "body", source_id=source_id))
                para = []
            blocks.append(_block(_strip_heading_number(line)[1], "heading",
                                 level=_heading_level(line), source_id=source_id))
            continue
        if not blocks and 8 <= len(line) <= 180 and not re.search(r"[.!?。！？]$", line):
            blocks.append(_block(line, "heading", level=1, source_id=source_id))
            continue
        cap = CAPTION.match(line)
        if cap:
            if para:
                blocks.append(_block(C.dehyphenate(" ".join(para)), "body", source_id=source_id))
                para = []
            obj = _norm_object(cap.group(1), cap.group(2))
            blocks.append(_block(line, "table_caption" if obj.startswith("Table") else "figure_caption",
                                 source_id=source_id, object_id=obj))
            continue
        if _table_like(line) and re.search(r"\d", line) and len(line) < 400:
            if para:
                blocks.append(_block(C.dehyphenate(" ".join(para)), "body", source_id=source_id))
                para = []
            blocks.append(_block(_table_row_to_text(line), "table_row", source_id=source_id))
            continue
        para.append(line)
    if para:
        blocks.append(_block(C.dehyphenate(" ".join(para)), "body", source_id=source_id))
    return blocks


# --------------------------------------------------------------------------
# Heading heuristics
# --------------------------------------------------------------------------

def _strip_heading_number(text):
    text = C.norm(text)
    m = HEADING_NUMBER.match(text)
    if m:
        return m.group(1), m.group(2).strip()
    m = ROMAN_HEADING.match(text)
    if m:
        return m.group(1), m.group(2).strip()
    m = CN_HEADING.match(text)
    if m:
        return m.group(1), m.group(2).strip()
    return "", text


def _heading_level(text):
    text = C.norm(text)
    m = HEADING_NUMBER.match(text)
    if m:
        return m.group(1).count(".") + 1
    if CN_HEADING.match(text):
        return 1
    return 1


def _heading_noise(text, known=False):
    """Reject table cells, axis labels and figure tags that look like headings."""
    if known:
        return False
    if re.search(r"[()\[\]{}<>]", text):
        return True
    if re.match(r"^[A-Z]{2,8}(?:[-\s][A-Z]{2,8})*$", text):
        return True
    if re.match(r"^[·•]\s*\d", text):
        return True
    if re.match(r"^\d+[KMB]?$", text, re.I):
        return True
    if re.match(r"^(?:WSJ|WMT|EN|DE|FR|F1|BLEU|PPL)\b", text, re.I):
        return True
    return False


def _looks_heading(text, size, bold, body_size):
    text = C.norm(text)
    if not text or len(text) < 3 or len(text) > 130:
        return False
    if text.endswith((".", ",", ";", ":", "。", "，", "；", "：")):
        return False
    if text[0].islower():
        return False
    plain = re.sub(r"^\d+(?:\.\d+)*[.)]?\s*", "", text)
    known = C.norm_key(plain) in C.HEADING_WORDS
    if _heading_noise(text, known):
        return False
    if len(plain.split()) > 16 and not HEADING_NUMBER.match(text):
        return False
    if re.match(r"^(Fig(?:ure)?|Table|Tab\.)\s*\d", text, re.I):
        return False
    numbered = bool(HEADING_NUMBER.match(text) or ROMAN_HEADING.match(text) or CN_HEADING.match(text))
    if numbered:
        _, rest = _strip_heading_number(text)
        if _heading_noise(rest, C.norm_key(rest) in C.HEADING_WORDS):
            return False
        if size is None or body_size is None:
            return True
        return size >= body_size * 0.93
    if known:
        return True
    if size is not None and body_size:
        if size >= body_size * 1.12 and len(text) <= 110:
            return True
        if bold and size >= body_size * 1.02 and len(text) <= 90:
            return True
    if text.isupper() and 1 <= len(text.split()) <= 10:
        return True
    return False


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------

def _pdf_pages_fitz(path):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", FutureWarning)
            import fitz  # type: ignore
    except Exception:
        return None
    try:
        doc = fitz.open(path)
    except Exception:
        return None
    if getattr(doc, "needs_pass", False):
        return None
    pages = []
    for pno, page in enumerate(doc):
        data = page.get_text("dict")
        blocks = [b for b in data.get("blocks", []) if b.get("type") == 0]
        width = float(page.rect.width or 600)
        left = [b for b in blocks if b.get("bbox", [0, 0, 0, 0])[2] <= width * 0.52]
        right = [b for b in blocks if b.get("bbox", [0, 0, 0, 0])[0] >= width * 0.48]
        if len(left) >= 2 and len(right) >= 2 and len(left) + len(right) >= len(blocks) * 0.75:
            ordered = sorted(left, key=lambda b: (b["bbox"][1], b["bbox"][0])) + \
                      sorted(right, key=lambda b: (b["bbox"][1], b["bbox"][0]))
        else:
            ordered = sorted(blocks, key=lambda b: (round(b["bbox"][1] / 12.0), b["bbox"][0]))
        lines = []
        for block_index, block in enumerate(ordered):
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                text = "".join(span.get("text", "") for span in spans)
                if not text.strip():
                    continue
                sizes = [float(s.get("size", 0) or 0) for s in spans]
                bold = any("Bold" in str(s.get("font", "")) or
                           (int(s.get("flags", 0)) & 16) for s in spans)
                bbox = line.get("bbox", [0, 0, 0, 0])
                lines.append({
                    "text": C.norm(text),
                    "size": max(sizes) if sizes else None,
                    "bold": bold,
                    "block": block_index,
                    "x0": bbox[0], "y0": bbox[1], "x1": bbox[2], "y1": bbox[3],
                })
        pages.append({"page": pno + 1, "lines": _merge_pdf_table_lines(lines),
                      "width": width, "height": float(page.rect.height or 800)})
    doc.close()
    return pages


def _pdf_pages_pdfplumber(path):
    try:
        import pdfplumber  # type: ignore
    except Exception:
        return None
    try:
        pages = []
        with pdfplumber.open(path) as pdf:
            for pno, page in enumerate(pdf.pages):
                text = page.extract_text() or ""
                lines = [{"text": C.norm(line), "size": None, "bold": False,
                          "block": i // 3, "x0": 0, "y0": i, "x1": 0, "y1": i}
                         for i, line in enumerate(text.splitlines()) if line.strip()]
                pages.append({"page": pno + 1, "lines": lines,
                              "width": float(page.width or 600),
                              "height": float(page.height or 800)})
        return pages
    except Exception:
        return None


def _pdf_pages_pdftotext(path):
    from shutil import which
    exe = which("pdftotext")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "-layout", "-enc", "UTF-8", str(path), "-"],
                             capture_output=True, timeout=90)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    text = out.stdout.decode("utf-8", errors="replace")
    pages = []
    for pno, page_text in enumerate(text.split("\f")):
        lines = []
        for i, line in enumerate(page_text.splitlines()):
            if line.strip():
                lines.append({"text": C.norm(line), "size": None, "bold": False,
                              "block": i, "x0": 0, "y0": i, "x1": 0, "y1": i})
        if lines:
            pages.append({"page": pno + 1, "lines": lines, "width": 600, "height": 800})
    return pages


def _merge_pdf_table_lines(lines):
    """PDF table cells often arrive as separate lines sharing one y coordinate.

    Merge short same-row cells into one ``cell | cell`` line so the downstream
    table-row logic can see a row instead of isolated cells.
    """
    merged = []
    i = 0
    while i < len(lines):
        line = lines[i]
        group = [line]
        j = i + 1
        while j < len(lines):
            other = lines[j]
            if abs(float(other.get("y0", 0)) - float(line.get("y0", 0))) > 2.2:
                break
            group.append(other)
            j += 1
        texts = [C.norm(item.get("text") or "") for item in group]
        xs = {round(float(item.get("x0", 0)), 1) for item in group}
        plain_row = " ".join(texts)
        if (2 <= len(group) <= 8 and len(xs) >= 2
                and _looks_heading(plain_row, None, False, None)
                and re.search(r"[A-Za-z\u4e00-\u9fff]{3,}", plain_row)
                and all(len(text) <= 90 for text in texts)):
            # A numbered heading split into two x-positions ("3.3" + title).
            row = dict(line)
            row["text"] = plain_row
            row["table_candidate"] = False
            merged.append(row)
            i = j
            continue
        if (2 <= len(group) <= 8 and len(xs) >= 2
                and all(len(text) <= 45 for text in texts)
                and sum(1 for text in texts if re.search(r"\d", text)) >= 2
                and 3 <= sum(len(text) for text in texts) <= 220):
            ordered = sorted(group, key=lambda item: float(item.get("x0", 0)))
            row = dict(line)
            row["text"] = " | ".join(text for text in (C.norm(x.get("text") or "")
                                                       for x in ordered) if text)
            row["table_candidate"] = True
            merged.append(row)
            i = j
        else:
            merged.append(line)
            i += 1
    return merged


def _drop_repeated_margins(pages):
    if len(pages) < 4:
        return
    counts = {}
    for page in pages:
        texts = [page["lines"][0]["text"]] if page["lines"] else []
        if len(page["lines"]) > 1:
            texts.append(page["lines"][-1]["text"])
        for text in texts:
            key = C.norm_key(text)
            if key and len(key) < 90:
                counts[key] = counts.get(key, 0) + 1
    threshold = max(3, int(len(pages) * 0.5))
    drop = {k for k, v in counts.items() if v >= threshold and not re.search(r"\d{4}", k)}
    for page in pages:
        lines = page["lines"]
        if lines and C.norm_key(lines[0]["text"]) in drop:
            lines = lines[1:]
        if lines and C.norm_key(lines[-1]["text"]) in drop:
            lines = lines[:-1]
        page["lines"] = lines


def _blocks_from_pdf_pages(pages, source_id):
    all_lines = [line for page in pages for line in page["lines"]]
    sizes = [line["size"] for line in all_lines if line.get("size")]
    body_size = statistics.median(sizes) if sizes else None
    blocks = []
    para = []
    para_block = None
    para_page = None
    last_page = None

    def flush():
        nonlocal para
        if para:
            blocks.append(_block(C.dehyphenate(" ".join(para)), "body", page=para_page,
                                 source_id=source_id))
            para = []

    for page in pages:
        # A paragraph must never be stitched across a page boundary: the first
        # page would otherwise become the anchor for text from the next page.
        if last_page is not None and page["page"] != last_page:
            flush()
            para_block = None
        last_page = page["page"]
        for line in page["lines"]:
            text = line["text"]
            cap = CAPTION.match(text)
            if cap:
                flush()
                obj = _norm_object(cap.group(1), cap.group(2))
                blocks.append(_block(text, "table_caption" if obj.startswith("Table") else "figure_caption",
                                     page=page["page"], source_id=source_id, object_id=obj))
                continue
            if line.get("table_candidate") and " | " in text:
                flush()
                blocks.append(_block(_table_row_to_text(text), "table_row",
                                     page=page["page"], source_id=source_id))
                para_block = None
                continue
            if _looks_heading(text, line.get("size"), line.get("bold"), body_size):
                flush()
                number, title = _strip_heading_number(text)
                blocks.append(_block(title, "heading", page=page["page"],
                                     level=_heading_level(text), size=line.get("size"),
                                     bold=line.get("bold"), source_id=source_id))
                para_block = None
                continue
            if _table_like(text) and len(text) < 400 and re.search(r"\d", text):
                flush()
                blocks.append(_block(_table_row_to_text(text), "table_row", page=page["page"],
                                     source_id=source_id))
                continue
            if line.get("block") != para_block:
                flush()
                para_block = line.get("block")
                para_page = page["page"]
            if para and para[-1].endswith("-") and text[:1].islower():
                para[-1] = para[-1][:-1] + text
            else:
                para.append(text)
    flush()
    return blocks


def parse_pdf(path, source_id):
    pages = _pdf_pages_fitz(path)
    channel = "pymupdf"
    if not pages or sum(len(p["lines"]) for p in pages) == 0:
        pages = _pdf_pages_pdfplumber(path)
        channel = "pdfplumber"
    if not pages or sum(len(p["lines"]) for p in pages) == 0:
        pages = _pdf_pages_pdftotext(path)
        channel = "pdftotext"
    if not pages:
        return [], {"status": "unreadable", "channel": None,
                    "warning": "PDF 无法解析（可能为扫描件或加密）"}
    _drop_repeated_margins(pages)
    chars = sum(len(line["text"]) for page in pages for line in page["lines"])
    if chars < 200:
        return [], {"status": "unreadable", "channel": channel,
                    "warning": "PDF 文本层不足 200 字符，疑似扫描件，需 OCR"}
    blocks = _blocks_from_pdf_pages(pages, source_id)
    return blocks, {"status": "ok", "channel": channel, "pages": len(pages), "chars": chars}


# --------------------------------------------------------------------------
# JSON / JATS / DOCX / HTML
# --------------------------------------------------------------------------

def _first_text(obj, keys):
    for key in keys:
        value = obj.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _blocks_from_paragraph_items(items, source_id):
    blocks = []
    current_section = None
    for index, item in enumerate(items):
        if isinstance(item, str):
            blocks.append(_block(item, "body", source_id=source_id))
            continue
        if not isinstance(item, dict):
            continue
        text = _first_text(item, ("text", "content", "body", "paragraph", "sentence", "value"))
        if not text:
            continue
        heading = _first_text(item, ("heading", "section_title", "section", "title"))
        if heading and re.fullmatch(r"[Ss]?\d+(?:\.\d+)*", heading.strip()):
            # A section id such as "S3" or "3.2" is metadata, not a heading.
            heading = ""
        if heading and heading != current_section:
            level = item.get("level") or item.get("section_level") or 1
            blocks.append(_block(heading, "heading", level=level, source_id=source_id))
            current_section = heading
        kind = "body"
        tag = str(item.get("type") or item.get("kind") or item.get("tag") or "").lower()
        if tag in ("heading", "title", "section-title"):
            kind = "heading"
        page = item.get("page") or item.get("page_number") or item.get("p")
        pid = (item.get("paragraph_id") or item.get("pid") or item.get("id")
               or item.get("para_id"))
        blocks.append(_block(text, kind, page=page, source_id=source_id,
                             level=item.get("level") or 0, provided_pid=pid))
    return blocks


def _blocks_from_sections(sections, source_id):
    blocks = []
    for section in sections:
        if not isinstance(section, dict):
            continue
        title = _first_text(section, ("title", "heading", "name", "section"))
        level = section.get("level") or 1
        page = section.get("page") or section.get("page_start")
        if title:
            blocks.append(_block(title, "heading", page=page, level=level, source_id=source_id))
        content = (section.get("paragraphs") or section.get("content")
                   or section.get("text") or section.get("body"))
        if isinstance(content, list):
            blocks.extend(_blocks_from_paragraph_items(content, source_id))
        elif isinstance(content, str):
            for chunk in re.split(r"\n\s*\n", content):
                if chunk.strip():
                    blocks.append(_block(chunk, "body", page=page, source_id=source_id))
    return blocks


def _natural_key(text):
    return [int(part) if part.isdigit() else part.lower()
            for part in re.split(r"(\d+)", str(text))]


def _blocks_from_mapping(mapping, source_id):
    blocks = []
    for key in sorted(mapping.keys(), key=_natural_key):
        value = mapping[key]
        if isinstance(value, str):
            if C.norm_key(value).rstrip(":") in C.HEADING_WORDS or (key.upper() == key and len(key) < 40):
                blocks.append(_block(value, "heading", level=1, source_id=source_id))
            else:
                blocks.append(_block(value, "body", source_id=source_id, provided_pid=key))
    return blocks


def parse_jats(xml_text, source_id):
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return []
    blocks = []
    title = root.find(".//article-title")
    if title is not None and "".join(title.itertext()).strip():
        blocks.append(_block("".join(title.itertext()), "heading", level=1, source_id=source_id))
    abstract = root.find(".//abstract")
    if abstract is not None:
        blocks.append(_block("Abstract", "heading", level=1, source_id=source_id))
        for para in abstract.iter("p"):
            text = "".join(para.itertext())
            if text.strip():
                blocks.append(_block(text, "body", source_id=source_id, provided_pid=para.get("id")))
    body = root.find(".//body")
    if body is not None:
        for sec in body.iter("sec"):
            title_el = sec.find("title")
            if title_el is not None and "".join(title_el.itertext()).strip():
                blocks.append(_block("".join(title_el.itertext()), "heading", level=2,
                                     source_id=source_id))
            for para in sec.findall("p"):
                text = "".join(para.itertext())
                if text.strip():
                    blocks.append(_block(text, "body", source_id=source_id, provided_pid=para.get("id")))
            for tw in sec.findall("table-wrap"):
                label = tw.find("label")
                caption = tw.find("caption")
                number = "".join(label.itertext()).strip() if label is not None else "1"
                obj = _norm_object("Table", number)
                cap_text = "".join(caption.itertext()) if caption is not None else ""
                blocks.append(_block("Table %s. %s" % (number, cap_text), "table_caption",
                                     source_id=source_id, object_id=obj))
                for tr in tw.iter("tr"):
                    cells = ["".join(td.itertext()).strip() for td in list(tr)]
                    if any(cells):
                        blocks.append(_block(" | ".join(cells), "table_row",
                                             source_id=source_id, object_id=obj))
            for fig in sec.findall("fig"):
                label = fig.find("label")
                caption = fig.find("caption")
                number = "".join(label.itertext()).strip() if label is not None else "1"
                obj = _norm_object("Fig", number)
                cap_text = "".join(caption.itertext()) if caption is not None else ""
                blocks.append(_block("%s. %s" % (obj, cap_text), "figure_caption",
                                     source_id=source_id, object_id=obj))
    return blocks


def parse_json_file(path, source_id):
    with open(path, "r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    return blocks_from_object(data, source_id)


def blocks_from_object(obj, source_id):
    if isinstance(obj, str):
        text = obj.strip()
        if text.startswith("<?xml") or "<article" in text[:500]:
            return parse_jats(text, source_id)
        if re.search(r"^#{1,6}\s+\S", text, re.M):
            return parse_markdown(text, source_id)
        return parse_plain(text, source_id)
    if isinstance(obj, list):
        blocks = []
        for item in obj:
            blocks.extend(blocks_from_object(item, source_id))
        return blocks
    if not isinstance(obj, dict):
        return []
    for key in ("jats", "xml", "fulltext_xml"):
        if isinstance(obj.get(key), str) and "<" in obj[key]:
            return parse_jats(obj[key], source_id)
    if isinstance(obj.get("sections"), list):
        return _blocks_from_sections(obj["sections"], source_id)
    if isinstance(obj.get("paragraphs"), list):
        return _blocks_from_paragraph_items(obj["paragraphs"], source_id)
    if isinstance(obj.get("body"), list):
        return _blocks_from_paragraph_items(obj["body"], source_id)
    for key in ("content", "text", "fulltext", "full_text", "raw"):
        if isinstance(obj.get(key), str) and len(obj[key]) > 200:
            return blocks_from_object(obj[key], source_id)
    mapping = {k: v for k, v in obj.items() if isinstance(v, str) and len(v) > 40}
    if len(mapping) >= 3 and not any(k in obj for k in ("title", "abstract")):
        return _blocks_from_mapping(mapping, source_id)
    return []


class _HTMLBlocks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.blocks = []
        self.buffer = []
        self.tag = None
        self.cell = None
        self.cells = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li"):
            self._flush()
            self.tag = tag
        elif tag == "tr":
            self._flush()
            self.tag = "tr"
            self.cells = []
        elif tag in ("td", "th") and self.tag == "tr":
            self._flush_cell()
            self.cell = []

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li"):
            self._flush()
            self.tag = None
        elif tag in ("td", "th") and self.tag == "tr":
            self._flush_cell()
        elif tag == "tr" and self.tag == "tr":
            self._flush_cell()
            text = C.norm(" | ".join(c for c in self.cells if c))
            if text:
                self.blocks.append(_block(text, "table_row"))
            self.cells = []
            self.tag = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)
        elif self.tag:
            self.buffer.append(data)

    def _flush(self):
        text = C.norm(" ".join(self.buffer))
        self.buffer = []
        if not text:
            return
        if self.tag and self.tag.startswith("h"):
            self.blocks.append(_block(text, "heading", level=int(self.tag[1])))
        elif self.tag == "tr":
            # A tr without td/th still yields one text line.
            self.blocks.append(_block(text, "table_row"))
        else:
            self.blocks.append(_block(text, "body"))

    def _flush_cell(self):
        if self.cell is None:
            return
        text = C.norm(" ".join(self.cell))
        self.cell = None
        if text:
            self.cells.append(text)


def parse_html(path, source_id):
    parser = _HTMLBlocks()
    parser.feed(Path(path).read_text(encoding="utf-8", errors="replace"))
    blocks = parser.blocks
    for block in blocks:
        block["source_id"] = source_id
    return blocks


def parse_docx(path, source_id):
    try:
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("word/document.xml")
    except Exception:
        return []
    try:
        root = ET.fromstring(xml)
    except Exception:
        return []
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    blocks = []
    for child in root.findall(".//w:body/*", ns):
        tag = child.tag.split("}")[-1]
        if tag == "p":
            text = "".join(node.text or "" for node in child.findall(".//w:t", ns))
            if not text.strip():
                continue
            style = child.find("./w:pPr/w:pStyle", ns)
            style_val = style.get("{%s}val" % ns["w"]) if style is not None else ""
            style_key = style_val.lower()
            if (style_key.startswith("heading") or style_key.startswith("标题")
                    or style_key in ("title", "标题") or style_val in ("1", "2", "3")):
                level = int(re.sub(r"\D", "", style_val) or 1)
                blocks.append(_block(text, "heading", level=level, source_id=source_id))
            else:
                blocks.append(_block(text, "body", source_id=source_id))
        elif tag == "tbl":
            for row in child.findall(".//w:tr", ns):
                cells = []
                for cell in row.findall("./w:tc", ns):
                    cells.append("".join(node.text or "" for node in cell.findall(".//w:t", ns)))
                if any(c.strip() for c in cells):
                    blocks.append(_block(" | ".join(cells), "table_row", source_id=source_id))
    return blocks


# --------------------------------------------------------------------------
# Sections and index assembly
# --------------------------------------------------------------------------

def build_sections(blocks):
    sections = []
    current = None

    def new_section(title, level, page, role=None):
        nonlocal current
        sid = "S%02d" % (len(sections) + 1)
        current = {
            "sid": sid,
            "number": _strip_heading_number(title)[0],
            "title": _strip_heading_number(title)[1],
            "heading": C.norm(title),
            "level": int(level) if level is not None else 1,
            "parent": None,
            "role": role or C.section_role(title),
            "page_start": page,
            "page_end": page,
            "chars": 0,
            "_blocks": [],
        }
        for other in reversed(sections):
            if other["level"] < current["level"]:
                current["parent"] = other["sid"]
                break
        sections.append(current)
        return current

    for block in blocks:
        if block["kind"] == "heading":
            title = block["text"]
            plain_title = C.norm_key(_strip_heading_number(title)[1])
            is_title = (not sections and block["level"] == 1 and len(title) >= 25
                        and plain_title not in C.HEADING_WORDS)
            # Some PDFs put a license/copyright banner before the real title;
            # the second level-1 heading is then the title, not a paper section.
            is_front_title = (not is_title and block["level"] == 1 and len(sections) <= 1
                              and len(title) >= 8 and not re.match(r"^\d", title)
                              and plain_title not in C.HEADING_WORDS)
            if is_title or is_front_title:
                current = new_section(title, 0, block["page"], role="front")
            else:
                current = new_section(title, block["level"], block["page"])
                if current["role"] == "other" and current["parent"]:
                    parent = next((s for s in sections if s["sid"] == current["parent"]), None)
                    if parent and parent["role"] in ("methods", "results", "discussion"):
                        current["role"] = parent["role"]
            current["_blocks"].append(block)
            continue
        if current is None:
            current = new_section("Front matter", 0, block["page"], role="front")
        current["_blocks"].append(block)
        if block["kind"] != "heading":
            current["chars"] += len(block["text"])
        if block["page"]:
            current["page_start"] = min(current["page_start"] or block["page"], block["page"])
            current["page_end"] = max(current["page_end"] or block["page"], block["page"])
    return sections


def attach_objects(paragraphs):
    objects = []
    by_key = {}
    current = None
    for idx, paragraph in enumerate(paragraphs):
        obj = paragraph.get("object")
        if paragraph["kind"] in ("table_caption", "figure_caption") and obj:
            key = C.norm_key(obj)
            if key not in by_key:
                current = {
                    "id": obj,
                    "kind": "table" if obj.startswith("Table") else "figure",
                    "page": paragraph["page"],
                    "sid": paragraph["sid"],
                    "caption_pid": paragraph["pid"],
                    "caption": paragraph["text"],
                    "body_pids": [],
                    "readable": False,
                }
                by_key[key] = current
                objects.append(current)
                # Some journals put the caption below the table. Attach the
                # immediately preceding unowned table rows to this caption.
                if current["kind"] == "table":
                    j = idx - 1
                    prefix = []
                    while j >= 0:
                        prev = paragraphs[j]
                        if prev["kind"] != "table_row" or prev.get("object"):
                            break
                        prefix.append(prev)
                        j -= 1
                    for row in reversed(prefix):
                        row["object"] = obj
                        current["body_pids"].append(row["pid"])
            else:
                current = by_key[key]
        elif paragraph["kind"] == "table_row":
            if not (current and current["kind"] == "table"):
                # Caption continuation/header text often sits between a caption
                # and its first row; use the nearest preceding caption in the
                # same section, but never cross a heading.
                for prev in reversed(paragraphs[max(0, idx - 8):idx]):
                    if prev["kind"] == "heading":
                        break
                    if prev["kind"] == "table_caption" and prev.get("object"):
                        current = by_key.get(C.norm_key(prev["object"]))
                        break
            if current and current["kind"] == "table":
                if paragraph["pid"] not in current["body_pids"]:
                    paragraph["object"] = current["id"]
                    current["body_pids"].append(paragraph["pid"])
        elif paragraph["kind"] in ("heading", "body"):
            current = None
    for obj in objects:
        obj["readable"] = bool(obj["body_pids"]) if obj["kind"] == "table" else False
    return objects


def parse_material(path, source_id):
    ext = os.path.splitext(path)[1].lower()
    meta = {"path": path, "kind": ext.lstrip("."), "channel": None, "status": "ok",
            "pages": None, "chars": 0, "warning": ""}
    if not os.path.exists(path):
        meta.update(status="missing", warning="文件不存在")
        return [], meta
    if ext == ".pdf":
        blocks, info = parse_pdf(path, source_id)
        meta.update(info)
        return blocks, meta
    try:
        if ext in (".md", ".markdown"):
            text = Path(path).read_text(encoding="utf-8", errors="replace")
            blocks = parse_markdown(text, source_id)
        elif ext == ".txt":
            text = Path(path).read_text(encoding="utf-8", errors="replace")
            blocks = parse_plain(text, source_id)
        elif ext == ".json":
            blocks = parse_json_file(path, source_id)
        elif ext in (".xml", ".jats"):
            blocks = parse_jats(Path(path).read_text(encoding="utf-8", errors="replace"), source_id)
        elif ext == ".docx":
            blocks = parse_docx(path, source_id)
        elif ext in (".html", ".htm"):
            blocks = parse_html(path, source_id)
        else:
            blocks = []
    except Exception as exc:  # noqa: BLE001
        meta.update(status="error", warning="解析失败: %s" % exc)
        return [], meta
    meta["chars"] = sum(len(b["text"]) for b in blocks)
    if not blocks:
        meta.update(status="empty", warning="未解析出任何段落")
    return blocks, meta


def build_index(case_path, input_dir="", task_path=""):
    case = {}
    if case_path and os.path.exists(case_path):
        try:
            case = C.load_json(case_path)
        except Exception:
            case = {}
    case_id = str(case.get("case_id") or case.get("id") or "")
    task_text = ""
    if task_path and os.path.exists(task_path):
        task_text = Path(task_path).read_text(encoding="utf-8", errors="replace")
    elif case_path:
        guess = os.path.join(os.path.dirname(os.path.abspath(case_path)), "task.md")
        if os.path.exists(guess):
            task_text = Path(guess).read_text(encoding="utf-8", errors="replace")

    materials = C.discover_materials(case, case_path, input_dir)
    warnings = []
    sources = []
    all_blocks = []
    for material in materials:
        blocks, meta = parse_material(material["path"], material["source_id"])
        meta["source_id"] = material["source_id"]
        meta["declared"] = material.get("declared", "")
        meta["title"] = blocks[0]["text"] if blocks else ""
        sources.append(meta)
        if meta.get("warning"):
            warnings.append("%s: %s" % (os.path.basename(material["path"]), meta["warning"]))
        all_blocks.extend(blocks)

    used = set()
    for order, block in enumerate(all_blocks, 1):
        provided = block.get("provided_pid")
        pid = C.norm(str(provided)) if provided else ""
        if not pid or pid in used:
            pid = "P%04d" % order
        suffix = 2
        base = pid
        while pid in used:
            pid = "%s#%d" % (base, suffix)
            suffix += 1
        used.add(pid)
        block["_pid"] = pid
        block["order"] = order

    sections = build_sections(all_blocks)
    paragraphs = []
    for section in sections:
        pids = []
        for block in section.pop("_blocks", []):
            paragraph = {
                "pid": block["_pid"],
                "source_id": block["source_id"],
                "sid": section["sid"],
                "section": section["heading"],
                "page": block["page"],
                "kind": block["kind"],
                "text": block["text"],
                "order": block["order"],
                "object": block.get("object"),
            }
            paragraphs.append(paragraph)
            pids.append(block["_pid"])
        section["paragraphs"] = pids

    paragraphs.sort(key=lambda p: p["order"])
    objects = attach_objects(paragraphs)
    questions = C.extract_questions(case, task_text)
    heading_count = sum(1 for s in sections if s["level"] > 0)
    quality = "high" if heading_count >= 4 else ("medium" if heading_count >= 1 else "low")
    if quality == "low":
        warnings.append("未识别到章节标题，笔记需按段落锚点组织并在 uncertainty 说明")
    page_mode = "pdf_pages" if any(p["page"] for p in paragraphs) else "none"
    if page_mode == "none":
        warnings.append("材料无 PDF 页码；location.page 必须写 not_reported，不得编造页码")
    stats = {
        "sources": len(sources),
        "sections": len(sections),
        "paragraphs": len(paragraphs),
        "chars": sum(len(p["text"]) for p in paragraphs),
        "pages": max([p["page"] for p in paragraphs if p["page"]] or [0]) or 0,
        "objects": len(objects),
        "questions": len(questions),
    }
    paper_meta = case.get("paper") if isinstance(case, dict) else None
    case_title = ""
    if isinstance(paper_meta, dict):
        case_title = C.norm(paper_meta.get("title") or "")
    elif isinstance(case, dict):
        case_title = C.norm(case.get("title") or "")
    index = {
        "case_id": case_id,
        "case_path": C.safe_path(case_path),
        "paper_title": case_title or C.paper_title(sections),
        "built_at": C.now_iso(),
        "source_quality": quality,
        "page_mode": page_mode,
        "sources": sources,
        "sections": sections,
        "paragraphs": paragraphs,
        "objects": objects,
        "questions": questions,
        "contract": C.contract_fields(case),
        "warnings": warnings,
        "stats": stats,
    }
    return index, case


def format_index_summary(index):
    stats = index["stats"]
    lines = []
    lines.append("case_id: %s" % (index.get("case_id") or "(none)"))
    lines.append("sources: %d | sections: %d | paragraphs: %d | chars: %d | pages: %d" % (
        stats["sources"], stats["sections"], stats["paragraphs"], stats["chars"], stats["pages"]))
    lines.append("section_quality: %s | page_mode: %s | parsed objects: %d | questions: %d" % (
        index["source_quality"], index["page_mode"], stats["objects"], stats["questions"]))
    for source in index["sources"]:
        lines.append("  - %s [%s] %s (%s chars%s)" % (
            os.path.basename(source["path"]), source["kind"], source["status"],
            source.get("chars", 0), ", %s pages" % source["pages"] if source.get("pages") else ""))
    if index["warnings"]:
        lines.append("warnings:")
        for warning in index["warnings"]:
            lines.append("  ! %s" % warning)
    return "\n".join(lines)
