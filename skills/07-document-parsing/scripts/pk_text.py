# -*- coding: utf-8 -*-
"""pk_text.py — 文本/坐标基础层：span 抽取、行重建、页边距、XY-cut 阅读顺序。

设计原则：
- 只依赖标准库；PyMuPDF 存在时作为主引擎，不存在时由 run.py 调用其它后端并降级。
- 一切几何量来自实际 PDF 坐标，不做估算。
"""

import re
import unicodedata


# ---------------------------------------------------------------- 文本工具

LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi",
             "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st"}


def norm_space(s):
    """折叠空白，但保留单个空格。"""
    if not s:
        return ""
    return re.sub(r"[ \t\u00a0\u2000-\u200b]+", " ", s).strip()


def squeeze(s):
    """去掉所有空白，用于字符账本比对。"""
    return re.sub(r"\s+", "", s or "")


def has_cjk(s):
    return bool(re.search(r"[\u3400-\u9fff]", s or ""))


def cjk_ratio(s):
    if not s:
        return 0.0
    n = len(re.findall(r"[\u3400-\u9fff]", s))
    return n / max(1, len(s))


def strip_ligatures(s):
    out = s or ""
    for k, v in LIGATURES.items():
        out = out.replace(k, v)
    return out


def unescape_unicode(s):
    """把 &#x2013; 这类实体解开（pdftotext -bbox 路径会带）。"""
    if not s:
        return ""
    s = re.sub(r"&#x([0-9A-Fa-f]{2,6});", lambda m: chr(int(m.group(1), 16)), s)
    s = re.sub(r"&#(\d{2,6});", lambda m: chr(int(m.group(1))), s)
    return s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')


def norm_key(s):
    """规范化用于重复检测：大小写、数字归一、空白折叠。"""
    s = norm_space(s or "").lower()
    s = re.sub(r"\d+", "#", s)
    return s


def bbox_of(spans):
    return [round(min(s["x0"] for s in spans), 2), round(min(s["y0"] for s in spans), 2),
            round(max(s["x1"] for s in spans), 2), round(max(s["y1"] for s in spans), 2)]


def bbox_area(b):
    return max(0.0, (b[2] - b[0])) * max(0.0, (b[3] - b[1]))


def bbox_overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h


def bbox_overlap_ratio(a, b):
    """a 被 b 覆盖的比例。"""
    inter = bbox_overlap(a, b)
    aa = bbox_area(a)
    return 0.0 if aa <= 0 else inter / aa


def contains_point(b, x, y, pad=0.0):
    return b[0] - pad <= x <= b[2] + pad and b[1] - pad <= y <= b[3] + pad


# ---------------------------------------------------------------- span 抽取

def spans_from_pymupdf(page):
    """返回 span 列表：文本、bbox、字号、字体、基线、flags。"""
    spans = []
    data = page.get_text("dict")
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for sp in line.get("spans", []):
                text = sp.get("text", "")
                if not text or not text.strip():
                    continue
                x0, y0, x1, y1 = [float(v) for v in sp["bbox"]]
                origin = sp.get("origin") or (x0, y1)
                spans.append({
                    "text": text,
                    "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                    "size": round(float(sp.get("size", 9.0)), 2),
                    "font": sp.get("font", ""),
                    "flags": int(sp.get("flags", 0)),
                    "origin": (round(float(origin[0]), 2), round(float(origin[1]), 2)),
                    "color": sp.get("color", 0),
                })
    return spans


def spans_from_pdfplumber(page):
    """pdfplumber 后端：只有字符级坐标，无字体名；字号用高度估计。"""
    spans = []
    words = page.extract_words(use_text_flow=False, keep_blank_chars=False,
                               extra_attrs=["size", "fontname"])
    for w in words:
        spans.append({
            "text": w.get("text", ""),
            "x0": float(w["x0"]), "y0": float(w["top"]),
            "x1": float(w["x1"]), "y1": float(w["bottom"]),
            "size": round(float(w.get("size") or (w["bottom"] - w["top"])), 2),
            "font": w.get("fontname") or "",
            "flags": 0,
            "origin": (float(w["x0"]), float(w["bottom"])),
            "color": 0,
        })
    return spans


