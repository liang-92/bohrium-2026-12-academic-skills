#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run.py — 文献文档解析入口：一次跑完解析、校验、契约填充与必需产物。

用法：
  python run.py --probe
  python run.py --input /input --out /app/output
  python run.py --input /input --out /app/output --fill /app/output/fill.json
  python run.py --pdf paper.pdf --out ./out --pages 1-6 --no-ocr
"""

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pk_text as T
import pk_table as TB
import pk_sem as S

VERSION = "1.0.0"
BACKENDS = ("pymupdf", "pdfplumber", "pdftotext")


# ------------------------------------------------------------------ 工具

def log(msg):
    print(str(msg), flush=True)


def sha256_file(path, limit=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def which(exe):
    return shutil.which(exe)


def probe():
    info = {"python": sys.version.split()[0], "backends": {}, "ocr": {}, "version": VERSION}
    try:
        import pymupdf
        info["backends"]["pymupdf"] = getattr(pymupdf, "__version__", "?")
    except Exception:
        try:
            import fitz  # noqa
            info["backends"]["pymupdf"] = "fitz"
        except Exception:
            info["backends"]["pymupdf"] = None
    try:
        import pdfplumber
        info["backends"]["pdfplumber"] = getattr(pdfplumber, "__version__", "?")
    except Exception:
        info["backends"]["pdfplumber"] = None
    info["backends"]["pdftotext"] = which("pdftotext")
    info["backends"]["pdftoppm"] = which("pdftoppm")
    for name in ("tesseract", "rapidocr_onnxruntime", "easyocr", "paddleocr"):
        if name == "tesseract":
            info["ocr"][name] = which(name)
        else:
            try:
                __import__(name)
                info["ocr"][name] = "python-module"
            except Exception:
                info["ocr"][name] = None
    try:
        from PIL import Image  # noqa
        info["ocr"]["PIL"] = "yes"
    except Exception:
        info["ocr"]["PIL"] = None
    log(json.dumps(info, ensure_ascii=False, indent=2))
    return info


def read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def write_text(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def find_case_file(input_dir):
    for name in ("case.json", "case.JSON", "case.yaml"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p) and name.endswith(".json"):
            return p
    return None


def find_pdf(case, input_dir):
    keys = ("pdf", "pdf_path", "file", "path", "document", "paper")
    cands = []
    if isinstance(case, dict):
        for k, v in case.items():
            if isinstance(v, str) and v.lower().endswith(".pdf"):
                cands.append(v)
            if k in ("input_files", "files", "materials") and isinstance(v, list):
                for item in v:
                    if isinstance(item, dict):
                        for kk in ("path", "file", "name"):
                            if isinstance(item.get(kk), str) and item[kk].lower().endswith(".pdf"):
                                cands.append(item[kk])
                    if isinstance(item, str) and item.lower().endswith(".pdf"):
                        cands.append(item)
        for k in keys:
            v = case.get(k)
            if isinstance(v, str) and v.lower().endswith(".pdf"):
                cands.append(v)
    if cands:
        for c in cands:
            for base in (os.path.dirname(case.get("_path", "") or ""), input_dir, os.getcwd()):
                p = c if os.path.isabs(c) else os.path.join(base, c)
                if os.path.exists(p):
                    return os.path.abspath(p)
    pdfs = sorted(glob.glob(os.path.join(input_dir, "**", "*.pdf"), recursive=True))
    return pdfs[0] if pdfs else None


# ------------------------------------------------------------------ 页面解析

def page_rect(page):
    try:
        r = page.rect
        return {"width": round(float(r.width), 2), "height": round(float(r.height), 2)}
    except Exception:
        return {"width": 0, "height": 0}


def extract_page(backend, doc_or_path, pno):
    """返回 (spans, drawings, page_obj or None, raw_text)。"""
    if backend in ("pymupdf",):
        page = doc_or_path[pno]
        spans = T.spans_from_pymupdf(page)
        raw = page.get_text("text") or ""
        try:
            drawings = page.get_drawings()
        except Exception:
            drawings = []
        return spans, drawings, page, raw
    if backend == "pdfplumber":
        page = doc_or_path.pages[pno]
        spans = T.spans_from_pdfplumber(page)
        raw = page.extract_text() or ""
        drawings = _pdfplumber_drawings(page)
        return spans, drawings, page, raw
    raise RuntimeError("unsupported backend")


def _pdfplumber_drawings(page):
    out = []
    try:
        for ln in page.lines:
            out.append({"items": [("l", _P(ln["x0"], ln["top"]), _P(ln["x1"], ln["bottom"]))],
                        "rect": _R(ln["x0"], ln["top"], ln["x1"], ln["bottom"])})
        for r in page.rects:
            out.append({"items": [("re", _R(r["x0"], r["top"], r["x1"], r["bottom"]))],
                        "rect": _R(r["x0"], r["top"], r["x1"], r["bottom"])})
    except Exception:
        pass
    return out


class _P:
    __slots__ = ("x", "y")

    def __init__(self, x, y):
        self.x, self.y = x, y


class _R:
    __slots__ = ("x0", "y0", "x1", "y1")

    def __init__(self, x0, y0, x1, y1):
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1

    @property
    def width(self):
        return self.x1 - self.x0

    @property
    def height(self):
        return self.y1 - self.y0


def pdftotext_page_text(pdf_path, pno):
    exe = which("pdftotext")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "-f", str(pno + 1), "-l", str(pno + 1), "-layout", pdf_path, "-"],
                             capture_output=True, timeout=30)
        if out.returncode != 0:
            return None
        return out.stdout.decode("utf-8", errors="replace")
    except Exception:
        return None


_RAPID_ENGINE = None


def _rapid_engine():
    global _RAPID_ENGINE
    if _RAPID_ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR
        _RAPID_ENGINE = RapidOCR()
    return _RAPID_ENGINE


def ocr_page(page, dpi=300, lang=None):
    """本机 OCR，返回 {text, engine, confidence, blocks} 或 {error}。

    后端顺序：tesseract（若已安装）→ rapidocr_onnxruntime（纯 Python，无需系统二进制）。
    两条路径都把坐标换算回 PDF 点（pt），供后续和文字层同一套版面逻辑处理。
    """
    try:
        from PIL import Image
    except Exception:
        return {"error": "PIL_unavailable"}
    try:
        pix = page.get_pixmap(dpi=dpi)
    except Exception as e:
        return {"error": f"render_failed:{e}"}
    rect = page.rect
    scale = rect.width / pix.width if pix.width else 1.0
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    errors = []

    # 1) tesseract（系统装了二进制才走）
    if which("tesseract"):
        try:
            import pytesseract
            data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT,
                                             lang=lang or "eng", config="--psm 3")
            words, confs = [], []
            s72 = 72.0 / dpi
            for i, txt in enumerate(data["text"]):
                if not str(txt).strip():
                    continue
                c = float(data["conf"][i])
                if c < 0:
                    continue
                words.append({"text": txt, "x0": data["left"][i] * s72, "y0": data["top"][i] * s72,
                              "x1": (data["left"][i] + data["width"][i]) * s72,
                              "y1": (data["top"][i] + data["height"][i]) * s72, "conf": c})
                confs.append(c)
            lines = _ocr_words_to_lines(words)
            for l in lines:
                l["size"] = max(6.0, (l["y1"] - l["y0"]) * 0.78)
                l["conf"] = l.get("conf", 90)
            return {"text": "\n".join(l["text"] for l in lines), "engine": "tesseract",
                    "confidence": round(sum(confs) / max(1, len(confs)) / 100, 3), "blocks": lines}
        except Exception as e:
            errors.append(f"pytesseract_failed:{e}")
    else:
        errors.append("tesseract_not_installed")

    # 2) rapidocr（pip 包，自带轻量模型）
    try:
        import numpy as np
        engine = _rapid_engine()
        res, _ = engine(np.array(img))
        lines, confs = [], []
        for box, txt, score in (res or []):
            if not str(txt).strip():
                continue
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            lines.append({"text": str(txt).strip(),
                          "x0": min(xs) * scale, "y0": min(ys) * scale,
                          "x1": max(xs) * scale, "y1": max(ys) * scale,
                          "size": max(6.0, (max(ys) - min(ys)) * scale * 0.78),
                          "conf": round(float(score) * 100, 1)})
            confs.append(float(score))
        if lines:
            return {"text": "\n".join(l["text"] for l in lines), "engine": "rapidocr",
                    "confidence": round(sum(confs) / len(confs), 3), "blocks": lines}
        errors.append("rapidocr_empty")
    except Exception as e:
        errors.append(f"rapidocr_failed:{e}")
    return {"error": "; ".join(errors) or "ocr_unavailable"}


def _ocr_spans(lines):
    """把 OCR 行转成和文字层一致的 span 结构，交给同一套版面逻辑。"""
    spans = []
    for l in lines:
        spans.append({"text": l["text"], "x0": round(l["x0"], 2), "y0": round(l["y0"], 2),
                      "x1": round(l["x1"], 2), "y1": round(l["y1"], 2),
                      "size": round(l.get("size") or 9.0, 2),
                      "font": "OCR", "flags": 0, "ocr_conf": l.get("conf"),
                      "origin": (round(l["x0"], 2), round(l["y1"], 2))})
    return spans


def _ocr_words_to_lines(words):
    rows = {}
    for w in words:
        key = round(w["y0"] / 8)
        rows.setdefault(key, []).append(w)
    lines = []
    for key in sorted(rows):
        ws = sorted(rows[key], key=lambda x: x["x0"])
        text = T.norm_space(" ".join(x["text"] for x in ws))
        if not text:
            continue
        lines.append({"text": text,
                      "x0": min(x["x0"] for x in ws), "y0": min(x["y0"] for x in ws),
                      "y1": max(x["y1"] for x in ws), "x1": max(x["x1"] for x in ws),
                      "size": max(6.0, (max(x["y1"] for x in ws) - min(x["y0"] for x in ws))),
                      "confidence": round(sum(x["conf"] for x in ws) / len(ws) / 100, 3)})
    return lines


# ------------------------------------------------------------------ 主流程

def parse_document(pdf_path, backend, page_filter=None, no_ocr=False, ocr_lang=None):
    info = {"backend": backend, "pages": [], "encrypted": False, "error": None}
    doc = None
    if backend == "pymupdf":
        try:
            import pymupdf
        except Exception:
            import fitz as pymupdf
        doc = pymupdf.open(pdf_path)
    elif backend == "pdfplumber":
        import pdfplumber
        doc = pdfplumber.open(pdf_path)
    else:
        doc = None

    try:
        if backend in ("pymupdf", "pdfplumber"):
            info["encrypted"] = bool(getattr(doc, "is_encrypted", False) or getattr(doc, "needs_pass", False))
            if info["encrypted"] and getattr(doc, "needs_pass", False):
                info["error"] = "encrypted_pdf_requires_password"
                info["page_count"] = 0
                return info
            n = len(doc)
        else:
            n = _poppler_page_count(pdf_path)
        info["page_count"] = n
        targets = list(range(n))
        if page_filter:
            targets = [p for p in targets if p in page_filter]
        for pno in targets:
            t0 = time.time()
            try:
                if backend in ("pymupdf", "pdfplumber"):
                    spans, drawings, page, raw = extract_page(backend, doc, pno)
                    rect = page_rect(page)
                else:
                    spans = _pdftotext_spans(pdf_path, pno)
                    drawings, page, raw = [], None, _join_spans_text(spans)
                    rect = _poppler_page_size(pdf_path, pno)
            except Exception as e:
                info["pages"].append({"page": pno + 1, "rect": {"width": 0, "height": 0},
                                      "spans": [], "drawings": [], "raw": "", "error": str(e)})
                continue
            meta = {"page": pno + 1, "rect": rect, "spans": spans,
                    "drawings": drawings, "raw": raw, "page_obj": page,
                    "parse_seconds": round(time.time() - t0, 2)}
            # 无文字层但页面有图 → 当场 OCR，产出与文字层同构的 span，后续共用同一套版面逻辑
            if not raw.strip() and page is not None and not no_ocr:
                try:
                    has_img = bool(page.get_images(full=True))
                except Exception:
                    has_img = False
                if has_img:
                    ocr = ocr_page(page, dpi=300, lang=ocr_lang)
                    meta["_ocr"] = {"ocr_attempted": True, "ocr_engine": ocr.get("engine"),
                                    "ocr_confidence": ocr.get("confidence"),
                                    "ocr_error": ocr.get("error"),
                                    "ocr_used": bool(ocr.get("text")),
                                    "no_text_layer": True,
                                    "ocr_lines": len(ocr.get("blocks") or [])}
                    if ocr.get("text"):
                        meta["spans"] = _ocr_spans(ocr["blocks"])
                        meta["raw"] = ocr["text"]
            info["pages"].append(meta)
    finally:
        try:
            if backend in ("pymupdf", "pdfplumber") and doc is not None:
                doc.close()
        except Exception:
            pass
    return info


def _poppler_page_count(pdf_path):
    exe = which("pdfinfo")
    if exe:
        try:
            out = subprocess.run([exe, pdf_path], capture_output=True, timeout=30)
            m = re.search(rb"Pages:\s+(\d+)", out.stdout)
            if m:
                return int(m.group(1))
        except Exception:
            pass
    return 0


def _poppler_page_size(pdf_path, pno):
    exe = which("pdfinfo")
    if exe:
        try:
            out = subprocess.run([exe, "-f", str(pno + 1), "-l", str(pno + 1), pdf_path],
                                 capture_output=True, timeout=30)
            m = re.search(rb"Page\s+%d size:\s+([\d.]+) x ([\d.]+)" % (pno + 1), out.stdout)
            if m:
                return {"width": float(m.group(1)), "height": float(m.group(2))}
        except Exception:
            pass
    return {"width": 595.0, "height": 842.0}


def _pdftotext_spans(pdf_path, pno):
    exe = which("pdftotext")
    if not exe:
        return []
    try:
        out = subprocess.run([exe, "-f", str(pno + 1), "-l", str(pno + 1), "-bbox-layout", pdf_path, "-"],
                             capture_output=True, timeout=30)
        return T.spans_from_pdftotext_xml(out.stdout.decode("utf-8", errors="replace"))
    except Exception:
        return []


def _join_spans_text(spans):
    return "\n".join(l["text"] for l in T.build_lines(spans))


# ------------------------------------------------------------------ 组装

def _ocr_heading_sections(blocks, ocr_pages):
    """OCR 页的保守章节恢复：只认“编号 + 常见标题词”，不按字号猜层级。"""
    pat = re.compile(
        r"(?<![\d.])(\d+(?:\.\d+){0,2})[.)]?\s+"
        r"(Introduction|Background|Related Work|Methods?|Methodology|Materials and Methods|"
        r"Results(?: and Discussion)?|Discussion|Conclusions?|References|Experimental(?: Section)?)\b",
        re.I,
    )
    out, seen = [], set()
    for b in blocks:
        if b.get("page") not in ocr_pages or b.get("role") == "heading":
            continue
        m = pat.search(b.get("text") or "")
        if not m or b["block_id"] in seen:
            continue
        seen.add(b["block_id"])
        num, word = m.group(1), m.group(2)
        level = min(3, num.count(".") + 1)
        out.append({
            "section_id": f'{b["block_id"]}-ocr-heading',
            "title": f"{num} {word.title()}",
            "level": level,
            "start_block": b["block_id"],
            "start_page": b["page"],
            "start_order": b["order"],
            "end_block": b["block_id"],
            "end_page": b["page"],
            "end_order": b["order"],
            "heading_block": b["block_id"],
            "n_blocks": 1,
            "source": "ocr_heuristic",
            "confidence": 0.55,
            "note": "OCR 编号标题恢复；未用字体层级核验",
        })
    # 每个 OCR 标题的正文延伸到下一个 OCR 标题之前；否则 body.md 会漏掉标题后的段落
    for i, s in enumerate(out):
        start = s["start_order"]
        nxt = out[i + 1]["start_order"] if i + 1 < len(out) else 10 ** 9
        cand = [b for b in blocks
                if b.get("page") == s["start_page"] and start <= (b.get("order") or 0) < nxt]
        if cand:
            end = max(cand, key=lambda b: b.get("order") or 0)
            s["end_block"] = end["block_id"]
            s["end_page"] = end["page"]
            s["end_order"] = end["order"]
            s["n_blocks"] = len(cand)
    return out


def build_result(case, case_path, pdf_path, parsed, opts):
    pages = parsed["pages"]
    blocks_all = []
    tables_all = []
    figures_all = []
    page_infos = []
    gaps = []
    uncertainties = []
    run_events = []

    # --- 跨页页眉页脚：重复模式 ---
    heads_by_page = {}
    for pg in pages:
        for ln in T.build_lines(pg["spans"]):
            heads_by_page.setdefault(pg["page"], []).append(ln)
    for pno, lines in heads_by_page.items():
        T.margin_candidates(lines, 595 if not pages else 595, 842)
    # 真实页尺寸
    for pg in pages:
        for ln in heads_by_page.get(pg["page"], []):
            ln["margin"] = ""
        T.margin_candidates(heads_by_page.get(pg["page"], []), pg["rect"]["width"], pg["rect"]["height"])
    repeat_keys = T.running_head_keys(heads_by_page)
    n_pages = max(1, len(pages))
    if n_pages >= 3:
        need = max(2, int(round(0.4 * n_pages)))
        running = {k for k, pgs in repeat_keys.items() if len(pgs) >= need}
    else:
        # 只有 1–2 页时，重复判据不够：只接受"页码行"或整页重复且含字母的页边行
        running = set()
        for k, pgs in repeat_keys.items():
            if re.match(r"^(page\s*)?#(\s*(/|of)\s*#)?$", k):
                running.add(k)
            elif len(pgs) >= n_pages and len(k) >= 6 and re.search(r"[a-z]", k):
                running.add(k)

    ref_mode = False
    for pg in pages:
        pno = pg["page"]
        lines = heads_by_page.get(pno, [])
        if not lines:
            page_infos.append({"page": pno, "width": pg["rect"]["width"],
                               "height": pg["rect"]["height"], "n_columns": 0,
                               "gutters": [], "blocks": [], "no_text_layer": True,
                               "router": pg["rect"]["width"]})
            continue
        body_size = S.body_size_of(lines)
        # 页眉/页脚标记
        for ln in lines:
            if ln.get("margin"):
                key = T.norm_key(ln["text"])
                is_run = key in running or T.is_page_number_text(ln["text"])
                if not is_run:
                    ln["margin"] = ""  # 不重复的页边行按正文处理（如首页脚注）
        ordered, route = T.page_order(lines, pg["rect"]["width"], pg["rect"]["height"])

        # 表格：先线框，再文本对齐（对齐检测不排除"只有横线"的区域，否则列永远补不上）
        drawings = pg["drawings"]
        ruled = []
        for g in TB.ruled_grids(pno, drawings, pg["rect"]):
            cells, nr, nc = TB.grid_cells(g)
            if cells and nr >= 1 and nc >= 1:
                ruled.append({"page": pno, "bbox": g["bbox"], "n_rows": nr, "n_cols": nc,
                              "cells": cells, "detection": "ruled_grid", "confidence": 0.9})
            elif len(g["ys"]) >= 2:
                ruled.append({"page": pno, "bbox": g["bbox"], "n_rows": len(g["ys"]) - 1,
                              "n_cols": 0, "cells": [], "detection": "ruled_rows",
                              "confidence": 0.5})
        aligned = TB.aligned_tables(pno, pg["spans"],
                                    exclude=[t["bbox"] for t in ruled if t["detection"] == "ruled_grid"],
                                    min_rows=3)
        page_tables = ruled + aligned
        # 去重：aligned 与 ruled 重叠则丢弃 aligned
        cleaned = []
        for t in page_tables:
            if any(T.bbox_overlap_ratio(t["bbox"], x["bbox"]) > 0.6 for x in cleaned):
                continue
            cleaned.append(t)
        tables = cleaned

        # 表格行(只有横线)：用对齐单元格补列
        for t in tables:
            if t["detection"] == "ruled_rows" and not t["cells"]:
                al = [a for a in aligned if T.bbox_overlap_ratio(a["bbox"], t["bbox"]) > 0.45]
                if al:
                    a = max(al, key=lambda x: T.bbox_overlap_ratio(x["bbox"], t["bbox"]))
                    t["cells"] = a["cells"]
                    t["n_rows"], t["n_cols"] = a["n_rows"], a["n_cols"]
                    t["col_x"] = a.get("col_x")
                    t["detection"] = "ruled_rows+aligned_cols"
                    t["confidence"] = 0.72
                    t["bbox"] = [min(t["bbox"][0], a["bbox"][0]), min(t["bbox"][1], a["bbox"][1]),
                                 max(t["bbox"][2], a["bbox"][2]), max(t["bbox"][3], a["bbox"][3])]
        tables = [t for t in tables if t["cells"]]
        for i, t in enumerate(tables, 1):
            t["table_id"] = f"p{pno}T{i}"
            t["page_height"] = pg["rect"]["height"]
            t["page_width"] = pg["rect"]["width"]
        tables = TB.attach_captions(tables, lines, pno)
        for t in tables:
            TB.assign_cell_texts(t, pg["spans"], pno)
            t["markdown"] = TB.to_markdown(t)
            t["html"] = TB.to_html(t)
            t["csv"] = TB.to_csv(t)

        # 图
        figs = S.detect_figures(pg["page_obj"], drawings, _Rect(pg["rect"]), [t["bbox"] for t in tables])

        # 参考文献分段：本页内检测 References 标题
        ref_idx = None
        for i, ln in enumerate(ordered):
            if S.REF_HEAD_RE.match(T.norm_space(ln["text"])):
                ref_idx = i
                break
        if ref_idx is not None:
            ref_mode = True
        stop_idx = None
        if ref_mode:
            for i, ln in enumerate(ordered):
                if S.REF_STOP_RE.match(T.norm_space(ln["text"])) and ln["text"].strip().lower() != "references":
                    stop_idx = i
                    break
        table_boxes = [t["bbox"] for t in tables]
        page_blocks = []
        if ref_idx is None:
            page_blocks += S.build_blocks(pno, ordered, body_size, pg["rect"]["width"],
                                          route["gutters"], table_boxes, ref_mode=ref_mode)
        else:
            page_blocks += S.build_blocks(pno, ordered[:ref_idx], body_size, pg["rect"]["width"],
                                          route["gutters"], table_boxes, ref_mode=False)
            page_blocks += S.build_blocks(pno, ordered[ref_idx:stop_idx] if stop_idx else ordered[ref_idx:],
                                          body_size, pg["rect"]["width"], route["gutters"],
                                          table_boxes, ref_mode=True)
            if stop_idx:
                ref_mode = False
                page_blocks += S.build_blocks(pno, ordered[stop_idx:], body_size,
                                              pg["rect"]["width"], route["gutters"], table_boxes,
                                              ref_mode=False)

        # 插入表格块
        tb_blocks = []
        for t in tables:
            tb_blocks.append({
                "block_id": f"p{pno:02d}-t{t['table_id']}",
                "page": pno,
                "bbox": t["bbox"],
                "text": f"[TABLE {t.get('table_no') or t['table_id']}]",
                "type": "table",
                "role": "table",
                "font_size": 0,
                "bold": False,
                "n_lines": t["n_rows"],
                "table_id": t["table_id"],
                "caption_block": t.get("caption_block"),
                "order": None,
                "column": None,
            })
        # 保持 XY-cut 阅读顺序，绝不按 y 重排（重排会把双栏左右交错）
        seq = list(page_blocks)
        for tb in sorted(tb_blocks, key=lambda b: b["bbox"][1]):
            pos = len(seq)
            for i, b in enumerate(seq):
                if b["bbox"][1] >= tb["bbox"][1] - 1 and T.bbox_overlap_ratio(tb["bbox"], b["bbox"]) > 0.15:
                    pos = i
                    break
            seq.insert(pos, tb)
        # 编号与顺序
        for i, b in enumerate(seq, 1):
            b["order"] = i
            b["column"] = T.assign_column({"x0": b["bbox"][0], "x1": b["bbox"][2]}, route["gutters"])
        page_blocks = seq

        for b in page_blocks:
            b["block_id"] = f"p{pno:02d}-b{int(b['order']):03d}"
        # 表格块 id 重定向到 table_id
        page_infos.append({"page": pno, "width": pg["rect"]["width"], "height": pg["rect"]["height"],
                           "n_columns": route["n_columns"], "gutters": route["gutters"],
                           "rule": route["rule"], "blocks": [b["block_id"] for b in page_blocks],
                           "no_text_layer": bool((pg.get("_ocr") or {}).get(
                               "no_text_layer", len(T.squeeze(pg["raw"])) == 0)),
                           "ocr_used": bool((pg.get("_ocr") or {}).get("ocr_used")),
                           "ocr_engine": (pg.get("_ocr") or {}).get("ocr_engine"),
                           "ocr_confidence": (pg.get("_ocr") or {}).get("ocr_confidence"),
                           "ocr_lines": (pg.get("_ocr") or {}).get("ocr_lines"),
                           "body_size": body_size})
        for b in page_blocks:
            blocks_all.append(b)
        for t in tables:
            tables_all.append(t)
        figures_all.extend(figs)
        pg["_blocks"] = page_blocks
        pg["_route"] = route
        pg["_tables"] = tables

    # --- OCR / 无文字层（OCR 已在 parse_document 里完成，这里只登记缺口与元信息） ---
    for pg in pages:
        meta0 = pg.get("_ocr") or {}
        if len(T.squeeze(pg["raw"])) > 0 and not meta0.get("ocr_used"):
            continue
        meta = pg.get("_ocr") or {}
        has_visual = bool(pg["drawings"]) or _page_has_images(pg)
        entry = {"page": pg["page"], "has_images": _page_has_images(pg),
                 "no_text_layer": bool(meta.get("no_text_layer")),
                 "ocr_attempted": bool(meta.get("ocr_attempted")),
                 "ocr_used": bool(meta.get("ocr_used")),
                 "ocr_engine": meta.get("ocr_engine"),
                 "ocr_confidence": meta.get("ocr_confidence"),
                 "ocr_error": meta.get("ocr_error")}
        pg["_ocr"] = entry
        if meta.get("ocr_used"):
            gaps.append({"page": pg["page"], "kind": "no_text_layer", "severity": "medium",
                         "detail": f"该页无文字层，已用 {meta.get('ocr_engine')} 重建（置信度 {meta.get('ocr_confidence')}）",
                         "impact": "该页文本为 OCR 结果，字符级可能有误差；数字与专有名词需抽查",
                         "next": "对照原页图像核对 OCR 文本，必要时人工改正后 --ocr-json 回填",
                         "resolved_by": meta.get("ocr_engine")})
            run_events.append(f"OCR page {pg['page']} via {meta.get('ocr_engine')} conf={meta.get('ocr_confidence')}")
        elif meta.get("ocr_attempted"):
            gaps.append({"page": pg["page"], "kind": "no_text_layer", "severity": "high",
                         "detail": f"该页无文字层，OCR 不可用（{meta.get('ocr_error')}）",
                         "impact": "该页正文、表格、公式未被解析，结果中不补写",
                         "next": "装 tesseract 或 rapidocr_onnxruntime 后重跑，或用 --ocr-json 回填外部 OCR"})
        elif opts.get("no_ocr"):
            gaps.append({"page": pg["page"], "kind": "no_text_layer", "severity": "high",
                         "detail": "该页无文字层且本次显式关闭 OCR（--no-ocr）",
                         "impact": "该页内容缺失，未用猜测补齐",
                         "next": "去掉 --no-ocr 重跑"})
        else:
            gaps.append({"page": pg["page"], "kind": "no_text_layer", "severity": "high",
                         "detail": "该页无文字层且无可用 OCR（无页面对象或无图像）",
                         "impact": "该页内容缺失，未用猜测补齐",
                         "next": "换 pymupdf 后端重跑，或人工转录"})
    # --- 全局顺序与结构 ---
    blocks_all.sort(key=lambda b: (b["page"], b["order"] or 0))
    for i, b in enumerate(blocks_all, 1):
        b["global_order"] = i
        b["order"] = i
    page_by_no = {p["page"]: p for p in page_infos}
    for b in blocks_all:
        if b["block_id"] not in page_by_no.get(b["page"], {}).get("blocks", []):
            page_by_no.get(b["page"], {}).setdefault("blocks", []).append(b["block_id"])

    # --- 表格编号与续页合并 ---
    capt_nos = set()
    for t in tables_all:
        s = str(t.get("table_no") or "")
        if s.isdigit():
            capt_nos.add(int(s))
    nxt = (max(capt_nos) + 1) if capt_nos else 1
    for t in sorted(tables_all, key=lambda x: (x["page"], x["bbox"][1])):
        if not t.get("table_no"):
            while nxt in capt_nos:
                nxt += 1
            t["table_no"] = str(nxt)
            t["table_no_source"] = "auto-sequence"
            nxt += 1
        else:
            t["table_no_source"] = "caption"
    tables_all = TB.merge_continuations(tables_all)
    merged_ids = {m["extra"] for t in tables_all for m in t.get("merge_log", [])}
    # 主表没有题注时，采用续页题注（表号一并带回），并记 caption_source
    for t in tables_all:
        if t.get("caption") or not t.get("merge_log"):
            continue
        for m in t["merge_log"]:
            if not m.get("extra_caption"):
                continue
            t["caption"] = m["extra_caption"]
            t["caption_source"] = f"continuation p{m['page']}"
            if t.get("table_no_source") == "auto-sequence" and m.get("extra_table_no"):
                t["table_no"] = m["extra_table_no"]
                t["table_no_source"] = "continuation-caption"
            break
    if merged_ids:
        blocks_all = [b for b in blocks_all if b.get("table_id") not in merged_ids]
        for t in tables_all:
            t["pages"] = t.get("pages") or [t["page"]]
    for t in tables_all:
        t["data_rows"] = max(0, t["n_rows"] - 1)
    # attach_captions 发生在 block 构建之前，当时拿不到 block_id；这里按题注原文回填互链
    for t in tables_all:
        if t.get("caption_block") or not t.get("caption"):
            continue
        cap_key = T.norm_key(TB.caption_spacing(t["caption"]))
        cap = next((b for b in blocks_all
                    if b.get("page") in (t.get("pages") or [t.get("page")])
                    and b.get("type") == "caption"
                    and T.norm_key(TB.caption_spacing(b.get("text") or "")) == cap_key), None)
        if cap:
            t["caption_block"] = cap["block_id"]
    for b in blocks_all:
        if b.get("table_id"):
            t = next((x for x in tables_all if x["table_id"] == b["table_id"]), None)
            if t:
                b["text"] = f"[TABLE {t.get('table_no')}]"
                b["caption_block"] = t.get("caption_block")
    # 表题只保留 caption 块一处；caption 块反向指向 table_id，表块指向 caption_block
    for t in tables_all:
        cb = t.get("caption_block")
        if not cb:
            continue
        cap = next((b for b in blocks_all if b.get("block_id") == cb), None)
        if cap:
            cap["table_id"] = t["table_id"]
            cap["caption_for"] = t["table_id"]
    # 跨页表题常出现“Table 1.”残片 + 下一页完整题注；残片降为段落并标记来源
    for t in tables_all:
        cap_text = T.norm_key(TB.caption_spacing(t.get("caption") or ""))
        if not cap_text:
            continue
        for b in blocks_all:
            if b.get("type") != "caption" or b.get("block_id") == t.get("caption_block"):
                continue
            tpages = t.get("pages") or [t.get("page")]
            if b.get("page") > max(tpages) or b.get("page") < min(tpages) - 1:
                continue
            frag = T.norm_key(TB.caption_spacing(b.get("text") or ""))
            if frag and frag != cap_text and cap_text.startswith(frag):
                b["type"] = "paragraph"
                b["role"] = "table-caption-fragment"
                b["caption_fragment_of"] = t["table_id"]
    # 去掉被合并掉的表块后重排全局序号（阅读顺序不变，只补连续性）
    blocks_all.sort(key=lambda b: (b["page"], b.get("order") or 0))
    for i, b in enumerate(blocks_all, 1):
        b["order"] = i
        b["global_order"] = i

    # --- 标题/作者（第1页；先定标题，再做章节树，避免标题被当成一级章节） ---
    ocr_pages = [pg["page"] for pg in pages if (pg.get("_ocr") or {}).get("ocr_used")]
    p1 = [b for b in blocks_all if b["page"] == 1 and b["type"] != "header"]
    title_info, _ = S.extract_title(p1)
    if title_info and ocr_pages:
        raw_title = title_info["text"]
        cut = None
        for kw in (" Abstract", " Introduction", " Keywords", " 1 Introduction", " 1."):
            if kw in raw_title:
                cut = raw_title.split(kw)[0].strip()
                break
        if cut and 8 <= len(cut) <= 140:
            title_info["text"] = cut
            title_info["cut_from_ocr_line"] = True
    if not title_info and ocr_pages:
        # OCR 首行常把标题与 Abstract/Introduction 串在一行：按句读切出标题，并标注为不确定
        first = next((b for b in blocks_all if b["page"] == 1 and b["type"] != "header"), None)
        if first:
            cand = T.norm_space(first["text"])
            for kw in (" Abstract", " Introduction", " Keywords", " 1 Introduction", " 1."):
                if kw in cand:
                    cand = cand.split(kw)[0].strip()
                    break
            if 8 <= len(cand) <= 140:
                title_info = {"block_id": first["block_id"], "text": cand, "bbox": first["bbox"],
                              "confidence": 0.55, "cut_from_ocr_line": True}
    if title_info:
        for b in p1:
            if b["block_id"] == title_info["block_id"]:
                b["type"] = "title"
                b["role"] = "paper-title"
                b["text"] = title_info["text"]
                b["bbox"] = title_info["bbox"]
                break
    authors = S.extract_authors(p1, title_info["block_id"] if title_info else None)

    # --- 章节 ---
    sections, blocks_all = S.build_sections(blocks_all)
    if ocr_pages:
        # 只丢弃 OCR 页上推断出的章节；文字层页面的章节树仍然可用
        sections = [s for s in sections
                    if s.get("start_page") not in ocr_pages
                    or (s.get("title") or "").strip().lower().startswith("references")]
        # OCR 页补回“编号 + 已知标题词”的 level-1 章节；这不是字体层级还原，
        # 只恢复可验证的编号标题，避免把整页结构留空。
        ocr_sections = _ocr_heading_sections(blocks_all, ocr_pages)
        sections.extend(ocr_sections)
        text_pages = [pg["page"] for pg in pages if pg["page"] not in ocr_pages]
        if text_pages:
            last_pid = max(text_pages)
            tail = [b for b in blocks_all if b["page"] == last_pid]
            if tail:
                tail_last = max(tail, key=lambda b: b["order"])
                for s in sections:
                    if s.get("end_page") in ocr_pages:
                        s["end_page"] = last_pid
                        s["end_order"] = tail_last["order"]
                        s["end_block"] = tail_last["block_id"]
                        s["end_clamped_to_text_layer"] = True
        gaps.append({"page": ocr_pages[0], "kind": "section_hierarchy_not_reconstructed", "severity": "medium",
                     "detail": (f"OCR 页只按编号+已知标题词恢复 {len(ocr_sections)} 个 level-1 章节，"
                                "未做字体层级核验，子章节仍缺失"),
                     "impact": "structure.md 给可验证的编号标题；不把 OCR 字号当标题层级",
                     "next": "需要完整层级时对照原页图像人工标注"})

    sections.sort(key=lambda s: (s.get("start_page") or 0, s.get("start_order") or 0))

    # --- 参考文献 ---
    refs = S.split_references(blocks_all)

    # --- 图题 ---
    figures_all = S.attach_figure_captions(figures_all, blocks_all)

    # --- 跨页续段提示 ---
    continuations = []
    for a, b in zip(blocks_all, blocks_all[1:]):
        if b["page"] - a["page"] > 1:
            continue
        if a["type"] != "paragraph" or b["type"] != "paragraph":
            continue
        if a["page"] == b["page"]:
            continue
        if abs(a["font_size"] - b["font_size"]) <= 0.5 and abs(a["bbox"][0] - b["bbox"][0]) <= 4 \
                and not a["text"].rstrip().endswith((".", "?", "!", "。", "？", "！")):
            continuations.append({"from_block": a["block_id"], "to_block": b["block_id"],
                                  "from_page": a["page"], "to_page": b["page"],
                                  "confidence": 0.6,
                                  "basis": "same-font-same-left-margin-no-terminal-punct"})
            a["continues_to"] = b["block_id"]
            b["continues_from"] = a["block_id"]

    # --- 校验 ---
    checks = build_checks(pages, blocks_all, tables_all, page_infos, pdf_path, opts)
    for g in checks.get("gap_from_coverage", []):
        if not any(x["page"] == g["page"] and x["kind"] == g["kind"] for x in gaps):
            gaps.append(g)
    for g in checks.get("gap_from_table", []):
        gaps.append(g)

    status, reason = decide_status(gaps, checks, blocks_all, parsed)

    # --- 契约占位（稍后按完整 result 回填） ---
    contract_fields = {}
    field_status = {}
    unmapped = []

    result = {
        "case_id": (case.get("case_id") if isinstance(case, dict) else None) or "unknown",
        "status": status,
        "status_detail": status,
        "status_reason": reason,
        "document": {
            "page_count": len(pages),
            "title": title_info["text"] if title_info else None,
            "authors": authors["authors"],
            "authors_uncertain": authors["authors_uncertain"],
            "abstract": _abstract_text(blocks_all),
            "keywords": _keywords(blocks_all),
            "doi": _doi(blocks_all, pages),
            "language": _language(blocks_all),
            "sha256": sha256_file(pdf_path) if pdf_path and os.path.exists(pdf_path) else None,
            "backend": parsed["backend"],
            "pages": page_infos,
        },
        "blocks": blocks_all,
        "structure": {"sections": sections},
        "tables": tables_all,
        "formulas": [],
        "references": refs,
        "figures": figures_all,
        "evidence_index": {b["block_id"]: {"page": b["page"], "bbox": b["bbox"],
                                           "quote": (b["text"] or "")[:300]} for b in blocks_all},
        "checks": checks,
        "uncertainty": uncertainties,
        "gap_report": gaps,
        "continuity": continuations,
        "case_contract": contract_fields,
        "field_status": field_status,
        "contract_unmapped": unmapped,
        "run": {"version": VERSION, "backend": parsed["backend"],
                "elapsed_s": opts.get("elapsed"), "events": run_events,
                "pages_requested": opts.get("pages"), "ocr": opts.get("ocr_mode")},
        "change_log": run_events,
        "provenance": {"inputs": [p for p in (case_path, pdf_path) if p],
                       "scripts": ["scripts/run.py", "scripts/pk_text.py",
                                   "scripts/pk_table.py", "scripts/pk_sem.py"]},
    }
    # 公式（需要 blocks 才能抽）
    result["formulas"] = extract_formulas(blocks_all)
    for b in blocks_all:
        b.pop("_spans", None)
    result["checks"] = checks
    # provenance 只写相对输入根的路径：换机器复跑时不得出现本机绝对路径
    root_dir = os.path.dirname(os.path.abspath(case_path)) if case_path else (
        os.path.dirname(os.path.abspath(pdf_path)) if pdf_path else os.getcwd())
    rel_inputs = []
    for p in result["provenance"]["inputs"]:
        try:
            rel_inputs.append(os.path.relpath(os.path.abspath(p), root_dir).replace("\\", "/"))
        except ValueError:
            rel_inputs.append(os.path.basename(p))
    result["provenance"]["inputs"] = rel_inputs
    try:
        rel_root = os.path.relpath(os.path.abspath(root_dir), os.getcwd()).replace("\\", "/")
    except ValueError:
        rel_root = os.path.basename(root_dir)
    if os.path.isabs(rel_root) or rel_root.startswith(".."):
        rel_root = os.path.basename(root_dir)
    result["provenance"]["input_root"] = rel_root
    if str(result.get("case_id") or "").upper().startswith("EXAMPLE"):
        result["EXAMPLE"] = True
    return result


class _Rect:
    def __init__(self, rect):
        self.width = rect["width"]
        self.height = rect["height"]


def _page_has_images(pg):
    try:
        page = pg.get("page_obj")
        if page is None:
            return False
        return bool(page.get_images(full=True))
    except Exception:
        return False


def extract_formulas(blocks):
    out = []
    for b in blocks:
        if b["type"] != "formula":
            continue
        spans = b.get("_spans")
        num = None
        m = S.FORMULA_NUM_RE.search(b["text"])
        if m:
            num = m.group(1)
        latex, dropped, transformed = S.to_latex(spans) if spans else (b["text"], 0, 0)
        conf = S.latex_confidence(dropped, transformed, latex)
        out.append({
            "formula_id": f"E{len(out) + 1}",
            "page": b["page"],
            "bbox": b["bbox"],
            "block_id": b["block_id"],
            "number": num,
            "raw_text": b["text"],
            "latex": latex if conf in ("high", "medium") else None,
            "latex_confidence": conf,
            "dropped_chars": dropped,
            "transformed_rules": transformed,
            "latex_reason": None if conf in ("high", "medium") else "含无法确定性映射的字符或结构，未给出 LaTeX",
        })
    return out


# ------------------------------------------------------------------ 校验

def build_checks(pages, blocks, tables, page_infos, pdf_path, opts):
    checks = {"coverage": [], "cross_engine": [], "encoding": [], "no_text_layer": [],
              "geometry": [], "decisions": [], "tables": [], "page_order": []}
    gap_from_coverage, gap_from_table = [], []
    for pg in pages:
        pno = pg["page"]
        raw = pg["raw"] or ""
        raw_chars = len(T.squeeze(raw))
        page_blocks = [b for b in blocks if b["page"] == pno and b["type"] != "table"]
        page_tables = [t for t in tables if t["page"] == pno or t.get("pages") and pno in t["pages"]]
        ocr_used = bool((pg.get("_ocr") or {}).get("ocr_used"))
        got = sum(len(T.squeeze(b["text"])) for b in page_blocks)
        got += sum(len(T.squeeze(c.get("text", ""))) for t in page_tables for c in t["cells"]
                   if c.get("source_page") in (None, pno))
        if ocr_used:
            # OCR 页的“覆盖率”没有分母（原文只有像素），不能用 OCR 文本自己比自己
            ratio = None
        else:
            raw_chars = len(T.squeeze(raw))
            ratio = 1.0 if raw_chars == 0 and got == 0 else (round(min(1.0, got / raw_chars), 4) if raw_chars else None)
        checks["coverage"].append({"page": pno, "chars_raw": len(T.squeeze(raw)), "chars_extracted": got,
                                   "ratio": ratio,
                                   "note": "ocr_reconstructed" if ocr_used else None})
        if ratio is not None and ratio < 0.95:
            gap_from_coverage.append({"page": pno, "kind": "low_coverage", "severity": "high",
                                      "detail": f"字符覆盖率 {ratio:.2%}（{got}/{raw_chars}）",
                                      "impact": "该页可能有漏行/漏段，未用猜测补齐",
                                      "next": "对照原页核对缺失行，必要时换引擎重解析"})
        # 第二引擎
        table_text = " ".join(c.get("text", "") for t in page_tables for c in t["cells"]
                              if c.get("source_page") in (None, pno))
        if ocr_used:
            engine, agreement, detail = "ocr-only", None, "OCR 重建页，无像素级外的第二文字引擎可对照"
        else:
            engine, agreement, detail = _cross_engine(pdf_path, pg, page_blocks + [{"text": table_text}])
        checks["cross_engine"].append({"page": pno, "engine": engine, "agreement": agreement,
                                       "detail": detail})
        # 编码
        enc = _encoding_issues(pg, page_blocks, pno)
        checks["encoding"].append(enc)
        # 无文字层
        checks["no_text_layer"].append({"page": pno,
                                        "no_text_layer": bool((pg.get("_ocr") or {}).get("no_text_layer")) or raw_chars == 0,
                                        "ocr_attempted": bool(pg.get("_ocr", {}).get("ocr_attempted")),
                                        "ocr_engine": pg.get("_ocr", {}).get("ocr_engine")})
    for t in tables:
        filled = sum(1 for c in t["cells"] if c.get("text"))
        total = max(1, len(t["cells"]))
        ratio = round(filled / total, 3)
        checks["tables"].append({"table_id": t["table_id"], "page": t["page"], "n_rows": t["n_rows"],
                                 "n_cols": t["n_cols"], "filled_ratio": ratio,
                                 "detection": t["detection"], "confidence": t.get("confidence")})
        if ratio < 0.5:
            gap_from_table.append({"page": t["page"], "kind": "table_cells_missing", "severity": "medium",
                                   "detail": f"{t['table_id']} 仅 {ratio:.0%} 单元格有文本",
                                   "impact": "该表结构可能不完整", "next": "对照原页核对表头与合并单元格"})
        else:
            empty = [c for c in t["cells"] if not (c.get("text") or "").strip()]
            if empty:
                gap_from_table.append({"page": t["page"], "kind": "table_cells_empty", "severity": "medium",
                                       "detail": f"{t['table_id']} 有 {len(empty)} 个单元格无文字（行 {sorted({c['row'] for c in empty})}）",
                                       "impact": "这些格可能是 OCR 未检出或原表留空，结果里保留为空",
                                       "next": "对照原页图像核对；不得按行号推断补写"})
        if t["detection"] == "aligned_cells" and t.get("confidence", 0) < 0.7:
            gap_from_table.append({"page": t["page"], "kind": "table_no_ruling_lines", "severity": "low",
                                   "detail": f"{t['table_id']} 无线框，按单元格对齐重建（confidence {t.get('confidence')}）",
                                   "impact": "列归属可能有偏差，引用数值前需抽查", "next": "对照原页表头核对列边界"})
    # 几何
    for b in blocks:
        pinfo = next((p for p in page_infos if p["page"] == b["page"]), None)
        ok = True
        if pinfo:
            w, h = pinfo["width"], pinfo["height"]
            ok = -1 <= b["bbox"][0] <= w + 1 and -1 <= b["bbox"][1] <= h + 1 \
                 and b["bbox"][2] <= w + 1 and b["bbox"][3] <= h + 1 \
                 and b["bbox"][2] > b["bbox"][0] and b["bbox"][3] > b["bbox"][1]
        checks["geometry"].append({"block_id": b["block_id"], "page": b["page"], "ok": ok})
    # 决策回放样本
    for b in blocks:
        if b.get("break_reason"):
            checks["decisions"].append({"type": "paragraph-break", "block_id": b["block_id"],
                                        "reason": b["break_reason"], "at": b.get("break_at")})
        if b.get("hyphen_merged"):
            checks["decisions"].append({"type": "hyphen-merge", "block_id": b["block_id"],
                                        "pairs": b["hyphen_merged"][:3]})
    # 页脚打印页码顺序
    for pg in pages:
        lines = [l for l in T.build_lines(pg["spans"]) if l.get("margin") == "bottom" or
                 (l["y0"] > pg["rect"]["height"] * 0.9)]
        nums = []
        for l in lines:
            m = re.match(r"^(?:page\s*)?(\d{1,4})$", T.norm_space(l["text"]), re.I)
            if m:
                nums.append(int(m.group(1)))
        checks["page_order"].append({"page": pg["page"], "printed_numbers": nums})
    printed = [n for p in checks["page_order"] for n in p["printed_numbers"]]
    checks["page_order_warning"] = bool(printed) and any(b < a for a, b in zip(printed, printed[1:]))
    checks["totals"] = {
        "pages": len(pages),
        "blocks": len(blocks),
        "tables": len(tables),
        "sections": sum(1 for b in blocks if b.get("role") == "heading"),
        "references": sum(1 for b in blocks if b["type"] == "reference"),
        "formulas": sum(1 for b in blocks if b["type"] == "formula"),
        "coverage_min": min([c["ratio"] for c in checks["coverage"] if c["ratio"] is not None], default=None),
        "encoding_pages": sum(1 for e in checks["encoding"] if e["has_issue"]),
        "no_text_layer_pages": sum(1 for n in checks["no_text_layer"] if n["no_text_layer"]),
    }
    checks["gap_from_coverage"] = gap_from_coverage
    checks["gap_from_table"] = gap_from_table
    return checks


def _cross_engine(pdf_path, pg, page_blocks):
    pno = pg["page"]
    main_text = " ".join(b["text"] for b in page_blocks)
    second = pdftotext_page_text(pdf_path, pno - 1) if pdf_path and which("pdftotext") else None
    engine = "pdftotext"
    if second is None:
        second = pg.get("raw") or ""
        engine = "pymupdf-raw"
    if not second and not main_text:
        return engine, None, "empty-page"
    a = _tokens(main_text)
    b = _tokens(second)
    if not a and not b:
        return engine, 1.0, "both-empty"
    inter = sum((a & b).values())
    total = sum(a.values()) + sum(b.values())
    f1 = round(2 * inter / total, 4) if total else None
    return engine, f1, f"tokens_main={sum(a.values())}, tokens_second={sum(b.values())}, overlap={inter}"


def _tokens(text):
    from collections import Counter
    t = T.norm_space(text or "")
    if T.cjk_ratio(t) > 0.3:
        chars = re.sub(r"\s+", "", t)
        return Counter(chars[i:i + 2] for i in range(max(0, len(chars) - 1)))
    words = re.findall(r"[A-Za-z0-9]+", t.lower())
    return Counter(w for w in words if len(w) > 1)


def _encoding_issues(pg, page_blocks, pno):
    samples = []
    cid = repl = pua = ctrl = 0
    for b in page_blocks:
        for m in re.finditer(r"\(cid:\d+\)", b["text"]):
            cid += 1
            if len(samples) < 3:
                samples.append({"block_id": b["block_id"], "kind": "cid", "text": m.group(0)})
        for ch in b["text"]:
            o = ord(ch)
            if ch == "\ufffd":
                repl += 1
            elif 0xE000 <= o <= 0xF8FF:
                pua += 1
            elif o < 32 and ch not in "\n\t":
                ctrl += 1
    return {"page": pno, "cid": cid, "replacement": repl, "private_use": pua, "control": ctrl,
            "has_issue": bool(cid or repl or pua or ctrl), "samples": samples}


def decide_status(gaps, checks, blocks, parsed):
    if parsed.get("error"):
        return "refused", parsed["error"]
    severe = [g for g in gaps if g.get("severity") == "high"]
    medium = [g for g in gaps if g.get("severity") == "medium"]
    no_text = checks["totals"]["no_text_layer_pages"]
    if not blocks:
        return "cannot_determine", "没有解析出任何文本块"
    ocr_pages = sum(1 for c in checks["coverage"] if c.get("note") == "ocr_reconstructed")
    if no_text and no_text == checks["totals"]["pages"] and not ocr_pages:
        return "cannot_determine", "所有页面都没有文字层，且 OCR 不可用或未产出文本"
    if severe or medium:
        kinds = sorted({g["kind"] for g in severe + medium})
        reason = f"存在高/中等级缺口：{', '.join(kinds)}；已解析部分可用，缺口已写入 gap_report"
        if "section_hierarchy_not_reconstructed" in kinds:
            reason += "（章节层级缺口仅指 OCR 页，表格骨架与单元格仍按线框/几何重建）"
        return "partial", reason
    cov = checks["totals"].get("coverage_min")
    if cov is not None and cov < 0.95:
        return "partial", f"最低页覆盖率 {cov:.2%}，低于 0.95"
    return "success", "全部页面解析完成，覆盖率≥0.95，无高/中等级缺口"


# ------------------------------------------------------------------ 契约

ALIASES = {
    "page_count": ("document", "page_count"),
    "pages": ("document", "pages"),
    "title": ("document", "title"),
    "authors": ("document", "authors"),
    "abstract": ("document", "abstract"),
    "keywords": ("document", "keywords"),
    "doi": ("document", "doi"),
    "blocks": ("blocks",),
    "full_text_blocks": ("blocks",),
    "tables": ("tables",),
    "formulas": ("formulas",),
    "equations": ("formulas",),
    "sections": ("structure", "sections"),
    "structure": ("structure", "sections"),
    "outline": ("structure", "sections"),
    "references": ("references",),
    "citations": ("references",),
    "figures": ("figures",),
    "evidence": ("evidence",),
    "evidence_index": ("evidence_index",),
    "uncertainty": ("uncertainty",),
    "gap_report": ("gap_report",),
    "checks": ("checks",),
    "status": ("status",),
    "case_id": ("case_id",),
    "change_log": ("change_log",),
}


def collect_contract_fields(case):
    """从 case.json 里取出所有 output_contract 的字段名（兼容多种写法）。"""
    names = []
    if not isinstance(case, dict):
        return names
    oc = case.get("output_contract") or case.get("outputContract") or {}
    if isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                names.extend([k for k in item.keys()])
    elif isinstance(oc, dict):
        rj = oc.get("result_json")
        if isinstance(rj, dict) and isinstance(rj.get("required_fields"), list):
            names.extend([x for x in rj["required_fields"] if isinstance(x, str)])
        if isinstance(oc.get("required_fields"), list):
            names.extend([x for x in oc["required_fields"] if isinstance(x, str)])
        for k, v in oc.items():
            if k in ("result_json", "rules", "required_files", "status_enum", "evidence_item"):
                continue
            if isinstance(v, dict):
                names.append(k)
    seen, out = set(), []
    for n in names:
        if n in seen:
            continue
        seen.add(n)
        out.append(n)
    return out


def map_contract(case, partial_result):
    fields = {}
    status = {}
    unmapped = []
    for name in collect_contract_fields(case):
        if name in ALIASES:
            path = ALIASES[name]
            val = partial_result
            for p in path:
                val = val.get(p) if isinstance(val, dict) else None
            fields[name] = val
            empty = val is None or (isinstance(val, (list, dict)) and len(val) == 0)
            status[name] = {"method": "alias:" + "/".join(path), "confidence": 1.0 if not empty else 0.0,
                            "empty": empty}
        elif name == "main_result":
            fields[name] = None  # 稍后由 compose_main_result 填
            status[name] = {"method": "compose:main_result", "confidence": 1.0, "empty": False}
        elif name in ("uncertainty", "uncertainties"):
            fields[name] = None
            status[name] = {"method": "compose:uncertainty", "confidence": 1.0, "empty": False}
        elif name == "evidence":
            fields[name] = None
            status[name] = {"method": "compose:evidence", "confidence": 1.0, "empty": False}
        elif name == "change_log":
            fields[name] = None
            status[name] = {"method": "compose:change_log", "confidence": 1.0, "empty": False}
        else:
            fields[name] = None
            unmapped.append(name)
            status[name] = {"method": "unsupported", "confidence": 0.0, "empty": True}
    return fields, status, unmapped


def compose_main_result(result):
    tables = []
    for t in result.get("tables", []):
        cells = [{"row": c["row"], "col": c["col"],
                  "rowspan": c.get("rowspan", 1), "colspan": c.get("colspan", 1),
                  "bbox": c.get("bbox"), "text": c.get("text", "")}
                 for c in t.get("cells") or []]
        tables.append({"table_id": t["table_id"], "table_no": t.get("table_no"),
                       "caption": t.get("caption"), "pages": t.get("pages", [t["page"]]),
                       "n_rows": t["n_rows"], "n_cols": t["n_cols"],
                       "data_rows": t.get("data_rows", max(0, t["n_rows"] - 1)),
                       "cell_count": len(cells),
                       "merged_cell_count": sum(1 for c in cells
                                                if c["rowspan"] > 1 or c["colspan"] > 1),
                       "header": TB.table_matrix(t)[0] if t["cells"] else [],
                       "preview_rows": TB.table_matrix(t)[1:4],
                       "cells": cells,
                       "detection": t["detection"]})
    formulas = [{"formula_id": f["formula_id"], "number": f["number"], "latex": f["latex"],
                 "page": f["page"], "block_id": f["block_id"], "raw_text": f["raw_text"]}
                for f in result.get("formulas", [])]
    sections = [{"level": s["level"], "title": s["title"], "page": s["start_page"],
                 "start_block": s["start_block"], "end_block": s["end_block"],
                 "source": s.get("source"), "confidence": s.get("confidence")}
                for s in result["structure"]["sections"]]
    return {
        "document": {k: result["document"].get(k) for k in
                     ("title", "authors", "authors_uncertain", "page_count", "language", "doi")},
        "sections": sections,
        "section_count": len(sections),
        "tables": tables,
        "formulas": formulas,
        "references": {"count": len(result.get("references", [])),
                       "first_entries": [r["text"][:160] for r in result.get("references", [])[:3]]},
        "figures": [{"page": f["page"], "bbox": f["bbox"], "caption": f.get("caption")}
                    for f in result.get("figures", [])][:20],
        "counts": result["checks"]["totals"],
        "status": result["status"],
    }


def compose_evidence(result):
    ev = []
    doc = result["document"]
    if doc.get("title"):
        ev.append({"claim": "论文标题", "anchor": "p1 title block",
                   "quote": doc["title"], "note": "来自首页最大字号标题块"})
    for a in (doc.get("authors") or [])[:6]:
        ev.append({"claim": "作者", "anchor": "p1 author zone", "quote": a,
                   "note": "标题之后、摘要之前的作者区"})
    for s in result["structure"]["sections"][:14]:
        ev.append({"claim": f"章节 {s['title']}", "anchor": f"p{s['start_page']} {s['start_block']}",
                   "quote": s["title"], "note": f"层级 {s['level']}"})
    for t in result.get("tables", []):
        if t["cells"]:
            c0 = t["cells"][0]
            ev.append({"claim": f"表 {t.get('table_no') or t['table_id']} 结构 {t['n_rows']}×{t['n_cols']}",
                       "anchor": f"p{t['page']} {t['table_id']} cell(0,0)",
                       "quote": c0.get("text", ""), "note": f"detection={t['detection']}"})
    for f in result.get("formulas", [])[:6]:
        ev.append({"claim": f"公式 {f['number'] or f['formula_id']}",
                   "anchor": f"p{f['page']} {f['block_id']}", "quote": f["raw_text"],
                   "note": f"LaTeX 置信度 {f['latex_confidence']}"})
    for r in result.get("references", [])[:3]:
        ev.append({"claim": "参考文献条目", "anchor": f"p{r['page']} {r['block_id']}",
                   "quote": r["text"][:200], "note": "References 段落内条目"})
    return ev


def compose_uncertainty(result):
    out = []
    for g in result.get("gap_report", []):
        out.append({"item": g["kind"], "page": g["page"], "why": g["detail"],
                    "impact": g.get("impact"), "next": g.get("next")})
    if result["document"].get("authors_uncertain"):
        out.append({"item": "authors", "page": 1,
                    "why": "作者区提取到的姓名少于 2 个，可能被双栏切断或与机构混排",
                    "impact": "作者列表可能不全", "next": "人工核对首页作者行"})
    for t in result.get("tables", []):
        if t["detection"] == "aligned_cells":
            out.append({"item": f"table {t['table_id']}",
                        "page": t["page"], "why": "表格无线框，按单元格对齐重建",
                        "impact": "列归属需抽查", "next": "对照原页表头核对"})
    if result["checks"].get("page_order_warning"):
        out.append({"item": "page_order", "why": "页脚打印页码非单调，PDF 可能被重排",
                    "impact": "“见第 N 页”的引用可能错位", "next": "以 PDF 物理页为准"})
    return out


# ------------------------------------------------------------------ 产物

def write_document_md(result, path):
    lines = []
    doc = result["document"]
    lines.append(f"# {doc.get('title') or '(未识别标题)'}")
    lines.append("")
    if doc.get("authors"):
        lines.append("Authors: " + ", ".join(doc["authors"]) + ("  _(uncertain)_" if doc.get("authors_uncertain") else ""))
    lines.append("")
    for s in result["structure"]["sections"]:
        lines.append(f"{'#' * min(6, s['level'] + 1)} {s['title']}  <!-- p{s['start_page']} {s['start_block']} -->")
        lines.append("")
        for b in result["blocks"]:
            if b.get("role") == "heading" or b["page"] < s["start_page"]:
                continue
            if (b.get("order") or 0) < (s.get("start_order") or 0) or (b.get("order") or 0) > (s.get("end_order") or 0):
                continue
            if b["type"] == "table":
                t = next((x for x in result["tables"] if x["table_id"] == b.get("table_id")), None)
                if t:
                    lines.append(f"**{t.get('caption') or ('Table ' + str(t.get('table_no')))}**  <!-- p{t['page']} {t['table_id']} -->")
                    lines.append("")
                    lines.append(t["markdown"])
                    lines.append("")
                continue
            if b["type"] == "caption" and (b.get("table_id") or b.get("caption_for")):
                # 表题由 table 分支统一渲染；这里跳过 caption 块，避免 doc.md 表题出现两次
                continue
            if b["type"] == "formula":
                lines.append("```")
                lines.append(b["text"])
                lines.append("```")
                lines.append("")
                continue
            if b["type"] in ("header", "footer"):
                lines.append(f"<!-- {b['type']}: {b['text']} -->")
                continue
            lines.append(f"{b['text']}  <!-- p{b['page']} {b['block_id']} bbox={b['bbox']} -->")
            lines.append("")
    write_text(path, "\n".join(lines))


def write_svgs(result, pages, out_dir):
    for pg in pages:
        pno = pg["page"]
        w, h = pg["rect"]["width"], pg["rect"]["height"]
        if not w or not h:
            continue
        colors = {"title": "#c0392b", "paragraph": "#2c3e50", "caption": "#8e44ad",
                  "table": "#16a085", "formula": "#d35400", "reference": "#2980b9",
                  "header": "#95a5a6", "footer": "#95a5a6"}
        parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
                 f'<rect x="0" y="0" width="{w}" height="{h}" fill="#ffffff"/>']
        for g in pg.get("_route", {}).get("gutters", []):
            parts.append(f'<rect x="{g["x0"]}" y="0" width="{max(1, g["x1"] - g["x0"])}" height="{h}" fill="#f0f0f0"/>')
        for b in result["blocks"]:
            if b["page"] != pno:
                continue
            col = colors.get(b["type"], "#2c3e50")
            x0, y0, x1, y1 = b["bbox"]
            parts.append(f'<rect x="{x0}" y="{y0}" width="{max(0.5, x1 - x0)}" height="{max(0.5, y1 - y0)}" '
                         f'fill="none" stroke="{col}" stroke-width="1"/>')
            parts.append(f'<text x="{x0 + 1}" y="{max(8, y0 - 1)}" font-size="7" fill="{col}">'
                         f'{b["order"]}:{b["block_id"]}</text>')
        parts.append("</svg>")
        os.makedirs(out_dir, exist_ok=True)
        write_text(os.path.join(out_dir, f"page{pno:02d}_overlay.svg"), "\n".join(parts))


def write_required_files(result, contract, out_dir, case):
    written = []
    required = []
    if isinstance(case, dict):
        oc = case.get("output_contract") or {}
        if isinstance(oc, dict) and isinstance(oc.get("required_files"), list):
            required = [x for x in oc["required_files"] if isinstance(x, str)]
    if "result.json" not in required:
        required = ["result.json"] + required
    for name in required:
        name = name.replace("\\", "/")
        path = os.path.join(out_dir, name)
        low = name.lower()
        if low.endswith("result.json"):
            continue
        if "structure" in low:
            write_text(path, _structure_md(result))
        elif "body" in low:
            write_text(path, _body_md(result))
        elif "ocr" in low:
            write_text(path, _ocr_md(result))
        elif low.startswith("tables/") and low.endswith(".csv"):
            idx = _table_index_from_name(name)
            t = _pick_table(result, idx)
            write_text(path, TB.to_csv(t) if t and t["cells"] else "")
        elif low.startswith("tables/") and low.endswith(".md"):
            idx = _table_index_from_name(name)
            t = _pick_table(result, idx)
            write_text(path, _table_md(t) if t else "_未识别到该表_\n")
        elif "table" in low and low.endswith(".csv"):
            t = _pick_table(result, _table_index_from_name(name))
            write_text(path, TB.to_csv(t) if t and t["cells"] else "")
        elif "table" in low:
            t = _pick_table(result, _table_index_from_name(name))
            write_text(path, _table_md(t) if t else "_未识别到该表_\n")
        elif "formula" in low or "equation" in low:
            write_text(path, _formulas_md(result))
        elif "ref" in low or "bibliograph" in low or "citation" in low:
            write_text(path, _refs_md(result))
        elif "uncertain" in low or "gap" in low:
            write_text(path, _uncertain_md(result))
        elif "coverage" in low:
            write_json(path, {"checks": result["checks"], "gaps": result["gap_report"]})
        else:
            write_text(path, _generic_md(result, name))
        written.append(name)
    return written


def _table_index_from_name(name):
    m = re.search(r"table[_-]?(\d+)", os.path.basename(name), re.I)
    return int(m.group(1)) if m else 1


def _pick_table(result, idx):
    tables = result.get("tables", [])
    for t in tables:
        if str(t.get("table_no")) == str(idx):
            return t
    if 0 < idx <= len(tables):
        return tables[idx - 1]
    return tables[0] if tables else None


def _structure_md(result):
    out = ["# 章节结构", "", "| level | title | page | start_block | end_block |", "|---|---|---|---|---|"]
    for s in result["structure"]["sections"]:
        out.append(f"| {s['level']} | {s['title']} | {s['start_page']} | {s['start_block']} | {s['end_block']} |")
    out.append("")
    out.append(f"共 {len(result['structure']['sections'])} 个标题块。层级依据与断段理由见 result.json 的 level_basis / break_reason。")
    return "\n".join(out)


def _body_md(result):
    out = []
    for b in result["blocks"]:
        if b["type"] in ("header", "footer", "table", "caption"):
            continue
        out.append(f"[p{b['page']} {b['block_id']}] {b['text']}")
        out.append("")
    return "\n".join(out)


def _ocr_md(result):
    out = ["# OCR 文本（仅无文字层页面）", ""]
    pages = [n["page"] for n in result["checks"]["no_text_layer"] if n["no_text_layer"]]
    if not pages:
        out.append("_本次输入没有无文字层页面，未生成 OCR 文本。_")
        return "\n".join(out)
    for p in pages:
        out.append(f"## page {p}")
        blocks = [b for b in result["blocks"] if b["page"] == p]
        if not blocks:
            out.append("_该页 OCR 未产出文本（见 gap_report）。_")
        for b in blocks:
            out.append(b["text"])
        out.append("")
    return "\n".join(out)


def _formulas_md(result):
    out = ["# 公式", ""]
    if not result["formulas"]:
        out.append("_未识别到编号公式。_")
    for f in result["formulas"]:
        out.append(f"## {f['number'] or f['formula_id']}  (p{f['page']} {f['block_id']})")
        out.append("```")
        out.append(f["raw_text"])
        out.append("```")
        out.append(f"LaTeX: `{f['latex']}`  置信度: {f['latex_confidence']}")
        out.append("")
    return "\n".join(out)


def _refs_md(result):
    out = ["# 参考文献", ""]
    if not result["references"]:
        out.append("_未识别到参考文献段。_")
    for r in result["references"]:
        out.append(f"{r.get('marker') or ''} {r['text']}  <!-- p{r['page']} {r['block_id']} -->")
        out.append("")
    return "\n".join(out)


def _table_md(t):
    if not t:
        return "_未识别到该表_\n"
    out = [f"# {t.get('caption') or 'Table ' + str(t.get('table_no'))}", ""]
    out.append(f"- 页码：{t.get('pages', [t['page']])}")
    out.append(f"- 结构：{t['n_rows']} 行 × {t['n_cols']} 列；识别方式：{t['detection']}")
    out.append("")
    out.append(t["markdown"])
    out.append("")
    merged = [c for c in t["cells"] if c.get("rowspan", 1) > 1 or c.get("colspan", 1) > 1]
    if merged:
        out.append("合并单元格：")
        for c in merged:
            out.append(f"- (row {c['row']}, col {c['col']}) rowspan={c['rowspan']} colspan={c['colspan']}: {c.get('text')}")
    return "\n".join(out)


def _uncertain_md(result):
    out = ["# 不确定与缺口", ""]
    if not result["uncertainty"]:
        out.append("_无。_")
    for u in result["uncertainty"]:
        out.append(f"- [{u.get('page', '-')}] {u['item']}：{u['why']}；影响：{u.get('impact')}；下一步：{u.get('next')}")
    return "\n".join(out)


def _generic_md(result, name):
    return (f"# {name}\n\n该产物名未被识别为已知类型（structure/body/tables/formulas/refs/ocr/uncertain）。\n"
            f"已输出解析总览：{result['document']['page_count']} 页，"
            f"{len(result['blocks'])} 块，{len(result['tables'])} 表，{len(result['formulas'])} 公式。\n"
            f"完整结构见 result.json。\n")


def _abstract_text(blocks):
    for i, b in enumerate(blocks):
        if b.get("role") == "heading" and b["text"].strip().lower() in ("abstract", "摘要"):
            parts = []
            for nb in blocks[i + 1:i + 6]:
                if nb.get("role") == "heading" or nb["type"] != "paragraph":
                    break
                parts.append(nb["text"])
            return T.norm_space(" ".join(parts))[:1200] or None
    return None


def _keywords(blocks):
    for b in blocks:
        m = re.match(r"^(keywords?|key words|关键词)[\:：]\s*(.+)$", b["text"], re.I)
        if m:
            return [T.norm_space(x) for x in re.split(r"[;,，；]", m.group(2)) if x.strip()]
    return []


def _doi(blocks, pages):
    text = " ".join(b["text"] for b in blocks[:40])
    m = re.search(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", text)
    return m.group(0).rstrip(".,;)") if m else None


def _language(blocks):
    text = " ".join(b["text"] for b in blocks[:80])
    return "zh" if T.cjk_ratio(text) > 0.25 else "en"


# ------------------------------------------------------------------ 入口

def main(argv=None):
    ap = argparse.ArgumentParser(description="文献文档解析 Skill 入口")
    ap.add_argument("--input", default="/input", help="输入目录（含 case.json / task.md / pdf）")
    ap.add_argument("--case", default=None)
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--fill", default=None, help="模型补充内容（main_result/answers/summary）")
    ap.add_argument("--backend", default="auto", choices=("auto",) + BACKENDS)
    ap.add_argument("--pages", default=None, help="如 1-6 或 1,2,5")
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--ocr", default="auto", choices=("auto", "always", "never"))
    ap.add_argument("--ocr-lang", default=None)
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    if args.probe:
        probe()
        return 0

    t0 = time.time()
    os.makedirs(args.out, exist_ok=True)
    case_path = args.case or find_case_file(args.input)
    case = read_json(case_path) if case_path and os.path.exists(case_path) else {}
    if case_path:
        case["_path"] = case_path
    pdf_path = args.pdf or find_pdf(case, args.input)
    page_filter = _parse_pages(args.pages)
    opts = {"pages": args.pages, "ocr_mode": "never" if args.no_ocr else args.ocr,
            "ocr_lang": args.ocr_lang}

    base = {
        "case_id": (case.get("case_id") if isinstance(case, dict) else None) or "unknown",
        "status": "cannot_determine", "status_detail": "cannot_determine",
        "status_reason": "", "document": {"page_count": 0, "pages": []},
        "blocks": [], "structure": {"sections": []}, "tables": [], "formulas": [],
        "references": [], "figures": [], "evidence_index": {}, "checks": {}, "uncertainty": [],
        "gap_report": [], "continuity": [], "case_contract": {}, "field_status": {},
        "run": {"version": VERSION}, "change_log": [], "provenance": {},
    }

    if not pdf_path:
        base["status_reason"] = "输入目录中没有找到 PDF 文件"
        base["gap_report"] = [{"page": None, "kind": "missing_input", "severity": "high",
                               "detail": "未找到 PDF 输入", "impact": "无法解析", "next": "检查输入目录"}]
        write_json(os.path.join(args.out, "result.json"), base)
        log("没有找到 PDF 输入")
        return 0

    backend = args.backend
    if backend == "auto":
        backend = _choose_backend()
    log(f"backend={backend} pdf={pdf_path} case={case_path}")
    parsed = parse_document(pdf_path, backend, page_filter,
                            no_ocr=(args.no_ocr or args.ocr == "never"), ocr_lang=args.ocr_lang)
    if parsed.get("error") and not parsed.get("pages"):
        base["status"] = "refused"
        base["status_detail"] = "refused"
        base["status_reason"] = parsed["error"]
        base["gap_report"] = [{"page": None, "kind": "unreadable_pdf", "severity": "high",
                               "detail": parsed["error"], "impact": "未能解析任何页面",
                               "next": "提供可读 PDF 或密码"}]
        write_json(os.path.join(args.out, "result.json"), base)
        log(f"无法解析：{parsed['error']}")
        return 0

    opts["elapsed"] = None
    result = build_result(case, case_path, pdf_path, parsed, opts)
    result["run"]["elapsed_s"] = round(time.time() - t0, 2)
    result["case_contract"] = dict((k, v) for k, v in result["case_contract"].items())
    result["evidence"] = compose_evidence(result)
    result["main_result"] = compose_main_result(result)
    result["uncertainty"] = compose_uncertainty(result)

    # 契约字段回填
    fields, field_status, unmapped = map_contract(case, result)
    for name in list(fields.keys()):
        if name == "main_result":
            fields[name] = result["main_result"]
        elif name in ("uncertainty", "uncertainties"):
            fields[name] = result["uncertainty"]
        elif name == "evidence":
            fields[name] = result["evidence"]
        elif name == "change_log":
            fields[name] = result["change_log"]
        elif name == "status":
            fields[name] = _status_for_case(result["status"], case)
        elif name == "case_id":
            fields[name] = result["case_id"]
    result["case_contract"] = fields
    result["field_status"] = field_status
    result["contract_unmapped"] = unmapped
    result["status"] = _status_for_case(result["status"], case)
    if result["status"] not in ("success", "partial", "cannot_determine", "refused", "unable"):
        result["status"] = result["status_detail"]
    result["status_detail"] = result.get("status_detail") or result["status"]

    # 模型补充
    if args.fill and os.path.exists(args.fill):
        fill = read_json(args.fill)
        _apply_fill(result, fill)
        result["change_log"].append("applied fill.json")

    # 状态：契约字段没填满 → partial
    if any(v.get("method") == "unsupported" for v in result["field_status"].values()):
        if result["status"] in ("success",):
            result["status"] = _status_for_case("partial", case)
            result["status_detail"] = "partial"
            result["status_reason"] += "；契约中有字段本 Skill 无法自动产出，已标 unsupported 并留给模型补充"

    # 写入
    write_json(os.path.join(args.out, "result.json"), result)
    write_document_md(result, os.path.join(args.out, "doc.md"))
    write_svgs(result, parsed["pages"], os.path.join(args.out, "evidence"))
    write_json(os.path.join(args.out, "coverage.json"),
               {"checks": result["checks"], "gap_report": result["gap_report"]})
    written = write_required_files(result, case, args.out, case)
    result["artifacts"] = ["result.json", "doc.md", "coverage.json", "evidence/"] + written
    write_json(os.path.join(args.out, "result.json"), result)
    log(f"status={result['status']} pages={result['document']['page_count']} "
        f"blocks={len(result['blocks'])} tables={len(result['tables'])} "
        f"formulas={len(result['formulas'])} refs={len(result['references'])} "
        f"required_files={len(written)}")
    return 0


def _status_for_case(status, case):
    enum = None
    if isinstance(case, dict):
        oc = case.get("output_contract") or {}
        if isinstance(oc, dict):
            rj = oc.get("result_json") or {}
            if isinstance(rj, dict) and isinstance(rj.get("status_enum"), list):
                enum = rj["status_enum"]
            if not enum and isinstance(oc.get("status_enum"), list):
                enum = oc["status_enum"]
    if not enum:
        return status
    if status in enum:
        return status
    if status == "cannot_determine" and "unable" in enum:
        return "unable"
    if status == "refused" and "unable" in enum:
        return "unable"
    if status == "success" and "complete" in enum:
        return "complete"
    return status


def _apply_fill(result, fill):
    if not isinstance(fill, dict):
        return
    if isinstance(fill.get("main_result"), dict):
        result["main_result"].update(fill["main_result"])
        result["case_contract"]["main_result"] = result["main_result"]
        result["field_status"].setdefault("main_result", {})["method"] = "fill:agent"
        result["field_status"]["main_result"]["confidence"] = 0.8
        result["field_status"]["main_result"]["empty"] = False
    if isinstance(fill.get("answers"), list):
        result["answers"] = fill["answers"]
    if isinstance(fill.get("summary"), str):
        result["summary"] = fill["summary"]
    if isinstance(fill.get("replace"), dict):
        for k, v in fill["replace"].items():
            if k in result:
                result[k] = v


def _choose_backend():
    try:
        import pymupdf  # noqa
        return "pymupdf"
    except Exception:
        pass
    try:
        import fitz  # noqa
        return "pymupdf"
    except Exception:
        pass
    try:
        import pdfplumber  # noqa
        return "pdfplumber"
    except Exception:
        pass
    if which("pdftotext"):
        return "pdftotext"
    return "pdftotext"


def _parse_pages(spec):
    if not spec:
        return None
    out = set()
    for part in str(spec).split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            for i in range(int(a), int(b) + 1):
                out.add(i - 1)
        else:
            out.add(int(part) - 1)
    return out


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        tb = traceback.format_exc()
        print(tb, file=sys.stderr)
        out = None
        for i, a in enumerate(sys.argv):
            if a == "--out" and i + 1 < len(sys.argv):
                out = sys.argv[i + 1]
        if out:
            write_json(os.path.join(out, "result.json"), {
                "case_id": "unknown", "status": "refused",
                "status_reason": f"脚本异常：{e}",
                "gap_report": [{"page": None, "kind": "script_error", "severity": "high",
                                "detail": str(e), "impact": "本次未产出结果", "next": "查看 stderr"}],
                "traceback": tb[-2000:],
            })
        sys.exit(0)
