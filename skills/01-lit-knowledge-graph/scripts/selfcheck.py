#!/usr/bin/env python3
"""Contract and evidence checker for the literature knowledge graph.

Usage
  python scripts/selfcheck.py --result examples/example_result.json
  python scripts/selfcheck.py --result /app/output/result.json --index /app/work/paragraph-index.json
  python scripts/selfcheck.py --selftest
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402
import build_graph  # noqa: E402

def auto_index(result_path):
    folder = os.path.dirname(os.path.abspath(result_path))
    candidates = [
        os.path.join(folder, "paragraph-index.json"),
        os.path.join(folder, "paragraph_index.json"),
        os.path.join(folder, "example-case", "paragraph-index.json"),
        os.path.join(folder, "example-case", "paragraph_index.json"),
        os.path.join(os.path.dirname(folder), "work", "paragraph-index.json"),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def print_report(report, label):
    print("== %s ==" % label)
    print("ok:", report["ok"])
    for name, item in report["checks"].items():
        print("  [%s] %s %s" % ("PASS" if item["pass"] else "FAIL", name, item["detail"]))
    for warning in report["warnings"]:
        print("  warning:", warning)
    for error in report["errors"]:
        print("  error:", error)
    print("  stats:", json.dumps(report["stats"], ensure_ascii=False))


def selftest():
    """Contract fixtures for the referee-critical branches."""
    failures = []
    fixtures = []

    def fixture(name, index, result, expect_ok):
        fixtures.append(name)
        report = common.validate_result(result, index=index, require_example=True,
                                        path="selftest/" + name)
        got = report["ok"]
        print("[%s] expected ok=%s got=%s (%d error(s))" % (
            name, expect_ok, got, len(report["errors"])))
        if got != expect_ok:
            failures.append(name)
            for error in report["errors"]:
                print("    error:", error)
        return report

    def with_pcov(result, index):
        paras = index.get("paragraphs", [])
        graph = result.get("graph") or {}
        anchored = {(n.get("source_id"), str(n.get("paragraph_id")))
                    for n in graph.get("nodes", []) if isinstance(n, dict)}
        anchored |= {(e.get("source_id"), str(e.get("paragraph_id")))
                     for e in graph.get("edges", []) if isinstance(e, dict)}
        gaps = [p for p in paras
                if (p.get("source_id"), str(p.get("paragraph_id"))) not in anchored]
        result.setdefault("coverage", {})["paragraphs"] = {
            "total": len(paras), "covered": len(paras) - len(gaps), "uncovered": len(gaps),
            "uncovered_paragraphs": [{"source_id": p.get("source_id"),
                                      "paragraph_id": p.get("paragraph_id")} for p in gaps],
        }
        return result

    # 1) empty material: a cannot_determine answer must still satisfy the contract
    empty_index = {"sources": [], "paragraphs": []}
    empty_result = {
        "case_id": "selftest-empty",
        "status": "cannot_determine",
        "status_reason": "no material found",
        "EXAMPLE": True,
        "graph": {"nodes": [], "edges": []},
        "queries": [
            {"query": "q%d" % i, "executed": True, "hits": [],
             "answer": "no graph to query", "evidence": []} for i in (1, 2, 3)
        ],
        "merges": [],
        "coverage": {"entity_types": {}, "relation_types": {}, "by_source": {},
                     "totals": {"nodes": 0, "edges": 0}},
        "uncertainties": [{"item": "material", "why": "empty", "next": "supply input"}],
        "checks": {"evidence_bound": True},
    }
    fixture("empty_material", empty_index, with_pcov(empty_result, empty_index), True)

    # 2) missing field: a node without quote must be rejected
    one_index = {"sources": [{"source_id": "primary"}], "paragraphs": [
        {"source_id": "primary", "paragraph_id": "P1",
         "text": "The primer uses a zinc dust filler at 80 wt%."},
        {"source_id": "secondary", "paragraph_id": "P2",
         "text": "The coating contains zinc particles in an epoxy binder."},
    ]}
    base = {
        "case_id": "selftest-base",
        "status": "success",
        "status_reason": "ok",
        "EXAMPLE": True,
        "graph": {"nodes": [], "edges": []},
        "queries": [
            {"query": "q%d" % i, "executed": True, "hits": [], "answer": "none", "evidence": []}
            for i in (1, 2, 3)
        ],
        "merges": [],
        "coverage": {"entity_types": {}, "relation_types": {}},
        "uncertainties": [],
        "checks": {},
    }
    missing = copy.deepcopy(base)
    missing["graph"]["nodes"] = [{"id": "n1", "type": "Method", "label": "primer",
                                  "source_id": "primary", "paragraph_id": "P1"}]
    missing["coverage"] = {"entity_types": {"Method": 1},
                           "relation_types": {}, "by_source": {}, "totals": {"nodes": 1, "edges": 0}}
    fixture("missing_field", one_index, missing, False)

    # 2b) a type outside the schema vocabulary must be rejected
    odd = copy.deepcopy(base)
    odd["status"] = "partial"
    odd["graph"]["nodes"] = [{"id": "n1", "type": "Concept", "label": "zinc dust filler",
                              "source_id": "primary", "paragraph_id": "P1",
                              "quote": "zinc dust filler"}]
    odd["coverage"] = {"entity_types": {"Concept": 1}, "relation_types": {}}
    fixture("unknown_type", one_index, with_pcov(odd, one_index), False)

    # 3) two entities anchored in the same paragraph must both be accepted
    same_para = copy.deepcopy(base)
    same_para["status"] = "partial"
    same_para["status_reason"] = "nodes only in this fixture; no relations"
    same_para["graph"]["nodes"] = [
        {"id": "n1", "type": "Material", "label": "zinc dust filler",
         "source_id": "primary", "paragraph_id": "P1",
         "quote": "zinc dust filler"},
        {"id": "n2", "type": "Metric", "label": "80 wt%",
         "source_id": "primary", "paragraph_id": "P1",
         "quote": "80 wt%"},
    ]
    same_para["coverage"] = {"entity_types": {"Material": 1, "Metric": 1},
                             "relation_types": {}, "by_source": {}, "totals": {"nodes": 2, "edges": 0}}
    fixture("same_paragraph_multi_entity", one_index, with_pcov(same_para, one_index), True)

    # 3b) nodes without any edge must not be reported as success
    nodes_only = copy.deepcopy(same_para)
    nodes_only["status"] = "success"
    nodes_only["status_reason"] = "ok"
    fixture("nodes_only_claims_success", one_index, with_pcov(nodes_only, one_index), False)

    # 4) contradictory edges stay in the graph, grouped and flagged
    conflict = copy.deepcopy(base)
    conflict["graph"]["nodes"] = [
        {"id": "n1", "type": "Method", "label": "primer",
         "source_id": "primary", "paragraph_id": "P1", "quote": "The primer uses"},
        {"id": "n2", "type": "Material", "label": "zinc",
         "source_id": "primary", "paragraph_id": "P1", "quote": "zinc dust filler"},
        {"id": "n3", "type": "Method", "label": "coating",
         "source_id": "secondary", "paragraph_id": "P2", "quote": "The coating contains"},
        {"id": "n4", "type": "Material", "label": "zinc particles",
         "source_id": "secondary", "paragraph_id": "P2", "quote": "zinc particles"},
    ]
    conflict["graph"]["edges"] = [
        {"id": "e1", "type": "uses", "source": "n1", "target": "n2",
         "source_id": "primary", "paragraph_id": "P1",
         "quote": "The primer uses a zinc dust filler", "direction": "method->material", "conflict": False},
        {"id": "e2", "type": "uses", "source": "n3", "target": "n4",
         "source_id": "secondary", "paragraph_id": "P2",
         "quote": "The coating contains zinc particles", "direction": "method->material", "conflict": True,
         "conflict_group": "g1"},
        {"id": "e3", "type": "uses", "source": "n3", "target": "n4",
         "source_id": "secondary", "paragraph_id": "P2",
         "quote": "The coating contains zinc particles", "direction": "method->material", "conflict": True,
         "conflict_group": "g1"},
    ]
    conflict["coverage"] = {"entity_types": {"Method": 2, "Material": 2},
                            "relation_types": {"uses": 3},
                            "by_source": {}, "totals": {"nodes": 4, "edges": 3}}
    fixture("conflict_edges", one_index, with_pcov(conflict, one_index), True)

    # 5) a bare quote without paragraph binding must be rejected
    unbound = copy.deepcopy(same_para)
    unbound["graph"]["nodes"][0]["paragraph_id"] = "P404"
    fixture("paragraph_not_found", one_index, unbound, False)

    # 6) same acronym with different expansions must be flagged, not merged
    abbr_index = {"sources": [{"source_id": "primary"}, {"source_id": "secondary"}],
                  "paragraphs": [
                      {"source_id": "primary", "paragraph_id": "P1",
                       "text": "Barrier resistance was measured by electrochemical impedance "
                               "spectroscopy (EIS) at open circuit potential."},
                      {"source_id": "secondary", "paragraph_id": "P2",
                       "text": "Surface composition was probed by electron impact "
                               "spectroscopy (EIS) in ultra-high vacuum."},
                  ]}
    pairs = build_graph.abbreviation_pairs(abbr_index)
    got = [p for p in pairs if p.get("abbreviation") == "EIS"]
    ok_case = (len(got) == 1
               and got[0]["reason"] == "shared_abbreviation_different_expansion"
               and got[0]["default_decision"] == "keep_separate"
               and len(got[0]["expansions"]) == 2)
    print("[abbreviation_homonym] pairs=%d reason=%s keep_separate=%s" % (
        len(got), got[0]["reason"] if got else "n/a",
        got[0]["default_decision"] if got else "n/a"))
    if not ok_case:
        failures.append("abbreviation_homonym")
    fixtures.append("abbreviation_homonym")

    if failures:
        print("selftest: %d fixture(s) did not behave as expected: %s" % (len(failures), failures))
        return 1
    print("selftest: all %d fixtures behaved as expected" % len(fixtures))
    return 0


def main():
    common.setup_stdout()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--result", default="", help="result.json to check")
    parser.add_argument("--index", default="", help="paragraph index; auto-discovered when omitted")
    parser.add_argument("--report", default="", help="write the check report JSON here")
    parser.add_argument("--selftest", action="store_true", help="run the five branch fixtures")
    parser.add_argument("--strict-example", action="store_true",
                        help="require EXAMPLE=true even outside examples/")
    args = parser.parse_args()

    if args.selftest:
        return selftest()
    if not args.result:
        parser.error("--result is required (or use --selftest)")

    result = common.load_json(args.result)
    index_path = args.index or auto_index(args.result)
    index = common.load_json(index_path) if index_path else None
    require_example = True if args.strict_example else None
    report = common.validate_result(result, index=index, require_example=require_example,
                                    path=args.result)
    print_report(report, os.path.basename(args.result))
    if index_path:
        print("index:", index_path)
    else:
        print("index: not found; paragraph/quote binding was only structurally checked")
    if args.report:
        common.dump_json(report, args.report)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
