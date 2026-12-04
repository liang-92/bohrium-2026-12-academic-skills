#!/usr/bin/env python3
"""Validation engine for structured paper notes.

Every note anchor is re-checked against the paragraph index:
  * paragraph exists and the quote is a verbatim substring of that paragraph;
  * page/section, when supplied, agree with the index (no invented pages);
  * every number in a claim appears in its quote (unless explicitly derived);
  * numeric results carry unit + direction; "significant" alone is rejected;
  * author-stated vs reviewer-identified limitations are kept apart;
  * every substantive paper section is covered or declared unread;
  * every case question is answered or explicitly reported as not_reported.
"""
from __future__ import annotations

import difflib
import re

import common as C
import scan as S

REQUIRED_NOTE_KEYS = ("question", "design", "sample", "methods", "results",
                      "conclusion", "limits", "reuse", "uncertainty")
CORE_VALUE_KEYS = ("question", "design", "sample", "conclusion")
REUSE_TYPES = ("method", "measure", "dataset", "control", "analysis", "material", "other")
ANSWER_STATES = ("answered", "not_reported", "cannot_determine")


def _blank(value):
    return value is None or (isinstance(value, str) and not value.strip()) or \
        (isinstance(value, (list, dict)) and len(value) == 0)


def _err(code, path, message, hint=""):
    return {"code": code, "path": path, "message": message, "hint": hint, "severity": "error"}


def _warn(code, path, message, hint=""):
    return {"code": code, "path": path, "message": message, "hint": hint, "severity": "warning"}


def normalize_notes(draft):
    """Fill structural defaults without inventing content."""
    if not isinstance(draft, dict):
        draft = {}
    notes = draft.get("notes")
    if not isinstance(notes, dict):
        notes = {}
        draft["notes"] = notes
    for key in ("question", "design", "sample", "methods", "conclusion"):
        value = notes.get(key)
        if isinstance(value, str):
            notes[key] = {"text": value} if key != "methods" else {"summary": value}
        elif not isinstance(value, dict):
            notes[key] = {}
    sample = notes["sample"]
    for key in ("n", "population", "setting", "source"):
        sample.setdefault(key, "")
    sample.setdefault("location", {})
    methods = notes["methods"]
    methods.setdefault("summary", "")
    for key in ("conditions", "measurements"):
        if not isinstance(methods.get(key), list):
            methods[key] = []
    if not isinstance(methods.get("statistics"), dict):
        stat = methods.get("statistics")
        methods["statistics"] = {"text": stat} if isinstance(stat, str) else {}
    methods.setdefault("location", {})
    for key in ("results", "limits", "reuse", "uncertainty", "structure",
                "conflicts", "tables_figures", "answers", "unread_sections"):
        if not isinstance(notes.get(key), list):
            notes[key] = []
    notes["answers"] = [{"answer": item} if isinstance(item, str) else item
                        for item in notes["answers"]]
    for key in ("question", "design", "sample", "methods", "conclusion"):
        notes[key].setdefault("location", {})
    return draft


def _section_ref(index, ref):
    if not ref:
        return None
    text = C.norm_key(ref)
    for section in index["sections"]:
        if C.norm_key(section["sid"]) == text:
            return section
    for section in index["sections"]:
        if C.norm_key(section["heading"]) == text or C.norm_key(section["title"]) == text:
            return section
    for section in index["sections"]:
        if text and (text in C.norm_key(section["heading"]) or C.norm_key(section["title"]) in text):
            return section
    if text.isdigit():
        for section in index["sections"]:
            if section.get("number") == text:
                return section
    return None


def _paragraph(index, pid):
    for paragraph in index["paragraphs"]:
        if paragraph["pid"] == pid:
            return paragraph
    return None


def _object_ids(index):
    ids = {C.norm_key(o["id"]) for o in index.get("objects", [])}
    for obj in S.scan_objects(index):
        if obj.get("referenced_only"):
            ids.add(C.norm_key(obj["id"]))
    return ids


def _suggest(index, quote, limit=3):
    hits = C.find_quote(index, quote)
    if hits:
        return [h["paragraph"] for h in hits[:limit]]
    q = C.norm_key(quote)
    if len(q) < 8:
        return []
    tokens = [t for t in C.number_tokens(quote)]
    candidates = []
    for paragraph in index["paragraphs"]:
        text = C.norm_key(paragraph["text"])
        if tokens and not any(C.norm_key(t["raw"]) in text for t in tokens):
            continue
        ratio = difflib.SequenceMatcher(None, q[:220], text[:400]).ratio()
        if ratio >= 0.45:
            candidates.append((ratio, paragraph["pid"]))
    candidates.sort(reverse=True)
    return [pid for _, pid in candidates[:limit]]


