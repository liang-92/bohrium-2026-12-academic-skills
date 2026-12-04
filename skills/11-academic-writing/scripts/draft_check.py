# -*- coding: utf-8 -*-
"""Step 4: deterministic fact check of the manuscript.

Usage:
  python3 draft_check.py --work /app/work --out /app/work/fact_check.json
  python3 draft_check.py --selftest          # 5 synthetic flaw cases

Checks: section completeness/order, citation<->reference both ways, figure/table
numbering and dangling refs, numbers/units against the material index, evidence
file:line quoting, planned-vs-done tense, abstract-vs-results numbers,
specific limitations, word limits.
"""
import argparse
import json
import os
import re
import sys
from decimal import Decimal, InvalidOperation

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import material_index  # noqa: E402
import outline as outline_mod  # noqa: E402

NUM = material_index.NUM
UNIT = material_index.UNIT
BRACKET = re.compile(r"\[([0-9][0-9,\s\-–]*)\]")
AUTHOR_YEAR = re.compile(
    r"[\(（]([A-Z][A-Za-z\-]+)(?:\s+et\s+al\.?)?[^()（）]{0,40}?(\d{4})[\)）]|"
    r"([A-Z][A-Za-z\-]+)\s+et\s+al\.?,?\s*[\(（]?(\d{4})[\)）]?")
FIG_MENTION = re.compile(r"(?:Fig(?:ure)?\.?|图)\s*(\d+[A-Ca-c]?)", re.I)
TAB_MENTION = re.compile(r"(?:Table|表)\s*(\d+[A-Ca-c]?)", re.I)
STRUCT_REF = re.compile(r"(?:Fig(?:ure)?\.?|Table|图|表)\s*\d+[A-Ca-c]?", re.I)
FUTURE = re.compile(r"将(?:会)?|拟|计划|预计|预期|有望|will\b|plan(?:s|ned)?\s+to|"
                    r"is\s+expected\s+to|are\s+expected\s+to", re.I)
PAST = re.compile(r"已经|已(?:观察|检测|发现|完成|实施)|observed|was\s+|were\s+", re.I)
SPECIFIC_LIM = re.compile(r"样本|例数|设计|随访|剂量|浓度|条件|人群|时间窗|单中心|"
                          r"非随机|测量|统计|偏倚|混杂|外推|cohort|sample|dose|"
                          r"follow-?up|single-?cent|non-?random|安慰剂|盲法|对照|"
                          r"周期|终点|依从性|placebo|blind", re.I)


def canon_section(heading):
    # strip "1." / "2.3" / "IV." prefixes only when a delimiter follows, so an
    # English heading such as "Introduction" is not read as Roman numeral "I"
    h = re.sub(r"^\s*(?:\d+(?:\.\d+)*|[IVX]+|[ivx]+)(?=[.)、\s])\s*[.)、]?\s*",
               "", str(heading)).strip().lower()
    for canon, names in outline_mod.CANON.items():
        for name in names:
            if str(name).lower() in h:
                return canon
    return "other"


def ref_id(ref, idx):
    raw = str(ref.get("id") or ref.get("label") or "").strip()
    if raw:
        return raw.strip("[] ")
    return str(idx)


def norm_id(x):
    return str(x).replace("Fig.", "").replace("Figure", "").replace("图", "") \
        .replace("Table", "").replace("表", "").strip(" []")


def find_file(rel, files):
    """Resolve a material rel path, tolerating subdirs/basename-only refs."""
    if rel in files:
        return files[rel]
    base = os.path.basename(rel)
    hits = [v for k, v in files.items()
            if k.endswith("/" + rel) or os.path.basename(k) == base]
    return hits[0] if len(hits) == 1 else None


def iter_significant(text):
    """Numbers that carry data: decimals, >=4 digits, unit-bearing, or p/r stats.

    Bare small integers such as '2型' are structural words, not data; enforcing
    them causes false 'number_unsourced' on ordinary Chinese prose.
    """
    for m in NUM.finditer(text):
        raw = m.group(0)
        before = text[max(0, m.start() - 4):m.start()]
        if ("." in raw or len(raw.replace(",", "")) >= 4
                or UNIT.match(text, m.start())
                or re.search(r"(?:p|r|OR|HR|β)\s*[=:]\s*$", before, re.I)):
            yield num_key(raw), raw, m.start()


def expand_numbers(body):
    out = []
    for part in body.replace("–", "-").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = [x.strip() for x in part.split("-", 1)]
            if a.isdigit() and b.isdigit() and 0 <= int(b) - int(a) <= 80:
                out.extend(str(n) for n in range(int(a), int(b) + 1))
                continue
        out.append(part)
    return out


