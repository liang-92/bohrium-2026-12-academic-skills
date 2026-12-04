# -*- coding: utf-8 -*-
"""pk_table.py — 表格结构重建：线框网格 / 文本对齐 / 跨页续表合并。

三种来源，逐级降级，并在结果里标明用了哪一种（不静默降级）：
1. ruled_grid      ：有横竖线，按线段重建网格与 rowspan/colspan
2. ruled_rows      ：只有横线（学术论文常见），按横线定行、按文字对齐定列
3. aligned_cells   ：完全没有线，按单元格 x 对齐聚类（短单元格 + 行距规则约束）
"""

import re
from collections import defaultdict

import pk_text as T

CAPTION_RE = re.compile(
    r"^(?:table|tab\.|表)\s*([0-9]+(?:\.[0-9]+)?|[IVXLC]+)\s*(?:\((?:continued|cont\.)\))?\s*[\.\:：]\s*(.*)$",
    re.I)
CONT_RE = re.compile(r"(?:continued|cont\.|续上表|续表)", re.I)


def _clean(s):
    return T.norm_space(s)


def caption_spacing(text):
    """统一 'Table 1.Onset' → 'Table 1. Onset'；不改题注正文。"""
    t = _clean(text)
    return re.sub(r"^(Table|Tab\.|Figure)\s*([0-9]+(?:\.[0-9]+)?|[IVXLC]+)\.\s*",
                  lambda m: f"{m.group(1)} {m.group(2)}. ", t, flags=re.I)


def caption_table_no(text):
    m = CAPTION_RE.match(_clean(text))
    if not m:
        return None
    return m.group(1)


def is_table_caption(text):
    t = _clean(text)
    if len(t) > 220:
        return False
    m = CAPTION_RE.match(t)
    if not m:
        return False
    return True


# ------------------------------------------------------------------ 线框表格

def _segments(drawings):
    hs, vs = [], []
    for d in drawings or []:
        for it in d.get("items", []):
            kind = it[0]
            if kind == "l":
                p, q = it[1], it[2]
                if abs(p.y - q.y) <= 1.2 and abs(p.x - q.x) > 1.5:
                    hs.append([min(p.x, q.x), max(p.x, q.x), (p.y + q.y) / 2.0])
                elif abs(p.x - q.x) <= 1.2 and abs(p.y - q.y) > 1.5:
                    vs.append([min(p.y, q.y), max(p.y, q.y), (p.x + q.x) / 2.0])
            elif kind == "re":
                r = it[1]
                hs.append([r.x0, r.x1, r.y0])
                hs.append([r.x0, r.x1, r.y1])
                vs.append([r.y0, r.y1, r.x0])
                vs.append([r.y0, r.y1, r.x1])
            elif kind == "qu":
                q = it[1]
                pts = [q.ul, q.ur, q.ll, q.lr]
                for a, b in ((0, 1), (2, 3), (0, 2), (1, 3)):
                    p, r = pts[a], pts[b]
                    if abs(p.y - r.y) <= 1.2 and abs(p.x - r.x) > 1.5:
                        hs.append([min(p.x, r.x), max(p.x, r.x), (p.y + r.y) / 2.0])
                    elif abs(p.x - r.x) <= 1.2 and abs(p.y - r.y) > 1.5:
                        vs.append([min(p.y, r.y), max(p.y, r.y), (p.x + r.x) / 2.0])
    return hs, vs


def _cluster(segs, tol=1.6):
    out = []
    for a, b, c in sorted(segs, key=lambda s: s[2]):
        if out and abs(out[-1]["c"] - c) <= tol:
            out[-1]["a"] = min(out[-1]["a"], a)
            out[-1]["b"] = max(out[-1]["b"], b)
            out[-1]["n"] += 1
        else:
            out.append({"a": a, "b": b, "c": c, "n": 1})
    return out


def _has_v(vlines, x, y0, y1):
    for v in vlines:
        if abs(v["c"] - x) <= 2.0 and v["a"] <= y0 + 2 and v["b"] >= y1 - 2:
            return True
    return False


