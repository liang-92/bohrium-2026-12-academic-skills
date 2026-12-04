#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OCR 抽样核对：从无文字层页面抽 10 个数字/专名，记录页码、bbox、OCR conf，
并在提供 PDF 时裁出对应像素块，供人工或二次 OCR 对照。

这不是“自动判定 OCR 全对”：输出 status=sampled，manual_review_required=true，
明确区分“已抽到样本”和“已逐字核对”。
"""

import argparse
import json
import os
import re

NUM = re.compile(r"\b\d+(?:\.\d+)?%?\b")
PROPER = re.compile(r"\b[A-Z][A-Za-z]{2,}(?:\s+[A-Z][A-Za-z]{2,})*\b")
CJK = re.compile(r"[\u4e00-\u9fff]{2,}")


def _load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def _tokens(text):
    text = _norm(text)
    out = []
    for regex in (NUM, PROPER, CJK):
        out.extend(m.group(0) for m in regex.finditer(text))
    if len(out) < 10:
        out.extend(w for w in re.findall(r"[A-Za-z]{4,}", text))
    return out


def _crop(pdf_path, page_no, bbox, out_dir, idx):
    try:
        import fitz
    except Exception as e:
        return None, f"pymupdf_unavailable:{e}"
    try:
        doc = fitz.open(pdf_path)
        page = doc[page_no - 1]
        pad = 10
        rect = fitz.Rect(max(0, bbox[0] - pad), max(0, bbox[1] - pad),
                         bbox[2] + pad, bbox[3] + pad)
        pix = page.get_pixmap(dpi=240, clip=rect)
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, f"p{page_no:02d}_{idx:02d}.png")
        pix.save(path)
        doc.close()
        return path, None
    except Exception as e:
        return None, f"crop_failed:{e}"


def _crop_text(path, engine=None):
    """对裁片做一次独立 OCR；只用来核对抽样 token，不回流到结果正文。"""
    try:
        import numpy as np
        from PIL import Image, ImageOps
        if engine is None:
            from rapidocr_onnxruntime import RapidOCR
            engine = RapidOCR()
        im = Image.open(path).convert("RGB")
        # 单行裁片直接喂检测器常被当成空白；加白边并放大，保留原像素内容
        im = ImageOps.expand(im, border=80, fill="white")
        if im.width < 1400:
            im = im.resize((im.width * 2, im.height * 2))
        res, _ = engine(np.array(im))
        return " ".join(str(t) for _, t, _ in (res or [])), engine
    except Exception as e:
        return None, e


def _has_token(text, token):
    if not text:
        return False
    # 数字用词边界，避免 "2" 命中 "12.3"；文本允许裁片 OCR 把 "OCR it" 读成 "OCRT"
    if re.fullmatch(r"\d+(?:\.\d+)?%?", token):
        return re.search(r"(?<!\d)" + re.escape(token) + r"(?!\d)", text) is not None
    return token.lower() in text.lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--out", default=None, help="输出目录；默认是 result 同目录/ocr_check")
    ap.add_argument("--limit", type=int, default=10)
    args = ap.parse_args()

    result = _load(args.result)
    out_dir = args.out or os.path.join(os.path.dirname(os.path.abspath(args.result)), "ocr_check")
    os.makedirs(out_dir, exist_ok=True)
    pages = [p for p in (result.get("document") or {}).get("pages") or []
             if p.get("no_text_layer")]
    page_ids = {p.get("page") for p in pages}
    if not page_ids:
        report = {"status": "not_applicable", "reason": "没有无文字层页面",
                  "samples": [], "manual_review_required": False}
        with open(os.path.join(out_dir, "ocr_check.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("OCR 抽检：not_applicable（没有无文字层页面）")
        return 0

    # 收集 OCR 页上的 block / 表格单元格文本，保留 bbox 供裁剪
    items = []
    for b in result.get("blocks") or []:
        if b.get("page") in page_ids and b.get("type") not in ("header", "footer", "page-number"):
            items.append({"page": b.get("page"), "block_id": b.get("block_id"),
                          "bbox": b.get("bbox"), "text": b.get("text") or ""})
    for t in result.get("tables") or []:
        for c in t.get("cells") or []:
            if (c.get("source_page") or t.get("page")) in page_ids and c.get("text"):
                items.append({"page": c.get("source_page") or t.get("page"),
                              "block_id": c.get("cell_id") or t.get("table_id"),
                              "bbox": c.get("bbox") or t.get("bbox"), "text": c["text"]})

    samples, seen = [], set()
    for item in items:
        for tok in _tokens(item["text"]):
            key = _norm(tok).lower()
            if not key or key in seen:
                continue
            seen.add(key)
            samples.append({"token": _norm(tok), "page": item["page"],
                            "block_id": item["block_id"], "bbox": item["bbox"],
                            "ocr_confidence": next((p.get("ocr_confidence") for p in pages
                                                   if p.get("page") == item["page"]), None),
                            "ocr_engine": next((p.get("ocr_engine") for p in pages
                                               if p.get("page") == item["page"]), None)})
    # 先数字、再专名，最后才用普通词兜底；避免前几行普通词把数字挤出样本
    samples.sort(key=lambda s: (0 if NUM.fullmatch(s["token"]) else
                                1 if PROPER.fullmatch(s["token"]) else 2))
    samples = samples[:args.limit]

    crop_dir = os.path.join(out_dir, "crops")
    engine = None
    engine_error = None
    for i, s in enumerate(samples, 1):
        s["verdict"] = "unchecked"
        s["crop_ocr_text"] = None
        if args.pdf and s.get("bbox"):
            path, err = _crop(args.pdf, s["page"], s["bbox"], crop_dir, i)
            s["crop"] = os.path.relpath(path, out_dir) if path else None
            if err:
                s["crop_error"] = err
            if path:
                text, eng = _crop_text(path, engine)
                if isinstance(eng, Exception):
                    engine_error = str(eng)
                else:
                    engine = eng
                s["crop_ocr_text"] = text
                if not (text or "").strip():
                    s["verdict"] = "unchecked"
                else:
                    s["verdict"] = "match" if _has_token(text, s["token"]) else "mismatch"
        else:
            s["crop"] = None
    checked = sum(1 for s in samples if s.get("verdict") in ("match", "mismatch"))
    matched = sum(1 for s in samples if s.get("verdict") == "match")

    report = {
        "status": "sampled" if len(samples) >= args.limit else "partial",
        "method": "从 OCR 页抽取数字/专名，保留 bbox、OCR conf；提供 PDF 时输出对应像素裁片，并用独立裁片 OCR 核对 token",
        "ocr_pages": sorted(page_ids),
        "sample_count": len(samples),
        "checked_count": checked,
        "matched_count": matched,
        "agreement": round(matched / checked, 3) if checked else None,
        "crop_ocr_engine": (engine.__class__.__name__ if engine is not None else None),
        "crop_ocr_error": engine_error,
        "limited_to": args.limit,
        "manual_review_required": bool(checked < len(samples) or matched != checked),
        "samples": samples,
        "limits": "采样只覆盖被抽到的 token；裁片 OCR 只核对 token 是否能在像素块中复现，未抽到的字符仍可能有 OCR 错误。",
    }
    with open(os.path.join(out_dir, "ocr_check.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    lines = ["# OCR 抽样核对", "",
             f"- OCR 页：{sorted(page_ids)}",
             f"- 样本数：{len(samples)} / {args.limit}",
             f"- 裁片复现：{matched} / {checked}；agreement={report['agreement']}",
             "- 状态：已抽样并做裁片 OCR；不是整页逐字核对，不宣称 OCR 全对。", "",
             "| # | page | token | conf | block | crop | crop OCR | verdict |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for i, s in enumerate(samples, 1):
        crop_text = (s.get("crop_ocr_text") or "").replace("|", "/").replace("\n", " ")[:80]
        lines.append(f'| {i} | {s["page"]} | `{s["token"]}` | {s.get("ocr_confidence")} | '
                     f'{s.get("block_id")} | {s.get("crop") or "—"} | '
                     f'{crop_text or "—"} | {s.get("verdict")} |')
    lines += ["", "抽查方法：先看裁片与 token 是否一致，再把错字/漏字写回 OCR 输入或用 `--ocr-json` 修正；不要按上下文猜。", ""]
    with open(os.path.join(out_dir, "ocr_check.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f'OCR 抽检：status={report["status"]} samples={len(samples)} '
          f'agreement={report["agreement"]} out={out_dir}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
