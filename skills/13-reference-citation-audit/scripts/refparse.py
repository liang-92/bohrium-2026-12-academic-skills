# -*- coding: utf-8 -*-
"""Parse a bibliography into structured entries.

Supported: BibTeX, RIS, EndNote tagged, CSL/JSON records, CSV, and plain
reference lists in GB/T 7714 or APA shape.  The parser is deliberately
conservative: a field it cannot locate is marked ``unparsed`` instead of
being treated as absent, so the checker does not report a false defect.
"""
from __future__ import annotations

import csv
import io
import json
import re

import common

TYPE_MAP = {
    "article": "journal", "journal": "journal", "article-journal": "journal",
    "journal article": "journal", "j": "journal", "jour": "journal", "ejour": "journal",
    "book": "book", "monograph": "book", "m": "book", "edited-book": "book", "bk": "book",
    "thesis": "thesis", "dissertation": "thesis", "phdthesis": "thesis",
    "mastersthesis": "thesis", "d": "thesis", "doctoral": "thesis",
    "thes": "thesis", "phd thesis": "thesis", "master thesis": "thesis",
    "inproceedings": "conference", "conference": "conference", "conf": "conference",
    "conference proceedings": "conference", "paper-conference": "conference",
    "proceedings": "conference", "c": "conference",
    "web": "web", "webpage": "web", "web page": "web", "online": "web",
    "eb/ol": "web", "post": "web", "elec": "web", "www": "web", "electronic": "web",
    "preprint": "preprint", "posted-content": "preprint",
    "report": "report", "techreport": "report", "r": "report", "rprt": "report",
    "chapter": "chapter", "incollection": "chapter", "book section": "chapter",
    "chap": "chapter", "a": "chapter",
    "newspaper": "newspaper", "n": "newspaper",
    "standard": "standard", "s": "standard", "patent": "patent", "p": "patent",
}

MARKER_MAP = {
    "J": "journal", "M": "book", "D": "thesis", "C": "conference",
    "EB": "web", "DB": "web", "N": "newspaper", "R": "report", "S": "standard",
    "P": "patent", "A": "chapter", "Z": "unknown", "G": "unknown",
}

TYPE_LABEL = {
    "journal": "期刊论文", "book": "专著", "thesis": "学位论文",
    "conference": "会议论文", "web": "网页/在线资源", "preprint": "预印本",
    "report": "报告", "chapter": "图书章节", "newspaper": "报纸",
    "standard": "标准", "patent": "专利", "unknown": "未识别",
}

TYPE_MARKER = {
    "journal": "[J]", "book": "[M]", "thesis": "[D]", "conference": "[C]",
    "web": "[EB/OL]", "newspaper": "[N]", "report": "[R]", "standard": "[S]",
    "patent": "[P]", "chapter": "[A]", "preprint": "[EB/OL]", "unknown": "[Z]",
}

EMPTY_FIELDS = {
    "authors": [], "title": "", "container": "", "year": "", "volume": "",
    "issue": "", "pages": "", "doi": "", "url": "", "publisher": "",
    "place": "", "institution": "", "degree": "", "accessed": "",
    "isbn": "", "edition": "", "note": "", "editors": "",
}


def _entry(ref_no=None, key="", raw="", etype="unknown", fields=None,
           origin=None, confidence="medium", warnings=None):
    f = dict(EMPTY_FIELDS)
    if fields:
        for k, v in fields.items():
            if k in f:
                f[k] = v
    if origin is None:
        origin = {k: ("missing" if not f[k] else "given") for k in EMPTY_FIELDS}
    else:
        for k in EMPTY_FIELDS:
            origin.setdefault(k, "missing" if not f[k] else "given")
    return {
        "ref_no": ref_no,
        "key": key,
        "raw": raw.strip(),
        "type": etype if etype in TYPE_LABEL else "unknown",
        "fields": f,
        "origin": origin,
        "parse_confidence": confidence,
        "warnings": list(warnings or []),
    }


def _clean(value):
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return [str(x).strip() for x in value if str(x).strip()]
    s = str(value)
    s = re.sub(r"<[^>]+>", "", s)
    s = s.replace("\u00a0", " ").replace("\u3000", " ")
    return re.sub(r"\s+", " ", s).strip()


def _norm_authors(value):
    if not value:
        return []
    if isinstance(value, str):
        raw = value
        if re.search(r"\band\b", raw, re.I):
            chunks = [c.strip().strip("{}") for c in re.split(r"\s+and\s+", raw, flags=re.I) if c.strip()]
            out = []
            for c in chunks:
                if "," in c:
                    fam, given = c.split(",", 1)
                    out.append("%s, %s" % (fam.strip(), given.strip()))
                else:
                    out.append(c)
            return out
        raw = re.sub(r"\s+and\s+", "; ", raw, flags=re.I)
        raw = raw.replace("，", ",").replace("、", ",")
        if not common.has_cjk(raw) and raw.count(",") == 1 and not re.search(r"[;；]", raw):
            left, right = raw.split(",", 1)
            if left.strip() and right.strip():
                return [raw.strip()]
        parts = [p for p in re.split(r"[;]", raw) if p.strip()]
        if len(parts) == 1:
            return _split_authors(raw)
        out = []
        for p in parts:
            p = p.strip()
            if "," in p:
                out.append(p)
            else:
                out.extend(_split_authors(p))
        return [x for x in out if x]
    out = []
    for a in value:
        if isinstance(a, dict):
            literal = a.get("literal") or a.get("name")
            if literal:
                out.append(_clean(literal))
            else:
                family = _clean(a.get("family") or a.get("last") or "")
                given = _clean(a.get("given") or a.get("first") or "")
                if family:
                    out.append((family + ", " + given).strip(", "))
        else:
            out.extend(_split_authors(str(a)))
    return [x for x in out if x]


def _norm_author_list(values):
    """Normalize already-split author fields (RIS AU, EndNote %A)."""
    out = []
    for value in values or []:
        s = _clean(value).strip()
        if not s:
            continue
        if re.search(r"\band\b", s, re.I):
            out.extend(_norm_authors(s))
        elif "," in s:
            out.append(s)
        else:
            out.extend(_split_authors(s))
    return [x for x in out if x]


