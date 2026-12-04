# -*- coding: utf-8 -*-
"""Read a case directory and get manuscript + bibliography into memory.

The platform contract is /input/case.json + /input/task.md, but the actual
file names and formats differ per case.  This module never assumes a name:
it reads case.json first, then falls back to content sniffing.
"""
from __future__ import annotations

import csv
import html
import io
import json
import os
import re
import subprocess
import zipfile
import zlib
from html.parser import HTMLParser

import common

TEXT_EXT = {".md", ".markdown", ".txt", ".text", ".rst"}
DOC_EXT = {".docx", ".doc", ".pdf", ".tex", ".html", ".htm"}
BIB_EXT = {".bib", ".ris", ".enw", ".nbib", ".ciw", ".csv", ".json"}

REF_HEADING_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*\*|__)?\s*(?:\d+(?:\.\d+)*[.、]?\s*|[一二三四五六七八九十]+[、.]?\s*)?"
    r"(参考文献|引用文献|文献列表|参考资料|参考书目|references?|bibliography|works\s+cited|literature\s+cited)"
    r"\s*(?:\*\*|__)?\s*[:：]?\s*$",
    re.I,
)

STYLE_WORDS = {
    "numeric": [
        "顺序编码", "顺序编号", "数字编码", "numeric", "numbered", "number-only",
        "vancouver", "gb/t 7714", "gb7714", "citation-sequence", "顺序编码制",
    ],
    "author_year": [
        "著者-出版年", "著者—出版年", "著者－出版年", "作者-出版年", "作者—出版年",
        "author-year", "author_year", "author year", "author-date", "authordate", "harvard",
        "apa", "著者出版年",
    ],
    "footnote": ["脚注", "footnote", "endnote"],
}

TARGET_WORDS = {
    "gb7714": ["gb/t 7714", "gb7714", "gb/t7714", "国标", "7714"],
    "apa7": ["apa 7", "apa7", "apa 第7", "apa第七", "apa (7", "apa(7"],
    "apa": ["apa"],
    "mla": ["mla"],
    "chicago": ["chicago", "芝加哥"],
    "vancouver": ["vancouver", "温哥华"],
}