def _check_location(index, path, claim, location, kind="generic", require_quote=True):
    """Return (issues, anchor) for one location."""
    errors, warnings = [], []
    location = location or {}
    quote = C.norm(location.get("quote") or "")
    pid = location.get("paragraph")
    paragraph = _paragraph(index, pid) if pid else None
    anchor = {"path": path, "kind": kind, "claim": claim, "quote": quote,
              "paragraph": pid, "page": None, "section": None, "object": location.get("object"),
              "numbers": None, "ok": False}

    if require_quote and not quote:
        errors.append(_err("E-ANCHOR-MISSING", path + ".quote", "缺少原文引句 quote",
                           "从 read 输出整句复制，不要改写"))
        return errors, warnings, anchor
    if quote and len(quote) < 8:
        errors.append(_err("E-ANCHOR-SHORT", path + ".quote", "引句过短（<8 字符），不足以核验",
                           "至少复制一个完整短语或分句"))

    if paragraph:
        matched, mode = C.quote_match(quote, paragraph["text"])
        if not matched:
            elsewhere = C.find_quote(index, quote)
            if elsewhere:
                target = elsewhere[0]["paragraph"]
                errors.append(_err(
                    "E-ANCHOR-RELOCATED", path + ".paragraph",
                    "引句不在所标段落 %s，实际出现在 %s" % (pid, ", ".join(h["paragraph"] for h in elsewhere[:3])),
                    "把 location.paragraph 改为 %s（或改引句）" % target))
            else:
                suggestions = _suggest(index, quote)
                errors.append(_err(
                    "E-ANCHOR-QUOTE", path + ".quote", "引句在全文找不到（可能被改写或拼接）",
                    "候选段落：%s；请从原文整句复制" % (", ".join(suggestions) if suggestions else "无")))
        else:
            anchor["ok"] = True
            anchor["match"] = mode
    elif pid:
        errors.append(_err("E-ANCHOR-PID", path + ".paragraph", "段落号 %s 不存在" % pid,
                           "用 sections/read 输出的 P 编号"))
        return errors, warnings, anchor
    else:
        hits = C.find_quote(index, quote) if quote else []
        if len(hits) == 1:
            errors.append(_err("E-ANCHOR-PID", path + ".paragraph", "缺少段落号；引句只出现在 %s" % hits[0]["paragraph"],
                               "补上 location.paragraph = %s" % hits[0]["paragraph"]))
        elif len(hits) > 1:
            errors.append(_err("E-ANCHOR-PID", path + ".paragraph",
                               "缺少段落号；引句出现在多个段落：%s" % ", ".join(h["paragraph"] for h in hits[:5]),
                               "明确指向其中一个段落"))
        elif quote:
            errors.append(_err("E-ANCHOR-PID", path + ".paragraph", "缺少段落号且引句无法定位",
                               "先 read 目标章节，再复制段落号与引句"))

    if paragraph:
        anchor["page"] = paragraph["page"]
        anchor["section"] = paragraph["sid"]
        page = location.get("page")
        if page not in (None, "", "not_reported"):
            try:
                page_int = int(page)
            except (TypeError, ValueError):
                errors.append(_err("E-ANCHOR-PAGE", path + ".page", "page 必须是整数或 not_reported"))
            else:
                if paragraph["page"] is None:
                    errors.append(_err("E-ANCHOR-PAGE", path + ".page",
                                       "材料没有 PDF 页码，不能写 page=%s" % page_int,
                                       "改成 not_reported，用段落号锚定"))
                elif page_int != paragraph["page"]:
                    errors.append(_err("E-ANCHOR-PAGE", path + ".page",
                                       "页码与段落不符：%s 在 p.%s，不是 p.%s" % (
                                           pid, paragraph["page"], page_int),
                                       "改成 p.%s 或删除 page" % paragraph["page"]))
        elif paragraph["page"] is not None and page in (None, ""):
            warnings.append(_warn("W-PAGE-MISSING", path + ".page",
                                  "材料有页码但未填 page；pack 会用段落的 p.%s 补齐" % paragraph["page"]))
        section_ref = location.get("section")
        if section_ref:
            section = _section_ref(index, section_ref)
            if section is None:
                errors.append(_err("E-ANCHOR-SECTION", path + ".section",
                                   "section %s 不存在" % section_ref))
            elif section["sid"] != paragraph["sid"]:
                errors.append(_err("E-ANCHOR-SECTION", path + ".section",
                                   "段落 %s 属于 %s，不是 %s" % (pid, paragraph["sid"], section["sid"]),
                                   "改成 %s" % paragraph["sid"]))
        obj = location.get("object")
        if obj and C.norm_key(obj) not in _object_ids(index):
            warnings.append(_warn("W-ANCHOR-OBJECT", path + ".object",
                                  "对象 %s 不在索引的图表清单中；若是正文只提及的表/图，请在 tables_figures 里说明" % obj))

    if quote:
        ledger = C.number_ledger(claim, quote)
        anchor["numbers"] = ledger
        if ledger["missing"]:
            derived = bool(location.get("derived")) and bool(location.get("derivation"))
            if derived:
                warnings.append(_warn("W-NUMBER-DERIVED", path,
                                      "派生数字 %s 不在引句中；已声明 derivation" % ", ".join(ledger["missing"])))
            elif kind in ("result", "conclusion", "answer", "limit", "condition",
                          "measurement", "statistics"):
                errors.append(_err(
                    "E-NUMBER-NOT-IN-QUOTE", path,
                    "结论中的数字 %s 在引句里找不到" % ", ".join(ledger["missing"]),
                    "换成含该数字的原文句子，或删掉这个数字；派生值请写 derived+derivation"))
            else:
                warnings.append(_warn("W-NUMBER-NOT-IN-QUOTE", path,
                                      "字段中的数字 %s 不在引句里" % ", ".join(ledger["missing"])))
        if ledger["extra"] and kind in ("result", "conclusion", "answer"):
            warnings.append(_warn("W-NUMBER-UNUSED", path,
                                  "引句还有未写入结论的数字：%s（确认不是漏报）" % ", ".join(ledger["extra"][:6])))
    return errors, warnings, anchor


def _verify_absence(check, index):
    terms = [C.norm_key(t) for t in (check.get("terms") or []) if str(t).strip()]
    scope = str(check.get("scope") or "full_text")
    paragraphs = index["paragraphs"]
    if scope != "full_text":
        section = _section_ref(index, scope)
        if section is None:
            return [], check.get("hits"), terms, "unknown_scope"
        paragraphs = [p for p in paragraphs if p["sid"] == section["sid"]]
    hits = []
    for paragraph in paragraphs:
        text = C.norm_key(paragraph["text"])
        if any(term in text for term in terms):
            hits.append(paragraph["pid"])
    declared = check.get("hits")
    return hits, declared, terms, None


