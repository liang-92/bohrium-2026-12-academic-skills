#!/usr/bin/env python3
"""Candidate extraction: numbers, limitation cues, strength cues, abstract/body
conflicts and table/figure inventory.

Everything here is a *candidate*, never a note.  The agent must read the
paragraph and decide; the validator later re-checks every number and quote.
"""
from __future__ import annotations

import re

import common as C

UNITS = [
    "minutes/day", "minutes per day", "min/day", "min per day", "minutes/week",
    "min/week", "hours/day", "hours per day", "h/day", "kg/m2", "kg/m²",
    "mL/min", "mg/kg", "mg/L", "g/L", "mmol/L", "µmol/L", "μmol/L", "ng/mL",
    "pg/mL", "mm Hg", "mmHg", "cm", "mm", "kg", "g", "mg", "µg", "μg", "ng",
    "pg", "mL", "µL", "μL", "L", "min", "h", "hr", "hours", "minutes",
    "seconds", "weeks", "week", "wk", "days", "day", "months", "month",
    "years", "year", "%", "°C", "kPa", "MPa", "GPa", "kJ", "kW", "mV", "mA",
    "kHz", "MHz", "kDa", "bp", "kb", "rpm", "fold", "CFU", "IU", "ppm",
    "ppb", "m/s", "km", "cm2", "cm²", "mm2", "mm²", "ha", "participants",
    "persons", "events", "points", "score",
    "分钟/天", "分钟/日", "分钟", "小时/天", "小时", "天", "周", "月", "年",
    "厘米", "毫米", "千克", "公斤", "克", "毫升", "升", "次", "人", "名", "例",
]
UNIT_RE = re.compile(
    r"^\s*(" + "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True)) + r")(?![A-Za-z])",
    re.I,
)
LIMIT_CUES = re.compile(
    r"(limitation|limited by|small sample|single[- ]cent(?:er|re)|generali[sz]ab"
    r"|not blinded|unblinded|self[- ]report|follow[- ]up was limited|short follow[- ]up"
    r"|cannot (?:determine|exclude|rule out|infer)|did not (?:measure|assess|collect|report)"
    r"|residual confounding|observational design|differential attrition"
    r"|incomplete|displacement|may have introduced|only (?:one|a single|single)"
    r"|not powered|underpowered"
    r"|局限|不足|样本量小|单中心|单中心研究|不能排除|无法确定|未测量|未评估|随访(?:时间)?短"
    r"|自评|自我报告|存在(?:混杂|偏倚)|仅(?:纳入|分析)|外推|泛化)",
    re.I,
)
CAUSAL_CUES = re.compile(
    r"(cause[sd]?|causal|led to|lead to|resulted in|result in|reduced|reduces|"
    r"increased|increases|improved|improves|lowered|lowers|prevented|prevents|"
    r"下降|降低|减少|升高|增加)",
    re.I,
)
ASSOC_CUES = re.compile(r"(associat|correlat|linked to|related to|predict|相关|关联)", re.I)
DESC_CUES = re.compile(r"(prevalence|proportion|described|reported that|we observed|患病率|比例|描述|观察到)", re.I)
STOP = {
    "the", "and", "for", "with", "from", "that", "this", "were", "was", "are",
    "has", "have", "had", "not", "but", "than", "into", "among", "between",
    "group", "groups", "compared", "control", "intervention", "study", "trial",
    "results", "result", "however", "also", "which", "their", "there", "these",
    "those", "after", "before", "during", "over", "using", "used", "was",
}
CN_STOP = {
    "研究", "结果", "方法", "本文", "我们", "显著", "差异", "之间", "进行",
    "以及", "相关", "分析", "表明", "发现", "然而", "因此", "可以", "没有",
    "报告", "数据", "分别", "比较", "两组", "干预", "对照", "患者", "对象",
}


def _sentences(text):
    parts = re.split(r"(?<=[。！？])\s*|(?<=[.!?])\s+", C.norm(text))
    return [p.strip() for p in parts if len(p.strip()) >= 12]


def _unit_after(text, token):
    tail = text[token["end"]:token["end"] + 24]
    m = UNIT_RE.match(tail)
    if m:
        return m.group(1)
    if tail.startswith("%"):
        return "%"
    return ""


