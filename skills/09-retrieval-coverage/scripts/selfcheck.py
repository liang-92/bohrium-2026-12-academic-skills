#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selfcheck.py — 对 result.json 做契约与自洽性检查（不重新检索、不修改结果）。

用法：
  python scripts/selfcheck.py --result /app/output/result.json
  python scripts/selfcheck.py --result examples/example_result.json --input examples/example_case
  python scripts/selfcheck.py --result /app/output/result.json --dir /app/output --input /input

退出码：0 全部通过；1 有错误。warn 不影响退出码。
"""

import argparse
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from coverage import GAP_TYPES  # noqa: E402

STATUSES = {"success", "partial", "cannot_determine", "refused"}
SOURCES = {"crossref", "europepmc", "publisher", "unknown"}
OMISSION_STATUS = {"hit", "review", "miss"}
MATCH_STATUS = {"doi_exact", "title_author_year", "fuzzy_title", "version_match",
                "needs_review", "not_found"}
VERIFY = {"verified", "unverified", "conflict"}
REQUIRED_FILES = ("coverage-report.md", "gap-report.md", "matrix.md", "graph.md",
                  "records.csv", "omissions.csv", "run.json")


class Checker:
    def __init__(self):
        self.errors = []
        self.warns = []

    def req(self, cond, msg):
        if not cond:
            self.errors.append(msg)
        return bool(cond)

    def warn(self, cond, msg):
        if not cond:
            self.warns.append(msg)
        return bool(cond)


def _nonempty(v):
    return isinstance(v, str) and v.strip() != ""


def _norm_ws(v):
    return re.sub(r"\s+", " ", str(v or "")).strip()


def load_corpus(input_dir):
    """把输入目录的文本证据拼成可检索字符串；用于核验 quote 是否原文。"""
    if not input_dir or not os.path.isdir(input_dir):
        return None
    skip_dirs = {"out", "output", "work", "results", "artifacts", "__pycache__"}
    skip_files = {"result.json", "example_result.json", "run.json", "selfcheck.json",
                  "score.json", "manifest.json"}
    chunks = []
    for root, dirs, files in os.walk(input_dir):
        dirs[:] = sorted(d for d in dirs if d.lower() not in skip_dirs)
        for fn in sorted(files):
            if fn.lower() in skip_files:
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext not in (".json", ".md", ".txt", ".csv", ".yaml", ".yml",
                           ".html", ".htm"):
                continue
            path = os.path.join(root, fn)
            try:
                with open(path, "r", encoding="utf-8-sig") as f:
                    raw = f.read()
            except (OSError, UnicodeError):
                continue
            if ext == ".json":
                try:
                    obj = json.loads(raw)

                    def walk(x):
                        if isinstance(x, str):
                            chunks.append(x)
                        elif isinstance(x, dict):
                            for v in x.values():
                                walk(v)
                        elif isinstance(x, list):
                            for v in x:
                                walk(v)
                    walk(obj)
                except Exception:
                    chunks.append(raw)
            else:
                chunks.append(raw)
    return _norm_ws(" ".join(chunks))


def check(result, out_dir=None, corpus=None):
    c = Checker()
    if not isinstance(result, dict):
        c.errors.append("result 不是 JSON 对象")
        return c

    for k in ("case_id", "status", "status_reason", "queries", "records", "coverage",
              "citation_graph", "iterations", "quality", "uncertainties", "checks"):
        c.req(k in result, f"缺少顶层字段：{k}")
    status = result.get("status")
    c.req(status in STATUSES, f"status 非法：{status!r}")
    c.req(_nonempty(result.get("status_reason")), "status_reason 为空")

    queries = result.get("queries") if isinstance(result.get("queries"), list) else []
    records = result.get("records") if isinstance(result.get("records"), list) else []
    cov = result.get("coverage") if isinstance(result.get("coverage"), dict) else {}
    graph = result.get("citation_graph") if isinstance(result.get("citation_graph"), dict) else {}
    iters = result.get("iterations") if isinstance(result.get("iterations"), list) else []
    quality = result.get("quality") if isinstance(result.get("quality"), dict) else {}

    # ---------------- queries
    qids = []
    for i, q in enumerate(queries):
        c.req(isinstance(q, dict), f"queries[{i}] 不是对象")
        if not isinstance(q, dict):
            continue
        qid = q.get("id")
        c.req(_nonempty(qid), f"queries[{i}] 缺少 id")
        qids.append(qid)
        c.req(_nonempty(q.get("query_string")), f"queries[{i}] 缺少 query_string")
        c.req(q.get("source") in SOURCES, f"queries[{i}] source 非法：{q.get('source')!r}")
        c.req(isinstance(q.get("executed"), bool), f"queries[{i}] executed 必须是布尔值")
        c.req(q.get("hits") is None or isinstance(q.get("hits"), int),
              f"queries[{i}] hits 必须是整数或 null")
        c.req(isinstance(q.get("iteration"), int) and q.get("iteration") >= 1,
              f"queries[{i}] iteration 必须是 ≥1 的整数")
        if q.get("executed") is False:
            c.req(_nonempty(q.get("executed_note")),
                  f"queries[{i}] 未执行但没有 executed_note 说明原因")
        for k in q:
            c.req(not str(k).startswith("_"),
                  f"queries[{i}] 泄露内部字段：{k}")
    c.req(len(qids) == len(set(qids)), "query id 不唯一")

    # ---------------- records
    rids = []
    for i, r in enumerate(records):
        c.req(isinstance(r, dict), f"records[{i}] 不是对象")
        if not isinstance(r, dict):
            continue
        rid = r.get("record_id")
        c.req(_nonempty(rid), f"records[{i}] 缺少 record_id")
        rids.append(rid)
        c.req(_nonempty(r.get("title")) or _nonempty(r.get("doi")),
              f"records[{i}] title 与 doi 至少一个非空")
        c.req(isinstance(r.get("source_log"), list) and len(r.get("source_log") or []) >= 1,
              f"records[{i}] source_log 为空")
        for j, s in enumerate(r.get("source_log") or []):
            if isinstance(s, dict):
                c.req(s.get("source") in SOURCES,
                      f"records[{i}].source_log[{j}] source 非法：{s.get('source')!r}")
        c.req(isinstance(r.get("included"), bool), f"records[{i}] included 必须是布尔值")
        c.req(_nonempty(r.get("reason")), f"records[{i}] reason 为空")
        c.req(isinstance(r.get("rank"), int) and r.get("rank") >= 1,
              f"records[{i}] rank 必须是 ≥1 的整数")
    c.req(len(rids) == len(set(rids)), "record_id 不唯一")
    rid_set = set(rids)

    # ---------------- coverage / seed set
    seed = cov.get("seed_set") if isinstance(cov.get("seed_set"), list) else []
    ref_ids = []
    for i, s in enumerate(seed):
        c.req(isinstance(s, dict), f"seed_set[{i}] 不是对象")
        if not isinstance(s, dict):
            continue
        c.req(_nonempty(s.get("ref_id")), f"seed_set[{i}] 缺少 ref_id")
        ref_ids.append(s.get("ref_id"))
        c.req(_nonempty(s.get("title")) or _nonempty(s.get("doi")),
              f"seed_set[{i}] title 与 doi 至少一个非空")
        c.req(s.get("status") in ("active", "retracted", "withdrawn", "unavailable")
              or _nonempty(s.get("status")), f"seed_set[{i}] status 非法：{s.get('status')!r}")
    c.req(len(ref_ids) == len(set(ref_ids)), "ref_id 不唯一")
    ref_set = set(ref_ids)

    if status in ("success", "partial"):
        c.req(len(seed) > 0, "status 为 success/partial 但参考集为空")
        c.req(_nonempty(cov.get("seed_set_version")), "缺少参考集版本哈希 seed_set_version")
        c.req(cov.get("seed_set_frozen") is True, "参考集未标记冻结 seed_set_frozen=true")

    # ---------------- matrix / recall
    matrix = cov.get("matrix") if isinstance(cov.get("matrix"), dict) else {}
    cells = matrix.get("cells") if isinstance(matrix.get("cells"), list) else []
    c.req(len(cells) == len(queries), f"矩阵行数 {len(cells)} 与检索式数 {len(queries)} 不一致")
    c.req(matrix.get("query_count") == len(queries), "matrix.query_count 与检索式数不一致")
    seen_cells = set()
    for i, cell in enumerate(cells):
        c.req(isinstance(cell, dict), f"matrix.cells[{i}] 不是对象")
        if not isinstance(cell, dict):
            continue
        key = (cell.get("query_id"), cell.get("source"))
        c.req(key not in seen_cells, f"矩阵单元重复：{key}")
        seen_cells.add(key)
        c.req(cell.get("source") in SOURCES, f"matrix.cells[{i}] source 非法")
        c.req(isinstance(cell.get("executed"), bool), f"matrix.cells[{i}] executed 非布尔")
        c.req(cell.get("reported_hits") is None or isinstance(cell.get("reported_hits"), int),
              f"matrix.cells[{i}] reported_hits 非整数")
        c.req(isinstance(cell.get("bound_records"), int) and cell.get("bound_records") >= 0,
              f"matrix.cells[{i}] bound_records 非法")
        c.req(cell.get("binding") in ("query_id", "reported_only", "unresolved"),
              f"matrix.cells[{i}] binding 非法：{cell.get('binding')!r}")

    rec = cov.get("recall_estimate") if isinstance(cov.get("recall_estimate"), dict) else {}
    searched = any(q.get("executed") for q in queries)
    n, d = rec.get("numerator"), rec.get("denominator")
    c.req(isinstance(n, int) and n >= 0, "recall.numerator 必须是 ≥0 的整数")
    c.req(isinstance(d, int) and d >= 0, "recall.denominator 必须是 ≥0 的整数")
    if isinstance(n, int) and isinstance(d, int):
        c.req(n <= d, f"recall 分子 {n} 大于分母 {d}")
        if d > 0:
            expect = round(n / d, 4)
            c.req((not searched and rec.get("value") is None)
                  or (rec.get("value") is not None
                      and abs(rec.get("value") - expect) <= 1e-6),
                  f"recall.value 与 {n}/{d} 不一致：{rec.get('value')}")
        else:
            c.req(rec.get("value") is None, "分母为 0 时 recall.value 必须为 null")
    strict = rec.get("strict") if isinstance(rec.get("strict"), dict) else {}
    sn, sd = strict.get("numerator"), strict.get("denominator")
    if isinstance(sn, int) and isinstance(sd, int):
        c.req(sn <= sd, "strict 分子大于分母")
        c.req(isinstance(rec.get("numerator"), int) and rec["numerator"] <= sn,
              "可匹配口径分子不应大于严格口径分子")
        c.req(isinstance(rec.get("denominator"), int) and rec["denominator"] <= sd,
              "可匹配口径分母不应大于严格口径分母")
    w = rec.get("wilson_95ci")
    if w is not None:
        c.req(isinstance(w, list) and len(w) == 2 and 0 <= w[0] <= w[1] <= 1,
              f"wilson_95ci 非法：{w!r}")
    by_src = rec.get("by_source") if isinstance(rec.get("by_source"), dict) else {}
    for s in ("crossref", "europepmc", "publisher"):
        c.req(s in by_src, f"recall.by_source 缺少来源：{s}")
        c.req(isinstance(by_src.get(s, {}).get("available"), bool),
              f"recall.by_source.{s}.available 必须是布尔值")
    by_iter = rec.get("by_iteration") if isinstance(rec.get("by_iteration"), list) else []
    c.req(len(by_iter) == len({q.get("iteration") for q in queries if isinstance(q, dict)}),
          "recall.by_iteration 轮次数与检索式轮次不一致")

    # ---------------- omissions
    omissions = cov.get("omissions") if isinstance(cov.get("omissions"), list) else []
    oids = [o.get("ref_id") for o in omissions if isinstance(o, dict)]
    c.req(len(oids) == len(set(oids)), "omissions.ref_id 不唯一")
    c.req(set(oids) == ref_set, "omissions 与 seed_set 的 ref_id 集合不一致")
    for i, o in enumerate(omissions):
        c.req(o.get("status") in OMISSION_STATUS, f"omissions[{i}] status 非法")
        c.req(o.get("match_status") in MATCH_STATUS, f"omissions[{i}] match_status 非法")
        if o.get("status") == "hit":
            c.req(o.get("match_status") in ("doi_exact", "title_author_year", "fuzzy_title",
                                            "version_match"),
                  f"omissions[{i}] hit 但 match_status 不是命中类")
            c.req(o.get("matched_record_id") in rid_set,
                  f"omissions[{i}] 命中的 record_id 不在 records 中")
        if o.get("status") == "miss":
            c.req(o.get("miss_type") in GAP_TYPES, f"omissions[{i}] miss_type 非法")
            c.req(_nonempty(o.get("miss_cause")), f"omissions[{i}] miss_cause 为空")

    # ---------------- gaps
    gaps = cov.get("gaps") if isinstance(cov.get("gaps"), list) else []
    gids = []
    for i, g in enumerate(gaps):
        c.req(isinstance(g, dict), f"gaps[{i}] 不是对象")
        if not isinstance(g, dict):
            continue
        gid = g.get("gap_id")
        c.req(_nonempty(gid), f"gaps[{i}] 缺少 gap_id")
        gids.append(gid)
        c.req(g.get("type") in GAP_TYPES, f"gaps[{i}] type 非法：{g.get('type')!r}")
        c.req(_nonempty(g.get("cause")), f"gaps[{i}] cause 为空")
        c.req(_nonempty(g.get("detail")), f"gaps[{i}] detail 为空")
        c.req(_nonempty(g.get("actionable")), f"gaps[{i}] actionable 为空")
        c.req(_nonempty(g.get("planned_query")),
              f"gaps[{i}] 缺少 planned_query（每条 gap 必须自动生成一条改写式）")
        rw = g.get("rewrite")
        c.req(isinstance(rw, dict), f"gaps[{i}] rewrite 必须是对象")
        if isinstance(rw, dict):
            c.req(_nonempty(rw.get("strategy")), f"gaps[{i}].rewrite 缺 strategy")
            c.req(_nonempty(rw.get("planned_query")),
                  f"gaps[{i}].rewrite 缺 planned_query")
            c.req(rw.get("planned_query") == g.get("planned_query"),
                  f"gaps[{i}] 的 planned_query 与 rewrite.planned_query 不一致")
            c.req(rw.get("executed") is False,
                  f"gaps[{i}].rewrite.executed 必须为 False（只生成，不假装执行）")
            c.req(_nonempty(rw.get("executed_note")),
                  f"gaps[{i}].rewrite 缺 executed_note")
        c.req(g.get("count") is None or (isinstance(g.get("count"), int) and g.get("count") >= 0),
              f"gaps[{i}] count 非法")
        ev = g.get("evidence")
        c.req(isinstance(ev, list) and len(ev) >= 1, f"gaps[{i}] 缺少 evidence")
        for j, e in enumerate(ev or []):
            c.req(isinstance(e, dict) and _nonempty(e.get("anchor")),
                  f"gaps[{i}].evidence[{j}] 缺 anchor")
            c.req(isinstance(e, dict) and e.get("type") in ("quote", "derived"),
                  f"gaps[{i}].evidence[{j}] type 必须是 quote/derived")
            if isinstance(e, dict) and e.get("type") == "quote":
                c.req(_nonempty(e.get("quote")),
                      f"gaps[{i}].evidence[{j}] quote 证据缺原文")
            if isinstance(e, dict) and e.get("type") == "derived":
                c.req(_nonempty(e.get("evidence_note") or e.get("note")),
                      f"gaps[{i}].evidence[{j}] 派生证据缺 evidence_note")
                c.req("quote" not in e,
                      f"gaps[{i}].evidence[{j}] 派生证据不应带 quote 键")
        c.req(any(isinstance(e, dict) and e.get("type") == "quote" and _nonempty(e.get("quote"))
                  for e in (ev or [])),
              f"gaps[{i}] 至少需要一条 type=quote 原文证据")
        for rid in g.get("refs") or []:
            c.req(rid in ref_set, f"gaps[{i}] 引用了不存在的 ref_id：{rid}")
        if g.get("refs") and isinstance(g.get("count"), int):
            c.req(g["count"] == len(g["refs"]),
                  f"gaps[{i}] count={g['count']} 与 refs 数 {len(g['refs'])} 不一致")
    c.req(len(gids) == len(set(gids)), "gap_id 不唯一")

    # ---------------- citation graph
    nodes = graph.get("nodes") if isinstance(graph.get("nodes"), list) else []
    edges = graph.get("edges") if isinstance(graph.get("edges"), list) else []
    nids = [x.get("id") for x in nodes if isinstance(x, dict)]
    c.req(len(nids) == len(set(nids)), "citation_graph 节点 id 不唯一")
    for i, e in enumerate(edges):
        c.req(isinstance(e, dict), f"edges[{i}] 不是对象")
        if isinstance(e, dict):
            c.req(e.get("source") in set(nids), f"edges[{i}] source 不在节点集中")
            c.req(e.get("target") in set(nids), f"edges[{i}] target 不在节点集中")
            c.req(e.get("source") != e.get("target"), f"edges[{i}] 自环")
    stats = graph.get("stats") if isinstance(graph.get("stats"), dict) else {}
    c.req(stats.get("node_count") == len(nodes), "graph.stats.node_count 与节点数不一致")
    c.req(stats.get("edge_count") == len(edges), "graph.stats.edge_count 与边数不一致")
    for x in graph.get("isolated") or []:
        c.req(isinstance(x, dict) and x.get("id") in set(nids), "isolated 节点不在节点集中")
    for i, b in enumerate(graph.get("bridges") or []):
        c.req(isinstance(b, dict) and b.get("source") in set(nids) and b.get("target") in set(nids),
              f"bridges[{i}] 端点不在节点集中")
    if isinstance(stats.get("component_count"), int):
        comps = graph.get("components") or []
        c.req(len(comps) == stats["component_count"], "components 数与 stats.component_count 不一致")
        c.req(sum(x.get("size") or 0 for x in comps) == len(nodes),
              "components 规模之和与节点数不一致")

    # ---------------- iterations
    last = None
    last_cov = -1
    for i, it in enumerate(iters):
        c.req(isinstance(it, dict), f"iterations[{i}] 不是对象")
        if not isinstance(it, dict):
            continue
        k = it.get("iteration")
        c.req(isinstance(k, int) and k >= 1, f"iterations[{i}] iteration 非法")
        c.req(last is None or k == last + 1, f"iterations 轮次不连续：{last} → {k}")
        last = k
        c.req(isinstance(it.get("marginal_gain"), int) and it.get("marginal_gain") >= 0,
              f"iterations[{i}] marginal_gain 非法")
        cov_after = it.get("coverage_after")
        c.req(cov_after is None or (isinstance(cov_after, (int, float)) and 0 <= cov_after <= 1),
              f"iterations[{i}] coverage_after 非法")
        if isinstance(cov_after, (int, float)):
            c.req(cov_after >= last_cov, f"iterations[{i}] 覆盖率下降")
            last_cov = cov_after
        c.req(_nonempty(it.get("trigger")), f"iterations[{i}] trigger 为空")
        c.req(_nonempty(it.get("decision_reason")), f"iterations[{i}] decision_reason 为空")

    # ---------------- quality
    qrecs = quality.get("records") if isinstance(quality.get("records"), list) else []
    c.req(len(qrecs) == len(records), "quality.records 数与 records 数不一致")
    qids2 = [q.get("record_id") for q in qrecs if isinstance(q, dict)]
    c.req(len(qids2) == len(set(qids2)), "quality.record_id 重复")
    c.req(set(qids2) <= rid_set, "quality 中出现未知 record_id")
    for i, q in enumerate(qrecs):
        if not isinstance(q, dict):
            continue
        c.req(q.get("verification") in VERIFY, f"quality[{i}] verification 非法")
        comp = q.get("completeness")
        c.req(isinstance(comp, (int, float)) and 0 <= comp <= 1, f"quality[{i}] completeness 非法")
        c.req(_nonempty(q.get("basis")), f"quality[{i}] basis 为空")

    # ---------------- supplement plan / provenance
    def plan_check(plans, label):
        for i, p in enumerate(plans or []):
            c.req(isinstance(p, dict), f"{label}[{i}] 不是对象")
            if not isinstance(p, dict):
                continue
            c.req(p.get("ref_id") in ref_set, f"{label}[{i}] ref_id 不在参考集")
            c.req(_nonempty(p.get("planned_query")), f"{label}[{i}] 缺 planned_query")
            c.req(_nonempty(p.get("source")), f"{label}[{i}] 缺 source")
            c.req(_nonempty(p.get("purpose")), f"{label}[{i}] 缺 purpose")
            c.req(_nonempty(p.get("note")), f"{label}[{i}] 缺 note")
            c.req(isinstance(p.get("executed"), bool), f"{label}[{i}] executed 非布尔")
            c.req(_nonempty(p.get("executed_note")), f"{label}[{i}] 缺 executed_note")
            c.req(_nonempty(p.get("related_gap")) or p.get("related_gap") is None,
                  f"{label}[{i}] related_gap 非法")

    plan_check(result.get("supplement_plan"), "supplement_plan")
    plan_check((result.get("result") or {}).get("supplement_plan"), "result.supplement_plan")

    absolute = re.compile(r"^(?:[A-Za-z]:[\\/]|/|\\\\)")
    for label, prov in (("provenance", result.get("provenance")),
                        ("result.provenance", (result.get("result") or {}).get("provenance"))):
        c.req(isinstance(prov, dict), f"{label} 不是对象")
        if not isinstance(prov, dict):
            continue
        root = prov.get("input_root")
        c.req(_nonempty(root), f"{label}.input_root 为空")
        if isinstance(root, str):
            c.req(not absolute.match(root), f"{label}.input_root 不能是绝对路径：{root!r}")
        c.req(isinstance(prov.get("inputs"), list), f"{label}.inputs 必须是数组")

    # ---------------- uncertainties / checks / evidence
    for i, u in enumerate(result.get("uncertainties") or []):
        c.req(isinstance(u, dict) and _nonempty(u.get("item")) and _nonempty(u.get("why"))
              and _nonempty(u.get("next")), f"uncertainties[{i}] 缺 item/why/next")
    if status in ("partial", "cannot_determine"):
        c.req(len(result.get("uncertainties") or []) > 0, "status 为 partial/cannot_determine 但 uncertainties 为空")

    checks = result.get("checks") if isinstance(result.get("checks"), dict) else {}
    c.req(len(checks) >= 5, "checks 项过少")
    for k, v in checks.items():
        if isinstance(v, bool):
            if k == "script_completed" and status == "refused":
                continue
            c.req(v, f"checks.{k} 为 False")
    for i, e in enumerate(result.get("evidence") or []):
        c.req(isinstance(e, dict) and _nonempty(e.get("claim")) and _nonempty(e.get("location"))
              and _nonempty(e.get("quote")), f"evidence[{i}] 缺 claim/location/quote")
        c.req(isinstance(e, dict) and e.get("type") in (None, "quote"),
              f"evidence[{i}] 顶层证据只接受 quote 类型")

    if corpus is not None:
        quote_refs = []
        for i, e in enumerate(result.get("evidence") or []):
            if isinstance(e, dict) and _nonempty(e.get("quote")):
                quote_refs.append((f"evidence[{i}]", e.get("quote")))
        for i, g in enumerate(gaps):
            for j, e in enumerate(g.get("evidence") or []):
                if isinstance(e, dict) and _nonempty(e.get("quote")):
                    quote_refs.append((f"gaps[{i}].evidence[{j}]", e.get("quote")))
        for label, quote in quote_refs:
            c.req(_norm_ws(quote) in corpus,
                  f"{label}.quote 不在输入原文中：{quote!r}")

    # ---------------- 状态自洽
    causes = {g.get("cause") for g in gaps if isinstance(g, dict)}
    if status == "success":
        c.req("unexplained" not in causes, "status=success 但存在 unexplained 遗漏")
        c.req("source_not_queried" not in causes, "status=success 但存在来源未检索")
        c.req(all(q.get("executed") for q in queries if isinstance(q, dict)),
              "status=success 但存在未执行检索式")
        c.req((cov.get("summary") or {}).get("needs_review", 0) == 0,
              "status=success 但存在待人工裁决匹配")
    if status == "cannot_determine":
        c.req(len(seed) == 0 or (isinstance(d, int) and d == 0) or not searched,
              "status=cannot_determine 但已有检索执行且存在非空分母")

    # ---------------- 文件
    if out_dir:
        for fn in REQUIRED_FILES:
            p = os.path.join(out_dir, fn)
            c.req(os.path.exists(p) and os.path.getsize(p) > 0, f"缺少产物文件：{fn}")
        for fn in ("records.csv", "omissions.csv"):
            p = os.path.join(out_dir, fn)
            if os.path.exists(p):
                try:
                    with open(p, "r", encoding="utf-8-sig", newline="") as f:
                        rows = list(csv.reader(f))
                    c.req(len(rows) >= 1 and len(rows[0]) >= 2, f"{fn} 表头异常")
                except Exception as e:
                    c.errors.append(f"{fn} 无法读取：{e}")

    if result.get("EXAMPLE") is True:
        c.req(_nonempty(result.get("example_note")), "EXAMPLE=true 但缺少 example_note")
        c.warn(_nonempty(result.get("case_id")) and "EXAMPLE" in str(result.get("case_id")),
               "示例的 case_id 未包含 EXAMPLE 标记")

    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--dir", default=None)
    ap.add_argument("--input", default=None,
                    help="输入目录；提供后核验 evidence.quote 是否为输入原文")
    args = ap.parse_args()
    if not os.path.exists(args.result):
        print(f"FAIL 结果文件不存在：{args.result}")
        return 1
    try:
        with open(args.result, "r", encoding="utf-8") as f:
            result = json.load(f)
    except Exception as e:
        print(f"FAIL 结果 JSON 解析失败：{e}")
        return 1
    out_dir = args.dir
    if out_dir is None:
        cand = os.path.dirname(os.path.abspath(args.result))
        if os.path.exists(os.path.join(cand, "coverage-report.md")):
            out_dir = cand
    corpus = load_corpus(args.input) if args.input else None
    c = check(result, out_dir, corpus)
    for w in c.warns:
        print(f"WARN {w}")
    if c.errors:
        for e in c.errors:
            print(f"FAIL {e}")
        print(f"自检失败：{len(c.errors)} 项错误，{len(c.warns)} 项告警")
        return 1
    print(f"自检通过：status={result.get('status')}，"
          f"refs={len(result.get('coverage', {}).get('seed_set') or [])}，"
          f"records={len(result.get('records') or [])}，"
          f"gaps={len(result.get('coverage', {}).get('gaps') or [])}，"
          f"{len(c.warns)} 项告警")
    return 0


if __name__ == "__main__":
    sys.exit(main())
