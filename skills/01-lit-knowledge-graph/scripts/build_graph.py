#!/usr/bin/env python3
"""Deterministic scaffolding for the literature knowledge graph.

Sub-commands
  index  build a paragraph index from the case materials (JSON, TXT, MD)
  seed   list rule-based entity candidates for human/agent review
  align  list cross-paper label pairs that may or may not be merged
  pack   validate a graph draft and emit the final result.json

The script never invents entities or relations.  It only indexes material,
proposes candidates, and verifies evidence binding.
"""
from __future__ import annotations

import argparse
import datetime
import html
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

TEXT_KEYS = ("text", "content", "body", "paragraph_text", "full_text",
             "paragraph", "sentence", "caption", "abstract")
ID_KEYS = ("paragraph_id", "paragraphId", "paragraphID", "pid", "para_id",
           "paraId", "id", "block_id", "blockId")
SECTION_KEYS = ("section", "section_title", "sectionTitle", "heading", "chapter")
SOURCE_KEYS = ("source_id", "sourceId", "source", "paper", "paper_id", "doc_id")
PARA_HINTS = ("paragraph", "paragraphs", "body", "section", "sections", "caption",
              "abstract", "content", "text")
META_KEYS = ("doi", "title", "authors", "author", "license", "licence",
             "journal", "year", "venue", "url")


def load_any(path):
    if path.lower().endswith(".json"):
        return common.load_json(path)
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read()


def order_blocks(raw, page_width):
    """Order PDF text blocks, reading two-column pages column by column.

    A naive ``(y, x)`` sort interleaves the left and right columns line by
    line.  Full-width blocks (title, wide table, section banner) split the
    page into horizontal bands; inside a band the left column is read before
    the right column.  Pages that do not look like two columns keep plain
    top-to-bottom order.
    """
    entries = []
    for item in raw or []:
        if len(item) < 5:
            continue
        text = common.clean_text(item[4] if len(item) > 4 else "")
        if not text:
            continue
        try:
            x0, y0, x1, y1 = (float(v) for v in item[:4])
        except (TypeError, ValueError):
            continue
        entries.append({"text": text, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                        "cy": (y0 + y1) / 2.0})
    key = lambda e: (e["y0"], e["x0"])
    if len(entries) < 4 or page_width <= 0:
        return [e["text"] for e in sorted(entries, key=key)]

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
    if len(left) < 2 or len(right) < 2:
        return [e["text"] for e in sorted(entries, key=key)]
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
    """Return ([page_blocks], engine), where page_blocks is a list of block lists.

    Blocks are used instead of the whole page string so multi-paragraph PDFs do
    not collapse into one giant paragraph.  PyMuPDF first, then pdfplumber,
    then poppler's `pdftotext -layout`; no silent empty fallback.
    """
    try:
        import pymupdf as fitz
    except Exception:
        try:
            import fitz
        except Exception:
            fitz = None
    if fitz is not None:
        try:
            doc = fitz.open(path)
            pages = []
            for page in doc:
                raw = page.get_text("blocks") or []
                pages.append(order_blocks(raw, page.rect.width))
            if pages:
                return pages, "pymupdf"
        except Exception:
            pass
    try:
        import pdfplumber

        with pdfplumber.open(path) as doc:
            pages = []
            for page in doc.pages:
                text = page.extract_text() or ""
                pages.append([common.clean_text(b) for b in re.split(r"\n\s*\n", text)
                              if common.clean_text(b)])
        if pages:
            return pages, "pdfplumber"
    except Exception:
        pass
    if shutil.which("pdftotext"):
        proc = subprocess.run(["pdftotext", "-layout", path, "-"],
                              capture_output=True, text=True)
        if proc.returncode == 0:
            pages = []
            for page in proc.stdout.split("\f"):
                blocks = [common.clean_text(b) for b in re.split(r"\n\s*\n", page)
                          if common.clean_text(b)]
                if blocks:
                    pages.append(blocks)
            if pages:
                return pages, "pdftotext"
    raise RuntimeError("no PDF text extractor available (tried pymupdf, pdfplumber, pdftotext)")


def pdf_units(path):
    pages, engine = read_pdf(path)
    units = []
    for page_no, blocks in enumerate(pages, 1):
        for block in blocks:
            if block:
                units.append({"text": block, "page": page_no})
    return units, engine, len(pages)


def strip_markup(text):
    text = re.sub(r"<[^>]+>", " ", text)
    return common.clean_text(html.unescape(text))


def text_units(text):
    """Split a long/XML text field into (paragraph_id, text) units.

    JATS-like <p id="...">...</p> is the highest-value case: official
    materials often ship a full-text XML string inside JSON.
    """
    pieces = []
    for match in re.finditer(r"<p\b([^>]*)>(.*?)</p>", text, re.I | re.S):
        attrs, body = match.group(1), match.group(2)
        pid = None
        id_match = re.search(r"""id\s*=\s*["']([^"']+)["']""", attrs, re.I)
        if id_match:
            pid = id_match.group(1).strip()
        cleaned = strip_markup(body)
        if cleaned:
            pieces.append((pid, cleaned))
    if pieces:
        return pieces

    blocks = [b for b in re.split(r"\n\s*\n", text) if b.strip()]
    if len(blocks) > 1:
        return [(None, strip_markup(b)) for b in blocks if strip_markup(b)]

    # one giant block: pack sentences into <=1200-char units
    sentences = re.split(r"(?<=[.!?。！？])\s+", strip_markup(text))
    units, current = [], ""
    for sentence in sentences:
        if current and len(current) + len(sentence) + 1 > 1200:
            units.append((None, current.strip()))
            current = sentence
        else:
            current = (current + " " + sentence).strip()
    if current:
        units.append((None, current.strip()))
    return units


