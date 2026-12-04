#!/usr/bin/env python3
"""Quantify graph coverage without inventing a gold answer.

The audit reports what the result actually covers: active entity/relation types,
paragraph coverage, quote binding, source balance, query execution and merge
ledger completeness.  It never labels a graph "complete" just because it has
many nodes.

Usage
  python scripts/coverage_audit.py --result examples/example_result.json
  python scripts/coverage_audit.py --result examples/example_result.json \
    --index examples/example-case/paragraph-index.json --out examples/coverage-audit.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

ENTITY_TYPES = ("Problem", "Method", "Material", "Dataset", "Experiment",
                "Finding", "Claim", "Limitation", "Metric", "Model", "Task", "Lab")
RELATION_TYPES = ("uses", "evaluates", "measures", "reports_value_of", "reports",
                  "supports", "contradicts", "derived_from", "limits", "inhibits")


def count_by(items, key):
    counts = {}
    for item in items:
        if isinstance(item, dict):
            value = str(item.get(key) or "")
            if value:
                counts[value] = counts.get(value, 0) + 1
    return counts


def graph_objects(result):
    graph = result.get("graph") if isinstance(result.get("graph"), dict) else {}
    nodes = [n for n in graph.get("nodes", []) if isinstance(n, dict)]
    edges = [e for e in graph.get("edges", []) if isinstance(e, dict)]
    return nodes, edges


def index_coverage(index, nodes, edges):
    paragraphs = [p for p in (index or {}).get("paragraphs", []) if isinstance(p, dict)]
    if not paragraphs:
        return None
    anchored = {(n.get("source_id"), str(n.get("paragraph_id")))
                for n in nodes if n.get("paragraph_id")}
    anchored |= {(e.get("source_id"), str(e.get("paragraph_id")))
                 for e in edges if e.get("paragraph_id")}
    gaps = []
    for paragraph in paragraphs:
        key = (paragraph.get("source_id"), str(paragraph.get("paragraph_id")))
        if key not in anchored:
            gaps.append({"source_id": key[0], "paragraph_id": key[1]})
    return {"total": len(paragraphs), "covered": len(paragraphs) - len(gaps),
            "uncovered": len(gaps), "uncovered_paragraphs": gaps}


def audit(result, index=None):
    nodes, edges = graph_objects(result)
    entity_counts = count_by(nodes, "type")
    relation_counts = count_by(edges, "type")
    active_entities = [t for t in ENTITY_TYPES if entity_counts.get(t, 0) > 0]
    missing_entities = [t for t in ENTITY_TYPES if entity_counts.get(t, 0) == 0]
    active_relations = [t for t in RELATION_TYPES if relation_counts.get(t, 0) > 0]
    missing_relations = [t for t in RELATION_TYPES if relation_counts.get(t, 0) == 0]

    anchored = [obj for obj in nodes + edges
                if obj.get("paragraph_id") and str(obj.get("quote") or "").strip()]
    quote_rate = len(anchored) / (len(nodes) + len(edges)) if (nodes or edges) else 1.0

    sources = sorted({str(obj.get("source_id")) for obj in nodes + edges
                      if obj.get("source_id")})
    balance = {}
    for source in sources:
        balance[source] = {
            "nodes": sum(1 for n in nodes if str(n.get("source_id")) == source),
            "edges": sum(1 for e in edges if str(e.get("source_id")) == source),
        }

    queries = [q for q in result.get("queries", []) if isinstance(q, dict)]
    executed = sum(1 for q in queries if q.get("executed") is True)
    with_hits = sum(1 for q in queries if q.get("hits"))
    merges = [m for m in result.get("merges", []) if isinstance(m, dict)]
    merge_basis = sum(1 for m in merges if str(m.get("basis") or "").strip())
    decisions = count_by(merges, "decision")
    declared = result.get("coverage") if isinstance(result.get("coverage"), dict) else {}
    paragraphs = index_coverage(index, nodes, edges) or declared.get("paragraphs")

    return {
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "EXAMPLE": result.get("EXAMPLE"),
        "graph": {"nodes": len(nodes), "edges": len(edges)},
        "entity_types": {
            "active": active_entities,
            "missing": missing_entities,
            "counts": {t: entity_counts.get(t, 0) for t in ENTITY_TYPES},
            "active_count": len(active_entities),
            "expected_count": len(ENTITY_TYPES),
        },
        "relation_types": {
            "active": active_relations,
            "missing": missing_relations,
            "counts": {t: relation_counts.get(t, 0) for t in RELATION_TYPES},
            "active_count": len(active_relations),
            "expected_count": len(RELATION_TYPES),
        },
        "paragraphs": paragraphs,
        "quote_binding": {"anchored": len(anchored), "objects": len(nodes) + len(edges),
                          "rate": round(quote_rate, 4)},
        "sources": balance,
        "queries": {"total": len(queries), "executed": executed, "with_hits": with_hits},
        "merges": {"total": len(merges), "with_basis": merge_basis,
                   "decisions": decisions},
    }


def expected_problems(result, expected):
    """Compare merge decisions with a hand-written expected ledger."""
    problems = []
    merges = [m for m in result.get("merges", []) if isinstance(m, dict)]
    if expected.get("merges_total") is not None and len(merges) != expected["merges_total"]:
        problems.append("merges.total: expected %r, got %d" % (
            expected["merges_total"], len(merges)))
    decisions = count_by(merges, "decision")
    for decision, count in (expected.get("decisions") or {}).items():
        if decisions.get(decision, 0) != count:
            problems.append("decision %s: expected %r, got %r" % (
                decision, count, decisions.get(decision, 0)))
    if expected.get("all_have_basis"):
        missing = [m.get("id") or merge_key(m) for m in merges
                   if not str(m.get("basis") or "").strip()]
        if missing:
            problems.append("merge(s) without basis: %r" % (missing,))
    actual_by_key = {merge_key(m): m for m in merges}
    for item in expected.get("merges") or []:
        key = merge_key(item)
        actual = actual_by_key.get(key)
        if not actual:
            problems.append("missing expected merge pair %r" % (key,))
        elif str(actual.get("decision")) != str(item.get("decision")):
            problems.append("pair %r: expected %r, got %r" % (
                key, item.get("decision"), actual.get("decision")))
    return problems


def merge_key(item):
    return (str(item.get("a") or ""), str(item.get("b") or ""))


def main():
    common.setup_stdout()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--result", required=True)
    parser.add_argument("--index", default="")
    parser.add_argument("--expected", default="",
                        help="optional expected merge ledger to assert decisions and basis")
    parser.add_argument("--out", default="")
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 if any object lacks a quote or paragraph coverage is incomplete")
    args = parser.parse_args()

    result = common.load_json(args.result)
    index = common.load_json(args.index) if args.index else None
    report = audit(result, index)
    print("coverage_audit: %d/%d entity types, %d/%d relation types" % (
        report["entity_types"]["active_count"], report["entity_types"]["expected_count"],
        report["relation_types"]["active_count"], report["relation_types"]["expected_count"]))
    print("  graph: %d nodes / %d edges; sources: %s" % (
        report["graph"]["nodes"], report["graph"]["edges"],
        ", ".join(report["sources"].keys()) or "none"))
    print("  paragraphs: %s" % json.dumps(report["paragraphs"], ensure_ascii=False))
    print("  quote binding: %d/%d (%.1f%%)" % (
        report["quote_binding"]["anchored"], report["quote_binding"]["objects"],
        100 * report["quote_binding"]["rate"]))
    print("  queries: %d total / %d executed / %d with hits" % (
        report["queries"]["total"], report["queries"]["executed"], report["queries"]["with_hits"]))
    print("  merges: %d total / %d with basis / decisions %s" % (
        report["merges"]["total"], report["merges"]["with_basis"],
        json.dumps(report["merges"]["decisions"], ensure_ascii=False)))
    print("  missing entity types: %s" % (", ".join(report["entity_types"]["missing"]) or "none"))
    print("  missing relation types: %s" % (", ".join(report["relation_types"]["missing"]) or "none"))

    if args.expected:
        problems = expected_problems(result, common.load_json(args.expected))
        if problems:
            for problem in problems:
                print("coverage_audit: EXPECTED FAIL: %s" % problem)
            return 1
        print("coverage_audit: expected merges OK")

    if args.out:
        common.dump_json(report, args.out)
        print("coverage_audit: wrote %s" % args.out)

    if args.strict:
        paragraphs = report.get("paragraphs") or {}
        if report["quote_binding"]["rate"] < 1.0 or paragraphs.get("uncovered"):
            print("coverage_audit: STRICT FAIL (unbound object or uncovered paragraph)")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
