# -*- coding: utf-8 -*-
"""pk_sem.py — 语义层：标题/作者、标题层级、段落、公式、图、参考文献。

所有判断都保留"为什么这么判"的字段（break_reason / level_basis / detection），
便于 verify.py 回放，而不是只给结论。
"""

import re
from collections import defaultdict

import pk_text as T
import pk_table as TB

HEAD_KNOWN = {
    "abstract", "摘要", "introduction", "引言", "前言", "background", "背景",
    "methods", "method", "materials and methods", "实验方法", "方法",
    "results", "结果", "discussion", "讨论", "conclusion", "conclusions", "结论",
    "references", "reference list", "bibliography", "参考文献",
    "acknowledgements", "acknowledgments", "致谢", "appendix", "附录",
    "supplementary", "supplementary material", "supporting information", "补充材料",
    "keywords", "关键词", "author contributions", "funding", "data availability",
}

REF_HEAD_RE = re.compile(
    r"^(?:[0-9]+\.?\s*)?(references?|reference list|bibliography|参考文献|引用文献|literature cited)\s*$", re.I)
REF_STOP_RE = re.compile(r"^(?:[0-9]+\.?\s*)?(appendix|supplementary|supporting information|附录|补充材料|about the authors)\b", re.I)
NUMBER_HEAD_RE = re.compile(r"^\s*(\d{1,2})((?:\.\d{1,3}){0,3})\s+([^=]{1,120})$")
CAPTION_RE = re.compile(r"^(?:fig|figure|scheme|chart|图)\s*([0-9]+|[IVXLC]+)?\s*[\.\:：]\s*", re.I)

AFFIL_WORDS = ("university", "department", "institute", "laboratory", "school of", "college",
               "academy", "hospital", "center for", "centre for", "faculty", "ministry",
               "inc.", "ltd", "gmbh", "corporation", "company", "state key lab",
               "e-mail", "email", "@", "http", "www.", "doi", "orcid")
NAME_PARTICLES = {"van", "von", "de", "der", "den", "da", "di", "le", "la", "del", "della", "bin", "al"}


# ------------------------------------------------------------------ 基础度量

def body_size_of(lines):
    weights = defaultdict(int)
    for ln in lines:
        if ln.get("margin"):
            continue
        weights[round(ln["size"], 1)] += max(1, ln["chars"])
    if not weights:
        return 9.0
    return max(weights, key=weights.get)


def is_affiliation(text):
    low = (text or "").lower()
    if any(w in low for w in AFFIL_WORDS):
        return True
    if re.search(r"[\w\.]+@[\w\.]+", text or ""):
        return True
    if re.search(r"\b\d{4,6}\b.*\b(china|usa|uk|germany|japan|france)\b", low):
        return True
    return False


# ------------------------------------------------------------------ 标题层级

def looks_heading(ln, body_size):
    """返回 (是否标题, 层级, 依据)。"""
    text = T.norm_space(ln["text"])
    if not text or len(text) > 180:
        return False, 0, ""
    low = text.lower().strip(" .:：")
    if low in HEAD_KNOWN and len(text) <= 30:
        return True, 1, "known-name"

    m = NUMBER_HEAD_RE.match(text)
    if m and len(text) <= 110 and not text.endswith((".", "。", ",", ";", "，")):
        after = m.group(3).strip()
        if after[:1].isupper() or re.match(r"[\u3400-\u9fff]", after[:1] or ""):
            depth = 1 + m.group(2).count(".")
            if ln["bold"] or ln["size"] >= body_size * 1.02:
                return True, depth, "numbering"
            # 未加粗但明显短、无句末标点：仍按编号判标题（学术排版常见 9.3pt 正文 + 同号字标题）
            if len(text) <= 64 and not re.search(r"\d\.\d\s*(ml|g|mg|l|nm|mm|cm|°c|k)\b", low):
                return True, depth, "numbering-short"

    if ln["size"] >= body_size * 1.16 and len(text) <= 90 and not text.endswith((".", ",", ";", "。")):
        return True, 1, "font-size"
    if ln["bold"] and ln["size"] >= body_size * 1.02 and len(text) <= 60 \
            and not text.endswith((".", ",", ";", "。")) and not re.search(r"\d{4}", text):
        return True, 1, "bold-short"
    return False, 0, ""


