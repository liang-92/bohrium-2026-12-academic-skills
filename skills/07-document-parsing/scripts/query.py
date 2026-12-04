#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""query.py — 在已解析的 result.json 上做定点查询，输出带 block_id 的原文证据。

用法：
  python query.py --result out/result.json --sections
  python query.py --result out/result.json --section "Methods"
  python query.py --result out/result.json --table 1
  python query.py --result out/result.json --formula 2
  python query.py --result out/result.json --refs
  python query.py --result out/result.json --search "PLQY" --limit 5
  python query.py --result out/result.json --page 2

输出：纯文本，每条带 block_id / 页码 / bbox，便于写进报告时回标。
"""

import argparse
import json
import re
import sys


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _foot(block):
    bb = block.get("bbox") or []
    return f"[{block.get('block_id')} p{block.get('page')} bbox={bb}]"


def _sections(result):
    return (result.get("structure") or {}).get("sections") or []


def show_sections(result):
    doc = result.get("document") or {}
    print(f"# {doc.get('title') or '(no title)'}")
    for s in _sections(result):
        print(f"{'  ' * (s.get('level', 1) - 1)}{s.get('title')} "
              f"(p{s.get('start_page')}, blocks {s.get('start_block')}→{s.get('end_block')})")


def show_section(result, name):
    want = name.strip().lower()
    hit = None
    for s in _sections(result):
        if want in (s.get("title") or "").lower():
            hit = s
            break
    if not hit:
        print(f"未找到章节：{name}")
        return 2
    print(f"## {hit.get('title')} (p{hit.get('start_page')})")
    started = False
    for b in result.get("blocks") or []:
        if b["block_id"] == hit.get("start_block"):
            started = True
        if started:
            print(f"{b.get('text')}  {_foot(b)}")
        if b["block_id"] == hit.get("end_block"):
            break
    return 0


def show_table(result, no):
    t = next((x for x in result.get("tables") or [] if str(x.get("table_no")) == str(no)), None)
    if not t:
        print(f"未找到表 {no}；现有：{[x.get('table_no') for x in result.get('tables') or []]}")
        return 2
    print(f"## Table {t.get('table_no')} p{t.get('page')} {t.get('n_rows')}x{t.get('n_cols')} {t.get('caption') or ''}")
    cells = {(c["row"], c["col"]): c for c in t.get("cells") or []}
    for r in range(t["n_rows"]):
        row = []
        for c in range(t["n_cols"]):
            cell = cells.get((r, c))
            row.append((cell or {}).get("text") or "")
        print("| " + " | ".join(row) + " |")
    return 0


def show_formula(result, no):
    f = next((x for x in result.get("formulas") or [] if str(x.get("number")) == str(no)), None)
    if not f:
        print(f"未找到公式 {no}")
        return 2
    print(f"## ({f.get('number')}) p{f.get('page')} latex: {f.get('latex')}")
    print(f"raw: {f.get('raw_text')}")
    print(f"confidence={f.get('latex_confidence')} dropped={f.get('dropped_chars')} {_foot(f)}")
    return 0


def show_refs(result):
    refs = [b for b in result.get("blocks") or [] if b.get("type") == "reference"]
    print(f"# references: {len(refs)}")
    for b in refs:
        print(f"{b.get('text')[:160]}  {_foot(b)}")
    return 0


def show_search(result, q, limit):
    pat = re.compile(re.escape(q), re.I)
    n = 0
    for b in result.get("blocks") or []:
        txt = b.get("text") or ""
        if pat.search(txt):
            m = pat.search(txt)
            s = max(0, m.start() - 40)
            print(f"…{txt[s:m.end() + 60]}…  {_foot(b)}")
            n += 1
            if n >= limit:
                break
    if not n:
        print(f"未命中：{q}")
        return 2
    return 0


def show_page(result, pno):
    blocks = [b for b in result.get("blocks") or [] if b.get("page") == pno]
    blocks.sort(key=lambda b: b.get("order") or 0)
    print(f"# page {pno}: {len(blocks)} blocks")
    for b in blocks:
        print(f"{b.get('type')}: {b.get('text')}  {_foot(b)}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--sections", action="store_true")
    g.add_argument("--section")
    g.add_argument("--table")
    g.add_argument("--formula")
    g.add_argument("--refs", action="store_true")
    g.add_argument("--search")
    g.add_argument("--page", type=int)
    ap.add_argument("--limit", type=int, default=8)
    args = ap.parse_args()
    r = load(args.result)
    if args.sections:
        show_sections(r)
        return 0
    if args.section:
        return show_section(r, args.section)
    if args.table:
        return show_table(r, args.table)
    if args.formula:
        return show_formula(r, args.formula)
    if args.refs:
        return show_refs(r)
    if args.search:
        return show_search(r, args.search, args.limit)
    if args.page:
        return show_page(r, args.page)
    return 0


if __name__ == "__main__":
    sys.exit(main())
