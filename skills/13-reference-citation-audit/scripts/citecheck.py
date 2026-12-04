# -*- coding: utf-8 -*-
"""Split the manuscript, extract citation markers, and run the two-way checks."""
from __future__ import annotations

import re

import common

HEADING_RE = re.compile(r"^\s*(#{1,6})\s+(.*\S)\s*$")
NUMBERED_HEADING_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)[.、]?\s+(\S.{0,38})$")
LIST_RE = re.compile(r"^\s*(?:[-*•·]|\d+[.)]|[（(]\d+[）)])\s+")
PAGE_RE = re.compile(r"^\s*\[\[page:(\d+)\]\]\s*$")
CITE_NUM_RE = re.compile(r"(?:\[|【|［)([0-9][0-9\s,，、;；\-–—~]*?)(?:\]|】|］)(?!\s*\()")
CITE_SUP_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+")
CITE_FOOT_RE = re.compile(r"\[\^(\d{1,4})\](?!:)")
CITE_LATEX_RE = re.compile(r"\\(?:up)?cite[a-zA-Z]*\*?(?:\[[^\]]*\]){0,2}\{([^{}]+)\}")
PAREN_RE = re.compile(r"[（(]([^（）()]{2,180}?)[）)]")
YEAR_TOKEN_RE = re.compile(r"(?:(?:18|19|20)\d{2}[a-z]?|n\.d\.)", re.I)
NAMED_NUM_RE = re.compile(
    r"(?<![A-Za-z\u3400-\u4dbf\u4e00-\u9fff])"
    r"([A-Z][A-Za-z\-'’]{1,30}|[\u3400-\u4dbf\u4e00-\u9fff]{2,4}(?:等|等人))"
    r"(?:\s*(?:et\s+al\.?|等))?\s*(?:[（(]((?:18|19|20)\d{2})[）)])?\s*"
    r"(?:\[|【)(\d+(?:\s*[-–,，]\s*\d+)*)(?:\]|】)"
)
NARRATIVE_RE = re.compile(
    r"(?<![A-Za-z])((?:[A-Z][A-Za-z\-'’]{1,30}(?:\s+et\s+al\.?)?"
    r"(?:\s*(?:,\s*and|,\s*&|,|&|and)\s*(?:[A-Z][A-Za-z\-'’]{1,30}|et\s+al\.?))*)"
    r"|[\u3400-\u4dbf\u4e00-\u9fff]{2,4}(?:\s*[和与及、]\s*[\u3400-\u4dbf\u4e00-\u9fff]{2,4})*(?:\s*等)?)"
    r"\s*[（(]((?:(?:18|19|20)\d{2}[a-z]?|n\.d\.))[）)]"
)
ORG_TAIL = (r"(?:Organization|Organisation|Association|Institute|Institution|Center|Centre|"
            r"University|College|Department|Ministry|Agency|Committee|Council|Society|"
            r"Federation|Commission|Office|Bureau|Foundation|Bank|Nations|Statistics|"
            r"Information|Administration)")
ORG_NARRATIVE_RE = re.compile(
    r"(?<![A-Za-z])((?:[A-Z][A-Za-z\-'’]+\s+|(?:of|for|and|the|on|in)\s+){1,10}"
    + ORG_TAIL + r")\s*[（(]((?:(?:18|19|20)\d{2}[a-z]?|n\.d\.))[）)]"
)
CN_ORG_TAIL = r"(?:研究所|研究院|科学院|大学|学院|委员会|协会|中心|公司|集团|医院|出版社|图书馆|统计局|卫生部|教育部)"
CN_ORG_NARRATIVE_RE = re.compile(
    r"([\u4e00-\u9fff]{2,30}" + CN_ORG_TAIL + r")\s*[（(]((?:(?:18|19|20)\d{2}))[）)]"
)

STOP_NAMES = {
    "study", "studies", "research", "result", "results", "data", "table", "figure",
    "report", "review", "reviewed", "this", "these", "it", "they", "however", "in",
    "the", "a", "an", "we", "our", "trial", "analysis", "method", "methods", "article",
    "paper", "work", "author", "authors", "reference", "references", "section",
    "doi", "url", "http", "https", "www", "pdf", "csv", "json", "bibtex", "gb", "gbt",
    "fig", "eq", "eqs", "no", "vol", "pp", "accessed", "available", "retrieved",
    "supplementary", "appendix", "note", "notes",
}