PID_KEY_RE = re.compile(
    r"^(?!(?i:sha|md5|hash|checksum))[A-Za-z]{1,4}[-_.]?[A-Za-z]{0,3}\d{1,4}$")


def walk(node, path, source_hint, records, counter, id_hint=None):
    """Collect paragraph-like dictionaries. Tolerant to unknown schemas."""
    if isinstance(node, dict):
        local_source = source_hint
        for key in SOURCE_KEYS:
            value = node.get(key)
            if isinstance(value, str) and value.strip() and len(value) < 40:
                local_source = value.strip()
                break
        text_key = None
        for key in TEXT_KEYS:
            value = node.get(key)
            if isinstance(value, str) and value.strip():
                text_key = key
                break
        pid = id_hint
        for key in ID_KEYS:
            value = node.get(key)
            if isinstance(value, (str, int)) and str(value).strip():
                pid = str(value).strip()
                break
        section = None
        for key in SECTION_KEYS:
            value = node.get(key)
            if isinstance(value, str) and value.strip():
                section = value.strip()
                break

        if text_key:
            text = node[text_key]
            hinted = any(h in path.lower() for h in PARA_HINTS)
            long_or_xml = ("<p" in text.lower()) or (len(text) > 1500 and not pid)
            if long_or_xml:
                for part_id, part_text in text_units(text):
                    counter[0] += 1
                    records.append({
                        "source_id": local_source,
                        "paragraph_id": part_id or pid,
                        "order": counter[0],
                        "section": section,
                        "text": part_text,
                        "json_path": path + "/" + text_key,
                        "synthetic_id": (part_id or pid) is None,
                    })
            elif text_key in ("abstract",) or len(text) <= 4000 or pid:
                if hinted or pid or len(text) <= 1500:
                    counter[0] += 1
                    records.append({
                        "source_id": local_source,
                        "paragraph_id": pid,
                        "order": counter[0],
                        "section": section,
                        "text": common.clean_text(text),
                        "json_path": path,
                        "synthetic_id": pid is None,
                    })
        if not text_key:
            for key, value in node.items():
                if (isinstance(value, str) and PID_KEY_RE.match(str(key))
                        and len(value.strip()) >= 40):
                    counter[0] += 1
                    records.append({
                        "source_id": local_source,
                        "paragraph_id": str(key),
                        "order": counter[0],
                        "section": section,
                        "text": common.clean_text(value),
                        "json_path": path + "/" + str(key),
                        "synthetic_id": False,
                    })
        for key, value in node.items():
            if isinstance(value, (dict, list)):
                child_hint = str(key) if PID_KEY_RE.match(str(key)) else None
                walk(value, path + "/" + str(key), local_source, records,
                     counter, id_hint=child_hint)
    elif isinstance(node, list):
        for i, item in enumerate(node):
            walk(item, path + "[%d]" % i, source_hint, records, counter)


def infer_source(path):
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    for token in ("secondary", "primary"):
        if token in stem:
            return token
    stem = re.sub(r"[-_ ]?material$", "", stem)
    stem = re.sub(r"[^a-z0-9]+", "-", stem).strip("-")
    return stem or "source"


def case_files(case_path, input_dir):
    """Return explicit material/input files declared by the case or found nearby."""
    found = []
    if os.path.exists(case_path):
        case = load_any(case_path)
        stack = [case]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, str):
                low = item.lower()
                if low.endswith((".json", ".md", ".txt", ".pdf")):
                    candidate = item if os.path.isabs(item) else os.path.join(
                        os.path.dirname(os.path.abspath(case_path)), item)
                    if os.path.exists(candidate):
                        found.append(candidate)
                    elif input_dir and os.path.exists(os.path.join(input_dir, item)):
                        found.append(os.path.join(input_dir, item))
    folders = []
    if input_dir:
        folders.append(input_dir)
    folders.append(os.path.dirname(os.path.abspath(case_path)))
    for folder in folders:
        if not folder or not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            low = name.lower()
            if not low.endswith((".json", ".md", ".txt", ".pdf")):
                continue
            if low in ("case.json", "task.md", "rubric.md"):
                continue
            if "material" in low or "manifest" in low or "corpus" in low:
                found.append(os.path.join(folder, name))
    unique = []
    seen = set()
    for path in found:
        key = os.path.abspath(path)
        if key not in seen:
            seen.add(key)
            unique.append(key)
    return unique


def meta_of(obj, depth=2):
    meta = {}

    def scan(node, level):
        if level > depth or not isinstance(node, dict):
            return
        for key, value in node.items():
            low = key.lower()
            if low in META_KEYS and low not in meta:
                if isinstance(value, (str, int, float)):
                    meta[low] = str(value)[:300]
                elif isinstance(value, list):
                    parts = []
                    for item in value[:8]:
                        if isinstance(item, str):
                            parts.append(item)
                        elif isinstance(item, dict):
                            parts.append(str(item.get("name") or item.get("family") or "")[:120])
                    meta[low] = "; ".join(p for p in parts if p)[:400]
        for value in node.values():
            if isinstance(value, dict):
                scan(value, level + 1)

    scan(obj, 0)
    return meta