def _check_absence(check, path, index, errors):
    """Validate an absence_check and append a precise error if it fails."""
    hits, declared, terms, scope_error = _verify_absence(check, index)
    if scope_error:
        errors.append(_err("E-ABSENCE-SCOPE", path + ".scope",
                           "absence_check.scope 不是 full_text 或存在的 Sxx"))
        return
    if not terms:
        errors.append(_err("E-ABSENCE-TERMS", path + ".terms",
                           "absence_check 至少需要一个检索词"))
        return
    if declared is None:
        errors.append(_err("E-ABSENCE-MISMATCH", path + ".hits",
                           "absence_check 必须声明 hits（应为 0）"))
        return
    try:
        declared_int = int(declared)
    except (TypeError, ValueError):
        errors.append(_err("E-ABSENCE-MISMATCH", path + ".hits",
                           "absence_check.hits 必须是整数"))
        return
    if declared_int != len(hits):
        errors.append(_err("E-ABSENCE-MISMATCH", path + ".hits",
                           "声明 %s 处命中，实际 %s 处：%s" % (
                               declared, len(hits), ", ".join(hits[:5])),
                           "改 hits 或换检索词；命中就不能写「未报告」"))


def _uncertainty_text(notes):
    parts = []
    for item in notes.get("uncertainty") or []:
        if isinstance(item, dict):
            parts.append(" ".join(str(item.get(k, "")) for k in ("item", "why", "next")))
        elif isinstance(item, str):
            parts.append(item)
    return C.norm_key(" ".join(parts))


def _covers(notes, *needles):
    haystack = _uncertainty_text(notes)
    return any(C.norm_key(n) and C.norm_key(n) in haystack for n in needles)


def _value_mismatch_hint(value, quote):
    """Explain whether a mismatched value looks rounded or derived."""
    target = C.to_float(value)
    if target is None:
        return "value 必须是引句中的点估计；不要用四舍五入或改写值"
    numbers = [t["value"] for t in C.number_tokens(quote) if t.get("value") is not None]
    for a in numbers:
        for b in numbers:
            if abs(a - b) < 1e-9:
                continue
            if abs((a - b) - target) < 1e-6 or abs((a + b) - target) < 1e-6:
                return ("value 可由引句中的数字派生（如两数之差/和）；"
                        "value 只填原文点估计，派生计算写进 claim 或 uncertainty")
    if numbers:
        nearest = min(abs(abs(target) - abs(n)) for n in numbers)
        if nearest <= max(0.05, abs(target) * 0.05):
            return ("value 与引句数字接近但不等，可能是四舍五入值；"
                    "请回填原文点估计，派生值不要替代 value")
    return "value 必须是引句中的点估计；不要用四舍五入或改写值"


def _direction_mismatch(value, direction, claim, quote):
    """Return a human-readable reason when direction contradicts value/CI/text."""
    direction = C.norm_key(direction)
    if direction not in C.DIRECTIONS or direction in ("not_applicable", "not_reported", "mixed"):
        return ""
    text = C.norm("%s %s" % (claim or "", quote or ""))
    match = re.search(
        r"(?:95\s*%\s*)?(?:\bCI\b|confidence interval|置信区间)\s*[:：]?\s*"
        r"([-+]?\d+(?:\.\d+)?)\s*(?:to|至|到|,|，)\s*([-+]?\d+(?:\.\d+)?)",
        text, re.I)
    if match:
        lo, hi = float(match.group(1)), float(match.group(2))
        if lo > hi:
            lo, hi = hi, lo
        if lo <= 0 <= hi:
            # A CI spanning zero can legitimately accompany no_change, and
            # should not be overruled by isolated verbs in the sentence.
            return ""
        if lo > 0 and direction in ("decrease", "no_change"):
            return "CI %.2f to %.2f 全为正，direction=%s 不一致" % (lo, hi, direction)
        if hi < 0 and direction in ("increase", "no_change"):
            return "CI %.2f to %.2f 全为负，direction=%s 不一致" % (lo, hi, direction)
    dec = re.search(r"下降|降低|减少|缩短|decreas|reduc|lower|declin", text, re.I)
    inc = re.search(r"增加|上升|提高|延长|increas|higher|rais|grew|grow", text, re.I)
    no = re.search(r"无显著|没有显著|未显著|无变化|不变|no significant|no change|"
                   r"did not change|unchanged", text, re.I)
    if direction == "decrease" and inc and not dec:
        return "文字只出现增加/上升，direction=decrease 不一致"
    if direction == "increase" and dec and not inc:
        return "文字只出现下降/降低，direction=increase 不一致"
    if direction == "no_change" and (inc or dec) and not no:
        return "文字出现增加/下降，direction=no_change 不一致"
    number = C.to_float(value)
    if direction == "increase" and number is not None and number < 0:
        return "value=%.4g 为负，direction=increase 不一致" % number
    return ""


def _answer_topic(question):
    """Return (label, needles) for a question's likely topic, or None."""
    q = C.norm_key(question)
    rules = (
        (r"研究问题|假设|research question|hypothesis",
         "研究问题/假设", r"研究问题|假设|research question|hypothesis|检验|test|能否|whether|aim|objective|目的"),
        (r"主要结局|primary outcome|outcome|结局",
         "主要结局", r"结局|outcome|测量|measure|指标|久坐|sitting"),
        (r"组间|差异|difference|effect|效应|置信区间|ci\b|p 值|p值",
         "组间差异/效应", r"组间|差异|difference|ci\b|p=|p 值|p值|效应|effect|点估计"),
        (r"局限|limitation",
         "局限", r"局限|limitation|限制|偏倚|bias|单中心|短期|盲|不完整"),
        (r"样本量|检验效能|sample size|power|效能",
         "样本量/效能", r"样本量|检验效能|sample size|power|效能|n=|例|人|名|participants|participant|sample"),
        (r"设计|design|方法|method",
         "设计/方法", r"设计|design|方法|method|随机|random"),
    )
    for pattern, label, needles in rules:
        if re_search(pattern, q):
            return label, needles
    return None


def _design_is_observational(design):
    text = C.norm_key("%s %s" % (design.get("type", ""), design.get("text", "")))
    return bool(re_search(r"cohort|cross[- ]sectional|case[- ]control|observational|survey|ecological|"
                          r"队列|病例对照|横断面|观察性|调查", text))


def re_search(pattern, text):
    import re
    return re.search(pattern, text, re.I)


