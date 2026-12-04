#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""normalize.py — 标识符、标题、作者、年份、来源的规范化。

只做字符串层面的确定性变换，不做任何检索或推断。
被 dedupe.py / coverage.py / run.py 共同调用，也可单独当小工具用：

  python scripts/normalize.py --doi "https://doi.org/10.1000/ABC.1"
  python scripts/normalize.py --title "A  Study of <i>X</i>: 2020"
"""

import argparse
import difflib
import html
import re
import sys
import unicodedata

DOI_RE = re.compile(r"10\.\d{1,9}/[^\s\"'<>]+", re.I)
TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
YEAR_RE = re.compile(r"(?:19|20)\d{2}")

DOI_PREFIXES = (
    "https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/",
    "https://www.doi.org/", "http://www.doi.org/", "doi.org/", "doi:", "DOI:", "Doi:",
)

STOPWORDS = {
    "a", "an", "the", "of", "for", "and", "or", "in", "on", "at", "to", "with", "by",
    "from", "as", "is", "are", "be", "been", "was", "were", "this", "that", "these",
    "those", "we", "our", "their", "its", "it", "using", "based", "study", "analysis",
    "effect", "effects", "new", "novel", "toward", "towards", "via", "into", "between",
    "among", "under", "over", "after", "before", "during", "can", "may", "has", "have",
    "not", "but", "also", "such", "than", "then", "there", "which", "who", "what",
}

# 检索式里的字段限定前缀：既用于统计“字段作用域”，也用于剔除后取词
FIELD_PREFIX_RE = re.compile(
    r"\b(TI|TITLE|AB|ABSTRACT|AU|AUTHOR|AUTH|KW|KEYWORDS?|TITLE-ABS-KEY|ALL|TS|SU|SUBJECT)\s*[:=]\s*",
    re.I,
)
BOOL_RE = re.compile(r"\b(AND|OR|NOT|NEAR|NAND)\b", re.I)

SOURCE_ALIASES = {
    "crossref": "crossref", "cross-ref": "crossref", "cr": "crossref",
    "europepmc": "europepmc", "europe-pmc": "europepmc", "epmc": "europepmc",
    "pmc": "europepmc", "pubmed": "europepmc",
    "publisher": "publisher", "publisher-site": "publisher", "site": "publisher",
    "elsevier": "publisher", "springer": "publisher", "wiley": "publisher",
    "taylor": "publisher", "sage": "publisher", "acs": "publisher", "rsc": "publisher",
    "ieee": "publisher", "acm": "publisher", "web": "publisher", "local": "publisher",
}

LANG_ALIASES = {
    "eng": "en", "en": "en", "english": "en",
    "chi": "zh", "zho": "zh", "zh": "zh", "chinese": "zh",
    "ger": "de", "deu": "de", "de": "de", "german": "de",
    "fre": "fr", "fra": "fr", "fr": "fr", "french": "fr",
    "jpn": "ja", "ja": "ja", "japanese": "ja",
    "rus": "ru", "ru": "ru", "russian": "ru",
}


# ------------------------------------------------------------------ DOI

def norm_doi(value):
    """DOI 规范化：去 URL/doi: 前缀、去尾随标点、统一小写。

    返回 None 表示“看起来不是 DOI”，绝不把别的东西硬凑成 DOI。
    """
    if value is None:
        return None
    s = html.unescape(str(value)).strip()
    if not s:
        return None
    low = s.lower()
    for p in DOI_PREFIXES:
        if low.startswith(p.lower()):
            s = s[len(p):]
            low = s.lower()
            break
    s = s.strip().strip("<>\"'")
    m = DOI_RE.search(s)
    if not m:
        return None
    doi = m.group(0).rstrip(".,;:)]}》”’")
    if "%" in doi:
        try:
            from urllib.parse import unquote
            doi = unquote(doi)
        except Exception:
            pass
    if len(doi) < 6 or "/" not in doi:
        return None
    return doi.lower()


def doi_suffix(doi):
    """DOI 后缀（前缀之后），用于跨注册机构比对时的宽松线索。"""
    d = norm_doi(doi)
    if not d:
        return None
    return d.split("/", 1)[1]


# ------------------------------------------------------------------ 标题

def norm_title(value):
    """标题规范化：去 HTML/JATS 标签、反转义、NFKC、小写、去标点、压缩空白。

    保留 CJK 字符与字母数字，其余（标点、引号、破折号）全部丢弃，
    这样 “CsPbBr3 Nanocrystals: A Study” 与 “CsPbBr3 nanocrystals — a study” 会相等。
    """
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ""
    s = html.unescape(str(value))
    s = TAG_RE.sub(" ", s)
    s = unicodedata.normalize("NFKC", s)
    s = s.lower()
    out = []
    for ch in s:
        if ch.isalnum() or CJK_RE.match(ch):
            out.append(ch)
        elif ch in "&+":
            out.append(" ")
        else:
            out.append(" ")
    s = "".join(out)
    return WS_RE.sub(" ", s).strip()


def title_tokens(value):
    """标题实词集合（去停用词、去单字母）。用于覆盖率与相似度。"""
    s = norm_title(value)
    toks = []
    for t in s.split():
        if len(t) < 2 and not CJK_RE.match(t):
            continue
        if t in STOPWORDS:
            continue
        toks.append(t)
    return toks


def title_similarity(a, b):
    """标题相似度：token Jaccard 与字符序列相似度的加权组合（0–1）。

    纯字符相似度对换词太敏感，纯 Jaccard 对词形变化太敏感，两者混合更稳。
    """
    na, nb = norm_title(a), norm_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ta, tb = set(title_tokens(a)), set(title_tokens(b))
    jac = len(ta & tb) / len(ta | tb) if (ta | tb) else 0.0
    seq = difflib.SequenceMatcher(None, na, nb).ratio()
    if len(na) < 12 or len(nb) < 12:
        return round(max(jac, seq), 4)
    return round(0.6 * jac + 0.4 * seq, 4)


# ------------------------------------------------------------------ 作者

_SUFFIX = {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv"}
_PARTICLES = {"van", "von", "der", "den", "de", "del", "della", "da", "di", "la", "le", "du"}


def surname(name):
    """取第一作者姓氏：支持 'Family, Given'、'Given Family'、带 Jr./III 与复姓粒子。"""
    if name is None:
        return ""
    if isinstance(name, dict):
        fam = name.get("family") or name.get("surname") or name.get("last") \
            or name.get("lastName") or ""
        if fam:
            return _clean_surname(fam)
        name = name.get("fullName") or name.get("name") or name.get("literal") \
            or f"{name.get('firstName', '')} {name.get('lastName', '')}".strip()
    s = html.unescape(str(name)).strip()
    if not s:
        return ""
    if "," in s:
        fam = s.split(",", 1)[0].strip()
        return _clean_surname(fam)
    parts = s.split()
    if not parts:
        return ""
    while len(parts) > 1 and parts[-1].lower().strip(".") in _SUFFIX:
        parts.pop()
    if not parts:
        return ""
    # 形如 "Protesescu L" / "Smith JA"：末段是名缩写，姓氏在前
    j = len(parts) - 1
    initials = 0
    while j >= 1 and re.fullmatch(r"[A-Z]{1,3}\.?", parts[j]):
        initials += 1
        j -= 1
    if initials:
        return _clean_surname(" ".join(parts[:j + 1]))
    # 复姓：van der Waals / de la Cruz
    i = len(parts) - 1
    while i - 1 >= 0 and parts[i - 1].lower() in _PARTICLES:
        i -= 1
    fam = " ".join(parts[i:])
    return _clean_surname(fam)


def _clean_surname(s):
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"[\*†‡§¶#\d]+", "", s)      # 去上标数字与符号
    s = re.sub(r"\s+", " ", s).strip(" .,;")
    return s.lower()


def first_author(rec):
    """从记录里取第一作者，返回 (姓氏, 原始串)。"""
    for key in ("authors", "author", "creators", "authorList", "author_list"):
        v = rec.get(key)
        if not v:
            continue
        if isinstance(v, dict):
            if any(k in v for k in ("family", "lastName", "name", "fullName", "literal")):
                nm = (v.get("name") or v.get("literal") or v.get("fullName")
                      or f"{v.get('given', '')} {v.get('family', '')}".strip())
                return surname(nm), nm
            v = v.get("author") or v.get("authors") or v.get("creator") or []
        if isinstance(v, str):
            # EuropePMC 的 authorString: "Smith J, Doe A, ..."
            first = v.split(",")[0].strip()
            return surname(first), first
        if isinstance(v, list) and v:
            first = v[0]
            if isinstance(first, dict):
                return surname(first), (first.get("name") or first.get("literal")
                                        or first.get("fullName")
                                        or f"{first.get('firstName', '')} {first.get('lastName', '')}".strip()
                                        or f"{first.get('given', '')} {first.get('family', '')}".strip())
            return surname(str(first)), str(first)
    for key in ("first_author", "firstAuthor", "authorString"):
        v = rec.get(key)
        if isinstance(v, str) and v.strip():
            return surname(v.split(",")[0]), v.split(",")[0]
    return "", ""


def author_names(rec):
    """返回作者名列表（尽量保留原串），用于完整性评分与展示。"""
    for key in ("authors", "author", "creators", "authorList", "author_list"):
        v = rec.get(key)
        if not v:
            continue
        if isinstance(v, dict):
            if any(k in v for k in ("family", "lastName", "name", "fullName", "literal")):
                nm = (v.get("name") or v.get("literal") or v.get("fullName")
                      or f"{v.get('firstName', '')} {v.get('lastName', '')}".strip()
                      or f"{v.get('given', '')} {v.get('family', '')}".strip())
                return [nm] if nm else []
            v = v.get("author") or v.get("authors") or v.get("creator") or []
        if isinstance(v, str):
            return [x.strip() for x in v.split(",") if x.strip()]
        out = []
        for a in v[:30]:
            if isinstance(a, dict):
                nm = a.get("name") or a.get("literal") or a.get("fullName")
                if not nm:
                    nm = f"{a.get('firstName', '')} {a.get('lastName', '')}".strip()
                if not nm:
                    nm = f"{a.get('given', '')} {a.get('family', '')}".strip()
                if nm:
                    out.append(nm)
            elif a:
                out.append(str(a))
        return out
    return []


# ------------------------------------------------------------------ 年份/来源/语言

def norm_year(value):
    """从任意形态里取四位年份；取不到返回 None（不猜）。"""
    if value is None:
        return None
    if isinstance(value, int):
        return value if 1800 <= value <= 2100 else None
    if isinstance(value, (list, tuple)) and value:
        for v in value:
            y = norm_year(v)
            if y:
                return y
        return None
    if isinstance(value, dict):
        for k in ("year", "value", "date-parts", "date_parts"):
            if k in value:
                y = norm_year(value[k])
                if y:
                    return y
        return None
    m = YEAR_RE.search(str(value))
    return int(m.group(0)) if m else None


def record_year(rec):
    """按常见字段顺序取出版年。"""
    for k in ("year", "pubYear", "pub_year", "publication_year", "issued", "published",
              "date", "publicationDate", "published-print", "published-online", "created"):
        if k in rec and rec[k] not in (None, "", []):
            y = norm_year(rec[k])
            if y:
                return y
    return None


def norm_source(value):
    """把来源名映射到 crossref / europepmc / publisher 三类。"""
    if not value:
        return "unknown"
    s = str(value).strip().lower()
    for k, v in SOURCE_ALIASES.items():
        if k == s or k in s:
            return v
    return "unknown"


def norm_status(value):
    """统一参考记录状态：retracted / withdrawn / unavailable / active。"""
    s = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not s:
        return "active"
    if "retract" in s:
        return "retracted"
    if "withdraw" in s:
        return "withdrawn"
    if "unavailable" in s or "not_available" in s or "no_fulltext" in s \
            or "fulltext_missing" in s:
        return "unavailable"
    return s


def norm_lang(value):
    if not value:
        return None
    s = str(value).strip().lower()
    if s in LANG_ALIASES:
        return LANG_ALIASES[s]
    for k, v in LANG_ALIASES.items():
        if len(k) > 2 and k in s:
            return v
    return s[:2] if len(s) >= 2 else None


def norm_venue(value):
    if value is None:
        return ""
    if isinstance(value, list):
        value = value[0] if value else ""
    s = html.unescape(str(value))
    s = TAG_RE.sub(" ", s)
    s = unicodedata.normalize("NFKC", s).lower()
    s = re.sub(r"^the\s+", "", s)
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", s)
    return WS_RE.sub(" ", s).strip()


# ------------------------------------------------------------------ 检索式

def query_terms(q):
    """从检索式里取“实词”，去掉字段前缀、布尔词、通配符、引号。"""
    s = str(q or "")
    s = FIELD_PREFIX_RE.sub(" ", s)
    s = BOOL_RE.sub(" ", s)
    s = re.sub(r"[*?~^\"'()\[\]{}]", " ", s)
    s = re.sub(r"\b\d{4}(?:-\d{4})?\b", " ", s)  # 年份不是主题词
    toks = []
    for t in re.split(r"[^0-9A-Za-z\u4e00-\u9fff\-]+", s):
        t = t.strip("-").lower()
        if len(t) < 2 and not CJK_RE.match(t):
            continue
        if t in STOPWORDS:
            continue
        toks.append(t)
    return toks


def query_field_scope(q):
    """识别检索式的字段作用域：title / abstract / all。"""
    s = str(q or "")
    fields = {m.group(1).upper() for m in FIELD_PREFIX_RE.finditer(s)}
    if not fields:
        return "all"
    if all(f in ("TI", "TITLE") for f in fields):
        return "title"
    if all(f in ("AB", "ABSTRACT") for f in fields):
        return "abstract"
    if fields & {"AU", "AUTHOR", "AUTH"} and len(fields) == 1:
        return "author"
    return "mixed"


def query_years(q):
    """从检索式里识别年份窗口，如 2015-2020、2018..2022、PUB_YEAR:[2015 TO 2020]。"""
    s = str(q or "")
    m = re.search(r"\b((?:19|20)\d{2})\s*(?:-|–|\.\.|to)\s*((?:19|20)\d{2})\b", s, re.I)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return (min(a, b), max(a, b))
    m = re.search(r"\[((?:19|20)\d{2})\s+TO\s+((?:19|20)\d{2})\]", s, re.I)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    m = re.search(r"(?:PUB_YEAR|PUBYEAR|YEAR|年)\s*[:=]\s*((?:19|20)\d{2})", s, re.I)
    if m:
        return (int(m.group(1)), int(m.group(1)))
    return (None, None)


# ------------------------------------------------------------------ CLI

def main():
    ap = argparse.ArgumentParser(description="字段规范化小工具")
    ap.add_argument("--doi")
    ap.add_argument("--title")
    ap.add_argument("--author")
    ap.add_argument("--query")
    args = ap.parse_args()
    if args.doi:
        print(norm_doi(args.doi))
    if args.title:
        print(norm_title(args.title))
        print("tokens:", " ".join(title_tokens(args.title)))
    if args.author:
        print(surname(args.author))
    if args.query:
        print("terms:", " ".join(query_terms(args.query)))
        print("scope:", query_field_scope(args.query))
        print("years:", query_years(args.query))
    return 0


if __name__ == "__main__":
    sys.exit(main())