def cited_keys(text):
    keys = set()
    for m in BRACKET.finditer(text):
        keys.update(expand_numbers(m.group(1)))
    for m in AUTHOR_YEAR.finditer(text):
        name = (m.group(1) or m.group(3) or "").lower()
        year = m.group(2) or m.group(4)
        if name and year:
            keys.add("%s%s" % (name, year))
    return keys


def prose_of(manuscript):
    parts = [manuscript.get("title", ""), manuscript.get("abstract", "")]
    for s in manuscript.get("sections") or []:
        for p in s.get("paragraphs") or []:
            parts.append(p)
    for f in manuscript.get("figures") or []:
        parts.append(f.get("caption", ""))
    for t in manuscript.get("tables") or []:
        parts.append(t.get("caption", ""))
    return "\n".join(parts)


def section_text(manuscript, canon):
    out = []
    if canon == "abstract":
        return manuscript.get("abstract", "")
    for s in manuscript.get("sections") or []:
        if canon_section(s.get("heading")) == canon:
            out.append("\n".join(s.get("paragraphs") or []))
    return "\n".join(out)


def clean_for_numbers(text):
    text = BRACKET.sub(" ", text)
    text = STRUCT_REF.sub(" ", text)
    text = re.sub(r"(?m)^\s*\d+(?:\.\d+)*[.)、]?\s+", " ", text)
    return text


def num_key(token):
    token = token.replace(",", "")
    try:
        d = Decimal(token)
        if d == d.to_integral_value():
            return str(int(d))
        return format(d.normalize(), "f")
    except (InvalidOperation, ValueError):
        return token


def _issue(issues, code, severity, location, detail, fix):
    issues.append({"code": code, "severity": severity, "location": location,
                   "detail": detail, "fix": fix})


NUM_PREFIX = re.compile(r"(?:α|alpha|p|q)\s*[<>=≤≥]\s*$|显著性水平|检验水准|"
                        r"置信(?:区间|水平)|confidence\s+(?:interval|level)|CI\s*[:：]?\s*$",
                        re.I)
STAT_VALUES = {"0.05", "0.01", "0.001", "1.96", "2.58"}


def is_stat_convention(text, pos, raw):
    """α=0.05、95% CI 这类约定常数不是本研究数据，不该要材料出处。"""
    key = num_key(raw)
    before = text[max(0, pos - 10):pos]
    after = text[pos + len(raw):pos + len(raw) + 12]
    if key in STAT_VALUES and (NUM_PREFIX.search(before)
                               or re.match(r"\s*%(?:\s*CI|\s*置信)", after, re.I)):
        return True
    if key in ("95", "99") and re.match(r"\s*%\s*(?:CI|置信|confidence)", after, re.I):
        return True
    return False