class _HTMLText(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        if tag in self.BLOCK:
            self.parts.append("\n\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        if tag in self.BLOCK:
            self.parts.append("\n\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)

    def text(self):
        raw = "".join(self.parts)
        raw = re.sub(r"[ \t]+", " ", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


def docx_text(path):
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        if "word/document.xml" not in names:
            raise ValueError("docx_without_document_xml")
        xml = zf.read("word/document.xml").decode("utf-8", "replace")
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    xml = re.sub(r"<w:br[^>]*/>", "\n", xml)
    xml = re.sub(r"</w:p>", "\n\n", xml)
    xml = re.sub(r"</w:tc>", "\t", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    text = html.unescape(xml)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def pdf_text(path):
    """Try common local extractors.  Never invents text for a scanned page."""
    try:
        proc = subprocess.run(
            ["pdftotext", "-layout", path, "-"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, check=False,
        )
        if proc.returncode == 0:
            raw = proc.stdout.decode("utf-8", "replace")
            if raw.strip():
                return _add_pdf_pages(raw)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        import fitz  # type: ignore

        out = []
        with fitz.open(path) as doc:
            for i, page in enumerate(doc, 1):
                out.append("\n[[page:%d]]\n%s" % (i, page.get_text("text")))
        text = "".join(out)
        if text.strip():
            return text
    except Exception:
        pass
    try:
        import pdfplumber  # type: ignore

        out = []
        with pdfplumber.open(path) as doc:
            for i, page in enumerate(doc.pages, 1):
                out.append("\n[[page:%d]]\n%s" % (i, page.extract_text() or ""))
        text = "".join(out)
        if text.strip():
            return text
    except Exception:
        pass
    try:
        basic = _simple_pdf_text(path)
        if basic.strip():
            return basic
    except Exception:
        pass
    return ""


def _pdf_unescape(raw):
    out = bytearray()
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch != 92:  # backslash
            out.append(ch)
            i += 1
            continue
        i += 1
        if i >= len(raw):
            break
        c = raw[i]
        mapping = {110: 10, 114: 13, 116: 9, 98: 8, 102: 12,
                   40: 40, 41: 41, 92: 92}
        if c in mapping:
            out.append(mapping[c])
            i += 1
        elif 48 <= c <= 55:
            oct_digits = chr(c)
            i += 1
            for _ in range(2):
                if i < len(raw) and 48 <= raw[i] <= 55:
                    oct_digits += chr(raw[i])
                    i += 1
                else:
                    break
            out.append(int(oct_digits, 8) & 0xff)
        elif c in (10, 13):
            i += 1
            if c == 13 and i < len(raw) and raw[i] == 10:
                i += 1
        else:
            out.append(c)
            i += 1
    if out[:2] == b"\xfe\xff":
        return out[2:].decode("utf-16-be", "replace")
    if out[:3] == b"\xef\xbb\xbf":
        return out[3:].decode("utf-8", "replace")
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return out.decode("latin-1", "replace")


def _simple_pdf_text(path):
    """Best-effort stdlib fallback for simple, text-layer PDFs.

    It only reads Flate/raw content streams and literal/hex strings.  It never
    invents text for scanned pages; if no strings are found, callers still
    return cannot_determine.
    """
    with open(path, "rb") as fh:
        data = fh.read()
    chunks = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        raw = m.group(1)
        header = data[max(0, m.start() - 600):m.start()]
        if b"FlateDecode" in header:
            try:
                raw = zlib.decompress(raw)
            except Exception:
                continue
        elif b"ASCII85Decode" in header or b"LZWDecode" in header:
            continue
        try:
            content = raw.decode("latin-1")
        except Exception:
            continue
        if not re.search(r"(?:Tj|TJ|T\*|Td|TD)", content):
            continue
        parts = []
        token_re = re.compile(r"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>|T\*|Td|TD|BT|ET")
        for tm in token_re.finditer(content):
            tok = tm.group(0)
            if tok.startswith("("):
                parts.append(_pdf_unescape(tok[1:-1].encode("latin-1", "replace")))
            elif tok.startswith("<"):
                hx = re.sub(r"\s+", "", tok[1:-1])
                if len(hx) % 2:
                    hx += "0"
                try:
                    parts.append(_pdf_unescape(bytes.fromhex(hx)))
                except ValueError:
                    pass
            elif tok in ("T*", "Td", "TD", "ET"):
                parts.append("\n")
        text = "".join(parts)
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        if text:
            chunks.append(text)
    if not chunks:
        return ""
    return _add_pdf_pages("\n\f\n".join(chunks))


def _add_pdf_pages(raw):
    pages = raw.split("\f")
    out = []
    for i, page in enumerate(pages, 1):
        if page.strip() or i == 1:
            out.append("\n[[page:%d]]\n%s" % (i, page))
    return "".join(out)


def tex_text(path, base_dir):
    raw = common.read_text(path)
    raw = re.sub(r"(?<!\\)%.*", "", raw)
    m = re.search(r"\\begin\{document\}(.*?)\\end\{document\}", raw, re.S)
    body = m.group(1) if m else raw
    # The bibliography is parsed separately from the raw .tex file so
    # \bibitem keys stay available for \cite resolution.
    body = re.sub(r"\\begin\{thebibliography\}.*?\\end\{thebibliography\}",
                  "\n\n", body, flags=re.S)
    body = re.sub(r"\\(section|subsection|subsubsection)\*?\{([^{}]*)\}",
                  lambda x: "\n\n## %s\n\n" % x.group(2), body)
    for cmd in ("textbf", "textit", "emph", "underline", "textsuperscript", "textrm", "text"):
        body = re.sub(r"\\%s\{([^{}]*)\}" % cmd, r"\1", body)
    body = re.sub(r"\\(?:up)?cite[a-zA-Z]*\*?(?:\[[^\]]*\]){0,2}\{([^{}]+)\}",
                  r"@@CITE@@\1@@END@@", body)
    body = re.sub(r"\\(label|ref|eqref|footnote)\{[^{}]*\}", "", body)
    body = re.sub(r"\\(begin|end)\{[^{}]*\}", "\n\n", body)
    body = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?", "", body)
    body = body.replace("{", "").replace("}", "").replace("~", " ").replace("\\&", "&")
    body = re.sub(r"@@CITE@@(.*?)@@END@@", r"\\cite{\1}", body)
    body = re.sub(r"\n{3,}", "\n\n", body)
    return body.strip()


def tex_bibliography(path):
    raw = common.read_text(path)
    m = re.search(r"\\begin\{thebibliography\}.*?\\end\{thebibliography\}", raw, re.S)
    return m.group(0).strip() if m else ""


def html_text(path):
    parser = _HTMLText()
    parser.feed(common.read_text(path))
    return parser.text()


def extract_text(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in TEXT_EXT:
        return common.read_text(path)
    if ext == ".docx":
        return docx_text(path)
    if ext == ".pdf":
        return pdf_text(path)
    if ext == ".tex":
        return tex_text(path, os.path.dirname(path))
    if ext in (".html", ".htm"):
        return html_text(path)
    try:
        text = common.read_text(path)
    except OSError:
        return ""
    if text.count("\x00") > 5:
        return ""
    return text


def split_reference_section(text):
    """Return (body, references_text, heading).  The heading line is dropped."""
    lines = text.split("\n")
    hits = []
    for i, line in enumerate(lines):
        if REF_HEADING_RE.match(line) and len(line.strip()) <= 40:
            hits.append(i)
    if hits:
        i = hits[-1]
        body = "\n".join(lines[:i])
        refs = "\n".join(lines[i + 1:])
        return body.rstrip(), refs.strip(), lines[i].strip()
    numbered = []
    for i, line in enumerate(lines):
        if re.match(r"^\s*(?:[-*+]\s+)?(?:\[\d{1,4}\]|【\d{1,4}】|\d{1,4}[.、)]|（\d{1,4}）)\s*\S", line):
            numbered.append(i)
    if len(numbered) >= 3:
        runs = []
        start = numbered[0]
        prev = numbered[0]
        for n in numbered[1:]:
            if n - prev <= 4:
                prev = n
                continue
            runs.append((start, prev))
            start = prev = n
        runs.append((start, prev))
        a, b = max(runs, key=lambda r: r[1] - r[0])
        if b - a + 1 >= 3:
            body = "\n".join(lines[:a])
            refs = "\n".join(lines[a:b + 1])
            return body.rstrip(), refs.strip(), "(auto-detected numbered list)"
    return text, "", ""


def _style_from_text(text):
    low = (text or "").lower()
    scores = {}
    for key, words in STYLE_WORDS.items():
        scores[key] = sum(1 for w in words if w in low)
    best = max(scores, key=scores.get)
    return best if scores[best] else ""


def _target_from_text(text):
    low = (text or "").lower()
    best, best_len = "", 0
    for key, words in TARGET_WORDS.items():
        for w in words:
            if w in low and len(w) > best_len:
                best, best_len = key, len(w)
    return best


def _guess_bib_format(text, default="plain"):
    t = text or ""
    if re.search(r"^\s*@\w+\s*\{", t, re.M):
        return "bibtex"
    if re.search(r"^TY\s{2}-", t, re.M):
        return "ris"
    if re.search(r"^%[0A-Z]\s", t, re.M):
        return "endnote"
    if t.lstrip().startswith("{"):
        return "json"
    if t.lstrip().startswith("["):
        try:
            import json as _json
            _json.loads(t)
            return "json"
        except Exception:
            return default
    return default


def _candidate_score(path, text):
    ext = os.path.splitext(path)[1].lower()
    name = os.path.basename(path).lower()
    score = 0
    if re.match(r"(rubric|评分表|评分标准|merge_rules|format_spec|verify_policy|edit_note|instructions?|task|readme)", name):
        return -100
    if ext in (".docx", ".md", ".markdown", ".tex", ".pdf", ".txt", ".text", ".rst",
               ".html", ".htm"):
        score += 10
    if re.search(r"(manuscript|draft|paper|article|论文|稿件|正文|原稿)", os.path.basename(path), re.I):
        score += 15
    score += min(20, len(re.findall(r"\[\d{1,3}(?:\s*[-–,，]\s*\d{1,3})*\]", text or "")))
    score += min(10, len(text or "") // 5000)
    if REF_HEADING_RE.search((text or "")[:4000]):
        score += 2
    return score


def _bib_score(path, text):
    ext = os.path.splitext(path)[1].lower()
    name = os.path.basename(path).lower()
    if re.match(r"(rubric|评分表|评分标准|merge_rules|format_spec|verify_policy|edit_note|instructions?|task|readme|claims?)", name):
        return -100
    score = 0
    if ext in (".bib", ".ris", ".enw", ".nbib", ".ciw"):
        score += 40
    if ext == ".json":
        score += 12
        try:
            data = common.load_json(path)
            if isinstance(data, list) and data and isinstance(data[0], dict):
                keys = {k.lower() for k in data[0].keys()}
                if keys & {"doi", "title", "author", "authors", "journal", "container-title"}:
                    score += 25
            elif isinstance(data, dict):
                for k in ("references", "items", "records", "entries"):
                    if isinstance(data.get(k), list):
                        score += 25
                        break
        except Exception:
            score -= 20
    if ext == ".csv":
        score += 8
        first = (text or "").splitlines()[0] if (text or "").splitlines() else ""
        if re.search(r"(?i)\b(authors?|title|year|doi|container|journal)\b", first):
            score += 15
    if re.search(r"(ref|bib|reference|文献|参考文献|citation)", name):
        score += 20
    if re.search(r"^\s*@\w+\s*\{", text or "", re.M):
        score += 40
    if re.search(r"^TY\s{2}-", text or "", re.M):
        score += 40
    if re.search(r"^%[0A-Z]\s", text or "", re.M):
        score += 25
    if re.search(r"(?m)^\s*(?:[-*+]\s+)?\[\d{1,4}\]", text or ""):
        score += 15
    if re.search(r"\[(J|M|D|C|EB/OL)\]", text or ""):
        score += 18
    # APA plain lists have no marker; count year-parentheses entries.
    apa_starts = len(re.findall(
        r"(?m)^\s*[^\n]{2,100}?[（(](?:(?:18|19|20)\d{2}[a-z]?|n\.d\.)[）)]", text or ""))
    if apa_starts >= 1:
        score += 20
        if ext in (".txt", ".md", ".markdown"):
            score += 10
    if apa_starts >= 2:
        score += min(30, apa_starts * 10)
    if len(re.findall(r"https?://doi\.org/10\.", text or "")) >= 2:
        score += 8
    if REF_HEADING_RE.search((text or "")[:2000]):
        score += 5
    return score


def _resolve_input_path(input_dir, rel):
    rel = str(rel).replace("\\", "/").lstrip("/")
    candidates = [
        os.path.join(input_dir, rel),
        os.path.join(input_dir, "files", rel),
        os.path.join(input_dir, "input", rel),
        os.path.join(input_dir, os.path.basename(rel)),
    ]
    root = os.path.abspath(input_dir)
    for path in candidates:
        ap = os.path.abspath(path)
        if os.path.commonpath([root, ap]) != root:
            continue
        if os.path.isfile(ap):
            return ap
    return ""


def _inline_text(value):
    if not isinstance(value, str):
        return ""
    s = value.strip()
    if not s:
        return ""
    if "\n" in value or len(value) > 120 or value.lstrip().startswith("#"):
        return value
    base = s.rstrip("。！？.!? ")
    if len(s) > 80 and not re.search(r"\.(?:md|markdown|txt|text|docx?|pdf|tex|html?|json|csv)$", base, re.I):
        return value
    if re.search(r"(^@\w+\s*\{|^TY\s{2}-|^\[\^?\d+\]|^%[0A-Z]\s)", value, re.M):
        return value
    # A short single-line manuscript is still text, not a file name.  Accept
    # sentences with whitespace or CJK text and sentence punctuation; a path
    # such as "references.txt" normally has neither.
    if re.search(r"[。！？.!?]\s*$", s):
        base = s.rstrip("。！？.!? ")
        if not re.search(r"\.(?:md|markdown|txt|text|docx?|pdf|tex|html?|json|csv)$", base, re.I):
            return value
    if re.search(r"\[\d{1,4}(?:\s*[-–,，]\s*\d{1,4})*\]", s):
        return value
    if common.has_cjk(s) and len(s) >= 6 and not re.search(
            r"\.(?:md|markdown|txt|text|docx?|pdf|tex|html?|json|csv)$", base, re.I):
        return value
    if len(s) >= 20 and re.search(r"\s", s) and not re.search(
            r"\.(?:md|markdown|txt|text|docx?|pdf|tex|html?|json|csv)$", base, re.I):
        return value
    return ""


def _json_after_key(text, key):
    """Best-effort balanced JSON object after a key in task.md."""
    if not text:
        return None
    m = re.search(r'["\']?%s["\']?\s*[:：]\s*' % re.escape(key), text, re.I)
    if not m:
        return None
    start = text.find("{", m.end())
    if start < 0:
        return None
    depth = 0
    quote = None
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if quote:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                quote = None
            continue
        if ch in ('"', "'"):
            quote = ch
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except Exception:
                    return None
    return None

class Case:
    def __init__(self):
        self.case_id = "unknown"
        self.input_dir = ""
        self.case_json = {}
        self.task_text = ""
        self.manuscript_text = ""
        self.manuscript_path = ""
        self.bib_text = ""
        self.bib_path = ""
        self.bib_format = ""
        self.bib_records = []
        self.style_hint = ""
        self.target_hint = ""
        self.contract = {}
        self.warnings = []
        self.files = []
        self.heading = ""

    def display_path(self, path):
        if not path:
            return ""
        if path.startswith("("):
            return path
        return common.relpath(path, self.input_dir)

    def to_dict(self):
        return {
            "case_id": self.case_id,
            "manuscript": {"path": self.display_path(self.manuscript_path), "chars": len(self.manuscript_text)},
            "bibliography": {"path": self.display_path(self.bib_path), "format": self.bib_format},
            "style_hint": self.style_hint,
            "target_hint": self.target_hint,
            "warnings": list(self.warnings),
        }


def _contract_from_list(values):
    names = []
    for x in values:
        if isinstance(x, dict):
            x = x.get("path") or x.get("name") or x.get("filename") or x.get("field") or ""
        x = str(x).strip()
        if x:
            names.append(x)
    files = [x for x in names if re.search(r"\.[A-Za-z0-9]{1,8}$", x)]
    fields = [x for x in names if x not in files]
    return {"required_fields": fields, "required_files": files}


def _files_from_task(text):
    names = []
    for line in (text or "").splitlines():
        if not re.search(r"输出|生成|写入|保存|导出|output|write|save|export", line, re.I):
            continue
        for m in re.findall(r"(?<![\w/.-])([A-Za-z0-9_./-]+\.(?:md|markdown|txt|text|json|csv|bib|ris|enw|docx|html|htm))", line, re.I):
            name = m.strip().lstrip("./")
            if not name or name.lower() in ("case.json", "task.md", "input.json"):
                continue
            if name not in names:
                names.append(name)
    return names


def load_case(input_dir):
    case = Case()
    case.input_dir = os.path.abspath(input_dir)
    if not os.path.isdir(case.input_dir):
        case.warnings.append({"item": "input_dir", "why": "输入目录不存在", "next": "检查 /input 挂载"})
        return case

    case_json_path = os.path.join(case.input_dir, "case.json")
    if os.path.isfile(case_json_path):
        try:
            case.case_json = common.load_json(case_json_path) or {}
        except Exception as exc:
            case.warnings.append({"item": "case.json", "why": "JSON 解析失败: %s" % exc, "next": "按纯文本目录继续"})
            case.case_json = {}
    task_path = os.path.join(case.input_dir, "task.md")
    if os.path.isfile(task_path):
        case.task_text = common.read_text(task_path)
    else:
        for name in ("README.md", "task.txt", "instructions.md"):
            p = os.path.join(case.input_dir, name)
            if os.path.isfile(p):
                case.task_text = common.read_text(p)
                break
    cj = case.case_json if isinstance(case.case_json, dict) else {}
    if not case.task_text:
        for key in ("task", "instruction", "instructions", "prompt", "description"):
            value = cj.get(key)
            if isinstance(value, str) and value.strip():
                case.task_text = value
                break

    case.case_id = str(cj.get("case_id") or cj.get("caseId") or cj.get("id") or "unknown")
    case.contract = cj.get("output_contract") or {}
    if isinstance(case.contract, list):
        case.contract = _contract_from_list(case.contract)
    if isinstance(case.contract, str):
        try:
            parsed = json.loads(case.contract)
            case.contract = parsed if isinstance(parsed, dict) else {"raw": case.contract}
        except Exception:
            case.contract = {"raw": case.contract}
    if not isinstance(case.contract, dict):
        case.contract = {"raw": case.contract}
    if not case.contract and case.task_text:
        parsed_contract = _json_after_key(case.task_text, "output_contract")
        if isinstance(parsed_contract, dict):
            case.contract = parsed_contract
        elif isinstance(parsed_contract, list):
            case.contract = _contract_from_list(parsed_contract)
    elif case.task_text and not (isinstance(case.contract, dict) and
                                 (case.contract.get("required_fields") or
                                  case.contract.get("required_files") or
                                  case.contract.get("result_json"))):
        parsed_contract = _json_after_key(case.task_text, "output_contract")
        if isinstance(parsed_contract, dict):
            case.contract.update(parsed_contract)
    if isinstance(case.contract, dict) and not (case.contract.get("required_files") or
                                                case.contract.get("result_json")):
        files_from_task = _files_from_task(case.task_text)
        if files_from_task:
            case.contract["required_files"] = files_from_task
    if case.case_id in ("unknown", "") and case.task_text:
        cm = re.search(r'(?:case[\s_-]?id|案例(?:编号|ID))\s*[:：]\s*["\'`]?([A-Za-z0-9._-]+)',
                       case.task_text, re.I)
        if cm:
            case.case_id = cm.group(1).strip()

    style_sources = []
    target_sources = []
    for key in ("citation_style", "citation_system", "reference_style", "style",
                "bibliography_style"):
        value = cj.get(key)
        if isinstance(value, str):
            style_sources.append(value)
    for key in ("target_style", "target_format", "target", "format", "standard"):
        value = cj.get(key)
        if isinstance(value, str):
            target_sources.append(value)
    for key in ("constraints", "requirements", "notes"):
        value = cj.get(key)
        if isinstance(value, list):
            target_sources.extend(str(x) for x in value)
        elif isinstance(value, str):
            target_sources.append(value)
    case.style_hint = _style_from_text(" ".join(style_sources)) or _style_from_text(case.task_text)
    case.target_hint = _target_from_text(" ".join(target_sources)) or _target_from_text(case.task_text)

    manuscript_values = []
    for key in ("manuscript", "manuscript_text", "manuscript_content", "draft",
                "paper", "paper_text", "article", "article_text", "source",
                "body", "content", "text", "document", "manuscript_body"):
        if key in cj:
            manuscript_values.append(cj[key])
    bib_values = []
    for key in ("references", "reference", "bibliography", "bibliography_text",
                "reference_list", "reference_text", "references_text", "refs",
                "refs_text", "citations", "citation_data", "参考文献"):
        if key in cj:
            bib_values.append(cj[key])

    declared = []
    raw_inputs = cj.get("input_files") or cj.get("files") or cj.get("inputs")
    if isinstance(raw_inputs, dict):
        for key, value in raw_inputs.items():
            for one in common.as_list(value):
                if isinstance(one, str):
                    declared.append({"path": one, "role": str(key).lower().strip(), "type": ""})
                elif isinstance(one, dict):
                    declared.append({
                        "path": one.get("path") or one.get("file") or one.get("name") or one.get("filename") or "",
                        "role": str(one.get("role") or key).lower().strip(),
                        "type": str(one.get("type") or "").lower(),
                    })
    else:
        for item in common.as_list(raw_inputs):
            if isinstance(item, str):
                declared.append({"path": item, "role": ""})
            elif isinstance(item, dict):
                declared.append({
                    "path": item.get("path") or item.get("file") or item.get("name") or item.get("filename") or "",
                    "role": str(item.get("role") or item.get("kind") or "").lower().strip(),
                    "type": str(item.get("type") or "").lower(),
                })

    for item in declared:
        path = _resolve_input_path(case.input_dir, item["path"])
        if not path:
            case.warnings.append({"item": "input_file", "why": "case.json 声明的文件不存在: %s" % item["path"], "next": "检查挂载或改用目录扫描"})
            continue
        text = extract_text(path)
        case.files.append({"path": common.relpath(path, case.input_dir), "role": item["role"] or "declared", "chars": len(text)})
        role = item["role"]
        if role in ("manuscript", "draft", "paper", "article", "source", "main",
                    "document", "text", "body", "content", "正文", "稿件") or (
            not role and _candidate_score(path, text) >= 10 and
            _candidate_score(path, text) >= _bib_score(path, text)
        ):
            if not case.manuscript_text or len(text) > len(case.manuscript_text):
                case.manuscript_text, case.manuscript_path = text, path
        elif role in ("references", "reference", "bibliography", "refs", "bib", "bibtex",
                      "citation", "citations", "reference_list", "citation_data", "ref",
                      "文献", "文献表") or (
            not role and _bib_score(path, text) > _candidate_score(path, text)
        ):
            if not case.bib_text or _bib_score(path, text) > _bib_score(case.bib_path, case.bib_text):
                case.bib_text, case.bib_path = text, path
                case.bib_format = os.path.splitext(path)[1].lstrip(".").lower()

    for value in manuscript_values:
        if isinstance(value, str):
            inline = _inline_text(value)
            if inline:
                case.manuscript_text, case.manuscript_path = inline, "(case.json:manuscript)"
            else:
                path = _resolve_input_path(case.input_dir, value)
                if path:
                    case.manuscript_text = extract_text(path)
                    case.manuscript_path = path
                    case.files.append({"path": common.relpath(path, case.input_dir), "role": "manuscript", "chars": len(case.manuscript_text)})
        elif isinstance(value, dict) and (value.get("text") or value.get("content")):
            case.manuscript_text = str(value.get("text") or value.get("content"))
            case.manuscript_path = "(case.json:manuscript)"
        elif isinstance(value, dict) and value.get("path"):
            path = _resolve_input_path(case.input_dir, str(value["path"]))
            if path:
                case.manuscript_text = extract_text(path)
                case.manuscript_path = path
                case.files.append({"path": common.relpath(path, case.input_dir), "role": "manuscript", "chars": len(case.manuscript_text)})
        elif isinstance(value, list) and value and all(isinstance(x, str) for x in value):
            joined = "\n\n".join(x.strip() for x in value if x.strip())
            if joined:
                case.manuscript_text, case.manuscript_path = joined, "(case.json:manuscript)"

    for value in bib_values:
        if isinstance(value, list):
            if value and all(isinstance(x, str) for x in value):
                inline_parts = []
                file_parts = []
                for x in value:
                    x = x.strip()
                    if not x:
                        continue
                    inline = _inline_text(x)
                    if inline:
                        inline_parts.append(inline)
                        continue
                    path = _resolve_input_path(case.input_dir, x)
                    if path:
                        file_parts.append(extract_text(path))
                        if not case.bib_path:
                            case.bib_path = path
                        case.files.append({"path": common.relpath(path, case.input_dir),
                                           "role": "bibliography", "chars": len(file_parts[-1])})
                    else:
                        inline_parts.append(x)
                if file_parts or inline_parts:
                    case.bib_text = "\n\n".join([p for p in file_parts + inline_parts if p.strip()])
                    case.bib_path = case.bib_path or "(case.json:references)"
                    case.bib_format = _guess_bib_format(case.bib_text)
                    if file_parts and not inline_parts and case.bib_path and not case.bib_path.startswith("("):
                        ext = os.path.splitext(case.bib_path)[1].lstrip(".").lower()
                        if ext:
                            case.bib_format = ext
            else:
                case.bib_records = value
                case.bib_format = "json-records"
                case.bib_path = case.bib_path or "(case.json:references)"
        elif isinstance(value, dict):
            for key in ("entries", "items", "records", "references"):
                if isinstance(value.get(key), list):
                    case.bib_records = value[key]
                    case.bib_format = "json-records"
                    case.bib_path = case.bib_path or "(case.json:references)"
                    break
            else:
                inline_value = value.get("text") or value.get("content") or value.get("bibliography_text")
                if isinstance(inline_value, str) and inline_value.strip():
                    case.bib_text = inline_value
                    case.bib_path = case.bib_path or "(case.json:references)"
                    case.bib_format = _guess_bib_format(case.bib_text)
                elif value.get("title") or value.get("author") or value.get("authors"):
                    case.bib_records = [value]
                    case.bib_format = "json-records"
                    case.bib_path = case.bib_path or "(case.json:references)"
                elif value.get("path"):
                    path = _resolve_input_path(case.input_dir, str(value["path"]))
                    if path:
                        case.bib_text = extract_text(path)
                        case.bib_path = path
                        case.bib_format = os.path.splitext(path)[1].lstrip(".").lower()
                        case.files.append({"path": common.relpath(path, case.input_dir), "role": "bibliography", "chars": len(case.bib_text)})
        elif isinstance(value, str):
            inline = _inline_text(value)
            if inline:
                case.bib_text, case.bib_path = inline, "(case.json:references)"
                case.bib_format = _guess_bib_format(inline)
            else:
                path = _resolve_input_path(case.input_dir, value)
                if path:
                    case.bib_text = extract_text(path)
                    case.bib_path = path
                    case.files.append({"path": common.relpath(path, case.input_dir), "role": "bibliography", "chars": len(case.bib_text)})

    found = []
    for root, dirs, names in os.walk(case.input_dir):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
        for name in names:
            if name.lower() in ("case.json", "task.md"):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext not in TEXT_EXT | DOC_EXT | BIB_EXT:
                continue
            path = os.path.join(root, name)
            if os.path.getsize(path) > 20 * 1024 * 1024:
                continue
            found.append(path)

    scored = []
    for path in found:
        if case.manuscript_path and os.path.abspath(path) == os.path.abspath(case.manuscript_path):
            continue
        if case.bib_path and os.path.abspath(path) == os.path.abspath(case.bib_path):
            continue
        text = extract_text(path)
        if not text.strip():
            continue
        scored.append((_candidate_score(path, text), _bib_score(path, text), path, text))

    if not case.manuscript_text:
        manuscript_pool = [x for x in scored if not (x[1] >= 30 and x[0] < 20)]
        best = max(manuscript_pool, key=lambda x: x[0]) if manuscript_pool else None
        if best and best[0] >= 10:
            case.manuscript_text, case.manuscript_path = best[3], best[2]
            case.files.append({"path": common.relpath(best[2], case.input_dir), "role": "manuscript(auto)", "chars": len(best[3])})

    if not case.bib_text and not case.bib_records:
        best = max(scored, key=lambda x: x[1]) if scored else None
        if best and best[1] >= 30 and best[2] != case.manuscript_path:
            case.bib_text, case.bib_path = best[3], best[2]
            case.bib_format = os.path.splitext(best[2])[1].lstrip(".").lower()
            case.files.append({"path": common.relpath(best[2], case.input_dir), "role": "bibliography(auto)", "chars": len(best[3])})

    if case.manuscript_text:
        body, refs, heading = split_reference_section(case.manuscript_text)
        if refs:
            case.heading = heading
            # Always remove the in-manuscript reference section from the body;
            # a separate bibliography, when present, remains authoritative.
            case.manuscript_text = body
            if case.bib_text or case.bib_records:
                case.warnings.append({
                    "item": "duplicate_reference_section",
                    "why": "稿件内也有参考文献段（%s），已以独立文献库为准，未合并两者" % heading,
                    "next": "人工确认两处是否同一版本",
                })
            else:
                case.bib_text = refs
                case.bib_path = case.manuscript_path + "#references"
                case.bib_format = "plain"
        elif not case.manuscript_text.strip():
            case.warnings.append({"item": "manuscript", "why": "稿件正文为空", "next": "检查是否扫描件或加密文件"})

    if (case.manuscript_path and case.manuscript_path.lower().endswith(".tex")
            and not case.bib_text and not case.bib_records):
        tb = tex_bibliography(case.manuscript_path)
        if tb:
            case.bib_text = tb
            case.bib_path = case.manuscript_path + "#thebibliography"
            case.bib_format = "tex"
            case.files.append({"path": common.relpath(case.manuscript_path, case.input_dir) + "#thebibliography",
                               "role": "bibliography", "chars": len(tb)})

    if case.bib_text and (not case.bib_format or case.bib_format in ("txt", "text", "plain")):
        head = case.bib_text[:4000]
        if re.search(r"^\s*@\w+\s*\{", head, re.M):
            case.bib_format = "bibtex"
        elif re.search(r"^TY\s{2}-", head, re.M):
            case.bib_format = "ris"
        elif re.search(r"^%[0A-Z]\s", head, re.M):
            case.bib_format = "endnote"
        elif case.bib_path.lower().endswith(".json") or head.lstrip().startswith("{") or re.match(r"^\s*\[\s*[\{\"]", head):
            case.bib_format = "json"
        elif case.bib_path.lower().endswith(".csv"):
            case.bib_format = "csv"
        else:
            case.bib_format = "plain"

    if not case.case_id or case.case_id == "None":
        case.case_id = "unknown"
    return case