def cmd_index(args):
    files = case_files(args.case, args.input_dir)
    if args.material:
        files = [os.path.abspath(p) for p in args.material]
    if not files:
        files = []
        common.dump_json({
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "sources": [],
            "paragraphs": [],
            "warnings": ["no material file found; pass --material or --input-dir"],
            "detected": {},
        }, args.out)
        print("index: 0 paragraph (no material file)")
        return 0

    records = []
    counter = [0]
    sources = []
    warnings = []
    detected_keys = set()

    for path in files:
        base = infer_source(path)
        if path.lower().endswith(".pdf"):
            units, engine, page_count = pdf_units(path)
            count = 0
            for unit in units:
                counter[0] += 1
                count += 1
                records.append({
                    "source_id": base,
                    "paragraph_id": "%s-p%03d" % (base, count),
                    "order": counter[0],
                    "section": None,
                    "text": unit["text"],
                    "page": unit["page"],
                    "pages": [unit["page"]],
                    "json_path": path,
                    "synthetic_id": True,
                })
            if count == 0:
                warnings.append("no text block found in PDF %s (text layer may be missing)" % os.path.basename(path))
            sources.append({"source_id": base, "file": os.path.basename(path),
                            "paragraph_count": count,
                            "meta": {"pdf_engine": engine, "pages": page_count}})
            continue
        payload = load_any(path)
        if isinstance(payload, str):
            counter[0] += 1
            records.append({
                "source_id": base,
                "paragraph_id": "text-%04d" % counter[0],
                "order": counter[0],
                "section": None,
                "text": common.clean_text(payload),
                "json_path": path,
                "synthetic_id": True,
            })
            sources.append({"source_id": base, "file": os.path.basename(path),
                            "paragraph_count": 1, "meta": {}})
            continue
        before = len(records)
        walk(payload, "$", base, records, counter)
        count = len(records) - before
        if count == 0 and not any(t in os.path.basename(path).lower()
                                 for t in ("manifest", "corpus")):
            warnings.append("no paragraph found in %s" % os.path.basename(path))
        sources.append({
            "source_id": base,
            "file": os.path.basename(path),
            "paragraph_count": count,
            "meta": meta_of(payload),
        })
        detected_keys.update(_keys(payload))

    # Drop exact duplicates (material.json often re-indexes the same paragraphs).
    deduped = []
    text_seen = {}
    for record in records:
        key = (record["source_id"], str(record.get("paragraph_id")))
        text = common.norm_space(record.get("text", ""))
        if key in text_seen and text_seen[key] == text:
            continue
        text_seen[key] = text
        deduped.append(record)
    records = deduped

    priority = {"primary": 0, "secondary": 1}
    records.sort(key=lambda r: (priority.get(r["source_id"], 2), r["order"]))
    for i, record in enumerate(records, 1):
        record["order"] = i

    counted = {}
    for record in records:
        counted[record["source_id"]] = counted.get(record["source_id"], 0) + 1
    known = {s["source_id"]: s for s in sources}
    rebuilt = []
    for sid in sorted(counted, key=lambda x: (priority.get(x, 2), x)):
        info = known.get(sid)
        if info is None:
            info = {"source_id": sid, "file": "unknown",
                    "paragraph_count": 0, "meta": {}}
        info = dict(info)
        info["paragraph_count"] = counted[sid]
        rebuilt.append(info)
    sources = rebuilt

    seen = {}
    renamed = []
    for record in records:
        if not record.get("paragraph_id"):
            record["paragraph_id"] = "%s-p%03d" % (record["source_id"], record["order"])
        key = (record["source_id"], str(record["paragraph_id"]))
        if key in seen:
            seen[key] += 1
            old = record["paragraph_id"]
            record["paragraph_id"] = "%s#%d" % (old, seen[key])
            record["duplicate_of"] = str(old)
            renamed.append("%s/%s -> %s" % (key[0], old, record["paragraph_id"]))
        else:
            seen[key] = 1
    if renamed:
        warnings.append("duplicate paragraph ids disambiguated: " + ", ".join(renamed[:8]))

    merged_sources = {}
    for item in sources:
        merged_sources.setdefault(item["source_id"], []).append(item)
    for source_id, items in merged_sources.items():
        if len(items) > 1:
            warnings.append("source_id %r appears in %d files: %s" % (
                source_id, len(items), ", ".join(i["file"] for i in items)))

    index = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "case": os.path.abspath(args.case) if args.case else None,
        "sources": sources,
        "paragraphs": records,
        "warnings": warnings,
        "detected": {
            "text_keys": sorted(detected_keys & set(TEXT_KEYS)),
            "other_keys_sample": sorted(detected_keys - set(TEXT_KEYS))[:40],
        },
        "contract_fields": contract_fields(args.case),
    }
    base_dirs = [d for d in (args.input_dir, os.path.dirname(os.path.abspath(args.case)) if args.case else "") if d]

    def _rel(path):
        """索引里只写相对路径：提交包不能带本机绝对路径。"""
        if not path:
            return path
        full = os.path.abspath(path)
        for base in base_dirs:
            base_abs = os.path.abspath(base)
            try:
                common_path = os.path.commonpath([base_abs, full])
            except ValueError:
                common_path = ""
            if common_path == base_abs:
                return os.path.relpath(full, base_abs).replace("\\", "/")
        return os.path.basename(full)

    index["case"] = _rel(index.get("case"))
    for source in index.get("sources", []):
        source["file"] = _rel(source.get("file"))
    common.dump_json(index, args.out)
    print("index: %d paragraphs from %d source(s); %d warning(s)" % (
        len(records), len(sources), len(warnings)))
    for warning in warnings:
        print("  warning:", warning)
    return 0


def contract_required(case_path):
    """契约字段：result_json.required_fields 优先，其次平铺 required_fields / 键名。"""
    if not case_path or not os.path.exists(case_path):
        return []
    try:
        case = common.load_json(case_path)
    except Exception:
        return []
    if not isinstance(case, dict):
        return []
    contract = case.get("output_contract")
    if isinstance(contract, dict):
        rj = contract.get("result_json") or {}
        if isinstance(rj, dict) and rj.get("required_fields"):
            return [str(x) for x in rj["required_fields"] if x]
        if contract.get("required_fields"):
            return [str(x) for x in contract["required_fields"] if x]
        return [str(x) for x in contract.keys()
                if x not in ("result_json", "required_files", "required_fields")]
    if isinstance(contract, list):
        return [str(x) for x in contract]
    return []