def _split_authors(text):
    s = _clean(text).strip(" .。,，;；")
    if not s:
        return []
    s = re.sub(r"\bet\s+al\.?", "", s, flags=re.I)
    s = re.sub(r"(等|等人)$", "", s)
    has_conjunction = bool(re.search(r"\band\b|&", s, re.I))
    s = s.replace("&", ",")
    if common.has_cjk(s):
        parts = [p.strip(" .。") for p in re.split(r"[,，、;；]", s) if p.strip(" .。")]
        return [p for p in parts if p and p not in ("等", "等人")]
    # "Smith, J., Lee, K." is two authors; do not split Lee and its initial.
    apa_like = re.findall(r"([A-Z][A-Za-z\-'’]+),\s*((?:[A-Z]\.\s*)+|[A-Z])(?=,|;|$)", s)
    if len(apa_like) >= 2:
        return ["%s, %s" % (fam, ini.strip()) for fam, ini in apa_like]
    if ";" in s:
        parts = [p.strip() for p in s.split(";") if p.strip()]
    elif re.search(r"\band\b", s, re.I):
        parts = [p.strip() for p in re.split(r"\band\b", s, flags=re.I) if p.strip()]
    else:
        tokens = [t.strip() for t in s.split(",") if t.strip()]
        parts = []
        for t in tokens:
            if re.fullmatch(r"(?:[A-Z]\.\s*)+", t) and parts:
                parts[-1] = parts[-1] + ", " + t
            elif re.fullmatch(r"[A-Z]{1,3}", t) and parts and re.fullmatch(r"[A-Z][A-Za-z\-'’]+", parts[-1].split()[0]):
                parts[-1] = parts[-1] + " " + t
            else:
                parts.append(t)
    # "Smith, John, Lee, Kate" is two authors, not four surnames.  Only pair
    # plain alphabetic tokens; initials and dotted forms were handled above.
    if (len(parts) >= 4 and len(parts) % 2 == 0 and
            all(re.fullmatch(r"[A-Za-z][A-Za-z\-'’]+", p or "") for p in parts)):
        parts = ["%s, %s" % (parts[i], parts[i + 1])
                 for i in range(0, len(parts), 2)]
    if (len(parts) == 2 and not has_conjunction and ";" not in s and
            all(re.fullmatch(r"[A-Z][A-Za-z\-'’]+", p or "") for p in parts)):
        parts = ["%s, %s" % (parts[0], parts[1])]
    return [p.strip(" .") for p in parts if p and p.strip(" .") not in ("et al", "等")]


def _strip_number(raw):
    s = raw.strip()
    m = re.match(r"^\s*(?:[-*+]\s+)?(?:\*\*|__)?\s*(?:\[\^(\d{1,4})\]|\[(\d{1,4})\]|【(\d{1,4})】|［(\d{1,4})］|(\d{1,4})[.、)]|（(\d{1,4})）)\s*(?:\*\*|__)?\s*", s)
    if not m:
        return re.sub(r"^\s*[-*+]\s+", "", s), None
    no = m.group(1) or m.group(2) or m.group(3) or m.group(4) or m.group(5) or m.group(6)
    return s[m.end():].strip(), int(no)


def infer_type(text, hint=""):
    raw = text or ""
    low = raw.lower()
    if hint:
        h = TYPE_MAP.get(str(hint).lower().strip(), "")
        if h and not any(x in low for x in ("arxiv", "chemrxiv", "medrxiv", "biorxiv",
                                            "research square", "ssrn", "preprints.org",
                                            "10.48550", "10.26434")):
            return h
    # A preprint server is often exported as “[J]” by databases; the venue
    # name is the stronger signal than the marker.
    if any(x in low for x in ("arxiv", "chemrxiv", "medrxiv", "biorxiv",
                              "research square", "ssrn", "preprints.org",
                              "10.48550", "10.26434")):
        return "preprint"
    m = re.search(r"\[(EB|DB|J|M|D|C|N|R|S|P|A|Z|G)(?:/OL)?\]", raw, re.I)
    if m:
        return MARKER_MAP.get(m.group(1).upper(), "unknown")
    if "arxiv" in low or "10.48550" in low or "preprint" in low:
        return "preprint"
    if re.search(r"(ph\.?d\.?\s+(thesis|dissertation)|doctoral dissertation|master'?s thesis|硕士学位论文|博士学位论文|学位论文)", low):
        return "thesis"
    if re.search(r"(proceedings|conference|symposium|workshop|会议论文集|论文集|年会)", low):
        return "conference"
    if re.search(r"(\[eb/?ol\]|accessed|retrieved from|available at|https?://)", low) and not re.search(r"10\.\d{4,9}/", low):
        return "web"
    if re.search(r"\bIn\s+.{1,160}?\((?:Eds?|Ed)\.\)", raw, re.I) or re.search(r"(?<!:)//", raw):
        return "chapter"
    if re.search(r"(journal|transactions|letters|review|学报|杂志|期刊)", low):
        return "journal"
    if re.search(r"(press|publisher|出版社|书局|出版公司)", low):
        return "book"
    if re.search(r"(report|tech\.? rep|报告)", low):
        return "report"
    return "unknown"


def infer_type_from_shape(text):
    s = text or ""
    if re.search(r"[,，]\s*(?:18|19|20)\d{2}\s*[,，]\s*\d+\s*[（(][^）)]*[）)]\s*[:：]\s*\d", s):
        return "journal"
    if re.search(r",\s*\d{1,4}\s*\([^)]*\)\s*,\s*\d", s):
        return "journal"
    if re.search(r"[:：]\s*[^,，]{2,40}[,，]\s*(?:18|19|20)\d{2}", s):
        return "book"
    if re.search(r"[,，]\s*(?:18|19|20)\d{2}\s*[:：]\s*\d+\s*[-–—]\s*\d+", s):
        return "conference"
    return "unknown"


def _split_apa_authors(text):
    """Parse an APA author list: Smith, J., Lee, K., & Wang, M."""
    s = _clean(text).strip(" .。")
    if not s:
        return []
    if common.has_cjk(s):
        return _split_authors(s)
    s = re.sub(r"\s*&\s*", ";", s)
    s = re.sub(r"\s+and\s+", ";", s, flags=re.I)
    parts = [p.strip(" .;；") for p in s.split(";") if p.strip(" .;；")]
    out = []
    for part in parts:
        found = re.findall(r"([A-Z][A-Za-z\-'’]+),\s*((?:[A-Z]\.\s*)+)", part)
        if found:
            out.extend("%s, %s" % (fam, ini.strip()) for fam, ini in found)
        elif part:
            out.append(part.strip(" ."))
    return out