def heading_level_by_size(blocks):
    """无编号标题按字号排名补层级：字号越大层级越高。"""
    sizes = sorted({round(b["font_size"], 1) for b in blocks if b.get("role") == "heading" and b.get("level_basis") == "font-size"},
                   reverse=True)
    for b in blocks:
        if b.get("role") == "heading" and b.get("level_basis") == "font-size" and b["font_size"] in sizes:
            b["level"] = sizes.index(round(b["font_size"], 1)) + 1
    return blocks


# ------------------------------------------------------------------ 块构建

def build_blocks(page_no, ordered_lines, body_size, page_w, gutters,
                 table_boxes=(), ref_mode=False, caption_lines=()):
    """把有序行合成块：标题、段落、题注、公式、参考文献；段落合并带断段理由。"""
    blocks = []
    para = None

    def flush():
        nonlocal para
        if para:
            blocks.append(para)
            para = None

    total = len(ordered_lines)
    for idx, ln in enumerate(ordered_lines):
        text = T.norm_space(ln["text"])
        if not text:
            continue
        kind, role, level, basis = "paragraph", "", 0, ""
        in_table = any(T.bbox_overlap_ratio([ln["x0"], ln["y0"], ln["x1"], ln["y1"]], tb) > 0.55
                       and (ln["x1"] - ln["x0"]) < 0.5 * max(1.0, tb[2] - tb[0])
                       for tb in table_boxes)
        if ln.get("margin"):
            kind = "header" if ln["margin"] == "top" else "footer"
        elif in_table:
            continue
        elif looks_heading(ln, body_size)[0]:
            kind, role, level, basis = "title", "heading", looks_heading(ln, body_size)[1], looks_heading(ln, body_size)[2]
        elif TB.is_table_caption(text) or (CAPTION_RE.match(text) and len(text) <= 200):
            kind = "caption"
            role = "table-caption" if TB.is_table_caption(text) else "figure-caption"
        elif is_display_formula(ln):
            kind, role = "formula", "display-equation"
        elif ref_mode:
            kind, role = "reference", "reference-entry"
        elif is_footnote(ln, body_size):
            kind, role = "paragraph", "footnote"

        new_block = {
            "block_id": "",
            "page": page_no,
            "bbox": [ln["x0"], ln["y0"], ln["x1"], ln["y1"]],
            "text": text,
            "type": kind,
            "role": role,
            "font_size": ln["size"],
            "bold": ln["bold"],
            "n_lines": 1,
            "order": None,
            "column": None,
            "sup": ln.get("sup"),
            "sub": ln.get("sub"),
            "break_reason": "",
            "break_at": None,
            "hyphen_merged": [],
            "_spans": ln.get("spans") if kind == "formula" else None,
        }
        if role == "heading":
            new_block["heading_level"] = level
            new_block["level_basis"] = basis
            new_block["level"] = level

        mergeable = kind in ("paragraph", "reference")
        if mergeable and para and para["type"] == kind:
            col_w = _column_width(ln, gutters, page_w)
            prev_col = T.assign_column({"x0": para["bbox"][0], "x1": para["bbox"][2]}, gutters)
            cur_col = T.assign_column({"x0": ln["x0"], "x1": ln["x1"]}, gutters)
            brk, reason = T.should_break_paragraph(_as_line(para, ln), ln, None, col_w)
            if cur_col != prev_col:
                brk, reason = True, "column-change"
            if kind == "reference" and _starts_new_reference(text):
                brk, reason = True, "reference-entry-start"
            if not brk:
                joined, hyphen = T.join_lines(para["text"], text)
                para["text"] = joined
                para["bbox"] = [min(para["bbox"][0], ln["x0"]), min(para["bbox"][1], ln["y0"]),
                                max(para["bbox"][2], ln["x1"]), max(para["bbox"][3], ln["y1"])]
                para["n_lines"] += 1
                if hyphen:
                    para["hyphen_merged"].append([para["text"][-14:], text[:14]])
                continue
            new_block["break_reason"] = reason
            new_block["break_at"] = [ln["y0"], ln["x0"]]
        flush()
        if mergeable:
            para = new_block
        else:
            blocks.append(new_block)

    flush()
    return blocks


def _as_line(block, cur):
    return {"x0": block["bbox"][0], "x1": block["bbox"][2], "y0": block["bbox"][1],
            "y1": block["bbox"][3], "size": block["font_size"], "text": block["text"]}


