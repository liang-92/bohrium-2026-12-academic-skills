#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""claims_seed.py - deterministic candidate claim ledger for the logic audit.

The model is asked to build the claim ledger by reading the manuscript. When it
cannot (budget, parse issues, or a run that only used the scripts), this seed
keeps the deliverable complete: every candidate is quoted from the source and
marked as unverified so nobody mistakes it for a model judgement.

Output: /app/work/claims_seed.json
  {"claims": [...], "note": "rule-seeded, needs model confirmation"}

Usage:
  python3 claims_seed.py --index /app/work/index.json --out /app/work/claims_seed.json
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_core import norm  # noqa: E402

CLAIM = re.compile(
    r"\b(show|shows|showed|demonstrate|demonstrates|demonstrated|prove|proves|proved|"
    r"establish|establishes|established|confirm|confirms|confirmed|reveal|reveals|"
    r"indicate|indicates|suggest|suggests|conclude|concludes|we (find|found|report)|"
    r"is (effective|superior|safe|associated)|improves?|reduces?|increases?|"
    r"eliminat\w*|eradicat\w*|cures?|prevents?|reverses?)\b|显示|表明|提示|证实|证明|支持|改善|降低|增加|有效|优于|相关", re.I)
ABSOLUTE = re.compile(
    r"\b(prove|proves|proved|establish|establishes|established|confirm|confirms|confirmed|"
    r"eliminat\w*|eradicat\w*|cures?|guarantee\w*|in all patients|no doubt|definitely|"
    r"demonstrat\w+)\b|证实|证明|确定|一定|必然", re.I)
CAUSAL = re.compile(r"\b(caus(?:e|es|ed|ing)|caused by|lead(?:s|ing)? to|led to|result(?:s|ed|ing)? in|"
                    r"driv(?:e|es|ing)|drove|driven|determin(?:e|es|ed|ing)|"
                    r"due to|because of|reduc(?:e|es|ed|ing)|lower(?:s|ed|ing)?|prevent(?:s|ed|ing)?)\b|"
                    r"导致|引起|造成|归因于|降低|提高|预防", re.I)
ASSOC = re.compile(r"\b(associated with|correlat|related to|predicts?)\b|相关|关联|预测", re.I)
CITE = re.compile(r"\[([0-9]+)(?:[,\-–]\s*[0-9]+)*\]")
TABREF = re.compile(r"\b(Table|Fig\.?|Figure)\s*(\d+)\b", re.I)
PVAL = re.compile(r"[pP]\s*(=|>|<|≤|≥)\s*([0-9]*\.?[0-9]+)")

PRIORITY = ("abstract", "conclusion", "讨论", "discussion", "结果", "results")


def rank(section):
    s = (section or "").lower()
    for i, key in enumerate(PRIORITY):
        if key in s:
            return i
    return len(PRIORITY)


def strength(sentence):
    if ABSOLUTE.search(sentence):
        return "absolute"
    if CAUSAL.search(sentence):
        return "causal"
    if ASSOC.search(sentence):
        return "associative"
    if re.search(r"\b(may|might|could|suggest)\b", sentence, re.I):
        return "speculative"
    return "descriptive"


def evidence_of(sentence, block_text=""):
    ev = []
    for text in (sentence, block_text):
        for m in TABREF.finditer(text):
            ev.append({"type": "table" if m.group(1).lower().startswith("tab") else "figure",
                       "ref": "%s %s" % (m.group(1), m.group(2))})
        for m in CITE.finditer(text):
            ev.append({"type": "citation", "ref": "[%s]" % m.group(1)})
        for m in PVAL.finditer(text):
            ev.append({"type": "result", "ref": "p%s%s" % (m.group(1), m.group(2))})
        if ev:
            break
    return ev


def build(index, limit=8):
    items = [it for it in index["items"] if CLAIM.search(it["sentence"])]
    items.sort(key=lambda it: (rank(it.get("section")), len(it["sentence"])))
    claims, seen = [], set()
    for it in items:
        s = norm(it["sentence"])
        if len(s) < 25 or len(s) > 400:
            continue
        key = s[:60]
        if key in seen:
            continue
        seen.add(key)
        ev = evidence_of(s, (index["blocks"][it["pid"]].get("text") or "") if it["pid"] in index["blocks"] else "")
        claims.append({
            "id": "C%d" % (len(claims) + 1),
            "claim": s[:240],
            "pid": it["pid"],
            "section": it.get("section"),
            "kind": "author",
            "strength": strength(s),
            "evidence": ev,
            "support": ("partial" if ev else "none"),
            "seeded": True,
            "note": "规则抽取的候选主张，需模型逐条确认后方可作为定稿台账",
        })
        if len(claims) >= limit:
            break
    return claims


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="/app/work/index.json")
    ap.add_argument("--out", default="/app/work/claims_seed.json")
    ap.add_argument("--limit", type=int, default=8)
    args = ap.parse_args(argv)
    index = json.load(open(args.index, encoding="utf-8"))
    claims = build(index, args.limit)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    json.dump({"claims": claims, "count": len(claims),
               "note": "规则抽取的候选主张；模型确认后应覆盖为定稿台账"},
              open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"claims": len(claims), "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
