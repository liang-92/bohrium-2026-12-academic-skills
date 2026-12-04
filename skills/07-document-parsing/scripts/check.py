#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check.py — 独立校验 result.json 是否满足契约与几何自洽。

用法：
  python check.py --result out/result.json
  python check.py --result out/result.json --case /input/case.json --strict

退出码：0 通过；1 有硬错误（--strict 时警告也算错误）。
"""

import argparse
import json
import os
import re
import sys

STATUS_OK = {"success", "partial", "cannot_determine", "refused", "unable"}
TYPE_OK = {"title", "paragraph", "heading", "table", "table-caption", "figure",
           "figure-caption", "formula", "reference", "header", "footer", "page-number",
           "caption", "abstract"}


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check_result(result, case=None, strict=False):
    errors, warns = [], []
    top_required = ["case_id", "status", "main_result", "evidence", "uncertainty", "change_log"]
    for k in top_required:
        if k not in result:
            errors.append(f"缺少顶层字段 {k}")
    status = result.get("status")
    if status not in STATUS_OK:
        errors.append(f"status 非法：{status!r}")

    doc = result.get("document") or {}
    pages = doc.get("pages") or []
    n = doc.get("page_count")
    if not isinstance(n, int) or n < 1:
        errors.append("document.page_count 必须是正整数")
    if len(pages) != n:
        errors.append(f"pages 数量 {len(pages)} 与 page_count {n} 不一致")
    page_rect = {}
    for p in pages:
        pno = p.get("page")
        if not isinstance(pno, int) or pno < 1:
            errors.append(f"pages[].page 非法：{pno!r}")
            continue
        w, h = p.get("width"), p.get("height")
        if not (_num(w) and _num(h) and w > 0 and h > 0):
            errors.append(f"第 {pno} 页 width/height 非法")
        else:
            page_rect[pno] = (float(w), float(h))

    blocks = result.get("blocks") or []
    ids = set()
    for b in blocks:
        bid = b.get("block_id")
        if not bid:
            errors.append("block 缺 block_id")
        elif bid in ids:
            errors.append(f"block_id 重复：{bid}")
        ids.add(bid)
        pno = b.get("page")
        if pno not in page_rect:
            errors.append(f"{bid} 的 page={pno} 不在 pages 里")
        if b.get("type") not in TYPE_OK:
            warns.append(f"{bid} type 未在约定集合内：{b.get('type')!r}")
        bb = b.get("bbox")
        if not (isinstance(bb, list) and len(bb) == 4 and all(_num(x) for x in bb)):
            errors.append(f"{bid} bbox 必须是 4 个数字（允许 0 面积，不许缺失）")
            continue
        if bb[2] < bb[0] or bb[3] < bb[1]:
            errors.append(f"{bid} bbox 右下小于左上：{bb}")
        if pno in page_rect:
            w, h = page_rect[pno]
            if bb[0] < -1 or bb[1] < -1 or bb[2] > w + 1 or bb[3] > h + 1:
                errors.append(f"{bid} bbox 越出页面 {w}x{h}：{bb}")
        if not isinstance(b.get("text"), str):
            errors.append(f"{bid} text 必须是字符串")

    order = [b.get("order") for b in blocks]
    if any(not isinstance(o, int) for o in order):
        errors.append("block.order 必须是整数")
    elif order != sorted(order):
        warns.append("block.order 不是升序（阅读顺序可能没写回）")

    tables = result.get("tables") or []
    for t in tables:
        nr, nc = t.get("n_rows"), t.get("n_cols")
        if not (isinstance(nr, int) and isinstance(nc, int) and nr > 0 and nc > 0):
            errors.append(f"{t.get('table_id')} n_rows/n_cols 非法")
            continue
        cells = t.get("cells") or []
        grid = {}
        occupied = {}
        for c in cells:
            r, col = c.get("row"), c.get("col")
            if not (isinstance(r, int) and isinstance(col, int) and 0 <= r < nr and 0 <= col < nc):
                errors.append(f"{t.get('table_id')} 单元格坐标越界：r={r} c={col} ({nr}x{nc})")
                continue
            key = (r, col)
            if key in grid:
                errors.append(f"{t.get('table_id')} 单元格重复：{key}")
            grid[key] = c
            rs = c.get("rowspan", 1)
            cs = c.get("colspan", 1)
            if not (isinstance(rs, int) and isinstance(cs, int) and rs >= 1 and cs >= 1):
                errors.append(f"{t.get('table_id')} 单元格跨度非法：{key} rowspan={rs} colspan={cs}")
                continue
            for rr in range(r, r + rs):
                for cc in range(col, col + cs):
                    pos = (rr, cc)
                    if rr >= nr or cc >= nc:
                        errors.append(f"{t.get('table_id')} 合并单元格越界：{key} -> {pos}")
                    elif pos in occupied:
                        errors.append(f"{t.get('table_id')} 单元格占格重叠：{pos}")
                    else:
                        occupied[pos] = key
            bb = c.get("bbox")
            if bb is not None and not (isinstance(bb, list) and len(bb) == 4 and all(_num(x) for x in bb)):
                errors.append(f"{t.get('table_id')} 单元格 bbox 既不是 null 也不是 4 个数字")
            if bb and (bb[2] < bb[0] or bb[3] < bb[1]):
                errors.append(f"{t.get('table_id')} 单元格 bbox 反向：{bb}")
        missing = [(r, c) for r in range(nr) for c in range(nc) if (r, c) not in occupied]
        if missing:
            errors.append(f"{t.get('table_id')} 网格缺格：{missing[:8]}{'...' if len(missing) > 8 else ''}")
        filled = sum(1 for c in cells if (c.get("text") or "").strip())
        if filled == 0:
            errors.append(f"{t.get('table_id')} 没有任何单元格文本")

    for f in result.get("formulas") or []:
        if not isinstance(f.get("latex"), str) or not f["latex"].strip():
            errors.append(f"{f.get('formula_id')} 缺 latex")

    ev = result.get("evidence") or []
    if not ev:
        warns.append("evidence 为空：结论无法回到原文")
    for e in ev:
        if not e.get("anchor") or not isinstance(e.get("quote"), str):
            errors.append("evidence 必须含 anchor 与 quote")

    gaps = result.get("gap_report") or []
    if status == "success" and any(g.get("severity") in ("high", "medium") for g in gaps):
        errors.append("status=success 但 gap_report 仍有 high/medium 缺口")
    if status == "partial" and not gaps:
        errors.append("status=partial 但 gap_report 为空（必须在 uncertainty 里写缺口）")

    if case:
        contract = ((case.get("output_contract") or {}).get("result_json") or {})
        req = contract.get("required_fields") or top_required
        for k in req:
            if k not in result:
                errors.append(f"case.json 要求字段缺失：{k}")

    return errors, warns


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--case")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    result = load(args.result)
    case = load(args.case) if args.case and os.path.exists(args.case) else None
    errors, warns = check_result(result, case, args.strict)
    for w in warns:
        print("WARN " + w)
    for e in errors:
        print("FAIL " + e)
    if not errors and not (args.strict and warns):
        print(f"PASS {os.path.basename(args.result)}：status={result.get('status')} "
              f"pages={(result.get('document') or {}).get('page_count')} "
              f"blocks={len(result.get('blocks') or [])} tables={len(result.get('tables') or [])}")
        return 0
    print(f"FAILED {len(errors)} error(s), {len(warns)} warning(s)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