def _has_h(hlines, y, x0, x1):
    for h in hlines:
        if abs(h["c"] - y) <= 2.0 and h["a"] <= x0 + 2 and h["b"] >= x1 - 2:
            return True
    return False


def ruled_grids(page, drawings, page_rect, min_w=40, min_h=20):
    """找有线框的表格区域，返回含 xs/ys/grid 的候选。"""
    hs, vs = _segments(drawings)
    if len(hs) < 2:
        return []
    hc = _cluster(hs, 2.0)
    vc = _cluster(vs, 2.0)
    # 横向线段按 x 范围分组：x 重叠 >= 60% 且纵向相邻，视为同一张表。
    # 不能只看 x：上下两张同宽表若中间隔了正文，仍会被并成一张大表。
    groups = []
    for h in sorted(hc, key=lambda s: (s["c"], s["a"])):
        placed = None
        for g in groups:
            inter = min(g["x1"], h["b"]) - max(g["x0"], h["a"])
            span = max(1.0, min(g["x1"] - g["x0"], h["b"] - h["a"]))
            gaps = [b - a for a, b in zip(g["ys"], g["ys"][1:]) if b > a]
            med = T._median(gaps, 20.0) if gaps else 20.0
            gap_limit = max(30.0, 2.6 * med)
            # 表内跨过较大行距时，通常有贯穿该段的外框竖线；用它把同一张表
            # 与“上下两张同宽但彼此独立的表”区分开。
            if any(v["a"] <= g["last_y"] + 2 and v["b"] >= h["c"] - 2
                   and g["x0"] - 2 <= v["c"] <= g["x1"] + 2 for v in vc):
                gap_limit = max(gap_limit, 120.0)
            if inter / span >= 0.6 and h["c"] - g["last_y"] <= gap_limit:
                placed = g
                break
        if placed:
            placed["ys"].append(h["c"])
            placed["x0"] = min(placed["x0"], h["a"])
            placed["x1"] = max(placed["x1"], h["b"])
            placed["last_y"] = h["c"]
        else:
            groups.append({"x0": h["a"], "x1": h["b"], "ys": [h["c"]],
                           "last_y": h["c"]})

    grids = []
    for g in groups:
        ys = sorted(g["ys"])
        if len(ys) < 2:
            continue
        bbox = [g["x0"], ys[0], g["x1"], ys[-1]]
        if bbox[2] - bbox[0] < min_w or bbox[3] - bbox[1] < min_h:
            continue
        # 竖线不必贯穿整张表：合并表头会让内部分隔线只出现在数据行。
        # 只要与表格区域有足够重叠，就把它当作候选列边界；逐行是否真有线
        # 交给 grid_cells 的 _has_v 判断，从而得到 colspan。
        table_h = max(1.0, bbox[3] - bbox[1])
        xs = sorted({round(v["c"], 1) for v in vc
                     if bbox[0] - 2 <= v["c"] <= bbox[2] + 2
                     and min(v["b"], bbox[3]) - max(v["a"], bbox[1]) >= 0.2 * table_h})
        grids.append({"bbox": [round(v, 2) for v in bbox], "ys": ys, "xs": xs,
                      "hlines": hc, "vlines": vc, "page": page})
    return grids


def grid_cells(grid):
    """由网格线生成单元格（含合并）。xs/ys 可能缺失（只有横线）。"""
    xs, ys = grid["xs"], grid["ys"]
    nr, nc = len(ys) - 1, len(xs) - 1
    if nr < 1 or nc < 1:
        return [], 0, 0
    parent = list(range(nr * nc))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for r in range(nr):
        for c in range(nc):
            i = r * nc + c
            if c + 1 < nc and not _has_v(grid["vlines"], xs[c + 1], ys[r], ys[r + 1]):
                union(i, i + 1)
            if r + 1 < nr and not _has_h(grid["hlines"], ys[r + 1], xs[c], xs[c + 1]):
                union(i, i + nc)
    comps = defaultdict(list)
    for r in range(nr):
        for c in range(nc):
            comps[find(r * nc + c)].append((r, c))
    cells = []
    for comp in comps.values():
        rs = [p[0] for p in comp]
        cs = [p[1] for p in comp]
        r0, c0 = min(rs), min(cs)
        cells.append({"row": r0, "col": c0,
                      "rowspan": max(rs) - r0 + 1, "colspan": max(cs) - c0 + 1,
                      "bbox": [xs[c0], ys[r0], xs[max(cs) + 1], ys[max(rs) + 1]],
                      "text": ""})
    cells.sort(key=lambda x: (x["row"], x["col"]))
    return cells, nr, nc