def _join_lines(parts):
    out = ""
    for part in parts:
        p = part.strip()
        if not p:
            continue
        if not out:
            out = p
            continue
        if out.endswith("-") and re.match(r"^[a-z]", p):
            out = out[:-1] + p
        elif common.has_cjk(out[-1:]) and common.has_cjk(p[:1]):
            out += p
        else:
            out += " " + p
    return out.strip()


def split_paragraphs(text):
    """Paragraphs with stable ids; headings update the current section."""
    paras = []
    current = []
    current_start = 0
    section = ""
    page = 1
    pos = 0
    counter = 0

    def flush():
        nonlocal current, counter
        if not current:
            return
        body = _join_lines(current)
        if body.strip():
            counter += 1
            paras.append({
                "id": "P%03d" % counter,
                "text": body.strip(),
                "section": section,
                "page": page,
                "kind": "body",
            })
        current = []

    for line in text.split("\n"):
        m_page = PAGE_RE.match(line)
        if m_page:
            flush()
            page = int(m_page.group(1))
            pos += len(line) + 1
            continue
        if not line.strip():
            flush()
            pos += len(line) + 1
            continue
        m_head = HEADING_RE.match(line)
        m_num = NUMBERED_HEADING_RE.match(line)
        if m_head or (m_num and not re.search(r"[。！？.!?；;]$", line.strip())):
            flush()
            title = (m_head.group(2) if m_head else m_num.group(2)).strip()
            section = title
            counter += 1
            paras.append({
                "id": "P%03d" % counter,
                "text": line.strip(),
                "section": section,
                "page": page,
                "kind": "heading",
            })
            pos += len(line) + 1
            continue
        if LIST_RE.match(line) and current:
            flush()
        current.append(line)
        pos += len(line) + 1
    flush()
    return paras


def expand_numbers(token):
    """Expand '1,3-5' into [1,3,4,5] plus a list of malformed fragments."""
    nums = []
    bad = []
    for part in re.split(r"[,，、;；]", token):
        p = part.strip()
        if not p:
            continue
        m = re.fullmatch(r"(\d{1,4})\s*[-–—~]\s*(\d{1,4})", p)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a > b:
                bad.append(p)
                continue
            if b - a > 200:
                bad.append(p)
                continue
            nums.extend(range(a, b + 1))
        elif re.fullmatch(r"\d{1,4}", p):
            nums.append(int(p))
        else:
            bad.append(p)
    seen = []
    for n in nums:
        if n not in seen:
            seen.append(n)
    return seen, bad


def _surname_from_authors(authors_text):
    s = (authors_text or "").strip()
    s = re.sub(r"^(and|&)\s+", "", s, flags=re.I)
    s = re.sub(r"\s*(?:et\s+al\.?|等人?|等).*$", "", s, flags=re.I)
    s = re.split(r"[&]|\band\b|[和与及、]|;|；", s)[0]
    s = re.split(r"[,，]", s)[0].strip()
    return s.strip(" .。")


