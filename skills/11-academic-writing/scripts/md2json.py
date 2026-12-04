# -*- coding: utf-8 -*-
"""Markdown -> manuscript.json (+ auto argument map).

Writing a paper as plain Markdown is far more natural for a model than
hand-assembling nested JSON. This converter accepts a Markdown manuscript and
emits the documented manuscript.json shape, so the pipeline can never break on
a bracket typo.

Usage:
  python3 md2json.py --work /app/work                  # reads work/manuscript.md
  python3 md2json.py --src draft.md --work /app/work --argument auto

Accepted heading styles: "# 1 引言", "## Abstract", "**摘要**", or a bare
"引言" line. Section names in Chinese and English are both mapped.
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common  # noqa: E402

# heading keyword -> canonical role; order matters (first hit wins)
ROLE_WORDS = [
    ("abstract", ("摘要", "abstract", "概要")),
    ("introduction", ("引言", "前言", "背景", "introduction", "background")),
    ("methods", ("方法", "材料与方法", "对象与方法", "资料与方法", "method",
                 "material", "patients and methods")),
    ("results", ("结果", "result", "finding")),
    ("discussion", ("讨论", "discussion")),
    ("conclusion", ("结论", "小结", "conclusion", "summary")),
    ("references", ("参考文献", "文献", "reference", "bibliography")),
    ("limitations", ("局限", "不足", "limitation", "strength and limitation")),
    ("acknowledgement", ("致谢", "acknowledg")),
    ("funding", ("基金", "资助", "funding", "grant")),
]

HEAD_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
BOLD_RE = re.compile(r"^\s{0,3}\*\*(.{1,40}?)\*\*\s*[:：]?\s*$")
NUM_HEAD_RE = re.compile(
    r"^\s{0,3}(?:\d+[.、)]?\s*|[一二三四五六七八九十]+[、.]\s*)?"
    r"(摘要|引言|前言|背景|方法|材料与方法|对象与方法|资料与方法|结果|讨论|"
    r"结论|小结|参考文献|局限|不足|致谢|Abstract|Introduction|Background|"
    r"Methods?|Materials? and Methods?|Results?|Discussion|Conclusions?|"
    r"References?|Limitations?|Acknowledg\w*)\s*[:：]?\s*$", re.I)
FIG_RE = re.compile(r"^\s*(图|表|Fig(?:ure)?\.?|Table)\s*([0-9]+[A-Za-z]?)\s*[.、:：]?\s*(.+)$",
                    re.I)
CITE_FIX = re.compile(r"\[\s*(\d+(?:\s*[,，;；\-–]\s*\d+)*)\s*\]")


def canon_role(heading):
    low = heading.strip().lower()
    low = re.sub(r"^[\d.\s、]+", "", low)
    for role, words in ROLE_WORDS:
        for w in words:
            if low.startswith(w.lower()):
                return role
    return ""


def tidy_cites(text):
    def fix(m):
        body = re.sub(r"\s+", "", m.group(1))
        body = body.replace("，", ",").replace("；", ",").replace(";", ",")
        body = body.replace("–", "-")
        return "[%s]" % body
    return CITE_FIX.sub(fix, text)


def _collect_caption(para, figs, tabs):
    """Register a 'Table 1.' / '图1' caption line without touching the prose."""
    flat = re.sub(r"\*+", "", para).strip()
    mm = FIG_RE.match(flat)
    if not mm:
        return
    kind = "figures" if mm.group(1).lower().startswith(("图", "fig")) else "tables"
    entry = {"id": mm.group(2), "caption": flat, "source": ""}
    target = figs if kind == "figures" else tabs
    if all(e["id"] != entry["id"] for e in target):
        target.append(entry)


def parse_markdown(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    title, case_id, abstract = "", "", ""
    sections, refs, figs, tabs, warns = [], [], [], [], []
    cur = None          # {"heading":..., "lines":[...]}

    def flush():
        nonlocal cur
        if cur is None:
            return
        body = [ln.strip() for ln in cur["lines"] if ln.strip()]
        sections.append({"heading": cur["heading"], "paragraphs": body})
        cur = None

    for raw in lines:
        line = raw.rstrip()
        if not line.strip():
            if cur is not None and cur["lines"] and cur["lines"][-1] != "":
                cur["lines"].append("")
            continue
        head = ""
        m = HEAD_RE.match(line)
        if m:
            head = m.group(2).strip()
            if not title and not canon_role(head) and len(m.group(1)) == 1 and not sections:
                title = head
                continue
        elif BOLD_RE.match(line):
            head = BOLD_RE.match(line).group(1).strip()
        elif NUM_HEAD_RE.match(line):
            head = line.strip().rstrip(":：")
        if head:
            flush()
            cur = {"heading": head, "lines": []}
            continue
        # front matter before any section
        if cur is None and re.match(r"^\s*(case_id|title|标题)\s*[:：]", line, re.I):
            key, val = re.split(r"[:：]", line, 1)
            key, val = key.strip().lower(), val.strip()
            if key == "case_id":
                case_id = val
            else:
                title = val
            continue
        if cur is None:
            cur = {"heading": "", "lines": []}
        cur["lines"].append(tidy_cites(line))
    flush()

    # ---- split reference block, hoist abstract / caption blocks out of body
    out_sections = []
    for sec in sections:
        role = canon_role(sec["heading"])
        if role == "references":
            items = []
            for para in sec["paragraphs"]:
                for ln in para.split("\n"):
                    ln = ln.strip()
                    if ln:
                        items.append(ln)
            refs = [common.parse_reference_line(x, i) for i, x in enumerate(items, 1)]
            continue
        if role == "abstract":
            abstract = "\n\n".join(sec["paragraphs"]).strip()
            continue
        if re.match(r"^\s*(表|图|Tables?|Figures?)\s*$", sec["heading"], re.I):
            for para in sec["paragraphs"]:
                _collect_caption(para, figs, tabs)
            continue
        out_sections.append(sec)

    # ---- figures / tables declared anywhere in the body
    for sec in out_sections:
        for para in sec["paragraphs"]:
            _collect_caption(para, figs, tabs)

    lims = []
    for sec in out_sections:
        if canon_role(sec["heading"]) != "limitations":
            continue
        for para in sec["paragraphs"]:
            for sent in common.split_sentences(para):
                if len(sent) >= 12:
                    lims.append(sent.strip())
    if not lims:
        # no explicit limitation section: harvest sentences that state a limit
        cues = ("局限", "限制", "不足", "难以", "无法", "不能", "单中心", "样本量",
                "未设", "未做", "外推", "混杂", "偏倚", "limitation", "cannot",
                "unable", "single-cent", "small sample")
        for sec in out_sections:
            if canon_role(sec["heading"]) not in ("discussion", "conclusion"):
                continue
            for para in sec["paragraphs"]:
                for sent in common.split_sentences(para):
                    low = sent.lower()
                    if len(sent) >= 15 and any(c in low for c in cues):
                        lims.append(sent.strip())
        lims = lims[:5]
        if lims:
            warns.append("未找到独立“局限”章节，已从讨论/结论中抽取 %d 条限制句" % len(lims))
    if not out_sections:
        warns.append("未识别到任何章节标题，检查 Markdown 是否使用 # / ## 标题行")
    return {
        "case_id": case_id,
        "title": title,
        "abstract": abstract,
        "sections": out_sections,
        "figures": figs,
        "tables": tabs,
        "references": refs,
        "limitations": lims,
    }, warns


def build_argument(ms, mats):
    """Derive claims from sentences that carry data, with material citations.

    One claim per data-bearing sentence, one evidence row per distinct value so
    that every number in the results can be traced back to a material line.
    Only genuine material roles are cited: the task text and the kit's own
    artefacts must never become the source of a scientific number.
    """
    import material_index
    files = [f for f in (mats.get("files") or [])
             if (f.get("role") in ("protocol", "data", "figure_table", "reference")
                 and not f.get("rel", "").endswith(("manuscript.json", "draft.json")))]
    lines = []
    for f in files:
        rel = f.get("rel") or ""
        for i, ln in enumerate((f.get("text") or "").split("\n"), 1):
            if ln.strip():
                lines.append((rel, i, ln.strip()))
    claims, evidence, seen = [], [], {}

    def significant(val):
        return "." in val or len(val.replace(",", "")) >= 2

    def locate(val):
        """Find the first material line holding this exact number token."""
        for rel, i, ln in lines:
            for m in material_index.NUM.finditer(ln):
                if m.group(0).replace(",", "") == val.replace(",", ""):
                    return "%s:%d" % (rel, i), ln[:140]
        return "", ""

    for sec in ms.get("sections") or []:
        role = canon_role(sec.get("heading", "")) or ""
        if role not in ("results", "discussion", "conclusion"):
            continue
        for para in sec.get("paragraphs") or []:
            for sent in common.split_sentences(para):
                vals = [v for v in (m.group(0)
                                    for m in material_index.NUM.finditer(sent))
                        if significant(v)]
                if not vals:
                    continue
                support, eids = [], []
                cid = "C%d" % (len(claims) + 1)
                for val in dict.fromkeys(vals):
                    hit, quote = locate(val)
                    if not hit:
                        continue
                    key = (val, hit)
                    if key not in seen:
                        seen[key] = "E%d" % (len(evidence) + 1)
                        evidence.append({"evidence_id": seen[key],
                                         "claim_id": cid,
                                         "claim": sent.strip()[:160],
                                         "value": val, "unit": "",
                                         "location": hit, "quote": quote})
                    eids.append(seen[key])
                    if hit not in support:
                        support.append(hit)
                claims.append({
                    "claim_id": cid,
                    "claim": sent.strip()[:160],
                    "section": role,
                    "status": "supported" if support else "unsupported",
                    "support": support,
                    "evidence_ids": eids,
                })
    return {"argument_map": claims, "evidence": evidence}


def fallback_title(mats):
    """Recover a title when the Markdown has none.

    A paper whose title lives only in the task text would otherwise fail the
    title check for a reason the author never intended.
    """
    files = mats.get("files") or []
    for f in files:
        txt = f.get("text") or ""
        for ln in txt.split("\n"):
            m = re.match(r"\s*(?:title|标题|题目|论文题目)\s*[:：]\s*(.+)$", ln, re.I)
            if m and m.group(1).strip():
                return m.group(1).strip()[:120]
        m = re.search(r'"task_title"\s*:\s*"([^"]{4,120})"', txt)
        if m:
            return m.group(1).strip()
    for f in files:
        if f.get("role") != "requirements":
            continue
        txt = f.get("text") or ""
        m = re.search(r"(?:主题|研究题目|论文题目)\s*[:：]\s*([^\n。]{4,90})", txt)
        if m:
            return m.group(1).strip()
        for ln in txt.split("\n"):
            m = re.match(r"^\s*#\s+(.{4,90})$", ln)
            if m:
                return m.group(1).strip()
    return ""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--src", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--argument", default="auto", choices=("auto", "off"))
    args = ap.parse_args(argv)

    src = args.src or os.path.join(args.work, "manuscript.md")
    if not os.path.isfile(src):
        for name in ("draft.md", "paper.md", "manuscript.txt", "draft.txt"):
            cand = os.path.join(args.work, name)
            if os.path.isfile(cand):
                src = cand
                break
    if not os.path.isfile(src):
        print("NO_MARKDOWN 未找到 manuscript.md；可直接写 work/manuscript.json")
        return 0

    text, note = common.read_text(src)
    if not text.strip():
        print("EMPTY_MARKDOWN %s (%s)" % (src, note))
        return 0
    ms, warns = parse_markdown(text)
    if not ms["title"]:
        fallback = fallback_title(common.read_json(
            os.path.join(args.work, "materials.json"), {}) or {})
        if fallback:
            ms["title"] = fallback
            warns.append("Markdown 缺标题行，已从任务/案例中取标题：%s" % fallback[:40])
    dst = args.out or os.path.join(args.work, "manuscript.json")
    common.write_json(dst, ms)

    words = 0
    for sec in ms["sections"]:
        for p in sec["paragraphs"]:
            words += len(re.findall(r"[\u4e00-\u9fff]", p))
            words += len(re.findall(r"[A-Za-z][A-Za-z\-']+", p))
    print("MD2JSON_OK src=%s -> %s sections=%d refs=%d figs=%d tables=%d lims=%d words=%d"
          % (os.path.basename(src), os.path.basename(dst), len(ms["sections"]),
             len(ms["references"]), len(ms["figures"]), len(ms["tables"]),
             len(ms["limitations"]), words))
    for w in warns:
        print("WARN " + w)

    arg_path = os.path.join(args.work, "argument.json")
    if args.argument == "auto" and not os.path.isfile(arg_path):
        mats = common.read_json(os.path.join(args.work, "materials.json"), {}) or {}
        arg = build_argument(ms, mats)
        common.write_json(arg_path, arg)
        print("ARGUMENT_OK claims=%d evidence=%d"
              % (len(arg["argument_map"]), len(arg["evidence"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