# ------------------------------------------------------------------ 文本对齐表格

def _row_groups(spans, tol=1.8):
    rows = []
    for sp in sorted(spans, key=lambda s: (s["origin"][1], s["x0"])):
        if rows and abs(rows[-1]["y"] - sp["origin"][1]) <= tol:
            rows[-1]["spans"].append(sp)
        else:
            rows.append({"y": sp["origin"][1], "spans": [sp]})
    return rows


def _merge_cells(spans_row, size):
    items = sorted(spans_row, key=lambda s: s["x0"])
    cells = [[items[0]]]
    for prev, cur in zip(items, items[1:]):
        if cur["x0"] - prev["x1"] <= max(4.0, 0.45 * size):
            cells[-1].append(cur)
        else:
            cells.append([cur])
    out = []
    for c in cells:
        out.append({"text": _clean(" ".join(s["text"] for s in c)),
                    "x0": min(s["x0"] for s in c), "x1": max(s["x1"] for s in c),
                    "size": T._weighted_size(c)})
    return out


def _merge_anchors(xs, tol=4.0):
    out = []
    for x in sorted(xs):
        if out and x - out[-1] <= tol:
            out[-1] = (out[-1] + x) / 2.0
        else:
            out.append(x)
    return out


def aligned_tables(page_no, spans, exclude=(), min_rows=3, y_window=620, max_skip_rows=3):
    """无线框表格：以“列锚点”（单元格左边界）定列，而不是按间距合并单元格。

    - 两列正文同一基线也会被聚成一行（2 个长单元格），靠“短单元格占比”过滤；
    - 行之间允许跳过若干不匹配的行，表格与参考文献混排时仍可识别；
    - 结果 confidence 固定 0.62，并在 run.py 里写入 uncertainty，提示需抽查列归属。
    """
    if not spans:
        return []
    rows = []
    for rg in _row_groups(spans):
        rows.append({"y": rg["y"], "spans": rg["spans"],
                     "y0": min(s["y0"] for s in rg["spans"]),
                     "y1": max(s["y1"] for s in rg["spans"])})
    tables = []
    used = set()
    for i, seed in enumerate(rows):
        if i in used:
            continue
        if len(seed["spans"]) < 2:
            continue
        box = [seed["spans"][0]["x0"], seed["y0"], seed["spans"][-1]["x1"], seed["y1"]]
        if any(T.bbox_overlap_ratio(box, ex) > 0.7 for ex in exclude):
            continue
        anchors = _merge_anchors([round(s["x0"], 1) for s in seed["spans"]])
        if len(anchors) < 2:
            continue
        matched = [i]
        skipped = 0
        j = i + 1
        while j < len(rows) and rows[j]["y"] - seed["y"] <= y_window:
            sp = rows[j]["spans"]
            ok = len(sp) >= 2 and all(any(abs(s["x0"] - a) <= 8.0 for a in anchors) for s in sp)
            if ok:
                matched.append(j)
                skipped = 0
            else:
                skipped += 1
                if skipped > max_skip_rows:
                    break
            j += 1
        if len(matched) < min_rows:
            continue

        cells_by_row = []
        for ri in matched:
            buckets = [[] for _ in anchors]
            for s in rows[ri]["spans"]:
                k = min(range(len(anchors)), key=lambda q: abs(anchors[q] - s["x0"]))
                if abs(anchors[k] - s["x0"]) <= 12.0:
                    buckets[k].append(s)
            cells = []
            for b in buckets:
                if not b:
                    cells.append(None)
                    continue
                cells.append({"text": _clean(" ".join(x["text"] for x in sorted(b, key=lambda z: z["x0"]))),
                              "x0": min(x["x0"] for x in b), "x1": max(x["x1"] for x in b),
                              "size": T._weighted_size(b)})
            cells_by_row.append({"y": rows[ri]["y"], "y0": rows[ri]["y0"], "y1": rows[ri]["y1"],
                                 "cells": cells})

        ncol = len(anchors)
        support = [sum(1 for cr in cells_by_row if cr["cells"][k] is not None) for k in range(ncol)]
        keep = [k for k in range(ncol) if support[k] >= 1]
        # 至少要有一列在两行以上出现，避免把偶然同基线的两段文字当成单元格
        if len([k for k in keep if support[k] >= 2]) < 2:
            continue
        packed = [[(cr["cells"][k]["text"] if k < len(cr["cells"]) and cr["cells"][k] else "")
                   for k in keep] for cr in cells_by_row]
        letterish = sum(1 for row in packed for c in row
                        if len(c) > 26 or c.endswith((".", ",", ";")))
        numericish = sum(1 for row in packed for c in row
                         if re.match(r"^[\d\.\,\-\+\%\(\)\s:]+$", c))
        total = max(1, len(packed) * len(keep))
        if letterish / total > 0.45:
            continue
        if numericish / total < 0.30 and len(packed) < 4:
            continue
        pitches = [b["y"] - a["y"] for a, b in zip(cells_by_row, cells_by_row[1:])]
        if pitches:
            med = T._median(pitches, 0)
            if med <= 0 or med > 3.4 * max(8.0, cells_by_row[0]["cells"][0]["size"]):
                continue

        cells = []
        for ri, cr in enumerate(cells_by_row):
            for ci, k in enumerate(keep):
                c = cr["cells"][k] if k < len(cr["cells"]) else None
                if not c:
                    # 该行该列没有检出文字：保留结构位置，bbox 置空（不估算坐标）
                    cells.append({"row": ri, "col": ci, "rowspan": 1, "colspan": 1,
                                  "bbox": None, "text": ""})
                    continue
                cells.append({"row": ri, "col": ci, "rowspan": 1, "colspan": 1,
                              "bbox": [round(c["x0"], 2), round(cr["y0"], 2),
                                       round(c["x1"], 2), round(cr["y1"], 2)],
                              "text": c["text"]})
        got_boxes = [c["bbox"] for c in cells if c.get("bbox")]
        bbox = [min(b[0] for b in got_boxes), min(b[1] for b in got_boxes),
                max(b[2] for b in got_boxes), max(b[3] for b in got_boxes)]
        tables.append({
            "page": page_no,
            "bbox": [round(v, 2) for v in bbox],
            "n_rows": len(cells_by_row), "n_cols": len(keep),
            "cells": cells,
            "detection": "aligned_cells",
            "confidence": 0.62,
            "col_x": [round(anchors[k], 1) for k in keep],
        })
        for ri in matched:
            used.add(ri)
        i = matched[-1]
    return tables


