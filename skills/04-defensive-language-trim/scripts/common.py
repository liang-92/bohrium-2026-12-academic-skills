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
import tempfile
import zipfile

TEXT_EXT = {".txt", ".md", ".markdown", ".tex", ".csv", ".tsv", ".json",
            ".yaml", ".yml", ".rtf"}
DOC_EXT = {".docx", ".pdf"}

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
                .replace("&gt;", ">").replace("&quot;", '"')
                .replace("&apos;", "'"))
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


def squash(text):
    """(flat, offsets): text with whitespace and soft line-break hyphens removed."""
    flat, offsets, i, n = [], [], 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "-" and i + 1 < n and text[i + 1] in "\n\r":
            i += 2                      # PDF 断词连字符：inflam-\nmatory
            continue
        if ch.isspace() or ch in "\u200b\u00ad\ufeff":
            i += 1
            continue
        flat.append(ch)
        offsets.append(i)
        i += 1
    return "".join(flat), offsets


def find_fragment(text, fragment):
    """Locate `fragment` in `text`, tolerating whitespace and PDF line breaks.

    Returns (start, end) in the original coordinates, or None. The first attempt
    is a whitespace-tolerant regex; if that fails (a word was wrapped across a
    line or a page, or a soft hyphen was inserted), the search is repeated on a
    whitespace-free copy and mapped back to original offsets.
    """
    fragment = (fragment or "").strip()
    if not fragment:
        return None
    m = flexible_pattern(fragment).search(text)
    if m:
        return m.start(), m.end()
    flat, offsets = squash(text)
    needle = squash(fragment)[0]
    if not needle:
        return None
    pos = flat.find(needle)
    if pos < 0:
        return None
    return offsets[pos], offsets[pos + len(needle) - 1] + 1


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
        if not isinstance(val, str) or len(val.strip()) < 40:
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


def _docx_selftest():
    """Exercise the stdlib-only DOCX branch with a real ZIP container."""
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body><w:p><w:r><w:t>第一段：样本 42 例。</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>A&amp;B &lt;test&gt;</w:t></w:r></w:p></w:body></w:document>'
    )
    fd, path = tempfile.mkstemp(suffix=".docx")
    os.close(fd)
    try:
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("word/document.xml", xml.encode("utf-8"))
        text, note = read_text(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    ok = ("第一段" in text and "42 例" in text and "A&B <test>" in text
          and note == "docx xml text")
    print("DOCX_SELFTEST %s | note=%s | text=%r" % ("pass" if ok else "fail", note, text))
    return 0 if ok else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_docx_selftest())
    print("common.py is a shared module; run with --selftest")

