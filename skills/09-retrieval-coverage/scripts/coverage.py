#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""coverage.py — 覆盖矩阵、参考集命中判定、覆盖率、遗漏分类。

核心原则（对应题目点名的四种失效）：
1. 分母来自参考集/引用图（外部已知集），不是检索结果自身；
2. 未命中一律保留在 omissions 里，不因为“没找到”就当作不相关；
3. 每条遗漏归因到具体的查询式、字段作用域或来源，并给出证据；
4. 补检的边际收益单独记账，新增命中为 0 就写 0，不靠换同义词刷指标。

可单独运行：
  python scripts/coverage.py --case prepared.json --out coverage.json
"""

import argparse
import hashlib
import json
import math
import re
import sys

import normalize as N

GAP_TYPES = ("not_indexed", "version", "language", "publisher_only", "metadata_missing")
UNAVAILABLE_STATUS = {"retracted", "withdrawn", "unavailable"}
CAUSE_LABELS = {
    "query_term_gap": "检索词未覆盖同义/术语表达",
    "field_scope_narrow": "检索字段限制过窄",
    "time_window": "时间窗截断",
    "query_syntax_or_truncation": "检索式语法/截断导致应命中未命中",
    "source_not_queried": "该来源未检索或无响应",
    "query_not_executed": "最相关检索式未执行/无响应",
    "source_not_indexed": "来源库未收录该刊/该记录",
    "publisher_only": "仅出版社页面可见",
    "version": "版本差异（预印本/正式版/勘误）",
    "language": "语言未覆盖",
    "metadata_missing": "记录标识或元数据缺失",
    "local_import_lag": "本地增量索引未导入",
    "retracted_or_unavailable": "撤稿或全文不可得",
    "unexplained": "未能归因（需人工复核）",
}

TYPE_BY_CAUSE = {
    "query_term_gap": "not_indexed",
    "field_scope_narrow": "not_indexed",
    "time_window": "not_indexed",
    "query_syntax_or_truncation": "not_indexed",
    "source_not_queried": "not_indexed",
    "query_not_executed": "not_indexed",
    "source_not_indexed": "not_indexed",
    "local_import_lag": "not_indexed",
    "unexplained": "not_indexed",
    "publisher_only": "publisher_only",
    "version": "version",
    "language": "language",
    "metadata_missing": "metadata_missing",
    "retracted_or_unavailable": "metadata_missing",
}


def normalize_evidence(ev):
    """把证据分成 quote（原文）与 derived（派生统计）两类。

    derived 不带 quote 键，避免调用方把 evidence_note 误读成原文引句。
    """
    out = []
    seen = set()
    for e in ev or []:
        if not isinstance(e, dict):
            continue
        e = dict(e)
        if e.get("evidence_note"):
            q = e.pop("quote", None)
            note = e.get("note")
            if q:
                out.append({"anchor": e.get("anchor"), "type": "quote",
                            "quote": q, "note": note})
            out.append({"anchor": e.get("anchor"), "type": "derived",
                        "evidence_note": e.get("evidence_note"),
                        "note": note})
            continue
        e["type"] = "quote" if e.get("quote") else "derived"
        out.append(e)
    deduped = []
    for e in out:
        key = (e.get("type"), e.get("anchor"), e.get("quote"),
               e.get("evidence_note"), e.get("note"))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(e)
    return deduped


# ------------------------------------------------------------------ 工具

def wilson_interval(k, n, z=1.96):
    if not n:
        return None
    p = k / n
    den = 1 + z * z / n
    center = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


def _q_terms(q):
    return set(N.query_terms(q.get("query_string") or q.get("query") or ""))


def _ref_tokens(ref):
    toks = set(N.title_tokens(ref.get("title") or ""))
    return toks


def _query_year_window(q):
    yf, yt = q.get("year_from"), q.get("year_to")
    if yf is None and yt is None:
        return N.query_years(q.get("query_string") or "")
    return (yf, yt)


def _excerpt(text, limit=160):
    """返回原文的一个连续片段；不做空白折叠、不加省略号，保证 quote 是输入的子串。"""
    s = str(text or "").strip()
    return s if len(s) <= limit else s[:limit].rstrip()


# ------------------------------------------------------------------ 覆盖矩阵

def build_matrix(queries, records):
    """query × source × hits 矩阵；同时给出每条检索式的独有贡献。"""
    by_qid = {q["id"]: q for q in queries}
    hits_by_q = {}
    for r in records:
        for s in r.get("source_log") or []:
            qid = s.get("query_id")
            if not qid:
                continue
            hits_by_q.setdefault(qid, set()).add(r["record_id"])

    cells = []
    pivot = {}
    source_summary = {}
    for q in queries:
        qid = q["id"]
        src = q.get("source") or "unknown"
        got = hits_by_q.get(qid, set())
        others = set()
        for r in records:
            for s in r.get("source_log") or []:
                if s.get("query_id") and s.get("query_id") != qid:
                    others.add(r["record_id"])
                    break
        unique = sorted(got - others)
        reported = q.get("hits")
        cell = {
            "query_id": qid,
            "query_string": q.get("query_string"),
            "source": src,
            "iteration": q.get("iteration"),
            "purpose": q.get("purpose"),
            "executed": bool(q.get("executed")),
            "executed_note": q.get("executed_note"),
            "reported_hits": reported,
            "bound_records": len(got),
            "unique_records": len(unique),
            "truncated": (isinstance(reported, int) and reported > len(got)),
            "binding": "query_id" if got else ("reported_only" if isinstance(reported, int) else "unresolved"),
        }
        cells.append(cell)
        pivot.setdefault(src, {})[qid] = cell["bound_records"] if got else (
            reported if isinstance(reported, int) else None)
        ss = source_summary.setdefault(src, {"queries": 0, "executed": 0, "bound_records": 0,
                                            "reported_hits": 0, "unique_records": 0})
        ss["queries"] += 1
        ss["executed"] += 1 if q.get("executed") else 0
        ss["bound_records"] += len(got)
        ss["unique_records"] += len(unique)
        if isinstance(reported, int):
            ss["reported_hits"] += reported

    # 每条记录被哪些查询/来源检出
    for r in records:
        r["found_by_queries"] = sorted({s.get("query_id") for s in r.get("source_log") or []
                                        if s.get("query_id")})
        r["found_by_sources"] = sorted({s.get("source") for s in r.get("source_log") or []
                                        if s.get("source")})

    return {
        "cells": cells,
        "pivot": pivot,
        "by_source": source_summary,
        "query_count": len(queries),
        "executed_count": sum(1 for q in queries if q.get("executed")),
    }


# ------------------------------------------------------------------ 参考集匹配

def _block_index(records):
    inv = {}
    by_year = {}
    by_surname = {}
    by_doi = {}
    for r in records:
        if r.get("doi"):
            by_doi[r["doi"]] = r
        y = r.get("year")
        if y:
            by_year.setdefault(y, []).append(r)
        sn = r.get("first_author_surname")
        if sn:
            by_surname.setdefault(sn, []).append(r)
        for tok in set(N.title_tokens(r.get("title") or "")):
            inv.setdefault(tok, []).append(r)
    return {"inv": inv, "year": by_year, "surname": by_surname, "doi": by_doi}


def match_reference(ref, records, index=None):
    """单条参考记录的命中判定。

    返回 match：status ∈ doi_exact / title_author_year / fuzzy_title / version_match /
    needs_review / not_found；附 record_id、score、rule、matched_title。
    """
    index = index or _block_index(records)
    doi = N.norm_doi(ref.get("doi"))
    if doi and doi in index["doi"]:
        r = index["doi"][doi]
        return {"status": "doi_exact", "record_id": r["record_id"], "score": 1.0,
                "rule": "normalized DOI equal", "matched_title": r.get("title")}

    title = ref.get("title") or ""
    if not N.title_tokens(title):
        return {"status": "not_found", "record_id": None, "score": 0.0,
                "rule": "reference has no usable title", "matched_title": None}

    cand = {}
    for tok in set(N.title_tokens(title)):
        for r in index["inv"].get(tok, [])[:400]:
            cand[r["record_id"]] = r
    if ref.get("first_author_surname"):
        for r in index["surname"].get(ref["first_author_surname"], [])[:200]:
            cand[r["record_id"]] = r
    if ref.get("year"):
        for dy in (-1, 0, 1):
            for r in index["year"].get(ref["year"] + dy, [])[:200]:
                cand[r["record_id"]] = r

    best, best_sim = None, 0.0
    for r in cand.values():
        sim = N.title_similarity(title, r.get("title") or "")
        if sim > best_sim:
            best, best_sim = r, sim

    if not best:
        return {"status": "not_found", "record_id": None, "score": 0.0,
                "rule": "no blocking candidate", "matched_title": None}

    same_author = bool(ref.get("first_author_surname")) and \
        ref["first_author_surname"] == best.get("first_author_surname")
    same_year = bool(ref.get("year")) and ref["year"] == best.get("year")
    year_close = bool(ref.get("year")) and best.get("year") and abs(ref["year"] - best["year"]) <= 1
    doi_equal = bool(doi) and doi == best.get("doi")
    one_preprint = _looks_preprint(ref) or _looks_preprint(best)

    if best_sim >= 0.96 and (same_author or same_year):
        if doi and best.get("doi") and not doi_equal and one_preprint:
            return {"status": "version_match", "record_id": best["record_id"],
                    "score": round(best_sim, 4), "rule": "title match, DOI differs, preprint/published pair",
                    "matched_title": best.get("title")}
        return {"status": "title_author_year", "record_id": best["record_id"],
                "score": round(best_sim, 4),
                "rule": f"title sim={best_sim:.3f}, author={same_author}, year={same_year}",
                "matched_title": best.get("title")}
    if best_sim >= 0.88 and same_author and year_close:
        return {"status": "fuzzy_title", "record_id": best["record_id"],
                "score": round(best_sim, 4),
                "rule": f"title sim={best_sim:.3f}, same first author, year ±1",
                "matched_title": best.get("title")}
    if best_sim >= 0.80:
        return {"status": "needs_review", "record_id": best["record_id"],
                "score": round(best_sim, 4),
                "rule": f"title sim={best_sim:.3f}（低于自动纳入阈值，交人工裁决）",
                "matched_title": best.get("title")}
    return {"status": "not_found", "record_id": None, "score": round(best_sim, 4),
            "rule": "best title similarity below 0.80", "matched_title": best.get("title")}


def _looks_preprint(rec):
    s = f'{rec.get("venue") or ""} {rec.get("type") or ""}'.lower()
    return any(k in s for k in ("preprint", "arxiv", "biorxiv", "medrxiv", "ssrn", "research square"))


# ------------------------------------------------------------------ 遗漏归因

def _best_query(ref, queries):
    toks = _ref_tokens(ref)
    best, best_cov, best_missing = None, 0.0, sorted(toks)
    for q in queries:
        if not q.get("executed"):
            continue
        qt = _q_terms(q)
        if not qt:
            continue
        inter = toks & qt
        cov = len(inter) / max(1, len(toks))
        if cov > best_cov or best is None:
            best, best_cov = q, cov
            best_missing = sorted(toks - qt)
    return best, round(best_cov, 3), best_missing


def _relevant_year_ok(ref, queries):
    """在有主题相关性的查询里，年份窗是否覆盖该文献。"""
    year = ref.get("year")
    if not year:
        return True, None
    rel = []
    for q in queries:
        if not q.get("executed"):
            continue
        qt = _q_terms(q)
        toks = _ref_tokens(ref)
        if not qt or not toks:
            continue
        if len(toks & qt) / max(1, len(toks)) >= 0.34:
            rel.append(q)
    if not rel:
        return True, None
    for q in rel:
        yf, yt = _query_year_window(q)
        if yf and year < yf:
            continue
        if yt and year > yt:
            continue
        return True, None
    q = rel[0]
    return False, q


def classify_miss(ref, records, queries, import_state=None, sources_available=None,
                  publisher_venues=None):
    """对一条未命中参考记录给出 (type, cause, detail, evidence, implicated_queries)。"""
    sources_available = set(sources_available or [])
    publisher_venues = set(publisher_venues or [])
    ev = []
    title = ref.get("title") or ""
    ev.append({"anchor": f'{ref.get("ref_id")}/title',
               "quote": _excerpt(title) or str(ref.get("doi") or ""),
               "note": "参考集原文标题（未在检索结果中找到匹配记录）" if title
                       else "参考集只给出 DOI，没有标题"})

    # 0) 撤稿/不可得：不算检索失败，但要在覆盖率口径里说明
    if (ref.get("status") or "active") in ("retracted", "withdrawn", "unavailable"):
        return ("metadata_missing", "retracted_or_unavailable",
                f'参考记录状态为 {ref.get("status")}，按分母口径单独统计，不计入“应检未检”',
                ev + [{"anchor": f'{ref.get("ref_id")}/status',
                       "quote": str(ref.get("status") or ""),
                       "note": "输入明确标注的不可用状态"}], [])

    # 1) 标识/元数据缺失：没有 DOI，标题又太短，任何检索都无法可靠定位
    toks = _ref_tokens(ref)
    if len(toks) < 3 and not N.norm_doi(ref.get("doi")):
        ev.append({"anchor": f'{ref.get("ref_id")}/{"title" if title else "doi"}',
                   "quote": _excerpt(title) or str(ref.get("doi") or ""),
                   "note": "没有可用标题，无法构造可复核的标题匹配键" if not title
                           else "既无可用 DOI，标题实词又少于 3 个，无法构造可复核的匹配键"})
        return ("metadata_missing", "metadata_missing",
                "参考记录缺少可用标题（或 DOI），无法构造可靠的匹配键", ev, [])

    # 2) 命中未入库：检索响应里确实有这条 DOI，但 import_state 的已导入集合没有。
    # 先做集合差，不能只靠 pending 日志推断；这条规则独立于“待导入队列”。
    # records 是已解析的响应记录；pool_dois 把尚未进入 records 的响应池也算上，
    # 否则“响应里有、参考集却匹配不到”的 DOI 永远无法触发这条规则。
    doi = N.norm_doi(ref.get("doi"))
    hit_dois = {N.norm_doi(r.get("doi") or r.get("DOI") or "")
                for r in records if r.get("doi") or r.get("DOI")}
    pool_raw = import_state.get("pool_dois") if import_state else None
    if isinstance(pool_raw, str):
        pool = {pool_raw}
    elif isinstance(pool_raw, dict):
        pool = set(pool_raw.keys())
    elif isinstance(pool_raw, (set, list, tuple)):
        pool = set(pool_raw)
    else:
        pool = set()
    hit_dois |= {N.norm_doi(x) for x in pool}
    hit_dois.discard("")
    if import_state and doi and "imported_dois" in import_state and doi in hit_dois:
        imported = import_state.get("imported_dois") or set()
        if doi not in imported:
            ev.append({"anchor": "import_state/imported",
                       "quote": str(ref.get("doi") or doi),
                       "note": "检索响应中有该 DOI，但 import_state.imported_dois 不包含它；属命中未入库，不等于数据库缺失"})
            return ("not_indexed", "local_import_lag",
                    "检索响应中存在该 DOI，但本地已导入集合不包含它（命中未入库）", ev, [])

    # 3) 本地增量索引未导入：记录在响应池里，但 organizer 本地索引没有
    if import_state and doi:
        imported = import_state.get("imported_dois") or set()
        pending = import_state.get("pending_dois") or set()
        pool = import_state.get("pool_dois") or set()
        if (imported or pending) and doi in pending:
            ev.append({"anchor": "import_state/pending",
                       "quote": str(ref.get("doi") or doi),
                       "note": "该 DOI 在待导入队列中，本地索引尚未可见；属索引时差，不等于数据库缺失"})
            return ("not_indexed", "local_import_lag",
                    f"记录在待导入队列中（last_sync={import_state.get('last_sync')}），检索时本地索引尚不可见",
                    ev, [])
        if imported and pool and doi in pool and doi not in imported:
            ev.append({"anchor": "import_state/imported",
                       "quote": str(ref.get("doi") or doi),
                       "note": "响应池中存在该 DOI，但本地导入集合不包含它"})
            return ("not_indexed", "local_import_lag",
                    "记录存在于响应快照但未被本地增量导入，属于索引时差", ev, [])

    # 3) 语言：非英文文献，而所有检索式都是英文
    lang = N.norm_lang(ref.get("language") or "")
    if lang and lang not in ("en", "eng", ""):
        exec_qs = [q for q in queries if q.get("executed")]
        ascii_only = all(all(ord(ch) < 128 for ch in (q.get("query_string") or ""))
                         for q in exec_qs)
        if exec_qs and ascii_only:
            ev.append({"anchor": f'{ref.get("ref_id")}/title',
                       "quote": _excerpt(title) or _excerpt(ref.get("language")),
                       "note": f'该记录语言为 {lang}，不在检索式覆盖范围内（全部检索式为英文）'})
            return ("language", "language",
                    f"文献语言为 {lang}，检索式均为英文，未构造对应语言的关键词", ev, [])

    # 4) 年份窗
    ok, blocking_q = _relevant_year_ok(ref, queries)
    if not ok and blocking_q is not None:
        yf, yt = _query_year_window(blocking_q)
        ev.append({"anchor": f'query:{blocking_q["id"]}',
                   "quote": _excerpt(title) or _excerpt(blocking_q.get("query_string")),
                   "evidence_note": _excerpt(blocking_q.get("query_string")),
                   "note": f'该式时间窗 {yf}–{yt}，参考记录年份 {ref.get("year")} 落在窗外'})
        return ("not_indexed", "time_window",
                f'最相关检索式 {blocking_q["id"]} 的时间窗为 {yf}–{yt}，截断了 {ref.get("year")} 年的文献',
                ev, [blocking_q["id"]])

    # 5) 来源：相关来源缺失或仅出版社可见
    if ref.get("venue"):
        vn = N.norm_venue(ref.get("venue"))
        if vn and vn in publisher_venues and "publisher" not in sources_available:
            ev.append({"anchor": f'{ref.get("ref_id")}/venue', "quote": ref.get("venue"),
                       "note": "该刊仅在出版社站点可见，而本次没有出版社来源响应"})
            return ("publisher_only", "publisher_only",
                    f'《{ref.get("venue")}》属于出版社侧内容，Crossref/EuropePMC 未覆盖，本次也无出版社响应',
                    ev, [])
    if sources_available and len(sources_available) < 3:
        missing = sorted({"crossref", "europepmc", "publisher"} - sources_available)
        # 用一条原始检索式作为引句；来源名与缺失项放进 note
        q_for_src = next((q for q in queries if q.get("query_string")), None)
        ev.append({"anchor": "sources",
                   "quote": _excerpt(title),
                   "evidence_note": _excerpt(q_for_src.get("query_string")) if q_for_src else None,
                   "note": f"本次实际有响应的来源：{sorted(sources_available)}；"
                           f"缺失：{missing}"})

    # 6) 版本差异：有同题记录但 DOI 不同（预印本/正式版）
    for r in records:
        sim = N.title_similarity(title, r.get("title") or "")
        if sim >= 0.90 and r.get("doi") and doi and r["doi"] != doi:
            ev.append({"anchor": f'record:{r["record_id"]}',
                       "quote": _excerpt(r.get("title")),
                       "note": f'同题记录 DOI={r["doi"]} 与参考 DOI={doi} 不同（sim={sim:.3f}）'})
            return ("version", "version",
                    "参考记录与检索到的记录为同一作品的不同版本（DOI 不同）", ev,
                    sorted({s.get("query_id") for s in r.get("source_log") or [] if s.get("query_id")}))

    # 6.5) 最相关检索式未执行/无响应：不能把“没跑”说成“检索词不对”
    best_exec, best_exec_cov, _ = _best_query(ref, queries)
    toks = _ref_tokens(ref)
    unexec = []
    for q in queries:
        if q.get("executed"):
            continue
        qt = _q_terms(q)
        if not qt or not toks:
            continue
        cov_u = len(toks & qt) / max(1, len(toks))
        if cov_u >= 0.5:
            unexec.append((cov_u, q))
    if unexec:
        cov_u, q_u = max(unexec, key=lambda x: x[0])
        if best_exec is None or best_exec_cov < cov_u:
            ev.append({"anchor": f'query:{q_u["id"]}',
                       "quote": _excerpt(q_u.get("query_string")),
                       "note": f'该式与参考标题词覆盖率 {cov_u:.0%}，但输入未给出响应或标记未执行；'
                               f'不能据此判定检索词无效'})
            return ("not_indexed", "query_not_executed",
                    f'最相关检索式 {q_u["id"]} 未执行/无响应（覆盖率 {cov_u:.0%}），'
                    f'该来源的覆盖情况无法判定', ev, [q_u["id"]])

    # 7) 查询词覆盖
    if not toks:
        executed_qs = [q for q in queries if q.get("executed")]
        if not executed_qs:
            return ("not_indexed", "source_not_queried",
                    "参考记录只有 DOI，且没有任何已执行检索式可用于比对", ev, [])
        ev.append({"anchor": f'{ref.get("ref_id")}/identifiers',
                   "quote": str(ref.get("doi") or doi),
                   "note": "参考记录只有 DOI；已执行检索式未返回该 DOI，无法用标题词做词覆盖归因"})
        return ("not_indexed", "unexplained",
                "参考记录没有标题，无法判断是检索词缺口还是来源未收录；需按 DOI 定向补检",
                ev, [])
    best, cov, missing = _best_query(ref, queries)
    if best is None:
        unexec_all = []
        for q in queries:
            if q.get("executed"):
                continue
            qt = _q_terms(q)
            if not qt or not toks:
                continue
            cov_u = len(toks & qt) / max(1, len(toks))
            unexec_all.append((cov_u, q))
        if unexec_all:
            cov_u, q_u = max(unexec_all, key=lambda x: x[0])
            ev.append({"anchor": f'query:{q_u["id"]}',
                       "quote": _excerpt(q_u.get("query_string")),
                       "note": f'该式与参考标题词覆盖率 {cov_u:.0%}，但输入未给出响应或标记未执行'})
            return ("not_indexed", "query_not_executed",
                    f'唯一可比的检索式 {q_u["id"]} 未执行/无响应（覆盖率 {cov_u:.0%}），无法判定检索词是否有效',
                    ev, [q_u["id"]])
        return ("not_indexed", "source_not_queried", "没有任何已执行的检索式可用于比对", ev, [])
    ev_q = {"anchor": f'query:{best["id"]}', "quote": _excerpt(best.get("query_string")),
            "note": f'与参考标题的词覆盖率为 {cov:.0%}；未覆盖词：{", ".join(missing[:12]) or "无"}'}
    if cov < 0.34:
        ev.append(ev_q)
        return ("not_indexed", "query_term_gap",
                f'最接近的检索式 {best["id"]} 只覆盖参考标题 {cov:.0%} 的实词，'
                f'缺少同义/术语表达：{", ".join(missing[:8])}', ev, [best["id"]])

    # 8) 字段作用域：词在标题里但检索式限定到摘要，或反之
    scope = best.get("field_scope") or "all"
    if scope in ("title", "abstract"):
        ev.append(ev_q)
        other = "摘要" if scope == "title" else "标题"
        ev.append({"anchor": f'query:{best["id"]}/field_scope',
                   "quote": _excerpt(best.get("query_string")),
                   "note": f"该式限定字段为 {scope}，只检索"
                           f"{('标题' if scope == 'title' else '摘要')}字段，"
                           f"而区分性术语位于{other}"})
        return ("not_indexed", "field_scope_narrow",
                f'检索式 {best["id"]} 限定在 {scope} 字段，漏掉了只出现在另一字段的术语', ev, [best["id"]])

    # 8.5) 区分性术语从未出现在任何检索式里：即便常见词覆盖率高，也属于检索词缺口
    all_terms = set()
    for q in queries:
        if q.get("executed"):
            all_terms |= _q_terms(q)
    never = [t for t in sorted(toks) if t not in all_terms and len(t) >= 5]
    if never and cov < 0.85:
        ev.append(ev_q)
        ev.append({"anchor": f'query:{best["id"]}/terms',
                   "quote": _excerpt(best.get("query_string")),
                   "note": "这些区分性术语没有出现在任何已执行检索式中："
                           f'{", ".join(never[:10])}'})
        return ("not_indexed", "query_term_gap",
                f'区分性术语 {", ".join(never[:6])} 从未出现在检索式中；'
                f'最接近的 {best["id"]} 共同词覆盖率 {cov:.0%}', ev, [best["id"]])

    # 9) 词覆盖足够但仍未命中：语法/截断/短语匹配问题
    if cov >= 0.75:
        ev.append(ev_q)
        ev.append({"anchor": f'query:{best["id"]}/syntax',
                   "quote": _excerpt(best.get("query_string")),
                   "note": "标题实词基本被检索式覆盖，但仍无命中，怀疑短语/布尔/通配符或结果截断"})
        return ("not_indexed", "query_syntax_or_truncation",
                f'检索式 {best["id"]} 已覆盖 {cov:.0%} 标题实词却无命中，需检查语法与结果截断',
                ev, [best["id"]])

    ev.append(ev_q)
    return ("not_indexed", "unexplained",
            f'词覆盖率 {cov:.0%}，尚未能归因到单一环节，列入人工复核', ev, [best["id"]])


# ------------------------------------------------------------------ 覆盖率

def compute_recall(refs, matches, records, sources_available=None):
    """覆盖率：分子=被命中的参考记录数，分母=参考集规模（分严格/可匹配两套口径）。"""
    sources_available = set(sources_available or [])
    total = len(refs)
    matched_status = {"doi_exact", "title_author_year", "fuzzy_title", "version_match"}
    matched = [r for r in refs if r["match"]["status"] in matched_status]
    review = [r for r in refs if r["match"]["status"] == "needs_review"]
    unavailable_status = UNAVAILABLE_STATUS
    eligible = [r for r in refs
                if (r.get("status") or "active") not in unavailable_status
                and (N.norm_doi(r.get("doi")) or len(_ref_tokens(r)) >= 3)]
    eligible_ids = {r["ref_id"] for r in eligible}
    matched_eligible = [r for r in matched if r["ref_id"] in eligible_ids]

    def ratio(k, n):
        return round(k / n, 4) if n else None

    by_status = {}
    for r in refs:
        by_status[r["match"]["status"]] = by_status.get(r["match"]["status"], 0) + 1

    # 分来源：某来源的检索结果单独能覆盖多少参考记录
    by_source = {}
    for src in ("crossref", "europepmc", "publisher"):
        src_records = {r["record_id"] for r in records if src in (r.get("found_by_sources") or [])}
        k = 0
        for ref in eligible:
            mid = ref["match"].get("record_id")
            if mid and mid in src_records:
                k += 1
        by_source[src] = {"numerator": k, "denominator": len(eligible),
                          "value": ratio(k, len(eligible)) if src in sources_available else None,
                          "available": src in sources_available}

    return {
        "definition": "覆盖率 = 被检索结果命中的参考记录数 ÷ 参考集可匹配记录数；"
                      "分母来自参考集（种子文献参考文献 + 组织方给定参考集），不使用检索结果反推；"
                      "撤稿/不可得记录保留在参考集与严格口径，但不计入可匹配分母。",
        "numerator": len(matched_eligible),
        "denominator": len(eligible),
        "value": ratio(len(matched_eligible), len(eligible)),
        "strict": {"numerator": len(matched), "denominator": total, "value": ratio(len(matched), total)},
        "wilson_95ci": wilson_interval(len(matched_eligible), len(eligible)),
        "matched_by_status": by_status,
        "needs_review": len(review),
        "excluded_from_denominator": [
            ({"ref_id": r["ref_id"],
              "reason": f'输入状态为 {r.get("status")}，保留在参考集与严格口径，不计入可匹配分母'}
             if (r.get("status") or "active") in unavailable_status else
             {"ref_id": r["ref_id"], "reason": "无 DOI 且标题实词 <3，无法构造匹配键"})
            for r in refs if r["ref_id"] not in eligible_ids
        ],
        "by_source": by_source,
        "denominator_note": f"参考集去重后 {total} 条，其中 {len(eligible)} 条具备可匹配标识；"
                            f"{sum(1 for r in refs if (r.get('status') or 'active') in unavailable_status)} 条"
                            f"撤稿/不可得保留在参考集和严格口径、但不计入可匹配分母；"
                            f"另有 {len(review)} 条需人工裁决（未计入分子）。",
    }


def recall_by_iteration(refs, records, queries):
    """按轮次累计覆盖率，用于展示补检的边际收益。"""
    iters = sorted({q.get("iteration") or 1 for q in queries})
    eligible = [r for r in refs
                if (r.get("status") or "active") not in UNAVAILABLE_STATUS
                and (N.norm_doi(r.get("doi")) or len(_ref_tokens(r)) >= 3)]
    eligible_ids = {r["ref_id"] for r in eligible}
    out = []
    prev = 0
    for k in iters:
        rec_ids = set()
        for r in records:
            its = [s.get("iteration") or 1 for s in r.get("source_log") or []]
            if its and min(its) <= k:
                rec_ids.add(r["record_id"])
        k_hit = sum(1 for ref in eligible
                    if ref["match"].get("record_id") in rec_ids
                    and ref["match"]["status"] in ("doi_exact", "title_author_year",
                                                   "fuzzy_title", "version_match"))
        out.append({"iteration": k, "numerator": k_hit, "denominator": len(eligible),
                    "value": round(k_hit / len(eligible), 4) if eligible else None,
                    "delta_vs_previous": k_hit - prev})
        prev = k_hit
    return out


# ------------------------------------------------------------------ gaps 汇总

def build_gaps(refs, misses, records, matrix, sources_available, publisher_venues):
    """按 (type, cause) 聚合遗漏，并补充“区域级”缺口（来源缺失、仅出版社）。"""
    groups = {}
    for ref in misses:
        info = ref.get("miss") or {}
        key = (info.get("type") or "not_indexed", info.get("cause") or "unexplained")
        g = groups.setdefault(key, {"refs": [], "evidence": [], "queries": set(), "details": []})
        g["refs"].append(ref["ref_id"])
        g["evidence"].extend(info.get("evidence") or [])
        for q in info.get("implicated_queries") or []:
            g["queries"].add(q)
        g["details"].append({"ref_id": ref["ref_id"], "detail": info.get("detail")})

    gaps = []
    for i, ((gtype, cause), g) in enumerate(sorted(groups.items(), key=lambda kv: (-len(kv[1]["refs"]), kv[0])), 1):
        gaps.append({
            "gap_id": f"G{i}",
            "type": gtype,
            "cause": cause,
            "cause_label": CAUSE_LABELS.get(cause, cause),
            "count": len(g["refs"]),
            "refs": g["refs"],
            "implicated_queries": sorted(g["queries"]),
            "detail": f'{CAUSE_LABELS.get(cause, cause)}：{len(g["refs"])} 条参考记录未命中',
            "evidence": g["evidence"][:40],
            "per_ref": g["details"],
            "severity": "high" if len(g["refs"]) >= max(3, len(refs) * 0.1) else "medium",
            "actionable": _action_for(cause),
        })

    # 区域级：来源缺响应（只有在确实执行过检索时，缺响应才是可归因缺口）
    if matrix.get("executed_count", 0) > 0:
        for src in ("crossref", "europepmc", "publisher"):
            if src not in sources_available:
                gaps.append({
                    "gap_id": f"G{len(gaps) + 1}",
                    "type": "not_indexed",
                    "cause": "source_not_queried",
                    "cause_label": CAUSE_LABELS["source_not_queried"],
                    "count": None,
                    "refs": [],
                    "implicated_queries": [c["query_id"] for c in matrix["cells"]
                                           if c["source"] == src],
                    "detail": f"{src} 本次没有任何检索响应，该来源的覆盖率为空而不是 0",
                    "evidence": [{"anchor": f"source:{src}", "quote": src,
                                  "note": "输入未提供该来源响应，不能宣称该来源覆盖为 0 或已覆盖"}],
                    "severity": "medium",
                    "actionable": f"补齐 {src} 的检索响应后重跑，或把该来源标注为未检索",
                })

    # 区域级：仅出版社命中（说明其他来源未收录）
    pub_only = []
    for r in records:
        srcs = set(r.get("found_by_sources") or [])
        if srcs == {"publisher"}:
            pub_only.append(r["record_id"])
    if pub_only:
        gaps.append({
            "gap_id": f"G{len(gaps) + 1}",
            "type": "publisher_only",
            "cause": "publisher_only",
            "cause_label": CAUSE_LABELS["publisher_only"],
            "count": len(pub_only),
            "refs": [],
            "records": pub_only[:50],
            "implicated_queries": sorted({q for r in records if r["record_id"] in pub_only
                                          for q in (r.get("found_by_queries") or [])}),
            "detail": f"{len(pub_only)} 条记录只能从出版社来源命中，Crossref/EuropePMC 未返回",
            "evidence": [{"anchor": f"record:{rid}",
                          "quote": next(((r.get("title") or str(r.get("doi") or ""))
                                         for r in records if r["record_id"] == rid), ""),
                          "note": "该记录的全部来源均为 publisher"} for rid in pub_only[:20]],
            "severity": "medium" if len(pub_only) >= 3 else "low",
            "actionable": "把出版社来源纳入常规检索，或在结论里声明 Crossref/EuropePMC 的覆盖边界",
        })
    # 区域级：版本差异（预印本/正式版 DOI 不同，已按同题命中）
    ver = [r for r in refs if (r.get("match") or {}).get("status") == "version_match"]
    if ver:
        rid_map = {r["record_id"]: r for r in records}
        ev = []
        for r in ver[:20]:
            mid = (r.get("match") or {}).get("record_id")
            rec = rid_map.get(mid) or {}
            ev.append({"anchor": f'{r["ref_id"]}/title',
                       "quote": _excerpt(rec.get("title") or r.get("title")),
                       "note": f'同题记录以另一版本命中：参考 DOI={r.get("doi")}，'
                               f'命中 DOI={rec.get("doi")}；需在结论里注明版本口径'})
        gaps.append({
            "gap_id": f"G{len(gaps) + 1}",
            "type": "version",
            "cause": "version",
            "cause_label": CAUSE_LABELS["version"],
            "count": len(ver),
            "refs": [r["ref_id"] for r in ver],
            "records": [(r.get("match") or {}).get("record_id") for r in ver],
            "implicated_queries": sorted({
                q for r in ver
                for q in ((rid_map.get((r.get("match") or {}).get("record_id")) or {})
                          .get("query_ids") or [])
            }),
            "detail": f"{len(ver)} 条参考记录以预印本/正式版形式命中，DOI 与参考集不一致",
            "evidence": normalize_evidence(ev),
            "severity": "medium",
            "actionable": _action_for("version"),
        })
    for g in gaps:
        g["evidence"] = normalize_evidence(g.get("evidence"))
    return gaps


def _action_for(cause):
    return {
        "query_term_gap": "为缺失术语补同义词/缩写/上位词，新增检索式后重跑并记录新增命中",
        "field_scope_narrow": "放宽到 title+abstract 或全字段，保留原式做对照",
        "time_window": "扩展时间窗到参考集年份范围，单独记录时间窗外的命中",
        "query_syntax_or_truncation": "检查短语引号、布尔优先级与结果条数上限，必要时拆分检索式",
        "source_not_queried": "补齐该来源响应或明确声明未检索",
        "query_not_executed": "补跑该检索式并保存响应；在补跑前不要把未命中归因于检索词",
        "source_not_indexed": "改用出版社/机构库补检，并记录该来源不收录的证据",
        "publisher_only": "把出版社站点纳入检索，或声明 Crossref/EuropePMC 的覆盖边界",
        "version": "以 DOI 为准合并版本，记录预印本与正式版的对应关系",
        "language": "补充该语言的检索词，或声明语言边界",
        "metadata_missing": "回到原文/出版社页面补全 DOI 与作者，再判定是否命中",
        "local_import_lag": "等待增量导入完成或手动触发导入后重跑，不要记为数据库缺失",
        "retracted_or_unavailable": "在参考集中保留并标注状态，不计入“应检未检”",
        "unexplained": "人工复核该条：对照原式与记录，补充归因或承认无法归因",
    }.get(cause, "人工复核")


REWRITE_TEMPLATES = {
    "query_term_gap": '("{term1}" OR "{term2}" OR "{term3}") AND (perovskite OR nanocrystal)',
    "field_scope_narrow": 'TI/AB:("{term1}" OR "{term2}")',
    "time_window": '("{term}") AND PUB_YEAR:[{year_min} TO {year_max}]',
    "language": '"{title}" AND (TITLE OR ABSTRACT)',
    "metadata_missing": '"{title}" OR DOI("{doi}")',
    "local_import_lag": '"{title}" AND (preprint OR "in press")',
    "publisher_only": '"{title}" AND SITE:publisher',
    "version": '"{title}" AND (preprint OR published)',
    "source_not_queried": 'SRC:{source} AND ({base})',
    "query_syntax_or_truncation": '"{title}"',
    "unexplained": '"{title}"',
}


def _rewrite_basis(g, refs_by_id, records_by_id):
    out = []
    for rid in g.get("refs") or []:
        r = refs_by_id.get(rid) or {}
        out.append({"id": rid, "title": r.get("title"), "doi": r.get("doi"),
                    "year": r.get("year")})
    for rid in g.get("records") or []:
        r = records_by_id.get(rid) or {}
        out.append({"id": rid, "title": r.get("title"), "doi": r.get("doi"),
                    "year": r.get("year")})
    return out


def attach_gap_rewrites(gaps, refs, records):
    """给每条 gap 生成一条可执行的检索式改写建议（只生成，不假装执行）。"""
    refs_by_id = {r["ref_id"]: r for r in refs}
    records_by_id = {r["record_id"]: r for r in records}
    for g in gaps:
        cause = g.get("cause") or "unexplained"
        basis = _rewrite_basis(g, refs_by_id, records_by_id)
        titles = [b.get("title") for b in basis if b.get("title")]
        toks = []
        for t in titles:
            for tok in N.title_tokens(t):
                if tok not in toks:
                    toks.append(tok)
        title = (titles[0] if titles else (g.get("detail") or "未命名缺口")).strip()
        doi = next((b.get("doi") for b in basis if b.get("doi")), "")
        years = [b.get("year") for b in basis if isinstance(b.get("year"), int)]
        y0, y1 = (min(years), max(years)) if years else ("<year_from>", "<year_to>")
        base = ' OR '.join(f'"{t}"' for t in (toks[:4] or ["<term>"]))
        template = REWRITE_TEMPLATES.get(cause, '"{title}"')
        if cause == "query_term_gap":
            q = f'({base}) AND (perovskite OR nanocrystal)'
            source, strategy = "crossref", "query_term_expansion"
            why = "用参考标题实词构造自由文本式，补同义词/术语表达"
        elif cause == "field_scope_narrow":
            q = f'TI/AB:({base})'
            source, strategy = "crossref", "field_scope_relax"
            why = "从过窄字段放宽到标题+摘要"
        elif cause == "time_window":
            q = f'({base}) AND PUB_YEAR:[{y0} TO {y1}]'
            source, strategy = "europepmc", "time_window_relax"
            why = "把时间窗扩到参考记录年份范围"
        elif cause == "language":
            q = f'"{title}"'
            source, strategy = "europepmc", "language_expansion"
            why = "补该语言的精确标题检索，或声明语言边界"
        elif cause == "metadata_missing":
            q = f'"{title}"' + (f' OR DOI("{doi}")' if doi else "")
            source, strategy = "crossref", "metadata_lookup"
            why = "先用精确标题/DOI 补全元数据，再判定是否命中"
        elif cause == "local_import_lag":
            q = f'"{title}" AND (preprint OR "in press")'
            source, strategy = "crossref", "import_lag_wait"
            why = "命中已在响应池但本地索引未导入；补查预印本/在印版本并等待导入"
        elif cause == "publisher_only":
            q = f'"{title}" AND SITE:publisher'
            source, strategy = "publisher", "publisher_site_search"
            why = "只在该出版社站点做精确标题检索，补 Crossref/EuropePMC 的覆盖边界"
        elif cause == "version":
            q = f'"{title}" AND (preprint OR published)'
            source, strategy = "crossref", "version_check"
            why = "按标题同时找预印本与正式版，记录两个 DOI 的对应关系"
        elif cause == "source_not_queried":
            q = f'SRC:{g.get("source") or "publisher"} AND ({base})'
            source, strategy = "publisher", "source_backfill"
            why = "该来源本次无响应；先补响应，不能把未检索写成 0 覆盖"
        elif cause == "query_syntax_or_truncation":
            q = f'"{title}"'
            source, strategy = "crossref", "syntax_check"
            why = "检查引号、布尔优先级与条数上限后重跑"
        else:
            q = f'"{title}"'
            source, strategy = "crossref", "known_item_lookup"
            why = "按精确标题做已知项检索，确认是否只是查询式未覆盖"
        g["rewrite_template"] = template
        g["planned_query"] = q
        g["rewrite"] = {
            "strategy": strategy,
            "planned_query": q,
            "source": source,
            "basis_refs": [b["id"] for b in basis],
            "why": why,
            "template": template,
            "executed": False,
            "executed_note": "仅生成改写式，未在本次快照中执行；不得计入命中",
        }
    return gaps


# ------------------------------------------------------------------ 主流程封装

def analyze(refs, records, queries, import_state=None, sources_available=None,
            publisher_venues=None):
    """返回 coverage 块（含 matrix / recall_estimate / gaps / omissions）。"""
    index = _block_index(records)
    for ref in refs:
        ref["match"] = match_reference(ref, records, index)

    matched_status = {"doi_exact", "title_author_year", "fuzzy_title", "version_match"}
    misses = [r for r in refs if r["match"]["status"] == "not_found"]
    if sources_available is None:
        sources_available = {s for r in records for s in (r.get("found_by_sources") or [])}
    else:
        sources_available = set(sources_available)
    for ref in misses:
        gtype, cause, detail, ev, qids = classify_miss(
            ref, records, queries, import_state=import_state,
            sources_available=sources_available, publisher_venues=publisher_venues)
        ref["miss"] = {"type": gtype, "cause": cause, "detail": detail,
                       "evidence": normalize_evidence(ev), "implicated_queries": qids}

    matrix = build_matrix(queries, records)
    recall = compute_recall(refs, [r["match"] for r in refs], records,
                            sources_available=sources_available)
    recall["by_iteration"] = recall_by_iteration(refs, records, queries)
    gaps = build_gaps(refs, misses, records, matrix, sources_available, publisher_venues)
    gaps = attach_gap_rewrites(gaps, refs, records)

    omissions = []
    for ref in refs:
        m = ref["match"]
        omissions.append({
            "ref_id": ref["ref_id"],
            "title": ref.get("title"),
            "year": ref.get("year"),
            "doi": ref.get("doi"),
            "cited_by": ref.get("cited_by") or [],
            "status": "hit" if m["status"] in matched_status else ("review" if m["status"] == "needs_review" else "miss"),
            "match_status": m["status"],
            "matched_record_id": m.get("record_id"),
            "match_score": m.get("score"),
            "match_rule": m.get("rule"),
            "miss_type": (ref.get("miss") or {}).get("type"),
            "miss_cause": (ref.get("miss") or {}).get("cause"),
        })

    return {
        "seed_set": [{"ref_id": r["ref_id"], "doi": r.get("doi"), "title": r.get("title"),
                      "year": r.get("year"), "cited_by": r.get("cited_by") or [],
                      "status": r.get("status") or "active",
                      "inclusion_reason": r.get("inclusion_reason") or "种子文献参考文献"}
                     for r in refs],
        "seed_set_version": hashlib.sha1(
            "|".join(sorted(f'{r["ref_id"]}:{r.get("doi") or r.get("title") or ""}'
                            for r in refs)).encode("utf-8")).hexdigest()[:12],
        "seed_set_frozen": True,
        "seed_set_note": "参考集去重后冻结；seed_set_version 为排序后的 ref_id+DOI/标题哈希，"
                         "用于重复运行与版本对照。",
        "matrix": matrix,
        "recall_estimate": recall,
        "gaps": gaps,
        "omissions": omissions,
        "summary": {
            "reference_count": len(refs),
            "matched": sum(1 for r in refs if r["match"]["status"] in matched_status),
            "missed": sum(1 for r in misses
                          if (r.get("status") or "active") not in UNAVAILABLE_STATUS),
            "unavailable": sum(1 for r in refs
                               if (r.get("status") or "active") in UNAVAILABLE_STATUS),
            "needs_review": sum(1 for r in refs if r["match"]["status"] == "needs_review"),
            "gap_groups": len(gaps),
            "recall": recall["value"],
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True, help="prepared.json（含 refs/records/queries/import_state）")
    ap.add_argument("--out")
    args = ap.parse_args()
    with open(args.case, "r", encoding="utf-8") as f:
        data = json.load(f)
    cov = analyze(data.get("refs") or [], data.get("records") or [], data.get("queries") or [],
                  import_state=data.get("import_state"),
                  sources_available=data.get("sources_available"),
                  publisher_venues=data.get("publisher_venues"))
    text = json.dumps(cov, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(json.dumps(cov["summary"], ensure_ascii=False))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