def check(manuscript, argument, materials, outline, targets=None):
    ms = common.normalize_manuscript(manuscript)
    arg = argument if isinstance(argument, dict) else {}
    mats = materials if isinstance(materials, dict) else {}
    outl = outline if isinstance(outline, dict) else {}
    issues = []
    files = {f["rel"]: f for f in mats.get("files", [])}
    numbers_idx = mats.get("number_index", {})
    units_idx = mats.get("unit_index", {})
    required = outl.get("required_sections") or []
    # 只写单节的任务：缺其他章节不是缺陷，只有点名的章节才要求齐。
    target_set = set(targets or [])
    needed = [s for s in required if not target_set or s in target_set]
    checks = {}

    # ---------- sections ----------
    sections = ms.get("sections") or []
    present = [canon_section(s.get("heading")) for s in sections]
    if str(ms.get("abstract") or "").strip():
        present.append("abstract")
    missing = [s for s in needed if s not in present and s != "references"]
    checks["sections_complete"] = not missing
    for s in missing:
        _issue(issues, "section_missing", "critical", "manuscript.sections",
               "缺必需章节：%s" % s, "补写该节，或在 uncertainties 说明材料不足")
    checks["sections_nonempty"] = all((s.get("paragraphs") or []) and
                                     any(p.strip() for p in s.get("paragraphs"))
                                     for s in sections)
    if not checks["sections_nonempty"]:
        _issue(issues, "section_empty", "critical", "manuscript.sections",
               "存在空章节", "每节至少一段可读正文")
    order_ok = True
    lo = -1
    order = [s for s in ["introduction", "methods", "results",
                         "discussion", "conclusion"] if s in required]
    for s in [canon_section(x.get("heading")) for x in sections]:
        if s in order:
            pos = order.index(s)
            if pos < lo:
                order_ok = False
            lo = pos
    checks["section_order"] = order_ok
    if not order_ok:
        _issue(issues, "section_order", "major", "manuscript.sections",
               "章节顺序与任务要求不一致", "按 %s 重排" % "→".join(order))

    checks["title_present"] = bool(str(ms.get("title") or "").strip()) or bool(target_set)
    if not checks["title_present"]:
        _issue(issues, "title_missing", "critical", "manuscript.title",
               "标题为空", "给出与材料一致的标题")
    abstract = ms.get("abstract") or ""
    checks["abstract_present"] = len(abstract.strip()) >= 80 or (
        bool(target_set) and "abstract" not in target_set)
    if not checks["abstract_present"]:
        _issue(issues, "abstract_short", "major", "manuscript.abstract",
               "摘要过短或为空（%d 字符）" % len(abstract.strip()),
               "按背景-方法-结果-结论写 ≥80 字符")

    # ---------- references & citations ----------
    refs = ms.get("references") or []
    ids, dup = [], []
    for i, r in enumerate(refs, 1):
        rid = ref_id(r, i)
        if rid in ids:
            dup.append(rid)
        ids.append(rid)
    checks["reference_ids_unique"] = not dup
    if dup:
        _issue(issues, "reference_duplicate_id", "major",
               "manuscript.references", "重复编号: %s" % dup,
               "合并或重新编号")
    need_refs = "references" in required and (not target_set or "references" in target_set)
    checks["references_present"] = bool(refs) if need_refs else True
    if not checks["references_present"]:
        _issue(issues, "references_empty", "critical", "manuscript.references",
               "任务要求参考文献但列表为空", "补真实条目；材料没有就标 cannot_determine")

    text = prose_of(ms)
    cited = cited_keys(text)
    numeric_cited = {c for c in cited if c.isdigit()}
    nameyear_cited = {c for c in cited if not c.isdigit()}
    # A name-year draft cites (Zhang, 2020) and never writes [1]. Judging it by
    # numeric rules would flag every reference as uncited, so pick the style the
    # body actually uses before checking.
    numeric_style = bool(BRACKET.search(text))
    dangling = sorted(numeric_cited - set(ids),
                      key=lambda x: int(x) if x.isdigit() else 0)
    if not numeric_style:
        dangling = []
    checks["citations_bidirectional"] = not dangling
    for c in dangling[:12]:
        _issue(issues, "citation_without_reference", "critical",
               "正文 [%s]" % c, "正文引用了 [%s]，但参考文献无此条" % c,
               "补条目，或删除该引用")
    if numeric_style:
        uncited = [rid for rid in ids if rid.isdigit() and rid not in numeric_cited]
    else:
        low = text.lower()
        uncited = []
        for rid, r in zip(ids, refs):
            authors = str(r.get("authors") or "").lower()
            year = str(r.get("year") or "")
            surname = ""
            m = re.match(r"([A-Za-z\u4e00-\u9fff\-']+)", authors)
            if m:
                surname = m.group(1)
            if (surname and surname in low) or (year and year in text):
                continue
            uncited.append(rid)
    if uncited:
        checks["citations_bidirectional"] = False
        _issue(issues, "reference_uncited", "major", "manuscript.references",
               "文献未被正文引用: %s" % uncited,
               "正文补 [n] 或（作者, 年份），或删除条目")
    seq_ok = True
    nums = [int(x) for x in ids if x.isdigit()]
    if nums and nums != list(range(1, len(nums) + 1)):
        seq_ok = False
    checks["citation_numbering"] = seq_ok
    if not seq_ok and nums:
        _issue(issues, "citation_numbering", "major", "manuscript.references",
               "编号不是 1..N 连续：%s" % nums, "按首次出现顺序重编号")

    # reference completeness / anti-fabrication
    for i, r in enumerate(refs, 1):
        rid = ref_id(r, i)
        miss = [k for k in ("authors", "year", "title") if not str(r.get(k) or "").strip()]
        if miss:
            _issue(issues, "reference_field_missing", "major",
                   "references[%s]" % rid, "缺字段 %s" % miss,
                   "补全作者/年份/题名；查不到就标 needs_confirm")
        doi = str(r.get("doi") or "").strip()
        if doi and doi.lower() not in {d["doi"].lower() for d in mats.get("dois", [])} \
                and not r.get("doi_verified"):
            _issue(issues, "doi_not_in_materials", "critical",
                   "references[%s]" % rid, "DOI %s 不在任何输入材料中" % doi,
                   "删除或标 needs_confirm；不得编造 DOI")
        title = str(r.get("title") or "").strip()
        if len(title) >= 12:
            corpus = "\n".join(f["text"] for f in mats.get("files", []))
            probe = re.sub(r"\s+", " ", title)[:80]
            if probe.lower() not in corpus.lower() and not r.get("source"):
                _issue(issues, "reference_title_unsourced", "major",
                       "references[%s]" % rid, "题名未在材料中出现: %s" % probe[:50],
                       "把 source 写成材料 file:line，或删除该条")

    # ---------- figures / tables ----------
    figs = ms.get("figures") or []
    tabs = ms.get("tables") or []
    fig_ids = [norm_id(f.get("id") or f.get("label") or "") for f in figs]
    tab_ids = [norm_id(t.get("id") or t.get("label") or "") for t in tabs]
    fig_mentions = [m.group(1) for m in FIG_MENTION.finditer(text)]
    tab_mentions = [m.group(1) for m in TAB_MENTION.finditer(text)]
    fig_dangling = sorted({m for m in fig_mentions if m not in fig_ids})
    tab_dangling = sorted({m for m in tab_mentions if m not in tab_ids})
    checks["figures_consistent"] = not fig_dangling
    checks["tables_consistent"] = not tab_dangling
    for m in fig_dangling[:8]:
        _issue(issues, "figure_ref_dangling", "critical", "正文 Fig. %s" % m,
               "正文引用 Fig. %s，但 figures 无此图" % m, "补图注，或改引用编号")
    for m in tab_dangling[:8]:
        _issue(issues, "table_ref_dangling", "critical", "正文 Table %s" % m,
               "正文引用 Table %s，但 tables 无此表" % m, "补表注，或改引用编号")
    fig_uncited = [i for i in fig_ids if i and i not in fig_mentions]
    tab_uncited = [i for i in tab_ids if i and i not in tab_mentions]
    if fig_uncited:
        checks["figures_consistent"] = False
        _issue(issues, "figure_uncited", "major", "manuscript.figures",
               "图 %s 从未在正文提及" % fig_uncited, "正文补 Fig. N，或删该图")
    if tab_uncited:
        checks["tables_consistent"] = False
        _issue(issues, "table_uncited", "major", "manuscript.tables",
               "表 %s 从未在正文提及" % tab_uncited, "正文补 Table N，或删该表")
    for name, got in (("figure", fig_ids), ("table", tab_ids)):
        nums = [int(x) for x in got if x.isdigit()]
        if nums and nums != list(range(1, len(nums) + 1)):
            checks["%ss_consistent" % name] = False
            _issue(issues, "%s_numbering" % name, "major", "manuscript.%ss" % name,
                   "编号不是 1..N 连续：%s" % nums, "按顺序重编号")
    for f in figs:
        if not str(f.get("caption") or "").strip():
            checks["figures_consistent"] = False
            _issue(issues, "figure_caption_missing", "major",
                   "figures[%s]" % f.get("id"), "图注为空", "补图注，数值与图面一致")

    # ---------- numbers / units ----------
    prose = clean_for_numbers(text)
    extracted = list(iter_significant(prose))
    derived = set()
    for ev in arg.get("evidence") or []:
        if ev.get("derived") and str(ev.get("value") or "").strip():
            derived.add(num_key(str(ev["value"])))
    unsourced, mismatch = [], []
    cite_spans = [(m.start(), m.end()) for m in AUTHOR_YEAR.finditer(prose)]
    for key, raw, pos in extracted:
        if key in numbers_idx or key in derived:
            continue
        # A year inside "(Zhang, 2020)" is a citation, not a data point.
        if re.fullmatch(r"(?:19|20)\d{2}", raw) and \
                any(lo - 1 <= pos <= hi for lo, hi in cite_spans):
            continue
        if is_stat_convention(prose, pos, raw):
            continue
        near = []
        try:
            val = float(key)
            for k in numbers_idx:
                try:
                    kv = float(k)
                except ValueError:
                    continue
                if abs(kv - val) <= max(0.1, abs(val) * 0.01):
                    near.append(k)
                    if len(near) >= 3:
                        break
        except ValueError:
            pass
        if near:
            mismatch.append({"value": raw, "near": near})
        else:
            unsourced.append({"value": raw, "pos": pos})
    checks["numbers_sourced"] = not unsourced
    seen_unsourced = set()
    for u in unsourced:
        if u["value"] in seen_unsourced:
            continue
        seen_unsourced.add(u["value"])
        _issue(issues, "number_unsourced", "major", "正文数值 %s" % u["value"],
               "数值 %s 不在任何材料中" % u["value"],
               "改为材料中的值，或写入 evidence 的 derived 并列出 inputs")
    if mismatch:
        checks["numbers_sourced"] = False
        _issue(issues, "number_possibly_mismatch", "major", "正文数值",
               "以下数值与材料接近但不相等: %s" % json.dumps(mismatch[:5], ensure_ascii=False),
               "逐字核对材料，避免四舍五入/抄错")

    missing_units = []
    corpus_ns = re.sub(r"\s+", "",
                       "\n".join(f["text"] for f in mats.get("files", []))).lower()
    for m in UNIT.finditer(prose):
        u = re.sub(r"\s+", "", m.group(0)).lower()
        unit_only = re.sub(r"^\d+(?:\.\d+)?", "", u)
        if u not in units_idx and unit_only not in corpus_ns:
            missing_units.append(u)
    checks["units_sourced"] = not missing_units
    for u in sorted(set(missing_units))[:8]:
        _issue(issues, "unit_unsourced", "major", "正文单位 %s" % u,
               "数值+单位 %s 不在材料中" % u, "核对材料原文的单位与量纲")

    # ---------- evidence ----------
    ev_bad = []
    ev_values = set()
    for i, ev in enumerate(arg.get("evidence") or [], 1):
        loc = str(ev.get("location") or ev.get("source") or "").strip()
        quote = str(ev.get("quote") or "").strip()
        val = str(ev.get("value") or "").strip()
        if val:
            ev_values.add(num_key(val))
        if not loc or not quote:
            ev_bad.append({"i": i, "why": "缺 location/quote"})
            continue
        m = re.match(r"(.+?):(\d+)(?:\s*-\s*(\d+))?$", loc)
        if not m:
            ev_bad.append({"i": i, "why": "location 不是 file:line"})
            continue
        rel, a, b = m.group(1), int(m.group(2)), int(m.group(3) or m.group(2))
        f = find_file(rel, files)
        if not f:
            ev_bad.append({"i": i, "why": "文件不存在 %s" % rel})
            continue
        lines = f["text"].split("\n")
        if a < 1 or b > len(lines):
            ev_bad.append({"i": i, "why": "行号越界 %s" % loc})
            continue
        block = common.canon("\n".join(lines[a - 1:b]))
        if (common.canon(quote) not in block
                and re.sub(r"\s+", "", common.canon(quote))
                not in re.sub(r"\s+", "", block)):
            ev_bad.append({"i": i, "why": "quote 不是该行原文 %s" % loc})
    checks["evidence_locations_valid"] = not ev_bad
    if ev_bad:
        _issue(issues, "evidence_invalid", "critical", "argument.evidence",
               "%d 条证据不可回查: %s" % (len(ev_bad), ev_bad[:4]),
               "按材料逐字复制 quote，并写 rel:line")

    # every key result token (unit-bearing number or p/r statistic) needs evidence
    result_text = clean_for_numbers(section_text(ms, "results"))
    key_tokens = []
    for m in UNIT.finditer(result_text):
        n = re.search(r"\d+(?:\.\d+)?", m.group(0))
        if n:
            key_tokens.append((m.group(0), num_key(n.group(0))))
    for m in re.finditer(r"(?:p|r|OR|HR|β)\s*[=:]\s*(\d+(?:\.\d+)?)", result_text, re.I):
        key_tokens.append((m.group(0), num_key(m.group(1))))
    ev_quotes = [re.sub(r"\s+", "", str(e.get("quote") or "")).lower()
                 for e in (arg.get("evidence") or [])]
    ev_quote_nums = {num_key(mm.group(0))
                     for q in ev_quotes for mm in NUM.finditer(q)}
    no_ev = []
    for token, key in key_tokens:
        if key in ev_values or key in ev_quote_nums:
            continue
        t = re.sub(r"\s+", "", token).lower()
        if any(t in q for q in ev_quotes):
            continue
        no_ev.append(token)
    checks["numbers_have_evidence"] = not no_ev
    for n in no_ev[:8]:
        _issue(issues, "number_no_evidence", "major", "results 数值 %s" % n,
               "结果段关键数值 %s 没有 evidence 条目" % n,
               "补 evidence(value/location/quote)")

    # ---------- claims ----------
    claims = arg.get("argument_map") or []
    claim_bad = []
    supported_no = []
    for c in claims:
        if not (c.get("claim_id") and c.get("claim") and c.get("section")):
            claim_bad.append("字段缺失")
        if c.get("status") == "supported":
            if not c.get("support"):
                supported_no.append(c.get("claim_id"))
            else:
                for s in c.get("support") or []:
                    mm = re.match(r"(.+?):(\d+)", str(s))
                    if mm and not find_file(mm.group(1), files):
                        supported_no.append("%s->%s" % (c.get("claim_id"), s))
    checks["claims_supported"] = not claim_bad and not supported_no
    if claim_bad:
        _issue(issues, "claim_schema", "critical", "argument_map",
               "claim 字段缺失: %s" % claim_bad[:4], "补 claim_id/claim/section/status")
    if supported_no:
        _issue(issues, "claim_without_support", "critical", "argument_map",
               "标 supported 但无有效 support: %s" % supported_no[:4],
               "补 support（file:line 或 [n]），否则改 unsupported")

    # ---------- tense guard ----------
    genre = str((outl.get("constraints") or {}).get("genre") or "")
    proposal_mode = bool(re.search(r"proposal|计划|拟|方案|protocol", genre + " " +
                                   outl.get("task_excerpt", ""), re.I))
    future_hits = []
    for s in ms.get("sections") or []:
        canon = canon_section(s.get("heading"))
        if canon not in ("results", "discussion"):
            continue
        for p in s.get("paragraphs") or []:
            for sent in common.split_sentences(p):
                if FUTURE.search(sent) and not re.search(r"(后续|下一步|未来|further|future)",
                                                         sent, re.I):
                    if re.search(r"(结果|发现|显示|提示|降低|升高|下降|上升|增加|减少|"
                                 r"改善|差异|effect|result)", sent, re.I):
                        future_hits.append(sent[:80])
    checks["tense_consistent"] = not future_hits
    for h in future_hits[:4]:
        _issue(issues, "planned_as_done", "critical", "results/discussion",
               "把计划写成已完成: %s" % h,
               "改为过去时/已观察，或移到 future work 并标计划")

    # ---------- abstract vs results ----------
    abs_numbers = {key for key, _, _ in iter_significant(clean_for_numbers(abstract))}
    all_text_numbers = {key
                        for s in sections
                        for p in (s.get("paragraphs") or [])
                        for key, _, _ in iter_significant(clean_for_numbers(p))}
    all_text_numbers |= {key for key, _, _ in iter_significant(
        clean_for_numbers("\n".join(t.get("caption", "") for t in tabs)))}
    abs_missing = sorted(abs_numbers - all_text_numbers)
    checks["abstract_consistent"] = not abs_missing
    if target_set and "results" not in target_set:
        # 只写摘要/方法时没有结果段可比，不能把摘要里的数值判成“正文没出现”。
        checks["abstract_consistent"] = True
        abs_missing = []
    for n in abs_missing[:6]:
        _issue(issues, "abstract_number_not_in_results", "major",
               "abstract %s" % n, "摘要数值 %s 未在结果段/表出现" % n,
               "摘要只写结果段已有的数值")

    # ---------- limitations / ethics ----------
    lims = ms.get("limitations") or arg.get("limitations") or []
    checks["limitations_specific"] = bool(lims) and any(
        SPECIFIC_LIM.search(str(x)) for x in lims)
    if target_set and "discussion" not in target_set and not lims:
        checks["limitations_specific"] = True      # 摘要/方法/结果任务不要求写局限
    if not checks["limitations_specific"]:
        _issue(issues, "limitation_generic", "major", "manuscript.limitations",
               "局限为空或只写套话", "每条落到样本/设计/随访/剂量/人群等具体失效场景")
    if (outl.get("constraints") or {}).get("needs_ethics"):
        body = (section_text(ms, "methods") + " " + abstract).lower()
        checks["ethics_present"] = bool(re.search(r"伦理|知情同意|ethics|consent|irb", body))
        if not checks["ethics_present"]:
            _issue(issues, "ethics_missing", "major", "methods/abstract",
                   "任务要求伦理声明但正文没有", "补伦理批号与知情同意")

    # ---------- word limit ----------
    wc = len(re.findall(r"[\u4e00-\u9fff]", prose)) + len(re.findall(r"[A-Za-z]+", prose))
    cons = outl.get("constraints") or {}
    limit = cons.get("word_max") or cons.get("word_range")
    if limit:
        mx = limit.get("max")
        mn = limit.get("min") if isinstance(limit, dict) else None
        if mx and wc > mx * 1.1:
            checks["word_limit"] = False
            _issue(issues, "word_limit_exceeded", "major", "manuscript",
                   "字数 %d 超过上限 %d" % (wc, mx), "压缩到范围内")
        elif mn and wc < mn * 0.8:
            checks["word_limit"] = False
            _issue(issues, "word_limit_short", "major", "manuscript",
                   "字数 %d 低于下限 %d" % (wc, mn), "补足论证与证据")
        else:
            checks["word_limit"] = True

    # ---------- section balance ----------
    budget = outl.get("section_budget") or {}
    thin = []
    for s in budget:
        if s.startswith("_") or (target_set and s not in target_set):
            continue
        b = budget[s]
        body = section_text(ms, s)
        n_para = len([p for p in body.split("\n") if p.strip()])
        n_char = len(re.findall(r"[\u4e00-\u9fff]", body)) + \
            len(re.findall(r"[A-Za-z]+", body))
        need_para = int(b.get("min_paragraphs") or 1)
        floor = int(int(b.get("min") or 0) * 0.4)
        if n_para < need_para or (floor and n_char < floor):
            thin.append("%s(%d段/%d字, 期望≥%d段)" % (s, n_para, n_char, need_para))
    checks["sections_balanced"] = not thin
    for t in thin[:5]:
        _issue(issues, "section_underweight", "minor", "manuscript.sections",
               "章节偏薄：%s" % t,
               "按 work/writing-plan.md 的字数预算补论证与证据")

    checks["all_pass"] = not [i for i in issues if i["severity"] in ("critical", "major")]
    return {
        "checks": checks,
        "issues": issues,
        "counts": {"sections": len(sections), "references": len(refs),
                   "cited_keys": len(cited), "figures": len(figs),
                   "tables": len(tabs), "numbers": len(extracted),
                   "evidence": len(arg.get("evidence") or []),
                   "claims": len(claims), "words": wc},
        "all_pass": checks["all_pass"],
    }