# ------------------------------------------------------------------ 组装

def assign_cell_texts(table, spans, page_no):
    """把 span 文本填进表格单元格（含合并单元格）。

    只接受“单元格尺寸”的 span：横跨整行/跨列的长行（例如与表格混排的参考文献行）
    不写入单元格，交给正文流，避免把外部文本塞进表里。
    返回被真正接收的 span 下标集合，供正文消费逻辑精确复用。
    """
    table_w = max(1.0, table["bbox"][2] - table["bbox"][0])
    used = set()
    for cell in table["cells"]:
        b = cell.get("bbox")
        if not b:
            continue
        cw = max(1.0, b[2] - b[0])
        got = []
        for idx, sp in enumerate(spans):
            cx = (sp["x0"] + sp["x1"]) / 2
            cy = (sp["y0"] + sp["y1"]) / 2
            if not (b[0] - 1.5 <= cx <= b[2] + 1.5 and b[1] - 1.5 <= cy <= b[3] + 1.5):
                continue
            if (sp["x1"] - sp["x0"]) > max(2.2 * cw, 0.75 * table_w):
                continue
            if sp["x1"] > b[2] + 6 and sp["x0"] < b[2] - 0.4 * cw:
                continue
            got.append(sp)
            used.add(idx)
        if got:
            lines = []
            for line in T.build_lines(got):
                lines.append(line["text"])
            cell["text"] = _clean(" ".join(lines))
    return used