def _kind_for(sentence, token, unit):
    window = sentence[max(0, token["start"] - 12):token["end"] + 12].lower()
    if re.search(r"\bci\b", window) or "confidence interval" in sentence.lower():
        return "ci"
    if re.search(r"p\s*[<=>]\s*$", window) or re.search(r"\bp\s*[<=>]", window):
        return "p_value"
    if re.search(r"n\s*=", window) or unit.lower() in (
            "participants", "persons", "events", "人", "名", "例"):
        return "count"
    if unit.lower() in TIME_UNITS:
        return "time"
    if unit:
        return "effect"
    value = token.get("value")
    if value and 1900 <= value <= 2100 and "." not in token["raw"]:
        return "year"
    return "bare"


def scan_numbers(index, limit=260):
    rows = []
    seen = set()
    for paragraph in index["paragraphs"]:
        if paragraph["kind"] not in ("body", "table_row"):
            continue
        section = next((s for s in index["sections"] if s["sid"] == paragraph["sid"]), {})
        if section.get("role") == "references":
            continue
        for sentence in _sentences(paragraph["text"]):
            for token in C.number_tokens(sentence):
                unit = _unit_after(sentence, token)
                kind = _kind_for(sentence, token, unit)
                if not unit and kind in ("bare", "year"):
                    continue
                key = (paragraph["pid"], token["raw"], unit, sentence[:80])
                if key in seen:
                    continue
                seen.add(key)
                rows.append({
                    "pid": paragraph["pid"],
                    "sid": paragraph["sid"],
                    "page": paragraph["page"],
                    "section": paragraph["section"],
                    "sentence": sentence,
                    "value": token["raw"],
                    "unit": unit,
                    "kind": kind,
                })
                if len(rows) >= limit:
                    return rows
    return rows


def scan_limits(index, limit=90):
    rows = []
    seen = set()
    for paragraph in index["paragraphs"]:
        if paragraph["kind"] not in ("body", "table_row"):
            continue
        for sentence in _sentences(paragraph["text"]):
            m = LIMIT_CUES.search(sentence)
            if not m:
                continue
            key = (paragraph["pid"], sentence[:80])
            if key in seen:
                continue
            seen.add(key)
            rows.append({
                "pid": paragraph["pid"],
                "sid": paragraph["sid"],
                "page": paragraph["page"],
                "section": paragraph["section"],
                "sentence": sentence,
                "cue": m.group(0),
            })
            if len(rows) >= limit:
                return rows
    return rows


def scan_strength(index, limit=80):
    rows = []
    seen = set()
    roles = {"conclusion", "discussion", "results", "abstract"}
    for paragraph in index["paragraphs"]:
        section = next((s for s in index["sections"] if s["sid"] == paragraph["sid"]), {})
        if section.get("role") not in roles:
            continue
        for sentence in _sentences(paragraph["text"]):
            causal = CAUSAL_CUES.search(sentence)
            assoc = ASSOC_CUES.search(sentence)
            desc = DESC_CUES.search(sentence)
            if not (causal or assoc or desc):
                continue
            suggested = "causal" if causal and not assoc else ("associative" if assoc else "descriptive")
            key = (paragraph["pid"], sentence[:80])
            if key in seen:
                continue
            seen.add(key)
            rows.append({
                "pid": paragraph["pid"],
                "sid": paragraph["sid"],
                "page": paragraph["page"],
                "sentence": sentence,
                "cue": (causal or assoc or desc).group(0),
                "suggested": suggested,
            })
            if len(rows) >= limit:
                return rows
    return rows


def _content_words(text):
    words = re.findall(r"[A-Za-z][A-Za-z\-]{3,}", C.norm(text))
    out = {w.lower() for w in words if w.lower() not in STOP}
    # Chinese has no word spaces: character bigrams give the overlap signal
    # without adding a dictionary dependency.
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", C.norm(text)):
        out.update(run[i:i + 2] for i in range(len(run) - 1)
                   if run[i:i + 2] not in CN_STOP)
    return out


TIME_UNITS = {"weeks", "week", "days", "day", "months", "month", "years", "year",
              "min", "minutes", "hours", "seconds", "周", "月", "年", "天",
              "小时", "分钟"}
UNIT_ANY_RE = re.compile(
    r"(?<![A-Za-z])(" + "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True)) + r")(?![A-Za-z])",
    re.I,
)


def _sentence_units(text):
    return {m.group(1).lower() for m in UNIT_ANY_RE.finditer(C.norm(text))}


GENERIC_METRIC = {
    "time", "group", "groups", "week", "weeks", "day", "days", "min", "minutes",
    "compared", "control", "intervention", "reduced", "increased",
    "increase", "decrease", "change", "changed", "difference", "between",
    "relative", "baseline", "follow", "trial", "study", "participants",
    "研究", "结果", "方法", "比较", "组间", "干预", "对照", "下降", "增加", "变化",
}


