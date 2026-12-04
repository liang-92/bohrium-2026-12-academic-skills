# -*- coding: utf-8 -*-
"""Field-completeness and style checks, plus reference-list formatting."""
from __future__ import annotations

import datetime
import re

import common
import refparse

LABEL = {
    "authors": "作者", "title": "题名", "container": "刊名/会议名/来源",
    "year": "年份", "volume": "卷", "issue": "期", "pages": "页码",
    "doi": "DOI", "url": "URL", "publisher": "出版社", "place": "出版地",
    "institution": "学位授予单位/机构", "accessed": "访问日期",
}

# field -> severity when genuinely absent
REQUIRED = {
    "journal": [("authors", "critical"), ("title", "critical"), ("container", "major"),
                ("year", "critical"), ("pages", "minor")],
    "book": [("authors", "critical"), ("title", "critical"), ("publisher", "major"),
             ("year", "critical"), ("place", "minor")],
    "thesis": [("authors", "critical"), ("title", "critical"), ("institution", "major"),
               ("year", "critical")],
    "conference": [("authors", "critical"), ("title", "critical"), ("container", "major"),
                   ("year", "critical"), ("pages", "minor")],
    "web": [("title", "critical"), ("url", "critical"), ("accessed", "minor"),
            ("year", "minor")],
    "preprint": [("authors", "critical"), ("title", "critical"), ("year", "critical"),
                 ("url", "major")],
    "report": [("authors", "critical"), ("title", "critical"), ("institution", "major"),
               ("year", "critical")],
    "chapter": [("authors", "critical"), ("title", "critical"), ("container", "major"),
                ("publisher", "major"), ("year", "critical"), ("pages", "minor")],
    "newspaper": [("authors", "minor"), ("title", "critical"), ("container", "major"),
                  ("year", "critical")],
    "standard": [("title", "critical"), ("year", "major")],
    "patent": [("authors", "major"), ("title", "critical"), ("year", "critical")],
    "unknown": [("authors", "major"), ("title", "critical"), ("year", "major")],
}

DOI_REQUIRED_TYPES = {"journal", "preprint"}


def _issue(itype, severity, ref_no, quote, problem, fix, basis, entry=None,
           extra=None):
    issue = {
        "type": itype,
        "severity": severity,
        "location": {"paragraph": None, "ref_no": ref_no, "quote": common.exact_quote(quote, 220)},
        "problem": problem,
        "fix": fix,
        "basis": basis,
        "refs": [ref_no] if ref_no is not None else [],
        "confidence": "high",
    }
    if entry is not None:
        issue["entry_type"] = entry.get("type", "unknown")
    if extra:
        issue.update(extra)
    return issue


def _label(entry):
    if entry.get("ref_no") is not None:
        return "条目 %d" % entry["ref_no"]
    return "条目（%s）" % common.short(entry.get("raw", ""), 30)


def _missing(entry, field):
    return entry.get("origin", {}).get(field) == "missing"


def _unparsed(entry, field):
    return entry.get("origin", {}).get(field) == "unparsed"


