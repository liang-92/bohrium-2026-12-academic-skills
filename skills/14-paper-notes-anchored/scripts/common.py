#!/usr/bin/env python3
"""Shared primitives for the structured paper-notes skill.

No third-party imports. Everything here is deterministic and offline:
text normalisation, quote matching, number extraction / reconciliation,
case loading, material discovery, question parsing and small IO helpers.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

STATUSES = ("success", "partial", "cannot_determine", "refused")
DIRECTIONS = ("increase", "decrease", "no_change", "mixed", "not_applicable", "not_reported")
STRENGTHS = ("causal", "associative", "descriptive", "not_reported")
ORIGINS = ("author_stated", "reviewer_identified")
CONFLICT_STATES = ("unresolved", "resolved_text", "resolved_data")
READABILITY = ("readable", "unable_to_read", "not_reported")
IMPACTS = ("none", "minor", "major")

# Units that do not need a physical dimension; kept explicit so that a bare
# number with no unit can never pass silently.
UNITLESS = {
    "dimensionless", "ratio", "count", "n", "score", "index", "points",
    "not_applicable", "times", "fold", "participants", "persons", "events",
}

_MAP = {
    "\u2212": "-", "\u2013": "-", "\u2014": "-", "\u2010": "-", "\u2011": "-",
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u00a0": " ", "\u2009": " ", "\u202f": " ", "\u3000": " ", "\ufeff": "",
}
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_WS = re.compile(r"\s+")

# Numbers: 1,234.5 / 12 / 3.2 / 4.5 x 10-3 (unicode minus included)
_NUM = re.compile(
    r"(?<![\w.])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
    r"(?:\s*(?:×|x)\s*10\s*(?:\^|\*\*)?\s*[-−+]?\d+)?"
)
_SCALE_WORDS = (("billion", 1e9), ("million", 1e6), ("thousand", 1e3), ("亿", 1e8), ("万", 1e4))

HEADING_WORDS = {
    "abstract", "summary", "introduction", "background", "related work",
    "methods", "method", "materials and methods", "methodology", "study design",
    "results", "findings", "discussion", "conclusions", "conclusion",
    "limitations", "references", "acknowledgements", "acknowledgments",
    "supplementary material", "funding", "data availability", "appendix",
    "摘要", "总结", "引言", "前言", "背景", "方法", "材料与方法", "资料与方法",
    "对象与方法", "研究设计", "结果", "发现", "讨论", "结论", "局限", "局限性",
    "参考文献", "致谢", "附录", "补充材料", "基金", "数据可用性",
}
NON_SUBSTANTIVE = {
    "references", "acknowledgements", "acknowledgments", "funding",
    "supplementary material", "appendix", "data availability", "conflict of interest",
    "author contributions", "参考文献", "致谢", "附录", "补充材料", "基金",
    "数据可用性", "利益冲突", "作者贡献",
}
ROLE_PATTERNS = (
    ("abstract", r"^abstract$|^summary$|^摘要$|^总结$"),
    ("introduction", r"introduction|background|引言|前言|背景"),
    ("methods", r"method|materials and methods|study design|participants|procedure|方法|材料与方法|资料与方法|对象与方法|研究设计"),
    ("results", r"result|finding|结果|发现"),
    ("discussion", r"discussion|讨论"),
    ("conclusion", r"conclusion|concluding|结论"),
    ("references", r"reference|bibliograph|参考文献"),
    ("other", r".*"),
)


def norm(value) -> str:
    """Unicode-normalise, unify dashes/quotes, collapse whitespace."""
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    value = unicodedata.normalize("NFKC", value)
    for src, dst in _MAP.items():
        value = value.replace(src, dst)
    value = _CTRL.sub(" ", value)
    return _WS.sub(" ", value).strip()


def norm_key(value) -> str:
    return norm(value).lower()


def clean(value) -> str:
    """Whitespace/control cleanup that keeps Chinese punctuation and case."""
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    value = unicodedata.normalize("NFC", value)
    value = _CTRL.sub(" ", value)
    return _WS.sub(" ", value).strip()


def squash(value) -> str:
    return re.sub(r"\s+", "", norm(value))


def dehyphenate(text: str) -> str:
    """Join words broken across lines: 're-\\nsearch' -> 'research'."""
    text = re.sub(r"(?<=[A-Za-z])-\s*\n\s*(?=[a-z])", "", text)
    return text


def quote_match(quote: str, text: str):
    """Return (matched, mode). mode in exact / space_insensitive / missing."""
    q = norm_key(quote)
    if not q:
        return False, "missing"
    if q in norm_key(text):
        return True, "exact"
    if squash(q) and squash(q) in squash(text):
        return True, "space_insensitive"
    return False, "missing"


def find_quote(index: dict, quote: str):
    """All paragraph ids whose text contains the quote verbatim."""
    hits = []
    for para in index.get("paragraphs", []):
        ok, mode = quote_match(quote, para.get("text", ""))
        if ok:
            hits.append({"paragraph": para.get("pid"), "mode": mode})
    return hits


def _num_value(raw: str):
    r = raw.replace(",", "").replace("−", "-")
    m = re.match(
        r"([-+]?\d+(?:\.\d+)?)(?:\s*(?:×|x)\s*10\s*(?:\^|\*\*)?\s*([-+]?\d+))?$", r
    )
    if not m:
        return None
    value = float(m.group(1))
    if m.group(2):
        value *= 10 ** int(m.group(2))
    return value


def _is_reference_number(text: str, start: int) -> bool:
    prefix = text[max(0, start - 14):start].lower()
    return bool(re.search(r"(§|table|figure|fig\.|eq\.|equation|ref\.|no\.)\s*$", prefix))


def number_tokens(text: str):
    """Extract numeric tokens with value and offsets. Section/table refs skipped."""
    text = norm(text)
    out = []
    for m in _NUM.finditer(text):
        if _is_reference_number(text, m.start()):
            continue
        raw = m.group(0)
        out.append({
            "raw": raw,
            "value": _num_value(raw),
            "start": m.start(),
            "end": m.end(),
        })
    return out


def _scaled_equal(claim_value, quote_token, quote_text):
    if claim_value is None or quote_token.get("value") is None:
        return False
    if not quote_text or "end" not in quote_token:
        return False
    tail = (quote_text[quote_token["end"]:quote_token["end"] + 16] or "").lower()
    for word, factor in _SCALE_WORDS:
        if tail.startswith(" " + word) or tail.startswith(word):
            target = quote_token["value"] * factor
            if abs(claim_value - target) <= max(1e-6, abs(target) * 1e-6):
                return True
    return False


def numbers_match(a: dict, b: dict, quote_text: str = "") -> bool:
    if norm(a.get("raw")) == norm(b.get("raw")):
        return True
    av, bv = a.get("value"), b.get("value")
    if av is None or bv is None:
        return False
    if abs(av - bv) <= max(1e-9, 1e-6 * max(abs(av), abs(bv))):
        return True
    return _scaled_equal(av, b, quote_text)


def number_ledger(claim: str, quote: str):
    """Numbers claimed vs numbers actually present in the quote."""
    claim_tokens = number_tokens(claim)
    quote_tokens = number_tokens(quote)
    missing = [
        c for c in claim_tokens
        if not any(numbers_match(c, q, quote) for q in quote_tokens)
    ]
    extra = [
        q for q in quote_tokens
        if not any(numbers_match(q, c, quote) for c in claim_tokens)
    ]
    return {
        "claimed": [c["raw"] for c in claim_tokens],
        "in_quote": [q["raw"] for q in quote_tokens],
        "missing": [c["raw"] for c in missing],
        "extra": [q["raw"] for q in extra],
    }


def unit_present(unit: str, quote: str) -> bool:
    """Loose unit check: the unit string appears in the quote, or a known synonym."""
    if not unit:
        return False
    u = norm_key(unit)
    q = norm_key(quote)
    if u in q:
        return True
    synonyms = {
        "%": ["%", "percent", "percentage"],
        "percentage": ["%", "percent", "percentage"],
        "percent": ["%", "percent", "percentage"],
        "min/day": ["min/day", "min per day", "minutes/day", "minutes per day"],
        "minutes/day": ["min/day", "min per day", "minutes/day", "minutes per day"],
        "hours/day": ["h/day", "hours/day", "hours per day"],
        "h/day": ["h/day", "hours/day", "hours per day"],
        "cm": ["cm", "centimeter", "centimetre"],
        "kg": ["kg", "kilogram"],
        "participants": ["participants", "persons", "workers", "n="],
        "minutes": ["min", "minutes"],
        "years": ["years", "y", "yr"],
        "weeks": ["weeks", "wk"],
    }
    for alt in synonyms.get(u, []):
        if alt in q:
            return True
    return False


def is_numeric(value) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, str):
        return bool(re.fullmatch(r"[-+]?\d+(?:[.,]\d+)?", value.strip()))
    return False


def to_float(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        m = re.fullmatch(r"[-+]?\d+(?:[.,]\d+)?", value.strip())
        if m:
            return float(m.group(0).replace(",", ""))
    return None


def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(str(tmp), str(path))


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_path(path: str) -> str:
    """Never leak a local absolute path (C:\\Users\\...) into a result."""
    if not path:
        return ""
    text = str(path)
    if re.match(r"^[A-Za-z]:[\\/]", text) or text.startswith("\\\\"):
        return os.path.basename(text)
    return text


def rel_or_name(path: str, base: str = "") -> str:
    text = safe_path(path)
    if base:
        try:
            rel = os.path.relpath(text, base)
            if not rel.startswith(".."):
                return rel
        except ValueError:
            pass
    return text


def _contract_field_name(item):
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        for key in ("name", "field", "key", "id", "path"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def contract_fields(case: dict):
    raw = None
    for key in ("output_contract", "outputContract", "contract"):
        if key in case:
            raw = case.get(key)
            break
    if isinstance(raw, list):
        return [name for name in (_contract_field_name(x) for x in raw) if name]
    if isinstance(raw, dict):
        if isinstance(raw.get("fields"), list):
            return [name for name in (_contract_field_name(x) for x in raw["fields"]) if name]
        return [str(k) for k in raw.keys() if str(k).strip()]
    if isinstance(raw, str) and raw.strip():
        return re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", raw)
    return []


def _question_from_item(item):
    if isinstance(item, str):
        text = clean(item)
        return {"qid": "", "text": text, "source": "case"} if text else None
    if not isinstance(item, dict):
        return None
    text = ""
    for key in ("text", "question", "q", "content", "prompt", "query", "ask"):
        if isinstance(item.get(key), str) and item[key].strip():
            text = clean(item[key])
            break
    if not text:
        return None
    qid = ""
    for key in ("id", "qid", "q_id", "no", "number"):
        if item.get(key) not in (None, ""):
            qid = str(item[key])
            break
    return {"qid": qid, "text": text, "source": "case"}


def extract_questions(case: dict, task_text: str = ""):
    out = []
    for key in ("questions", "question", "qa", "queries", "prompts", "asks", "tasks"):
        value = case.get(key)
        if value is None:
            continue
        if isinstance(value, dict):
            if any(k in value for k in ("text", "question", "q", "content", "prompt", "query", "ask")):
                items = [value]
            else:
                items = []
                for qid, item in value.items():
                    if isinstance(item, dict):
                        item = dict(item)
                        item.setdefault("id", qid)
                        items.append(item)
                    elif isinstance(item, str):
                        items.append({"id": qid, "text": item})
        else:
            items = value if isinstance(value, list) else [value]
        for item in items:
            parsed = _question_from_item(item)
            if parsed:
                out.append(parsed)
    if not out and task_text:
        lines = task_text.splitlines()
        capture = False
        for line in lines:
            stripped = line.strip()
            if re.match(r"^#{1,6}\s*", stripped):
                title = re.sub(r"^#{1,6}\s*", "", stripped).lower()
                capture = bool(re.search(r"问题|questions?|任务要求|需要回答", title))
                continue
            if not capture:
                continue
            m = re.match(r"^(?:[-*]|\d+[.)]|Q\d*[:：.])\s*(.+)$", stripped, re.I)
            if m and len(m.group(1)) >= 6:
                out.append({"qid": "", "text": clean(m.group(1)), "source": "task.md"})
        if not out:
            # Fallback: a Q1/Q2-style line is a question even without a heading.
            for line in lines:
                m = re.match(r"^(?:\*\*)?(Q\d+)(?:\*\*)?\s*[:：.)、-]\s*(.+?)\s*(?:\*\*)?$",
                             line.strip(), re.I)
                if m and len(m.group(2)) >= 6:
                    out.append({"qid": m.group(1).upper(), "text": clean(m.group(2)),
                                "source": "task.md"})
    seen, deduped = set(), []
    for item in out:
        key = norm_key(item["text"])
        if key in seen:
            continue
        seen.add(key)
        item["qid"] = item.get("qid") or "Q%d" % (len(deduped) + 1)
        deduped.append(item)
    return deduped


_MATERIAL_EXTS = (".pdf", ".md", ".txt", ".json", ".xml", ".jats", ".docx", ".html", ".htm")
_SKIP_NAMES = {"task.md", "case.json", "readme.md", "skill.md", "notes.md"}



def _json_is_case(path: str) -> bool:
    """True for case/task metadata JSON, false for paragraph collections."""
    if not path.lower().endswith(".json"):
        return False
    try:
        data = load_json(path)
    except Exception:
        return False
    if not isinstance(data, dict):
        return False
    if any(k in data for k in ("paragraphs", "sections", "content", "blocks")):
        return False
    return any(k in data for k in ("case_id", "output_contract", "questions", "paper"))

def _looks_material(value: str) -> bool:
    if not isinstance(value, str) or len(value) > 600:
        return False
    return value.lower().endswith(_MATERIAL_EXTS)


def _collect_paths(obj, found):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(value, str) and _looks_material(value):
                found.append(value)
            elif isinstance(value, (dict, list)):
                _collect_paths(value, found)
    elif isinstance(obj, list):
        for item in obj:
            _collect_paths(item, found)
    elif isinstance(obj, str) and _looks_material(obj):
        found.append(obj)


def discover_materials(case: dict, case_path: str, input_dir: str = ""):
    found = []
    _collect_paths(case, found)
    case_dir = os.path.dirname(os.path.abspath(case_path)) if case_path else os.getcwd()
    roots = [case_dir]
    if input_dir:
        roots.insert(0, os.path.abspath(input_dir))
    resolved, seen = [], set()
    for raw in found:
        raw = str(raw).replace("\\", "/") if os.name != "nt" else str(raw)
        name = os.path.basename(raw)
        if name.lower() in _SKIP_NAMES:
            continue
        candidates = [raw] if os.path.isabs(raw) else [os.path.join(r, raw) for r in roots]
        chosen = next((c for c in candidates if os.path.exists(c)), candidates[0] if candidates else raw)
        key = os.path.abspath(chosen)
        if key in seen:
            continue
        seen.add(key)
        resolved.append({"path": chosen, "declared": raw})
    if resolved and not any(os.path.exists(item["path"]) for item in resolved):
        resolved = []
    if (not resolved) and input_dir and os.path.isdir(input_dir):
        fallback = []
        for root, dirs, files in os.walk(input_dir):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in
                       ("__macosx", "work", "output", "node_modules")]
            for name in sorted(files):
                full = os.path.join(root, name)
                if not os.path.isfile(full):
                    continue
                if name.startswith(".") or name.lower() in _SKIP_NAMES:
                    continue
                if name.lower().endswith(_MATERIAL_EXTS) and not _json_is_case(full):
                    fallback.append((full, name))
            if len(fallback) >= 80:
                break
        preferred = [(f, n) for f, n in fallback
                     if os.path.splitext(n)[1].lower() in (".pdf", ".docx", ".html", ".htm", ".xml", ".jats")]
        for full, name in (preferred or fallback):
            key = os.path.abspath(full)
            if key in seen:
                continue
            seen.add(key)
            resolved.append({"path": full, "declared": name})
    for i, item in enumerate(resolved, 1):
        item["source_id"] = "S%d" % i
    return resolved


def section_role(title: str) -> str:
    key = norm_key(title)
    key = re.sub(r"^\d+(?:\.\d+)*[.)]?\s*", "", key)
    key = re.sub(r"^[ivx]+[.)]\s*", "", key)
    key = re.sub(r"^[一二三四五六七八九十百]+[、.)]\s*", "", key)
    for role, pattern in ROLE_PATTERNS:
        if re.search(pattern, key):
            return role
    return "other"


def is_substantive(section: dict) -> bool:
    title = norm_key(section.get("title", ""))
    if title in NON_SUBSTANTIVE:
        return False
    if section.get("role") in ("references", "front"):
        return False
    return int(section.get("chars", 0)) >= 80


def paper_title(sections):
    """Pick the paper title without mistaking a license/banner for it."""
    fronts = [s for s in sections or []
              if s.get("role") == "front" and int(s.get("level", 0) or 0) == 0]
    for section in reversed(fronts):
        title = norm(section.get("title") or "")
        if title and not re.search(r"provided proper attribution|license|copyright|arxiv", norm_key(title)):
            return title
    if fronts:
        return norm(fronts[-1].get("title") or "")
    for section in sections or []:
        if section.get("role") not in ("abstract", "references") and section.get("title"):
            return norm(section["title"])
    return norm((sections or [{}])[0].get("title") or "")


def iter_anchor_fields(notes: dict):
    """Yield (field_path, claim_text, location, kind, obj) for every note anchor."""
    if not isinstance(notes, dict):
        return

    def emit(path, obj, kind):
        if isinstance(obj, dict):
            if kind == "sample":
                text = obj.get("n") or obj.get("population") or ""
            elif kind == "design":
                text = obj.get("type") or obj.get("text") or ""
            elif kind == "object":
                text = obj.get("text") or obj.get("id") or ""
            else:
                text = (obj.get("text") or obj.get("claim") or obj.get("summary")
                        or obj.get("gist") or obj.get("item") or obj.get("answer") or "")
            yield path, text, obj.get("location") or {}, kind, obj
        elif isinstance(obj, str):
            yield path, obj, {}, kind, {}

    for key in ("question", "design", "sample", "methods", "conclusion"):
        if key in notes:
            for item in emit(key, notes.get(key), key):
                yield item

    sample = notes.get("sample")
    if isinstance(sample, dict) and sample.get("setting_location"):
        yield "sample.setting", sample.get("setting") or "", sample["setting_location"], "sample", sample

    methods = notes.get("methods") or {}
    if isinstance(methods, dict):
        for key in ("conditions", "measurements"):
            for i, item in enumerate(methods.get(key) or []):
                for row in emit("methods.%s[%d]" % (key, i), item, key):
                    yield row
        if isinstance(methods.get("statistics"), dict):
            for row in emit("methods.statistics", methods["statistics"], "statistics"):
                yield row

    for i, item in enumerate(notes.get("results") or []):
        for row in emit("results[%d]" % i, item, "result"):
            yield row
    for i, item in enumerate(notes.get("limits") or []):
        for row in emit("limits[%d]" % i, item, "limit"):
            yield row
    for i, item in enumerate(notes.get("reuse") or []):
        for row in emit("reuse[%d]" % i, item, "reuse"):
            yield row
    for i, item in enumerate(notes.get("structure") or []):
        for row in emit("structure[%d]" % i, item, "structure"):
            yield row
    for i, item in enumerate(notes.get("tables_figures") or []):
        for row in emit("tables_figures[%d]" % i, item, "object"):
            yield row
    for i, item in enumerate(notes.get("conflicts") or []):
        if isinstance(item, dict):
            for side in ("abstract", "body"):
                for row in emit("conflicts[%d].%s" % (i, side), item.get(side) or {}, "conflict"):
                    yield row
    for i, item in enumerate(notes.get("answers") or []):
        for row in emit("answers[%d]" % i, item, "answer"):
            yield row


def get_path(data, path: str):
    """Resolve a dotted path like notes.results[0].text against a dict."""
    current = data
    for part in path.split("."):
        if not part:
            continue
        m = re.match(r"^([^\[]+)((?:\[\d+\])*)$", part)
        if not m:
            if isinstance(current, dict):
                current = current.get(part)
            else:
                return None
            continue
        name, indexes = m.group(1), m.group(2)
        if name:
            if not isinstance(current, dict):
                return None
            current = current.get(name)
        for idx in re.findall(r"\[(\d+)\]", indexes):
            if not isinstance(current, list):
                return None
            pos = int(idx)
            current = current[pos] if 0 <= pos < len(current) else None
    return current