def _metric_words(text):
    """Content words for a metric, excluding intervention jargon.

    "standing desk" is the intervention, not the outcome; if it leaks into
    the metric set it can pair a standing-time abstract number with a
    sitting-time discussion sentence.
    """
    words = _content_words(text)
    compact = C.norm_key(text)
    if "standing desk" in compact or "standing-desk" in compact or "standing_desk" in compact:
        words.discard("standing")
        words.discard("desk")
    return {w for w in words if w not in GENERIC_METRIC}


def _effect_numbers(text):
    """Numbers that carry a non-time unit and are not p-values/CIs."""
    units = _sentence_units(text)
    out = []
    for token in C.number_tokens(text):
        unit = _unit_after(text, token)
        if not unit and len(units) == 1:
            unit = next(iter(units))
        kind = _kind_for(text, token, unit)
        if not unit or unit.lower() in TIME_UNITS or kind in ("p_value", "ci", "year"):
            continue
        prefix = text[:token["start"]]
        # Use the whole sentence as the metric context: the effect sentence
        # often names the metric before the verb (e.g. "sitting time decreased
        # by 30.5 ... difference of -28.4"), not immediately before the number.
        metric = _metric_words(text) | _metric_words(prefix)
        out.append({"raw": token["raw"], "value": token.get("value"),
                    "unit": unit.lower(), "metric": metric})
    return out


def scan_abstract_conflicts(index, limit=12):
    abstract = [p for p in index["paragraphs"]
                if p["kind"] == "body"
                and next((s for s in index["sections"] if s["sid"] == p["sid"]), {}).get("role") == "abstract"]
    body = [p for p in index["paragraphs"]
            if p["kind"] in ("body", "table_row")
            and next((s for s in index["sections"] if s["sid"] == p["sid"]), {}).get("role")
            in ("results", "discussion", "conclusion")]
    if not abstract or not body:
        return []
    body_sentences = []
    for paragraph in body:
        for sentence in _sentences(paragraph["text"]):
            effects = _effect_numbers(sentence)
            if effects:
                body_sentences.append((paragraph, sentence, effects))
    candidates = []
    for paragraph in abstract:
        for abs_sentence in _sentences(paragraph["text"]):
            abs_effects = _effect_numbers(abs_sentence)
            if not abs_effects:
                continue
            abs_words = _content_words(abs_sentence)
            if len(abs_words) < 3:
                continue
            abs_metric = set()
            for a in abs_effects:
                abs_metric |= a.get("metric", set())
            if not abs_metric:
                continue
            best = None
            for body_paragraph, body_sentence, body_effects in body_sentences:
                body_metric = set()
                for b in body_effects:
                    body_metric |= b.get("metric", set())
                if not (abs_metric & body_metric):
                    continue
                shared_units = {a["unit"] for a in abs_effects} & {b["unit"] for b in body_effects}
                if not shared_units:
                    continue
                # every abstract effect must exist in the body sentence, else it is a candidate conflict
                missing = []
                for a in abs_effects:
                    if not any(b["unit"] == a["unit"] and C.numbers_match(a, b, body_sentence)
                               for b in body_effects):
                        missing.append(a)
                if not missing:
                    continue
                body_words = _content_words(body_sentence)
                overlap = abs_words & body_words
                ratio = len(overlap) / max(1, min(len(abs_words), len(body_words)))
                if len(overlap) < 2 or ratio < 0.28:
                    continue
                body_role = next((s["role"] for s in index["sections"]
                                  if s["sid"] == body_paragraph["sid"]), "")
                # Prefer a Results prose sentence over a table row or a
                # discussion restatement when both match the same abstract
                # number. The candidate is a reading lead, not a verdict.
                score = ratio + 0.1 * len(overlap) + 0.05 * len(missing)
                if body_paragraph["kind"] == "body":
                    score += 0.18
                if body_role == "results":
                    score += 0.12
                if best is None or score > best[0]:
                    best = (score, body_paragraph, body_sentence, body_effects, ratio, missing)
            if best:
                score, body_paragraph, body_sentence, body_effects, ratio, missing = best
                body_metric = set()
                for b in body_effects:
                    body_metric |= b.get("metric", set())
                body_units = {b["unit"] for b in body_effects}
                body_role = next((s["role"] for s in index["sections"]
                                  if s["sid"] == body_paragraph["sid"]), "")
                shared_units = sorted({a["unit"] for a in abs_effects} & body_units)
                abstract_values = ", ".join(a["raw"] for a in missing)
                body_values = ", ".join(
                    b["raw"] for b in body_effects if b["unit"] in shared_units)
                candidates.append({
                    "topic": "摘要 %s 与正文 %s 的 %s 数值差异（待核对）" % (
                        abstract_values, body_values, "/".join(shared_units)),
                    "abstract": {
                        "pid": paragraph["pid"], "sid": paragraph["sid"],
                        "page": paragraph["page"], "sentence": abs_sentence,
                        "numbers": [a["raw"] for a in abs_effects],
                        "missing_in_body": [a["raw"] for a in missing],
                    },
                    "body": {
                        "pid": body_paragraph["pid"], "sid": body_paragraph["sid"],
                        "kind": body_paragraph["kind"], "role": body_role,
                        "page": body_paragraph["page"], "sentence": body_sentence,
                        "numbers": [b["raw"] for b in body_effects],
                    },
                    "shared_metric": sorted(abs_metric & body_metric),
                    "shared_units": sorted({a["unit"] for a in abs_effects} & body_units),
                    "similarity": round(ratio, 3),
                    "score": round(score, 3),
                    "note": "两条都要保留并标 conflict；不得自行择一或取平均",
                })
    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates[:limit]