def apply_contract(result, case_path):
    """把契约要求但本文没预置的字段补齐，不留 null；映射记录写进 field_status。"""
    required = contract_required(case_path)
    alias = {
        "graph": "graph", "knowledge_graph": "graph", "nodes": "graph", "entities": "graph",
        "edges": "graph", "relations": "graph", "triples": "graph",
        "queries": "queries", "query": "queries", "search_queries": "queries",
        "merges": "merges", "merge_decisions": "merges",
        "coverage": "coverage", "stats": "coverage", "statistics": "coverage",
        "evidence": "evidence", "sources": "evidence",
        "uncertainty": "uncertainties", "uncertainties": "uncertainties",
        "checks": "checks", "qa": "checks",
    }
    rows = []
    for key in required:
        if key in result and result[key] is not None:
            rows.append({"field": key, "source": "builtin"})
            continue
        target = alias.get(key)
        if target and result.get(target) is not None:
            result[key] = result[target]
            rows.append({"field": key, "mapped_to": target, "source": "alias"})
        else:
            result[key] = result.get("result") or {"graph": result.get("graph"),
                                                   "queries": result.get("queries")}
            rows.append({"field": key, "mapped_to": "result", "source": "alias",
                         "note": "契约字段名未预置，已映射到 result 汇总块"})
    result["output_contract"] = {"required_fields": required}
    result["field_status"] = rows
    return result


def _keys(obj, depth=3, acc=None):
    if acc is None:
        acc = set()
    if depth < 0:
        return acc
    if isinstance(obj, dict):
        for key, value in obj.items():
            acc.add(str(key))
            if isinstance(value, (dict, list)):
                _keys(value, depth - 1, acc)
    elif isinstance(obj, list):
        for item in obj[:20]:
            _keys(item, depth - 1, acc)
    return acc


def contract_fields(case_path):
    """索引阶段记录的契约字段名（与 pack 阶段的补齐口径保持一致）。"""
    return contract_required(case_path)


METRICS = ("accuracy", "precision", "recall", "f1", "f1-score", "auc", "auroc",
           "rmse", "mae", "mse", "r2", "r²", "bleu", "rouge", "perplexity",
           "latency", "throughput", "loss", "error rate", "p-value", "ci",
           "sensitivity", "specificity", "dice", "iou", "map", "ndcg", "wer", "cer")
METHOD_CUES = ("use", "uses", "used", "using", "employ", "employs", "employing",
               "apply", "applies", "applied", "adopt", "adopts", "adopted",
               "develop", "develops", "developed", "propose", "proposes",
               "proposed", "introduce", "introduces", "introduced", "train",
               "trained", "fine-tune", "fine-tuned", "evaluate", "evaluated",
               "compare", "compared", "measure", "measured", "estimate", "estimated")
LIMITATION_CUES = ("limitation", "limitations", "limited", "caveat", "future work",
                   "not reported", "remains unclear", "further study")
CONFLICT_CUES = ("in contrast", "contrary", "whereas", "unlike", "disagree",
                 "conflict", "contradict", "however", "nevertheless")
DATASET_RE = re.compile(
    r"(?:on|in|using|with|from)\s+(?:the\s+)?([A-Z][A-Za-z0-9\-]*(?:\s+[A-Z][A-Za-z0-9\-]*){0,5})\s+"
    r"(?:dataset|datasets|corpus|benchmark|database)")
ABBR_RE = re.compile(
    r"(?<![A-Za-z])([A-Za-z][A-Za-z0-9\-]*(?:\s+[A-Za-z][A-Za-z0-9\-]*){0,7})\s*"
    r"\(([A-Z][A-Z0-9\-]{1,9})\)")
PHRASE_STOP = {"was", "were", "is", "are", "be", "been", "being", "by", "of", "the",
               "a", "an", "and", "or", "with", "in", "on", "at", "for", "to", "from",
               "using", "used", "measured", "probed", "determined", "obtained",
               "recorded", "carried", "performed", "characterised", "characterized",
               "analysed", "analyzed", "tested", "evaluated", "identified", "assigned"}


def trim_full_form(text):
    """Keep the trailing noun phrase of 'X was measured by Y (ABBR)'."""
    words = text.split()
    cut = 0
    for i, word in enumerate(words[:-1]):
        if word.lower().strip(",;:") in PHRASE_STOP:
            cut = i + 1
    return " ".join(words[cut:]).strip(" ,;:")
NUM_RE = re.compile(
    r"\d+(?:\.\d+)?(?:\s*[×x]\s*10\s*\^?\s*[-+]?\d+)?\s*"
    r"(?:%|‰|mg|g|kg|μg|ng|mL|L|mol|mmol|mM|μM|nM|°C|K|h|min|s|ms|nm|μm|mm|cm|m|km|"
    r"Hz|kHz|MHz|GHz|V|mV|mA|W|kW|Pa|kPa|MPa|Da|kDa|bp|kb|Mb|GB|TB)")


def sentences(text):
    parts = re.split(r"(?<=[.!?。！？])\s+", text)
    return [p for p in parts if p.strip()]