def _match_authors_head(head):
    """Split 'Authors. Title' without being fooled by initials or dotted titles."""
    h = _clean(head).strip(" .。")
    if not h:
        return [], "", False
    patterns = []
    if common.has_cjk(h):
        patterns.append(r"^[\u3400-\u4dbf\u4e00-\u9fff][\u3400-\u4dbf\u4e00-\u9fffA-Za-z·.\s,，、;；&]{1,120}?[.。]\s*")
    patterns.extend([
        r"^(?:[A-Z][A-Za-z\-'’]+,\s*(?:[A-Z]\.\s*)+)(?:,?\s*(?:and\s+)?[A-Z][A-Za-z\-'’]+,\s*(?:[A-Z]\.\s*)+)*[.。]?\s*",
        r"^(?:(?:[A-Z]\.\s*)+[A-Z][A-Za-z\-'’]+)(?:,\s*(?:(?:[A-Z]\.\s*)+[A-Z][A-Za-z\-'’]+))*[.。]?\s*",
        r"^(?:[A-Z][A-Za-z\-'’]+\s+[A-Z]\.?)(?:,\s*[A-Z][A-Za-z\-'’]+\s+[A-Z]\.?)*[.。]?\s*",
        r"^(?:[A-Z]{2,}(?:\s+[A-Z]{1,3})?)(?:,\s*[A-Z]{2,}(?:\s+[A-Z]{1,3})?)*[.。]?\s*",
        r"^(?:[\u3400-\u4dbf\u4e00-\u9fff]{2,4})(?:[,，、][\u3400-\u4dbf\u4e00-\u9fff]{2,4})*[.。]\s*",
    ])
    for pat in patterns:
        m = re.match(pat, h)
        if not m:
            continue
        chunk = m.group(0).strip()
        rest = h[m.end():].strip()
        min_rest = 2 if common.has_cjk(h) else 5
        if len(rest) < min_rest:
            continue
        authors = _split_authors(chunk)
        if not authors:
            continue
        if len(chunk) > 180 or chunk.count(",") + chunk.count("，") > 14:
            continue
        return authors, rest, True
    for m in re.finditer(r"[.。]\s+", h):
        left, right = h[:m.start()].strip(), h[m.end():].strip()
        min_right = 2 if common.has_cjk(h) else 8
        if len(left) >= 3 and len(right) >= min_right and not re.match(r"^[a-z]", right):
            authors = _split_authors(left)
            if authors:
                return authors, right, True
    return [], h, False


def _find_marker(raw):
    m = re.search(r"\[(EB|DB|J|M|D|C|N|R|S|P|A|Z|G)(?:/OL)?\]", raw, re.I)
    if not m:
        return None
    return m.start(), m.end(), MARKER_MAP.get(m.group(1).upper(), "unknown")


def _tail_fields(tail, etype):
    """Parse the part after the type marker (or after the title)."""
    out = {}
    t = _clean(tail).lstrip(".。 ").strip()
    if not t:
        return out
    year = common.pick_year(t)
    if year:
        out["year"] = year
    if re.fullmatch(r"(?:18|19|20)\d{2}[.。]?", t.strip()):
        return out

    if etype in ("journal", "newspaper", "preprint"):
        # GB/T shape: Journal, Year, Volume(Issue): Pages.  Split on commas
        # first so a non-greedy volume group cannot stop at "3" of "37(4)".
        parts = [p.strip() for p in re.split(r"[,，]", t) if p.strip()]
        if len(parts) >= 2 and re.fullmatch(r"(?:18|19|20)\d{2}", parts[1]):
            out["container"] = parts[0].strip(" .")
            out["year"] = parts[1]
            rest = ", ".join(parts[2:]).strip()
            if rest:
                m = re.match(r"^(\d{1,4})\s*[（(]([^）)]*)[）)]\s*(?::\s*(.+))?$", rest)
                if m:
                    out["volume"] = m.group(1)
                    out["issue"] = m.group(2).strip()
                    if m.group(3):
                        out["pages"] = _clean_pages(m.group(3))
                else:
                    m = re.match(r"^[（(]([^）)]+)[）)]\s*(?::\s*(.+))?$", rest)
                    if m:
                        out["issue"] = m.group(1).strip()
                        if m.group(2):
                            out["pages"] = _clean_pages(m.group(2))
                    else:
                        m = re.match(r"^(\d{1,4})\s*[:：]\s*(.+)$", rest)
                        if m:
                            out["volume"] = m.group(1)
                            out["pages"] = _clean_pages(m.group(2))
                        else:
                            out["pages"] = _clean_pages(rest)
        else:
            m = re.match(
                r"^(?P<container>.*?)[,，]\s*(?P<year>(?:18|19|20)\d{2})"
                r"(?:\s*[,，]\s*(?P<vol>[^,，()（）:：]+?))?"
                r"(?:\s*[（(](?P<issue>[^）)]*)[）)])?"
                r"(?:\s*[:：]\s*(?P<pages>[^,，.。]+))?",
                t,
            )
            if m:
                out["container"] = m.group("container").strip(" .")
                out["year"] = m.group("year")
                if m.group("vol"):
                    out["volume"] = m.group("vol").strip()
                if m.group("issue"):
                    out["issue"] = m.group("issue").strip()
                if m.group("pages"):
                    out["pages"] = _clean_pages(m.group("pages"))
    elif etype in ("book", "thesis", "report"):
        m = re.match(
            r"^(?:(?P<place>[^:：]+)[:：]\s*)?(?P<pub>.*?)[,，]\s*(?P<year>(?:18|19|20)\d{2})"
            r"(?:\s*[:：]\s*(?P<pages>[^,，.。]+))?",
            t,
        )
        if m:
            if m.group("place"):
                out["place"] = m.group("place").strip()
            pub = m.group("pub").strip(" .")
            if re.fullmatch(r"(?:18|19|20)\d{2}\.?", pub):
                pub = ""
            out["year"] = m.group("year")
            if etype == "thesis":
                dm = re.match(
                    r"^(?P<degree>(?:Ph\.?\s*D\.?|Doctoral|Master(?:'?s)?|Master)\s*"
                    r"(?:thesis|dissertation)|博士(?:学位)?论文|硕士(?:学位)?论文)\s*[,，]\s*(?P<inst>.+)$",
                    pub, re.I)
                if dm:
                    out["degree"] = dm.group("degree").strip()
                    out["institution"] = dm.group("inst").strip(" .")
                else:
                    out["institution"] = pub
            elif etype == "report":
                out["institution"] = pub
            else:
                out["publisher"] = pub
            if m.group("pages"):
                out["pages"] = _clean_pages(m.group("pages"))
        else:
            parts = [p.strip() for p in re.split(r"[,，]", t) if p.strip()]
            if parts:
                pub = parts[0]
                if ":" in pub or "：" in pub:
                    place, pub = re.split(r"[:：]", pub, 1)
                    out["place"] = place.strip()
                out["publisher" if etype == "book" else "institution"] = pub.strip()
            if len(parts) > 1 and re.fullmatch(r"(?:18|19|20)\d{2}", parts[1]):
                out["year"] = parts[1]
    elif etype == "conference":
        t2 = re.sub(r"^//\s*", "", t)
        m = re.match(
            r"^(?P<container>.*?)(?:[.。]\s*|[,，]\s*)(?:(?P<place>[^:：]+)[:：]\s*)?"
            r"(?P<pub>.*?)[,，]\s*(?P<year>(?:18|19|20)\d{2})"
            r"(?:\s*[:：]\s*(?P<pages>[^,，.。]+))?",
            t2,
        )
        if m:
            out["container"] = m.group("container").strip(" .")
            if m.group("place"):
                out["place"] = m.group("place").strip()
            pub = m.group("pub").strip(" .")
            if pub:
                out["publisher"] = pub
            out["year"] = m.group("year")
            if m.group("pages"):
                out["pages"] = _clean_pages(m.group("pages"))
        else:
            parts = [p.strip() for p in re.split(r"[,，]", t2) if p.strip()]
            if parts:
                out["container"] = parts[0]
            if len(parts) > 1 and re.fullmatch(r"(?:18|19|20)\d{2}", parts[1]):
                out["year"] = parts[1]
    elif etype == "web":
        m = re.search(r"[（(]((?:18|19|20)\d{2}(?:[-/.]\d{1,2}){0,2})[）)]", t)
        if m:
            out["year"] = m.group(1)[:4]
        m = re.search(r"[\[【]((?:18|19|20)\d{2}(?:[-/.]\d{1,2}){0,2})[\]】]", t)
        if m:
            out["accessed"] = m.group(1)
        if not out.get("accessed"):
            m = re.search(
                r"(?:访问日期|引用日期|检索日期|accessed|retrieved)\s*[:：]?\s*"
                r"((?:18|19|20)\d{2}(?:[-/年.]\d{1,2}){0,2}日?)", t, re.I)
            if m:
                out["accessed"] = m.group(1).replace("年", "-").replace("月", "-").replace("日", "")
        url = common.find_url(t)
        if url:
            out["url"] = url
    else:
        m = re.search(r"[,，]\s*((?:18|19|20)\d{2})", t)
        if m:
            out["year"] = m.group(1)
        m = re.search(r"[:：]\s*(\d{1,5}\s*[-–—]\s*\d{1,5})", t)
        if m:
            out["pages"] = _clean_pages(m.group(1))
        url = common.find_url(t)
        if url:
            out["url"] = url

    if not out.get("volume"):
        m = re.search(r"(?<![\d.])(\d{1,4})\s*[（(]([^）)]{1,20})[）)]", t)
        if m and not re.fullmatch(r"(?:18|19|20)\d{2}", m.group(1)):
            out["volume"] = m.group(1)
            if not out.get("issue"):
                out["issue"] = m.group(2).strip()
    return out


