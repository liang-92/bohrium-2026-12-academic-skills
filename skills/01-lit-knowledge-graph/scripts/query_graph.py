#!/usr/bin/env python3
"""Query a literature knowledge graph and record the executed query.

Supported filters
  --node-type / --edge-type / --source / --keyword
  --path "Method>uses>Dataset"      typed path, 1-2 hops
  --from-node NODE_ID --depth 1|2   neighbourhood of a node
The output can be pasted into result.json.queries[], or written with --save.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402


def load_graph(path):
    payload = common.load_json(path)
    if isinstance(payload, dict) and "graph" in payload:
        payload = payload["graph"]
    nodes = [n for n in payload.get("nodes", []) if isinstance(n, dict)]
    edges = [e for e in payload.get("edges", []) if isinstance(e, dict)]
    return nodes, edges


def node_matches(node, types, source, keyword):
    if types and str(node.get("type")) not in types:
        return False
    if source and str(node.get("source_id")) != source:
        return False
    if keyword:
        haystack = " ".join(str(node.get(k, "")) for k in ("label", "type", "id"))
        if common.norm_key(keyword) not in common.norm_key(haystack):
            return False
    return True


def edge_evidence(edge):
    return {
        "kind": "edge",
        "id": edge.get("id"),
        "type": edge.get("type"),
        "source": edge.get("source"),
        "target": edge.get("target"),
        "source_id": edge.get("source_id"),
        "paragraph_id": edge.get("paragraph_id"),
        "quote": edge.get("quote"),
        "conflict": bool(edge.get("conflict")),
    }


def node_evidence(node):
    return {
        "kind": "node",
        "id": node.get("id"),
        "type": node.get("type"),
        "label": node.get("label"),
        "source_id": node.get("source_id"),
        "paragraph_id": node.get("paragraph_id"),
        "quote": node.get("quote"),
    }


def run_path(nodes, edges, path_text):
    steps = [s.strip() for s in path_text.split(">") if s.strip()]
    if len(steps) < 3 or len(steps) % 2 == 0:
        raise SystemExit("--path must look like Type>relation>Type[>relation>Type]")
    start_type = steps[0]
    hops = []
    for i in range(1, len(steps) - 1, 2):
        hops.append((steps[i], steps[i + 1]))
    if len(hops) > 2:
        raise SystemExit("--path supports at most 2 hops")

    by_id = {n.get("id"): n for n in nodes}
    paths = []
    frontier = [n for n in nodes if str(n.get("type")) == start_type]
    for relation, next_type in hops:
        next_frontier = []
        for node in frontier:
            for edge in edges:
                if str(edge.get("type")) != relation:
                    continue
                if edge.get("source") != node.get("id"):
                    continue
                target = by_id.get(edge.get("target"))
                if target is None or str(target.get("type")) != next_type:
                    continue
                paths.append({"from": node, "edge": edge, "to": target})
                next_frontier.append(target)
        frontier = next_frontier
    return paths


def run_neighbours(nodes, edges, node_id, depth):
    by_id = {n.get("id"): n for n in nodes}
    if node_id not in by_id:
        return []
    result = []
    frontier = {node_id}
    visited = {node_id}
    for _ in range(depth):
        next_frontier = set()
        for edge in edges:
            for a, b in ((edge.get("source"), edge.get("target")),
                         (edge.get("target"), edge.get("source"))):
                if a in frontier and b in by_id:
                    result.append({"edge": edge, "other": by_id[b]})
                    if b not in visited:
                        next_frontier.add(b)
                        visited.add(b)
        frontier = next_frontier
    return result


def describe_paths(paths):
    if not paths:
        return "No path matched. The relation may be absent, one hop may be missing, or the material may not report it."
    parts = []
    for item in paths[:8]:
        parts.append("%s(%s) --%s--> %s(%s)" % (
            item["from"].get("label"), item["from"].get("type"), item["edge"].get("type"),
            item["to"].get("label"), item["to"].get("type")))
    return "%d path(s): %s" % (len(paths), "; ".join(parts))


def main():
    common.setup_stdout()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--graph", required=True, help="result.json or graph.json")
    parser.add_argument("--node-type", default="", help="comma separated entity types")
    parser.add_argument("--edge-type", default="", help="comma separated relation types")
    parser.add_argument("--source", default="", help="source_id filter")
    parser.add_argument("--keyword", default="", help="substring match on label/type/id")
    parser.add_argument("--path", default="", help='e.g. "Method>uses>Dataset"')
    parser.add_argument("--from-node", default="", help="neighbourhood query node id")
    parser.add_argument("--depth", type=int, default=1, choices=(1, 2))
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--query", default="", help="natural-language query label")
    parser.add_argument("--json", action="store_true", help="print JSON only")
    parser.add_argument("--save", default="", help="append the executed query to this JSON file")
    args = parser.parse_args()

    nodes, edges = load_graph(args.graph)
    node_types = [t.strip() for t in args.node_type.split(",") if t.strip()]
    edge_types = [t.strip() for t in args.edge_type.split(",") if t.strip()]
    hits = []
    evidence = []

    if args.path:
        paths = run_path(nodes, edges, args.path)
        for item in paths[:args.limit]:
            hits.append({"kind": "edge", "id": item["edge"].get("id")})
            hits.append({"kind": "node", "id": item["to"].get("id")})
            evidence.append(edge_evidence(item["edge"]))
            evidence.append(node_evidence(item["to"]))
        answer = describe_paths(paths)
        engine = "query_graph.py --path %s" % args.path
    elif args.from_node:
        neighbours = run_neighbours(nodes, edges, args.from_node, args.depth)
        for item in neighbours[:args.limit]:
            hits.append({"kind": "edge", "id": item["edge"].get("id")})
            hits.append({"kind": "node", "id": item["other"].get("id")})
            evidence.append(edge_evidence(item["edge"]))
            evidence.append(node_evidence(item["other"]))
        answer = "%d neighbour relation(s) within %d hop(s) of %s" % (
            len(neighbours), args.depth, args.from_node)
        engine = "query_graph.py --from-node %s --depth %d" % (args.from_node, args.depth)
    else:
        matched_nodes = []
        matched_edges = []
        matched_ids = set()
        for node in nodes:
            if node_matches(node, node_types, args.source, args.keyword):
                matched_nodes.append(node)
                matched_ids.add(node.get("id"))
        node_filter = bool(node_types or args.source or args.keyword)
        for edge in edges:
            if edge_types and str(edge.get("type")) not in edge_types:
                continue
            if args.source and str(edge.get("source_id")) != args.source:
                continue
            if args.keyword:
                haystack = " ".join(str(edge.get(k, "")) for k in ("type", "quote", "id"))
                if common.norm_key(args.keyword) not in common.norm_key(haystack):
                    continue
            if node_filter and not edge_types:
                if edge.get("source") not in matched_ids and edge.get("target") not in matched_ids:
                    continue
            matched_edges.append(edge)
        for node in matched_nodes[:args.limit]:
            hits.append({"kind": "node", "id": node.get("id")})
            evidence.append(node_evidence(node))
        for edge in matched_edges[:args.limit]:
            hits.append({"kind": "edge", "id": edge.get("id")})
            evidence.append(edge_evidence(edge))
        answer = "%d node(s) and %d edge(s) matched the filters" % (
            len(matched_nodes), len(matched_edges))
        if not matched_nodes and not matched_edges:
            answer = "No node or edge matched the filters; the graph may not cover this topic."
        engine = "query_graph.py filters: %s" % json.dumps({
            "node_type": node_types, "edge_type": edge_types,
            "source": args.source, "keyword": args.keyword,
        }, ensure_ascii=False)

    record = {
        "query": args.query or engine,
        "executed": True,
        "engine": engine,
        "hits": hits,
        "answer": answer,
        "evidence": evidence,
    }
    if not args.json:
        print("hits:", len(hits))
        print("answer:", answer)
        for item in evidence[:5]:
            print("  %s %s @%s" % (item["kind"], item["id"], item.get("paragraph_id")))
    print(json.dumps(record, ensure_ascii=False, indent=2))

    if args.save:
        existing = []
        if os.path.exists(args.save):
            try:
                existing = common.load_json(args.save)
                if not isinstance(existing, list):
                    existing = [existing]
            except Exception:
                existing = []
        existing.append(record)
        common.dump_json(existing, args.save)
        print("saved %d query record(s) to %s" % (len(existing), args.save))
    return 0


if __name__ == "__main__":
    sys.exit(main())