WORD_RE = re.compile(r"(?s)<word ([^>]*)>([^<]*)</word>")


def spans_from_pdftotext_xml(xml):
    """poppler `pdftotext -bbox-layout` 的 XHTML 输出。字号缺失，用行高估算。"""
    spans = []
    for m in WORD_RE.finditer(xml):
        attrs, text = m.group(1), unescape_unicode(m.group(2))
        x0 = float(re.search(r'xMin="([^"]+)"', attrs).group(1))
        y0 = float(re.search(r'yMin="([^"]+)"', attrs).group(1))
        x1 = float(re.search(r'xMax="([^"]+)"', attrs).group(1))
        y1 = float(re.search(r'yMax="([^"]+)"', attrs).group(1))
        size = max(4.0, round(y1 - y0, 2))
        spans.append({"text": text + " ", "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                      "size": size, "font": "", "flags": 0,
                      "origin": (x0, y1), "color": 0})
    return spans


# ---------------------------------------------------------------- 行重建

def build_lines(spans, base_tol=2.0):
    """按基线聚成视觉行，再按横向间距切成"行片段"（防止双栏同一基线粘连）。"""
    if not spans:
        return []
    ordered = sorted(spans, key=lambda s: (s["origin"][1], s["x0"]))
    rows = []
    for sp in ordered:
        if rows and abs(rows[-1]["baseline"] - sp["origin"][1]) <= base_tol:
            rows[-1]["spans"].append(sp)
            # 基线做滑动平均，避免长行缓慢漂移
            rows[-1]["baseline"] = (rows[-1]["baseline"] * (len(rows[-1]["spans"]) - 1)
                                    + sp["origin"][1]) / len(rows[-1]["spans"])
        else:
            rows.append({"baseline": sp["origin"][1], "spans": [sp]})

    lines = []
    for row in rows:
        items = sorted(row["spans"], key=lambda s: s["x0"])
        chunks = [[items[0]]]
        for prev, cur in zip(items, items[1:]):
            gap = cur["x0"] - prev["x1"]
            limit = max(6.0, 0.55 * max(cur["size"], prev["size"]))
            if gap > limit:
                chunks.append([cur])
            else:
                chunks[-1].append(cur)
        for chunk in chunks:
            lines.append(_make_line(chunk, row["baseline"]))
    return lines


def _make_line(spans, baseline):
    spans = sorted(spans, key=lambda s: s["x0"])
    size = _weighted_size(spans)
    fonts = [s["font"] for s in spans if s["font"]]
    font = max(set(fonts), key=fonts.count) if fonts else ""
    bold = any(_is_bold(s) for s in spans)
    italic = any(s["flags"] & 2 for s in spans) or "Italic" in font or "Oblique" in font
    text = _join_spans(spans, size)
    supsub = _supsub_flags(spans, size)
    return {
        "x0": round(min(s["x0"] for s in spans), 2),
        "y0": round(min(s["y0"] for s in spans), 2),
        "x1": round(max(s["x1"] for s in spans), 2),
        "y1": round(max(s["y1"] for s in spans), 2),
        "baseline": round(baseline, 2),
        "text": text,
        "size": size,
        "font": font,
        "bold": bold,
        "italic": italic,
        "spans": spans,
        "chars": len(squeeze(text)),
        "sup": supsub["sup"],
        "sub": supsub["sub"],
        "math_ratio": _math_ratio(spans),
    }


def _weighted_size(spans):
    total = sum(max(1, len(squeeze(s["text"]))) for s in spans)
    if total == 0:
        return round(sum(s["size"] for s in spans) / len(spans), 2)
    acc = sum(s["size"] * max(1, len(squeeze(s["text"]))) for s in spans)
    return round(acc / total, 2)