def _clean_pages(value):
    s = _clean(value)
    s = re.split(r"\s+(?:https?://|doi\s*:|DOI\s*:)", s, maxsplit=1)[0]
    s = re.sub(r"^(pp?\.?|pages?|页码)\s*", "", s, flags=re.I)
    s = s.replace("--", "-").replace("–", "-").replace("—", "-").replace("~", "-")
    s = re.sub(r"\s*-\s*", "-", s)
    return s.strip(" .")


def _guess_apa(text):
    """Split an APA-shaped entry into head/tail around (Year)."""
    m = re.search(r"[（(]\s*((?:(?:18|19|20)\d{2}[a-z]?|n\.d\.))(?:\s*,[^）)]*)?[）)]", text, re.I)
    if not m:
        return None
    return text[:m.start()].strip(), m.group(1), text[m.end():].strip()


def _parse_apa_tail(tail):
    out = {}
    t = tail.lstrip(".。 ").strip()
    t = re.sub(r"\s*https?://(?:dx\.)?doi\.org/\S+\s*$", "", t, flags=re.I).strip()
    t = re.sub(r"\s*(?:DOI\s*[:：]?\s*)?10\.\d{4,9}/\S+\s*$", "", t, flags=re.I).strip()
    t = re.sub(r"\s+https?://\S+\s*$", "", t, flags=re.I).strip()
    t = re.sub(r"\s*(?:Retrieved from|Available at|Available from|访问于)\s*$", "",
               t, flags=re.I).strip()
    m = re.match(r"^(?P<title>.*?)[.。]\s+(?P<rest>.+)$", t)
    if m:
        out["title"] = m.group("title").strip()
        rest = m.group("rest").strip()
    else:
        out["title"] = t
        return out
    # APA chapter: In E. Editor (Ed.), Book title (pp. 1-10). Publisher.
    if re.match(r"^In\s+", rest, re.I):
        cm = re.match(
            r"^In\s+(?P<eds>.+?)\s*[（(](?:Eds?|Ed)\.?[）)],\s*"
            r"(?P<book>.+?)\s*[（(]\s*pp?\.?\s*(?P<pages>[^）)]+)[）)]"
            r"(?:\.\s*(?P<pub>.+?))?\.?$", rest, re.I)
        if cm:
            out["editors"] = cm.group("eds").strip(" ,")
            out["container"] = cm.group("book").strip(" .,")
            out["pages"] = _clean_pages(cm.group("pages"))
            if cm.group("pub"):
                out["publisher"] = cm.group("pub").strip(" .")
            return out
        # Same shape without a page range.
        cm2 = re.match(
            r"^In\s+(?P<eds>.+?)\s*[（(](?:Eds?|Ed)\.?[）)],\s*"
            r"(?P<book>.+?)(?:\.\s*(?P<pub>[^.]*(?:\.[^.]*)*?)\.?)?$", rest, re.I)
        if cm2:
            out["editors"] = cm2.group("eds").strip(" ,")
            out["container"] = cm2.group("book").strip(" .,")
            if cm2.group("pub"):
                out["publisher"] = cm2.group("pub").strip(" .")
            return out
    m = re.match(
        r"^(?P<container>[^.。]+?)(?:,\s*(?P<vol>[^,，()（）]+?))?"
        r"(?:\s*[（(](?P<issue>[^）)]*)[）)])?"
        r"(?:,\s*(?P<pages>\d[^,，.。]*))?[.。]?\s*(?P<doi>10\.\d{4,9}/\S+)?$",
        rest,
    )
    if m:
        out["container"] = m.group("container").strip(" .")
        if m.group("vol"):
            out["volume"] = m.group("vol").strip()
        if m.group("issue"):
            out["issue"] = m.group("issue").strip()
        if m.group("pages"):
            out["pages"] = _clean_pages(m.group("pages"))
        if m.group("doi"):
            out["doi"] = m.group("doi").rstrip(".")
    else:
        out["container"] = rest.split(",")[0].strip(" .")
    return out