def cmd_seed(args):
    index = common.load_json(args.index)
    items = []
    for para in index.get("paragraphs", []):
        text = para.get("text", "")
        source = para.get("source_id", "")
        pid = para.get("paragraph_id", "")
        for match in ABBR_RE.finditer(text):
            full, abbr = match.group(1).strip(), match.group(2).strip()
            if len(full.split()) <= 8:
                items.append({"kind": "abbreviation", "label": "%s (%s)" % (full, abbr),
                              "abbr": abbr, "source_id": source, "paragraph_id": pid,
                              "quote": common.short_quote(match.group(0))[0]})
        low = text.lower()
        for metric in METRICS:
            for match in re.finditer(r"\b" + re.escape(metric) + r"\b", low):
                start = max(0, match.start() - 50)
                items.append({"kind": "metric", "label": metric,
                              "source_id": source, "paragraph_id": pid,
                              "quote": common.short_quote(text[start:match.end() + 50])[0]})
                break
        for match in DATASET_RE.finditer(text):
            items.append({"kind": "dataset_candidate", "label": match.group(1).strip(),
                          "source_id": source, "paragraph_id": pid,
                          "quote": common.short_quote(match.group(0))[0]})
        for sent in sentences(text):
            slow = sent.lower()
            if any(re.search(r"\b" + cue + r"\b", slow) for cue in METHOD_CUES):
                items.append({"kind": "method_sentence", "label": sent[:120],
                              "source_id": source, "paragraph_id": pid,
                              "quote": common.short_quote(sent)[0]})
        for match in NUM_RE.finditer(text):
            start = max(0, match.start() - 40)
            items.append({"kind": "quantity", "label": match.group(0).strip(),
                          "source_id": source, "paragraph_id": pid,
                          "quote": common.short_quote(text[start:match.end() + 20])[0]})
        for cue in LIMITATION_CUES:
            if cue in low:
                items.append({"kind": "limitation_cue", "label": cue,
                              "source_id": source, "paragraph_id": pid,
                              "quote": common.short_quote(text)[0]})
                break
        for cue in CONFLICT_CUES:
            if cue in low:
                items.append({"kind": "conflict_cue", "label": cue,
                              "source_id": source, "paragraph_id": pid,
                              "quote": common.short_quote(text)[0]})
                break

    dedup = {}
    for item in items:
        key = (item["kind"], common.norm_key(item["label"]),
               item["source_id"], item["paragraph_id"])
        dedup.setdefault(key, item)
    items = list(dedup.values())
    counts = {}
    for item in items:
        counts[item["kind"]] = counts.get(item["kind"], 0) + 1
    payload = {
        "note": "candidates only: every item must be confirmed against the paragraph before it becomes a node or edge",
        "counts": counts,
        "items": items,
    }
    common.dump_json(payload, args.out)
    print("seed: %d candidates %s" % (len(items), counts))
    return 0


def abbreviation_pairs(index):
    """Cross-paper abbreviation candidates: same acronym, different or same expansion.

    Same acronym + different expansion is the classic homonym trap and must stay
    separate; same acronym + same expansion is a merge candidate that still needs
    a definition/condition check.
    """
    seen = {}
    for para in index.get("paragraphs", []):
        text = para.get("text", "")
        for match in ABBR_RE.finditer(text):
            full = trim_full_form(" ".join(match.group(1).split()))
            abbr = match.group(2).strip()
            if not full or len(full.split()) > 8 or len(full) < 4:
                continue
            key = abbr.upper()
            bucket = seen.setdefault(key, {})
            bucket.setdefault(common.norm_key(full), {
                "full_form": full,
                "sources": [],
                "anchors": [],
            })
            entry = bucket[common.norm_key(full)]
            if para.get("source_id") not in entry["sources"]:
                entry["sources"].append(para.get("source_id"))
            entry["anchors"].append({
                "source_id": para.get("source_id"),
                "paragraph_id": para.get("paragraph_id"),
                "quote": common.short_quote(match.group(0))[0],
            })

    pairs = []
    for abbr, expansions in sorted(seen.items()):
        all_sources = set()
        for entry in expansions.values():
            all_sources.update(entry["sources"])
        if len(all_sources) < 2:
            continue
        if len(expansions) > 1:
            pairs.append({
                "reason": "shared_abbreviation_different_expansion",
                "abbreviation": abbr,
                "expansions": [{"full_form": e["full_form"], "sources": e["sources"],
                                "anchors": e["anchors"][:2]} for e in expansions.values()],
                "default_decision": "keep_separate",
                "decision_hint": "same acronym, different expansion: do not merge without proof they denote one object",
            })
        else:
            entry = list(expansions.values())[0]
            pairs.append({
                "reason": "shared_abbreviation_same_expansion",
                "abbreviation": abbr,
                "expansions": [{"full_form": entry["full_form"], "sources": entry["sources"],
                                "anchors": entry["anchors"][:4]}],
                "default_decision": "keep_separate",
                "decision_hint": "same acronym and expansion: merge only if sample, dataset and condition also agree",
            })
    return pairs


def cmd_align(args):
    index = common.load_json(args.index)
    graph = common.load_json(args.graph)
    if "graph" in graph:
        graph = graph["graph"]
    nodes = [n for n in graph.get("nodes", []) if isinstance(n, dict)]
    groups = {}
    for node in nodes:
        groups.setdefault(common.norm_key(node.get("label", "")), []).append(node)
    pairs = []
    for key, group in groups.items():
        sources = {n.get("source_id") for n in group}
        if len(sources) > 1:
            pairs.append({
                "normalized_label": key,
                "nodes": [{"id": n.get("id"), "label": n.get("label"),
                           "type": n.get("type"), "source_id": n.get("source_id"),
                           "paragraph_id": n.get("paragraph_id")} for n in group],
                "default_decision": "keep_separate",
                "decision_hint": "merge only if definition, material, dataset and condition all agree",
            })
    payload = {
        "cross_paper_label_pairs": pairs,
        "fuzzy_pairs": fuzzy_pairs(nodes, {p["normalized_label"] for p in pairs}),
        "abbreviation_pairs": abbreviation_pairs(index),
        "same_source_duplicates": [],
        "note": "label matches are candidates, not decisions; fuzzy and abbreviation pairs need extra scrutiny",
    }
    common.dump_json(payload, args.out)
    print("align: %d exact + %d fuzzy + %d abbreviation cross-paper candidate pair(s)" % (
        len(pairs), len(payload["fuzzy_pairs"]), len(payload["abbreviation_pairs"])))
    return 0