# ------------------------------------------------------------------ selftest
def _selftest():
    mats = {"files": [{"rel": "data.md", "role": "data", "text":
                       "样本量 42 例，12 周时下降 12.4%，p = 0.16。"}],
            "number_index": {"42": [{"rel": "data.md", "line": 1, "quote": "样本量 42 例"}],
                             "12": [{"rel": "data.md", "line": 1, "quote": "12 周"}],
                             "0.16": [{"rel": "data.md", "line": 1, "quote": "p = 0.16"}],
                             "12.4": [{"rel": "data.md", "line": 1, "quote": "12.4%"}]},
            "unit_index": {"12.4%": [], "42例": []},
            "dois": []}
    outl = {"required_sections": ["abstract", "introduction", "methods",
                                  "results", "discussion", "references"],
            "constraints": {}, "task_excerpt": ""}
    good_ms = {
        "title": "示例", "abstract": "背景：炎症因子与代谢紊乱相关，机制研究已有积累。"
                                  "方法：本队列纳入42例，随访12周，比较干预前后水平。"
                                  "结果：炎症因子下降12.4%，差异无统计学意义（p=0.16）。"
                                  "结论：现有数据不足以支持疗效主张，仅可作假设生成。",
        "sections": [
            {"heading": "1 引言", "paragraphs": ["已有研究[1]不足。"]},
            {"heading": "2 材料与方法", "paragraphs": ["纳入42例，随访12周。"]},
            {"heading": "3 结果", "paragraphs": ["12周下降12.4%（p = 0.16）。"]},
            {"heading": "4 讨论", "paragraphs": ["结果提示可能有效。"]},
        ],
        "figures": [], "tables": [],
        "references": [{"id": "[1]", "authors": "Zhang", "year": "2020",
                        "title": "A study"}],
        "limitations": ["样本仅42例，随访12周，外推受限"],
    }
    good_arg = {"argument_map": [
        {"claim_id": "C1", "claim": "下降12.4%", "section": "results",
         "status": "supported", "support": ["data.md:1"]}],
        "evidence": [{"claim": "下降12.4%", "value": "12.4", "location": "data.md:1",
                      "quote": "12周时下降 12.4%"},
                     {"claim": "p = 0.16", "value": "0.16", "location": "data.md:1",
                      "quote": "p = 0.16"}],
        "limitations": ["样本仅42例，随访12周"]}

    cases = []
    # 1 missing section: drop discussion and limitations
    ms1 = json.loads(json.dumps(good_ms))
    ms1["sections"] = ms1["sections"][:3]
    ms1["limitations"] = []
    cases.append(("section_missing", ms1, good_arg, outl))
    # 2 citation without reference
    ms2 = json.loads(json.dumps(good_ms))
    ms2["sections"][0]["paragraphs"] = ["已有研究[3]不足。"]
    cases.append(("citation_without_reference", ms2, good_arg, outl))
    # 3 figure dangling
    ms3 = json.loads(json.dumps(good_ms))
    ms3["sections"][2]["paragraphs"] = ["见图 Fig. 3，下降12.4%。"]
    cases.append(("figure_ref_dangling", ms3, good_arg, outl))
    # 4 number unsourced
    ms4 = json.loads(json.dumps(good_ms))
    ms4["sections"][2]["paragraphs"] = ["12周下降37.5%（p = 0.16）。"]
    ms4["abstract"] = "结果下降37.5%。"
    cases.append(("number_unsourced", ms4, good_arg, outl))
    # 5 planned as done
    ms5 = json.loads(json.dumps(good_ms))
    ms5["sections"][2]["paragraphs"] = ["将观察到炎症因子下降12.4%。"]
    cases.append(("planned_as_done", ms5, good_arg, outl))
    # 6 reference uncited
    ms6 = json.loads(json.dumps(good_ms))
    ms6["references"].append({"id": "[2]", "authors": "Li", "year": "2021",
                              "title": "Another study", "journal": "J Test"})
    ms6["references"].append({"id": "[3]", "authors": "Wu", "year": "2022",
                              "title": "Third study", "journal": "J Test"})
    cases.append(("reference_uncited", ms6, good_arg, outl))
    # 7 table dangling
    ms7 = json.loads(json.dumps(good_ms))
    ms7["tables"] = [{"id": "Table 1", "caption": "基线水平"}]
    ms7["sections"][2]["paragraphs"] = ["结果见表2，下降12.4%（p = 0.16）。"]
    cases.append(("table_ref_dangling", ms7, good_arg, outl))
    # 8 ethics missing
    ms8 = json.loads(json.dumps(good_ms))
    ms8["sections"][1]["paragraphs"] = ["纳入42例，随访12周。"]
    outl8 = json.loads(json.dumps(outl))
    outl8["constraints"] = {"needs_ethics": True}
    cases.append(("ethics_missing", ms8, good_arg, outl8))
    # 9 generic limitation
    ms9 = json.loads(json.dumps(good_ms))
    ms9["limitations"] = ["存在局限"]
    cases.append(("limitation_generic", ms9, good_arg, outl))
    # 10 author-year style: a "（Zhang, 2020）" draft must not be judged by
    #    numeric citation rules, and the year must not count as a data point
    ms10 = json.loads(json.dumps(good_ms))
    for sec in ms10["sections"]:
        sec["paragraphs"] = [re.sub(r"\[\d+\]", "（Zhang, 2020）", p)
                             for p in sec.get("paragraphs") or []]
    ms10["abstract"] = "背景（Zhang, 2020）。" + ms10["abstract"]
    ms10["references"] = [{"authors": "Zhang L, Wang H", "year": "2020",
                           "title": "Baseline inflammation", "journal": "J Test"}]
    cases.append(("!reference_uncited", ms10, good_arg, outl))
    cases.append(("!number_unsourced", ms10, good_arg, outl))

    # 11 English headings: "Introduction" must not be read as Roman numeral "I"
    assert canon_section("Introduction") == "introduction"
    assert canon_section("I. Introduction") == "introduction"
    assert canon_section("IV. Methods") == "methods"
    ms11 = json.loads(json.dumps(good_ms))
    for sec, name in zip(ms11["sections"],
                         ["Introduction", "Methods", "Results",
                          "Discussion", "Conclusion"]):
        sec["heading"] = name
    cases.append(("!section_missing", ms11, good_arg, outl))

    ok = True
    for expect, ms, arg, ol in cases:
        res = check(ms, arg, mats, ol)
        codes = [i["code"] for i in res["issues"]]
        if expect.startswith("!"):
            hit = expect[1:] not in codes
        else:
            hit = expect in codes
        print("%s selftest %-28s codes=%s" % ("PASS" if hit else "FAIL",
                                              expect, ",".join(codes)))
        ok = ok and hit
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default=None)
    ap.add_argument("--target", nargs="*", default=None,
                    help="只写单节任务的目标章节（如 discussion）")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return _selftest()
    mats = common.read_json(os.path.join(args.work, "materials.json"), {}) or {}
    ms = common.read_json(os.path.join(args.work, "manuscript.json"), {}) or {}
    arg = common.read_json(os.path.join(args.work, "argument.json"), {}) or {}
    outl = common.read_json(os.path.join(args.work, "outline.json"), {}) or {}
    res = check(ms, arg, mats, outl, targets=args.target)
    out = args.out or os.path.join(args.work, "fact_check.json")
    common.write_json(out, res)
    print("DRAFT_CHECK %s | issues=%d critical=%d major=%d minor=%d"
          % ("PASS" if res["all_pass"] else "FAIL", len(res["issues"]),
             len([i for i in res["issues"] if i["severity"] == "critical"]),
             len([i for i in res["issues"] if i["severity"] == "major"]),
             len([i for i in res["issues"] if i["severity"] == "minor"])))
    for i in res["issues"][:20]:
        print("  %-9s %-28s %s" % (i["severity"], i["code"], i["detail"][:110]))
    return 0 if res["all_pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