def consume_span_set(tables, spans, used_by_table=None):
    """返回被表格占用的 span 下标集合。

    used_by_table 用 ``id(table) -> set`` 传入 assign_cell_texts 的精确结果；
    未提供时按“中心落在格内”估计，仅作兼容旧调用的兜底。
    """
    if used_by_table is not None:
        used = set()
        for t in tables:
            used |= set(used_by_table.get(id(t)) or ())
        return used
    used = set()
    for t in tables:
        for cell in t["cells"]:
            b = cell["bbox"]
            if not b:
                continue
            for i, sp in enumerate(spans):
                cx = (sp["x0"] + sp["x1"]) / 2
                cy = (sp["y0"] + sp["y1"]) / 2
                if b[0] - 1 <= cx <= b[2] + 1 and b[1] - 1 <= cy <= b[3] + 1:
                    used.add(i)
    return used


def attach_captions(tables, lines, page_no):
    """在表格上方/下方 45pt 内找 "Table N" 题注。"""
    for t in tables:
        best = None
        for ln in lines:
            if not is_table_caption(ln["text"]):
                continue
            dy = t["bbox"][1] - ln["y1"]
            if -6 <= dy <= 46 or (-8 <= ln["y0"] - t["bbox"][3] <= 40):
                score = abs(dy)
                if best is None or score < best[0]:
                    best = (score, ln)
        if best:
            t["caption"] = caption_spacing(best[1]["text"])
            t["caption_block"] = best[1].get("block_id")
            t["caption_bbox"] = [best[1]["x0"], best[1]["y0"], best[1]["x1"], best[1]["y1"]]
            t["table_no"] = caption_table_no(best[1]["text"])
    return tables


def merge_continuations(tables):
    """跨页续表：表号相同，或几何上“上页表到底部、下页表从顶部起且列位置一致” → 合并为一张表。

    合并时若续页首行与首页表头逐字相同（重复表头），丢弃续页表头，不当作数据行。
    """
    ordered = sorted(tables, key=lambda t: (t["page"], t["bbox"][1]))
    merges = []
    for i, base in enumerate(ordered):
        if base.get("_merged_into"):
            continue
        for extra in ordered[i + 1:]:
            if extra.get("_merged_into"):
                continue
            if extra["page"] - base["page"] > 2:
                continue
            if base["n_cols"] != extra["n_cols"]:
                continue
            bx = base.get("col_x") or [_cell_x(base, c) for c in range(base["n_cols"])]
            ex = extra.get("col_x") or [_cell_x(extra, c) for c in range(extra["n_cols"])]
            if not bx or not ex or any(abs(a - b) > 6.5 for a, b in zip(bx, ex)):
                continue
            same_no = base.get("table_no") and extra.get("table_no") \
                and str(base["table_no"]) == str(extra["table_no"])
            continued = CONT_RE.search(extra.get("caption") or "") is not None
            geom = (extra["bbox"][1] < 0.40 * float(extra.get("page_height") or 842)
                    and base["bbox"][3] > 0.52 * float(base.get("page_height") or 842))
            if not (same_no or continued or geom):
                continue
            rows0 = [[c["text"] for c in row_cells(base, r)] for r in range(base["n_rows"])]
            rows1 = [[c["text"] for c in row_cells(extra, r)] for r in range(extra["n_rows"])]
            start = 0
            if rows1 and _row_equal(rows1[0], rows0[0]):
                start = 1
            for ri in range(start, extra["n_rows"]):
                new_row = base["n_rows"]
                for cell in row_cells(extra, ri):
                    base["cells"].append({"row": new_row, "col": cell["col"],
                                          "rowspan": cell["rowspan"], "colspan": cell["colspan"],
                                          "bbox": cell["bbox"], "text": cell["text"],
                                          "source_page": extra["page"]})
                base["n_rows"] += 1
            base.setdefault("parts", []).append({"page": extra["page"], "bbox": extra["bbox"],
                                                 "rows_added": extra["n_rows"] - start,
                                                 "header_repeat_dropped": start == 1})
            base.setdefault("pages", [base["page"]]).append(extra["page"])
            extra["_merged_into"] = base.get("table_no") or base["table_id"]
            merges.append({"base": base["table_id"], "extra": extra["table_id"], "page": extra["page"],
                           "extra_caption": extra.get("caption"),
                           "extra_table_no": extra.get("table_no")})
    out = [t for t in ordered if not t.get("_merged_into")]
    for t in out:
        t["merge_log"] = [m for m in merges if m["base"] == t["table_id"]]
    return out