def validate_draft(draft, index, case=None):
    draft = normalize_notes(draft)
    notes = draft["notes"]
    errors, warnings, anchors = [], [], []

    def add(result):
        errs, warns, anchor = result
        errors.extend(errs)
        warnings.extend(warns)
        if anchor.get("quote"):
            anchors.append(anchor)

    # ---- required fields -------------------------------------------------
    if draft.get("case_id") and index.get("case_id") and str(draft["case_id"]) != str(index["case_id"]):
        errors.append(_err("E-CASE-ID", "case_id", "case_id 与输入不一致",
                           "改为 %s" % index["case_id"]))
    for key in REQUIRED_NOTE_KEYS:
        if key not in notes:
            errors.append(_err("E-NOTES-KEY", "notes." + key, "缺少字段 %s" % key))
    for key in CORE_VALUE_KEYS:
        value = notes.get(key) or {}
        if key == "sample":
            text = value.get("n") or value.get("population")
        elif key == "design":
            text = value.get("type") or value.get("text")
        else:
            text = value.get("text") or value.get("summary") or value.get("type")
        if _blank(text):
            errors.append(_err("E-FIELD-EMPTY", "notes." + key, "核心字段为空",
                               "原文没报告就写 not_reported，并在 uncertainty 说明"))
        else:
            claim = text if key != "sample" else "n=%s %s" % (value.get("n"), value.get("population", ""))
            add(_check_location(index, "notes." + key, claim, value.get("location") or {},
                                kind=key, require_quote=True))

    sample = notes.get("sample") or {}
    if _blank(sample.get("n")) and _blank(sample.get("population")):
        errors.append(_err("E-FIELD-EMPTY", "notes.sample", "样本量与人群都没写",
                           "至少写 n 或 population；未报告写 not_reported"))
    if not _blank(sample.get("n")):
        add(_check_location(index, "notes.sample", "n=%s %s" % (sample.get("n"), sample.get("population", "")),
                            sample.get("location") or {}, kind="sample"))
    if sample.get("setting_location"):
        add(_check_location(index, "notes.sample.setting", sample.get("setting") or "",
                            sample.get("setting_location") or {}, kind="sample"))
    if C.norm_key(str(sample.get("n"))) in ("not_reported", "未报告"):
        if not _covers(notes, "sample.n", "样本量"):
            errors.append(_err("E-NOT-REPORTED-UNEXPLAINED", "notes.sample.n",
                               "sample.n 写 not_reported 但 uncertainty 没有说明"))

    methods = notes.get("methods") or {}
    if _blank(methods.get("summary")):
        errors.append(_err("E-FIELD-EMPTY", "notes.methods", "方法摘要为空"))
    else:
        add(_check_location(index, "notes.methods", methods.get("summary"), methods.get("location") or {},
                            kind="methods"))
    for field in ("conditions", "measurements"):
        for i, item in enumerate(methods.get(field) or []):
            if isinstance(item, str):
                item = {"text": item}
            text = item.get("text") or ""
            if _blank(text):
                errors.append(_err("E-FIELD-EMPTY", "notes.methods.%s[%d]" % (field, i), "空条目"))
                continue
            add(_check_location(index, "notes.methods.%s[%d]" % (field, i), text,
                                item.get("location") or {},
                                kind="condition" if field == "conditions" else "measurement"))
    if not methods.get("conditions"):
        warnings.append(_warn("W-NO-CONDITIONS", "notes.methods.conditions",
                              "没有记录让结论成立的条件（样本/设置/时长/剂量等）",
                              "从方法节补 1–3 条，各带引句"))
    stat = methods.get("statistics") or {}
    if isinstance(stat, str):
        stat = {"text": stat}
    if not _blank(stat.get("text")):
        add(_check_location(index, "notes.methods.statistics", stat.get("text"),
                            stat.get("location") or {}, kind="statistics"))

    # ---- results ---------------------------------------------------------
    result_ids = set()
    for i, item in enumerate(notes.get("results") or []):
        path = "notes.results[%d]" % i
        if not isinstance(item, dict):
            errors.append(_err("E-FIELD-SHAPE", path, "result 必须是对象"))
            continue
        rid = str(item.get("id") or "")
        if not rid:
            errors.append(_err("E-FIELD-EMPTY", path + ".id", "缺少 result id"))
        elif rid in result_ids:
            errors.append(_err("E-DUPLICATE-ID", path + ".id", "result id 重复：%s" % rid))
        result_ids.add(rid)
        claim = item.get("claim") or ""
        if _blank(claim):
            errors.append(_err("E-FIELD-EMPTY", path + ".claim", "缺少 claim"))
        value = item.get("value")
        unit = C.norm(item.get("unit") or "")
        direction = C.norm(item.get("direction") or "")
        numeric = C.is_numeric(value) or bool(C.number_tokens(str(value))) if value is not None else False
        if value in (None, ""):
            errors.append(_err("E-FIELD-EMPTY", path + ".value", "缺少 value；未报告写 not_reported"))
        if numeric:
            if not unit or unit.lower() == "not_reported":
                errors.append(_err("E-UNIT-MISSING", path + ".unit",
                                   "数值结果缺单位", "写 min/day、cm、% 等；比值写 ratio/dimensionless"))
            if direction not in C.DIRECTIONS or direction == "not_reported":
                errors.append(_err("E-DIRECTION-MISSING", path + ".direction",
                                   "数值结果缺方向", "写 increase/decrease/no_change/mixed/not_applicable"))
            if direction == "not_applicable" and not (item.get("comparison") or item.get("note")):
                warnings.append(_warn("W-DIRECTION-NA", path + ".direction",
                                      "direction=not_applicable 但没有 comparison/note 说明"))
        if re_search(r"significan|显著", claim) and not C.number_tokens("%s %s" % (claim, value)):
            errors.append(_err("E-SIGNIFICANCE-ONLY", path,
                               "把「显著」当结果写，没有点估计", "写数值、单位、方向；p 值单独给"))
        add(_check_location(index, path, claim, item.get("location") or {}, kind="result"))
        location = item.get("location") or {}
        quote = location.get("quote") or ""
        if numeric and quote:
            missing = C.number_ledger(str(value), quote)["missing"]
            if missing:
                errors.append(_err(
                    "E-VALUE-MISMATCH", path + ".value",
                    "value 的数字 %s 不在引句里" % ", ".join(missing),
                    _value_mismatch_hint(value, quote)))
            direction_reason = _direction_mismatch(value, direction, claim, quote)
            if direction_reason:
                errors.append(_err(
                    "E-DIRECTION-MISMATCH", path + ".direction",
                    direction_reason,
                    "让 direction 与 value、CI 或原文动词一致"))
        if numeric and unit and item.get("location", {}).get("quote"):
            if not C.unit_present(unit, item["location"]["quote"]):
                warnings.append(_warn("W-UNIT-NOT-IN-QUOTE", path + ".unit",
                                      "单位 %s 未出现在引句中，确认不是从表头补的" % unit))
        if value in ("not_reported", "unable_to_read"):
            if not _covers(notes, rid or "result", "结果"):
                errors.append(_err("E-NOT-REPORTED-UNEXPLAINED", path + ".value",
                                   "%s 未在 uncertainty 说明" % value))

    # ---- conclusion ------------------------------------------------------
    conclusion = notes.get("conclusion") or {}
    strength = C.norm_key(conclusion.get("strength") or "")
    if strength not in C.STRENGTHS:
        errors.append(_err("E-CONCLUSION-STRENGTH", "notes.conclusion.strength",
                           "strength 必须是 causal/associative/descriptive/not_reported"))
    if strength == "causal" and _design_is_observational(notes.get("design") or {}):
        warnings.append(_warn("W-CAUSAL-OBSERVATIONAL", "notes.conclusion.strength",
                              "观察性设计却标 causal；核对作者原话与设计限制"))
    if strength not in ("not_reported", "") and _blank(conclusion.get("strength_scope")):
        warnings.append(_warn("W-STRENGTH-SCOPE", "notes.conclusion.strength_scope",
                              "结论没有写 strength_scope（人群/时长/结局/场景边界）"))

    # ---- limitations -----------------------------------------------------
    limit_ids = set()
    for i, item in enumerate(notes.get("limits") or []):
        path = "notes.limits[%d]" % i
        if not isinstance(item, dict):
            errors.append(_err("E-FIELD-SHAPE", path, "limit 必须是对象"))
            continue
        lid = str(item.get("id") or "")
        if not lid:
            errors.append(_err("E-FIELD-EMPTY", path + ".id", "缺少 limit id"))
        elif lid in limit_ids:
            errors.append(_err("E-DUPLICATE-ID", path + ".id", "limit id 重复：%s" % lid))
        limit_ids.add(lid)
        origin = C.norm_key(item.get("origin") or "")
        if origin not in C.ORIGINS:
            errors.append(_err("E-LIMIT-ORIGIN", path + ".origin",
                               "origin 必须是 author_stated 或 reviewer_identified"))
        text = item.get("text") or ""
        if _blank(text):
            errors.append(_err("E-FIELD-EMPTY", path + ".text", "缺少局限内容"))
        if origin == "author_stated":
            add(_check_location(index, path, text, item.get("location") or {}, kind="limit"))
        elif origin == "reviewer_identified":
            if _blank(item.get("basis")):
                errors.append(_err("E-LIMIT-BASIS", path + ".basis",
                                   "复核者识别的局限必须写 basis（为什么构成局限）"))
            absence = item.get("absence_check")
            if isinstance(absence, dict):
                if not absence.get("terms"):
                    errors.append(_err("E-ABSENCE-TERMS", path + ".absence_check.terms",
                                       "absence_check 至少需要一个检索词"))
                else:
                    _check_absence(absence, path + ".absence_check", index, errors)
            elif item.get("location", {}).get("quote"):
                add(_check_location(index, path, text, item.get("location") or {}, kind="limit"))
            else:
                errors.append(_err("E-LIMIT-EVIDENCE", path,
                                   "reviewer_identified 需要 location.quote 或 absence_check"))

    # ---- reuse -----------------------------------------------------------
    for i, item in enumerate(notes.get("reuse") or []):
        path = "notes.reuse[%d]" % i
        if isinstance(item, str):
            item = {"item": item}
        if _blank(item.get("item")):
            errors.append(_err("E-FIELD-EMPTY", path + ".item", "缺少可复用要点"))
        kind = C.norm_key(item.get("type") or "other")
        if kind not in REUSE_TYPES:
            warnings.append(_warn("W-REUSE-TYPE", path + ".type", "未知的复用类型：%s" % kind))
        add(_check_location(index, path, item.get("item") or "", item.get("location") or {}, kind="reuse"))

    # ---- structure / section coverage -----------------------------------
    covered = set()
    structure_sids = set()
    for i, item in enumerate(notes.get("structure") or []):
        path = "notes.structure[%d]" % i
        if not isinstance(item, dict):
            errors.append(_err("E-FIELD-SHAPE", path, "structure 必须是对象"))
            continue
        section = _section_ref(index, item.get("section") or item.get("heading"))
        if section is None:
            errors.append(_err("E-SECTION-UNKNOWN", path + ".section",
                               "章节 %s 不存在" % (item.get("section") or item.get("heading"))))
            continue
        if section["sid"] in structure_sids:
            errors.append(_err("E-DUPLICATE-ID", path + ".section",
                               "structure 章节重复：%s" % section["sid"]))
        structure_sids.add(section["sid"])
        if _blank(item.get("gist") or item.get("purpose")):
            errors.append(_err("E-SECTION-EMPTY", path, "章节条目没有 purpose/gist"))
        else:
            covered.add(section["sid"])
        add(_check_location(index, path, item.get("gist") or item.get("purpose"),
                            item.get("location") or {}, kind="structure"))
    unread = {}
    for i, item in enumerate(notes.get("unread_sections") or []):
        path = "notes.unread_sections[%d]" % i
        if not isinstance(item, dict):
            errors.append(_err("E-FIELD-SHAPE", path, "unread_sections 必须是对象"))
            continue
        section = _section_ref(index, item.get("section"))
        if section is None:
            errors.append(_err("E-SECTION-UNKNOWN", path + ".section", "章节不存在"))
            continue
        if _blank(item.get("reason")):
            errors.append(_err("E-FIELD-EMPTY", path + ".reason", "未读章节必须写原因"))
        unread[section["sid"]] = item.get("reason", "")
    substantive = [s for s in index["sections"] if C.is_substantive(s)]
    missing_sections = [s for s in substantive if s["sid"] not in covered and s["sid"] not in unread]
    if missing_sections:
        errors.append(_err(
            "E-SECTION-UNCOVERED", "notes.structure",
            "有 %d 个实质章节未覆盖：%s" % (
                len(missing_sections),
                "; ".join("%s %s" % (s["sid"], s["title"][:26]) for s in missing_sections[:6])),
            "补 structure 条目，或在 unread_sections 写清未读原因"))
    extra = covered - {s["sid"] for s in index["sections"]}
    if extra:
        warnings.append(_warn("W-SECTION-EXTRA", "notes.structure",
                              "structure 含索引外章节：%s" % ", ".join(sorted(extra))))

    # ---- answers ---------------------------------------------------------
    questions = index.get("questions") or []
    question_ids = {str(q.get("qid") or "") for q in questions}
    answers = {}
    for i, item in enumerate(notes.get("answers") or []):
        path = "notes.answers[%d]" % i
        if isinstance(item, str):
            item = {"answer": item}
        if not isinstance(item, dict):
            errors.append(_err("E-FIELD-SHAPE", path, "answer 必须是对象或字符串"))
            continue
        qid = str(item.get("qid") or "")
        if not qid:
            errors.append(_err("E-FIELD-EMPTY", path + ".qid", "answer 缺少 qid"))
        elif qid in answers:
            errors.append(_err("E-DUPLICATE-ID", path + ".qid", "answer qid 重复：%s" % qid))
        elif question_ids and qid not in question_ids:
            warnings.append(_warn("W-ANSWER-EXTRA", path + ".qid",
                                  "答案 qid %s 不在 case 问题列表中" % qid))
        answers[qid] = item
        text = item.get("answer") or item.get("text") or ""
        state = C.norm_key(item.get("status") or "answered")
        if state not in ANSWER_STATES:
            errors.append(_err("E-ANSWER-STATE", path + ".status",
                               "status 必须是 answered/not_reported/cannot_determine"))
        if _blank(text):
            errors.append(_err("E-ANSWER-MISSING", path + ".answer", "答案为空"))
        elif state == "answered":
            add(_check_location(index, path, text, item.get("location") or {}, kind="answer"))
        elif state == "not_reported":
            absence = item.get("absence_check")
            if not isinstance(absence, dict):
                errors.append(_err("E-ABSENCE-TERMS", path + ".absence_check",
                                   "not_reported 答案必须提供 absence_check（terms/scope/hits）"))
            elif not absence.get("terms"):
                errors.append(_err("E-ABSENCE-TERMS", path + ".absence_check.terms",
                                   "absence_check 至少需要一个检索词"))
            else:
                _check_absence(absence, path + ".absence_check", index, errors)
            if not _covers(notes, qid, "问题", text):
                errors.append(_err("E-NOT-REPORTED-UNEXPLAINED", path,
                                   "not_reported 答案未在 uncertainty 说明"))
    for question in questions:
        qid = str(question.get("qid") or "")
        item = answers.get(qid)
        if item and not _blank(item.get("answer") or item.get("text")):
            topic = _answer_topic(question.get("text", ""))
            if topic:
                label, needles = topic
                answer_text = C.norm_key(item.get("answer") or item.get("text"))
                if not any(C.norm_key(n) in answer_text for n in needles):
                    warnings.append(_warn(
                        "W-ANSWER-OFFTOPIC", "notes.answers[%s]" % qid,
                        "答案可能没有回应「%s」类问题（期望出现：%s）" % (
                            label, " / ".join(needles.split("|")[:4]))))
        if item is None:
            errors.append(_err("E-ANSWER-MISSING", "notes.answers",
                               "问题 %s 没有答案条目" % qid,
                               "在 answers 里补 %s，写 answer + location" % qid))
            continue
        if str(item.get("status") or "answered").lower() == "answered" and \
                not item.get("location", {}).get("quote"):
            errors.append(_err("E-ANCHOR-MISSING", "notes.answers[%s].location.quote" % qid,
                               "答案 %s 缺少原文引句" % qid))

    # ---- conflicts -------------------------------------------------------
    for i, item in enumerate(notes.get("conflicts") or []):
        path = "notes.conflicts[%d]" % i
        if not isinstance(item, dict):
            errors.append(_err("E-FIELD-SHAPE", path, "conflict 必须是对象"))
            continue
        if _blank(item.get("topic")):
            errors.append(_err("E-FIELD-EMPTY", path + ".topic", "缺少 conflict topic"))
        for side in ("abstract", "body"):
            data = item.get(side) or {}
            text = data.get("text") or data.get("sentence") or item.get("topic") or ""
            add(_check_location(index, "%s.%s" % (path, side), text,
                                data.get("location") or {}, kind="conflict"))
        state = C.norm_key(item.get("status") or "unresolved")
        if state not in C.CONFLICT_STATES:
            errors.append(_err("E-CONFLICT-STATE", path + ".status",
                               "status 必须是 unresolved/resolved_text/resolved_data"))
        if state != "unresolved" and _blank(item.get("resolution_basis")):
            errors.append(_err("E-FIELD-EMPTY", path + ".resolution_basis",
                               "已解决的冲突必须写 resolution_basis"))

    # ---- tables / figures ------------------------------------------------
    table_obj_ids = set()
    for i, item in enumerate(notes.get("tables_figures") or []):
        path = "notes.tables_figures[%d]" % i
        if not isinstance(item, dict):
            errors.append(_err("E-FIELD-SHAPE", path, "tables_figures 必须是对象"))
            continue
        obj_id = C.norm(item.get("id") or "")
        if obj_id in table_obj_ids:
            errors.append(_err("E-DUPLICATE-ID", path + ".id", "图表 id 重复：%s" % obj_id))
        table_obj_ids.add(obj_id)
        if not re_search(r"^(Table|Tab\.|Fig\.?|Figure)\s*\d+", obj_id):
            errors.append(_err("E-FIELD-SHAPE", path + ".id", "图表编号格式应为 Table N / Fig. N"))
        readable = C.norm_key(item.get("readable") or "")
        if readable not in C.READABILITY:
            errors.append(_err("E-FIELD-SHAPE", path + ".readable",
                               "readable 必须是 readable/unable_to_read/not_reported"))
        if readable == "unable_to_read" and _blank(item.get("reason")):
            errors.append(_err("E-FIELD-EMPTY", path + ".reason", "unable_to_read 必须写原因"))
        impact = C.norm_key(item.get("impact") or "")
        if impact and impact not in C.IMPACTS:
            errors.append(_err("E-FIELD-SHAPE", path + ".impact", "impact 必须是 none/minor/major"))
        if C.norm_key(obj_id) not in _object_ids(index):
            ref = item.get("referenced_at") or {}
            if not ref.get("location", {}).get("quote"):
                errors.append(_err("E-OBJECT-UNKNOWN", path + ".id",
                                   "%s 不在索引图表清单中，且没有 referenced_at 证据" % obj_id))
            else:
                add(_check_location(index, path + ".referenced_at", obj_id,
                                    ref.get("location") or {}, kind="object"))

    # ---- uncertainty -----------------------------------------------------
    for i, item in enumerate(notes.get("uncertainty") or []):
        path = "notes.uncertainty[%d]" % i
        if isinstance(item, str):
            if _blank(item):
                errors.append(_err("E-FIELD-EMPTY", path, "空的不确定项"))
            continue
        if not isinstance(item, dict):
            errors.append(_err("E-FIELD-SHAPE", path, "uncertainty 必须是对象"))
            continue
        if _blank(item.get("item")) or _blank(item.get("why")):
            errors.append(_err("E-FIELD-EMPTY", path, "uncertainty 需要 item + why"))

    # ---- stats / coverage ------------------------------------------------
    numeric_results = [r for r in notes.get("results") or []
                       if isinstance(r, dict) and r.get("value") not in (None, "", "not_reported", "unable_to_read")]
    author_limits = [l for l in notes.get("limits") or []
                     if isinstance(l, dict) and C.norm_key(l.get("origin")) == "author_stated"]
    reviewer_limits = [l for l in notes.get("limits") or []
                       if isinstance(l, dict) and C.norm_key(l.get("origin")) == "reviewer_identified"]
    answer_entries = [a for a in notes.get("answers") or [] if isinstance(a, dict)]
    valid_answers = [a for a in answer_entries
                     if not _blank(a.get("answer") or a.get("text"))
                     and C.norm_key(a.get("status") or "answered") in ANSWER_STATES]
    answered_entries = [a for a in valid_answers
                        if C.norm_key(a.get("status") or "answered") == "answered"]
    not_reported_entries = [a for a in valid_answers
                            if C.norm_key(a.get("status") or "answered") == "not_reported"]
    section_total = len(substantive)
    section_covered = len([s for s in substantive if s["sid"] in covered])
    stats = {
        "results": len(notes.get("results") or []),
        "results_numeric": len(numeric_results),
        "results_with_unit": sum(1 for r in numeric_results if not _blank(r.get("unit"))),
        "results_with_direction": sum(1 for r in numeric_results
                                      if C.norm_key(r.get("direction")) in C.DIRECTIONS
                                      and C.norm_key(r.get("direction")) != "not_reported"),
        "limits_author": len(author_limits),
        "limits_reviewer": len(reviewer_limits),
        "reuse": len(notes.get("reuse") or []),
        "sections_total": section_total,
        "sections_covered": section_covered,
        "sections_ratio": round(section_covered / section_total, 3) if section_total else 1.0,
        "unread_sections": len(unread),
        "answers": len(valid_answers),
        "answers_total": len(answer_entries),
        "questions": len(questions),
        "anchors": len(anchors),
        "anchors_ok": sum(1 for a in anchors if a.get("ok")),
        "numbers_checked": sum(len((a.get("numbers") or {}).get("claimed", [])) for a in anchors),
        "numbers_missing": sum(len((a.get("numbers") or {}).get("missing", [])) for a in anchors),
    }
    coverage = {
        "sections": {
            "total": section_total, "covered": section_covered,
            "ratio": stats["sections_ratio"],
            "missing": [{"section": s["sid"], "title": s["title"]} for s in missing_sections],
            "unread": [{"section": sid, "reason": reason} for sid, reason in unread.items()],
        },
        "fields": {
            "required": list(REQUIRED_NOTE_KEYS),
            "filled": [k for k in REQUIRED_NOTE_KEYS if not _blank(notes.get(k))],
            "empty": [k for k in REQUIRED_NOTE_KEYS if _blank(notes.get(k))],
        },
        "results": {
            "total": stats["results"], "numeric": stats["results_numeric"],
            "with_unit": stats["results_with_unit"],
            "with_direction": stats["results_with_direction"],
        },
        "limits": {"author_stated": stats["limits_author"],
                   "reviewer_identified": stats["limits_reviewer"]},
        "answers": {"total": stats["answers_total"], "questions": stats["questions"],
                    "answered": len(answered_entries),
                    "not_reported": len(not_reported_entries),
                    "resolved": len(valid_answers)},
        "evidence": {"claims": stats["anchors"], "verified": stats["anchors_ok"],
                     "numbers_checked": stats["numbers_checked"],
                     "numbers_missing": stats["numbers_missing"]},
    }
    report = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "stats": stats,
        "coverage": coverage,
        "anchors": anchors,
    }
    return report


