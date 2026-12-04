"""Shared helpers for the bilingual terminology-base builder.

Standard library only. No network access, no third-party packages.
"""
from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import json
import os
import re
import unicodedata

STATUSES = ("success", "partial", "cannot_determine", "refused")
SEVERITY_ORDER = ("critical", "major", "minor", "info")
CONFIDENCE = ("high", "medium", "low")

_WS_RE = re.compile(r"[\s\u3000\u00a0]+")
_SENT_END = "。！？!?；;\n"


def now_iso() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def read_text(path: str) -> str:
    with open(path, "rb") as fh:
        data = fh.read()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "big5", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def load_json(path: str, default=None):
    if not os.path.isfile(path):
        return default
    try:
        return json.loads(read_text(path))
    except (ValueError, OSError):
        return default


def dump_json(path: str, obj) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, sort_keys=False)
        fh.write("\n")


def write_csv(path: str, rows, fields) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            cleaned = {}
            for key in fields:
                value = row.get(key, "")
                if isinstance(value, (list, tuple)):
                    value = ";".join(str(item) for item in value)
                cleaned[key] = value
            writer.writerow(cleaned)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def norm_space(text: str) -> str:
    return _WS_RE.sub(" ", (text or "")).strip()


def norm_match(text: str) -> str:
    """Normalise text for containment comparison.

    Full-width forms are folded, case is lowered and whitespace removed, so a
    quote can be matched even when the source uses full-width punctuation or
    line breaks inside the sentence.
    """
    if not text:
        return ""
    folded = unicodedata.normalize("NFKC", text).lower()
    folded = folded.replace("–", "-").replace("—", "-").replace("“", '"').replace("”", '"')
    folded = folded.replace("‘", "'").replace("’", "'")
    for marker in (">", "`", "*"):
        folded = folded.replace(marker, "")
    return _WS_RE.sub("", folded)


def clamp_quote(text: str, start: int, end: int, max_len: int = 180) -> str:
    """Expand a match to a readable sentence, capped at ``max_len`` chars."""
    n = len(text)
    start = max(0, start)
    end = min(n, end)
    left = start
    while left > 0 and text[left - 1] not in _SENT_END and start - left < 60:
        left -= 1
    right = end
    while right < n and text[right] not in _SENT_END and right - end < 150:
        right += 1
    if right < n and text[right] in _SENT_END:
        right += 1
    quote = norm_space(text[left:right])
    if len(quote) > max_len:
        cut = quote[: max_len - 1]
        for sep in ("，", ",", " ", "；", ";"):
            pos = cut.rfind(sep)
            if pos >= max_len // 2:
                cut = cut[:pos]
                break
        quote = cut.rstrip("，,；; ") + "…"
    return quote


def split_sentences(text: str):
    out = []
    buf = []
    for ch in text:
        buf.append(ch)
        if ch in _SENT_END:
            sentence = norm_space("".join(buf))
            if sentence:
                out.append(sentence)
            buf = []
    tail = norm_space("".join(buf))
    if tail:
        out.append(tail)
    return out


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, (tuple, set)):
        return list(value)
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [value]


def first(mapping, keys, default=""):
    if not isinstance(mapping, dict):
        return default
    for key in keys:
        if key in mapping and mapping[key] not in (None, "", []):
            return mapping[key]
    return default


def lower_keys(mapping):
    if not isinstance(mapping, dict):
        return {}
    return {str(k).strip().lower(): v for k, v in mapping.items()}


def safe_slug(text: str, limit: int = 40) -> str:
    text = norm_space(text or "case")
    text = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "-", text)
    return text.strip("-._")[:limit] or "case"


def relative(path: str, root: str) -> str:
    try:
        rel = os.path.relpath(path, root)
    except ValueError:
        return os.path.basename(path)
    return rel.replace(os.sep, "/")


def iter_files(root: str, exts=(".json", ".md", ".txt", ".csv"), skip_dirs=(".git", "out", "output", "dist", "build", "node_modules", ".venv", "__pycache__")):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d for d in dirnames
            if d.lower() not in skip_dirs
            and not re.fullmatch(r"out(?:[-_].*)?", d.lower())
            and d.lower() not in ("output", "outputs", "results", "tmp", "temp", "cache")
            and not d.startswith(".")
        ]
        for name in filenames:
            if name.lower().endswith(exts):
                yield os.path.join(dirpath, name)


def json_strings(obj, prefix=""):
    """Yield (path, string) for every non-empty string leaf of a JSON object."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield from json_strings(value, f"{prefix}.{key}" if prefix else str(key))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            yield from json_strings(value, f"{prefix}[{index}]")
    elif isinstance(obj, str):
        text = norm_space(obj)
        if len(text) >= 4:
            yield prefix, text