def check_fields(entry, target_style="gb7714", source_format="plain", source_style="numeric"):
    issues = []
    etype = entry.get("type", "unknown")
    ref_no = entry.get("ref_no")
    raw = entry.get("raw", "")
    fields = entry.get("fields", {})
    label = _label(entry)

    if etype == "unknown":
        if entry.get("parse_confidence") == "low" or source_format == "plain":
            issues.append(_issue(
                "type_unknown", "minor", ref_no, raw,
                "%s 的文献类型无法确定，无法按五类规范检查字段。" % label,
                "补上 GB/T 7714 类型标识（[J]/[M]/[D]/[C]/[EB/OL]），或按内容判断类型。",
                "条目中没有类型标识，形态也未匹配期刊/专著/学位论文/会议/网页。",
                entry,
            ))
        return _with_fixed(issues, entry, target_style)

    for field, severity in REQUIRED.get(etype, []):
        if target_style in ("apa", "apa7") and field in ("accessed", "place"):
            continue
        if _missing(entry, field):
            issues.append(_issue(
                "missing_field", severity, ref_no, raw,
                "%s（%s）缺少%s（%s）。" % (label, refparse.TYPE_LABEL.get(etype, etype),
                                          LABEL.get(field, field), field),
                "在条目中补%s；无法从材料确认时写 not_reported，不要编造。" % LABEL.get(field, field),
                "条目按 %s 解析，%s 字段为空且不属于“无法解析”。" % (etype, field),
                entry,
                {"field": field},
            ))

    doi = fields.get("doi", "")
    if etype in DOI_REQUIRED_TYPES and not doi:
        issues.append(_issue(
            "missing_doi", "minor", ref_no, raw,
            "%s 未给出 DOI（七要素之一）。" % label,
            "查到 DOI 后补为 https://doi.org/…；确实没有 DOI 时写 not_reported。",
            "七要素检查要求作者、题名、刊名、年、卷（期）、页码、DOI；本条 DOI 为空。",
            entry,
            {"field": "doi"},
        ))

    year = fields.get("year", "")
    if year and year.lower() != "n.d.":
        if not re.fullmatch(r"(?:18|19|20)\d{2}[a-z]?", year):
            issues.append(_issue(
                "year_invalid", "major", ref_no, raw,
                "%s 的年份“%s”不是四位年份。" % (label, year),
                "改为四位出版年；无法确认时写 not_reported。",
                "year 字段值不符合 YYYY。",
                entry,
            ))
        else:
            y = int(year[:4])
            this_year = datetime.date.today().year
            if y < 1800 or y > this_year + 1:
                issues.append(_issue(
                    "year_suspicious", "major", ref_no, raw,
                    "%s 的年份 %s 超出合理范围（1800–%d）。" % (label, year, this_year + 1),
                    "核对是否把卷号、页码或访问日期误当年份。",
                    "year=%s，晚于当前年份+1 或早于 1800。" % year,
                    entry,
                ))

    if "doi" in raw.lower() or re.search(r"\b10\.\d", raw):
        if not doi or not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
            issues.append(_issue(
                "doi_malformed", "minor", ref_no, raw,
                "%s 中出现 DOI 字样，但没有解析出合法 DOI。" % label,
                "改为 10.xxxx/xxxx 形式；不要保留 doi: 前缀或尾部标点。",
                "DOI 正则未匹配到 10.<4–9 位注册号>/<后缀>。",
                entry,
            ))

    pages = fields.get("pages", "")
    if pages:
        if re.search(r"^\-|\-$", pages):
            issues.append(_issue(
                "pages_malformed", "minor", ref_no, raw,
                "%s 的页码“%s”只有一端。" % (label, pages),
                "补全起止页，例如 45-67；单页文献写单页。",
                "pages 字段以连字符开头或结尾。",
                entry,
            ))
    if etype in ("journal", "conference", "chapter") and not fields.get("volume") and not _unparsed(entry, "volume"):
        if etype == "journal":
            issues.append(_issue(
                "missing_volume", "minor", ref_no, raw,
                "%s 缺少卷号（期号可选的期刊仍需卷）。" % label,
                "补卷号；只有期号时按期刊实际标注写。",
                "期刊条目无 volume 字段。",
                entry,
                {"field": "volume"},
            ))

    if target_style == "gb7714" and source_format == "plain" and source_style == "numeric":
        looks_apa = bool(re.search(r"\(\s*(?:18|19|20)\d{2}[a-z]?\s*\)", raw))
        if not looks_apa and not re.search(r"\[(?:EB|DB|J|M|D|C|N|R|S|P|A|Z|G)(?:/OL)?\]", raw, re.I):
            issues.append(_issue(
                "missing_type_marker", "major", ref_no, raw,
                "%s 缺少 GB/T 7714 文献类型标识。" % label,
                "在题名后补 [J]/[M]/[D]/[C]/[EB/OL] 等标识。",
                "GB/T 7714—2015 顺序编码制要求题名后带类型标识；本条未见。",
                entry,
            ))

    authors = fields.get("authors", [])
    if len(authors) > 3 and target_style == "gb7714":
        if not re.search(r"(等|et\s+al)", raw, re.I):
            issues.append(_issue(
                "author_etal_style", "info", ref_no, raw,
                "%s 列出 %d 位作者，未按 GB/T 7714 用“等/et al.”截断。" % (label, len(authors)),
                "保留前 3 位，其后加“等”或“et al.”（依语种）。",
                "GB/T 7714—2015 规定超过 3 位作者只列前 3 位。",
                entry,
            ))

    return _with_fixed(issues, entry, target_style)


def _with_fixed(issues, entry, target_style):
    """Attach a normalized entry text so each finding has an actionable target."""
    if not issues:
        return issues
    fixed = format_entry(entry, target_style, entry.get("ref_no"))
    if fixed:
        for it in issues:
            it.setdefault("fixed_entry", fixed)
    return issues


def _gb_author(a):
    a = (a or "").strip().replace("{", "").replace("}", "")
    if "," in a:
        family, given = a.split(",", 1)
        family = family.strip()
        given = re.sub(r"\\([\"'`^~=\.])([A-Za-z])", r"\2", given)
        given = re.sub(r"\\[A-Za-z]+\s*", "", given)
        given = given.replace("{", "").replace("}", "")
        tokens = re.findall(r"[A-Za-z]+", given)
        given = " ".join(tok[0] if len(tok) > 1 else tok for tok in tokens)
        return ("%s %s" % (family, given)).strip()
    return a.strip(" .")


