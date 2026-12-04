"""Build a locatable text corpus from the case materials.

Every block keeps file, page, section and paragraph number so that each
terminology entry can point back to a concrete place in the source.
"""
from __future__ import annotations

import os
import re

from common import clamp_quote, iter_files, load_json, norm_match, norm_space, read_text, relative

PAGE_PATTERNS = [
    re.compile(r"\[\[\s*page\s*[:：]\s*(\d+)\s*\]\]", re.I),
    re.compile(r"\[\[\s*p\.?\s*(\d+)\s*\]\]", re.I),
    re.compile(r"^\s*第\s*(\d+)\s*页\s*$"),
    re.compile(r"^\s*[—\-]+\s*(?:page|p\.)\s*(\d+)\s*[—\-]+", re.I),
]
HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*$")
NUMBERED_HEADING_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)[.、]?\s+([^\s].{0,60})$")
CARD_KEYS = ("quote", "excerpt", "text", "原文", "引文", "摘录")


def _frontmatter(text):
    meta = {}
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            body = text[3:end].strip("\n")
            for line in body.splitlines():
                if ":" in line:
                    key, value = line.split(":", 1)
                    meta[key.strip().lower()] = value.strip().strip('"').strip("'")
            text = text[end + 4 :]
    return meta, text


def _source_map(case):
    mapping = {}
    entries = case.get("sources") or []
    if isinstance(entries, dict):
        entries = [
            dict(value, source_id=value.get("source_id") or key) if isinstance(value, dict) else {"source_id": key, "title": str(value)}
            for key, value in entries.items()
        ]
    for index, item in enumerate(entries):
        if not isinstance(item, dict):
            continue
        sid = str(item.get("source_id") or item.get("id") or item.get("key") or f"S{index + 1:02d}")
        mapping[sid.lower()] = item
    return mapping


def _title_for(source_id, meta, path, source_map):
    entry = source_map.get(str(source_id).lower(), {})
    title = entry.get("title") or meta.get("title") or ""
    if not title:
        title = os.path.splitext(os.path.basename(path))[0]
    year = entry.get("year") or meta.get("year") or ""
    return norm_space(str(title)), str(year)


def _add_block(blocks, *, path, root, text, page, section, para, source_id, title, year, kind="text"):
    text = norm_space(text)
    if len(text) < 8:
        return
    blocks.append(
        {
            "block_id": f"B{len(blocks) + 1:04d}",
            "file": relative(path, root),
            "abs_path": path,
            "page": page,
            "section": section,
            "para": para,
            "text": text,
            "norm": norm_match(text),
            "source_id": source_id,
            "title": title,
            "year": year,
            "kind": kind,
        }
    )


def _split_text(blocks, path, root, text, source_id, title, year, source_map):
    meta, text = _frontmatter(text)
    if meta:
        source_id = meta.get("source_id") or source_id
        title, year = _title_for(source_id, meta, path, source_map)
    page = ""
    section = ""
    para = 1
    buffer = []
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        matched_page = None
        for pattern in PAGE_PATTERNS:
            hit = pattern.search(stripped)
            if hit:
                matched_page = hit.group(1)
                break
        if matched_page:
            if buffer:
                _flush(blocks, path, root, buffer, page, section, para, source_id, title, year)
                buffer = []
                para += 1
            page = matched_page
            continue
        heading = HEADING_RE.match(line)
        if heading:
            if buffer:
                _flush(blocks, path, root, buffer, page, section, para, source_id, title, year)
                buffer = []
                para += 1
            section = norm_space(heading.group(2))
            continue
        numbered = NUMBERED_HEADING_RE.match(line)
        if numbered and len(stripped) <= 60 and not re.search(r"[。；;]$", stripped):
            if buffer:
                _flush(blocks, path, root, buffer, page, section, para, source_id, title, year)
                buffer = []
                para += 1
            section = norm_space(stripped)
            continue
        if not stripped:
            if buffer:
                _flush(blocks, path, root, buffer, page, section, para, source_id, title, year)
                buffer = []
                para += 1
            continue
        buffer.append(stripped)
    if buffer:
        _flush(blocks, path, root, buffer, page, section, para, source_id, title, year)


def _flush(blocks, path, root, buffer, page, section, para, source_id, title, year):
    text = " ".join(buffer)
    text = norm_space(text)
    if not text:
        return
    if len(text) <= 700:
        _add_block(blocks, path=path, root=root, text=text, page=page, section=section, para=para,
                   source_id=source_id, title=title, year=year)
        return
    # Split long paragraphs at sentence boundaries, keeping the same locator.
    chunk = ""
    for piece in re.split(r"(?<=[。！？!?；;])", text):
        if not piece:
            continue
        if len(chunk) + len(piece) > 600 and chunk:
            _add_block(blocks, path=path, root=root, text=chunk, page=page, section=section, para=para,
                       source_id=source_id, title=title, year=year)
            chunk = piece
        else:
            chunk += piece
    if chunk:
        _add_block(blocks, path=path, root=root, text=chunk, page=page, section=section, para=para,
                   source_id=source_id, title=title, year=year)


