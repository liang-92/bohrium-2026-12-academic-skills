"""Shared helpers for lit-knowledge-graph.

Pure standard library. Every check is deterministic so the same input
always produces the same verdict.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import unicodedata

QUOTE_LIMIT = 80
DECISIONS = ("merge", "keep_separate")
STATUSES = ("success", "partial", "cannot_determine", "refused")

NODE_REQUIRED = ("id", "type", "label", "source_id", "paragraph_id", "quote")
EDGE_REQUIRED = ("id", "type", "source", "target", "source_id", "paragraph_id", "quote", "direction")

# Closed vocabulary: must stay in sync with references/entity-relation-schema.md.
ENTITY_TYPES = ("Problem", "Method", "Material", "Dataset", "Experiment", "Finding",
                "Claim", "Limitation", "Metric", "Model", "Task", "Lab")
RELATION_TYPES = ("uses", "evaluates", "measures", "reports_value_of", "reports",
                  "supports", "contradicts", "derived_from", "limits", "inhibits")


def setup_stdout():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def dump_json(obj, path, indent=2):
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(obj, handle, ensure_ascii=False, indent=indent)
        handle.write("\n")
    os.replace(tmp, path)


_WS = re.compile(r"[\s\u3000\xa0]+")


def norm_space(text):
    if not isinstance(text, str):
        return ""
    text = text.replace("\u3000", " ").replace("\xa0", " ")
    return _WS.sub(" ", text).strip()


def norm_key(text):
    """Normalisation used only for matching, never for display."""
    return unicodedata.normalize("NFKC", norm_space(text)).casefold()


def clean_text(text):
    if not isinstance(text, str):
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\u3000\xa0]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def short_quote(text, limit=QUOTE_LIMIT):
    """Cut a verbatim quote to <= limit characters, preferring a clause boundary.

    The result is always a contiguous substring of the cleaned text, so the
    self-check can verify it against the paragraph.
    """
    cleaned = clean_text(text)
    if len(cleaned) <= limit:
        return cleaned, False
    window = cleaned[:limit]
    cut = limit
    for sep in ("。", "；", "，", ". ", "; ", ", "):
        pos = window.rfind(sep)
        if pos >= max(20, limit // 2):
            cut = pos + len(sep)
            break
    return cleaned[:cut].strip(), True


def stable_id(prefix, *parts):
    raw = "\x1f".join(str(p) for p in parts)
    digest = hashlib.md5(raw.encode("utf-8")).hexdigest()[:8]
    return "%s-%s" % (prefix, digest)


def is_under_examples(path):
    parts = [p.lower() for p in re.split(r"[\\/]+", os.path.abspath(path))]
    return "examples" in parts or "example" in parts


def build_lookup(index):
    """(source_id, paragraph_id) -> list of paragraph texts (duplicates kept)."""
    lookup = {}
    for para in index.get("paragraphs", []):
        source = str(para.get("source_id", ""))
        pid = str(para.get("paragraph_id", ""))
        lookup.setdefault((source, pid), []).append(clean_text(para.get("text", "")))
    return lookup


def _quote_ok(record, lookup, errors, prefix):
    quote = record.get("quote")
    if not isinstance(quote, str) or not quote.strip():
        errors.append("%s: quote missing or empty" % prefix)
        return False
    if len(quote) > QUOTE_LIMIT:
        errors.append("%s: quote is %d chars (>%d)" % (prefix, len(quote), QUOTE_LIMIT))
        return False
    if lookup is None:
        return True
    source = str(record.get("source_id", ""))
    pid = str(record.get("paragraph_id", ""))
    texts = lookup.get((source, pid))
    if texts is None:
        errors.append("%s: paragraph_id %r not found for source %r" % (prefix, pid, source))
        return False
    q = norm_space(quote)
    if not any(q and q in norm_space(t) for t in texts):
        errors.append("%s: quote is not a substring of paragraph %r" % (prefix, pid))
        return False
    return True


def validate_result(result, index=None, require_example=None, path=None):
    """Deterministic contract check. Returns checks/errors/warnings."""
    checks = {}
    errors = []
    warnings = []

    def mark(name, ok, detail=""):
        checks[name] = {"pass": bool(ok), "detail": detail}
        return ok

    if not isinstance(result, dict):
        return {
            "ok": False,
            "checks": {"result_is_object": {"pass": False, "detail": "top level is not an object"}},
            "errors": ["result.json top level must be an object"],
            "warnings": [],
            "stats": {},
        }

    top = ("case_id", "status", "status_reason", "graph", "queries", "merges",
           "coverage", "uncertainties", "checks")
    missing = [f for f in top if f not in result]
    mark("top_fields", not missing, "missing: %s" % (", ".join(missing) if missing else "none"))
    if missing:
        errors.append("missing top-level fields: %s" % ", ".join(missing))

    status = result.get("status")
    ok_status = status in STATUSES
    mark("status_enum", ok_status, "status=%r" % status)
    if not ok_status:
        errors.append("status must be one of %s" % (", ".join(STATUSES)))

    if require_example is None:
        require_example = is_under_examples(path) if path else False
    flag = result.get("EXAMPLE")
    if require_example:
        ok_flag = flag is True
        mark("example_flag", ok_flag, "EXAMPLE=%r (required for examples/)" % flag)
        if not ok_flag:
            errors.append('example output must carry "EXAMPLE": true')
    else:
        ok_flag = flag is not True
        mark("example_flag", ok_flag, "EXAMPLE=%r (must not be true for a formal run)" % flag)
        if not ok_flag:
            errors.append('formal output must not carry "EXAMPLE": true')

    graph = result.get("graph") or {}
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    edges = graph.get("edges") if isinstance(graph, dict) else None
    ok_shape = isinstance(nodes, list) and isinstance(edges, list)
    mark("graph_shape", ok_shape, "nodes=%s edges=%s" % (
        len(nodes) if isinstance(nodes, list) else "n/a",
        len(edges) if isinstance(edges, list) else "n/a"))
    if status == "success" and isinstance(nodes, list) and not nodes:
        errors.append("status is success but graph has no nodes")
    if status == "success" and isinstance(edges, list) and not edges:
        errors.append("status is success but graph has no edges; use partial if only nodes exist")
    if not ok_shape:
        errors.append("graph.nodes and graph.edges must be lists")
        nodes, edges = [], []

    lookup = build_lookup(index) if index else None
    node_ids = []
    for i, node in enumerate(nodes):
        prefix = "node[%d]" % i
        if not isinstance(node, dict):
            errors.append("%s: not an object" % prefix)
            continue
        miss = [f for f in NODE_REQUIRED if not node.get(f)]
        if miss:
            errors.append("%s: missing %s" % (prefix, ",".join(miss)))
        if node.get("type") and node["type"] not in ENTITY_TYPES:
            errors.append("%s: entity type %r not in schema (allowed: %s)" % (
                prefix, node["type"], ", ".join(ENTITY_TYPES)))
        node_ids.append(node.get("id"))
        _quote_ok(node, lookup, errors, prefix)

    ok_unique = len(node_ids) == len(set(node_ids))
    mark("node_ids_unique", ok_unique, "%d ids / %d unique" % (len(node_ids), len(set(node_ids))))
    if not ok_unique:
        errors.append("duplicate node ids")

    edge_ids = []
    for i, edge in enumerate(edges):
        prefix = "edge[%d]" % i
        if not isinstance(edge, dict):
            errors.append("%s: not an object" % prefix)
            continue
        miss = [f for f in EDGE_REQUIRED if not edge.get(f)]
        if miss:
            errors.append("%s: missing %s" % (prefix, ",".join(miss)))
        if edge.get("type") and edge["type"] not in RELATION_TYPES:
            errors.append("%s: relation type %r not in schema (allowed: %s)" % (
                prefix, edge["type"], ", ".join(RELATION_TYPES)))
        edge_ids.append(edge.get("id"))
        if edge.get("source") not in node_ids or edge.get("target") not in node_ids:
            errors.append("%s: endpoint not in nodes (%r -> %r)" % (prefix, edge.get("source"), edge.get("target")))
        if edge.get("source") == edge.get("target"):
            warnings.append("%s: self-loop" % prefix)
        _quote_ok(edge, lookup, errors, prefix)

    ok_edge_unique = len(edge_ids) == len(set(edge_ids))
    mark("edge_ids_unique", ok_edge_unique, "%d ids / %d unique" % (len(edge_ids), len(set(edge_ids))))
    if not ok_edge_unique:
        errors.append("duplicate edge ids")

    ok_evidence = not any("quote" in e or "paragraph_id" in e for e in errors)
    mark("evidence_bound", ok_evidence,
         "verified against paragraph index" if lookup is not None else "index not supplied: structural only")
    if not ok_evidence:
        errors.append("evidence check failed: see quote/paragraph_id errors above")

    queries = result.get("queries")
    ok_q_shape = isinstance(queries, list) and len(queries) >= 3
    mark("queries_count", ok_q_shape, "%s queries (need >=3)" % (len(queries) if isinstance(queries, list) else "n/a"))
    if not ok_q_shape:
        errors.append("queries must be a list with at least 3 executed queries")
        queries = queries if isinstance(queries, list) else []

    for i, query in enumerate(queries):
        prefix = "query[%d]" % i
        if not isinstance(query, dict):
            errors.append("%s: not an object" % prefix)
            continue
        if query.get("executed") is not True:
            errors.append("%s: executed must be true" % prefix)
        text = query.get("query")
        if not isinstance(text, str) or not text.strip():
            errors.append("%s: query text missing" % prefix)
        hits = query.get("hits")
        if not isinstance(hits, list):
            errors.append("%s: hits must be a list" % prefix)
            hits = []
        for hit in hits:
            hid = hit.get("id") if isinstance(hit, dict) else hit
            if hid not in node_ids and hid not in edge_ids:
                errors.append("%s: hit id %r not in graph" % (prefix, hid))
        if not query.get("answer"):
            errors.append("%s: answer missing" % prefix)
        if hits and not query.get("evidence"):
            errors.append("%s: evidence missing while hits are non-empty" % prefix)

    merges = result.get("merges")
    ok_m_shape = isinstance(merges, list)
    mark("merges_shape", ok_m_shape, "%s entries" % (len(merges) if ok_m_shape else "n/a"))
    if not ok_m_shape:
        errors.append("merges must be a list")
        merges = []
    for i, merge in enumerate(merges):
        prefix = "merge[%d]" % i
        if not isinstance(merge, dict):
            errors.append("%s: not an object" % prefix)
            continue
        if merge.get("decision") not in DECISIONS:
            errors.append("%s: decision must be merge|keep_separate" % prefix)
        if not str(merge.get("basis") or "").strip():
            errors.append("%s: basis missing" % prefix)
        if not str(merge.get("conflict") or "").strip():
            errors.append("%s: conflict is not classified" % prefix)
        for key in ("a", "b"):
            if not merge.get(key):
                errors.append("%s: %s missing" % (prefix, key))

    conflicting = [e for e in edges if isinstance(e, dict) and e.get("conflict") is True]
    groups = {}
    for edge in conflicting:
        group = str(edge.get("conflict_group") or "")
        if not group:
            errors.append("edge %r: conflict true but no conflict_group" % edge.get("id"))
        groups.setdefault(group, []).append(edge.get("id"))
    singleton = [g for g, ids in groups.items() if g and len(ids) < 2]
    for group in singleton:
        errors.append("conflict_group %r has fewer than 2 edges" % group)
    mark("conflict_groups", not any("conflict" in e for e in errors),
         "%d conflict edges in %d groups" % (len(conflicting), len(groups)))

    coverage = result.get("coverage") or {}
    counted_nodes = {}
    for node in nodes:
        if isinstance(node, dict):
            counted_nodes[node.get("type")] = counted_nodes.get(node.get("type"), 0) + 1
    counted_edges = {}
    for edge in edges:
        if isinstance(edge, dict):
            counted_edges[edge.get("type")] = counted_edges.get(edge.get("type"), 0) + 1
    declared_n = (coverage.get("entity_types") if isinstance(coverage, dict) else None) or {}
    declared_e = (coverage.get("relation_types") if isinstance(coverage, dict) else None) or {}
    ok_cov = declared_n == counted_nodes and declared_e == counted_edges
    mark("coverage_consistent", ok_cov, "entity %s vs %s; relation %s vs %s" % (
        declared_n, counted_nodes, declared_e, counted_edges))
    if not ok_cov:
        errors.append("coverage counts do not match graph; recompute them")

    declared_totals = coverage.get("totals") if isinstance(coverage, dict) else None
    ok_totals = (isinstance(declared_totals, dict)
                 and declared_totals.get("nodes") == len(nodes)
                 and declared_totals.get("edges") == len(edges))
    mark("coverage_totals", ok_totals, "declared %s vs nodes=%d edges=%d" % (
        declared_totals, len(nodes), len(edges)))
    if not ok_totals:
        errors.append("coverage.totals does not match graph; recompute them")

    declared_p = coverage.get("paragraphs") if isinstance(coverage, dict) else None
    if not isinstance(declared_p, dict):
        mark("coverage_paragraphs", False, "coverage.paragraphs missing")
        errors.append("coverage.paragraphs is required (total/covered/uncovered)")
    elif index:
        paras = index.get("paragraphs", [])
        anchored = {(n.get("source_id"), str(n.get("paragraph_id"))) for n in nodes if isinstance(n, dict)}
        anchored |= {(e.get("source_id"), str(e.get("paragraph_id"))) for e in edges if isinstance(e, dict)}
        total = len(paras)
        covered = len({(p.get("source_id"), str(p.get("paragraph_id"))) for p in paras
                       if (p.get("source_id"), str(p.get("paragraph_id"))) in anchored})
        ok_p = (declared_p.get("total") == total and declared_p.get("covered") == covered
                and declared_p.get("uncovered") == max(0, total - covered))
        listed = declared_p.get("uncovered_paragraphs")
        if ok_p and isinstance(listed, list):
            listed_keys = {(str(x.get("source_id")), str(x.get("paragraph_id")))
                           for x in listed if isinstance(x, dict)}
            real_keys = {(str(p.get("source_id")), str(p.get("paragraph_id"))) for p in paras
                         if (p.get("source_id"), str(p.get("paragraph_id"))) not in anchored}
            if listed_keys != real_keys:
                ok_p = False
                errors.append("coverage.paragraphs.uncovered_paragraphs does not list the real gaps")
        mark("coverage_paragraphs", ok_p,
             "declared %s vs total %d covered %d" % (declared_p, total, covered))
        if not ok_p:
            errors.append("coverage.paragraphs does not match index/graph")

    sources = set()
    if index:
        sources.update(str(s.get("source_id")) for s in index.get("sources", []) if s.get("source_id"))
    for record in list(nodes) + list(edges):
        if isinstance(record, dict) and record.get("source_id"):
            if sources and str(record["source_id"]) not in sources:
                warnings.append("%r: source_id not in index sources %s" % (
                    record.get("id"), sorted(sources)))

    uncertainties = result.get("uncertainties")
    ok_unc = isinstance(uncertainties, list)
    mark("uncertainties_list", ok_unc, "%s entries" % (len(uncertainties) if ok_unc else "n/a"))
    if not ok_unc:
        errors.append("uncertainties must be a list")

    declared_checks = result.get("checks")
    ok_checks = isinstance(declared_checks, dict)
    mark("checks_object", ok_checks, "keys=%s" % (sorted(declared_checks) if ok_checks else "n/a"))
    if not ok_checks:
        errors.append("checks must be an object")

    linked = set()
    for edge in edges:
        if isinstance(edge, dict):
            linked.add(edge.get("source"))
            linked.add(edge.get("target"))
    orphans = [nid for nid in node_ids if nid and nid not in linked]
    if orphans:
        warnings.append("%d node(s) not used by any edge: %s" % (len(orphans), orphans[:8]))
    mark("graph_linked", not orphans,
         "orphan nodes: %d" % len(orphans))

    stats = {
        "nodes": len(nodes),
        "edges": len(edges),
        "node_types": len(counted_nodes),
        "edge_types": len(counted_edges),
        "queries": len(queries),
        "merges": len(merges),
        "conflict_edges": len(conflicting),
        "orphan_nodes": len(orphans),
        "edges_per_node": round(len(edges) / len(nodes), 2) if nodes else 0.0,
    }
    return {
        "ok": not errors,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
        "stats": stats,
    }