def _column_width(ln, gutters, page_w):
    left = 0
    right = page_w
    for g in gutters:
        if ln["x0"] > g["x0"]:
            left = g["x1"]
        elif ln["x1"] < g["x1"]:
            right = g["x0"]
            break
    return max(20.0, right - left)


def is_footnote(ln, body_size):
    if ln["size"] >= body_size * 0.86:
        return False
    t = T.norm_space(ln["text"])
    return bool(re.match(r"^([\*\u2020\u2021\§\¶]|[\d¹²³]{1,2}\s)", t))


FORMULA_NUM_RE = re.compile(r"\(([0-9]{1,3}(?:\.[0-9]{1,2})?(?:[a-zA-Z])?)\)\s*$")


def is_display_formula(ln):
    t = T.norm_space(ln["text"])
    if len(t) > 220 or len(t) < 4:
        return False
    if TB.is_table_caption(t):
        return False
    if ln.get("math_ratio", 0) >= 0.30:
        return True
    if "=" in t and ln.get("math_ratio", 0) >= 0.10 and (FORMULA_NUM_RE.search(t) or ln["size"] >= 9):
        return True
    if FORMULA_NUM_RE.search(t) and ("=" in t or any(ch in t for ch in "∑∫√∂")):
        return True
    return False


def _starts_new_reference(text):
    return bool(re.match(r"^(\[\d{1,3}\]|\d{1,3}\.\s|\(?\d{1,3}\)\s)", text))


# ------------------------------------------------------------------ 章节树

def build_sections(blocks):
    """由标题块生成章节树，返回 sections 与逐块 section_path。"""
    heads = [b for b in blocks if b.get("role") == "heading"]
    sections = []
    stack = []
    for b in blocks:
        if b.get("role") == "heading":
            while stack and stack[-1]["level"] >= b.get("level", 1):
                sec = stack.pop()
                sec["end_block"] = b["block_id"]
                sec["end_page"] = b["page"]
                sec["end_order"] = b["order"]
                sections.append(sec)
            stack.append({
                "section_id": b["block_id"],
                "title": b["text"],
                "level": b.get("level", 1),
                "start_block": b["block_id"],
                "start_page": b["page"],
                "start_order": b["order"],
                "heading_block": b["block_id"],
                "end_block": None,
            })
    while stack:
        sec = stack.pop()
        sec["end_block"] = blocks[-1]["block_id"] if blocks else None
        sec["end_page"] = blocks[-1]["page"] if blocks else None
        sec["end_order"] = blocks[-1]["order"] if blocks else None
        sections.append(sec)
    sections.sort(key=lambda s: s.get("start_order") or 0)
    for s in sections:
        s["n_blocks"] = max(0, (s.get("end_order") or 0) - (s.get("start_order") or 0) + 1)
    path_map = {}
    for s in sections:
        lo, hi = s.get("start_order") or 0, s.get("end_order") or 0
        for b in blocks:
            o = b.get("order") or 0
            if lo <= o <= hi and b.get("role") != "heading":
                cur = path_map.get(b["block_id"])
                if not cur or len(cur) < len([x for x in sections if (x.get("start_order") or 0) <= o <= (x.get("end_order") or 0)]):
                    path_map[b["block_id"]] = [x["title"] for x in sections
                                               if (x.get("start_order") or 0) <= o <= (x.get("end_order") or 0)]
    for b in blocks:
        b["section_path"] = path_map.get(b["block_id"], [])
    return sections, blocks


# ------------------------------------------------------------------ 作者/标题

def extract_title(page1_blocks):
    cands = [b for b in page1_blocks if b["type"] != "header"]
    if not cands:
        return None, []
    sizes = sorted({round(b["font_size"], 1) for b in cands}, reverse=True)
    if not sizes:
        return None, []
    top = max(b["font_size"] for b in cands)
    if top < 10.5:
        return None, []
    picked = [b for b in cands if abs(b["font_size"] - top) <= 0.6]
    picked = sorted(picked, key=lambda b: b["bbox"][1])[:4]
    # 标题可能跨多行：同一字号、相邻、间隔小则拼接
    out = picked[0]
    text = out["text"]
    bbox = list(out["bbox"])
    for nxt in picked[1:]:
        if nxt["bbox"][1] - bbox[3] <= 1.2 * out["font_size"] and not is_affiliation(nxt["text"]):
            text = T.norm_space(text + " " + nxt["text"])
            bbox = [min(bbox[0], nxt["bbox"][0]), min(bbox[1], nxt["bbox"][1]),
                    max(bbox[2], nxt["bbox"][2]), max(bbox[3], nxt["bbox"][3])]
            out["n_lines"] += 1
        else:
            break
    return {"text": text, "bbox": bbox, "block_id": out["block_id"], "font_size": out["font_size"]}, picked


