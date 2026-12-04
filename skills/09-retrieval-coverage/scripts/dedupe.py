#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dedupe.py — 记录去重与字段合并（DOI 优先，其次标题+第一作者+年份）。

设计要点：
1. DOI 相同即同一记录；DOI 不同但标题高度相似且作者/年份对得上，也合并，但把 DOI 冲突写进
   `conflict_fields`，不静默丢字段。
2. 合并时按“字段可信度”选值（Crossref 元数据 > EuropePMC > 出版社页面；摘要取更长的一方），
   每条被合并的来源都留在 `source_log`，可回溯到具体查询与来源。
3. record_id 由内容哈希生成，重复运行稳定，便于对照 A/B 与二次复算。

可单独运行：
  python scripts/dedupe.py --records records.json --out merged.json
"""

import argparse
import hashlib
import json
import re
import sys

import normalize as N

SOURCE_RANK = {"crossref": 3, "europepmc": 2, "publisher": 1, "unknown": 0}


def _short_hash(text, n=8):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:n].upper()


def _rec_quality(rec):
    """字段可信度：来源等级 + 字段完整度。"""
    score = SOURCE_RANK.get(N.norm_source(rec.get("_source")), 0) * 10
    for f in ("doi", "title", "year", "venue"):
        if rec.get(f):
            score += 2
    if rec.get("authors"):
        score += 3
    if rec.get("abstract"):
        score += 2
    return score


def _clean_record(rec, source=None, query_id=None, iteration=None, rank=None):
    """把任意形状的原始记录压成统一结构（不改语义，只做字段搬运与规范化）。"""
    doi = N.norm_doi(rec.get("doi") or rec.get("DOI") or rec.get("Doi"))
    title = rec.get("title") or rec.get("Title") or rec.get("title_list") \
        or rec.get("article-title") or rec.get("article_title") or ""
    if isinstance(title, dict):
        title = title.get("value") or title.get("text") or ""
    if isinstance(title, list):
        title = title[0] if title else ""
    authors = N.author_names(rec)
    surname, first_raw = N.first_author(rec)
    year = N.record_year(rec)
    venue = (rec.get("venue") or rec.get("journal") or rec.get("journalTitle")
             or rec.get("container-title") or rec.get("container_title")
             or rec.get("publisher") or "")
    if isinstance(venue, list):
        venue = venue[0] if venue else ""
    abstract = rec.get("abstract") or rec.get("abstractText") or rec.get("summary") or ""
    language = N.norm_lang(rec.get("language") or rec.get("lang") or rec.get("inLanguage"))
    entry = {
        "doi": doi,
        "doi_raw": rec.get("doi") or rec.get("DOI"),
        "title": str(title).strip(),
        "title_norm": N.norm_title(title),
        "authors": authors,
        "first_author_surname": surname,
        "year": year,
        "venue": str(venue).strip(),
        "venue_norm": N.norm_venue(venue),
        "abstract": str(abstract).strip(),
        "language": language,
        "type": rec.get("type") or rec.get("publication_type") or rec.get("pubType") or "",
        "source_log": [],
        "conflict_fields": {},
        "merged_from": [],
        "_source": N.norm_source(source or rec.get("_source") or rec.get("source")),
        "_quality": 0,
    }
    if query_id or source:
        entry["source_log"].append({
            "source": entry["_source"],
            "query_id": query_id,
            "iteration": iteration,
            "rank": rank,
        })
    entry["merged_from"].append(f'{entry["_source"]}:{doi or entry["title_norm"][:60]}')
    entry["_quality"] = _rec_quality(entry)
    return entry


def _same_work(a, b):
    """判断两条记录是否同一作品，返回 (is_same, reason)。"""
    if a.get("doi") and b.get("doi"):
        if a["doi"] == b["doi"]:
            return True, "doi_exact"
        # DOI 不同：仍可能是一篇多版本（预印本/正式版），交给标题+作者+年份判定
    ta, tb = a.get("title_norm") or "", b.get("title_norm") or ""
    if not ta or not tb:
        return False, ""
    sim = N.title_similarity(a.get("title") or "", b.get("title") or "")
    same_author = bool(a.get("first_author_surname")) and \
        a.get("first_author_surname") == b.get("first_author_surname")
    same_year = bool(a.get("year")) and a.get("year") == b.get("year")
    if sim >= 0.97 and (same_author or same_year):
        return True, "title_exact_author_or_year"
    if sim >= 0.90 and same_author and same_year:
        return True, "title_fuzzy_author_year"
    return False, ""


def _pick(a, b, field):
    """在两个候选值里选一个：非空优先，其次更长（摘要/标题），来源质量高者优先。"""
    va, vb = a.get(field), b.get(field)
    if not va:
        return vb, b
    if not vb:
        return va, a
    if isinstance(va, str) and isinstance(vb, str):
        if len(vb) > len(va) * 1.15:
            return vb, b
        if len(va) > len(vb) * 1.15:
            return va, a
        return (va, a) if a.get("_quality", 0) >= b.get("_quality", 0) else (vb, b)
    return (va, a) if a.get("_quality", 0) >= b.get("_quality", 0) else (vb, b)


def _merge_into(base, other):
    """把 other 合并进 base（原地），记录冲突字段与来源。"""
    for f, label in (("doi", "doi"), ("year", "year"), ("title", "title"),
                     ("first_author_surname", "first_author"), ("venue_norm", "venue")):
        va, vb = base.get(f), other.get(f)
        if not va or not vb:
            if not va and vb:
                base[f] = vb
                if f == "doi":
                    base["doi_raw"] = other.get("doi_raw")
            continue
        conflict = False
        if f == "doi":
            conflict = va != vb
        elif f == "year":
            conflict = abs(int(va) - int(vb)) >= 1
        elif f == "title":
            conflict = N.title_similarity(base.get("title"), other.get("title")) < 0.97
        elif f in ("first_author_surname", "venue_norm"):
            conflict = va != vb
        if conflict:
            cur = base["conflict_fields"].setdefault(label, {"values": [], "sources": []})
            for v in (va, vb):
                if v not in cur["values"]:
                    cur["values"].append(v)
            for r in (base, other):
                tag = f'{r.get("_source")}:{r.get("doi") or r.get("title_norm", "")[:40]}'
                if tag not in cur["sources"]:
                    cur["sources"].append(tag)
            # 选更可信的值：DOI 取先出现的（通常 Crossref），其余取 base
            if f == "year" and other.get("_quality", 0) > base.get("_quality", 0):
                base[f] = vb

    for f in ("title", "authors", "abstract", "venue", "language", "type"):
        val, src = _pick(base, other, f)
        if val:
            base[f] = val
            if f == "title":
                base["title_norm"] = N.norm_title(val)
            if f == "venue":
                base["venue_norm"] = N.norm_venue(val)
    if not base.get("first_author_surname") and other.get("first_author_surname"):
        base["first_author_surname"] = other["first_author_surname"]
    if not base.get("authors") and other.get("authors"):
        base["authors"] = other["authors"]

    base["source_log"].extend(other.get("source_log") or [])
    base["merged_from"].extend(other.get("merged_from") or [])
    base["_quality"] = max(base.get("_quality", 0), other.get("_quality", 0))


def dedupe_records(raw_records):
    """把原始记录列表聚类合并，返回 (merged, stats)。"""
    prepared = []
    for r in raw_records:
        if not isinstance(r, dict):
            continue
        rec = r.get("_clean")
        if rec is None:
            rec = _clean_record(r, source=r.get("_source"), query_id=r.get("_query_id"),
                                iteration=r.get("_iteration"), rank=r.get("_rank"))
        prepared.append(rec)

    merged = []
    doi_index = {}
    for rec in prepared:
        target = None
        if rec.get("doi") and rec["doi"] in doi_index:
            target = doi_index[rec["doi"]]
        if target is None:
            for cand in merged:
                same, reason = _same_work(cand, rec)
                if same:
                    target = cand
                    rec.setdefault("match_reason", reason)
                    break
        if target is None:
            rec["record_id"] = "R" + _short_hash(rec.get("doi") or
                                                 f'{rec.get("title_norm")}|{rec.get("year")}|{rec.get("first_author_surname")}')
            merged.append(rec)
            if rec.get("doi"):
                doi_index[rec["doi"]] = rec
        else:
            _merge_into(target, rec)
            if target.get("doi"):
                doi_index[target["doi"]] = target

    # 合并后重算 record_id（DOI 可能在合并中才出现）
    seen = {}
    for rec in merged:
        key = rec.get("doi") or f'{rec.get("title_norm")}|{rec.get("year")}|{rec.get("first_author_surname")}'
        rid = "R" + _short_hash(key)
        while rid in seen and seen[rid] is not rec:
            rid += "x"
        rec["record_id"] = rid
        seen[rid] = rec
        rec["duplicate_count"] = max(1, len(rec.get("merged_from") or []))
        rec["source_names"] = sorted({s.get("source") for s in rec.get("source_log") or []
                                      if s.get("source")})
        rec["query_ids"] = sorted({s.get("query_id") for s in rec.get("source_log") or []
                                   if s.get("query_id")})
        rec["conflict"] = bool(rec.get("conflict_fields"))
        for k in ("_quality",):
            rec.pop(k, None)

    stats = {
        "raw_count": len(prepared),
        "merged_count": len(merged),
        "duplicates_removed": len(prepared) - len(merged),
        "with_conflict": sum(1 for r in merged if r.get("conflict")),
        "with_doi": sum(1 for r in merged if r.get("doi")),
    }
    return merged, stats


def dedupe_references(raw_refs):
    """参考集去重：同一篇被多篇种子文献引用时合并 cited_by，保留纳入理由。"""
    merged = []
    for r in raw_refs:
        if not isinstance(r, dict):
            continue
        cited_by = r.get("cited_by") or ([r["_doc"]] if r.get("_doc") else [])
        if isinstance(cited_by, str):
            cited_by = [cited_by]
        elif not isinstance(cited_by, (list, tuple, set)):
            cited_by = [cited_by]
        ref_sources = r.get("ref_sources") or []
        if isinstance(ref_sources, str):
            ref_sources = [ref_sources]
        elif not isinstance(ref_sources, (list, tuple, set)):
            ref_sources = [ref_sources]
        ref = {
            "doi": N.norm_doi(r.get("doi") or r.get("DOI")),
            "doi_raw": r.get("doi") or r.get("DOI"),
            "title": str(r.get("title") or r.get("Title") or r.get("article-title") or "").strip(),
            "title_norm": N.norm_title(r.get("title") or r.get("Title") or r.get("article-title")),
            "authors": N.author_names(r) or ([r["authors"]] if isinstance(r.get("authors"), str) else []),
            "first_author_surname": N.first_author(r)[0],
            "year": N.record_year(r),
            "venue": str(r.get("venue") or r.get("journal") or r.get("container-title") or "").strip(),
            "language": N.norm_lang(r.get("language") or r.get("lang")),
            "status": N.norm_status(r.get("status")),
            "inclusion_reason": r.get("inclusion_reason") or r.get("reason") or "",
            "cited_by": list(cited_by),
            "ref_sources": list(ref_sources),
            "conflict_fields": {},
        }
        target = None
        for cand in merged:
            if ref["doi"] and cand["doi"] and ref["doi"] == cand["doi"]:
                target = cand
                break
            sim = N.title_similarity(ref["title"], cand["title"])
            same_author = ref["first_author_surname"] and \
                ref["first_author_surname"] == cand["first_author_surname"]
            same_year = ref["year"] and ref["year"] == cand["year"]
            if sim >= 0.95 and (same_author or same_year):
                target = cand
                break
        if target is None:
            given = r.get("ref_id") or r.get("reference_id") or r.get("id")
            if isinstance(given, str) and re.fullmatch(r"[A-Za-z][\w.-]{0,40}", given.strip()):
                ref["ref_id"] = given.strip()
            else:
                ref["ref_id"] = "REF" + _short_hash(ref.get("doi") or
                                                    f'{ref["title_norm"]}|{ref["year"]}|{ref["first_author_surname"]}')[:6]
            merged.append(ref)
        else:
            for d in ref["cited_by"]:
                if d not in target["cited_by"]:
                    target["cited_by"].append(d)
            for s in ref["ref_sources"]:
                if s not in target["ref_sources"]:
                    target["ref_sources"].append(s)
            if not target["inclusion_reason"] and ref["inclusion_reason"]:
                target["inclusion_reason"] = ref["inclusion_reason"]
            if ref["status"] != "active" and target["status"] == "active":
                target["status"] = ref["status"]
            if ref["doi"] and not target["doi"]:
                target["doi"] = ref["doi"]
            if ref["doi"] and target["doi"] and ref["doi"] != target["doi"]:
                target["conflict_fields"].setdefault("doi", {"values": [target["doi"], ref["doi"]]})
            for f in ("title", "year", "first_author_surname"):
                if ref.get(f) and not target.get(f):
                    target[f] = ref[f]
    # 重新编号，保证稳定且唯一
    used = {}
    for i, ref in enumerate(merged, 1):
        base = ref.get("ref_id") or f"REF{i:03d}"
        rid = base
        if rid in used:                     # 冲突时依次加 b、b2、b3…，保证一定收敛
            rid = base + "b"
            k = 2
            while rid in used:
                rid = "%sb%d" % (base, k)
                k += 1
        ref["ref_id"] = rid
        used[rid] = ref
    return merged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--out")
    args = ap.parse_args()
    with open(args.records, "r", encoding="utf-8") as f:
        data = json.load(f)
    recs = data if isinstance(data, list) else data.get("records") or []
    merged, stats = dedupe_records(recs)
    payload = {"stats": stats, "records": merged}
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(json.dumps(stats, ensure_ascii=False))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
