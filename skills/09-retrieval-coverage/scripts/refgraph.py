#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""refgraph.py — 引用图：连通分量、被引次数、桥接节点、图外孤立记录。

图只表达“输入里明确给出的引用关系”，不推断不存在的引用。
- 边方向：citing -> cited（谁引了谁）。入度 = 在图内被引次数。
- 桥接节点：无向图上的割点（去掉它会使连通分量增加）。
- 孤立节点：度为 0 的节点；若它同时出现在参考集/命中集，就是“图外记录”，提示可能遗漏。

可单独运行：
  python scripts/refgraph.py --graph graph.json --out summary.json
"""

import argparse
import json
import sys


class _DSU:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _norm_node(n, idx):
    if isinstance(n, str):
        return {"id": n, "label": n}
    if not isinstance(n, dict):
        return {"id": f"N{idx}", "label": str(n)}
    nid = (n.get("id") or n.get("node_id") or n.get("ref_id") or n.get("doi")
           or n.get("key") or n.get("label") or f"N{idx}")
    return {
        "id": str(nid),
        "label": str(n.get("label") or n.get("title") or nid),
        "doi": n.get("doi") or None,
        "year": n.get("year"),
        "kind": n.get("kind") or n.get("type") or "record",
        "in_reference_set": bool(n.get("in_reference_set")),
        "raw": n,
    }


def _norm_edge(e, idx):
    if isinstance(e, (list, tuple)) and len(e) >= 2:
        return {"source": str(e[0]), "target": str(e[1]), "kind": "cites", "evidence": None}
    if not isinstance(e, dict):
        return None
    s = e.get("source") or e.get("from") or e.get("citing") or e.get("citing_id") \
        or e.get("src") or e.get("from_id")
    t = e.get("target") or e.get("to") or e.get("cited") or e.get("cited_id") \
        or e.get("dst") or e.get("to_id")
    if s is None or t is None:
        return None
    return {
        "source": str(s), "target": str(t),
        "kind": e.get("kind") or e.get("type") or e.get("relation") or "cites",
        "evidence": e.get("evidence") or e.get("source_ref") or e.get("provenance"),
    }


def build(nodes, edges):
    node_map = {}
    for i, n in enumerate(nodes or []):
        nn = _norm_node(n, i)
        node_map.setdefault(nn["id"], nn)
    edge_list, dangling = [], []
    seen = set()
    for i, e in enumerate(edges or []):
        ne = _norm_edge(e, i)
        if not ne:
            continue
        if ne["source"] not in node_map or ne["target"] not in node_map:
            dangling.append(ne)
            continue
        key = (ne["source"], ne["target"], ne["kind"])
        if key in seen:
            continue
        seen.add(key)
        edge_list.append(ne)
    return node_map, edge_list, dangling


def analyze(nodes, edges, ref_ids=None, record_ids=None):
    """返回可直接写进 result.json 的 citation_graph 块。"""
    node_map, edge_list, dangling = build(nodes, edges)
    ref_ids = set(ref_ids or [])
    record_ids = set(record_ids or [])

    out_deg = {k: 0 for k in node_map}
    in_deg = {k: 0 for k in node_map}
    adj = {k: [] for k in node_map}
    for e in edge_list:
        out_deg[e["source"]] += 1
        in_deg[e["target"]] += 1
        if e["target"] not in adj[e["source"]]:
            adj[e["source"]].append(e["target"])
        if e["source"] not in adj[e["target"]]:
            adj[e["target"]].append(e["source"])
    for k in adj:                # 排序后再遍历：否则 set 顺序随 PYTHONHASHSEED 变，输出不稳定
        adj[k].sort()

    dsu = _DSU()
    for k in node_map:
        dsu.find(k)
    for e in edge_list:
        dsu.union(e["source"], e["target"])
    groups = {}
    for k in node_map:
        groups.setdefault(dsu.find(k), []).append(k)
    components = []
    for gi, members in enumerate(sorted(groups.values(), key=lambda m: (-len(m), m[0])), 1):
        sub_edges = [e for e in edge_list if e["source"] in members]
        components.append({
            "component_id": f"C{gi}",
            "size": len(members),
            "edge_count": len(sub_edges),
            "members": members[:40],
            "top_cited": sorted(members, key=lambda m: -in_deg[m])[:5],
        })

    def _articulation():
        """Tarjan 割点（无向），图规模很小，递归足够。"""
        disc, low, parent = {}, {}, {}
        points, timer = set(), [0]
        sys.setrecursionlimit(10000)

        def dfs(u):
            disc[u] = low[u] = timer[0]
            timer[0] += 1
            children = 0
            for v in adj[u]:
                if v not in disc:
                    parent[v] = u
                    children += 1
                    dfs(v)
                    low[u] = min(low[u], low[v])
                    if u not in parent and children > 1:
                        points.add(u)
                    if u in parent and low[v] >= disc[u]:
                        points.add(u)
                elif parent.get(u) != v:
                    low[u] = min(low[u], disc[v])
        for u in sorted(adj):
            if u not in disc:
                dfs(u)
        return points

    def _bridges():
        disc, low, parent = {}, {}, {}
        out, timer = [], [0]

        def dfs(u):
            disc[u] = low[u] = timer[0]
            timer[0] += 1
            for v in adj[u]:        # adj 已排序
                if v not in disc:
                    parent[v] = u
                    dfs(v)
                    low[u] = min(low[u], low[v])
                    if low[v] > disc[u]:
                        out.append((u, v))
                elif parent.get(u) != v:
                    low[u] = min(low[u], disc[v])
        for u in sorted(adj):
            if u not in disc:
                dfs(u)
        return out

    arts = sorted(_articulation()) if edge_list else []
    bridges = [{"source": a, "target": b} for a, b in _bridges()] if edge_list else []
    isolated = sorted([k for k in node_map if out_deg[k] + in_deg[k] == 0])

    external = []
    for k in sorted(ref_ids | record_ids):
        if k not in node_map:
            external.append({"id": k,
                             "in_reference_set": k in ref_ids,
                             "in_records": k in record_ids})

    return {
        "nodes": [{
            "id": k,
            "label": node_map[k]["label"],
            "doi": node_map[k].get("doi"),
            "year": node_map[k].get("year"),
            "kind": node_map[k].get("kind"),
            "in_reference_set": k in ref_ids,
            "in_degree": in_deg[k],
            "out_degree": out_deg[k],
            "degree": in_deg[k] + out_deg[k],
        } for k in sorted(node_map)],
        "edges": edge_list,
        "components": components,
        "top_cited": sorted(node_map, key=lambda k: (-in_deg[k], k))[:10],
        "bridges": [{"source": b["source"], "target": b["target"]} for b in bridges],
        "articulation_points": arts,
        "isolated": [{"id": k, "label": node_map[k]["label"],
                      "in_reference_set": k in ref_ids,
                      "in_records": k in record_ids} for k in isolated],
        "external_records": external,
        "dangling_edges": dangling,
        "stats": {
            "node_count": len(node_map),
            "edge_count": len(edge_list),
            "component_count": len(components),
            "largest_component": max([c["size"] for c in components], default=0),
            "isolated_count": len(isolated),
            "articulation_count": len(arts),
            "dangling_edge_count": len(dangling),
            "external_count": len(external),
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--graph", required=True)
    ap.add_argument("--out")
    args = ap.parse_args()
    with open(args.graph, "r", encoding="utf-8") as f:
        g = json.load(f)
    summary = analyze(g.get("nodes") or [], g.get("edges") or [],
                      ref_ids=g.get("ref_ids"), record_ids=g.get("record_ids"))
    text = json.dumps(summary, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(json.dumps(summary["stats"], ensure_ascii=False))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