def extract_authors(page1_blocks, title_block_id):
    """标题之后、Abstract 之前的作者区；不足 2 人返回 uncertain。"""
    seen_title = False
    zone = []
    for b in page1_blocks:
        if b["block_id"] == title_block_id:
            seen_title = True
            continue
        if not seen_title:
            continue
        if b.get("role") == "heading" or b["text"].lower().startswith(("abstract", "摘要")):
            break
        zone.append(b)
        if len(zone) > 8:
            break
    names = []
    for b in zone:
        cand = parse_author_line(b["text"])
        if cand:
            names.extend(cand)
    names = _dedupe(names)
    return {"authors": names, "authors_uncertain": len(names) < 2,
            "zone_blocks": [b["block_id"] for b in zone]}


def parse_author_line(text):
    t = T.norm_space(text)
    if not t or len(t) > 220:
        return []
    if is_affiliation(t):
        return []
    if re.search(r"\b(abstract|摘要)\b", t, re.I):
        return []
    # 去掉上标标记、邮箱、脚注符号
    t = re.sub(r"[\w\.-]+@[\w\.-]+", "", t)
    t = re.sub(r"[¹²³⁴⁵⁶⁷⁸⁹⁰\*\u2020\u2021\§\¶#]", "", t)
    t = re.sub(r"^\s*(?:and|&)\s+", "", t, flags=re.I)
    # 用 ; 或 , 或 and 切分
    parts = re.split(r"[;,]|\band\b", t)
    out = []
    for p in parts:
        p = T.norm_space(p)
        p = re.sub(r"\s*\d+\s*$", "", p)  # 尾部机构编号
        if not p:
            continue
        if not _is_person_name(p):
            continue
        out.append(p)
    return out


def _is_person_name(p):
    if len(p) > 40 or len(p) < 3:
        return False
    if any(w.lower() in p.lower() for w in AFFIL_WORDS):
        return False
    if re.search(r"\d", p) or "@" in p:
        return False
    tokens = p.split()
    if not 1 < len(tokens) <= 4:
        return False
    for tok in tokens:
        if tok.lower() in NAME_PARTICLES:
            continue
        if re.match(r"^[A-Z]\.?$", tok):
            continue
        if re.match(r"^[A-Z][a-z\u00c0-\u024f'\-]{1,}", tok):
            continue
        if re.match(r"^[\u3400-\u9fff]{2,3}$", tok):
            continue
        return False
    return True


def _dedupe(names):
    out, seen = [], set()
    for n in names:
        k = T.norm_key(n)
        if k in seen:
            continue
        seen.add(k)
        out.append(n)
    return out


# ------------------------------------------------------------------ 公式 LaTeX

GREEK = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta", "ε": r"\varepsilon",
    "ζ": r"\zeta", "η": r"\eta", "θ": r"\theta", "ι": r"\iota", "κ": r"\kappa",
    "λ": r"\lambda", "μ": r"\mu", "µ": r"\mu", "ν": r"\nu", "ξ": r"\xi", "π": r"\pi",
    "ρ": r"\rho", "σ": r"\sigma", "τ": r"\tau", "υ": r"\upsilon", "φ": r"\varphi",
    "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega",
    "Γ": r"\Gamma", "Δ": r"\Delta", "Θ": r"\Theta", "Λ": r"\Lambda", "Ξ": r"\Xi",
    "Π": r"\Pi", "Σ": r"\Sigma", "Φ": r"\Phi", "Ψ": r"\Psi", "Ω": r"\Omega",
}
SYMB = {
    "×": r"\times", "·": r"\cdot", "⋅": r"\cdot", "∙": r"\cdot", "≤": r"\leq",
    "≥": r"\geq", "≠": r"\neq", "≈": r"\approx", "≡": r"\equiv", "∞": r"\infty",
    "∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∮": r"\oint", "√": r"\sqrt{}",
    "∂": r"\partial", "∇": r"\nabla", "±": r"\pm", "∓": r"\mp", "∈": r"\in",
    "∉": r"\notin", "⊂": r"\subset", "⊃": r"\supset", "∪": r"\cup", "∩": r"\cap",
    "→": r"\to", "←": r"\leftarrow", "↔": r"\leftrightarrow", "⇒": r"\Rightarrow",
    "⇔": r"\Leftrightarrow", "∝": r"\propto", "°": r"^\circ", "′": r"'", "″": r"''",
    "…": r"\ldots", "∼": r"\sim", "⊥": r"\perp", "∥": r"\parallel", "∅": r"\emptyset",
}
SUPERSCRIPTS = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5",
                "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9", "⁻": "-", "⁺": "+"}