def _is_bold(sp):
    if sp.get("flags", 0) & 16:
        return True
    return "Bold" in (sp.get("font") or "")


def _join_spans(spans, size):
    out = ""
    prev = None
    for sp in spans:
        t = sp["text"]
        if prev is not None:
            gap = sp["x0"] - prev["x1"]
            need_space = gap > 0.22 * max(size, 1) and not out.endswith(" ") and not t.startswith(" ")
            if need_space:
                out += " "
        out += t
        prev = sp
    return norm_space(out)


def _supsub_flags(spans, line_size):
    weights = {}
    for s in spans:
        k = round(s["origin"][1], 1)
        weights[k] = weights.get(k, 0) + max(1, len(squeeze(s["text"])))
    if not weights:
        return {"sup": False, "sub": False}
    base = max(weights, key=weights.get)
    sup = sub = False
    for s in spans:
        if s["size"] > 0.9 * line_size:
            continue
        dy = s["origin"][1] - base
        if dy <= -0.22 * line_size:
            sup = True
        elif dy >= 0.16 * line_size:
            sub = True
    return {"sup": sup, "sub": sub}


MATH_FONT_HINTS = ("math", "symbol", "cmmi", "cmsy", "cmex", "msam", "msbm",
                   "stix", "asana", "euclid", "latinmodern-math", "cambria math")
MATH_CHARS = set("=+−-±∓×÷⋅∙≤≥≠≈≡∼∞∑∏∫∮√∂∇∈∉⊂⊃∪∩→←↔⇒⇐⇔∝°′″")


def _math_ratio(spans):
    total = sum(max(1, len(squeeze(s["text"]))) for s in spans)
    if total == 0:
        return 0.0
    n = 0
    for s in spans:
        font = (s["font"] or "").lower()
        if any(h in font for h in MATH_FONT_HINTS):
            n += len(squeeze(s["text"]))
            continue
        n += sum(1 for ch in s["text"] if ch in MATH_CHARS
                 or "\u0370" <= ch <= "\u03ff")
    return round(n / total, 3)


# ---------------------------------------------------------------- 页边距

def margin_candidates(lines, page_w, page_h, top=0.075, bottom=0.085):
    """按位置挑出可能属于页眉/页脚的候选行（是否真剔除由跨页重复决定）。"""
    out = []
    for ln in lines:
        if ln["y1"] <= page_h * top + 1:
            ln["margin"] = "top"
            out.append(ln)
        elif ln["y0"] >= page_h * (1 - bottom) - 1:
            ln["margin"] = "bottom"
            out.append(ln)
        else:
            ln["margin"] = ""
    return out


def is_page_number_text(text):
    t = norm_space(text)
    return bool(re.match(r"^(page\s*)?\d{1,4}(\s*(/|of)\s*\d{1,4})?$", t, re.I))


def running_head_keys(all_lines_by_page):
    """跨页重复（数字归一后）出现的页边行 → header/footer。"""
    keys = {}
    for pno, lines in all_lines_by_page.items():
        for ln in lines:
            if not ln.get("margin"):
                continue
            k = norm_key(ln["text"])
            if len(k) < 2:
                continue
            keys.setdefault(k, set()).add(pno)
    return keys


# ---------------------------------------------------------------- XY-cut

def _x_gaps(lines, min_gap=11.0):
    ivs = sorted((l["x0"], l["x1"]) for l in lines)
    gaps = []
    right = ivs[0][1]
    for x0, x1 in ivs[1:]:
        if x0 - right >= min_gap:
            gaps.append((right, x0))
        right = max(right, x1)
    return gaps


def _y_gaps(lines, min_gap):
    ivs = sorted((l["y0"], l["y1"]) for l in lines)
    gaps = []
    bottom = ivs[0][1]
    for y0, y1 in ivs[1:]:
        if y0 - bottom >= min_gap:
            gaps.append((bottom, y0))
        bottom = max(bottom, y1)
    return gaps


