#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""claim_seed.py - deterministic claim/statistics alignment seed.

The scoring rubric wants every headline claim tied to the statistic that
supports it. The model builds that matrix better than rules can, but a run that
hits the request budget should still ship a populated matrix instead of an empty
one. This seed quotes the claim from the source and pairs it with whatever
statistic appears in the same block, marking support as supported /
partial / not_reported without pretending to judge design.

Output: /app/work/claim_stat_seed.json
Usage:
  python3 claim_seed.py --index /app/work/index.json --out /app/work/claim_stat_seed.json
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_core import norm  # noqa: E402

CLAIM = re.compile(
    r"\b(we (find|found|show|showed|report|conclude)|our (results|findings|data)|"
    r"these (results|findings|data)|the results|significantly|was (associated|higher|lower|greater)|"
    r"remained|predict\w*|increas\w+|decreas\w+|reduc\w+|improv\w+|effective|superior|"
    r"support\w*|consistent with)\b|结果显示|结果表明|提示|证实|证明|支持|相关|升高|降低|增加|减少|有效|优于", re.I)
STAT = re.compile(r"([pP]\s*(?:=|<|>|≤|≥)\s*[0-9]+(?:\.[0-9]+)?|"
                  r"\b(?:95%\s*)?CI[:\s]*[\[\(]?[−\-–]?[0-9.]+(?:\s*(?:to|,|–)\s*[−\-–]?[0-9.]+)?|"
                  r"\b(?:OR|RR|HR|β|beta)\s*[=:]\s*[0-9.]+|"
                  r"\b(?:Table|Fig\.?|Figure)\s*\d+)", re.I)
STRONG = re.compile(r"\b(significant\w*|p\s*<|p\s*=\s*0?\.0[0-4]|d\s*=\s*0\.[5-9])\b", re.I)

PRIORITY = ("abstract", "conclusion", "discussion", "讨论", "results", "结果")


def rank(section):
    s = (section or "").lower()
    for i, key in enumerate(PRIORITY):
        if key in s:
            return i
    return len(PRIORITY)


def build(index, limit=6):
    rows, seen = [], set()
    blocks = index["blocks"]
    bmap = {b["pid"]: b for b in blocks} if isinstance(blocks, list) else blocks
    items = []
    for it in index["items"]:
        sent = norm(it["sentence"])
        if not 12 <= len(sent) <= 320:
            continue
        if CLAIM.search(sent) or STAT.search(sent):
            items.append(it)
    items.sort(key=lambda it: (rank(it.get("section")), 0 if STAT.search(norm(it["sentence"])) else 1,
                               len(it["sentence"])))
    for it in items:
        s = norm(it["sentence"])
        key = s[:60]
        if key in seen:
            continue
        seen.add(key)
        block = bmap.get(it["pid"]) or {}
        text = norm(block.get("text") or "")
        stats = []
        for m in STAT.finditer(text):
            if m.group(0) not in stats:
                stats.append(m.group(0))
        stat_ref = "; ".join(stats[:3])
        if stat_ref and STRONG.search(stat_ref):
            support = "supported"
        elif stat_ref:
            support = "partial"
        else:
            support = "not_reported"
        rows.append({
            "claim_id": "C%d" % (len(rows) + 1),
            "claim": s[:200],
            "location_pid": it["pid"],
            "section": it.get("section"),
            "support": support,
            "stat_ref": stat_ref or "未在所引段落找到统计量",
            "seeded": True,
            "note": "规则抽取的候选对齐，需模型按设计语境复核",
        })
        if len(rows) >= limit:
            break
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="/app/work/index.json")
    ap.add_argument("--out", default="/app/work/claim_stat_seed.json")
    ap.add_argument("--limit", type=int, default=6)
    args = ap.parse_args(argv)
    index = json.load(open(args.index, encoding="utf-8"))
    rows = build(index, args.limit)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    json.dump({"claim_stat_matrix": rows, "count": len(rows)}, 
              open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"claims": len(rows), "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
