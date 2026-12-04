# -*- coding: utf-8 -*-
"""Explainable duplicate detection.

The rule is asymmetric on purpose: merging is a destructive action, so only
exact DOI or exact normalised title + same first author is merged.  Weaker
signals are reported as candidates and left for a human.
"""
from __future__ import annotations

import re

import common

FIELD_WEIGHT = {
    "authors": 5, "title": 5, "container": 3, "year": 3, "volume": 1,
    "issue": 1, "pages": 2, "doi": 4, "url": 2, "publisher": 2,
    "place": 1, "institution": 2, "accessed": 1,
}


def _completeness(entry):
    f = entry.get("fields", {})
    score = 0
    for k, w in FIELD_WEIGHT.items():
        if f.get(k):
            score += w
    if entry.get("parse_confidence") == "high":
        score += 2
    return score


def _issue(itype, severity, primary, secondary, problem, fix, basis, confidence="high",
           extra=None):
    refs = []
    for e in (primary, secondary):
        if e.get("ref_no") is not None:
            refs.append(e["ref_no"])
    issue = {
        "type": itype,
        "severity": severity,
        "location": {
            "paragraph": None,
            "ref_no": secondary.get("ref_no"),
            "quote": common.exact_quote(secondary.get("raw", ""), 220),
        },
        "problem": problem,
        "fix": fix,
        "basis": basis,
        "refs": sorted(set(refs)),
        "confidence": confidence,
    }
    if extra:
        issue.update(extra)
    return issue


def _year_number(value):
    m = re.search(r"(?:18|19|20)\d{2}", str(value or ""))
    return int(m.group(0)) if m else None


def _same_biblio(a, b):
    """Same container/year/volume/issue/pages, allowing one missing DOI."""
    checked = 0
    for field in ("container", "volume", "issue", "pages", "year"):
        if field == "year":
            ya, yb = _year_number(a["fields"].get("year")), _year_number(b["fields"].get("year"))
            if ya is None or yb is None:
                continue
            checked += 1
            if ya != yb:
                return False
            continue
        va = common.norm_title(a["fields"].get(field) or "")
        vb = common.norm_title(b["fields"].get(field) or "")
        if not va or not vb:
            continue
        checked += 1
        if va != vb:
            return False
    return checked >= 3


def _same_author(a, b):
    sa = common.first_author_surname(a.get("fields", {}).get("authors"))
    sb = common.first_author_surname(b.get("fields", {}).get("authors"))
    if not sa or not sb:
        return False
    return re.sub(r"[^a-z\u4e00-\u9fff]", "", sa.lower()) == re.sub(r"[^a-z\u4e00-\u9fff]", "", sb.lower())


def _doi_kind(doi, entry=None):
    d = (doi or "").lower()
    if "10.48550" in d or "arxiv" in d:
        return "preprint"
    if entry:
        if entry.get("type") == "preprint":
            return "preprint"
        f = entry.get("fields", {})
        blob = " ".join(str(f.get(k, "")) for k in ("container", "note", "url", "publisher")).lower()
        if ("arxiv" in blob or "biorxiv" in blob or "medrxiv" in blob
                or "chemrxiv" in blob or "preprint" in blob):
            return "preprint"
    return "published"