def decide_status(notes, index, report, explicit=None):
    if explicit and explicit != "auto":
        if explicit == "success" and not index.get("questions"):
            return "partial", "case 未提供 questions，无法验证问题回答覆盖"
        return explicit, "explicit status from caller"
    if not index.get("paragraphs"):
        return "cannot_determine", "材料没有可读段落"
    stats = report["stats"]
    if report["errors"]:
        if stats["results"] or stats["anchors"]:
            return "partial", "仍有 %d 个阻断性校验错误" % len(report["errors"])
        return "cannot_determine", "没有可用的笔记内容"
    if stats["sections_ratio"] < 0.8:
        return "partial", "章节覆盖率 %.0f%% < 80%%" % (stats["sections_ratio"] * 100)
    if stats["results"] < 3:
        return "partial", "关键结果只有 %d 条（<3）" % stats["results"]
    if not stats["questions"]:
        return "partial", "case 未提供 questions，无法验证问题回答覆盖"
    if stats["questions"] and stats["answers"] < stats["questions"]:
        return "partial", "问题未全部回答（%d/%d）" % (stats["answers"], stats["questions"])
    if any(str((t or {}).get("readable", "")).lower() == "unable_to_read"
           and str((t or {}).get("impact", "")).lower() == "major"
           for t in notes.get("tables_figures") or []):
        return "partial", "有关键图表无法读取（impact=major）"
    for key in CORE_VALUE_KEYS:
        value = notes.get(key) or {}
        if key == "sample":
            present = bool(value.get("n") or value.get("population"))
        else:
            present = bool(value.get("text") or value.get("summary") or value.get("type"))
        if not present:
            return "partial", "核心字段 %s 为空" % key
    return "success", "章节、结果、证据与问题均通过校验"