def _fmt_authors_gb(authors, raw):
    authors = [a for a in (authors or []) if str(a).strip().lower() not in ("others", "et al", "et al.")]
    if not authors:
        return ""
    names = [_gb_author(a) for a in authors]
    if re.search(r"\bet\s+al\b|\bothers\b", raw or "", re.I) and names:
        return ", ".join(names) + (", 等" if common.has_cjk(raw) else ", et al")
    if len(names) > 3:
        head = ", ".join(names[:3])
        return head + (", 等" if common.has_cjk(raw) else ", et al")
    return ", ".join(names)


def _fmt_authors_apa(authors):
    if not authors:
        return ""
    cleaned = []
    for a in authors:
        s = a.strip()
        if "," in s:
            surname, given = s.split(",", 1)
            given = given.strip()
            initials = " ".join(x[0] + "." for x in re.findall(r"[A-Za-z]+", given))
            cleaned.append((surname.strip() + (", " + initials if initials else "")).strip())
        else:
            tokens = s.split()
            if (len(tokens) == 2 and re.fullmatch(r"[A-Z]{1,3}", tokens[1])):
                cleaned.append("%s, %s." % (tokens[0], tokens[1][0]))
            elif len(tokens) >= 2:
                # No comma: keep organizations ("National Center") and
                # already-inverted names intact instead of guessing a surname.
                cleaned.append(s)
            else:
                cleaned.append(s)
    if len(cleaned) == 1:
        return cleaned[0]
    if len(cleaned) <= 20:
        return ", ".join(cleaned[:-1]) + ", & " + cleaned[-1]
    return ", ".join(cleaned[:19]) + ", ... " + cleaned[-1]


def _doi_tail_gb(doi):
    return ("DOI: %s." % doi) if doi else ""