def fuzzy_pairs(nodes, exact_keys):
    """Find likely aliases across papers: containment, acronym, token overlap."""
    stop = {"the", "a", "an", "of", "for", "and", "or", "with", "in", "on",
            "to", "by", "from", "at", "as", "is", "are", "was", "were"}
    pairs = []
    for i, left in enumerate(nodes):
        for right in nodes[i + 1:]:
            if left.get("source_id") == right.get("source_id"):
                continue
            l_label = str(left.get("label") or "")
            r_label = str(right.get("label") or "")
            l_key = common.norm_key(l_label)
            r_key = common.norm_key(r_label)
            if not l_key or not r_key or l_key == r_key:
                continue
            if l_key in exact_keys or r_key in exact_keys:
                continue
            reason, score = None, 0.0
            if l_key in r_key or r_key in l_key:
                reason, score = "containment", min(len(l_key), len(r_key)) / max(len(l_key), len(r_key))
            else:
                l_tokens = {t for t in re.findall(r"[a-z0-9]+", l_key) if t not in stop}
                r_tokens = {t for t in re.findall(r"[a-z0-9]+", r_key) if t not in stop}
                if l_tokens and r_tokens:
                    score = len(l_tokens & r_tokens) / len(l_tokens | r_tokens)
                    if score >= 0.6:
                        reason = "token_overlap"
                    elif len(l_tokens) == 1 and len(next(iter(l_tokens))) <= 8:
                        abbr = next(iter(l_tokens))
                        initials = "".join(t[0] for t in sorted(r_tokens))
                        if abbr == initials:
                            reason, score = "acronym_matches_initials", 1.0
                    elif len(r_tokens) == 1 and len(next(iter(r_tokens))) <= 8:
                        abbr = next(iter(r_tokens))
                        initials = "".join(t[0] for t in sorted(l_tokens))
                        if abbr == initials:
                            reason, score = "acronym_matches_initials", 1.0
            if reason:
                pairs.append({
                    "reason": reason,
                    "similarity": round(score, 3),
                    "nodes": [{"id": n.get("id"), "label": n.get("label"),
                               "type": n.get("type"), "source_id": n.get("source_id"),
                               "paragraph_id": n.get("paragraph_id")} for n in (left, right)],
                    "default_decision": "keep_separate",
                    "decision_hint": "verify definition, material, dataset and condition before merging",
                })
    return pairs


def carry_over_ids(nodes, edges, base_path):
    """Reuse node/edge ids from an earlier result so incremental runs stay stable."""
    if not base_path or not os.path.exists(base_path):
        return 0
    base = common.load_json(base_path)
    if "graph" in base:
        base = base["graph"]
    old_nodes = [n for n in base.get("nodes", []) if isinstance(n, dict)]

    def key(node):
        return (str(node.get("type")), common.norm_key(node.get("label", "")),
                str(node.get("source_id")), str(node.get("paragraph_id")))

    old_by_key = {}
    for node in old_nodes:
        old_by_key.setdefault(key(node), node)
    remap = {}
    kept = 0
    for node in nodes:
        match = old_by_key.get(key(node))
        if match and match.get("id"):
            draft_id = node.get("id")
            if draft_id and draft_id != match["id"]:
                remap[str(draft_id)] = match["id"]
            node["id"] = match["id"]
            node["carried_over"] = True
            kept += 1
        else:
            node["carried_over"] = False
    if remap:
        for edge in edges:
            if str(edge.get("source")) in remap:
                edge["source"] = remap[str(edge.get("source"))]
            if str(edge.get("target")) in remap:
                edge["target"] = remap[str(edge.get("target"))]
    return kept


