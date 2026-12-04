# -*- coding: utf-8 -*-
"""Offline text utilities shared by the redundant-defense trimmer.

No third-party imports. Everything degrades to what Python's standard library
can do; unsupported binary formats are reported instead of guessed.
"""
import json
import os
import re
import sys
import hashlib
import zipfile

TEXT_EXT = {".txt", ".md", ".markdown", ".tex", ".csv", ".tsv", ".json",
            ".yaml", ".yml", ".rtf"}
DOC_EXT = {".docx", ".pdf"}


# ------------------------------------------------------- manuscript shaping
def as_text(value):
    """Coerce any scalar/None into a stripped string without raising."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "\n".join(as_text(v) for v in value if v is not None)
    if isinstance(value, dict):
        for key in ("text", "value", "content", "body"):
            if key in value:
                return as_text(value[key])
        return ""
    return str(value)


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, dict):
        return [value]
    return []


def paragraphs_of(value):
    """Paragraphs may arrive as list, single string, or dict of lines."""
    items = as_list(value)
    out = []
    for it in items:
        txt = as_text(it)
        if not txt.strip():
            continue
        out.append(txt.strip())
    if not out:
        raw = as_text(value)
        out = [p.strip() for p in raw.split("\n\n") if p.strip()]
    return out


def parse_reference_line(raw, idx=1):
    """Split a one-line reference into id/authors/year/title/journal/doi.

    Handles the three shapes that actually show up: '[1] A B. 2020. Title. J',
    '1. A B (2020). Title. J, 12(3):45.' and bare 'A B. Title. J. 2020'.
    """
    text = as_text(raw).strip()
    rec = {"id": str(idx), "authors": "", "year": "", "title": "",
           "journal": "", "doi": "", "raw": text}
    if not text:
        return rec
    m = re.match(r"^\s*[\[\(]?(\d{1,3})[\]\)]?\s*[.、)]?\s+", text)
    if m:
        rec["id"] = m.group(1)
        text = text[m.end():].strip()
    dm = re.search(r"\b(10\.\d{4,9}/[^\s,;]+)", text)
    if dm:
        rec["doi"] = dm.group(1).rstrip(".")
    # GB/T 7714: 作者. 标题[J]. 期刊, 2020, 12(3): 45-50.  Year comes *after* the
    # journal here, so the author-year branch below would swallow the title into
    # "authors". Parse the explicit [J]/[M]/[D] shape first.
    gb = re.match(
        r"^(?P<authors>.+?)[.。]\s*(?P<title>.+?)\s*"
        r"\[\s*(?P<kind>[A-Z]{1,2}(?:/[A-Z]{2})?)\s*\][.。]?\s*"
        r"(?P<rest>.+)$", text)
    if gb and gb.group("rest").strip():
        rec["authors"] = re.sub(r"\s+", " ", gb.group("authors")).strip(" .,，、")
        rec["title"] = gb.group("title").strip(" .,，、")
        rec["kind"] = gb.group("kind").split("/")[0]
        rest = gb.group("rest").strip()
        ym = re.search(r"\b((?:19|20)\d{2})\b", rest)
        if ym:
            rec["year"] = ym.group(1)
            rec["journal"] = rest[:ym.start()].strip(" .,，、;；:")
            after = rest[ym.end():].strip(" .,，、;；")
            vm = re.match(r"[,，]?\s*(\d+)\s*(?:\((\d+)\))?\s*"
                          r"(?::\s*([0-9\-–—]+))?", after)
            if vm:
                rec["volume"] = vm.group(1)
                rec["issue"] = vm.group(2) or ""
                rec["pages"] = (vm.group(3) or "").replace("–", "-")
        else:
            rec["journal"] = rest.strip(" .,，、")
        return rec
    # APA/Vancouver 常见尾置年份：Authors. Title. Journal. 2020;12(3):145-152.
    # 年份在最后，若走下面的通用分支，作者段会把标题和期刊一起吞掉。
    apa = re.match(
        r"^(?P<head>.+?)[.。]\s*(?P<year>(?:19|20)\d{2})\s*"
        r"(?:[;,]?\s*(?P<vol>\d+)\s*(?:\((?P<iss>\d+)\))?\s*"
        r"(?::\s*(?P<pages>[0-9\-–—]+))?)?\s*[.。]?\s*$", text)
    if apa:
        head = apa.group("head").strip(" .。")
        segs = [s.strip() for s in re.split(r"(?<=[.。])\s+", head)
                if s.strip()]
        if len(segs) >= 2:
            rec["authors"] = segs[0].strip(" .,，、")
            rec["title"] = segs[1].strip(" .,，、")
            rec["journal"] = re.sub(
                r"\s+", " ", " ".join(segs[2:])).strip(" .,，、") if len(segs) > 2 else ""
            rec["year"] = apa.group("year")
            rec["volume"] = apa.group("vol") or ""
            rec["issue"] = apa.group("iss") or ""
            rec["pages"] = (apa.group("pages") or "").replace("–", "-")
            return rec
    years = re.findall(r"\b(19|20)\d{2}\b", text)
    ym = re.search(r"\b((?:19|20)\d{2})\b", text)
    if ym:
        rec["year"] = ym.group(1)
        head = text[:ym.start()].strip(" .(（,;")
        tail = text[ym.end():].strip(" ).）,;")
        rec["authors"] = re.sub(r"\s+", " ", head).strip(" .")
        tail = re.sub(r"^[.、,;:]\s*", "", tail)
        parts = [p.strip() for p in re.split(r"(?<=[.。])\s+", tail) if p.strip()]
        if len(parts) >= 2:
            rec["title"] = parts[0].rstrip(".。")
            rec["journal"] = re.sub(r"\s+", " ", " ".join(parts[1:])).strip()
        elif parts:
            rec["title"] = parts[0].rstrip(".。")
    if not rec["title"]:
        parts = [p.strip() for p in re.split(r"(?<=[.。])\s+", text) if p.strip()]
        if len(parts) >= 3:
            rec["authors"], rec["title"] = parts[0], parts[1].rstrip(".。")
            rec["journal"] = " ".join(parts[2:])
        elif parts:
            rec["title"] = parts[0].rstrip(".。")
    if rec["authors"].lower().startswith(("et al", "and ")):
        rec["authors"] = rec["authors"]
    return rec


EXTRA_KEEP = re.compile(
    r"(?i)^(?:title|abstract|summary|keywords?)_(?:en|zh|fr|de|ja|ko|ru|es)$|"
    r"^(?:glossary|keywords|highlights|abbreviations|declarations|"
    r"data_availability|funding|acknowledg(?:e)?ments?|author_contributions|"
    r"conflict_of_interest|ethics_statement)$")


def normalize_manuscript(ms):
    """Return a manuscript dict whose fields have the documented types.

    Model-written JSON sometimes uses a bare string where a list is expected,
    or null where an object is expected. Coercing once here keeps every
    downstream checker from crashing on shape instead of judging content.
    """
    ms = ms if isinstance(ms, dict) else {}
    sections = []
    raw_sections = ms.get("sections")
    if isinstance(raw_sections, dict):
        raw_sections = [{"heading": k, "paragraphs": v}
                        for k, v in raw_sections.items()]
    for item in as_list(raw_sections):
        if isinstance(item, str):
            lines = [ln for ln in item.split("\n") if ln.strip()]
            heading = ""
            if lines and len(lines[0]) <= 40:
                heading, lines = lines[0].strip(" #"), lines[1:]
            sections.append({"heading": heading, "paragraphs": lines})
            continue
        if not isinstance(item, dict):
            continue
        heading = as_text(item.get("heading") or item.get("title") or
                          item.get("name") or item.get("section")).strip()
        paras = item.get("paragraphs")
        if paras is None:
            paras = (item.get("body") or item.get("text") or
                     item.get("content") or item.get("lines"))
        sections.append({"heading": heading, "paragraphs": paragraphs_of(paras)})

    def norm_items(key, id_keys):
        out = []
        for i, it in enumerate(as_list(ms.get(key)), 1):
            if isinstance(it, str):
                out.append({"id": id_keys[0] % i, "caption": it,
                            "source": "", "_string": True})
                continue
            if not isinstance(it, dict):
                continue
            did = ""
            for k in ("id", "label", "name", "number"):
                if it.get(k) not in (None, ""):
                    did = as_text(it.get(k)).strip()
                    break
            out.append({"id": did or (id_keys[0] % i),
                        "caption": as_text(it.get("caption") or it.get("title") or
                                           it.get("note") or it.get("text")).strip(),
                        "source": as_text(it.get("source") or it.get("file")).strip()})
        return out

    refs = []
    for i, it in enumerate(as_list(ms.get("references")), 1):
        if isinstance(it, str):
            refs.append(parse_reference_line(it, i))
            continue
        if not isinstance(it, dict):
            continue
        refs.append({
            "id": as_text(it.get("id") or it.get("label") or
                          it.get("number")).strip(" []") or str(i),
            "authors": as_text(it.get("authors") or it.get("author")),
            "year": as_text(it.get("year")),
            "title": as_text(it.get("title") or it.get("name")),
            "journal": as_text(it.get("journal") or it.get("venue") or
                               it.get("source_title")),
            "doi": as_text(it.get("doi")),
            "raw": as_text(it.get("raw")),
        })

    lims = [as_text(x).strip() for x in as_list(ms.get("limitations")) if as_text(x).strip()]
    norm = {
        "case_id": as_text(ms.get("case_id")),
        "title": as_text(ms.get("title")).strip(),
        "abstract": as_text(ms.get("abstract")).strip(),
        "sections": sections,
        "figures": norm_items("figures", ("Fig. %d",)),
        "tables": norm_items("tables", ("Table %d",)),
        "references": refs,
        "limitations": lims,
    }
    for key, val in ms.items():
        if key in norm or not EXTRA_KEEP.match(str(key)):
            continue
        norm[key] = val          # 双语摘要、术语表、声明字段：原样透传
    return norm

# ---------------------------------------------------------------- file IO
def read_text(path):
    """Return (text, note). note explains any degradation."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        return _read_docx(path)
    if ext == ".pdf":
        return _read_pdf(path)
    try:
        raw = open(path, "rb").read()
    except OSError as exc:
        return "", "unreadable: %s" % exc
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), "decoded as %s" % enc
        except UnicodeDecodeError:
            continue
    return "", "undecodable bytes"