def extract_citations(paras, style):
    cites = []
    malformed = []
    for para in paras:
        if para["kind"] == "heading":
            continue
        text = para["text"]
        numeric_spans = {}

        for m in CITE_NUM_RE.finditer(text):
            token = m.group(1)
            nums, bad = expand_numbers(token)
            if bad:
                malformed.append({
                    "paragraph": para["id"], "section": para["section"],
                    "quote": common.sentence_span(text, m.start(), m.end()),
                    "raw": m.group(0), "bad": bad,
                })
            if not nums:
                continue
            cite = {
                "kind": "numeric",
                "raw": m.group(0),
                "numbers": nums,
                "start": m.start(),
                "end": m.end(),
                "paragraph": para["id"],
                "section": para["section"],
                "quote": common.sentence_span(text, m.start(), m.end()),
                "named": None,
            }
            cites.append(cite)
            numeric_spans[(m.start(), m.end())] = cite

        for m in CITE_SUP_RE.finditer(text):
            # Avoid exponents such as 10² and chemical charges.
            if m.start() > 0 and re.match(r"[A-Za-z0-9]", text[m.start() - 1]):
                continue
            if m.end() < len(text) and re.match(r"[A-Za-z0-9]", text[m.end()]):
                continue
            token = m.group(0).translate(str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789"))
            nums, bad = expand_numbers(token)
            if not nums:
                continue
            cite = {
                "kind": "numeric_superscript",
                "raw": m.group(0),
                "numbers": nums,
                "start": m.start(),
                "end": m.end(),
                "paragraph": para["id"],
                "section": para["section"],
                "quote": common.sentence_span(text, m.start(), m.end()),
                "named": None,
            }
            cites.append(cite)
            numeric_spans[(m.start(), m.end())] = cite

        foot_spans = set()
        for m in CITE_FOOT_RE.finditer(text):
            cites.append({
                "kind": "footnote",
                "raw": m.group(0),
                "numbers": [int(m.group(1))],
                "start": m.start(),
                "end": m.end(),
                "paragraph": para["id"],
                "section": para["section"],
                "quote": common.sentence_span(text, m.start(), m.end()),
                "named": None,
            })
            foot_spans.add((m.start(), m.end()))

        for m in CITE_LATEX_RE.finditer(text):
            keys = [k.strip() for k in m.group(1).split(",") if k.strip()]
            cites.append({
                "kind": "latex_key",
                "raw": m.group(0),
                "keys": keys,
                "numbers": [],
                "start": m.start(),
                "end": m.end(),
                "paragraph": para["id"],
                "section": para["section"],
                "quote": common.sentence_span(text, m.start(), m.end()),
                "named": None,
            })

        if style == "author_year":
            seen_spans = set()
            for m in PAREN_RE.finditer(text):
                content = m.group(1)
                if not YEAR_TOKEN_RE.search(content):
                    continue
                pieces = [p.strip() for p in re.split(r"[;；]", content) if p.strip()]
                # APA: (Smith, Lee, & Wang, 2020) is one multi-author citation.
                multi = len(pieces) > 1
                if len(pieces) >= 2 and re.match(r"^(?:&|and)\s+", pieces[-1], re.I):
                    pieces = [", ".join(pieces)]
                    multi = False
                for piece_raw in pieces:
                    piece = piece_raw
                    piece_start = text.find(piece_raw, m.start(1))
                    piece_end = piece_start + len(piece_raw) if piece_start >= 0 else m.end()
                    piece = re.sub(r"[,，]\s*(?:pp?\.?|p\.)\s*[\d\-–—]+", "", piece)
                    piece = re.sub(r"[：:]\s*\d+(?:\s*[-–—]\s*\d+)?\s*$", "", piece)
                    pm = re.match(r"^(?P<auth>.+?)[,，]\s*(?P<year>(?:(?:18|19|20)\d{2}[a-z]?|n\.d\.))\s*$", piece)
                    if not pm:
                        pm = re.match(r"^(?P<auth>.+?)\s+(?P<year>(?:(?:18|19|20)\d{2}[a-z]?|n\.d\.))\s*$", piece)
                    if not pm:
                        continue
                    auth = pm.group("auth").strip(" ,，")
                    if not auth or re.fullmatch(r"(?:18|19|20)\d{2}[a-z]?", auth):
                        continue
                    if auth.lower() in STOP_NAMES:
                        continue
                    c_start = piece_start if multi and piece_start >= 0 else m.start()
                    c_end = piece_end if multi and piece_start >= 0 else m.end()
                    cites.append({
                        "kind": "author_year",
                        "raw": text[c_start:c_end] if multi else "(%s)" % content,
                        "authors_text": auth,
                        "surname": _surname_from_authors(auth),
                        "year": pm.group("year"),
                        "numbers": [],
                        "start": c_start,
                        "end": c_end,
                        "paragraph": para["id"],
                        "section": para["section"],
                        "quote": common.sentence_span(text, c_start, c_end),
                        "named": None,
                    })
                    seen_spans.add((c_start, c_end))
            for m in CN_ORG_NARRATIVE_RE.finditer(text):
                span = (m.start(), m.end())
                if any(a <= m.start() < b for a, b in seen_spans):
                    continue
                name = m.group(1).strip()
                cites.append({
                    "kind": "author_year",
                    "raw": m.group(0),
                    "authors_text": name,
                    "surname": _surname_from_authors(name),
                    "year": m.group(2),
                    "numbers": [],
                    "start": m.start(),
                    "end": m.end(),
                    "paragraph": para["id"],
                    "section": para["section"],
                    "quote": common.sentence_span(text, m.start(), m.end()),
                    "named": None,
                    "narrative": True,
                })
                seen_spans.add(span)
            for m in ORG_NARRATIVE_RE.finditer(text):
                span = (m.start(), m.end())
                if any(a <= m.start() < b for a, b in seen_spans):
                    continue
                name = re.sub(r"^The\s+", "", m.group(1).strip(), flags=re.I)
                if name.lower() in STOP_NAMES:
                    continue
                cites.append({
                    "kind": "author_year",
                    "raw": m.group(0),
                    "authors_text": name,
                    "surname": _surname_from_authors(name),
                    "year": m.group(2),
                    "numbers": [],
                    "start": m.start(),
                    "end": m.end(),
                    "paragraph": para["id"],
                    "section": para["section"],
                    "quote": common.sentence_span(text, m.start(), m.end()),
                    "named": None,
                    "narrative": True,
                })
                seen_spans.add(span)
            for m in NARRATIVE_RE.finditer(text):
                span = (m.start(), m.end())
                if any(a <= m.start() < b for a, b in seen_spans):
                    continue
                name = m.group(1)
                if name.lower() in STOP_NAMES:
                    continue
                cites.append({
                    "kind": "author_year",
                    "raw": m.group(0),
                    "authors_text": name,
                    "surname": _surname_from_authors(name),
                    "year": m.group(2),
                    "numbers": [],
                    "start": m.start(),
                    "end": m.end(),
                    "paragraph": para["id"],
                    "section": para["section"],
                    "quote": common.sentence_span(text, m.start(), m.end()),
                    "named": None,
                    "narrative": True,
                })

        if style == "numeric":
            for m in NAMED_NUM_RE.finditer(text):
                name = re.sub(r"(等|等人)$", "", m.group(1)).strip()
                name = re.split(r"(?:和|与|及|、|\band\b|&)", name)[0].strip()
                if name.lower() in STOP_NAMES or len(name) < 2:
                    continue
                bracket_start = m.start(3) - 1
                bracket_end = m.end()
                target = None
                for (a, b), cite in numeric_spans.items():
                    if a <= bracket_start < b:
                        target = cite
                        break
                if target is not None:
                    target["named"] = {"name": name, "year": m.group(2) or ""}
                else:
                    nums, _ = expand_numbers(m.group(3))
                    if nums:
                        cites.append({
                            "kind": "numeric",
                            "raw": m.group(0),
                            "numbers": nums,
                            "start": m.start(),
                            "end": m.end(),
                            "paragraph": para["id"],
                            "section": para["section"],
                            "quote": common.sentence_span(text, m.start(), m.end()),
                            "named": {"name": name, "year": m.group(2) or ""},
                        })
    return cites, malformed


def resolve_keys(cites, entries):
    """Convert LaTeX \\cite{key} citations to numbers when every key resolves."""
    key_to_no = {e.get("key"): e.get("ref_no") for e in entries if e.get("key")}
    unresolved = []
    for c in cites:
        if c.get("kind") != "latex_key":
            continue
        nums = [key_to_no.get(k) for k in c.get("keys", [])]
        c["was_latex"] = True
        if all(n is not None for n in nums):
            c["kind"] = "numeric"
            c["numbers"] = [int(n) for n in nums]
            c["raw_key"] = c["raw"]
        else:
            c["missing_keys"] = [k for k, n in zip(c.get("keys", []), nums) if n is None]
            unresolved.append(c)
    return unresolved


def check_latex_keys(cites, entries):
    key_to_no = {e.get("key"): e.get("ref_no") for e in entries if e.get("key")}
    issues = []
    for c in cites:
        miss = c.get("missing_keys") or []
        if not miss:
            continue
        issues.append({
            "type": "dangling_key",
            "severity": "critical",
            "location": {"paragraph": c["paragraph"], "ref_no": None, "quote": c["quote"]},
            "problem": "正文引用键 %s 在文献表中没有对应条目。" % "、".join(miss),
            "fix": "在 .bib 中补入对应条目，或把 \\cite 改为已存在的键。",
            "basis": "文献表键集合为 %s；缺少 %s。" % (
                "、".join(sorted(str(k) for k in key_to_no)) or "空", "、".join(miss)),
            "refs": [],
            "confidence": "high",
        })
    return issues


def detect_style(case, paras, entries):
    hint = case.style_hint if case.style_hint in ("numeric", "author_year", "footnote") else ""
    if any(re.search(r"\\(?:up)?cite[a-zA-Z]*\*?(?:\[[^\]]*\]){0,2}\{", para["text"])
           for para in paras if para["kind"] != "heading"):
        return "numeric", "latex_keys"
    counts = {"numeric": 0, "author_year": 0, "footnote": 0}
    for para in paras:
        if para["kind"] == "heading":
            continue
        counts["numeric"] += len(CITE_NUM_RE.findall(para["text"]))
        for sm in CITE_SUP_RE.finditer(para["text"]):
            if sm.start() > 0 and re.match(r"[A-Za-z0-9]", para["text"][sm.start() - 1]):
                continue
            if sm.end() < len(para["text"]) and re.match(r"[A-Za-z0-9]", para["text"][sm.end()]):
                continue
            counts["numeric"] += 1
        counts["footnote"] += len(CITE_FOOT_RE.findall(para["text"]))
        for m in PAREN_RE.finditer(para["text"]):
            content = m.group(1)
            if YEAR_TOKEN_RE.search(content) and (
                    re.search(r"[,，]", content) or
                    re.match(r"^[A-Za-z\u4e00-\u9fff][^\d]{1,60}\s+(?:18|19|20)\d{2}", content)):
                counts["author_year"] += 1
        counts["author_year"] += len(NARRATIVE_RE.findall(para["text"]))
    if counts["footnote"] and counts["footnote"] >= max(counts["numeric"], counts["author_year"]):
        return "footnote", "manuscript_pattern"
    if counts["numeric"] and counts["numeric"] >= counts["author_year"]:
        if counts["numeric"] == counts["author_year"] and hint:
            return hint, "case_declared_tiebreak"
        return "numeric", "manuscript_pattern"
    if counts["author_year"]:
        if counts["author_year"] == counts["numeric"] and hint:
            return hint, "case_declared_tiebreak"
        return "author_year", "manuscript_pattern"
    if hint:
        return hint, "case_declared"
    raw_bib = getattr(case, "bib_text", "") or ""
    if re.search(r"(?m)^\s*(?:@\w+\s*\{|TY\s{2}-|%[0A-Z]\s|\[\d{1,4}\]|【\d{1,4}】|\d{1,4}[.、)])", raw_bib):
        return "numeric", "reference_marker"
    if re.search(r"(?m)^\s*[^.\n]{3,120}[（(](?:18|19|20)\d{2}", raw_bib):
        return "author_year", "reference_year"
    if any(e.get("ref_no") for e in entries):
        return "numeric", "reference_list"
    return "author_year", "reference_list"


def _issue(itype, severity, paragraph, quote, problem, fix, basis, ref_no=None,
           refs=None, confidence="high", extra=None):
    issue = {
        "type": itype,
        "severity": severity,
        "location": {
            "paragraph": paragraph,
            "ref_no": ref_no,
            "quote": quote,
        },
        "problem": problem,
        "fix": fix,
        "basis": basis,
        "refs": list(refs or ([ref_no] if ref_no is not None else [])),
        "confidence": confidence,
    }
    if extra:
        issue.update(extra)
    return issue


def check_numeric(cites, entries, style, max_items=500):
    issues = []
    by_no = {}
    for e in entries:
        if e.get("ref_no") is not None:
            by_no.setdefault(e["ref_no"], []).append(e)
    list_nums = set(by_no)
    cited = []
    for c in cites:
        cited.extend(c["numbers"])
    cited_set = set(cited)

    # Duplicate numbers in the list.
    for no, group in sorted(by_no.items()):
        if len(group) > 1:
            issues.append(_issue(
                "duplicate_number", "critical", None, common.exact_quote(group[0]["raw"]),
                "文献表中编号 %d 出现 %d 次，正文无法确定指向哪一条。" % (no, len(group)),
                "合并同号条目，保留信息更全的一条；若确为两篇文献，重新编号并在正文同步。",
                "文献表编号 %d 对应 %d 条不同记录。" % (no, len(group)),
                ref_no=no, refs=[no],
            ))

    if list_nums:
        top = max(list_nums)
        for missing in range(1, top + 1):
            if missing not in list_nums:
                anchor = (by_no.get(missing - 1) or by_no.get(missing + 1) or [entries[0]])[0]
                issues.append(_issue(
                    "numbering_gap", "major", None, common.exact_quote(anchor.get("raw", "")),
                    "文献表缺编号 %d，编号不连续。" % missing,
                    "补入编号 %d 的条目；若该号已删除，按首次引用顺序整体重排。" % missing,
                    "文献表最大编号为 %d，1–%d 中缺 %d。" % (top, top, missing),
                    ref_no=missing, refs=[missing],
                ))

    dangling = sorted(cited_set - list_nums)
    for no in dangling:
        hit = next((c for c in cites if no in c["numbers"]), None)
        issues.append(_issue(
            "dangling_citation", "critical", hit["paragraph"] if hit else None,
            hit["quote"] if hit else "",
            "正文引用 [%d] 在文献表中没有对应条目。" % no,
            "在文献表补入编号 %d 的条目；若为笔误，改为已有编号并核对语义。" % no,
            "正文出现 [%d]；文献表编号集合为 %s，不含 %d。" % (
                no, _ranges(sorted(list_nums)), no),
            ref_no=no, refs=[no],
        ))

    uncited = sorted(list_nums - cited_set)
    for no in uncited:
        entry = by_no[no][0]
        issues.append(_issue(
            "uncited_reference", "major", None, common.exact_quote(entry["raw"]),
            "文献表条目 %d 在正文中从未被引用。" % no,
            "若该文献确用于支撑正文，在对应论断句补引；否则从文献表删除并重排序号。",
            "全文引用编号集合不含 %d，但文献表有条目 %d。" % (no, no),
            ref_no=no, refs=[no],
        ))

    # First-appearance order (only meaningful with explicit numbering).
    explicit = any(e.get("origin", {}).get("ref_no") == "parsed" or
                   (e.get("ref_no") is not None and e.get("origin", {}).get("ref_no") not in ("implicit",))
                   for e in entries)
    if style == "numeric" and explicit:
        first = []
        for c in cites:
            for n in c["numbers"]:
                if n not in first:
                    first.append(n)
        valid_first = [n for n in first if n in list_nums]
        jumps = []
        for a, b in zip(valid_first, valid_first[1:]):
            if b > a + 1:
                jumps.append((a, b))
        if jumps and valid_first == sorted(valid_first):
            a, b = jumps[0]
            issues.append(_issue(
                "first_citation_gap", "major",
                next(c["paragraph"] for c in cites if c["numbers"]),
                next(c["quote"] for c in cites if c["numbers"]),
                "正文首次引用编号从 %d 跳到 %d，中间编号未在正文首次出现。" % (a, b),
                "按正文首次出现顺序连续编号；检查 %d–%d 是否应被引用或从文献表删除。" % (a, b - 1),
                "首次出现序列为 %s；连续编号不应跳过首次引用号。" % valid_first[:20],
                refs=[n for pair in jumps for n in pair],
                extra={"first_appearance": valid_first, "jumps": jumps},
            ))
        if valid_first != sorted(valid_first):
            mapping = {old: i + 1 for i, old in enumerate(valid_first)}
            detail = ", ".join("%d→%d" % (k, v) for k, v in list(mapping.items())[:12])
            issues.append(_issue(
                "numbering_order", "major",
                next(c["paragraph"] for c in cites if c["numbers"]),
                next(c["quote"] for c in cites if c["numbers"]),
                "正文首次引用顺序与文献表编号不一致：%s。" % "、".join(str(n) for n in valid_first[:12]),
                "按正文首次出现顺序重排，建议映射 %s（完整表见 renumber_map.json）。" % detail,
                "顺序编码制要求编号随首次引用递增；实际首次出现序列为 %s。" % valid_first[:20],
                refs=valid_first,
                extra={"fix_map": mapping},
            ))

    # Named author / year in numeric citations.
    for c in cites:
        named = c.get("named")
        if not named:
            continue
        for no in c["numbers"]:
            group = by_no.get(no)
            if not group:
                continue
            entry = group[0]
            surname = common.first_author_surname(entry["fields"].get("authors"))
            acronyms = common.author_acronyms(entry["fields"].get("authors"))
            if (named.get("name") and surname and
                    named["name"].lower() not in [x.lower() for x in acronyms] and
                    _name_mismatch(named["name"], surname) and
                    not _name_prefix_match(named["name"], surname)):
                issues.append(_issue(
                    "author_mismatch", "major", c["paragraph"], c["quote"],
                    "正文提到“%s”，但所引条目 %d 的首作者是“%s”。" % (named["name"], no, surname),
                    "核对引用编号是否指错；若正文作者名正确，改为对应条目，反之修正正文。",
                    "正文 %s 的 [%d] 前出现作者名 %s；条目 %d 首作者为 %s。" % (
                        c["paragraph"], no, named["name"], no, surname),
                    ref_no=no, refs=[no],
                ))
            year = named.get("year")
            ey = entry["fields"].get("year")
            if year and ey and year != ey:
                issues.append(_issue(
                    "year_mismatch", "major", c["paragraph"], c["quote"],
                    "正文标注年份 %s，与条目 %d 的年份 %s 不一致。" % (year, no, ey),
                    "核对出版年；统一正文年份与条目年份。",
                    "正文 %s 的 [%d] 附近写作 (%s)；条目 %d 年份为 %s。" % (
                        c["paragraph"], no, year, no, ey),
                    ref_no=no, refs=[no],
                ))
    return issues


def _name_mismatch(a, b):
    na = re.sub(r"[^A-Za-z\u4e00-\u9fff]", "", a or "").lower()
    nb = re.sub(r"[^A-Za-z\u4e00-\u9fff]", "", b or "").lower()
    if not na or not nb:
        return False
    if na == nb:
        return False
    if len(na) <= 3 and nb.startswith(na):
        return False
    if len(nb) <= 3 and na.startswith(nb):
        return False
    return True


def _name_prefix_match(a, b):
    """Treat 'National Center' as a prefix of an organization name, not a typo."""
    na = common.norm_ws(a or "").lower()
    nb = common.norm_ws(b or "").lower()
    if not na or not nb:
        return False
    if na == nb:
        return True
    return na.startswith(nb + " ") or nb.startswith(na + " ")


def _ranges(nums):
    if not nums:
        return "空"
    nums = sorted(set(nums))
    out = []
    start = prev = nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
            continue
        out.append(str(start) if start == prev else "%d-%d" % (start, prev))
        start = prev = n
    out.append(str(start) if start == prev else "%d-%d" % (start, prev))
    return ",".join(out)


def check_author_year(cites, entries):
    issues = []
    by_surname = {}
    by_acronym = {}
    for e in entries:
        surname = common.first_author_surname(e["fields"].get("authors"))
        key = _name_key(surname)
        if key:
            by_surname.setdefault(key, []).append(e)
        for ac in common.author_acronyms(e["fields"].get("authors")):
            by_acronym.setdefault(_name_key(ac), []).append(e)
    cited_ids = set()

    for c in cites:
        key = _name_key(c.get("surname"))
        group = by_surname.get(key, [])
        if not group:
            group = by_acronym.get(key, [])
        if not group:
            for ac in common.author_acronyms([c.get("surname")]):
                group = by_acronym.get(_name_key(ac), [])
                if group:
                    break
        if not group:
            cname = (c.get("surname") or "").strip().lower()
            for e in entries:
                ename = common.norm_ws(
                    (e["fields"].get("authors") or [""])[0]).lower()
                if ename and cname and (
                        ename == cname or ename.startswith(cname + " ") or cname.startswith(ename + " ")):
                    group.append(e)
        if not group:
            fuzzy = None
            for e in entries:
                ename = common.norm_ws(
                    common.first_author_surname(e["fields"].get("authors")) or "").lower()
                if not (ename and cname and common.similarity(cname, ename) >= 0.85):
                    continue
                ey = str(e["fields"].get("year") or "")[:4]
                cy = str(c.get("year") or "")[:4]
                if cy and ey and cy != ey:
                    continue
                fuzzy = e
                break
            if fuzzy is not None:
                issues.append(_issue(
                    "author_mismatch", "major", c["paragraph"], c["quote"],
                    "正文作者“%s”与文献表首作者“%s”只差拼写，疑为同一文献。" % (
                        c.get("surname"), common.first_author_surname(fuzzy["fields"].get("authors"))),
                    "核对后把正文作者改为文献表写法；若确为不同作者，补入新条目。",
                    "作者姓氏相似度 ≥0.85，且正文年份 %s 与条目年份 %s 可对应。" % (
                        c.get("year"), fuzzy["fields"].get("year") or "缺失"),
                    ref_no=fuzzy.get("ref_no"),
                ))
                cited_ids.add(id(fuzzy))
                continue
            issues.append(_issue(
                "dangling_citation", "critical", c["paragraph"], c["quote"],
                "正文引用 (%s, %s) 在文献表中找不到对应条目。" % (c.get("surname"), c.get("year")),
                "补入该文献条目，或核对作者拼写/年份后改为已有条目。",
                "文献表首作者中没有“%s”。" % c.get("surname"),
            ))
            continue
        cy = c.get("year") or ""
        exact_year = [e for e in group if e["fields"].get("year") == cy]
        same_year = exact_year or [
            e for e in group if (e["fields"].get("year") or "")[:4] == cy[:4]]
        if not same_year:
            years = sorted({e["fields"].get("year") for e in group if e["fields"].get("year")})
            issues.append(_issue(
                "year_mismatch", "major", c["paragraph"], c["quote"],
                "正文引用 (%s, %s) 的年份在文献表中没有对应条目；该作者条目年份为 %s。" % (
                    c.get("surname"), c.get("year"), "、".join(years) or "缺失"),
                "核对年份；把正文改为正确年份，或补入该年份的版本。",
                "文献表 %s 的条目年份为 %s。" % (c.get("surname"), years),
                refs=[e["ref_no"] for e in group if e.get("ref_no") is not None],
            ))
            for e in group:
                cited_ids.add(id(e))
            continue
        if len(same_year) > 1:
            issues.append(_issue(
                "ambiguous_citation", "major", c["paragraph"], c["quote"],
                "作者 %s 在 %s 年有 %d 条文献，正文未用 a/b 区分。" % (
                    c.get("surname"), c.get("year"), len(same_year)),
                "条目加年份后缀 a/b（并与正文同步），或补充分母信息（如期刊名）区分。",
                "文献表中 (%s, %s) 对应 %d 条记录。" % (c.get("surname"), c.get("year"), len(same_year)),
                refs=[e["ref_no"] for e in same_year if e.get("ref_no") is not None],
            ))
        for e in same_year:
            cited_ids.add(id(e))

    for e in entries:
        if id(e) in cited_ids:
            continue
        issues.append(_issue(
            "uncited_reference", "major", None, common.exact_quote(e["raw"]),
            "文献表条目（%s, %s）在正文中从未被引用。" % (
                common.first_author_surname(e["fields"].get("authors")) or "作者缺失",
                e["fields"].get("year") or "年份缺失"),
            "若该文献确用于支撑正文，在对应论断句补引；否则从文献表删除。",
            "正文著者-出版年引用中没有匹配到该条目。",
            ref_no=e.get("ref_no"), refs=[e.get("ref_no")] if e.get("ref_no") is not None else [],
        ))

    # Duplicate author-year keys without suffix.
    keys = {}
    for e in entries:
        surname = common.first_author_surname(e["fields"].get("authors"))
        year = e["fields"].get("year")
        if surname and year:
            keys.setdefault((_name_key(surname), year), []).append(e)
    for (surname, year), group in sorted(keys.items()):
        if len(group) > 1:
            issues.append(_issue(
                "ambiguous_entry", "minor", None, common.exact_quote(group[0]["raw"]),
                "文献表中同一作者（%s）同一年（%s）有 %d 条，未加 a/b 后缀。" % (
                    group[0]["fields"].get("authors")[0] if group[0]["fields"].get("authors") else surname,
                    year, len(group)),
                "按 APA 规则给年份加 a/b 后缀，并在正文引用中同步。",
                "两条以上条目共享 (首作者, 年份) = (%s, %s)。" % (surname, year),
                refs=[e.get("ref_no") for e in group if e.get("ref_no") is not None],
            ))
    return issues


def _name_key(name):
    s = (name or "").lower()
    s = re.sub(r"[^a-z\u4e00-\u9fff]", "", s)
    return s


def check_malformed(malformed):
    out = []
    for item in malformed:
        out.append(_issue(
            "malformed_citation", "major", item["paragraph"], item["quote"],
            "引用标记 %s 含无法解析的编号片段：%s。" % (item["raw"], "、".join(item["bad"])),
            "改为 [1,3-5] 形式：多篇用逗号，连续范围用半角连字符，范围从小到大。",
            "解析 %s 时，片段 %s 不是数字或合法范围。" % (item["raw"], item["bad"]),
        ))
    return out


def check_citation_style(cites, style):
    """Cheap consistency checks on marker shape, not on content."""
    out = []
    if style != "numeric":
        return out
    for c in cites:
        raw = c["raw"]
        if "，" in raw or "、" in raw or "；" in raw:
            out.append(_issue(
                "citation_style", "minor", c["paragraph"], c["quote"],
                "引用标记 %s 混用了中文标点。" % raw,
                "统一为半角逗号与连字符，例如 [1,3-5]。",
                "顺序编码制标记中出现全角分隔符。",
                refs=c["numbers"],
            ))
    return out
