#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_core.py - shared, stdlib-only core for evidence-anchored manuscript audits.

Responsibilities:
  * read /input/case.json and discover the real manuscript text (inline strings or files)
  * segment text into paragraph blocks with stable ids and section labels
  * index statistics / citations / claim sentences
  * verify that every quoted location really exists in the source

No network. No third-party packages. Deterministic output.
"""
import json
import os
import re
import sys

WS = re.compile(r"\s+")


def norm(text):
    return WS.sub(" ", (text or "").replace("\u00a0", " ")).strip()


def read_text(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def try_pdf(path, workdir):
    """Extract PDF text with whichever local backend exists; never fake it."""
    out = os.path.join(workdir, "pdf_text.txt")
    if os.path.exists(out) and os.path.getsize(out) > 0:
        return read_text(out)
    errors = []
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(path)
        chunks = []
        for i, page in enumerate(doc):
            chunks.append("\n\n[[page %d]]\n\n" % (i + 1) + page.get_text("text"))
        text = "\n".join(chunks)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        return text
    except Exception as exc:  # noqa: BLE001
        errors.append("pymupdf: %s" % exc)
    try:
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            chunks = []
            for i, page in enumerate(pdf.pages):
                chunks.append("\n\n[[page %d]]\n\n" % (i + 1) + (page.extract_text() or ""))
        text = "\n".join(chunks)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        return text
    except Exception as exc:  # noqa: BLE001
        errors.append("pdfplumber: %s" % exc)
    try:
        import subprocess
        proc = subprocess.run(["pdftotext", "-layout", path, out], capture_output=True, text=True, timeout=120)
        if proc.returncode == 0 and os.path.exists(out):
            return read_text(out)
        errors.append("pdftotext: rc=%s %s" % (proc.returncode, proc.stderr[:200]))
    except Exception as exc:  # noqa: BLE001
        errors.append("pdftotext: %s" % exc)
    raise RuntimeError("no PDF backend available: " + "; ".join(errors))


def try_docx(path):
    """Extract .docx text with the stdlib only (zip + document.xml), no python-docx dependency."""
    import html
    import zipfile
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("word/document.xml").decode("utf-8", "ignore")
    xml = re.sub(r"</w:p>", "\n\n", xml)
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    xml = re.sub(r"<w:br[^>]*/>", "\n", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    return html.unescape(xml)


LONG_TEXT_MIN = 200


def is_grader_file(path):
    """Skip grader-side files (rubric/task/expected) so the audit reads only the manuscript."""
    low = os.path.basename(str(path)).lower()
    if "rubric" in low or "grader" in low:
        return True
    stem = low.rsplit(".", 1)[0]
    return stem in ("task", "expected", "gold", "solution", "answer", "criteria", "evaluation")


def collect_strings(obj, path="case", out=None, depth=0):
    """Collect (json-path, string) pairs that may hold manuscript text."""
    if out is None:
        out = []
    if depth > 8:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            collect_strings(v, "%s.%s" % (path, k), out, depth + 1)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            collect_strings(v, "%s[%d]" % (path, i), out, depth + 1)
    elif isinstance(obj, str):
        out.append((path, obj))
    return out


def discover_documents(case_path, workdir):
    """Return list of {source, text}. Reads inline long strings and referenced files."""
    case = json.loads(read_text(case_path))
    docs = []
    seen_files = set()
    for jpath, value in collect_strings(case):
        if is_grader_file(jpath):
            continue
        stripped = value.strip()
        if len(stripped) >= LONG_TEXT_MIN and "\n" in stripped:
            docs.append({"source": jpath, "text": value})
            continue
        if len(stripped) >= LONG_TEXT_MIN and not os.path.exists(stripped) and not stripped.lower().endswith(
            (".pdf", ".txt", ".md", ".json", ".xml", ".docx")):
            docs.append({"source": jpath, "text": value})
            continue
        cand = stripped
        if not os.path.isabs(cand):
            alt = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(case_path)), cand))
            if os.path.exists(alt):
                cand = alt
        if cand.lower().endswith((".txt", ".md", ".json", ".xml", ".csv")) and os.path.exists(cand):
            if cand in seen_files or is_grader_file(cand):
                continue
            seen_files.add(cand)
            raw = read_text(cand)
            if cand.lower().endswith(".json"):
                raw = json.dumps(json.loads(raw), ensure_ascii=False, indent=1)
            docs.append({"source": cand, "text": raw})
        elif cand.lower().endswith(".docx") and os.path.exists(cand):
            if cand in seen_files or is_grader_file(cand):
                continue
            seen_files.add(cand)
            docs.append({"source": cand, "text": try_docx(cand)})
        elif cand.lower().endswith(".pdf") and os.path.exists(cand):
            if cand in seen_files or is_grader_file(cand):
                continue
            seen_files.add(cand)
            docs.append({"source": cand, "text": try_pdf(cand, workdir)})
    # fallback: walk the case directory and /input (depth-limited), text formats only
    roots = [os.path.dirname(os.path.abspath(case_path)), "/input"]
    for root in roots:
        if not os.path.isdir(root):
            continue
        found = 0
        for dirpath, _dirnames, filenames in os.walk(root):
            if found >= 40:
                break
            rel_depth = dirpath[len(root):].count(os.sep)
            if rel_depth > 3:
                continue
            for name in sorted(filenames):
                p = os.path.join(dirpath, name)
                if p in seen_files or not os.path.isfile(p) or is_grader_file(p):
                    continue
                low = name.lower()
                if low.endswith((".txt", ".md", ".docx")) and os.path.getsize(p) > 1000:
                    seen_files.add(p)
                    docs.append({"source": p,
                                 "text": try_docx(p) if low.endswith(".docx") else read_text(p)})
                    found += 1
    if not docs:
        raise RuntimeError("no manuscript text found in %s (inline strings or .txt/.md/.pdf files)" % case_path)
    # deduplicate identical bodies
    uniq, hashes = [], set()
    for d in docs:
        key = hash(norm(d["text"])[:20000])
        if key in hashes:
            continue
        hashes.add(key)
        uniq.append(d)
    return case, uniq


HEAD_PAT = [
    re.compile(r"^#{1,6}\s+(.+)$"),
    re.compile(r"^(abstract|摘要)\s*$", re.I),
    re.compile(r"^(introduction|引言|前言)\s*$", re.I),
    re.compile(r"^(methods?|materials and methods|方法|材料与方法)\s*$", re.I),
    re.compile(r"^(results?|结果)\s*$", re.I),
    re.compile(r"^(discussion|讨论)\s*$", re.I),
    re.compile(r"^(conclusions?|结论)\s*$", re.I),
    re.compile(r"^(references?|参考文献)\s*$", re.I),
    re.compile(r"^(\d+(?:\.\d+)*)\s+([A-Z\u4e00-\u9fff][^\n]{2,80})$"),
]


def is_heading(line):
    s = line.strip()
    if not s or len(s) > 120:
        return None
    for pat in HEAD_PAT:
        m = pat.match(s)
        if m:
            if m.lastindex and m.lastindex >= 2:
                return (m.group(1) + " " + m.group(2)).strip()
            return m.group(1)
    return None


def _chunks(text, limit=520):
    """Split a long paragraph into sentence-aligned chunks."""
    parts = re.split(r"(?<=[.!?。！？])\s+", text)
    out, buf = [], ""
    for p in parts:
        if not p:
            continue
        if len(buf) + len(p) + 1 > limit and buf:
            out.append(buf.strip())
            buf = p
        else:
            buf = (buf + " " + p).strip()
    if buf:
        out.append(buf.strip())
    return out


def segment(docs):
    """Line-aware segmentation: headings set the section, long bodies split at sentences."""
    blocks, section, idx = [], "Front Matter", 0

    def emit(text):
        nonlocal idx
        text = norm(text)
        if len(text) < 12:
            return
        for piece in _chunks(text):
            idx += 1
            blocks.append({"pid": "P%04d" % idx, "section": section, "page": page_no,
                           "source": src, "text": piece})

    for doc in docs:
        src = doc["source"]
        parts = re.split(r"\[\[page (\d+)\]\]", doc["text"])
        if len(parts) > 1:
            chunks = [(int(parts[i]), parts[i + 1]) for i in range(1, len(parts), 2)]
        else:
            chunks = [(None, doc["text"])]
        for page_no, body in chunks:
            buf = []
            for line in body.split("\n"):
                s = line.strip()
                if not s:
                    if buf:
                        emit(" ".join(buf))
                        buf = []
                    continue
                head = is_heading(s)
                if head and len(s) < 120:
                    if buf:
                        emit(" ".join(buf))
                        buf = []
                    section = head
                    continue
                buf.append(s)
                if len(" ".join(buf)) > 700:
                    emit(" ".join(buf))
                    buf = []
            if buf:
                emit(" ".join(buf))
                buf = []
    return blocks



STAT_PATTERNS = {
    "p_value": re.compile(r"\b(?:p|P)\s*(?:=|<|>|≤|≥)\s*[0-9]*\.?[0-9]+(?:e-?\d+)?\b"),
    "ci": re.compile(r"\b9[05]%\s*(?:CI|confidence interval)\b[^;]{0,80}|\bCI\s*[:=]\s*\[[^\]]+\]"),
    "n": re.compile(r"\b(?:n|N)\s*=\s*\d+\b"),
    "mean_sd": re.compile(
        r"\b\d+(?:\.\d+)?\s*(?:±|\+/-)\s*\d+(?:\.\d+)?\b"                     # 30.5 ± 2.3
        r"|\b\d+(?:\.\d+)?\s*\(\s*(?:SD|s\.d\.)\s*[=:]?\s*\d+(?:\.\d+)?"  # 30.5 (SD 2.3)
        r"|\bmean\s*(?:of|was|is|=|:)?\s*\d+(?:\.\d+)?\s*"
        r"\(\s*(?:SD|s\.d\.)\s*[=:]?\s*\d+(?:\.\d+)?"                     # mean of 30.5 (SD 2.3)
        r"|\bM\s*=\s*\d+(?:\.\d+)?\s*,\s*SD\s*=\s*\d+(?:\.\d+)?"),             # M = 30.5, SD = 2.3
    "pct": re.compile(r"\b\d+(?:\.\d+)?\s*%\s*\(\s*(?:n|N)\s*=\s*\d+\s*\)"),
    "test": re.compile(
        r"\b(t[- ]test|ANOVA|chi[- ]?square|χ2|Mann[- ]Whitney|Wilcoxon|Kruskal[- ]Wallis|"
        r"linear regression|logistic regression|mixed[- ]effects|ANCOVA|Fisher)\b", re.I),
    "mult": re.compile(r"\b(Bonferroni|Holm|Tukey|Dunnett|Scheff[eé]|FDR|Benjamini[- ]Hochberg|false discovery)\b", re.I),
    "power": re.compile(r"\b(power analysis|a priori|G\*Power|effect size|Cohen'?s d|eta[- ]squared|odds ratio|hazard ratio)\b", re.I),
    "design": re.compile(r"\b(cross[- ]sectional|observational|retrospective|cohort|case[- ]control|survey|randomi[sz]ed)\b", re.I),
    "causal": re.compile(r"\b(causes?|caused by|leads? to|results? in|drives?|due to|because of|determines?)\b", re.I),
}

CITE_PAT = re.compile(r"\[[0-9]+(?:[,\-–]\s*[0-9]+)*\]|\([A-Z][A-Za-z\-]+(?: et al\.)?,\s*(?:19|20)\d\d\)")
CLAIM_VERB = re.compile(
    r"\b(show|shows|showed|demonstrate|demonstrates|demonstrated|indicate|indicates|indicated|"
    r"suggest|suggests|suggested|prove|proves|proved|confirm|confirms|confirmed|reveal|reveals|"
    r"revealed|establish|establishes|established|found|report|reports|reported|observe|observed)\b", re.I)


def sentences(text):
    # keep it simple: split on . ! ? followed by space + capital / CJK, protect decimals
    parts = re.split(r"(?<=[.!?。！？])\s+", text)
    return [p.strip() for p in parts if p.strip()]


def index_blocks(blocks):
    items = []
    for b in blocks:
        for s in sentences(b["text"]):
            item = {"pid": b["pid"], "section": b["section"], "page": b["page"], "sentence": s}
            for key, pat in STAT_PATTERNS.items():
                hits = [m.group(0) for m in pat.finditer(s)]
                if hits:
                    item[key] = hits
            if CITE_PAT.search(s):
                item["citations"] = CITE_PAT.findall(s)
            if CLAIM_VERB.search(s):
                item["claim"] = True
            items.append(item)
    return items


def verify_quote(blocks, quote):
    q = norm(quote)
    if len(q) < 8:
        return False
    joined = norm(" ".join(b["text"] for b in blocks))
    return q in joined


def block_for_quote(blocks, quote):
    q = norm(quote)
    for b in blocks:
        if q in norm(b["text"]):
            return b["pid"]
    return None


def build_index(case_path, workdir):
    case, docs = discover_documents(case_path, workdir)
    blocks = segment(docs)
    items = index_blocks(blocks)
    sections = []
    for b in blocks:
        if not sections or sections[-1]["name"] != b["section"]:
            sections.append({"name": b["section"], "start": b["pid"], "end": b["pid"]})
        else:
            sections[-1]["end"] = b["pid"]
    return {
        "case": case,
        "case_id": case.get("case_id") or case.get("id") or "unknown-case",
        "output_contract": case.get("output_contract"),
        "sources": [d["source"] for d in docs],
        "blocks": blocks,
        "items": items,
        "sections": sections,
        "stats": {k: sum(1 for it in items if it.get(k)) for k in STAT_PATTERNS},
    }


def main_index(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    work = args.work
    os.makedirs(work, exist_ok=True)
    index = build_index(args.case, work)
    out = args.out or os.path.join(work, "index.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, indent=1)
    print(json.dumps({"blocks": len(index["blocks"]), "sections": len(index["sections"]),
                      "stats": index["stats"], "out": out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main_index(sys.argv[1:]))