def format_entry(entry, target_style="gb7714", number=None):
    f = entry.get("fields", {})
    etype = entry.get("type", "unknown")
    if not f.get("title"):
        return ""
    authors = f.get("authors", [])
    title = f.get("title", "").strip(" .").replace("{", "").replace("}", "")
    title = re.sub(r"^(?:[A-Z][A-Za-z\-']+\s+[A-Z]\.?\s*,\s*)+", "", title).strip(" .")
    year = f.get("year", "")
    pages = f.get("pages", "")
    doi = f.get("doi", "")

    if target_style in ("apa", "apa7"):
        au = _fmt_authors_apa(authors)
        if au and not au.endswith("."):
            au += "."
        year_display = year or "n.d."
        title_display = title if title.endswith((".", "?", "!")) else title + "."
        head = ("%s (%s). %s" % (au, year_display, title_display)).strip()
        if etype == "journal":
            tail = (" %s" % f.get("container", "")) if f.get("container") else ""
            if f.get("volume"):
                tail += (", %s" % f["volume"]) if tail else (" %s" % f["volume"])
            if f.get("issue"):
                tail += ("(%s)" % f["issue"]) if f.get("volume") else (", (%s)" % f["issue"] if tail else "(%s)" % f["issue"])
            if pages:
                tail += ", %s" % pages
            tail = tail.rstrip()
            if tail:
                tail += "."
            if doi:
                tail += " https://doi.org/%s" % doi
            elif f.get("url"):
                tail += " %s" % f["url"].strip()
            return (head + tail).strip()
        if etype == "book":
            pub = f.get("publisher", "").strip(" .")
            return ("%s %s." % (head, pub)).strip() if pub else head
        if etype == "report":
            pub = (f.get("publisher") or f.get("institution") or "").strip(" .")
            return ("%s %s." % (head, pub)).strip() if pub else head
        if etype == "thesis":
            degree = f.get("degree") or "Doctoral dissertation"
            inst = f.get("institution", "")
            detail = "(%s, %s)" % (degree, inst) if inst else "(%s)" % degree
            base = ("%s (%s). %s" % (au, year_display, title.rstrip(" ."))).strip()
            return ("%s %s." % (base, detail)).strip()
        if etype in ("conference", "chapter"):
            container = re.sub(r"^In\s+", "", f.get("container", ""), flags=re.I).strip()
            editors = f.get("editors", "").strip(" .")
            if not container:
                tail = ""
                if f.get("publisher"):
                    tail = " %s." % f["publisher"].rstrip(".")
                if doi:
                    tail += " https://doi.org/%s" % doi
                elif f.get("url"):
                    tail += " %s" % f["url"].strip()
                return (head + tail).strip()
            if etype == "chapter" and editors:
                tail = " In %s (Ed.), %s" % (editors, container)
            else:
                tail = " In %s" % container
            if pages:
                tail += " (pp. %s)" % pages
            tail = tail.rstrip(".") + "."
            if f.get("publisher"):
                tail += " %s" % f["publisher"].rstrip(".") + "."
            if doi:
                tail += " https://doi.org/%s" % doi
            elif f.get("url"):
                tail += " %s" % f["url"].strip()
            return (head + tail).strip()
        if etype in ("web", "preprint"):
            parts = [head]
            if f.get("container"):
                parts.append(f["container"].rstrip(".") + ".")
            if f.get("url"):
                parts.append(f["url"])
            elif f.get("doi"):
                parts.append("https://doi.org/%s" % f["doi"])
            return " ".join(parts).strip()
        return ("%s %s" % (head, doi or f.get("url", ""))).strip()

    # GB/T 7714—2015 / default numeric
    au = _fmt_authors_gb(authors, entry.get("raw", ""))
    prefix = ("[%d] " % number) if number is not None else ""
    marker = refparse.TYPE_MARKER.get(etype, "[Z]")
    head = "%s%s%s%s" % (prefix, (au + ". ") if au else "", title, marker)
    if etype == "journal":
        container = f.get("container", "").strip()
        if container and year:
            pub = "%s, %s" % (container, year)
        else:
            pub = container or year
        s = "%s. %s" % (head, pub) if pub else head + "."
        if f.get("volume"):
            s += ", %s" % f["volume"]
        if f.get("issue"):
            s += "(%s)" % f["issue"]
        if pages:
            s += ": %s" % pages
        s = s.rstrip() + "."
        if doi:
            s += " " + _doi_tail_gb(doi)
        return s
    if etype == "book":
        place = f.get("place", "").strip(" .")
        publisher = f.get("publisher", "").strip(" .")
        if place and publisher:
            pub_part = "%s: %s" % (place, publisher)
        else:
            pub_part = publisher or place
        if pub_part and year:
            pub_part += ", %s" % year
        elif year:
            pub_part = year
        s = "%s. %s" % (head, pub_part) if pub_part else head + "."
        if pages:
            s += (": %s" % pages) if pub_part else (" %s" % pages)
        return s.rstrip(" ,") + "."
    if etype == "thesis":
        place = f.get("place", "").strip(" .")
        institution = f.get("institution", "").strip(" .")
        if place or institution:
            geo = ((place + ": ") if place and institution else place) + institution
            base = "%s. %s" % (head, geo)
            if year:
                base += (", %s" % year) if institution else (" %s" % year)
        else:
            base = head + "."
            if year:
                base += " %s" % year
        return base.rstrip(" ,") + "."
    if etype == "conference":
        place = (f.get("place") + ": ") if f.get("place") else ""
        publisher = (f.get("publisher", "") + ", ") if f.get("publisher") else ""
        container = f.get("container", "").strip()
        s = (head + "//" + container) if container else head
        s += ". %s%s%s" % (place, publisher, year)
        if pages:
            s += ": %s" % pages
        s = s.rstrip(" ,")
        if doi:
            s += ". DOI: %s" % doi
        return s if s.endswith(".") else s + "."
    if etype in ("web", "preprint"):
        acc = f.get("accessed", "")
        date = "(%s)" % year if year else ""
        acc_part = "[%s]" % acc if acc else ""
        link = f.get("url", "")
        if not link and doi:
            link = "https://doi.org/%s" % doi
        text = head + "."
        container = f.get("container", "").strip(" .")
        if container:
            text += " " + container + "."
        if date:
            text += " " + date
            if not acc_part:
                text += "."
        if acc_part:
            text += (acc_part if date else " " + acc_part)
        if link:
            text += ("." if not text.endswith(".") else "") + " " + link
        return text if text.endswith(".") else text + "."
    if etype == "report":
        inst = (f.get("institution") or f.get("publisher") or "").strip(" .")
        if inst and year:
            return "%s. %s, %s." % (head, inst, year)
        if inst:
            return "%s. %s." % (head, inst)
        return "%s. %s." % (head, year) if year else head + "."
    if etype == "chapter":
        place = (f.get("place") + ": ") if f.get("place") else ""
        publisher = (f.get("publisher", "") + ", ") if f.get("publisher") else ""
        container = f.get("container", "").strip()
        s = (head + "//" + container) if container else head
        s += ". %s%s%s" % (place, publisher, year)
        if pages:
            s += ": %s" % pages
        s = s.rstrip(" ,")
        if doi:
            s += ". DOI: %s" % doi
        return s if s.endswith(".") else s + "."
    return head + "."


def build_reference_list(entries, target_style="gb7714", numbers=None):
    lines = []
    for e in entries:
        no = numbers.get(id(e)) if numbers else e.get("ref_no")
        text = format_entry(e, target_style, no)
        if text:
            lines.append(text)
        else:
            # Keep the original rather than inventing missing fields.
            lines.append(e.get("raw", "").strip())
    return "\n".join(lines).strip() + "\n"