def _median(values, default=0.0):
    vals = sorted(values)
    if not vals:
        return default
    mid = len(vals) // 2
    return vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2


def xy_cut(lines, depth=0, cuts=None):
    """递归 XY-cut。只在"完整二分"（没有任何行跨越缝隙）时切开，防止把插图区误判成栏。

    cuts 收集实际采用过的竖直缝隙，作为阅读顺序的可复核证据。
    """
    if cuts is None:
        cuts = []
    if len(lines) <= 2 or depth > 10:
        return sorted(lines, key=lambda l: (round(l["y0"], 1), l["x0"]))

    gaps = _x_gaps(lines)
    if gaps:
        g0, g1 = max(gaps, key=lambda g: g[1] - g[0])
        left = [l for l in lines if l["x1"] <= g0 + 0.6]
        right = [l for l in lines if l["x0"] >= g1 - 0.6]
        left_prose = sum(1 for l in left if len((l.get("text") or "").split()) >= 3)
        right_prose = sum(1 for l in right if len((l.get("text") or "").split()) >= 3)
        if (len(left) >= 2 and len(right) >= 2 and len(left) + len(right) == len(lines)
                and left_prose >= 2 and right_prose >= 2):
            cuts.append({"x0": round(g0, 1), "x1": round(g1, 1), "depth": depth})
            return xy_cut(left, depth + 1, cuts) + xy_cut(right, depth + 1, cuts)

    mh = _median([l["y1"] - l["y0"] for l in lines], 10.0)
    min_gap = max(5.5, 0.42 * mh)
    hgaps = _y_gaps(lines, min_gap)
    if hgaps:
        g0, g1 = max(hgaps, key=lambda g: g[1] - g[0])
        top = [l for l in lines if l["y1"] <= g0 + 0.6]
        bottom = [l for l in lines if l["y0"] >= g1 - 0.6]
        if top and bottom and len(top) + len(bottom) == len(lines):
            return xy_cut(top, depth + 1, cuts) + xy_cut(bottom, depth + 1, cuts)

    return sorted(lines, key=lambda l: (round(l["y0"], 1), l["x0"]))


def _find_gutter(lines, page_w):
    """找栏缝：左右各 >=3 行、跨越缝的行 <=12%、两栏各占页宽 >=22%。

    xy_cut 要求"完整二分"（整页没有任何行跨越缝隙），遇到通栏标题、通栏摘要、
    跨栏图表时永远切不开，退回 y 序就会把左右栏按行号交替拼起来。这里单独识别栏缝，
    再由 _order_two_columns 按"通栏行分带 + 带内先左后右"排序。

    额外要求两侧都有至少 2 条“像正文”的行（>=3 词），避免单栏页里的多列表格
    被当成两栏，导致同一段被 column-change 拆开。
    """
    if len(lines) < 6:
        return None

    def prose_lines(group):
        return [l for l in group if len((l.get("text") or "").split()) >= 3]

    edges = sorted({round(v, 1) for l in lines for v in (l["x0"], l["x1"])})
    best = None
    for a, b in zip(edges, edges[1:]):
        if b - a < 8.0:
            continue
        left = [l for l in lines if l["x1"] <= a + 1.0]
        right = [l for l in lines if l["x0"] >= b - 1.0]
        if len(left) < 3 or len(right) < 3:
            continue
        if len(prose_lines(left)) < 2 or len(prose_lines(right)) < 2:
            continue
        cross = len(lines) - len(left) - len(right)
        if cross > 0.12 * len(lines):
            continue
        lw = max(l["x1"] for l in left) - min(l["x0"] for l in left)
        rw = max(l["x1"] for l in right) - min(l["x0"] for l in right)
        if lw < 0.22 * page_w or rw < 0.22 * page_w:
            continue
        score = (len(left) + len(right), -cross, b - a)
        if best is None or score > best[0]:
            best = (score, a, b)
    return (best[1], best[2]) if best else None