def auto_summary(index, notes, coverage):
    title = index.get("paper_title") or C.paper_title(index.get("sections") or [])
    design = (notes.get("design") or {})
    sample = (notes.get("sample") or {})
    conclusion = (notes.get("conclusion") or {})
    results = [r for r in notes.get("results") or [] if isinstance(r, dict)]
    first = results[0] if results else {}
    bits = []
    if title:
        bits.append("论文：%s。" % title)
    if design.get("type"):
        bits.append("设计：%s" % design["type"])
    if sample.get("n") not in (None, ""):
        bits.append("样本：n=%s%s" % (sample.get("n"), "，" + sample["population"] if sample.get("population") else ""))
    if first:
        bits.append("首要结果：%s（%s %s，%s）" % (
            first.get("claim", ""), first.get("value", ""), first.get("unit", ""),
            first.get("direction", "")))
    if conclusion.get("strength"):
        bits.append("结论强度：%s" % conclusion["strength"])
    bits.append("结果 %d 条；局限 %d 条（作者 %d / 复核者 %d）；章节覆盖 %d/%d。" % (
        coverage["results"]["total"], coverage["limits"]["author_stated"] + coverage["limits"]["reviewer_identified"],
        coverage["limits"]["author_stated"], coverage["limits"]["reviewer_identified"],
        coverage["sections"]["covered"], coverage["sections"]["total"]))
    return "".join(bits)