SUBSCRIPTS = {"₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4", "₅": "5",
              "₆": "6", "₇": "7", "₈": "8", "₉": "9"}


def _trans_char(ch):
    if ch in GREEK:
        return GREEK[ch], True
    if ch in SYMB:
        return SYMB[ch], True
    if ch in SUPERSCRIPTS:
        return "^{" + SUPERSCRIPTS[ch] + "}", True
    if ch in SUBSCRIPTS:
        return "_{" + SUBSCRIPTS[ch] + "}", True
    if ch in "&%#{}":
        return "\\" + ch, True
    if ch in "$^~\\":
        return "\\" + ch, True
    if ch == "\u2212":  # minus
        return "-", True
    if ch == "_":
        return "_", True
    if ord(ch) < 128:
        return ch, True
    return "", False


def to_latex(spans):
    """确定性转写：保留上下标与希腊字母；返回 (latex, dropped, transformed)。"""
    if not spans:
        return "", 0, 0
    size_max = max(s["size"] for s in spans)
    base = max({round(s["origin"][1], 1): len(T.squeeze(s["text"])) for s in spans}.items(),
               key=lambda kv: kv[1])[0]
    parts = []
    dropped = 0
    transformed = 0
    buf_sup, buf_sub = [], []

    def flush_script():
        nonlocal buf_sup, buf_sub, dropped
        if buf_sup:
            txt, d = _trans_text("".join(buf_sup))
            parts.append("^{" + txt + "}")
            dropped += d
            buf_sup = []
        if buf_sub:
            txt, d = _trans_text("".join(buf_sub))
            parts.append("_{" + txt + "}")
            dropped += d
            buf_sub = []

    for sp in sorted(spans, key=lambda s: s["x0"]):
        text = sp["text"]
        dy = sp["origin"][1] - base
        if sp["size"] <= 0.88 * size_max and dy <= -0.20 * size_max:
            buf_sub = []
            buf_sup.append(text.replace(" ", ""))
            continue
        if sp["size"] <= 0.88 * size_max and dy >= 0.14 * size_max:
            buf_sup = []
            buf_sub.append(text.replace(" ", ""))
            continue
        flush_script()
        txt, d = _trans_text(text)
        parts.append(txt)
        dropped += d

    flush_script()
    raw = "".join(parts)
    raw = re.sub(r"[ \t]+", " ", raw).strip()
    # X_abc → X_{abc}（保留原字符，不猜结构）
    def subfix(m):
        return m.group(1) + "_{" + m.group(2) + "}"

    if re.search(r"[A-Za-z0-9]_[A-Za-z0-9]", raw):
        raw = re.sub(r"([A-Za-z0-9])_([A-Za-z0-9]+)", subfix, raw)
        transformed += 1
    if raw.count("{") != raw.count("}"):
        return raw, dropped, transformed
    return raw, dropped, transformed


def _trans_text(text):
    out = []
    dropped = 0
    for ch in text:
        rep, ok = _trans_char(ch)
        if not ok:
            dropped += 1
        else:
            out.append(rep)
    return "".join(out), dropped


def latex_confidence(dropped, transformed, raw):
    if not raw:
        return "low"
    if dropped == 0:
        return "high" if transformed <= 2 else "medium"
    if dropped <= 2:
        return "medium"
    return "low"


# ------------------------------------------------------------------ 图

def detect_figures(page, drawings, page_rect, table_boxes):
    figs = []
    pw, ph = page_rect.width, page_rect.height
    try:
        images = page.get_images(full=True)
    except Exception:
        images = []
    for info in images:
        xref = info[0]
        try:
            rects = page.get_image_rects(xref)
        except Exception:
            rects = []
        for r in rects:
            box = [r.x0, r.y0, r.x1, r.y1]
            if T.bbox_area(box) < 0.02 * pw * ph:
                continue
            if any(T.bbox_overlap_ratio(box, t) > 0.5 for t in table_boxes):
                continue
            figs.append({"page": page.number + 1, "bbox": [round(v, 2) for v in box],
                         "kind": "raster", "n_items": 1})
    clusters = _cluster_drawings(drawings, table_boxes)
    for box, n in clusters:
        if T.bbox_area(box) >= 0.035 * pw * ph and n >= 6:
            figs.append({"page": page.number + 1, "bbox": [round(v, 2) for v in box],
                         "kind": "vector", "n_items": n})
    return _dedupe_figs(figs)


