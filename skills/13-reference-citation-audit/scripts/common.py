# -*- coding: utf-8 -*-
"""Shared helpers for the reference-audit skill.

Everything here is standard library only.  No network, no absolute machine
paths: all paths are resolved by the caller relative to /input or /app/output.
"""
from __future__ import annotations

import json
import os
import re
from difflib import SequenceMatcher

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
YEAR_RE = re.compile(r"(?<!\d)((?:18|19|20)\d{2})(?!\d)")
DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)
WS_RE = re.compile(r"\s+")


def read_text(path):
    """Read a text file, trying the encodings that Chinese manuscripts use."""
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16").replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16", "utf-16-le", "latin-1"):
        try:
            text = raw.decode(enc)
            if enc == "latin-1" and re.search(r"[\u00c0-\u00ff]{4}", text):
                continue
            return text.replace("\r\n", "\n").replace("\r", "\n")
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")


def write_text(path, text):
    ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def load_json(path):
    return json.loads(read_text(path))


def dump_json(path, obj, indent=2):
    ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=indent)
        fh.write("\n")


def ensure_dir(path):
    if path:
        os.makedirs(path, exist_ok=True)


def norm_ws(text):
    return WS_RE.sub(" ", (text or "")).strip()


def norm_title(text):
    """Aggressive normalisation for duplicate detection, not for display."""
    s = norm_ws(text or "").lower()
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\[[A-Z](/OL)?\]", " ", s)
    s = re.sub(r"[\[\]【】()（）:：;；,，.。!?！？\"“”'’`\-–—_/\\|]", " ", s)
    return WS_RE.sub(" ", s).strip()


def similarity(a, b):
    a, b = norm_title(a), norm_title(b)
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def has_cjk(text):
    return bool(CJK_RE.search(text or ""))


def norm_doi(doi):
    s = (doi or "").strip()
    s = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", s, flags=re.I)
    s = s.rstrip(".,;)]}》")
    return s.lower()


def find_doi(text):
    if not text:
        return ""
    m = DOI_RE.search(text)
    if not m:
        return ""
    return m.group(0).rstrip(".,;)]}》")


def find_url(text):
    if not text:
        return ""
    for m in URL_RE.finditer(text):
        url = m.group(0).rstrip(".,;)]}》")
        if "doi.org/" in url.lower():
            continue
        return url
    return ""


def find_years(text, skip_spans=None):
    """Return (year, start, end) candidates outside DOIs and URLs."""
    blocked = []
    if skip_spans:
        blocked.extend(skip_spans)
    for pat in (DOI_RE, URL_RE):
        for m in pat.finditer(text or ""):
            blocked.append((m.start(), m.end()))
    out = []
    for m in YEAR_RE.finditer(text or ""):
        if any(a <= m.start() < b for a, b in blocked):
            continue
        out.append((m.group(1), m.start(), m.end()))
    return out


def pick_year(text):
    """Pick the publication year, not a page number or an access date."""
    cands = find_years(text)
    if not cands:
        return ""
    scored = []
    for year, start, end in cands:
        y = int(year)
        if y < 1800 or y > 2100:
            continue
        before = text[max(0, start - 2):start]
        after = text[end:end + 2]
        score = 0
        if before.endswith((",", "，", ".", "(", "（", " ")):
            score += 2
        if after.startswith((",", "，", ".", ")", "）", ":")):
            score += 1
        if re.match(r"\s*[,，]?\s*\d+\s*[\(（]", text[end:end + 12]):
            score += 3
        if re.match(r"\s*[,，]\s*\d+\s*[:：]", text[end:end + 12]):
            score += 2
        if re.search(r"(accessed|retrieved|引用日期|访问日期)", text[max(0, start - 40):start], re.I):
            score -= 4
        if re.search(r"(pp?\.|页码|页)", text[max(0, start - 12):start], re.I):
            score -= 2
        scored.append((score, start, year))
    if not scored:
        return ""
    scored.sort(key=lambda x: (x[0], x[1]))
    return scored[-1][2]