def _read_docx(path):
    try:
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("word/document.xml").decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001 - degrade with a reason
        return "", "docx read failed: %s" % exc
    xml = xml.replace("</w:p>", "\n").replace("<w:tab/>", "\t")
    xml = re.sub(r"<w:br[^>]*/>", "\n", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    text = (text.replace("&amp;", "&").replace("&lt;", "<")
                .replace("&gt;", ">").replace("&quot;", '"'))
    return text, "docx xml text"


def _pdf_pypdf(mod, path):
    reader = mod.PdfReader(path)
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _pdf_fitz(mod, path):
    with mod.open(path) as doc:
        return "\n".join(page.get_text("text") for page in doc)


def _pdf_miner(mod, path):
    return mod.extract_text(path) or ""


PDF_READERS = (("pypdf", _pdf_pypdf), ("PyPDF2", _pdf_pypdf),
               ("pymupdf", _pdf_fitz), ("fitz", _pdf_fitz),
               ("pdfminer.high_level", _pdf_miner))


def _read_pdf(path):
    """Try the CLI first, then any importable Python parser; never guess text."""
    import shutil
    import subprocess
    exe = shutil.which("pdftotext")
    if exe:
        try:
            out = subprocess.run([exe, "-layout", path, "-"], capture_output=True,
                                 timeout=60)
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.decode("utf-8", "replace"), "pdftotext -layout"
        except Exception:  # noqa: BLE001 - fall through to python parsers
            pass
    import importlib
    for name, reader in PDF_READERS:
        try:
            mod = importlib.import_module(name)
        except Exception:  # noqa: BLE001 - optional dependency
            continue
        try:
            text = reader(mod, path)
        except Exception:  # noqa: BLE001 - parser-specific failure
            continue
        if text and text.strip():
            return text, "python %s" % name
    return "", ("pdf unreadable: 无文本层或本机没有 pdftotext/pypdf/fitz/pdfminer，"
                "该文件按缺失处理")


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    return path


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001
        return default


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- text shape
def canon(text):
    """Whitespace-normalised form used for substring checks and diffs."""
    text = text.replace("\u3000", " ").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return text.strip()


def flexible_pattern(fragment):
    """Regex that tolerates line breaks / spacing inside a quoted fragment."""
    parts = [re.escape(p) for p in re.split(r"\s+", fragment.strip()) if p]
    return re.compile(r"\s+".join(parts))


def split_paragraphs(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", text)
    if len(blocks) <= 1:
        lines = text.split("\n")
        blocks = [b for b in lines if b.strip()]
    return [b.strip() for b in blocks if b.strip()]


_ABBREV = ("e.g", "i.e", "et al", "Fig", "Figs", "Eq", "Eqs", "vs", "No",
           "Dr", "Prof", "Ref", "Refs", "approx", "ca", "cf", "Suppl")


def split_sentences(paragraph):
    """Sentence splitter that keeps the terminator and survives decimals."""
    out, buf, i = [], [], 0
    n = len(paragraph)
    while i < n:
        ch = paragraph[i]
        buf.append(ch)
        if ch in "\u3002\uff01\uff1f":          # 。！？
            out.append("".join(buf)); buf = []
        elif ch in "!?":
            nxt = paragraph[i + 1] if i + 1 < n else " "
            if nxt in " \n\t" or nxt == "":
                out.append("".join(buf)); buf = []
        elif ch == ".":
            nxt = paragraph[i + 1] if i + 1 < n else " "
            prev_word = "".join(buf[-12:])
            is_abbrev = any(prev_word.rstrip(".").endswith(a) for a in _ABBREV)
            is_decimal = i > 0 and paragraph[i - 1].isdigit() and nxt.isdigit()
            if (nxt in " \n\t" or i + 1 == n) and not is_abbrev and not is_decimal:
                out.append("".join(buf)); buf = []
        i += 1
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return [s.strip() for s in out if s.strip()]


def sentence_map(text):
    """Return [{pid, sid, location, text, start, end}] with absolute offsets."""
    rows, cursor = [], 0
    for pi, para in enumerate(split_paragraphs(text), 1):
        pos = text.find(para, cursor)
        if pos < 0:
            pos = cursor
        cursor = pos + len(para)
        sents = split_sentences(para)
        offset = pos
        for si, sent in enumerate(sents, 1):
            s_pos = text.find(sent, offset)
            if s_pos < 0:
                s_pos = offset
            offset = s_pos + len(sent)
            rows.append({"pid": pi, "sid": si, "location": "P%d.S%d" % (pi, si),
                         "text": sent, "start": s_pos, "end": s_pos + len(sent)})
    return rows


# ---------------------------------------------------------------- case input
def find_case(input_dir):
    for name in ("case.json", "input.json", "task.json"):
        p = os.path.join(input_dir, name)
        if os.path.isfile(p):
            return p
    try:
        for name in sorted(os.listdir(input_dir)):
            if name.lower().startswith("case") and name.lower().endswith(".json"):
                return os.path.join(input_dir, name)
    except OSError:
        pass
    return None


def flatten(obj, path="", depth=0):
    """Yield (dotted_path, value) for every leaf; protects against cycles."""
    if depth > 8:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from flatten(v, "%s.%s" % (path, k) if path else str(k), depth + 1)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from flatten(v, "%s[%d]" % (path, i), depth + 1)
    else:
        yield path, obj


DRAFT_KEY = re.compile(r"(draft|manuscript|original|discussion|正文|原稿|原文|"
                       r"revision|revise|text|body|content)", re.I)


def pick_text_from_case(case):
    """Heuristic: the longest prose-like string under a draft-ish key."""
    best, best_score = None, 0
    for path, val in flatten(case):
        if not isinstance(val, str) or len(val) < 120:
            continue
        prose = len(re.findall(r"[\u4e00-\u9fff]", val)) + len(val.split())
        key_bonus = 3.0 if DRAFT_KEY.search(path) else 0.0
        penalty = 2.0 if re.search(r"(instruction|requirement|rubric|contract|"
                                   r"requirement|说明|要求)", path, re.I) else 0.0
        score = key_bonus + prose / 400.0 - penalty
        if score > best_score:
            best, best_score = (path, val), score
    return best


LIST_MARK = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+|\u2022\s+)")


def clean_block(text):
    text = text.strip()
    text = re.sub(r"^#{1,6}\s*", "", text)
    text = LIST_MARK.sub("", text)
    return text.strip()


def list_text_files(root):
    rows = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".git")
                       and not d.startswith("__")]
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            p = os.path.join(dirpath, name)
            ext = os.path.splitext(name)[1].lower()
            if ext not in TEXT_EXT and ext not in DOC_EXT:
                continue
            try:
                size = os.path.getsize(p)
            except OSError:
                continue
            if size > 2 * 1024 * 1024:
                continue
            rows.append(p)
    return rows


def rel_of(path, root):
    return os.path.relpath(path, root).replace(os.sep, "/")


def classify_role(rel, text):
    low = rel.lower()
    if re.search(r"(task\.md|readme|instruction|requirement|编辑要求|要求)", low):
        return "requirements"
    if re.search(r"(draft|manuscript|original|原稿|正文|discussion)", low):
        return "draft"
    if re.search(r"(record|log|note|experiment|记录|日志|数据|data)", low):
        return "record"
    if re.search(r"(ref|bib|citation|文献)", low):
        return "reference"
    if len(text) > 0 and re.search(r"(methods?|结果|讨论|discussion)", text[:400], re.I):
        return "paper"
    return "other"