def find_duplicates(entries, merge_missing_doi=True):
    """Return (issues, merge_groups).  Each group is a list of entries."""
    issues = []
    merge_groups = []
    version_primaries = []
    used = set()

    # 1) Exact DOI.
    by_doi = {}
    for e in entries:
        doi = common.norm_doi(e["fields"].get("doi"))
        if doi:
            by_doi.setdefault(doi, []).append(e)
    for doi, group in sorted(by_doi.items()):
        if len(group) < 2:
            continue
        primary = max(group, key=_completeness)
        for other in group:
            if other is primary:
                continue
            issues.append(_issue(
                "duplicate_entry", "major", primary, other,
                "%s 与 %s 的 DOI 相同（%s），是同一文献的重复著录。" % (
                    _no(primary), _no(other), doi),
                "合并为一条，保留字段更全的%s，删除另一条并重排编号。" % _no(primary),
                "两条 DOI 归一化后完全一致：%s。" % doi,
                extra={"merge_basis": "doi_exact", "primary_ref_no": primary.get("ref_no"),
                       "secondary_ref_no": other.get("ref_no")},
            ))
        merge_groups.append(group)
        used.update(id(x) for x in group)

    # 2) Exact normalised title + same first author, no conflicting DOI.
    by_title = {}
    for e in entries:
        if id(e) in used:
            continue
        t = common.norm_title(e["fields"].get("title"))
        if len(t) >= 12:
            by_title.setdefault(t, []).append(e)
    for title, group in sorted(by_title.items()):
        if len(group) < 2:
            continue
        # Split by first author so same-title different-author works are not merged.
        buckets = {}
        for e in group:
            key = common.first_author_surname(e["fields"].get("authors")).lower()
            buckets.setdefault(key, []).append(e)
        for key, bucket in buckets.items():
            if len(bucket) < 2:
                continue
            # A database export often drops the DOI while keeping every other
            # bibliographic field.  That is a true duplicate, not merely a
            # DOI conflict; merge it before reporting the remaining conflict.
            no_doi = [x for x in bucket if not common.norm_doi(x["fields"].get("doi"))]
            handled = set()
            for other in no_doi:
                match = next((x for x in bucket
                              if id(x) != id(other)
                              and common.norm_doi(x["fields"].get("doi"))
                              and _same_biblio(x, other)), None)
                if match is None:
                    continue
                issues.append(_issue(
                    "duplicate_entry", "major", match, other,
                    "%s 与 %s 题名、年卷期页一致，但后者缺少 DOI，是同一记录的重复导出。" % (
                        _no(match), _no(other)),
                    "合并为一条，保留字段更全的%s，删除重复导出。" % _no(match),
                    "题名归一化一致，刊名/年/卷期/页码一致；仅 DOI 缺失。",
                    extra={"merge_basis": "same_biblio_missing_doi",
                           "primary_ref_no": match.get("ref_no"),
                           "secondary_ref_no": other.get("ref_no")},
                ))
                if merge_missing_doi:
                    merge_groups.append([match, other])
                    used.update([id(match), id(other)])
                    handled.add(id(other))
            bucket = [x for x in bucket if id(x) not in handled]
            if len(bucket) < 2:
                continue
            version_primaries.append(max(bucket, key=_completeness))
            dois = {common.norm_doi(x["fields"].get("doi")) for x in bucket if x["fields"].get("doi")}
            if len(dois) > 1:
                primary = max(bucket, key=_completeness)
                for other in bucket:
                    if other is primary:
                        continue
                    issues.append(_issue(
                        "metadata_conflict", "minor", primary, other,
                        "条目 %s 与 %s 题名相同但 DOI 不同，可能是预印本/正式版或元数据错配。" % (
                            _no(primary), _no(other)),
                        "核对两个 DOI 是否指向同一文献；若不同版本，保留两条并在题名后标注版本。",
                        "归一化题名一致；DOI 分别为 %s。" % "、".join(sorted(dois)),
                        confidence="medium",
                        extra={"merge_basis": "title_same_doi_diff"},
                    ))
                continue
            primary = max(bucket, key=_completeness)
            for other in bucket:
                if other is primary:
                    continue
                issues.append(_issue(
                    "duplicate_entry", "major", primary, other,
                    "条目 %s 与 %s 题名归一化后完全相同、首作者相同，是重复著录。" % (
                        _no(primary), _no(other)),
                    "合并为一条，保留字段更全的%s，删除另一条并重排编号。" % _no(primary),
                    "归一化题名一致（%s），首作者一致（%s）%s。" % (
                        common.short(title, 60), key or "缺失",
                        "，且均无 DOI" if not dois else "，DOI 一致"),
                    extra={"merge_basis": "title_exact_author_same",
                           "primary_ref_no": primary.get("ref_no"),
                           "secondary_ref_no": other.get("ref_no")},
                ))
            merge_groups.append(bucket)
            used.update(id(x) for x in bucket)

    # 3) Near-duplicates and version candidates (report only).
    remaining = [e for e in entries if id(e) not in used]
    version_seen, bilingual_seen = set(), set()
    for i in range(len(remaining)):
        for j in range(i + 1, len(remaining)):
            a, b = remaining[i], remaining[j]
            ta = a["fields"].get("title")
            tb = b["fields"].get("title")
            if not ta or not tb:
                continue
            sim = common.similarity(ta, tb)
            same_author = _same_author(a, b)
            ya, yb = a["fields"].get("year"), b["fields"].get("year")
            da = common.norm_doi(a["fields"].get("doi"))
            db = common.norm_doi(b["fields"].get("doi"))
            if da and db and da == db:
                continue
            if common.has_cjk(ta) != common.has_cjk(tb) and ya == yb and same_author:
                ca = (a["fields"].get("container") or "").lower()
                cb = (b["fields"].get("container") or "").lower()
                if ca or cb:
                    if a.get("ref_no") in bilingual_seen or b.get("ref_no") in bilingual_seen:
                        continue
                    bilingual_seen.update([a.get("ref_no"), b.get("ref_no")])
                    issues.append(_issue(
                        "bilingual_duplicate_candidate", "info", a, b,
                        "条目 %s 与 %s 年份相同、首作者一致，但题名一中文一英文，可能是同篇文献的中英文著录。" % (
                            _no(a), _no(b)),
                        "核对是否为同一文献的中英文版本；若是，保留与正文语种一致的题名，另一题名放入 variants。",
                        "年份 %s 相同，首作者一致，题名语种不同；来源分别为“%s”/“%s”。" % (ya, ca, cb),
                        confidence="low",
                        extra={"merge_basis": "bilingual_title"},
                    ))
                    continue
            if sim < 0.90:
                continue
            kind_a, kind_b = _doi_kind(da, a), _doi_kind(db, b)
            if same_author and {kind_a, kind_b} == {"preprint", "published"}:
                if a.get("ref_no") in version_seen or b.get("ref_no") in version_seen:
                    continue
                version_seen.update([a.get("ref_no"), b.get("ref_no")])
                issues.append(_issue(
                    "preprint_version", "info", a, b,
                    "条目 %s 与 %s 题名相似度 %.2f，一条像预印本、一条像正式版。" % (
                        _no(a), _no(b), sim),
                    "确认是否同一工作的两个版本；若正文只引正式版，可删除预印本，反之标注版本。",
                    "题名相似度 %.2f；DOI 类型分别为 %s / %s。" % (sim, kind_a, kind_b),
                    confidence="medium",
                    extra={"similarity": round(sim, 3), "merge_basis": "preprint_version"},
                ))
                continue
            ya_num, yb_num = _year_number(ya), _year_number(yb)
            if same_author and ya_num is not None and yb_num is not None and abs(ya_num - yb_num) <= 1 and sim >= 0.95:
                if sim >= 0.999:
                    continue
                issues.append(_issue(
                    "possible_duplicate", "info", a, b,
                    "条目 %s 与 %s 题名相似度 %.2f、首作者相同、年份接近，疑为重复。" % (
                        _no(a), _no(b), sim),
                    "人工比对卷期页/DOI；确认同一文献后合并，确认不同文献则保留两条。",
                    "题名相似度 %.2f；年份 %s/%s；首作者一致。" % (sim, ya, yb),
                    confidence="medium",
                    extra={"similarity": round(sim, 3), "merge_basis": "title_fuzzy_author_year"},
                ))
    # A version/bilingual variant often sits outside the exact-title group.
    # Compare each ungrouped entry with group primaries once, so the report
    # does not lose the preprint or Chinese/English counterpart.
    group_primaries = [max(g, key=_completeness) for g in merge_groups if g]
    for p in version_primaries:
        if all(id(p) != id(q) for q in group_primaries):
            group_primaries.append(p)
    grouped = {id(x) for g in merge_groups for x in g}
    reported_pairs = {frozenset(it.get("refs", [])) for it in issues
                      if it.get("type") in ("preprint_version", "bilingual_duplicate_candidate")}
    for e in entries:
        if id(e) in grouped:
            continue
        for primary in group_primaries:
            if not _same_author(e, primary):
                continue
            if _year_number(e["fields"].get("year")) != _year_number(primary["fields"].get("year")):
                continue
            te, tp = e["fields"].get("title") or "", primary["fields"].get("title") or ""
            if not te or not tp:
                continue
            pair = frozenset(x for x in (e.get("ref_no"), primary.get("ref_no")) if x is not None)
            if pair in reported_pairs:
                break
            if common.has_cjk(te) != common.has_cjk(tp):
                if e.get("ref_no") in bilingual_seen or primary.get("ref_no") in bilingual_seen:
                    break
                bilingual_seen.update([e.get("ref_no"), primary.get("ref_no")])
                issues.append(_issue(
                    "bilingual_duplicate_candidate", "info", primary, e,
                    "条目 %s 与 %s 年份相同、首作者一致，但题名一中文一英文，可能是同篇文献的中英文著录。" % (
                        _no(primary), _no(e)),
                    "核对是否为同一文献的中英文版本；若是，保留与正文语种一致的题名，另一题名放入 variants。",
                    "年份 %s 相同，首作者一致，题名语种不同。" % e["fields"].get("year"),
                    confidence="low",
                    extra={"merge_basis": "bilingual_title"},
                ))
                break
            da = common.norm_doi(e["fields"].get("doi"))
            dp = common.norm_doi(primary["fields"].get("doi"))
            if _doi_kind(da, e) == "preprint" and _doi_kind(dp, primary) == "published":
                if e.get("ref_no") in version_seen or primary.get("ref_no") in version_seen:
                    break
                version_seen.update([e.get("ref_no"), primary.get("ref_no")])
                issues.append(_issue(
                    "preprint_version", "info", primary, e,
                    "条目 %s 与 %s 题名相似、首作者一致，一条像预印本、一条像正式版。" % (
                        _no(primary), _no(e)),
                    "确认是否同一工作的两个版本；若正文只引正式版，可删除预印本，反之标注版本。",
                    "题名相似度 %.2f；DOI 类型分别为 %s / %s。" % (
                        common.similarity(te, tp), "published", "preprint"),
                    confidence="medium",
                    extra={"similarity": round(common.similarity(te, tp), 3),
                           "merge_basis": "preprint_version"},
                ))
                break
    return issues, merge_groups