def first_author_surname(authors):
    """Best-effort surname for matching; never used to rewrite a name."""
    if not authors:
        return ""
    first = authors[0] if isinstance(authors, (list, tuple)) else str(authors)
    first = norm_ws(first)
    first = re.sub(r"^(and|&)\s+", "", first, flags=re.I)
    if has_cjk(first):
        first = re.sub(r"[（(].*?[）)]", "", first).strip()
        first = re.split(r"[,，]", first)[0].strip()
        first = re.sub(r"(?:等|等人)$", "", first).strip()
        return first
    if "," in first:
        return first.split(",")[0].strip()
    tokens = first.replace(".", ". ").split()
    tokens = [t for t in tokens if t]
    if not tokens:
        return ""
    if len(tokens) >= 2 and all(len(t) <= 2 or t.endswith(".") for t in tokens[:-1]):
        return tokens[-1].strip(".")
    org_words = {"organization", "organisation", "association", "center", "centre",
                 "institute", "university", "committee", "council", "society",
                 "bureau", "agency", "department", "ministry", "who"}
    if len(tokens) >= 2 and any(t.lower().strip(".,") in org_words for t in tokens):
        return " ".join(t.strip(".,") for t in tokens)
    return tokens[0].strip(".,")


def author_acronyms(authors):
    """Acronyms for organization-like author strings (WHO, NC)."""
    if not authors:
        return []
    if isinstance(authors, str):
        authors = [authors]
    out = []
    for raw in authors:
        words = re.findall(r"[A-Za-z]+", str(raw or ""))
        if len(words) >= 2:
            ac = "".join(w[0] for w in words).upper()
            if ac and ac not in out:
                out.append(ac)
        elif len(words) == 1 and re.fullmatch(r"[A-Z]{2,}", words[0]):
            if words[0] not in out:
                out.append(words[0])
    return out


def sentence_span(text, start, end, limit=260):
    """Return an exact substring around [start, end), cut at sentence marks."""
    if not text:
        return ""
    left = max(0, start - limit // 2)
    right = min(len(text), end + limit // 2)
    window = text[left:right]
    rel_s = start - left
    rel_e = end - left
    left_marks = [m.end() for m in re.finditer(r"[。！？!?；;\n]", window[:rel_s])]
    if left_marks:
        cut = left_marks[-1]
        if rel_s - cut <= limit // 2:
            left += cut
            rel_s -= cut
            rel_e -= cut
    right_marks = [m.start() for m in re.finditer(r"[。！？!?；;\n]", window[rel_e:])]
    if right_marks:
        cut = right_marks[0]
        if cut <= limit // 2:
            right = left + rel_e + cut + 1
    quote = text[left:right]
    if len(quote) > limit:
        s = max(0, rel_e - limit // 2)
        e = min(len(window), s + limit)
        while s > 0 and window[s] not in " \n\t，。；：":
            s -= 1
        while e < len(window) and window[e] not in " \n\t，。；：":
            e += 1
        quote = window[s:e]
    return norm_ws(quote)


def short(text, n=180):
    s = norm_ws(text)
    return s if len(s) <= n else s[: n - 1] + "…"


def exact_quote(text, n=240):
    """A prefix is still an exact substring; no ellipsis in evidence quotes."""
    s = norm_ws(text)
    if len(s) <= n:
        return s
    cut = s[:n]
    # Do not cut in the middle of a surrogate pair; Python 3 strings are fine.
    return cut.strip()


def sha1(text):
    import hashlib

    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


def relpath(path, root):
    try:
        rel = os.path.relpath(path, root).replace("\\", "/")
        if rel.startswith("../") or rel == "..":
            return os.path.basename(path)
        return rel
    except ValueError:
        return os.path.basename(path)