def build_corpus(input_dir, case):
    source_map = _source_map(case)
    blocks = []
    skip_names = {
        "input.json", "case.json", "sources.json", "source-index.json", "existing-library.json", "existing_library.json",
        "library.json", "existing-evidence.json", "existing_evidence.json", "evidence.json",
        "change-requests.json", "change_requests.json", "requests.json", "provenance.json", "prov.json",
        "brief.json", "task-brief.json", "run-log.json", "result.json", "terms.json", "pending.json",
        "readme.md", "licenses.md", "license.md", "changelog.md", "manifest.md",
        "task.json", "challenge.json", "arm.json",
    }
    for path in iter_files(input_dir):
        name = os.path.basename(path).lower()
        if name in skip_names:
            continue
        ext = os.path.splitext(name)[1]
        source_id = os.path.splitext(name)[0]
        prefixed = re.match(r"^([A-Za-z]{1,4}\d{1,4})(?:[-_ .]|$)", source_id)
        if prefixed:
            source_id = prefixed.group(1)
        title, year = _title_for(source_id, {}, path, source_map)
        if ext == ".json":
            data = load_json(path, None)
            if data is None:
                continue
            items = None
            if isinstance(data, dict):
                for key in ("cards", "items", "quotes", "records", "excerpts"):
                    if isinstance(data.get(key), list):
                        items = data[key]
                        break
            if items is None:
                items = data
            if isinstance(items, dict):
                items = [items]
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                quote = ""
                for key in CARD_KEYS:
                    if item.get(key):
                        quote = str(item[key])
                        break
                if not quote:
                    continue
                sid = str(item.get("source_id") or item.get("source") or source_id)
                card_title, card_year = _title_for(sid, item, path, source_map)
                page = item.get("page") or item.get("页码") or ""
                section = norm_space(str(item.get("section") or item.get("章节") or ""))
                _add_block(blocks, path=path, root=input_dir, text=quote, page=page, section=section,
                           para=len(blocks) + 1, source_id=sid, title=card_title, year=card_year, kind="card")
            continue
        text = read_text(path)
        if not text.strip():
            continue
        _split_text(blocks, path, input_dir, text, source_id, title, year, source_map)
    # Inline materials carried inside input.json
    for index, item in enumerate(case.get("inline_materials") or []):
        if isinstance(item, dict):
            quote = ""
            for key in CARD_KEYS:
                if item.get(key):
                    quote = str(item[key])
                    break
            if quote:
                sid = str(item.get("source_id") or f"INLINE{index + 1}")
                _add_block(blocks, path=case.get("case_path") or input_dir, root=input_dir, text=quote,
                           page=item.get("page", ""), section=str(item.get("section", "")),
                           para=index + 1, source_id=sid, title=str(item.get("title", "inline material")),
                           year=str(item.get("year", "")), kind="inline")
    return blocks


def locator(block):
    parts = []
    if block.get("page"):
        parts.append(f"p.{block['page']}")
    if block.get("section"):
        parts.append(f"§{block['section']}")
    parts.append(f"¶{block.get('para', 1)}")
    return " ".join(parts)


def source_label(block, position=""):
    title = block.get("title") or block.get("file") or "unknown source"
    year = block.get("year") or ""
    head = f"{title}（{year}）" if year else title
    return f"{head} · {position or locator(block)}"


def quote_at(block, start, end, max_len=180):
    return clamp_quote(block["text"], start, end, max_len=max_len)


def find_quote(blocks, quote):
    target = norm_match(quote).rstrip("…")
    if not target:
        return None
    for block in blocks:
        if target in block["norm"]:
            return block
    # Abbreviated quotes joined by ellipses are accepted only when every
    # segment appears verbatim and in the original order.
    parts = [norm_match(part) for part in re.split(r"…+|\.{3,}", quote)]
    parts = [part for part in parts if len(part) >= 4]
    if len(parts) < 2:
        return None
    for block in blocks:
        cursor = 0
        matched = True
        for part in parts:
            index = block["norm"].find(part, cursor)
            if index < 0:
                matched = False
                break
            cursor = index + len(part)
        if matched:
            return block
    return None


def quote_verified(blocks, quote):
    return find_quote(blocks, quote) is not None