def cmd_pack(args):
    index = common.load_json(args.index) if args.index else None
    draft = common.load_json(args.draft)
    nodes = draft.get("graph", {}).get("nodes", []) if "graph" in draft else draft.get("nodes", [])
    edges = draft.get("graph", {}).get("edges", []) if "graph" in draft else draft.get("edges", [])
    queries = common.load_json(args.queries) if getattr(args, "queries", "") else draft.get("queries", [])
    if isinstance(queries, dict):
        queries = queries.get("queries", [])
    lookup = common.build_lookup(index) if index else None
    problems = []
    fixed = 0
    carried = carry_over_ids(nodes, edges, getattr(args, "base", ""))

    merges_in = draft.get("merges", [])
    if not isinstance(merges_in, list):
        problems.append("merges must be a list")
        merges_in = []
    for i, merge in enumerate(merges_in):
        if not isinstance(merge, dict):
            problems.append("merges[%d] must be an object" % i)
            continue
        decision = merge.get("decision")
        if decision not in common.DECISIONS:
            problems.append("merges[%d]: decision %r not in %s" %
                            (i, decision, "/".join(common.DECISIONS)))
        if not str(merge.get("basis", "")).strip():
            problems.append("merges[%d]: basis is empty" % i)
        if not str(merge.get("conflict", "")).strip():
            problems.append("merges[%d]: conflict is not classified" % i)

    used_node_ids = {n.get("id") for n in nodes if isinstance(n, dict) and n.get("id")}

    def fresh_id(prefix, used, width=4):
        n = 1
        while ("%s%0*d" % (prefix, width, n)) in used:
            n += 1
        return "%s%0*d" % (prefix, width, n)

    for i, node in enumerate(nodes):
        quote, truncated = common.short_quote(node.get("quote", ""))
        if truncated:
            node["quote"] = quote
            node["quote_truncated"] = True
            fixed += 1
        else:
            node.setdefault("quote_truncated", False)
        if not node.get("id"):
            node["id"] = fresh_id("n", used_node_ids)
            used_node_ids.add(node["id"])
        _check_record(node, lookup, problems, "node[%d]" % i, common.NODE_REQUIRED)

    seen_node_ids = set()
    for node in nodes:
        if node["id"] in seen_node_ids:
            problems.append("duplicate node id %r after id carry-over" % node["id"])
        seen_node_ids.add(node["id"])

    used_edge_ids = {e.get("id") for e in edges if isinstance(e, dict) and e.get("id")}
    for i, edge in enumerate(edges):
        quote, truncated = common.short_quote(edge.get("quote", ""))
        if truncated:
            edge["quote"] = quote
            edge["quote_truncated"] = True
            fixed += 1
        else:
            edge.setdefault("quote_truncated", False)
        if not edge.get("id"):
            edge["id"] = fresh_id("e", used_edge_ids)
            used_edge_ids.add(edge["id"])
        _check_record(edge, lookup, problems, "edge[%d]" % i, common.EDGE_REQUIRED)
        if edge.get("source") not in [n.get("id") for n in nodes]:
            problems.append("edge[%d]: source %r is not a node id" % (i, edge.get("source")))
        if edge.get("target") not in [n.get("id") for n in nodes]:
            problems.append("edge[%d]: target %r is not a node id" % (i, edge.get("target")))

    entity_counts = {}
    for node in nodes:
        entity_counts[node.get("type")] = entity_counts.get(node.get("type"), 0) + 1
    relation_counts = {}
    for edge in edges:
        relation_counts[edge.get("type")] = relation_counts.get(edge.get("type"), 0) + 1
    by_source = {}
    for node in nodes:
        bucket = by_source.setdefault(node.get("source_id"), {"nodes": 0, "edges": 0})
        bucket["nodes"] += 1
    for edge in edges:
        bucket = by_source.setdefault(edge.get("source_id"), {"nodes": 0, "edges": 0})
        bucket["edges"] += 1

    paragraph_coverage = None
    if index:
        anchored = {(n.get("source_id"), str(n.get("paragraph_id"))) for n in nodes}
        anchored |= {(e.get("source_id"), str(e.get("paragraph_id"))) for e in edges}
        paras = index.get("paragraphs", [])
        total = len(paras)
        covered = len({(p.get("source_id"), str(p.get("paragraph_id"))) for p in paras
                       if (p.get("source_id"), str(p.get("paragraph_id"))) in anchored})
        uncovered = []
        for para in paras:
            key = (para.get("source_id"), str(para.get("paragraph_id")))
            if key in anchored:
                continue
            first = common.short_quote(para.get("text", ""))[0]
            uncovered.append({
                "source_id": para.get("source_id"),
                "paragraph_id": para.get("paragraph_id"),
                "section": para.get("section"),
                "first_sentence": first,
            })
        paragraph_coverage = {"total": total, "covered": covered,
                              "uncovered": max(0, total - covered),
                              "uncovered_paragraphs": uncovered}

    result = {
        "case_id": draft.get("case_id") or _case_id(args.case),
        "status": draft.get("status", "success"),
        "status_reason": draft.get("status_reason", ""),
        "graph": {"nodes": nodes, "edges": edges},
        "result": {
            "graph": {"nodes": nodes, "edges": edges},
            "queries": queries,
            "merges": draft.get("merges", []),
            "coverage": {
                "entity_types": entity_counts,
                "relation_types": relation_counts,
                "by_source": by_source,
                "paragraphs": paragraph_coverage,
                "totals": {"nodes": len(nodes), "edges": len(edges)},
            },
        },
        "queries": queries,
        "merges": draft.get("merges", []),
        "coverage": {
            "entity_types": entity_counts,
            "relation_types": relation_counts,
            "by_source": by_source,
            "paragraphs": paragraph_coverage,
            "totals": {"nodes": len(nodes), "edges": len(edges)},
        },
        "uncertainties": draft.get("uncertainties", []),
        "checks": {
            "evidence_bound": not problems,
            "queries_executed": len(queries) >= 3,
            "quote_limit_80": True,
            "truncated_quotes": fixed,
        },
        "provenance": {
            "inputs": [args.index] if args.index else [],
            "scripts": ["scripts/build_graph.py", "scripts/query_graph.py", "scripts/selfcheck.py"],
            "parser": "build_graph.py index/seed/pack (JSON/Markdown stdlib; PDF via PyMuPDF/pdfplumber/pdftotext when available)",
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        },
        "evidence": [{"node_id": n["id"], "source_id": n["source_id"],
                      "paragraph_id": n["paragraph_id"], "quote": n["quote"]}
                     for n in nodes],
    }
    if getattr(args, "example", False) or common.is_under_examples(args.out):
        result["EXAMPLE"] = True
    apply_contract(result, args.case)
    if problems:
        for problem in problems:
            print("  problem:", problem)
        common.dump_json({"problems": problems, "draft": draft}, args.draft + ".problems.json")
        print("pack: %d problem(s); draft not packed" % len(problems))
        return 2
    common.dump_json(result, args.out)
    print("pack: %d nodes / %d edges / %d queries -> %s (truncated quotes: %d)" % (
        len(nodes), len(edges), len(result["queries"]), args.out, fixed))
    if len(result["queries"]) < 3:
        print("WARN queries < 3：selfcheck 会判「queries 至少 3 条」失败；"
              "先用 query_graph.py --save work/queries.json 记录查询，再带 --queries 重跑 pack")
    if draft.get("EXAMPLE") and not result.get("EXAMPLE"):
        print("NOTE 草稿带 EXAMPLE 标记，正式产物已按规范丢弃；确实要交示例请加 --example")
    return 0