def build_evidence(notes, index):
    evidence = []
    seen = {}
    for path, claim, location, kind, obj in C.iter_anchor_fields(notes):
        quote = C.norm((location or {}).get("quote") or "")
        pid = (location or {}).get("paragraph")
        paragraph = _paragraph(index, pid) if pid else None
        if not quote or paragraph is None:
            continue
        ok, mode = C.quote_match(quote, paragraph["text"])
        if not ok:
            continue
        key = (pid, C.norm_key(quote))
        if key in seen:
            seen[key]["fields"].append(path)
            continue
        entry = {
            "id": "E%03d" % (len(evidence) + 1),
            "claim": claim,
            "field": path,
            "fields": [path],
            "kind": kind,
            "location": {
                "page": paragraph["page"] if paragraph["page"] is not None else "not_reported",
                "section": paragraph["sid"],
                "paragraph": pid,
                "object": (location or {}).get("object") or None,
            },
            "quote": quote,
            "match": mode,
            "numbers": C.number_ledger(claim, quote),
        }
        seen[key] = entry
        evidence.append(entry)
    return evidence


def contract_status(case, result):
    fields = C.contract_fields(case)
    aliases = {
        "notes": "notes", "structured_notes": "notes", "note": "notes", "paper_card": "notes",
        "paper": "paper", "metadata": "paper",
        "title": "paper.title", "authors": "paper.authors", "author": "paper.authors",
        "year": "paper.year", "venue": "paper.venue", "journal": "paper.venue",
        "doi": "paper.doi",
        "sections": "notes.structure", "section_notes": "notes.structure",
        "knowledge_points": "notes.reuse", "key_points": "notes.reuse",
        "findings": "notes.results", "results": "notes.results",
        "limitations": "notes.limits", "limitation": "notes.limits",
        "question": "notes.question", "research_question": "notes.question",
        "design": "notes.design", "sample": "notes.sample", "methods": "notes.methods",
        "method": "notes.methods", "conclusion": "notes.conclusion", "conclusions": "notes.conclusion",
        "evidence": "evidence", "sources": "evidence",
        "uncertainty": "uncertainty", "uncertainties": "uncertainty",
        "change_log": "change_log", "summary": "summary", "status": "status",
        "case_id": "case_id", "answers": "answers", "qa": "answers", "questions": "answers",
        "tables_figures": "notes.tables_figures", "conflicts": "notes.conflicts",
    }
    status, extra = {}, {}
    for field in fields:
        target = field if C.get_path(result, field) is not None else aliases.get(C.norm_key(field))
        value = C.get_path(result, target) if target else None
        if value not in (None, "", [], {}):
            status[field] = {"status": "filled", "path": target}
        elif target:
            status[field] = {"status": "empty", "path": target}
        else:
            status[field] = {"status": "unmapped"}
            extra[field] = {"status": "not_provided",
                            "note": "契约字段未在本 Skill 的固定 schema 中；内容见 notes"}
    return status, extra