def extract_plain_fields(raw, ref_no=None):
    body, number = _strip_number(raw)
    if ref_no is None:
        ref_no = number
    marker = _find_marker(body)
    fields = {}
    origin = {}
    warnings = []
    etype = "unknown"
    head = ""
    tail = ""

    apa_mode = False
    if marker:
        m_start, m_end, etype = marker
        head = body[:m_start].strip()
        tail = body[m_end:].strip()
        low_body = body.lower()
        if any(x in low_body for x in ("arxiv", "chemrxiv", "medrxiv", "biorxiv",
                                       "research square", "ssrn", "preprints.org",
                                       "10.48550", "10.26434")):
            etype = "preprint"
    else:
        apa = _guess_apa(body)
        if apa:
            apa_mode = True
            head, year, rest = apa
            etype = infer_type(body)
            if etype == "unknown":
                etype = infer_type_from_shape(rest) or "unknown"
            fields["year"] = year
            origin["year"] = "parsed"
            fields.update(_parse_apa_tail(rest))
            for k in ("title", "container", "volume", "issue", "pages", "publisher", "editors"):
                if fields.get(k):
                    origin[k] = "parsed"
            # A bare "Publisher." tail is an APA book, not a journal with no
            # volume/pages.  Only promote when no journal-like locator exists.
            if (etype == "unknown" and fields.get("container") and
                    not fields.get("volume") and not fields.get("issue") and
                    not fields.get("pages")):
                etype = "book"
        else:
            etype = infer_type(body)
            if etype == "unknown":
                etype = infer_type_from_shape(body) or "unknown"
            head = body

    if apa_mode:
        authors = _split_apa_authors(head)
        title = fields.get("title", "")
        if not authors:
            warnings.append("authors_title_split_uncertain")
    else:
        authors, title, ok = _match_authors_head(head) if head else ([], "", False)
        if not ok:
            m = re.match(r"^(.{2,160}?)[.。]\s*(.{5,})$", head)
            if m:
                authors, title = _split_authors(m.group(1)), m.group(2)
            else:
                title = head
                warnings.append("authors_title_split_uncertain")
        # Many plain/BibTeX-derived lists have no [J]/[M] marker:
        # "Smith, J. A title. Journal, 2020, 1(2): 1-9."  Split the trailing
        # container/locator from the title before _tail_fields runs.
        if not marker and not apa_mode:
            tm = re.match(r"^(.+)[.。]\s+([^.\n]{2,}?[,，]\s*(?:(?:18|19|20)\d{2}|n\.d\.).*)$",
                          title.strip(), re.S)
            if tm:
                title = tm.group(1).strip(" .。")
                tail = tm.group(2).strip(" .。")
    # A truncating author split can leave one given-name initial or "et al."
    # at the start of the title: "Chang M" + "W, Lee K, et al. ...".
    if authors and title:
        # Recover author fragments that the first split mistook for a title.
        m = re.match(r"^([A-Z][A-Za-z\-']+\s+[A-Z]\.?)\s*,\s*et\s+al\.?\s+(.+)$",
                     title.strip(), re.I)
        if m:
            authors.append(m.group(1).strip())
            title = m.group(2).strip()
        m = re.match(r"^([A-Z][A-Za-z\-']+\s+[A-Z]\.?)\s*,\s*"
                     r"([A-Z][A-Za-z\-']+\s+[A-Z]\.?)\s*\.?\s+(.+)$", title.strip())
        if m:
            authors.extend([m.group(1).strip(), m.group(2).strip()])
            title = m.group(3).strip()
        m = re.match(r"^([A-Z])\.\s+(.+)$", title.strip())
        if m:
            authors[-1] = (authors[-1] + " " + m.group(1)).strip()
            title = m.group(2).strip()
        m = re.match(r"^([A-Z])\s*[,，]\s*(.+)$", title.strip())
        if m:
            authors[-1] = (authors[-1] + " " + m.group(1)).strip()
            title = m.group(2).strip()
        m = re.match(r"^([A-Z][A-Za-z\-']+\s+[A-Z]\.?)\s*,\s*et\s+al\.?\s+(.+)$",
                     title.strip(), re.I)
        if m:
            authors.append(m.group(1).strip())
            title = m.group(2).strip()
        title = re.sub(r"^[,，]?\s*et\s+al\.?\s*", "", title, flags=re.I).strip()
    fields["authors"] = authors
    fields["title"] = title.strip(" .。")

    # APA books put the publisher where journals put the container.
    if etype == "book" and fields.get("container") and not fields.get("publisher"):
        fields["publisher"] = fields.pop("container")
        origin["publisher"] = origin.pop("container", "parsed")
    if etype == "thesis":
        title = fields.get("title", "")
        m = re.search(r"[（(]([^）)]*(?:dissertation|thesis|学位论文)[^）)]*)[）)]", title, re.I)
        if m:
            detail = m.group(1).strip()
            parts = [p.strip() for p in re.split(r"[,，]", detail) if p.strip()]
            fields["degree"] = parts[0] if parts else detail
            if len(parts) > 1 and not fields.get("institution"):
                fields["institution"] = parts[1]
            fields["title"] = (title[:m.start()] + title[m.end():]).strip(" .")
            origin["degree"] = "parsed"
            if fields.get("institution"):
                origin["institution"] = "parsed"
        if fields.get("container") and not fields.get("institution"):
            fields["institution"] = fields.pop("container")
            origin["institution"] = origin.pop("container", "parsed")
    if etype in ("conference", "chapter") and fields.get("container"):
        container = re.sub(r"^In\s+", "", fields["container"], flags=re.I).strip()
        m = re.search(r"[（(]\s*pp?\.?\s*([^）)]+)[）)]", container, re.I)
        if m:
            fields["pages"] = _clean_pages(m.group(1))
            origin["pages"] = "parsed"
            container = (container[:m.start()] + container[m.end():]).strip(" .,")
        parts = re.split(r"\s*\.\s+", container)
        if len(parts) >= 2 and not fields.get("publisher"):
            fields["publisher"] = parts[-1].strip(" .")
            origin["publisher"] = "parsed"
            container = ". ".join(parts[:-1]).strip(" .")
        if etype == "chapter":
            em = re.match(r"^(?P<eds>.+?)\s*[（(](?:Eds?|编辑)\.?[）)],\s*(?P<book>.+)$", container, re.I)
            if em:
                container = em.group("book").strip(" .,")
                fields["note"] = (fields.get("note", "") + "; editors: " + em.group("eds")).strip("; ")
        fields["container"] = container
    if authors:
        origin["authors"] = "parsed"
    if fields["title"]:
        origin["title"] = "parsed"

    tail_fields = _tail_fields(tail, etype) if tail else {}
    for k, v in tail_fields.items():
        if v:
            fields[k] = v
            origin[k] = "parsed"

    doi = common.find_doi(body)
    if doi:
        fields["doi"] = doi
        origin["doi"] = "parsed"
    url = common.find_url(body)
    if url:
        fields["url"] = url
        origin["url"] = "parsed"
    if not fields.get("year"):
        year = common.pick_year(body)
        if year:
            fields["year"] = year
            origin["year"] = "parsed"
    if not fields.get("pages"):
        m = re.search(r"[:：]\s*(\d{1,5}\s*[-–—]\s*\d{1,5})", body)
        if m:
            fields["pages"] = _clean_pages(m.group(1))
            origin["pages"] = "parsed"
    if not fields.get("volume"):
        m = re.search(r"[,，]\s*(\d{1,4})\s*[（(]([^）)]{1,20})[）)]", body)
        if m and not re.fullmatch(r"(?:18|19|20)\d{2}", m.group(1)):
            fields["volume"] = m.group(1)
            fields["issue"] = m.group(2).strip()
            origin["volume"] = origin["issue"] = "parsed"

    for key in EMPTY_FIELDS:
        origin.setdefault(key, "unparsed" if key in ("container", "volume", "issue", "pages", "publisher", "place", "institution", "accessed", "degree") else "missing")
    if etype in ("journal", "conference", "chapter") and not fields.get("container"):
        origin["container"] = "unparsed"
    if etype in ("book",) and not fields.get("publisher"):
        origin["publisher"] = "unparsed"
    if etype in ("thesis",) and not fields.get("institution"):
        origin["institution"] = "missing" if marker and re.fullmatch(r"(?:18|19|20)\d{2}[.。]?", tail.strip()) else "unparsed"
    if etype in ("book",) and not fields.get("publisher"):
        origin["publisher"] = "missing" if marker and re.fullmatch(r"(?:18|19|20)\d{2}[.。]?", tail.strip()) else "unparsed"
    if etype in ("web",) and not fields.get("url"):
        origin["url"] = "missing" if marker else "unparsed"
    if etype == "web" and not fields.get("accessed"):
        origin["accessed"] = "missing" if fields.get("url") else "unparsed"
    if etype in ("thesis", "book", "report") and not fields.get("institution") and not fields.get("publisher"):
        origin["institution" if etype != "book" else "publisher"] = "missing" if marker else "unparsed"

    confidence = "medium"
    if marker and authors and title:
        confidence = "high"
    if warnings or not authors or not title:
        confidence = "low"

    return _entry(
        ref_no=ref_no, key="", raw=body, etype=etype,
        fields=fields, origin=origin, confidence=confidence, warnings=warnings,
    )