def _check_record(record, lookup, problems, prefix, required):
    for field in required:
        if not record.get(field):
            problems.append("%s: missing %s" % (prefix, field))
            return
    if lookup is None:
        return
    key = (str(record.get("source_id")), str(record.get("paragraph_id")))
    texts = lookup.get(key)
    if texts is None:
        problems.append("%s: paragraph %s/%s not in index" % (prefix, key[0], key[1]))
        return
    quote = common.norm_space(record.get("quote", ""))
    if not any(quote and quote in common.norm_space(t) for t in texts):
        problems.append("%s: quote not found in paragraph %s/%s" % (prefix, key[0], key[1]))


def _case_id(case_path):
    if case_path and os.path.exists(case_path):
        try:
            case = common.load_json(case_path)
            if isinstance(case, dict) and case.get("case_id"):
                return case["case_id"]
        except Exception:
            pass
    return "unknown"


def _mm(text, limit=60):
    text = str(text or "")
    for char in ('"', "[", "]", "{", "}", "|", "<", ">"):
        text = text.replace(char, " ")
    text = " ".join(text.split())
    return text[:limit]


def cmd_export(args):
    """Write a human-readable graph (Mermaid) and CSV tables for review."""
    result = common.load_json(args.result)
    graph = result.get("graph") if isinstance(result.get("graph"), dict) else result
    nodes = [n for n in graph.get("nodes", []) if isinstance(n, dict)]
    edges = [e for e in graph.get("edges", []) if isinstance(e, dict)]
    alias = {str(n.get("id")): "N%d" % (i + 1) for i, n in enumerate(nodes)}

    prefix = args.out
    written = []
    if args.format in ("mermaid", "both"):
        lines = ["%% literature knowledge graph — %s" % result.get("case_id", "unknown"),
                 "graph LR"]
        for node in nodes:
            lines.append('  %s["%s<br/><i>%s · %s</i>"]' % (
                alias[str(node.get("id"))], _mm(node.get("label")),
                _mm(node.get("type"), 20), _mm(node.get("paragraph_id"), 24)))
        for edge in edges:
            src = alias.get(str(edge.get("source")))
            dst = alias.get(str(edge.get("target")))
            if not src or not dst:
                continue
            lines.append("  %s -->|%s| %s" % (src, _mm(edge.get("type"), 24), dst))
        path = prefix + ".mmd"
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        written.append(path)

    if args.format in ("csv", "both"):
        import csv
        node_path = prefix + ".nodes.csv"
        with open(node_path, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["id", "type", "label", "source_id", "paragraph_id", "quote"])
            for node in nodes:
                writer.writerow([node.get("id"), node.get("type"), node.get("label"),
                                 node.get("source_id"), node.get("paragraph_id"),
                                 node.get("quote")])
        edge_path = prefix + ".edges.csv"
        with open(edge_path, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["id", "type", "source", "target", "source_id",
                             "paragraph_id", "quote", "condition"])
            for edge in edges:
                writer.writerow([edge.get("id"), edge.get("type"), edge.get("source"),
                                 edge.get("target"), edge.get("source_id"),
                                 edge.get("paragraph_id"), edge.get("quote"),
                                 edge.get("condition", "")])
        written.extend([node_path, edge_path])

    print("export: %d node(s), %d edge(s) -> %s" % (len(nodes), len(edges), ", ".join(written)))
    return 0


def main():
    common.setup_stdout()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_index = sub.add_parser("index", help="build paragraph index")
    p_index.add_argument("--case", default="/input/case.json")
    p_index.add_argument("--input-dir", default="/input")
    p_index.add_argument("--material", action="append", default=None,
                         help="explicit material file (repeatable)")
    p_index.add_argument("--out", default="/app/work/paragraph-index.json")
    p_index.set_defaults(func=cmd_index)

    p_seed = sub.add_parser("seed", help="list rule-based candidates")
    p_seed.add_argument("--index", required=True)
    p_seed.add_argument("--out", default="/app/work/entity-candidates.json")
    p_seed.set_defaults(func=cmd_seed)

    p_align = sub.add_parser("align", help="list cross-paper label pairs")
    p_align.add_argument("--index", required=True)
    p_align.add_argument("--graph", default="/app/output/result.json")
    p_align.add_argument("--out", default="/app/work/merge-candidates.json")
    p_align.set_defaults(func=cmd_align)

    p_pack = sub.add_parser("pack", help="validate draft and emit result.json")
    p_pack.add_argument("--index", default="/app/work/paragraph-index.json")
    p_pack.add_argument("--draft", required=True)
    p_pack.add_argument("--queries", default="", help="JSON array written by query_graph.py --save")
    p_pack.add_argument("--case", default="/input/case.json")
    p_pack.add_argument("--base", default="", help="previous result.json: reuse existing node/edge ids")
    p_pack.add_argument("--out", default="/app/output/result.json")
    p_pack.add_argument("--example", action="store_true",
                        help="mark the packed result as an example (EXAMPLE=true)")
    p_pack.set_defaults(func=cmd_pack)

    p_export = sub.add_parser("export", help="write Mermaid and CSV views of the graph")
    p_export.add_argument("--result", required=True)
    p_export.add_argument("--out", default="/app/output/graph", help="path prefix, no extension")
    p_export.add_argument("--format", choices=("mermaid", "csv", "both"), default="both")
    p_export.set_defaults(func=cmd_export)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