def _order_two_columns(lines, g0, g1):
    """通栏行作分隔带，带内左栏全部在上、右栏全部在下。"""
    lid = {id(l) for l in lines if l["x1"] <= g0 + 1.0}
    rid = {id(l) for l in lines if l["x0"] >= g1 - 1.0}
    left = [l for l in lines if id(l) in lid]
    right = [l for l in lines if id(l) in rid]
    span = [l for l in lines if id(l) not in lid and id(l) not in rid]
    span.sort(key=lambda l: (round(l["y0"], 1), l["x0"]))

    def mid(l):
        return (l["y0"] + l["y1"]) / 2.0

    edges = [float("-inf")] + [l["y1"] for l in span] + [float("inf")]
    out = []
    for i in range(len(edges) - 1):
        y0, y1 = edges[i], edges[i + 1]
        out.extend(sorted([l for l in left if y0 <= mid(l) < y1],
                          key=lambda l: (round(l["y0"], 1), l["x0"])))
        out.extend(sorted([l for l in right if y0 <= mid(l) < y1],
                          key=lambda l: (round(l["y0"], 1), l["x0"])))
        if i < len(span):
            out.append(span[i])
    return out


def page_order(lines, page_w, page_h):
    """返回 (有序行, 阅读顺序证据)。"""
    body = [l for l in lines if not l.get("margin")]
    if not body:
        return ([l for l in lines], {"rule": "empty", "gutters": [], "n_columns": 0})
    cuts = []
    gut = _find_gutter(body, page_w)
    if gut:
        ordered = _order_two_columns(body, gut[0], gut[1])
        cuts = [{"x0": round(gut[0], 1), "x1": round(gut[1], 1), "depth": 0, "rule": "gutter"}]
        rule = "gutter-columns"
    else:
        ordered = xy_cut(body, cuts=cuts)
        rule = "xy-cut"
    margins = [l for l in lines if l.get("margin")]
    head = [l for l in margins if l["margin"] == "top"]
    foot = [l for l in margins if l["margin"] == "bottom"]
    final = head + ordered + foot
    gutters = sorted({(c["x0"], c["x1"]) for c in cuts})
    n_cols = len(gutters) + 1 if gutters else 1
    if not gutters:
        rule = "y-order"
    return final, {"rule": rule, "gutters": [{"x0": a, "x1": b} for a, b in gutters],
                   "n_columns": n_cols, "cuts": cuts}


# ---------------------------------------------------------------- 分栏判定

def assign_column(line, gutters):
    idx = 0
    for g in gutters:
        if line["x1"] <= g["x0"] + 2:
            break
        idx += 1
    return idx


# ---------------------------------------------------------------- 段落合并

def should_break_paragraph(prev, cur, col_gap, col_width):
    """判断两行之间是否断段，返回 (bool, reason)。"""
    gap = cur["y0"] - prev["y1"]
    size = max(prev["size"], cur["size"])
    if abs(prev["size"] - cur["size"]) > 0.6:
        return True, "font-size-change"
    if gap > 0.62 * size:
        return True, "vertical-gap"
    indent = cur["x0"] - prev["x0"]
    if indent > 0.95 * size and prev["text"] and not prev["text"].endswith("-"):
        return True, "indent"
    if indent < -0.95 * size:
        return True, "outdent"
    if prev["text"].endswith((".", "?", "!", "。", "？", "！")) and gap > 0.34 * size and len(prev["text"]) > 58:
        return True, "sentence-end+gap"
    return False, ""


def join_lines(prev_text, cur_text):
    """段落内两行拼接；行末连字符按英语分词规则还原。"""
    p = prev_text.rstrip()
    c = cur_text.lstrip()
    if p.endswith("-") and len(p) >= 2 and p[-2].isalpha():
        if c[:1].islower():
            return p[:-1] + c, True
        return p[:-1] + c, True
    return norm_space(p + " " + c), False