def _no(entry):
    return ("条目 %d" % entry["ref_no"]) if entry.get("ref_no") is not None else "（无编号条目）"


def merge_group(group):
    """Union fields of a duplicate group, keeping the most complete record."""
    primary = max(group, key=_completeness)
    merged = {
        "ref_no": primary.get("ref_no"),
        "key": primary.get("key", ""),
        "raw": primary.get("raw", ""),
        "type": primary.get("type", "unknown"),
        "fields": {k: (list(v) if isinstance(v, list) else v) for k, v in primary["fields"].items()},
        "origin": dict(primary.get("origin", {})),
        "parse_confidence": primary.get("parse_confidence", "medium"),
        "warnings": list(primary.get("warnings", [])),
        "merged_from": [],
    }
    for other in group:
        if other is primary:
            continue
        merged["merged_from"].append({
            "ref_no": other.get("ref_no"),
            "raw": common.short(other.get("raw", ""), 160),
        })
        for k, v in other["fields"].items():
            if not merged["fields"].get(k) and v:
                merged["fields"][k] = list(v) if isinstance(v, list) else v
                merged["origin"][k] = other.get("origin", {}).get(k, "given")
    return merged


def dedupe_entries(entries):
    """Return (issues, deduped_entries, removed, merge_no_map, merge_year_map).

    merge_no_map maps a removed entry's old number to the kept entry's number;
    the caller uses it to rewrite citations so the merged list stays aligned.
    merge_year_map does the same for author-year suffixes (2020e -> 2020a).
    """
    issues, groups = find_duplicates(entries)
    if not groups:
        return issues, list(entries), [], {}, {}
    removed = set()
    replacements = {}
    merge_no_map = {}
    merge_year_map = {}
    for group in groups:
        merged = merge_group(group)
        primary = max(group, key=_completeness)
        replacements[id(primary)] = merged
        for e in group:
            if e is not primary:
                removed.add(id(e))
                if (e.get("ref_no") is not None and primary.get("ref_no") is not None
                        and e["ref_no"] != primary["ref_no"]):
                    merge_no_map[e["ref_no"]] = primary["ref_no"]
                old_year = e.get("fields", {}).get("year")
                new_year = primary.get("fields", {}).get("year")
                if old_year and new_year and old_year != new_year:
                    merge_year_map[str(old_year)] = str(new_year)
    out = []
    for e in entries:
        if id(e) in removed:
            continue
        out.append(replacements.get(id(e), e))
    return issues, out, [e for e in entries if id(e) in removed], merge_no_map, merge_year_map
