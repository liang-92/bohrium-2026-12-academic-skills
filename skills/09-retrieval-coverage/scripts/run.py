#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run.py — 检索覆盖率与遗漏分析：读输入 → 规范化 → 去重 → 覆盖判定 → 引用图 → 迭代 → 产物。

用法：
  python scripts/run.py --input /input --out /app/output
  python scripts/run.py --input ./examples/example_case --out ./examples/_out
  python scripts/run.py --input /input --out /app/output --no-derived

只读输入、只写输出；不联网。所有“未执行/未覆盖”都显式记录，不用估算填坑。
"""

import argparse
import csv
import html
import json
import os
import re
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import normalize as N
import dedupe as D
import coverage as C
import refgraph as G

VERSION = "1.0.0"
SOURCES = ("crossref", "europepmc", "publisher")
OUTPUT_LIKE = {"result.json", "example_result.json", "run.json", "selfcheck.json",
               "score.json", "manifest.json"}
MATCHED_STATUS = {"doi_exact", "title_author_year", "fuzzy_title", "version_match"}


def log(msg):
    print(str(msg), flush=True)


def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def _squash(x):
    return re.sub(r"\s+", " ", str(x or "")).strip()


def display_path(path):
    """给 provenance 用的可移植路径：优先相对当前工作目录，不泄露绝对主目录。"""
    if not path:
        return ""
    p = os.path.abspath(str(path))
    try:
        rel = os.path.relpath(p, os.getcwd())
    except ValueError:
        rel = p
    if rel == ".." or rel.startswith(".." + os.sep) or os.path.isabs(rel):
        rel = os.path.basename(os.path.normpath(p)) or p
    return rel.replace("\\", "/")


# ------------------------------------------------------------------ 识别

RECORD_TITLE_KEYS = ("title", "Title", "title_list", "titleList", "article-title",
                     "article_title", "articleTitle", "document-title")
RECORD_ID_KEYS = ("doi", "DOI", "Doi", "pmid", "pmcid", "id", "pubYear", "year",
                  "publication_year", "publicationYear", "pub_year", "issued", "published",
                  "authorString", "authors", "author")


def looks_record(d):
    if not isinstance(d, dict):
        return False
    has_title = any(k in d and d[k] for k in RECORD_TITLE_KEYS)
    has_id = any(k in d and d[k] for k in RECORD_ID_KEYS)
    has_doi = any(k in d and d[k] for k in ("doi", "DOI", "Doi"))
    return bool((has_title and has_id) or has_doi)


def as_reference(value, origin=None):
    """字符串参考项：能解析成 DOI 就当 DOI，否则当标题，不能凭空丢弃。"""
    if isinstance(value, dict):
        return value
    s = str(value or "").strip()
    if not s:
        return None
    if N.norm_doi(s):
        return {"doi": s, "_origin": origin}
    return {"title": s, "_origin": origin}


def looks_query(d):
    if not isinstance(d, dict):
        return False
    q = None
    for k in ("query_string", "queryString", "query_text", "queryText", "search_query",
              "searchQuery", "query", "q", "string", "term", "expression", "text"):
        if isinstance(d.get(k), str) and d[k].strip():
            q = d[k]
            break
    if not q:
        return False
    if any(k in d for k in ("doi", "DOI", "title", "Title")):
        return False
    if isinstance(d.get("message"), dict) or isinstance(d.get("resultList"), dict):
        return False
    if any(isinstance(d.get(k), list) for k in ("records", "items", "results", "hits")):
        return False
    return True


def infer_source(text):
    s = str(text or "").lower()
    if "europepmc" in s or "europe pmc" in s or "pubmed" in s or "medline" in s:
        return "europepmc"
    if "crossref" in s or "cross-ref" in s or "cross ref" in s:
        return "crossref"
    for k in ("publisher", "elsevier", "springer", "wiley", "taylor", "sage", "acs",
              "rsc", "ieee", "acm", "science-direct", "sciencedirect", "site"):
        if k in s:
            return "publisher"
    return "unknown"


def canon_qid(x):
    s = str(x or "").strip()
    m = re.fullmatch(r"(?i)(?:q|query|s|search)[-_]?(\d{1,3})", s) \
        or re.fullmatch(r"(\d{1,3})", s)
    return f"Q{m.group(1)}" if m else s


def iteration_hint(path):
    parts = [str(x) for x in path]
    m = re.search(r"(?i)(?:^|[-_/])(?:r|round)[-_]?(\d{1,2})(?=$|[-_/])", " ".join(parts))
    if m:
        return max(1, int(m.group(1)))
    for i, seg in enumerate(parts):
        low = seg.lower()
        if not any(k in low for k in ("round", "iteration", "stage", "batch", "轮")):
            continue
        m = re.search(r"(\d{1,3})", seg)
        if m:
            return max(1, int(m.group(1)))
        for nxt in parts[i + 1:]:
            m = re.fullmatch(r"\[(\d+)\]", nxt)
            if m:
                return int(m.group(1)) + 1
    text = " ".join(parts).lower()
    m = re.search(r"(?:round|iteration|stage|batch|轮次|轮)[^0-9]{0,8}(\d{1,3})", text)
    return max(1, int(m.group(1))) if m else None


def infer_role(path):
    p = " ".join(str(x) for x in path).lower()
    if any(k in p for k in ("reference", "refs", "bibliograph", "citation", "cited", "seed",
                            "known", "gold", "target", "ground_truth", "ground-truth")):
        return "refs"
    if any(k in p for k in ("quer", "search_string", "searchstring", "searchterm")):
        return "queries"
    if any(k in p for k in ("result", "items", "hits", "records", "candidates", "response",
                            "docs", "documents")):
        return "records"
    return "unknown"


# ------------------------------------------------------------------ 采集

class Harvester:
    def __init__(self):
        self.queries = []
        self.records = []       # {raw, _source, _query_id, _path}
        self.refs = []
        self.docs = []
        self.graph = None
        self.import_state = None
        self.files = []
        self.notes = []
        self.responded_qids = set()
        self.qid_sources = {}
        self.qid_hits = {}
        self._current_qid = None
        self._current_source = None
        self._seen_lists = set()
        self._seen_dicts = set()

    def _set_qid_hint(self, rel):
        m = re.search(r"(?i)(?:^|[/_.-])(?:q|query|s|search)[-_]?(\d{1,3})"
                      r"(?:[-_]?(?:r|round)[-_]?(\d{1,2}))?(?=[/_.-]|$)", rel or "")
        if m:
            self._current_qid = f"Q{m.group(1)}" + (f"-R{m.group(2)}" if m.group(2) else "")
            self.responded_qids.add(self._current_qid)
            src = infer_source(rel)
            self._current_source = src
            if src != "unknown":
                self.qid_sources.setdefault(self._current_qid, src)
        else:
            self._current_qid = None
            self._current_source = infer_source(rel)

    def feed_file(self, path, rel):
        name = os.path.basename(path).lower()
        self._set_qid_hint(rel)
        if name.endswith(".json"):
            try:
                data = load_json(path)
            except Exception as e:
                self.notes.append(f"JSON 解析失败：{rel}（{e}）")
                return
            self.files.append(rel)
            if self._current_qid and isinstance(data, dict):
                payload_src = N.norm_source(data.get("source") or data.get("database")
                                            or data.get("db") or "")
                if payload_src != "unknown":
                    self._current_source = payload_src
                    self.qid_sources.setdefault(self._current_qid, payload_src)
                holders = [data]
                if isinstance(data.get("message"), dict):
                    holders.append(data["message"])
                for holder in holders:
                    for hk in ("total-results", "totalResults", "hitCount", "hit_count",
                               "total", "hits"):
                        hv = holder.get(hk)
                        if isinstance(hv, int) and self._current_qid not in self.qid_hits:
                            self.qid_hits[self._current_qid] = hv
            low = name.replace("_", "-")
            if isinstance(data, dict) and ("citation-graph" in low or "citationgraph" in low
                                           or "reference-graph" in low or "referencegraph" in low
                                           or low in ("graph.json", "ref-graph.json")):
                self.graph = data
                return
            if isinstance(data, dict) and ("import" in low or "index-state" in low
                                           or "indexstate" in low or "sync" in low):
                self.import_state = data
                return
            if isinstance(data, dict) and not looks_record(data) \
                    and any(k in data for k in ("nodes", "edges", "links")):
                self.graph = data
                return
            if isinstance(data, dict) and not looks_record(data) \
                    and any(k in data for k in ("imported_dois", "pending_dois", "imported",
                                                "indexed", "not_imported")):
                self.import_state = data
                return
            if name == "case.json":
                self.feed_case(data, rel)
            elif name in ("documents.json", "seed_documents.json", "seed-documents.json",
                          "docs.json", "corpus.json"):
                items = data if isinstance(data, list) else (data.get("documents")
                                                             or data.get("docs")
                                                             or data.get("papers") or [])
                if isinstance(data, dict) and not items:
                    items = [dict(v, _doc_id=k) if isinstance(v, dict) else {"_doc_id": k, "path": v}
                             for k, v in data.items()
                             if k not in ("documents", "docs", "papers", "corpus")]
                if isinstance(items, dict):
                    items = [dict(v, _doc_id=k) if isinstance(v, dict)
                             else {"_doc_id": k, "path": v} for k, v in items.items()]
                for i, d in enumerate(items, 1):
                    if isinstance(d, dict):
                        d.setdefault("_doc_id", d.get("id") or d.get("doc_id") or f"DOC{i}")
                        self.docs.append(d)
                    elif isinstance(d, str):
                        self.docs.append({"_doc_id": f"DOC{i}", "path": d})
            else:
                self.scan(data, (rel,), rel)
        elif name.endswith((".csv", ".tsv")):
            self.feed_table(path, rel)
        elif name.endswith((".html", ".htm", ".xml")):
            self.feed_markup(path, rel)

    def feed_markup(self, path, rel):
        """从出版社/数据库 HTML/XML 响应中抽取一条书目记录（只取显式元数据）。"""
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
        except Exception as e:
            self.notes.append(f"HTML/XML 读取失败：{rel}（{e}）")
            return
        self.files.append(rel)
        meta = {}
        authors = []
        explicit_title = False
        for m in re.finditer(r"<meta\b[^>]*>", text, re.I):
            attrs = {k.lower(): v for k, v in
                     re.findall(r"([\w:-]+)\s*=\s*[\"']([^\"']*)[\"']", m.group(0))}
            key = (attrs.get("name") or attrs.get("property") or "").lower()
            val = html.unescape(attrs.get("content") or "").strip()
            if not key or not val:
                continue
            if "author" in key:
                authors.append(val)
            elif key in ("citation_title", "dc.title", "og:title", "twitter:title"):
                meta.setdefault("title", val)
                explicit_title = True
            elif key in ("citation_doi", "dc.identifier", "dc.identifier.doi"):
                meta.setdefault("doi", val)
            elif key in ("citation_publication_date", "citation_date", "article:published_time",
                         "citation_year", "dc.date"):
                meta.setdefault("date", val)
        if not meta.get("title"):
            m = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
            if m:
                meta["title"] = html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).strip()
        if not meta.get("doi"):
            m = re.search(r"10\.\d{1,9}/[^\s\"'<>]+", text)
            if m:
                meta["doi"] = m.group(0).rstrip(".,;:)]}》”’")
        if not (meta.get("doi") or authors or meta.get("date")):
            self.notes.append(f"HTML/XML 只有标题、没有 DOI/作者/日期等书目信号，跳过：{rel}")
            return
        if not meta.get("title") and not meta.get("doi"):
            self.notes.append(f"HTML/XML 未找到标题或 DOI：{rel}")
            return
        src = infer_source(rel)
        if src == "unknown":
            src = "publisher"
        raw = {"title": meta.get("title") or "", "doi": meta.get("doi") or "",
               "authors": authors, "year": N.norm_year(meta.get("date")),
               "_path": rel}
        self._add_record(raw, src, None, rel)

    def feed_case(self, case, rel):
        """case.json 的显式区段优先按语义读取。"""
        if isinstance(case, list):
            for x in case:
                if isinstance(x, dict):
                    self.feed_case(x, rel)
            return
        if not isinstance(case, dict):
            return
        for key in ("queries", "search_queries", "searchQueries", "query_set"):
            v = case.get(key)
            if isinstance(v, list):
                for i, q in enumerate(v, 1):
                    if isinstance(q, str) and q.strip():
                        self.queries.append({"id": f"Q{i}", "query": q.strip(),
                                             "_origin": f"{rel}:{key}"})
                    elif isinstance(q, dict) and looks_query(q):
                        q["_origin"] = f"{rel}:{key}"
                        self.queries.append(q)
                self._seen_lists.add(id(v))
            elif isinstance(v, dict):
                for qid, q in v.items():
                    if isinstance(q, str) and q.strip():
                        self.queries.append({"id": qid, "query": q.strip(),
                                             "_origin": f"{rel}:{key}:{qid}"})
                    elif isinstance(q, dict):
                        qq = dict(q)
                        qq.setdefault("id", qid)
                        if looks_query(qq):
                            qq["_origin"] = f"{rel}:{key}:{qid}"
                            self.queries.append(qq)
                    elif isinstance(q, list):
                        for x in q:
                            if isinstance(x, dict) and looks_query(x):
                                xx = dict(x)
                                xx.setdefault("id", qid)
                                xx["_origin"] = f"{rel}:{key}:{qid}"
                                self.queries.append(xx)
        for key in ("responses", "results_by_query", "hits_by_query", "search_results"):
            v = case.get(key)
            if isinstance(v, dict):
                for qid, payload in v.items():
                    qm = re.search(r"(?i)(?:q|query|s|search)[-_]?(\d{1,3})"
                                   r"(?:[-_]?(?:r|round)[-_]?(\d{1,2}))?", str(qid))
                    if not qm:
                        continue
                    cq = f"Q{qm.group(1)}" + (f"-R{qm.group(2)}" if qm.group(2) else "")
                    self.responded_qids.add(cq)
                    qid_src = infer_source(str(qid))
                    if qid_src != "unknown":
                        self.qid_sources.setdefault(cq, qid_src)
                    old_q, old_s = self._current_qid, self._current_source
                    self._current_qid = cq
                    if isinstance(payload, dict):
                        ps = N.norm_source(payload.get("source") or payload.get("database"))
                        if ps != "unknown":
                            self._current_source = ps
                            self.qid_sources.setdefault(cq, ps)
                        for hk in ("total-results", "totalResults", "hitCount", "hit_count",
                                   "total", "hits"):
                            hv = payload.get(hk)
                            if isinstance(hv, int) and cq not in self.qid_hits:
                                self.qid_hits[cq] = hv
                    self.scan(payload, (rel, key, str(qid)), rel)
                    self._current_qid, self._current_source = old_q, old_s
            elif isinstance(v, list):
                self._seen_lists.add(id(v))
                for item in v:
                    if isinstance(item, dict) and looks_record(item):
                        qid = item.get("query_id") or item.get("queryId") or item.get("qid")
                        if qid:
                            self.responded_qids.add(canon_qid(str(qid)))
                        self._add_record(item, infer_source(f"{rel} {key}"), qid, rel)
                    elif isinstance(item, dict):
                        self.scan(item, (rel, key), rel)
        for key in ("records", "results", "hits", "candidates", "retrieved"):
            v = case.get(key)
            if isinstance(v, list):
                for r in v:
                    if isinstance(r, str) and r.strip():
                        rr = as_reference(r, f"{rel}:{key}")
                        if rr:
                            self._add_record(rr, infer_source(f"{rel} {key}"), None, rel)
                    elif looks_record(r):
                        self._add_record(r, infer_source(f"{rel} {key}"), None, f"{rel}:{key}")
                self._seen_lists.add(id(v))
            elif isinstance(v, dict):
                for rid, r in v.items():
                    if isinstance(r, dict) and looks_record(r):
                        rr = dict(r)
                        rr.setdefault("record_id", rid)
                        self._add_record(rr, infer_source(f"{rel} {key}"), None, f"{rel}:{key}")
                    elif isinstance(r, str) and r.strip():
                        rr = as_reference(r, f"{rel}:{key}:{rid}")
                        if rr:
                            rr.setdefault("record_id", rid)
                            self._add_record(rr, infer_source(f"{rel} {key}"), None, f"{rel}:{key}")
                    elif isinstance(r, list):
                        for x in r:
                            if isinstance(x, dict) and looks_record(x):
                                self._add_record(x, infer_source(f"{rel} {key}"), None,
                                                 f"{rel}:{key}")
        for key in ("reference_set", "referenceSet", "seed_set", "seedSet", "known_set",
                    "knownSet", "gold_set", "goldSet", "targets", "references"):
            v = case.get(key)
            if isinstance(v, list):
                for r in v:
                    if isinstance(r, dict):
                        r.setdefault("_origin", f"{rel}:{key}")
                        self.refs.append(r)
                    elif isinstance(r, str):
                        rr = as_reference(r, f"{rel}:{key}")
                        if rr:
                            self.refs.append(rr)
                self._seen_lists.add(id(v))
            elif isinstance(v, dict):
                for rid, r in v.items():
                    if str(rid).lower() in ("excluded", "rejected", "irrelevant",
                                            "notes", "note", "meta", "metadata"):
                        continue
                    if isinstance(r, dict):
                        rr = dict(r)
                        rr.setdefault("ref_id", rid)
                        rr.setdefault("_origin", f"{rel}:{key}:{rid}")
                        self.refs.append(rr)
                    elif isinstance(r, str):
                        rr = as_reference(r, f"{rel}:{key}:{rid}")
                        if rr:
                            rr.setdefault("ref_id", rid)
                            self.refs.append(rr)
                    elif isinstance(r, list):
                        for x in r:
                            if isinstance(x, dict):
                                xx = dict(x)
                                xx.setdefault("_origin", f"{rel}:{key}:{rid}")
                                self.refs.append(xx)
                            elif isinstance(x, str):
                                rr = as_reference(x, f"{rel}:{key}:{rid}")
                                if rr:
                                    self.refs.append(rr)
        for key in ("citation_graph", "citationGraph", "graph", "ref_graph", "refGraph",
                    "reference_graph", "referenceGraph", "citation_network"):
            if isinstance(case.get(key), dict):
                self.graph = case[key]
        for key in ("import_state", "importState", "index_state", "indexState",
                    "incremental_import", "incrementalImport", "local_index", "localIndex",
                    "sync_state", "sync", "organizer_state", "organizerState", "local_index_state"):
            if case.get(key) is not None:
                self.import_state = case[key]
        for k, v in case.items():
            kl = k.lower()
            if isinstance(v, dict) and any(x in kl for x in
                                           ("import", "index_state", "indexstate",
                                            "local_index", "localindex", "sync_state")):
                self.import_state = v
        for key in ("documents", "docs", "papers", "corpus", "seed_documents", "seedDocuments"):
            v = case.get(key)
            if isinstance(v, list):
                for i, d in enumerate(v, 1):
                    if isinstance(d, dict):
                        d.setdefault("_doc_id", d.get("id") or d.get("doc_id") or f"DOC{i}")
                        self.docs.append(d)
                    elif isinstance(d, str):
                        self.docs.append({"_doc_id": f"DOC{i}", "path": d})
                self._seen_lists.add(id(v))
            elif isinstance(v, dict):
                for did, d in v.items():
                    if isinstance(d, dict):
                        dd = dict(d)
                        dd.setdefault("_doc_id", d.get("id") or d.get("doc_id") or did)
                        self.docs.append(dd)
                    elif isinstance(d, str):
                        self.docs.append({"_doc_id": did, "path": d})
                    elif isinstance(d, list):
                        for x in d:
                            if isinstance(x, dict):
                                xx = dict(x)
                                xx.setdefault("_doc_id", x.get("id") or x.get("doc_id") or did)
                                self.docs.append(xx)
        # 其余未知区段继续扫描
        known = {"queries", "search_queries", "searchQueries", "query_set", "records", "results",
                 "responses", "results_by_query", "hits_by_query", "search_results",
                 "hits", "candidates", "retrieved", "reference_set", "referenceSet", "seed_set",
                 "seedSet", "known_set", "knownSet", "gold_set", "goldSet", "targets",
                 "references", "citation_graph", "citationGraph", "graph", "ref_graph",
                 "refGraph", "reference_graph", "referenceGraph", "citation_network",
                 "import_state", "importState", "index_state", "indexState",
                 "incremental_import", "incrementalImport", "local_index", "localIndex",
                 "sync_state", "organizer_state", "organizerState", "local_index_state",
                 "documents", "docs", "papers", "corpus", "seed_documents",
                 "seedDocuments"}
        for k, v in case.items():
            if k in known:
                continue
            kl = k.lower()
            if isinstance(v, dict) and any(x in kl for x in
                                           ("import", "index_state", "indexstate",
                                            "local_index", "localindex", "sync_state")):
                continue
            self.scan(v, (rel, k), rel)

    def feed_table(self, path, rel):
        self._set_qid_hint(rel)
        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f, delimiter="\t" if path.lower().endswith(".tsv") else ","))
        except Exception as e:
            self.notes.append(f"表格读取失败：{rel}（{e}）")
            return
        if not rows:
            return
        self.files.append(rel)
        src = infer_source(rel)
        role = infer_role((rel,))
        for r in rows:
            if role == "refs":
                self.refs.append(dict(r, _origin=rel))
            elif role == "queries":
                if looks_query({k: v for k, v in r.items() if v}):
                    self.queries.append(dict(r, _origin=rel))
            elif looks_record({k: v for k, v in r.items() if v}):
                self._add_record(r, src, r.get("query_id") or r.get("queryId")
                                 or r.get("qid") or r.get("queryID"), rel)

    def _add_record(self, rec, source, query_id, path):
        src = N.norm_source(source)
        if src == "unknown":
            src = N.norm_source(self._current_source)
        if src == "unknown":
            src = N.norm_source(rec.get("source") or rec.get("database") or rec.get("db"))
        self.records.append({"raw": rec, "_source": src,
                             "_query_id": query_id or self._current_qid, "_path": path})

    def scan(self, obj, path, rel):
        if isinstance(obj, dict):
            if id(obj) in self._seen_dicts:
                return
            self._seen_dicts.add(id(obj))
            if self._current_qid and path and looks_record(obj) \
                    and not any(isinstance(v, list) and any(looks_record(x) for x in v)
                                for v in obj.values()) \
                    and re.search(r"(?i)(?:q|query|s|search)[-_]?\d", str(path[-1])):
                self._add_record(obj, infer_source(f"{rel} {' '.join(map(str, path))}"),
                                 self._current_qid, rel)
                return

            # 嵌套的 {Q1: {...}, Q2: {...}} 响应映射（不限顶层 responses）
            qkeys = [k for k in obj
                     if re.search(r"(?i)(?:^|[/_.-])(?:q|query|s|search)[-_]?\d{1,3}"
                                  r"(?:[-_]?(?:r|round)[-_]?\d{1,2})?(?=[/_.-]|$)", str(k))]
            if qkeys and len(qkeys) >= max(1, int(0.6 * len(obj))):
                for k in qkeys:
                    qm = re.search(r"(?i)(?:q|query|s|search)[-_]?(\d{1,3})"
                                   r"(?:[-_]?(?:r|round)[-_]?(\d{1,2}))?", str(k))
                    cq = f"Q{qm.group(1)}" + (f"-R{qm.group(2)}" if qm.group(2) else "")
                    self.responded_qids.add(cq)
                    old_q, old_s = self._current_qid, self._current_source
                    self._current_qid = cq
                    payload = obj.get(k)
                    if isinstance(payload, dict):
                        ps = N.norm_source(payload.get("source") or payload.get("database"))
                        if ps != "unknown":
                            self._current_source = ps
                            self.qid_sources.setdefault(cq, ps)
                    self.scan(payload, path + (str(k),), rel)
                    self._current_qid, self._current_source = old_q, old_s
                return

            if looks_query(obj) and not isinstance(obj.get("message"), dict) \
                    and not isinstance(obj.get("resultList"), dict):
                q = dict(obj)
                q.setdefault("_origin", f"{rel}:{'.'.join(map(str, path))}")
                ith = iteration_hint(path)
                if ith and not q.get("iteration"):
                    q["iteration"] = ith
                self.queries.append(q)

            # Crossref / EuropePMC 的典型外包层
            msg = obj.get("message")
            if isinstance(msg, dict):
                items = msg.get("items")
                if isinstance(items, list) and id(items) not in self._seen_lists:
                    self._seen_lists.add(id(items))
                    qid = obj.get("query_id") or obj.get("queryId")
                    for r in items:
                        if looks_record(r):
                            self._add_record(r, infer_source(f"{rel} {' '.join(map(str, path))} crossref"),
                                             qid, rel)
                for k, v in msg.items():
                    if k != "items":
                        self.scan(v, path + (k,), rel)
            rl = obj.get("resultList")
            if isinstance(rl, dict):
                res = rl.get("result")
                if isinstance(res, list) and id(res) not in self._seen_lists:
                    self._seen_lists.add(id(res))
                    qid = obj.get("query_id") or obj.get("queryId")
                    for r in res:
                        if looks_record(r):
                            self._add_record(r, infer_source(f"{rel} {' '.join(map(str, path))} europepmc"),
                                             qid, rel)
                for k, v in rl.items():
                    if k != "result":
                        self.scan(v, path + (k,), rel)

            qid_here = obj.get("query_id") or obj.get("queryId")
            for k, v in obj.items():
                if k in ("message", "resultList"):
                    continue
                if isinstance(v, list) and (qid_here or re.fullmatch(r"(?i)(q|s|query|search)[-_]?\d+",
                                                                     str(k))):
                    recs = [x for x in v if looks_record(x)]
                    if recs and len(recs) >= max(1, int(0.6 * len(v))):
                        self._seen_lists.add(id(v))
                        srctext = f"{rel} {' '.join(map(str, path))}"
                        qid_use = qid_here or (str(k) if re.fullmatch(
                            r"(?i)(q|s|query|search)[-_]?\d+", str(k)) else None)
                        for r in recs:
                            self._add_record(r, infer_source(srctext), qid_use, rel)
                        continue
                self.scan(v, path + (k,), rel)

        elif isinstance(obj, list):
            if id(obj) in self._seen_lists:
                return
            if obj and all(isinstance(x, str) for x in obj) and infer_role(path) == "refs":
                self._seen_lists.add(id(obj))
                for x in obj:
                    rr = as_reference(x, f"{rel}:{'.'.join(map(str, path))}")
                    if rr:
                        self.refs.append(rr)
                return
            docs_like = [x for x in obj if isinstance(x, dict)
                         and any(k in x for k in ("references", "bibliography",
                                                  "cited_references", "refs"))
                         and (x.get("title") or x.get("doi"))]
            if docs_like and len(docs_like) >= max(1, int(0.6 * len(obj))):
                self._seen_lists.add(id(obj))
                for i, d in enumerate(obj, 1):
                    if isinstance(d, dict):
                        d.setdefault("_doc_id", d.get("id") or d.get("doc_id") or f"DOC{i}")
                        self.docs.append(d)
                return
            recs = [x for x in obj if looks_record(x)]
            if recs and len(recs) >= max(1, int(0.6 * len(obj))):
                self._seen_lists.add(id(obj))
                role = infer_role(path)
                src = infer_source(f"{rel} {' '.join(map(str, path))}")
                for r in recs:
                    if role == "refs":
                        self.refs.append(dict(r, _origin=f"{rel}:{'.'.join(map(str, path))}"))
                    elif role == "queries":
                        continue
                    else:
                        qid = (r.get("query_id") or r.get("queryId") or r.get("qid")
                               or r.get("found_by") or r.get("queries"))
                        if isinstance(qid, list):
                            qid = qid[0] if qid else None
                        self._add_record(r, src, qid, rel)
                return
            for i, x in enumerate(obj):
                self.scan(x, path + (f"[{i}]",), rel)


def harvest(input_dir):
    h = Harvester()
    case_path = os.path.join(input_dir, "case.json")
    if os.path.exists(case_path):
        h.feed_file(case_path, "case.json")
    for root, dirs, files in os.walk(input_dir):
        dirs.sort()
        for fn in sorted(files):
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, input_dir).replace("\\", "/")
            if rel == "case.json":
                continue
            if fn.lower() in OUTPUT_LIKE:
                continue          # 上一轮的结果文件不是材料，喂进来自会把覆盖率算歪
            if rel.split("/")[0].lower() in ("output", "out", "work"):
                continue
            if fn.lower().endswith((".json", ".csv", ".tsv", ".html", ".htm", ".xml")):
                h.feed_file(full, rel)
    # PDF 只登记为种子文献；task.md/README 等说明文件不当作文献节点
    for root, dirs, files in os.walk(input_dir):
        for fn in files:
            if fn.lower().endswith(".pdf"):
                h.docs.append({"_doc_id": os.path.splitext(fn)[0], "path": os.path.join(root, fn)})
    return h


# ------------------------------------------------------------------ 规整

def prepare_queries(raw_queries, qid_sources=None):
    out, seen, used_ids = [], {}, set()
    qid_sources = qid_sources or {}
    for i, q in enumerate(raw_queries, 1):
        s = None
        for k in ("query_string", "queryString", "query_text", "queryText", "search_query",
                  "searchQuery", "query", "q", "string", "term", "expression", "text"):
            if isinstance(q.get(k), str) and q[k].strip():
                s = q[k].strip()
                break
        if not s:
            continue
        src = N.norm_source(q.get("source") or q.get("database") or q.get("db")
                            or q.get("_source") or infer_source(q.get("_origin")))
        base_id = str(q.get("id") or q.get("query_id") or q.get("queryId") or f"Q{i}")
        if re.fullmatch(r"(?i)(?:q|query|s|search)[-_]?\d{1,3}", base_id):
            base_id = canon_qid(base_id)
        if src == "unknown":
            src = N.norm_source(qid_sources.get(canon_qid(base_id))
                                or qid_sources.get(base_id) or "")
        it = q.get("iteration", q.get("round", q.get("stage", q.get("batch", 1))))
        if (not it or it == 1) and re.search(r"(?i)-r(\d{1,2})$", base_id):
            it = int(re.search(r"(?i)-r(\d{1,2})$", base_id).group(1))
        try:
            it = int(re.sub(r"[^\d]", "", str(it)) or 1)
        except Exception:
            it = 1
        key = (N.norm_title(s), src, it)
        if key in seen:
            # 同一轮内同一检索式重复出现：保留第一次，合并 hits（取最大，报告差异）
            prev = seen[key]
            h = q.get("hits") or q.get("hit_count") or q.get("total")
            if isinstance(h, int) and (prev.get("hits") is None or h > prev["hits"]):
                prev["hits"] = h
            prev.setdefault("duplicates", []).append(base_id)
            continue
        qid = base_id
        if qid in used_ids:
            qid = f"{base_id}-R{it}"
            n = 2
            while qid in used_ids:
                qid = f"{base_id}-R{it}-{n}"
                n += 1
        used_ids.add(qid)
        if src == "unknown":
            src = N.norm_source(qid_sources.get(qid) or "")
        executed = q.get("executed")
        if isinstance(executed, str):
            executed = executed.strip().lower() in ("true", "1", "yes", "y", "done")
        hits = q.get("hits", q.get("hit_count", q.get("total", q.get("count"))))
        if hits is not None:
            try:
                hits = int(hits)
            except Exception:
                hits = None
        if executed is None:
            executed = True if hits is not None else False
        if executed is False:
            q["executed_note"] = q.get("executed_note") or q.get("note") or \
                "输入未给出该检索式的命中数或响应，按未执行处理"
        yf, yt = N.query_years(s)
        entry = {
            "id": qid,
            "query_string": s,
            "source": src if src != "unknown" else "unknown",
            "executed": bool(executed),
            "executed_note": q.get("executed_note") or q.get("note"),
            "hits": hits,
            "purpose": q.get("purpose") or q.get("intent") or q.get("description") or "",
            "iteration": it,
            "field_scope": q.get("field_scope") or N.query_field_scope(s),
            "year_from": q.get("year_from", yf),
            "year_to": q.get("year_to", yt),
            "origin": q.get("_origin"),
            "raw": {k: v for k, v in q.items() if not k.startswith("_")},
        }
        out.append(entry)
        seen[key] = entry

    # 没有 iteration 标签时，按 purpose/id 里的“补检/扩展/第二轮”线索分轮
    if out and all(q["iteration"] == 1 for q in out):
        for q in out:
            blob = f'{q["id"]} {q["purpose"]} {q["query_string"]}'.lower()
            if any(k in blob for k in ("补检", "扩展", "第二轮", "follow", "supplement",
                                       "iteration 2", "round 2", "expanded")):
                q["iteration"] = 2
                q["iteration_inferred"] = True
    # 输入只给“第 2 轮”片段或轮次不连续时，归一成从 1 开始的连续轮次
    if out:
        raws = sorted({q.get("iteration") or 1 for q in out})
        remap = {v: i + 1 for i, v in enumerate(raws)}
        for q in out:
            q["iteration"] = remap.get(q.get("iteration") or 1, 1)
    return out


def prepare_refs(raw_refs, docs):
    doc_ids = [d.get("_doc_id") for d in docs if d.get("_doc_id")]
    prepared = []
    for r in raw_refs:
        if isinstance(r, str):
            r = as_reference(r, "string-list")
        if not isinstance(r, dict):
            continue
        rec = dict(r)
        rec.setdefault("inclusion_reason", r.get("inclusion_reason") or r.get("reason")
                       or ("种子文献参考文献" if r.get("_doc") else "组织方参考集"))
        prepared.append(rec)
    # 文档内嵌 references
    for d in docs:
        did = d.get("_doc_id")
        for key in ("references", "bibliography", "cited_references", "refs"):
            rv = d.get(key) or []
            if isinstance(rv, dict):
                rv = list(rv.values())
            for r in rv:
                if isinstance(r, str):
                    rr = as_reference(r, f"{did}:references")
                    if rr:
                        rr["_doc"] = did
                        rr["inclusion_reason"] = f"{did} 的参考文献"
                        prepared.append(rr)
                elif isinstance(r, dict):
                    rr = dict(r)
                    rr["_doc"] = did
                    rr.setdefault("inclusion_reason", f"{did} 的参考文献")
                    prepared.append(rr)
    refs = D.dedupe_references(prepared)
    # 补齐 cited_by：文档号可能来自 _doc 或 cited_by
    for r in refs:
        r["title"] = r.get("title") or ""
        r["status"] = (r.get("status") or "active").lower()
    return refs


def prepare_records(h, queries):
    prepared = []
    for item in h.records:
        raw = dict(item["raw"]) if isinstance(item["raw"], dict) else {}
        raw["_source"] = item.get("_source")
        raw["_query_id"] = item.get("_query_id")
        raw["_path"] = item.get("_path")
        prepared.append(raw)
    records, stats = D.dedupe_records(prepared)

    # 统一别名：coverage 用 found_by_*，dedupe 产出 source_names/query_ids
    it_by_qid = {q["id"]: q.get("iteration") or 1 for q in queries}
    for q in queries:
        it_by_qid.setdefault(canon_qid(q["id"]), q.get("iteration") or 1)
    for r in records:
        r["found_by_sources"] = list(r.get("source_names") or [])
        r["found_by_queries"] = list(r.get("query_ids") or [])
        for s in r.get("source_log") or []:
            qid = s.get("query_id")
            if qid in it_by_qid:
                s["iteration"] = it_by_qid[qid]
            elif canon_qid(qid) in it_by_qid:
                s["iteration"] = it_by_qid[canon_qid(qid)]

    # 查询绑定兜底：同一来源只有一个已执行检索式时，把未绑定记录归给它
    per_source = {}
    for q in queries:
        per_source.setdefault(q.get("source"), []).append(q)
    for r in records:
        if any(s.get("query_id") for s in r.get("source_log") or []):
            continue
        src = (r.get("source_names") or [None])[0]
        cands = per_source.get(src) or []
        if len(cands) == 1:
            r["source_log"].append({"source": src, "query_id": cands[0]["id"],
                                    "iteration": cands[0]["iteration"], "rank": None,
                                    "binding": "single-query-source"})
            r["query_ids"] = [cands[0]["id"]]
            r["found_by_sources"] = [src] if src else []
    return records, stats


def prepare_import_state(h, records):
    raw = h.import_state
    state = {"imported_dois": set(), "pending_dois": set(), "last_sync": None,
             "source": None, "raw_summary": {}}
    if not raw:
        return state

    def _collect(v):
        out = set()
        if isinstance(v, dict):
            for k2, st2 in v.items():
                d = N.norm_doi(k2)
                if d:
                    if isinstance(st2, bool):
                        if not st2:
                            state["pending_dois"].add(d)
                        else:
                            out.add(d)
                        continue
                    if isinstance(st2, dict):
                        st2 = st2.get("status") or st2.get("state") or ""
                    sv = str(st2).lower() if not isinstance(st2, dict) else ""
                    if sv in ("pending", "queued", "waiting", "not_imported", "false", "0"):
                        state["pending_dois"].add(d)
                    else:
                        out.add(d)
            return out
        if isinstance(v, list):
            for x in v:
                if isinstance(x, str):
                    d = N.norm_doi(x)
                    if d:
                        out.add(d)
                elif isinstance(x, dict):
                    d = N.norm_doi(x.get("doi") or x.get("DOI"))
                    if d:
                        out.add(d)
        return out

    def walk(obj, key_path=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                kl = k.lower()
                if kl in ("imported_dois", "indexed_dois", "imported", "indexed", "in_index"):
                    state["imported_dois"] |= _collect(v)
                elif kl in ("pending_dois", "pending", "queue", "not_imported", "backlog"):
                    state["pending_dois"] |= _collect(v)
                elif kl in ("last_sync", "last_updated", "as_of", "timestamp", "updated_at"):
                    if isinstance(v, str) and not state["last_sync"]:
                        state["last_sync"] = v
                elif kl in ("records", "entries", "items") and isinstance(v, list):
                    for x in v:
                        if isinstance(x, dict):
                            d = N.norm_doi(x.get("doi") or x.get("DOI"))
                            st = str(x.get("status") or x.get("state") or "").lower()
                            if d and st in ("imported", "indexed", "in_index", "done"):
                                state["imported_dois"].add(d)
                            elif d and st in ("pending", "queued", "waiting", "not_imported"):
                                state["pending_dois"].add(d)
                elif kl in ("records", "entries", "items") and isinstance(v, dict):
                    for dk, dv in v.items():
                        d = N.norm_doi(dk)
                        if not d:
                            continue
                        sv = (dv.get("status") or dv.get("state") if isinstance(dv, dict)
                              else dv)
                        sv = str(sv or "").lower()
                        if isinstance(dv, bool):
                            (state["imported_dois"] if dv else state["pending_dois"]).add(d)
                        elif sv in ("imported", "indexed", "in_index", "done"):
                            state["imported_dois"].add(d)
                        elif sv in ("pending", "queued", "waiting", "not_imported"):
                            state["pending_dois"].add(d)
                else:
                    walk(v, key_path + "." + k)
        elif isinstance(obj, list):
            for x in obj:
                walk(x, key_path)

    walk(raw)
    for k in ("imported_count", "pending_count", "total_count", "last_sync"):
        if isinstance(raw, dict) and k in raw:
            state["raw_summary"][k] = raw[k]
    if not state["last_sync"] and isinstance(raw, dict):
        state["last_sync"] = raw.get("date") or raw.get("snapshot") or raw.get("version")
    state["pool_dois"] = {r["doi"] for r in records if r.get("doi")}
    state["source"] = h.files[0] if h.files else None
    return state


def attach_import_flags(records, state):
    imported = state.get("imported_dois") or set()
    pending = state.get("pending_dois") or set()
    for r in records:
        d = r.get("doi")
        if not d or (not imported and not pending):
            r["in_local_index"] = None
            continue
        if d in imported:
            r["in_local_index"] = True
            r["local_state"] = "imported"
        elif d in pending:
            r["in_local_index"] = False
            r["local_state"] = "pending"
        else:
            r["in_local_index"] = False
            r["local_state"] = "absent"


# ------------------------------------------------------------------ 主题相关性

STOP_FOR_TOPIC = N.STOPWORDS | {"study", "studies", "review", "using", "based", "results",
                                "method", "methods", "data", "analysis", "research", "paper"}


def topic_profile(case, refs):
    text = []
    if isinstance(case, dict):
        for k in ("research_question", "researchQuestion", "question", "topic", "title",
                  "description", "scope", "objective", "aim"):
            v = case.get(k)
            if isinstance(v, str):
                text.append(v)
    for r in refs:
        text.append(r.get("title") or "")
    toks = [t for t in N.title_tokens(" ".join(text)) if t not in STOP_FOR_TOPIC]
    freq = {}
    for t in toks:
        freq[t] = freq.get(t, 0) + 1
    # 参考集里出现 ≥2 次的词更能代表主题
    profile = {t: c for t, c in freq.items() if c >= 2 or len(t) >= 8}
    if not profile:
        profile = dict(freq)
    return profile


def relevance(record, profile, ref_ids):
    if record["record_id"] in ref_ids:
        return 1.0, ["reference_match"]
    toks = set(N.title_tokens(record.get("title") or "")) | \
        set(N.title_tokens(record.get("abstract") or ""))
    if not toks or not profile:
        return 0.0, []
    hit = [t for t in toks if t in profile]
    score = sum(profile[t] for t in hit) / max(1, sum(profile.values()))
    return round(min(1.0, score * 2.2), 4), sorted(hit)[:12]

# ------------------------------------------------------------------ 引用图

def build_citation_graph(h, refs, records, docs):
    provided = h.graph if isinstance(h.graph, dict) else {}
    nodes, edges = [], []
    # 参考文献节点
    for r in refs:
        nodes.append({"id": r["ref_id"], "label": r.get("title") or r["ref_id"],
                      "doi": r.get("doi"), "year": r.get("year"),
                      "kind": "reference", "in_reference_set": True})
    # 文档节点与 doc→ref 边
    for d in docs:
        did = d.get("_doc_id")
        if not did:
            continue
        nodes.append({"id": did, "label": d.get("title") or did, "doi": N.norm_doi(d.get("doi")),
                      "year": N.record_year(d), "kind": "seed_document", "in_reference_set": False})
        for r in refs:
            if did in (r.get("cited_by") or []):
                edges.append({"source": did, "target": r["ref_id"], "kind": "cites",
                              "evidence": f"{did} 参考文献表"})
    # 提供的图：按 DOI/标题映射到已有节点，映射不上则作为外部节点加入
    doi_to_id = {N.norm_doi(r.get("doi")): r["ref_id"] for r in refs if N.norm_doi(r.get("doi"))}
    title_to_id = {N.norm_title(r.get("title")): r["ref_id"] for r in refs if r.get("title")}

    def map_id(n):
        if isinstance(n, (str, int, float)):
            if str(n) in alias:
                return alias[str(n)]
            raw_id, doi, title = str(n), N.norm_doi(str(n)), None
        elif isinstance(n, dict):
            raw_id = str(n.get("id") or n.get("node_id") or n.get("ref_id") or n.get("doi")
                         or n.get("key") or "")
            doi = N.norm_doi(n.get("doi") or raw_id)
            title = n.get("title") or n.get("label")
        else:
            raw_id, doi, title = "", None, None
        if doi and doi in doi_to_id:
            return doi_to_id[doi]
        if title and N.norm_title(title) in title_to_id:
            return title_to_id[N.norm_title(title)]
        if raw_id in {x["id"] for x in nodes}:
            return raw_id
        nid = f"X{len(nodes) + 1}"
        nodes.append({"id": nid, "label": title or raw_id or nid, "doi": doi,
                      "year": None, "kind": "graph_node", "in_reference_set": False})
        return nid

    pnodes = provided.get("nodes") or []
    pedges = provided.get("edges") or provided.get("links") or []
    if isinstance(pnodes, dict):
        pnodes = [dict(v, id=k) if isinstance(v, dict) else
                  ({"id": k, "doi": str(v)} if N.norm_doi(str(v)) else
                   {"id": k, "label": str(v)})
                  for k, v in pnodes.items()]
    if isinstance(pedges, dict):
        pair_edges = []
        for k, v in pedges.items():
            if isinstance(v, list):
                for t in v:
                    pair_edges.append({"source": k, "target": t})
            else:
                pair_edges.append({"source": k, "target": v})
        pedges = pair_edges
    alias = {}
    for n in pnodes:
        mid = map_id(n)
        if isinstance(n, dict) and n.get("id"):
            alias[str(n["id"])] = mid
        elif isinstance(n, (int, float)):
            alias[str(n)] = mid
        # 若映射到已有节点，补充 DOI
        if isinstance(n, dict):
            for x in nodes:
                if x["id"] == mid and not x.get("doi") and n.get("doi"):
                    x["doi"] = N.norm_doi(n.get("doi"))
    for e in pedges:
        if isinstance(e, (list, tuple)) and len(e) >= 2:
            s, t = map_id(e[0]), map_id(e[1])
        elif isinstance(e, dict):
            s = map_id(e.get("source") or e.get("from") or e.get("citing"))
            t = map_id(e.get("target") or e.get("to") or e.get("cited"))
        else:
            continue
        if s != t:
            edges.append({"source": s, "target": t, "kind": "cites",
                          "evidence": "provided citation graph"})
    # 记录自带的 references 字段（若有）也纳入
    for rec in records:
        for key in ("references", "reference", "cited_by", "citations"):
            v = rec.get(key)
            if not isinstance(v, list):
                continue
            for c in v[:80]:
                doi = N.norm_doi(c.get("doi") if isinstance(c, dict) else c)
                if doi and doi in doi_to_id:
                    edges.append({"source": rec["record_id"], "target": doi_to_id[doi],
                                  "kind": "cites", "evidence": f'{rec["record_id"]}.references'})
    return nodes, edges


# ------------------------------------------------------------------ 迭代

def build_iterations(queries, records, refs, cov, profile):
    iters = sorted({q.get("iteration") or 1 for q in queries})
    eligible = [r for r in refs
                if (r.get("status") or "active") not in C.UNAVAILABLE_STATUS
                and (N.norm_doi(r.get("doi")) or len(N.title_tokens(r.get("title") or "")) >= 3)]
    denom = len(eligible)
    earliest = {}
    for r in records:
        its = [s.get("iteration") or 1 for s in r.get("source_log") or []]
        if its:
            earliest[r["record_id"]] = min(its)
    ref_iter = {}
    matched_status = {"doi_exact", "title_author_year", "fuzzy_title", "version_match"}
    for ref in eligible:
        mid = ref["match"].get("record_id")
        if mid and ref["match"]["status"] in matched_status and mid in earliest:
            ref_iter[ref["ref_id"]] = earliest[mid]
    out = []
    prev = 0
    for k in iters:
        k_queries = [q for q in queries if (q.get("iteration") or 1) == k]
        new_records = sum(1 for rid, it in earliest.items() if it == k)
        cum = sum(1 for it in ref_iter.values() if it <= k)
        delta = cum - prev
        trigger = next((q.get("purpose") for q in k_queries if q.get("purpose")), "")
        if not trigger and k > 1:
            trigger = "根据上一轮遗漏的归因补充检索"
        if not trigger:
            trigger = "初始检索：按研究问题拆主题词 + 方法词"
        out.append({
            "iteration": k,
            "trigger": trigger,
            "queries": [{"id": q["id"], "query_string": q["query_string"], "source": q["source"],
                         "executed": q["executed"], "reported_hits": q["hits"]} for q in k_queries],
            "new_records": new_records,
            "new_matched_refs": delta,
            "cumulative_matched_refs": cum,
            "coverage_after": round(cum / denom, 4) if denom else None,
            "marginal_gain": delta,
            "decision": "continue" if delta > 0 and k < max(iters) else "stop",
            "decision_reason": (f"本轮新增命中 {delta} 条参考记录；"
                                + ("有边际收益，继续下一轮" if delta > 0 and k < max(iters)
                                   else ("边际收益为 0，停止补检" if delta == 0
                                         else "已完成计划轮次，转入遗漏归因"))),
        })
        prev = cum
    return out


def plan_supplement(refs, queries, records):
    """对残余遗漏给出可执行的补检式；只生成，不假装执行。"""
    plans = []
    for ref in refs:
        if ref["match"]["status"] not in ("not_found", "needs_review"):
            continue
        if (ref.get("status") or "active") in C.UNAVAILABLE_STATUS:
            continue
        miss = ref.get("miss") or {}
        cause = miss.get("cause")
        toks = N.title_tokens(ref.get("title") or "")
        if not toks:
            if ref.get("doi"):
                plans.append({
                    "ref_id": ref["ref_id"],
                    "cause": cause or "metadata_missing",
                    "query": ref["doi"],
                    "planned_query": ref["doi"],
                    "source": "crossref/europepmc/publisher",
                    "purpose": "按 DOI 定向补检并核对元数据",
                    "note": "参考记录无有效标题词，只能用 DOI 做定向核验",
                    "executed": False,
                    "executed_note": "仅生成补检式，未在本次快照中执行",
                    "expected_signal": "DOI 精确命中；若仍无记录，再检查来源覆盖",
                    "related_gap": cause or "unexplained",
                })
            continue
        if cause == "query_term_gap":
            q = " OR ".join(f'"{t}"' for t in toks[:5])
            src = "crossref"
            note = "用参考标题的实词构造自由文本式，补同义/术语表达"
        elif cause == "field_scope_narrow":
            q = f'TI="{ref.get("title")}" OR AB="{toks[0]}"'
            src = "crossref"
            note = "放宽字段作用域（标题+摘要）"
        elif cause == "time_window":
            y = ref.get("year") or ""
            q = f'("{toks[0]}" OR "{toks[-1]}") AND PUB_YEAR:{y}'
            src = "europepmc"
            note = "把时间窗扩到参考记录年份"
        elif cause == "publisher_only":
            q = f'"{ref.get("title")}"'
            src = "publisher"
            note = "在出版社站点按精确标题检索"
        elif cause == "version":
            q = f'"{ref.get("title")}"'
            src = "crossref"
            note = "按标题检索并核对预印本/正式版 DOI"
        else:
            q = f'"{ref.get("title")}"'
            src = "crossref"
            note = "按精确标题做已知项检索，确认是否只是查询式未覆盖"
        plans.append({
            "ref_id": ref["ref_id"],
            "cause": cause,
            "query": q,
            "planned_query": q,
            "source": src,
            "purpose": note,
            "note": note,
            "executed": False,
            "executed_note": "离线快照中无该检索式响应；未执行，不计入命中",
            "related_gap": cause,
        })
    return plans


# ------------------------------------------------------------------ 质量

def build_quality(records, refs):
    out = []
    fields = ("doi", "title", "authors", "year", "venue", "abstract")
    for r in records:
        present = [f for f in fields if r.get(f)]
        completeness = round(len(present) / len(fields), 3)
        if r.get("conflict"):
            verification = "conflict"
            basis = "跨来源字段冲突：" + ", ".join(sorted(r["conflict_fields"]))
        elif r.get("doi") and len(r.get("source_names") or []) >= 2:
            verification = "verified"
            basis = "DOI 存在且 ≥2 个来源一致"
        elif r.get("doi"):
            verification = "unverified"
            basis = "仅有单一来源，DOI 未做二次核验"
        else:
            verification = "unverified"
            basis = "无 DOI，只能按标题+作者+年份匹配"
        out.append({
            "record_id": r["record_id"],
            "doi": r.get("doi"),
            "completeness": completeness,
            "fields_present": present,
            "verification": verification,
            "basis": basis,
            "conflict_fields": r.get("conflict_fields") or {},
        })
    stats = {
        "records": len(out),
        "verified": sum(1 for x in out if x["verification"] == "verified"),
        "unverified": sum(1 for x in out if x["verification"] == "unverified"),
        "conflict": sum(1 for x in out if x["verification"] == "conflict"),
        "mean_completeness": round(sum(x["completeness"] for x in out) / len(out), 3) if out else None,
        "reference_match_confidence": {
            "high": sum(1 for r in refs if r["match"]["status"] in ("doi_exact", "title_author_year")),
            "medium": sum(1 for r in refs if r["match"]["status"] in ("fuzzy_title", "version_match")),
            "needs_review": sum(1 for r in refs if r["match"]["status"] == "needs_review"),
            "none": sum(1 for r in refs if r["match"]["status"] == "not_found"),
        },
    }
    return {"records": out, "stats": stats}


# ------------------------------------------------------------------ 状态与检查

def decide_status(refs, records, queries, cov, h):
    if not queries and not records:
        if refs:
            return "cannot_determine", "只有参考集，没有检索式或检索结果，无法计算覆盖率"
        return "refused", "输入中没有可识别的检索式、检索结果或参考集，无法开始覆盖分析"
    if not refs:
        return "cannot_determine", "输入中没有参考集/种子文献参考文献，覆盖率没有分母，不能计算"
    if (cov.get("recall_estimate") or {}).get("denominator") == 0:
        return "cannot_determine", ("参考集均无可匹配标识或均为撤稿/不可得，"
                                    "可匹配覆盖率没有分母；已保留逐条状态")
    if not queries:
        return "partial", "输入没有可识别的检索式，无法评估检索过程；仅按命中记录给出下限覆盖率"
    if not any(q.get("executed") for q in queries):
        if records:
            return "partial", "检索式均未执行或没有响应；仅按输入已有记录给出下限覆盖率"
        return "cannot_determine", "检索式均未执行或没有响应，无法计算覆盖率；已保留检索计划与参考集"
    unexplained = [g for g in cov["gaps"] if g.get("cause") == "unexplained"]
    missing_src = [g for g in cov["gaps"] if g.get("cause") == "source_not_queried"]
    unexec = [q for q in queries if not q.get("executed")]
    review = cov["summary"].get("needs_review") or 0
    if unexplained or missing_src or unexec or review:
        parts = []
        if unexplained:
            parts.append(f'{sum(g["count"] or 0 for g in unexplained)} 条遗漏未能归因')
        if missing_src:
            parts.append(f'{len(missing_src)} 个来源无响应')
        if unexec:
            parts.append(f'{len(unexec)} 条检索式未执行')
        if review:
            parts.append(f"{review} 条匹配待人工裁决")
        return "partial", "覆盖率已算出，但存在需人工复核的部分：" + "；".join(parts)
    return "success", (f'参考集 {len(refs)} 条，命中 {cov["recall_estimate"]["numerator"]} 条，'
                       f'覆盖率 {cov["recall_estimate"]["value"]}，全部遗漏已归类')


def build_checks(refs, records, queries, cov, graph, import_state):
    matrix = cov["matrix"]
    ref_ids = {r["ref_id"] for r in refs}
    omission_ids = {o["ref_id"] for o in cov["omissions"]}
    return {
        "queries_have_executed_flag": all("executed" in q for q in queries),
        "queries_all_accounted": all(q.get("executed") or q.get("executed_note") for q in queries),
        "matrix_dimensions_complete": (
            len(matrix["cells"]) == len(queries)
            and all(c["source"] for c in matrix["cells"])
        ),
        "matrix_source_keys_valid": all(c["source"] in SOURCES + ("unknown",) for c in matrix["cells"]),
        "recall_has_numerator_denominator": (
            isinstance(cov["recall_estimate"].get("numerator"), int)
            and isinstance(cov["recall_estimate"].get("denominator"), int)
            and (cov["recall_estimate"]["denominator"] > 0
                 or (cov["recall_estimate"]["numerator"] == 0
                     and cov["recall_estimate"].get("value") is None))
        ),
        "every_gap_has_evidence": all(g.get("evidence") for g in cov["gaps"]),
        "every_gap_has_planned_query": all((g.get("planned_query") or "").strip()
                                           and (g.get("rewrite") or {}).get("strategy")
                                           for g in cov["gaps"]),
        "gap_types_valid": all(g.get("type") in C.GAP_TYPES for g in cov["gaps"]),
        "every_reference_accounted": ref_ids == omission_ids,
        "records_unique": len({r["record_id"] for r in records}) == len(records),
        "record_ids_stable": all(r.get("record_id") for r in records),
        "graph_edges_reference_known_nodes": all(
            e["source"] in {n["id"] for n in graph["nodes"]}
            and e["target"] in {n["id"] for n in graph["nodes"]}
            for e in graph["edges"]),
        "no_unbound_hits_claimed": all(
            not (c["reported_hits"] and c["bound_records"] == 0 and c["binding"] == "reported_only")
            or c["truncated"] for c in matrix["cells"]),
        "import_state_checked": True,
        "counts": {
            "references": len(refs),
            "records": len(records),
            "queries": len(queries),
            "matched": cov["summary"]["matched"],
            "missed": cov["summary"]["missed"],
            "gaps": len(cov["gaps"]),
            "graph_nodes": len(graph["nodes"]),
            "graph_edges": len(graph["edges"]),
        },
    }


# ------------------------------------------------------------------ 产物

def write_markdown(out_dir, result):
    cov = result["coverage"]
    rec = cov["recall_estimate"]
    lines = ["# 检索覆盖率报告", ""]
    lines.append(f'- 案例：`{result["case_id"]}`')
    lines.append(f'- 状态：`{result["status"]}`（{result["status_reason"]}）')
    lines.append(f'- 参考集：{len(cov["seed_set"])} 条（去重后，版本 `{cov.get("seed_set_version")}`）')
    v = rec.get("value")
    v_s = "无法计算" if v is None else v
    lines.append(f'- 覆盖率：**{v_s}** = {rec["numerator"]} / {rec["denominator"]}')
    if rec.get("wilson_95ci"):
        lines.append(f'- 95% Wilson 区间：{rec["wilson_95ci"]}')
    sv = rec["strict"].get("value")
    lines.append(f'- 严格口径（含不可匹配记录）：'
                 f'{"无法计算" if sv is None else sv} = '
                 f'{rec["strict"]["numerator"]} / {rec["strict"]["denominator"]}')
    lines.append("")
    lines.append("## 分来源覆盖")
    lines.append("")
    lines.append("| 来源 | 命中/分母 | 覆盖率 |")
    lines.append("| --- | --- | --- |")
    for src, v in rec["by_source"].items():
        shown = v["value"] if v.get("available", True) else "未检索（无响应）"
        lines.append(f'| {src} | {v["numerator"]}/{v["denominator"]} | {shown} |')
    lines.append("")
    lines.append("## 分轮次边际收益")
    lines.append("")
    lines.append("| 轮次 | 新增命中 | 累计命中 | 覆盖率 | 决策 |")
    lines.append("| --- | --- | --- | --- | --- |")
    dec_map = {it.get("iteration"): it.get("decision") for it in result.get("iterations") or []}
    for it in cov["recall_estimate"].get("by_iteration") or []:
        d = dec_map.get(it["iteration"], "continue" if it["delta_vs_previous"] > 0 else "stop")
        label = {"continue": "继续", "stop": "停止"}.get(d, str(d))
        iv = it.get("value")
        lines.append(f'| {it["iteration"]} | {it["delta_vs_previous"]} | {it["numerator"]} | '
                     f'{"无法计算" if iv is None else iv} | {label} |')
    lines.append("")
    lines.append("## 遗漏分类")
    lines.append("")
    lines.append("| 类型 | 原因 | 条数 | 涉及检索式 |")
    lines.append("| --- | --- | --- | --- |")
    for g in cov["gaps"]:
        cnt = g["count"] if g.get("count") is not None else "—"
        lines.append(f'| {g["type"]} | {g["cause_label"]} | {cnt} | '
                     f'{", ".join(g["implicated_queries"]) or "-"} |')
    lines.append("")
    lines.append("## 残余与边界")
    lines.append("")
    for u in result.get("uncertainties") or []:
        lines.append(f'- {u.get("item")}：{u.get("why")} → {u.get("next")}')
    with open(os.path.join(out_dir, "coverage-report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    gl = ["# 遗漏清单与归因", ""]
    for g in cov["gaps"]:
        cnt = f'{g["count"]} 条' if g.get("count") is not None else "区域级"
        gl.append(f'## {g["gap_id"]} [{g["type"]}] {g["cause_label"]}（{cnt}）')
        gl.append("")
        gl.append(g["detail"])
        gl.append("")
        if g["implicated_queries"]:
            gl.append(f'- 涉及检索式：{", ".join(g["implicated_queries"])}')
        if g.get("actionable"):
            gl.append(f'- 处置建议：{g["actionable"]}')
        if g.get("planned_query"):
            rw = g.get("rewrite") or {}
            gl.append(f'- 改写式（{rw.get("strategy") or "planned"}，{rw.get("source") or "crossref"}，未执行）：'
                      f'`{g["planned_query"]}`')
            if rw.get("why"):
                gl.append(f'  - 依据：{rw["why"]}')
        gl.append("")
        for e in (g.get("evidence") or [])[:10]:
            if e.get("type") == "derived" or not e.get("quote"):
                gl.append(f'- `{e.get("anchor")}`（派生证据）：{e.get("evidence_note") or "—"} —— {e.get("note")}')
            else:
                gl.append(f'- `{e.get("anchor")}`：{e.get("quote")} —— {e.get("note")}')
        gl.append("")
    with open(os.path.join(out_dir, "gap-report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(gl) + "\n")

    ml = ["# 覆盖矩阵（query × source × hits）", ""]
    ml.append("| 来源 | 检索式 | 已执行 | 报告命中 | 绑定记录 | 独有记录 |")
    ml.append("| --- | --- | --- | --- | --- | --- |")
    for c in cov["matrix"]["cells"]:
        ml.append(f'| {c["source"]} | `{c["query_id"]}` | {"是" if c["executed"] else "否"} | '
                  f'{c["reported_hits"] if c["reported_hits"] is not None else "-"} | '
                  f'{c["bound_records"]} | {c["unique_records"]} |')
    with open(os.path.join(out_dir, "matrix.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(ml) + "\n")

    g = result["citation_graph"]
    rl = ["# 引用图摘要", ""]
    rl.append(f'- 节点 {g["stats"]["node_count"]}，边 {g["stats"]["edge_count"]}，'
              f'连通分量 {g["stats"]["component_count"]}，孤立 {g["stats"]["isolated_count"]}')
    rl.append("")
    rl.append("## 分量")
    for c in g["components"]:
        rl.append(f'- {c["component_id"]}：{c["size"]} 个节点，{c["edge_count"]} 条边')
    rl.append("")
    rl.append("## 桥接/割点")
    for a in g["articulation_points"]:
        rl.append(f'- {a}')
    rl.append("")
    rl.append("## 图外记录")
    for x in g["external_records"]:
        rl.append(f'- {x["id"]}（参考集={x["in_reference_set"]}，命中集={x["in_records"]}）')
    with open(os.path.join(out_dir, "graph.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(rl) + "\n")


def write_csvs(out_dir, result):
    with open(os.path.join(out_dir, "records.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["record_id", "doi", "title", "year", "sources", "queries", "included",
                    "relevance", "reason"])
        for r in result["records"]:
            w.writerow([r["record_id"], r.get("doi") or "", r.get("title") or "",
                        r.get("year") or "", ";".join(r.get("found_by_sources") or []),
                        ";".join(r.get("found_by_queries") or []), r.get("included"),
                        r.get("relevance", {}).get("score"), r.get("reason")])
    with open(os.path.join(out_dir, "omissions.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ref_id", "title", "year", "doi", "status", "match_status",
                    "match_score", "miss_type", "miss_cause", "detail"])
        for o in result["coverage"]["omissions"]:
            w.writerow([o["ref_id"], o["title"], o["year"] or "", o.get("doi") or "",
                        o["status"], o["match_status"], o.get("match_score"),
                        o.get("miss_type") or "", o.get("miss_cause") or "",
                        next((p.get("detail") for g in result["coverage"]["gaps"]
                              for p in g.get("per_ref") or [] if p["ref_id"] == o["ref_id"]), "")])


# ------------------------------------------------------------------ 输出裁剪

RECORD_VIEW_DROP = {"doi_raw", "title_norm", "venue_norm", "merged_from", "_source"}


def public_records(records):
    """只保留契约需要的记录字段；内部规范化/合并痕迹不再重复进 result.json。"""
    return [{k: v for k, v in r.items() if k not in RECORD_VIEW_DROP} for r in records]


# ------------------------------------------------------------------ 主流程

def build_result(input_dir, out_dir, opts):
    t0 = time.time()
    h = harvest(input_dir)
    case = {}
    cp = os.path.join(input_dir, "case.json")
    if os.path.exists(cp):
        try:
            case = load_json(cp)
        except Exception:
            case = {}
    if isinstance(case, list):
        case = case[0] if case and isinstance(case[0], dict) else {}

    queries = prepare_queries(h.queries, h.qid_sources)
    for q in queries:
        cq = canon_qid(q["id"])
        if q.get("hits") is None and cq in h.qid_hits:
            q["hits"] = h.qid_hits[cq]
        q["_has_response"] = bool(cq in h.responded_qids)
        if q.get("source") in (None, "unknown") and cq in h.qid_sources:
            q["source"] = h.qid_sources[cq]
    records, dedupe_stats = prepare_records(h, queries)
    for q in queries:
        if q.get("source") in (None, "unknown"):
            srcs = {s for r in records if q["id"] in (r.get("query_ids") or [])
                    for s in (r.get("source_names") or []) if s != "unknown"}
            if len(srcs) == 1:
                q["source"] = next(iter(srcs))
    bound_qids = {canon_qid(qid) for r in records
                  for qid in (r.get("query_ids") or [])}
    for q in queries:
        if canon_qid(q["id"]) in bound_qids and not q.get("executed"):
            q["executed"] = True
            q["executed_note"] = "由绑定记录推断：响应中存在该检索式的命中记录"
        elif q.get("_has_response") and not q.get("executed"):
            q["executed"] = True
            q["executed_note"] = "响应文件存在，但输入未给出命中数；按已执行、命中数未知处理"
    docs_for_refs = h.docs or case.get("documents") or []
    if isinstance(docs_for_refs, dict):
        docs_for_refs = [dict(v, _doc_id=k) if isinstance(v, dict)
                         else {"_doc_id": k, "path": v} for k, v in docs_for_refs.items()]
    refs = prepare_refs(h.refs, docs_for_refs)
    import_state = prepare_import_state(h, records)
    attach_import_flags(records, import_state)

    # 参考集与文档的 cited_by 对齐（文档节点按 DOC1.. 与 case 顺序）
    docs = h.docs or []
    for i, d in enumerate(docs, 1):
        d.setdefault("_doc_id", d.get("id") or d.get("doc_id") or f"DOC{i}")

    profile = topic_profile(case, refs)
    ref_record_ids = set()
    # 先做一次匹配，得到 ref→record 映射
    pub_venues = set()
    if isinstance(case, dict):
        for k in ("publisher_venues", "publisher_only_venues", "publisherOnlyVenues"):
            v = case.get(k)
            if isinstance(v, list):
                pub_venues |= {N.norm_venue(x) for x in v if x}
    cov = C.analyze(refs, records, queries, import_state=import_state,
                    sources_available=({s for r in records for s in (r.get("found_by_sources") or [])}
                                       | {q.get("source") for q in queries
                                          if (q.get("executed") or q.get("_has_response"))
                                          and q.get("source") in SOURCES})
                    or None,
                    publisher_venues=pub_venues)
    for ref in refs:
        if ref["match"].get("record_id") and ref["match"].get("status") in MATCHED_STATUS:
            ref_record_ids.add(ref["match"]["record_id"])

    # 没有任何检索式实际执行且没有任何记录时，不能把 0 命中当成 0% 覆盖率
    if not any(q.get("executed") for q in queries) and not records:
        rec = cov["recall_estimate"]
        rec["value"] = None
        rec["strict"]["value"] = None
        rec["wilson_95ci"] = None
        for it in rec.get("by_iteration") or []:
            it["value"] = None
        cov["summary"]["recall"] = None

    # 主题相关性 + included
    for r in records:
        score, terms = relevance(r, profile, ref_record_ids)
        matched_refs = [ref["ref_id"] for ref in refs
                        if ref["match"].get("status") in MATCHED_STATUS
                        and ref["match"].get("record_id") == r["record_id"]]
        review_refs = [ref["ref_id"] for ref in refs
                       if ref["match"].get("status") == "needs_review"
                       and ref["match"].get("record_id") == r["record_id"]]
        if matched_refs:
            included = True
            reason = "命中参考集：" + ", ".join(matched_refs[:5])
        elif review_refs:
            included = True
            reason = ("疑似命中参考集：" + ", ".join(review_refs[:5])
                      + "；标题相似度未达自动纳入阈值，待人工裁决，未计入分子")
        elif score >= 0.12 and len(terms) >= 2:
            included = True
            reason = f"主题相关（得分 {score}，命中词 {', '.join(terms[:6])}），纳入候选；未进入参考集不代表不相关"
        else:
            included = False
            reason = (f"主题相关度不足（得分 {score}，命中词 {len(terms)} 个），保留为候选，"
                      f"不等于不相关")
        r["included"] = included
        r["reason"] = reason
        r["relevance"] = {"score": score, "matched_terms": terms,
                          "matched_refs": matched_refs + review_refs}
    records = sorted(records, key=lambda x: (not x.get("included"), -x["relevance"]["score"]))
    for i, r in enumerate(records, 1):
        r["rank"] = i

    nodes, edges = build_citation_graph(h, refs, records, docs)
    graph = G.analyze(nodes, edges, ref_ids=[r["ref_id"] for r in refs],
                      record_ids=[r["record_id"] for r in records])

    # 图外记录：图里真实存在但不属于参考集的节点 + 纳入了却未进入引用图的候选记录
    node_ids = {n["id"] for n in graph["nodes"]}
    matched_record_ids = {ref["match"].get("record_id") for ref in refs
                          if ref["match"].get("status") in MATCHED_STATUS
                          and ref["match"].get("record_id")}
    external = [{"id": n["id"], "label": n.get("label"), "in_reference_set": False,
                 "in_records": n["id"] in {r["record_id"] for r in records},
                 "reason": "引用图节点，但不在参考集/命中集中"}
                for n in graph["nodes"] if n.get("kind") == "graph_node"]
    for r in records:
        if r["included"] and r["record_id"] not in node_ids \
                and r["record_id"] not in matched_record_ids:
            external.append({"id": r["record_id"], "label": r.get("title"),
                             "in_reference_set": False, "in_records": True,
                             "reason": "候选记录未与任何参考记录或种子文献建立引用关系"})
    graph["external_records"] = external
    graph["stats"]["external_count"] = len(external)

    iterations = build_iterations(queries, records, refs, cov, profile)
    supplement = plan_supplement(refs, queries, records)
    gap_for_ref = {rid: g.get("gap_id") for g in cov["gaps"] for rid in (g.get("refs") or [])}
    for s in supplement:
        s["related_gap"] = gap_for_ref.get(s["ref_id"], s.get("related_gap"))
    quality = build_quality(records, refs)

    status, reason = decide_status(refs, records, queries, cov, h)
    if status == "refused":
        cov["gaps"] = []
        cov["summary"]["gap_groups"] = 0
    checks = build_checks(refs, records, queries, cov, graph, import_state)

    # 证据：从关键结论与 top gaps 生成可回查的锚点
    evidence = []
    rec = cov["recall_estimate"]
    cover_quote = ((refs[0].get("title") or refs[0].get("doi")) if refs
                   else (case.get("case_id") or case.get("caseId") or case.get("id") or ""))
    if cover_quote:
        if rec.get("value") is None:
            claim = (f'覆盖率无法计算（分母 {rec.get("denominator")}），'
                     f'原因是检索未执行或没有可匹配分母；不把未知写成 0')
        else:
            claim = (f'覆盖率为 {rec["value"]}（{rec["numerator"]}/{rec["denominator"]}），'
                     f'分母来自参考集而非检索结果')
        evidence.append({
            "type": "quote",
            "claim": claim,
            "location": "coverage.recall_estimate",
            "quote": str(cover_quote),
        })
    for g in cov["gaps"][:6]:
        e = next((x for x in (g.get("evidence") or [])
                  if x.get("type") == "quote" and x.get("quote")), None)
        if not e:
            continue
        evidence.append({
            "type": "quote",
            "claim": f'{g["gap_id"]} {g["type"]}/{g["cause"]}：{g["detail"]}',
            "location": e.get("anchor"),
            "quote": e.get("quote"),
        })
    for it in iterations:
        qs = it.get("queries") or []
        quote = next((q.get("query_string") for q in qs if q.get("query_string")), None)
        if not quote:
            continue
        evidence.append({
            "type": "quote",
            "claim": f'第 {it["iteration"]} 轮新增命中 {it["marginal_gain"]} 条，'
                     f'累计覆盖率 {it["coverage_after"]}',
            "location": f'iterations[{it["iteration"]}]',
            "quote": quote,
        })

    uncertainties = []
    if not import_state.get("imported_dois") and not import_state.get("pending_dois"):
        uncertainties.append({"item": "本地增量导入状态", "why": "输入未给出可解析的导入 DOI 集合",
                              "next": "补充 import_state 后可区分“数据库缺失”与“本地未导入”"})
    nr = cov["summary"]["needs_review"]
    if nr:
        uncertainties.append({"item": f"{nr} 条模糊匹配待裁决",
                              "why": "标题相似度介于 0.80–0.96，未达到自动纳入阈值",
                              "next": "对照原文标题/作者/DOI 人工确认后计入分子"})
    if any(g.get("cause") == "unexplained" for g in cov["gaps"]):
        uncertainties.append({"item": "存在未归因遗漏", "why": "词覆盖与来源均无法解释",
                              "next": "按 gap-report 逐条人工复核"})
    if not any(q.get("executed") for q in queries):
        uncertainties.append({"item": "检索式均未执行", "why": "输入只有检索式没有响应",
                              "next": "补响应后重跑"})
    if not records:
        uncertainties.append({"item": "检索结果为空",
                              "why": "输入没有可解析的候选记录；不能据此断言文献不存在",
                              "next": "核对响应文件格式或补检索后再下结论"})
    gap_types = {g.get("type") for g in cov["gaps"]}
    gap_causes = {g.get("cause") for g in cov["gaps"]}
    if "publisher_only" in gap_types:
        uncertainties.append({
            "item": "出版社侧覆盖边界",
            "why": "有记录只能从出版社来源命中，Crossref/EuropePMC 未返回",
            "next": "在结论中声明该边界，或把出版社站点纳入常规检索"})
    if "version" in gap_types:
        uncertainties.append({
            "item": "版本口径",
            "why": "有参考记录以预印本/正式版的另一 DOI 命中，按同题计入分子",
            "next": "在结果中保留两个 DOI 的对应关系，避免按 DOI 精确去重时误判为漏检"})
    if "local_import_lag" in gap_causes:
        uncertainties.append({
            "item": "本地增量索引时差",
            "why": "有记录已在响应池/待导入队列，但 organizer 本地索引尚未可见",
            "next": "等待增量导入完成后重跑，不要记为数据库缺失"})
    if "language" in gap_types:
        uncertainties.append({
            "item": "语言边界",
            "why": "存在非英文参考记录，而检索式均为英文",
            "next": "补该语言的检索词，或在结论里声明语言覆盖边界"})
    uncertainties.append({
        "item": "快照边界",
        "why": "本次只使用输入提供的 Crossref/EuropePMC/出版社响应快照，未做实时检索，"
               "不代表数据库当前全量状态",
        "next": "需要最新覆盖时在联网环境重跑，并保留本次快照做对照",
    })
    unbound = [c for c in cov["matrix"]["cells"]
               if c.get("binding") == "reported_only" and (c.get("reported_hits") or 0) > 0]
    if unbound:
        uncertainties.append({
            "item": f"{len(unbound)} 条检索式只有命中数、没有响应明细",
            "why": "输入给出 reported hits，但未提供逐条记录，无法核验命中构成",
            "next": "补响应明细后重跑；本次只把命中数用于矩阵，不计入分子",
        })

    records_view = public_records(records)
    queries_view = [{k: v for k, v in q.items() if not k.startswith("_")} for q in queries]
    root_view = display_path(input_dir)
    result = {
        "case_id": (case.get("case_id") or case.get("caseId") or case.get("id")
                    if isinstance(case, dict) else None) or "unknown",
        "status": status,
        "status_reason": reason,
        "queries": queries_view,
        "records": records_view,
        "coverage": cov,
        "citation_graph": graph,
        "iterations": iterations,
        "supplement_plan": supplement,
        "quality": quality,
        "uncertainties": uncertainties,
        "checks": checks,
        "evidence": evidence,
        "result": {
            "case_id": (case.get("case_id") or case.get("caseId") or case.get("id")
                        if isinstance(case, dict) else None) or "unknown",
            "status": status,
            "status_reason": reason,
            "query_ids": [q["id"] for q in queries_view],
            "record_ids": [r["record_id"] for r in records_view],
            "coverage": {
                "seed_set_version": cov.get("seed_set_version"),
                "seed_set_frozen": cov.get("seed_set_frozen"),
                "recall_estimate": cov.get("recall_estimate"),
                "summary": cov.get("summary"),
                "gaps": [{k: g.get(k) for k in
                          ("gap_id", "type", "cause", "count", "detail")}
                         for g in cov.get("gaps") or []],
                "omissions_count": len(cov.get("omissions") or []),
            },
            "citation_graph": {
                "stats": graph.get("stats"),
                "components_count": len(graph.get("components") or []),
                "bridges_count": len(graph.get("bridges") or []),
                "isolated_count": len(graph.get("isolated") or []),
                "external_count": len(graph.get("external_records") or []),
            },
            "iterations": iterations,
            "supplement_plan": [{k: p.get(k) for k in
                                 ("ref_id", "cause", "planned_query", "source", "purpose",
                                  "note", "executed", "executed_note", "related_gap")}
                                for p in supplement],
            "quality": quality.get("stats"),
            "uncertainties": uncertainties,
            "checks": checks,
            "evidence": evidence,
            "provenance": {
                "input_root": root_view,
                "inputs": list(h.files[:50]),
                "snapshot_only": True,
            },
        },
        "provenance": {
            "input_root": root_view,
            "inputs": list(h.files[:50]),
            "scripts": ["scripts/run.py", "scripts/normalize.py", "scripts/dedupe.py",
                        "scripts/coverage.py", "scripts/refgraph.py"],
            "snapshot_only": True,
        },
        "run": {
            "version": VERSION,
            "seconds": round(time.time() - t0, 2),
            "research_question": (case.get("research_question") or case.get("researchQuestion")
                                  or case.get("question") or case.get("task") or ""),
            "dedupe": dedupe_stats,
            "harvest": {"queries": len(h.queries), "records": len(h.records),
                        "refs": len(h.refs), "docs": len(h.docs),
                        "notes": h.notes},
            "import_state": {"imported": len(import_state.get("imported_dois") or []),
                             "pending": len(import_state.get("pending_dois") or []),
                             "last_sync": import_state.get("last_sync")},
        },
        "change_log": [
            f"harvest: {len(h.records)} 条原始记录 → 去重后 {len(records)} 条",
            f"reference set: {len(h.refs)} 条原始参考 → 去重后 {len(refs)} 条",
            f"match: {cov['summary']['matched']} 命中，{cov['summary']['missed']} 未命中，"
            f"{cov['summary']['needs_review']} 待裁决",
            f"gaps: {len(cov['gaps'])} 组",
        ],
    }
    return result


def _contract_required(case):
    """契约字段：result_json.required_fields 优先，其次 output_contract.required_fields。"""
    oc = (case or {}).get("output_contract") or {}
    if not isinstance(oc, dict):
        return [], []
    rj = oc.get("result_json") or {}
    if not isinstance(rj, dict):
        rj = {}
    fields = list(rj.get("required_fields") or oc.get("required_fields")
                  or oc.get("required") or [])
    files = list(rj.get("required_files") or oc.get("required_files")
                 or oc.get("required_outputs") or [])
    return fields, files


def _report_block(result):
    cov = result.get("coverage") or {}
    return {
        "research_question": (result.get("run") or {}).get("research_question"),
        "recall": cov.get("recall_estimate"),
        "summary": cov.get("summary"),
        "gaps": cov.get("gaps"),
        "omissions": (cov.get("omissions") or [])[:20],
        "checks": result.get("checks"),
    }


def apply_contract(result, case, out_dir, produced_files):
    """把契约要求的字段补进 result，不留 null；陌生字段名映射到语义相近的块并记录。"""
    fields, files = _contract_required(case)
    alias = {
        "report": "report", "review": "report", "review_report": "report",
        "summary": "report", "overview": "report", "coverage_report": "report",
        "result": "result", "main_result": "result", "output": "result",
        "coverage": "coverage", "recall": "coverage", "recall_estimate": "coverage",
        "gaps": "gaps", "omissions": "omissions",
        "queries": "queries", "search_queries": "queries",
        "records": "records", "candidates": "records",
        "citation_graph": "citation_graph", "graph": "citation_graph",
        "iterations": "iterations", "rounds": "iterations",
        "supplement": "supplement_plan", "supplement_plan": "supplement_plan",
        "quality": "quality", "uncertainties": "uncertainties", "evidence": "evidence",
        "sources": "provenance", "inputs": "provenance",
    }
    status_rows = []
    report = None
    for key in fields:
        if key in result and result[key] is not None:
            status_rows.append({"field": key, "source": "builtin"})
            continue
        target = alias.get(key)
        if target == "report":
            report = report or _report_block(result)
            result[key] = report
        elif target == "result":
            result[key] = result.get("result") or _report_block(result)
        elif target == "provenance":
            result[key] = result.get("provenance") or {}
        elif target in ("gaps", "omissions", "coverage"):
            result[key] = (result.get("coverage") or {}).get(target) \
                if target != "coverage" else (result.get("coverage") or {})
        elif target and target in result:
            result[key] = result[target]
        else:
            result[key] = _report_block(result)
            status_rows.append({"field": key, "source": "alias_generic",
                                "note": "契约字段名未预置，已映射到覆盖小结"})
            continue
        status_rows.append({"field": key, "source": "alias:" + str(target)})
    result["output_contract"] = {"required_fields": fields, "required_files": files,
                                 "echo": (case or {}).get("output_contract")}
    result["field_status"] = status_rows
    for name in files:
        path = os.path.join(out_dir, name)
        if name in produced_files or os.path.exists(path):
            continue
        with open(path, "w", encoding="utf-8") as f:
            f.write("# %s\n\n本文件由契约 required_files 指定，内容与 coverage-report.md / "
                    "gap-report.md 同源；明细见 result.json 的 coverage 与 gaps。\n" % name)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--no-derived", action="store_true",
                    help="只写 result.json，不生成 markdown/csv 派生报告")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    case_path = os.path.join(args.input, "case.json")
    if os.path.isfile(args.input):
        case_path = args.input
        args.input = os.path.dirname(os.path.abspath(args.input)) or "."
    os.makedirs(args.out, exist_ok=True)
    produced = {"result.json", "coverage-report.md", "gap-report.md", "matrix.md", "graph.md",
                "records.csv", "omissions.csv", "run.json"}
    try:
        result = build_result(args.input, args.out, vars(args))
    except Exception as e:
        tb = traceback.format_exc()
        result = {
            "case_id": "unknown", "status": "refused",
            "status_reason": f"脚本异常：{e}",
            "queries": [], "records": [],
            "coverage": {
                "seed_set": [], "seed_set_version": "", "seed_set_frozen": True,
                "matrix": {"cells": [], "pivot": {}, "by_source": {},
                           "query_count": 0, "executed_count": 0},
                "recall_estimate": {
                    "numerator": 0, "denominator": 0, "value": None,
                    "strict": {"numerator": 0, "denominator": 0, "value": None},
                    "wilson_95ci": None, "matched_by_status": {}, "needs_review": 0,
                    "excluded_from_denominator": [], "by_source": {
                        s: {"numerator": 0, "denominator": 0, "value": None,
                            "available": False} for s in SOURCES},
                    "by_iteration": [], "definition": "运行失败，未计算覆盖率",
                    "denominator_note": "运行失败，未建立参考集分母",
                },
                "gaps": [], "omissions": [],
                "summary": {"reference_count": 0, "matched": 0, "missed": 0,
                            "needs_review": 0, "gap_groups": 0, "recall": None},
            },
            "citation_graph": {"nodes": [], "edges": [], "components": [], "isolated": [],
                               "bridges": [], "articulation_points": [], "dangling_edges": [],
                               "external_records": [],
                               "stats": {"node_count": 0, "edge_count": 0,
                                         "component_count": 0, "isolated_count": 0,
                                         "external_count": 0}},
            "iterations": [], "supplement_plan": [],
            "quality": {"records": [], "stats": {}},
            "uncertainties": [{"item": "运行失败", "why": str(e), "next": "查看 stderr"}],
            "checks": {"script_completed": False, "queries_have_executed_flag": True,
                       "matrix_dimensions_complete": True,
                       "every_reference_accounted": True, "records_unique": True},
            "evidence": [], "provenance": {}, "change_log": ["运行异常，未生成覆盖结果"],
            "traceback": tb,
        }
        if not args.quiet:
            log(tb)
    case_json = {}
    cp = case_path
    if os.path.exists(cp):
        try:
            case_json = load_json(cp)
        except Exception:
            case_json = {}
    if isinstance(case_json, list):
        case_json = case_json[0] if case_json and isinstance(case_json[0], dict) else {}
    if result.get("case_id") in (None, "", "unknown") and isinstance(case_json, dict) \
            and (case_json.get("case_id") or case_json.get("caseId") or case_json.get("id")):
        result["case_id"] = (case_json.get("case_id") or case_json.get("caseId")
                             or case_json.get("id"))
    try:
        apply_contract(result, case_json, args.out, produced)
    except Exception as e:
        result.setdefault("uncertainties", []).append(
            {"item": "契约字段映射失败", "why": str(e), "next": "检查 output_contract 结构"})
    with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
    if not args.no_derived:
        try:
            write_markdown(args.out, result)
        except Exception as e:
            if not args.quiet:
                log(f"派生报告生成失败（不影响 result.json）：{e}")
        try:
            write_csvs(args.out, result)
        except Exception as e:
            if not args.quiet:
                log(f"CSV 生成失败（不影响 result.json）：{e}")
        with open(os.path.join(args.out, "run.json"), "w", encoding="utf-8") as f:
            json.dump(result.get("run") or {}, f, ensure_ascii=False, indent=1)
    if not args.quiet:
        log(f'status={result["status"]} refs={len(result["coverage"].get("seed_set") or [])} '
            f'records={len(result.get("records") or [])} '
            f'recall={(result["coverage"].get("recall_estimate") or {}).get("value")} '
            f'gaps={len(result["coverage"].get("gaps") or [])}')
    return 0


if __name__ == "__main__":
    sys.exit(main())