def parse_plain(text, style="numeric"):
    """Parse a plain reference list.

    Numeric lists normally use [1]/1. markers; author-year lists use one
    paragraph per entry.  Blank-line blocks are the safest common divider.
    """
    text = re.sub(r"^\s*(?:#{1,6}\s*)?(?:参考文献|引用文献|references?|bibliography)"
                  r"\s*[:：]?\s*\n", "", text or "", flags=re.I)
    text = re.sub(r"(?m)^\s*[-*+]\s+(?=\S)", "", text)
    marker_re = re.compile(r"(?m)^\s*(?:[-*+]\s+)?(?:\*\*|__)?\s*(?:\[(\d{1,4})\]|【(\d{1,4})】|(\d{1,4})[.、)]|（(\d{1,4})）)\s*(?:\*\*|__)?\s*")
    has_markers = bool(marker_re.search(text))
    if style != "numeric" or not has_markers:
        blocks = [b for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
        # APA lists are often one entry per line with no blank line.  Only
        # split when at least two lines look like author-year starts, so
        # wrapped titles and URLs stay with their entry.  Process every
        # blank-line block: a list can have blank lines between some entries
        # and none between others.
        if style != "numeric":
            split_blocks = []
            for block in blocks:
                lines = [ln for ln in block.splitlines() if ln.strip()]
                starts = [bool(re.match(
                    r"^\s*[A-Z\u3400-\u4dbf\u4e00-\u9fff][^\n]{2,100}?"
                    r"[（(]\s*(?:(?:18|19|20)\d{2}[a-z]?|n\.d\.)", ln, re.I)) for ln in lines]
                if sum(starts) < 2:
                    split_blocks.append(block)
                    continue
                current = []
                for ln, is_start in zip(lines, starts):
                    if is_start and current:
                        split_blocks.append("\n".join(current))
                        current = [ln]
                    else:
                        current.append(ln)
                if current:
                    split_blocks.append("\n".join(current))
            blocks = split_blocks
        else:
            # A numbered list without explicit [n] markers but with GB/T type
            # markers on consecutive lines is still one entry per line.
            split_blocks = []
            for block in blocks:
                lines = [ln for ln in block.splitlines() if ln.strip()]
                typed = sum(bool(re.search(r"\[(?:EB|DB|J|M|D|C|N|R|S|P|A|Z|G)(?:/OL)?\]", ln, re.I))
                            for ln in lines)
                if len(lines) >= 2 and typed >= 2:
                    split_blocks.extend(lines)
                else:
                    split_blocks.append(block)
            blocks = split_blocks
        if len(blocks) > 1 or style != "numeric":
            out = []
            for block in blocks:
                raw = " ".join(line.strip() for line in block.splitlines() if line.strip())
                if raw:
                    out.append(extract_plain_fields(raw))
            for i, e in enumerate(out, 1):
                if e.get("ref_no") is None:
                    e["ref_no"] = i
                    e["origin"]["ref_no"] = "index"
            return out

    lines = text.split("\n")
    entries = []
    current = []
    current_no = None
    started = False
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        m = re.match(r"^\s*(?:[-*+]\s+)?(?:\[(\d{1,4})\]|【(\d{1,4})】|(\d{1,4})[.、)]|（(\d{1,4})）)\s*(.*)$", line)
        if m and (len(stripped) > 12 or current):
            if current:
                entries.append((current_no, "\n".join(current)))
            current_no = int(m.group(1) or m.group(2) or m.group(3) or m.group(4))
            current = [m.group(5).strip()]
            started = True
        else:
            if not started:
                current_no = None
                current = [stripped]
                started = True
            else:
                current.append(stripped)
    if current:
        entries.append((current_no, "\n".join(current)))
    if not entries:
        return []
    out = [extract_plain_fields(raw, ref_no=no) for no, raw in entries if raw.strip()]
    if all(e["ref_no"] is None for e in out) and style == "numeric":
        for i, e in enumerate(out, 1):
            e["ref_no"] = i
            e["origin"]["ref_no"] = "implicit"
    return out

def _split_bib_body(body):
    parts = []
    depth = 0
    quote = None
    buf = []
    for ch in body:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch == "{":
            depth += 1
            buf.append(ch)
            continue
        if ch == '"':
            if buf and buf[-1] == "\\":
                buf.append(ch)
                continue
            quote = ch
            buf.append(ch)
            continue
        if ch == "}":
            depth = max(0, depth - 1)
            buf.append(ch)
            continue
        if ch == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
            continue
        buf.append(ch)
    if buf:
        parts.append("".join(buf))
    return parts


def parse_bibtex(text):
    entries = []
    for m in re.finditer(r"@(\w+)\s*\{", text):
        kind = m.group(1).lower()
        if kind in ("comment", "preamble", "string"):
            continue
        start = m.end()
        depth = 1
        i = start
        while i < len(text) and depth:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        if depth:
            continue
        body = text[start:i - 1]
        parts = _split_bib_body(body)
        key = ""
        if parts and "=" not in parts[0]:
            key = parts[0].strip()
            parts = parts[1:]
        fields = {}
        for part in parts:
            if "=" not in part:
                continue
            name, value = part.split("=", 1)
            name = name.strip().lower()
            value = value.strip().strip(",").strip()
            if value.startswith("{") and value.endswith("}"):
                value = value[1:-1]
            elif value.startswith('"') and value.endswith('"'):
                value = value[1:-1]
            fields[name] = value.strip()
        raw = "@%s{%s}" % (kind, body[:200])
        etype = TYPE_MAP.get(kind, "unknown")
        year = fields.get("year", "")
        if not year:
            year = common.pick_year(fields.get("date", ""))
        authors = _norm_authors(fields.get("author") or fields.get("editor"))
        container = fields.get("journal") or fields.get("booktitle") or fields.get("publisher") or ""
        pages = _clean_pages(fields.get("pages", ""))
        if etype == "unknown":
            if fields.get("journal"):
                etype = "journal"
            elif fields.get("booktitle"):
                etype = "conference"
            elif fields.get("school") or (fields.get("institution") and "thesis" in kind):
                etype = "thesis"
            elif fields.get("url") or fields.get("howpublished"):
                etype = "web"
            elif fields.get("publisher"):
                etype = "book"
        if etype == "unknown" and (fields.get("url") or fields.get("howpublished")):
            etype = "web"
        access = _clean(fields.get("urldate", ""))
        note = fields.get("note", "")
        if not access:
            am = re.search(r"(?:accessed|access|访问日期|引用日期|检索日期)\s*[:：]?\s*"
                           r"((?:18|19|20)\d{2}(?:[-/年.]\d{1,2}){0,2}日?)", note, re.I)
            if am:
                access = am.group(1).replace("年", "-").replace("月", "-").replace("日", "")
                access = access.replace("/", "-").replace(".", "-").strip("-")
        doi_raw = fields.get("doi", "")
        how = fields.get("howpublished", "")
        url_raw = fields.get("url", "") or (re.search(r"\\url\{([^{}]+)\}", how).group(1) if re.search(r"\\url\{([^{}]+)\}", how) else how)
        f = {
            "authors": authors,
            "title": _clean(fields.get("title", "")),
            "container": _clean(container),
            "year": _clean(year)[:4],
            "volume": _clean(fields.get("volume", "")),
            "issue": _clean(fields.get("number") or fields.get("issue", "")),
            "pages": pages,
            "doi": common.norm_doi(doi_raw) or common.find_doi(doi_raw),
            "url": _clean(url_raw),
            "publisher": _clean(fields.get("publisher", "")),
            "place": _clean(fields.get("address") or fields.get("location", "")),
            "institution": _clean(fields.get("school") or fields.get("institution", "")),
            "accessed": access,
            "note": _clean(fields.get("note", "")),
        }
        origin = {k: ("given" if f.get(k) else "missing") for k in EMPTY_FIELDS}
        entries.append(_entry(key=key, raw=raw, etype=etype, fields=f, origin=origin, confidence="high"))
    return entries


def parse_ris(text):
    records = []
    current = {}
    last = None
    for line in text.split("\n"):
        m = re.match(r"^([A-Z][A-Z0-9])\s*-\s?(.*)$", line)
        if not m:
            if last and line.strip():
                current[last] = (current.get(last, "") + " " + line.strip()).strip()
            continue
        tag, value = m.group(1), m.group(2).strip()
        if tag == "TY":
            current = {"TY": [value]}
            last = "TY"
            continue
        if tag == "ER":
            if current:
                records.append(current)
            current = {}
            last = None
            continue
        current.setdefault(tag, []).append(value)
        last = tag
    if current:
        records.append(current)

    out = []
    for rec in records:
        def one(*tags):
            for t in tags:
                if rec.get(t):
                    return rec[t][0]
            return ""

        def many(*tags):
            vals = []
            for t in tags:
                vals.extend(rec.get(t, []))
            return vals

        etype = TYPE_MAP.get(one("TY").lower(), "unknown")
        year = common.pick_year(one("PY", "Y1", "DA"))
        f = {
            "authors": _norm_author_list(many("AU", "A1", "A2")),
            "title": _clean(one("TI", "T1")),
            "container": _clean(one("JO", "JF", "T2", "JA")),
            "year": year,
            "volume": _clean(one("VL")),
            "issue": _clean(one("IS")),
            "pages": _clean_pages(
                ("%s-%s" % (one("SP"), one("EP"))) if one("SP") and one("EP") and one("SP") != one("EP")
                else (one("SP") or one("EP"))),
            "doi": common.norm_doi(one("DO")),
            "url": _clean(one("UR")),
            "publisher": _clean(one("PB")),
            "place": _clean(one("CY")),
            "institution": _clean(one("PB")),
            "accessed": _clean(one("Y2")),
            "note": _clean(one("N1")),
        }
        origin = {k: ("given" if f.get(k) else "missing") for k in EMPTY_FIELDS}
        out.append(_entry(key=one("ID"), raw="TY  - %s\nTI  - %s" % (one("TY"), one("TI")), etype=etype, fields=f, origin=origin, confidence="high"))
    return out


def parse_endnote(text):
    records = []
    current = {}
    for line in text.split("\n"):
        if not line.strip():
            if current:
                records.append(current)
                current = {}
            continue
        m = re.match(r"^%([0-9A-Z@])\s+(.*)$", line)
        if m:
            if m.group(1) == "0" and current:
                records.append(current)
                current = {}
            current.setdefault(m.group(1), []).append(m.group(2).strip())
    if current:
        records.append(current)

    out = []
    for rec in records:
        def one(*tags):
            for t in tags:
                if rec.get(t):
                    return rec[t][0]
            return ""

        def many(*tags):
            vals = []
            for t in tags:
                vals.extend(rec.get(t, []))
            return vals

        etype = TYPE_MAP.get(one("0").lower(), "unknown")
        if etype == "unknown":
            etype = infer_type(" ".join(many("J", "B")))
        year = common.pick_year(one("D"))
        f = {
            "authors": _norm_author_list(many("A")),
            "title": _clean(one("T")),
            "container": _clean(one("J", "B")),
            "year": year,
            "volume": _clean(one("V")),
            "issue": _clean(one("N")),
            "pages": _clean_pages(one("P")),
            "doi": common.norm_doi(one("R")),
            "url": _clean(one("U")),
            "publisher": _clean(one("I")),
            "place": _clean(one("C")),
            "institution": _clean(one("I")),
            "accessed": _clean(one("8")),
            "isbn": _clean(one("@")),
        }
        origin = {k: ("given" if f.get(k) else "missing") for k in EMPTY_FIELDS}
        out.append(_entry(raw="%%0 %s\n%%T %s" % (one("0"), one("T")), etype=etype, fields=f, origin=origin, confidence="high"))
    return out


def parse_json_records(data):
    if isinstance(data, dict):
        for key in ("references", "reference_list", "bibliography", "items", "records", "entries", "data"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            data = [data]
    if not isinstance(data, list):
        return []
    if all(isinstance(x, str) for x in data):
        return [extract_plain_fields(x) for x in data]
    out = []
    for i, rec in enumerate(data, 1):
        if not isinstance(rec, dict):
            continue
        low = {str(k).lower(): v for k, v in rec.items()}

        def get(*names):
            for n in names:
                if low.get(n) not in (None, "", []):
                    return low[n]
            return ""

        authors = _norm_authors(get("authors", "author", "creator", "contributors"))
        year = ""
        issued = get("issued", "year", "date", "publication_year", "py")
        if isinstance(issued, dict):
            parts = issued.get("date-parts") or []
            if parts and parts[0]:
                year = str(parts[0][0])
        elif isinstance(issued, list) and issued:
            year = str(issued[0])
        else:
            year = common.pick_year(str(issued))
        etype = TYPE_MAP.get(str(get("type", "itemtype", "genre")).lower(), "unknown")
        if etype == "unknown":
            etype = infer_type(" ".join(str(get(k)) for k in ("journal", "container-title", "publisher", "url")))
        f = {
            "authors": authors,
            "title": _clean(get("title", "title_zh", "name")),
            "container": _clean(get("container", "container_title", "journal", "container-title",
                                        "journal_name", "journal_title", "booktitle",
                                        "proceedings", "publisher")),
            "year": year,
            "volume": _clean(get("volume", "vol")),
            "issue": _clean(get("issue", "number", "no")),
            "pages": _clean_pages(str(get("pages", "page", "page_range"))),
            "doi": common.norm_doi(str(get("doi", "DOI"))) or common.find_doi(str(get("doi", "DOI"))),
            "url": _clean(get("url", "link", "URI")),
            "publisher": _clean(get("publisher", "press")),
            "place": _clean(get("publisher-place", "place", "address")),
            "institution": _clean(get("institution", "school", "university")),
            "accessed": _clean(get("accessed", "access_date", "urldate")),
            "isbn": _clean(get("isbn", "ISSN")),
            "note": _clean(get("note", "abstract_note")),
        }
        if etype == "book" and not f["publisher"] and f["container"]:
            f["publisher"] = f["container"]
            f["container"] = ""
        origin = {k: ("given" if f.get(k) else "missing") for k in EMPTY_FIELDS}
        raw = _clean(get("raw", "text", "citation")) or "%s. %s" % (", ".join(authors), f["title"])
        out.append(_entry(ref_no=i, key=str(get("id", "key", "")), raw=raw, etype=etype, fields=f, origin=origin, confidence="high"))
    return out


def parse_csv(text):
    fh = io.StringIO(text.lstrip("\ufeff"))
    sample = fh.read(2048)
    fh.seek(0)
    delimiter = ";"
    if sample.count(",") >= sample.count(";"):
        delimiter = ","
    if sample.count("\t") > max(sample.count(","), sample.count(";")):
        delimiter = "\t"
    reader = csv.DictReader(fh, delimiter=delimiter)
    rows = list(reader)
    if not rows:
        return []
    norm = []
    for row in rows:
        low = {(k or "").strip().lower(): v for k, v in row.items()}
        norm.append(low)
    return parse_json_records(norm)


def parse_tex(text):
    """Parse a LaTeX ``thebibliography`` block, preserving bibitem keys."""
    items = re.split(r"\\bibitem(?:\[[^\]]*\])?\{([^{}]+)\}", text or "")
    out = []
    for i, (key, body) in enumerate(zip(items[1::2], items[2::2]), 1):
        body = re.split(r"\\end\{thebibliography\}", body, flags=re.S)[0]
        body = re.sub(r"\\newblock", " ", body)
        body = re.sub(r"\\(?:emph|textit|textbf|textrm|text|url)\{([^{}]*)\}", r"\1", body)
        body = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", body)
        body = body.replace("{", "").replace("}", "").replace("~", " ").replace("\\&", "&")
        body = re.sub(r"\s+", " ", body).strip(" .")
        if not body:
            continue
        one = parse_plain(body, style="numeric")
        if not one:
            continue
        e = one[0]
        e["key"] = key.strip()
        e["ref_no"] = i
        e["origin"]["ref_no"] = "explicit"
        e["raw"] = body
        out.append(e)
    return out


def parse_references(text="", records=None, fmt="", style="numeric"):
    meta = {"format": fmt or "plain", "warnings": []}
    entries = []
    try:
        if records:
            entries = parse_json_records(records)
            meta["format"] = "json-records"
        elif fmt == "tex" or re.search(r"\\bibitem(?:\[[^\]]*\])?\{", text or ""):
            entries = parse_tex(text or "")
            meta["format"] = "tex"
        elif fmt == "bibtex" or re.search(r"^\s*@\w+\s*\{", text or "", re.M):
            entries = parse_bibtex(text or "")
            meta["format"] = "bibtex"
        elif fmt == "ris" or re.search(r"^TY\s{2}-", text or "", re.M):
            entries = parse_ris(text or "")
            meta["format"] = "ris"
        elif fmt == "endnote" or re.search(r"^%[0A-Z]\s", text or "", re.M):
            entries = parse_endnote(text or "")
            meta["format"] = "endnote"
        elif fmt == "json" or (text or "").lstrip().startswith("{") or re.match(r"^\s*\[\s*[\{\[]", text or ""):
            entries = parse_json_records(json.loads(text))
            meta["format"] = "json"
        elif fmt == "csv":
            entries = parse_csv(text or "")
            meta["format"] = "csv"
        else:
            entries = parse_plain(text or "", style=style)
            meta["format"] = "plain"
    except Exception as exc:
        meta["warnings"].append("文献库解析失败: %s" % exc)
        entries = []

    if entries and style == "numeric" and all(e.get("ref_no") is None for e in entries):
        for i, e in enumerate(entries, 1):
            e["ref_no"] = i
            e["origin"]["ref_no"] = "implicit"
    entries = [e for e in entries if (e.get("raw") or e["fields"].get("title"))]
    for i, e in enumerate(entries, 1):
        if e.get("ref_no") is None:
            e["ref_no"] = i
            e["origin"]["ref_no"] = "implicit"
        if e.get("type") == "unknown":
            e["type"] = infer_type_from_shape(e.get("raw", "")) or infer_type(e.get("raw", "")) or "unknown"
    meta["count"] = len(entries)
    meta["by_type"] = {}
    for e in entries:
        meta["by_type"][e["type"]] = meta["by_type"].get(e["type"], 0) + 1
    return entries, meta