def _cell_x(table, col):
    for c in table["cells"]:
        if c["col"] == col and c["row"] == 0 and c.get("bbox"):
            return c["bbox"][0]
    return None


def _row_equal(a, b):
    if len(a) != len(b):
        return False
    return all(T.norm_key(x) == T.norm_key(y) for x, y in zip(a, b))


def row_cells(table, row):
    cells = [c for c in table["cells"] if c["row"] == row and c["colspan"] == 1]
    cells.sort(key=lambda c: c["col"])
    return cells


def table_matrix(table):
    """把 cells 展开成 n_rows × n_cols 的文本矩阵（合并单元格在左上角保留文本，其余留空）。"""
    mat = [["" for _ in range(table["n_cols"])] for _ in range(table["n_rows"])]
    for c in table["cells"]:
        r, col = c["row"], c["col"]
        if 0 <= r < table["n_rows"] and 0 <= col < table["n_cols"]:
            mat[r][col] = c.get("text", "")
    return mat


def to_markdown(table):
    mat = table_matrix(table)
    if not mat:
        return ""
    esc = lambda s: (s or "").replace("|", "\\|")
    lines = []
    merged = [c for c in table.get("cells") or []
              if c.get("rowspan", 1) > 1 or c.get("colspan", 1) > 1]
    if merged:
        desc = "; ".join(
            f"row={c.get('row')} col={c.get('col')} rowspan={c.get('rowspan', 1)} "
            f"colspan={c.get('colspan', 1)} text={c.get('text', '')!r}"
            for c in merged)
        lines.append(f"> 合并单元格：{desc}；Markdown 不表达 colspan，完整网格见 html")
    lines += ["| " + " | ".join(esc(c) for c in mat[0]) + " |",
              "| " + " | ".join("---" for _ in mat[0]) + " |"]
    for row in mat[1:]:
        lines.append("| " + " | ".join(esc(c) for c in row) + " |")
    return "\n".join(lines)


def to_html(table):
    if not table["cells"]:
        return ""
    mat = table_matrix(table)
    out = ["<table>"]
    for r, row in enumerate(mat):
        out.append("<tr>")
        for c, text in enumerate(row):
            cell = next((x for x in table["cells"] if x["row"] == r and x["col"] == c), None)
            if cell is None:
                continue  # 被左上角单元格跨占，不重复输出
            attrs = ""
            if cell.get("rowspan", 1) > 1:
                attrs += f' rowspan="{cell["rowspan"]}"'
            if cell.get("colspan", 1) > 1:
                attrs += f' colspan="{cell["colspan"]}"'
            tag = "th" if r == 0 else "td"
            out.append(f"<{tag}{attrs}>{_html_escape(text)}</{tag}>")
        out.append("</tr>")
    out.append("</table>")
    return "\n".join(out)


def to_csv(table):
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    for row in table_matrix(table):
        w.writerow(row)
    return buf.getvalue()


def _html_escape(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
