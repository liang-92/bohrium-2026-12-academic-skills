#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_demo_pdf.py — 生成示例用的合成 PDF（不是真实论文，仅用于演示能力）。

覆盖四类边界：
  1) 双栏阅读顺序（同基线的左右栏不能串行）
  2) 带合并单元格的无线框/有线框表（表头首格 colspan=2）
  3) 带编号的独立公式行 (1)
  4) 第二页为纯图像扫描页（无文字层，触发 OCR 或明确降级）

用法：
  python scripts/make_demo_pdf.py --out examples/demo.pdf
  python scripts/make_demo_pdf.py --single-out examples/single_column.pdf
"""

import argparse
import os
import textwrap

import pymupdf

W, H = 595, 842
LEFT, RIGHT, COL_W = 50, 307, 238


def wrap(text, width=46):
    return textwrap.wrap(text, width=width)


def put(page, x, y, text, size=10, font="helv"):
    page.insert_text((x, y), text, fontname=font, fontsize=size, color=(0, 0, 0))


def column(page, x, y, paras, width=46, leading=13):
    for p in paras:
        for line in wrap(p, width):
            if y > H - 70:
                return y
            put(page, x, y, line, 10)
            y += leading
        y += 5
    return y


def demo_page1(page):
    put(page, 50, 52, "EXAMPLE — A Synthetic Two-Column Demo Document", 16, "hebo")
    put(page, 50, 72, "A. Example, B. Sample, C. Demo", 9)
    put(page, 50, 84, "Example Institute of Document Engineering", 8)
    put(page, 50, 104, "Abstract", 11, "hebo")
    y = column(page, LEFT, 120, [
        "This synthetic document exists only to exercise the parser: two columns, a ruled table "
        "with a merged header cell, one numbered equation, and a scanned second page without any "
        "text layer. It is not a real paper and must never be cited as evidence.",
    ], width=34)
    put(page, 50, y + 12, "1 Introduction", 11, "hebo")
    column(page, LEFT, y + 30, [
        "Reading order in a two-column layout must follow the left column to its bottom before "
        "jumping to the right column. A naive top-to-bottom sort interleaves the two columns and "
        "destroys every sentence that spans a line break.",
        "The demo therefore repeats long paragraphs on both sides so that any column mix-up is "
        "immediately visible in body.md.",
    ], width=34)
    column(page, RIGHT, 120, [
        "The right column continues the argument. Numbers such as 12.3%, 19.2% and 30.1% are "
        "placed here so that a table reader can check whether values leaked into prose.",
        "Equation (1) is a display formula and must be extracted with its number:",
    ], width=34)
    put(page, RIGHT + 40, 210, "E = m c^2      (1)", 11)
    column(page, RIGHT, 230, [
        "Below the equation sits Table 1. Its header merges the first two cells, so a correct "
        "reader must report colspan=2 for that cell and keep three logical columns.",
    ], width=34)

    # 有线框表：3 列 × 4 行（表头 + 3 行数据）；表头首格横跨前两列
    x0, x1, x2, x3 = 310, 387, 464, 538
    ys = [390, 412, 434, 456, 478]
    for y in ys:
        page.draw_line((x0, y), (x3, y), color=(0, 0, 0), width=0.8)
    for x in (x0, x1, x2, x3):
        if x == x1:
            # 表头行不画 x1 竖线，留下一个 colspan=2 的合并单元格
            page.draw_line((x, ys[1]), (x, ys[-1]), color=(0, 0, 0), width=0.8)
        else:
            page.draw_line((x, ys[0]), (x, ys[-1]), color=(0, 0, 0), width=0.8)

    rows = [("Group", None, "Value"), ("alpha", "12.3", "low"),
            ("beta", "19.2", "mid"), ("gamma", "30.1", "high")]
    for i, row in enumerate(rows):
        base = ys[i] + 14
        for j, txt in enumerate(row):
            if txt is None:
                continue
            put(page, [x0, x1, x2][j] + 4, base, txt, 9, "hebo" if i == 0 else "helv")
    put(page, x0, ys[-1] + 16, "Table 1. Example measurements (synthetic).", 8)


def demo_page2(doc):
    """第二页：先把文字画进临时页，再整页渲染成图片插入 → 无文字层。"""
    tmp = pymupdf.open()
    tp = tmp.new_page(width=W, height=H)
    put(tp, 60, 80, "EXAMPLE — Scanned page (no text layer)", 15, "hebo")
    y = 120
    for line in wrap(
        "This page is an image on purpose. The parser must detect that there is no text layer, "
        "either OCR it or say clearly that it cannot read it. It must never invent characters "
        "that are not visible in the pixels.", 80):
        put(tp, 60, y, line, 11)
        y += 16
    put(tp, 60, y + 20, "Table 2. A tiny table inside the scan.", 9, "hebo")
    put(tp, 60, y + 55, "Step        Onset (K)        Loss (%)", 10, "hebo")
    put(tp, 60, y + 75, "1           421              12.3", 10)
    put(tp, 60, y + 95, "2           693              19.2", 10)
    pix = tp.get_pixmap(dpi=150)
    page = doc.new_page(width=W, height=H)
    page.insert_image(page.rect, pixmap=pix)
    tmp.close()


def single_column_demo(path):
    """单栏对照样例：与 demo.pdf 的双栏页对照，验证阅读顺序不会被误切。"""
    doc = pymupdf.open()
    page = doc.new_page(width=W, height=H)
    put(page, 50, 52, "EXAMPLE — A Synthetic Single-Column Document", 16, "hebo")
    put(page, 50, 74, "A. Example, B. Sample", 9)
    put(page, 50, 104, "Abstract", 11, "hebo")
    y = column(page, 50, 120, [
        "This one-column page is the control case for the two-column demo. Every line runs "
        "across the full text width, so a correct parser must keep the paragraph in reading "
        "order and must not invent a gutter where none exists.",
        "The page also contains a small table and one section heading. It is synthetic and "
        "must never be cited as a real paper.",
    ], width=78)
    put(page, 50, y + 12, "1 Method", 11, "hebo")
    y = column(page, 50, y + 30, [
        "A single-column layout should be ordered by baseline from top to bottom. Short lines "
        "at paragraph ends are still part of the preceding paragraph unless the vertical gap "
        "is larger than the normal leading.",
        "The next paragraph starts after a visible blank gap so the paragraph splitter has a "
        "positive control as well.",
    ], width=78)
    x0, x1, x2 = 50, 300, 540
    ys = [y + 24, y + 46, y + 68, y + 90]
    for yy in ys:
        page.draw_line((x0, yy), (x2, yy), color=(0, 0, 0), width=0.8)
    for xx in (x0, x1, x2):
        page.draw_line((xx, ys[0]), (xx, ys[-1]), color=(0, 0, 0), width=0.8)
    rows = [("Group", "Value"), ("alpha", "12.3"), ("beta", "19.2")]
    for i, row in enumerate(rows):
        for j, txt in enumerate(row):
            put(page, [x0, x1][j] + 4, ys[i] + 14, txt, 9, "hebo" if i == 0 else "helv")
    put(page, x0, ys[-1] + 16, "Table 1. Single-column control values (synthetic).", 8)
    doc.set_metadata({"title": "EXAMPLE synthetic single-column control", "author": "pdf-structure-parser"})
    doc.save(path, deflate=True)
    doc.close()
    print(f"written {path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join("examples", "demo.pdf"))
    ap.add_argument("--single-out", default=None)
    args = ap.parse_args()
    if args.single_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.single_out)), exist_ok=True)
        single_column_demo(args.single_out)
        return
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    doc = pymupdf.open()
    p1 = doc.new_page(width=W, height=H)
    demo_page1(p1)
    demo_page2(doc)
    doc.set_metadata({"title": "EXAMPLE synthetic two-column demo", "author": "pdf-structure-parser"})
    doc.save(args.out, deflate=True)
    doc.close()
    print(f"written {args.out}")


if __name__ == "__main__":
    main()