def _cluster_drawings(drawings, table_boxes):
    rects = []
    for d in drawings or []:
        r = d.get("rect")
        if r is None:
            continue
        box = [r.x0, r.y0, r.x1, r.y1]
        if T.bbox_area(box) < 400:
            continue
        if any(T.bbox_overlap_ratio(box, t) > 0.6 for t in table_boxes):
            continue
        rects.append((box, len(d.get("items", []))))
    groups = []
    for box, n in rects:
        placed = None
        for g in groups:
            if T.bbox_overlap(box, g["box"]) > 0.3 * min(T.bbox_area(box), T.bbox_area(g["box"])):
                placed = g
                break
        if placed:
            placed["box"] = [min(placed["box"][0], box[0]), min(placed["box"][1], box[1]),
                             max(placed["box"][2], box[2]), max(placed["box"][3], box[3])]
            placed["n"] += n
        else:
            groups.append({"box": box, "n": n})
    return [(g["box"], g["n"]) for g in groups]


def _dedupe_figs(figs):
    out = []
    for f in figs:
        if any(T.bbox_overlap_ratio(f["bbox"], x["bbox"]) > 0.7 for x in out):
            continue
        out.append(f)
    return out


def attach_figure_captions(figures, blocks):
    for f in figures:
        best = None
        for b in blocks:
            if not CAPTION_RE.match(b["text"]) or b["type"] != "caption":
                continue
            dy = f["bbox"][1] - b["bbox"][3]
            dy2 = b["bbox"][1] - f["bbox"][3]
            if -10 <= dy <= 60 or -10 <= dy2 <= 40:
                d = min(abs(dy), abs(dy2))
                if best is None or d < best[0]:
                    best = (d, b)
        if best:
            b = best[1]
            f["caption"] = b["text"]
            f["caption_block"] = b["block_id"]
            f["caption_bbox"] = b["bbox"]
            f["caption_position"] = "below" if b["bbox"][1] >= f["bbox"][3] else "above"
            f["figure_no"] = (CAPTION_RE.match(b["text"]).group(1) if CAPTION_RE.match(b["text"]) else None)
    return figures


# ------------------------------------------------------------------ 参考文献

def split_references(blocks):
    """把 reference 类型块按条目编号切分；没有编号的续行并入上一条（含被题注/表格打断的续行）。"""
    entries = []
    for b in blocks:
        if b["type"] != "reference":
            continue
        marker = _ref_marker(b["text"])
        if entries and not marker:
            entries[-1]["text"] = T.norm_space(entries[-1]["text"] + " " + b["text"])
            entries[-1]["bbox"] = [min(entries[-1]["bbox"][0], b["bbox"][0]),
                                   min(entries[-1]["bbox"][1], b["bbox"][1]),
                                   max(entries[-1]["bbox"][2], b["bbox"][2]),
                                   max(entries[-1]["bbox"][3], b["bbox"][3])]
            entries[-1]["n_lines"] += b["n_lines"]
            continue
        entries.append({"ref_id": "", "page": b["page"], "block_id": b["block_id"],
                        "bbox": b["bbox"], "text": b["text"], "n_lines": b["n_lines"],
                        "has_doi": bool(re.search(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", b["text"]))})
    for i, e in enumerate(entries, 1):
        e["ref_id"] = f"R{i}"
        e["marker"] = _ref_marker(e["text"])
        e["year"] = _ref_year(e["text"])
    return entries


def _ref_marker(text):
    m = re.match(r"^(\[\d{1,3}\]|\d{1,3}\.\s|\d{1,3}\))", text)
    return m.group(1).strip() if m else ""


def _ref_year(text):
    years = re.findall(r"\b(19\d{2}|20\d{2})\b", text or "")
    return int(years[-1]) if years else None


def find_reference_start(blocks):
    for i, b in enumerate(blocks):
        if REF_HEAD_RE.match(T.norm_space(b["text"])) and b["type"] == "title":
            return i
    return None