def scan_objects(index):
    objects = []
    known = {C.norm_key(o["id"]): o for o in index.get("objects", [])}
    for obj in index.get("objects", []):
        objects.append({
            "id": obj["id"], "kind": obj["kind"], "sid": obj["sid"],
            "page": obj["page"], "readable": obj["readable"],
            "caption_pid": obj.get("caption_pid"),
            "body_rows": len(obj.get("body_pids", [])),
        })
    refs = {}
    for paragraph in index["paragraphs"]:
        if paragraph["kind"] not in ("body", "table_row", "table_caption", "figure_caption"):
            continue
        for m in re.finditer(r"\b(Table|Tab\.|Fig(?:ure)?\.?)\s*([0-9]{1,3})", paragraph["text"], re.I):
            label = "Table" if m.group(1).lower().startswith("tab") else "Fig."
            obj_id = "%s %s" % (label, m.group(2))
            key = C.norm_key(obj_id)
            if key in known:
                continue
            refs.setdefault(key, {
                "id": obj_id, "kind": "table" if label == "Table" else "figure",
                "sid": paragraph["sid"], "page": paragraph["page"],
                "readable": False, "referenced_only": True,
                "caption_pid": paragraph["pid"], "body_rows": 0,
            })
    objects.extend(refs.values())
    return objects


def build_scan(index):
    sections = []
    for section in index["sections"]:
        first = next((p for p in index["paragraphs"] if p["sid"] == section["sid"]), None)
        sections.append({
            "sid": section["sid"], "title": section["title"], "role": section["role"],
            "level": section["level"], "chars": section["chars"],
            "substantive": C.is_substantive(section),
            "first_pid": first["pid"] if first else None,
            "page_start": section["page_start"], "page_end": section["page_end"],
        })
    numbers = scan_numbers(index)
    limits = scan_limits(index)
    strength = scan_strength(index)
    conflicts = scan_abstract_conflicts(index)
    objects = scan_objects(index)
    return {
        "case_id": index.get("case_id", ""),
        "sections": sections,
        "numbers": numbers,
        "limits": limits,
        "strength": strength,
        "conflicts": conflicts,
        "abstract_conflicts": conflicts,
        "objects": objects,
        "questions": index.get("questions", []),
        "stats": {
            "numbers": len(numbers),
            "limits": len(limits),
            "strength": len(strength),
            "conflicts": len(conflicts),
            "abstract_conflicts": len(conflicts),
            "objects": len(objects),
        },
    }


def format_scan_summary(scan):
    lines = ["case_id: %s" % (scan.get("case_id") or "(none)")]
    lines.append("sections: %d substantive / %d" % (
        sum(1 for s in scan["sections"] if s["substantive"]), len(scan["sections"])))
    for item in scan["sections"]:
        if item["substantive"]:
            lines.append("  %s %-38s %5d chars  %s" % (
                item["sid"], item["title"][:38], item["chars"], item["role"]))
    lines.append("number candidates: %d" % len(scan["numbers"]))
    lines.append("limitation cues: %d" % len(scan["limits"]))
    lines.append("strength cues: %d" % len(scan["strength"]))
    lines.append("abstract/body conflict candidates: %d" % len(
        scan.get("conflicts", scan.get("abstract_conflicts", []))))
    lines.append("objects: %s" % ", ".join(
        "%s%s" % (o["id"], "" if o.get("readable") else "(unreadable)")
        for o in scan["objects"]) or "(none)")
    if scan["questions"]:
        lines.append("questions: %d" % len(scan["questions"]))
    return "\n".join(lines)
