"""Shared helpers for lit-translate.

Pure standard library. All conservation checks are deterministic and
operate on plain strings, so repeated runs give identical numbers.
"""
from __future__ import annotations

import json
import os
import re
import sys
import unicodedata

SEG_STATUS = ("translated", "untranslated", "partial")
RESULT_STATUS = ("success", "partial", "cannot_determine", "refused")

NUMBER_RE = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?(?:\s*[×x]\s*10\s*\^?\s*[-+]?\d+)?")
UNIT_RE = re.compile(
    r"(?<![A-Za-z])("
    r"%|‰|wt%|vol%|at%|ppm|ppb|GPa|MPa|kPa|Pa|mg|kg|μg|ng|mL|L|mmol|mol|mM|μM|nM|"
    r"°C|K|min|ms|nm|μm|um|mm|cm|km|kHz|MHz|GHz|Hz|mV|mA|kW|MW|kDa|Da|"
    r"eV|meV|rpm|bar|atm|Torr|kb|Mb|GB|TB|h|s|m|g|V|W"
    r")(?![A-Za-z])")
CITATION_RE = re.compile(r"\[[0-9][0-9,\-–—\s]*\]|\([A-Z][A-Za-z\-]+(?:\s+et al\.)?,?\s+\d{4}[a-z]?\)")
EQNUM_RE = re.compile(r"\(\s*\d+[a-z]?\s*\)")
FIGTAB_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Table)\s*\d+[a-z]?", re.I)

NEG_EN_RE = re.compile(r"\b(not|no|never|without|except|cannot|can not|neither|nor|none)\b|"
                       r"\b(non|un)-[a-z]", re.I)
NEG_ZH_RE = re.compile(r"不|未|无|非|没有|不能|否|缺|从未|无法")
MODAL_EN_RE = re.compile(r"\b(may|might|could|possibly|likely|probably|appear|appears|seem|seems|suggest|suggests)\b", re.I)
MODAL_ZH_RE = re.compile(r"可能|或许|也许|推测|似乎|大概|有望|或可")
MODAL_UPGRADE_ZH_RE = re.compile(r"必将|一定会|必然|将会|将会|将|会")

TARGET_STOP = {
    "the", "a", "an", "of", "in", "on", "for", "to", "and", "or", "with", "by",
    "from", "as", "at", "is", "are", "was", "were", "be", "been", "this", "that",
    "these", "those", "we", "our", "their", "its", "it", "they", "not", "no",
    "can", "may", "using", "used", "based", "than", "more", "most", "such",
}


def setup_stdout():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def dump_json(obj, path, indent=2):
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(obj, handle, ensure_ascii=False, indent=indent)
        handle.write("\n")
    os.replace(tmp, path)


_WS = re.compile(r"[\s\u3000\xa0]+")


def norm_space(text):
    if not isinstance(text, str):
        return ""
    text = text.replace("\u3000", " ").replace("\xa0", " ")
    return _WS.sub(" ", text).strip()


def norm_key(text):
    return unicodedata.normalize("NFKC", norm_space(text)).casefold()


def is_under_examples(path):
    parts = [p.lower() for p in re.split(r"[\\/]+", os.path.abspath(path))]
    return "examples" in parts


def text_of(segment):
    return segment.get("text", "") if isinstance(segment, dict) else ""


def joined_text(items, field="text"):
    return "\n".join(str(i.get(field, "")) for i in items if isinstance(i, dict))


def count_matches(regex, text):
    return [m.group(0) for m in regex.finditer(text or "")]


def unique(items):
    seen = []
    for item in items:
        if item not in seen:
            seen.append(item)
    return seen


def _ascii_parens(text):
    return (text or "").replace("（", "(").replace("）", ")")


def conservation_pair(source, target):
    """Return the six conservation checks for one source/target pair."""
    source = source or ""
    target = target or ""

    src_numbers = unique(count_matches(NUMBER_RE, source))
    tgt_numbers = unique(count_matches(NUMBER_RE, target))
    number_missing = [n for n in src_numbers if n not in tgt_numbers]

    src_units = unique([m.group(1) for m in UNIT_RE.finditer(source)])
    tgt_units = unique([m.group(1) for m in UNIT_RE.finditer(target)])
    unit_missing = [u for u in src_units if u not in tgt_units]

    src_eq = unique(count_matches(EQNUM_RE, _ascii_parens(source)))
    tgt_eq = unique(count_matches(EQNUM_RE, _ascii_parens(target)))
    eq_missing = [e for e in src_eq if e.replace(" ", "") not in
                  [t.replace(" ", "") for t in tgt_eq]]

    src_cites = unique(count_matches(CITATION_RE, _ascii_parens(source)))
    tgt_cites = unique(count_matches(CITATION_RE, _ascii_parens(target)))
    cite_missing = [c for c in src_cites if c not in tgt_cites]

    src_neg = len(NEG_EN_RE.findall(source))
    tgt_neg = len(NEG_ZH_RE.findall(target))
    if src_neg == 0 and tgt_neg == 0:
        negation = {"expected": 0, "preserved": 0, "missing": [], "pass": "not_applicable"}
    else:
        negation = {"expected": src_neg, "preserved": min(src_neg, tgt_neg),
                    "missing": [] if (src_neg == 0 or tgt_neg > 0) else ["negation dropped"],
                    "pass": (src_neg == 0 or tgt_neg > 0)}

    src_modal = len(MODAL_EN_RE.findall(source))
    tgt_modal = len(MODAL_ZH_RE.findall(target))
    upgrade = []
    if src_modal and not tgt_modal and MODAL_UPGRADE_ZH_RE.search(target):
        upgrade.append("modal upgraded to certainty (将/会/必然)")
    modality = {"expected": src_modal, "preserved": tgt_modal,
                "missing": upgrade if (src_modal and tgt_modal == 0) else [],
                "pass": "not_applicable" if (src_modal == 0 and tgt_modal == 0)
                else (not upgrade and (not src_modal or tgt_modal > 0))}

    def verdict(missing, expected):
        if expected == 0:
            return "not_applicable"
        return not missing

    numbers = {"expected": len(src_numbers), "preserved": len(src_numbers) - len(number_missing),
               "missing": number_missing, "pass": verdict(number_missing, len(src_numbers))}
    units = {"expected": len(src_units), "preserved": len(src_units) - len(unit_missing),
             "missing": unit_missing, "pass": verdict(unit_missing, len(src_units))}
    equations = {"expected": len(src_eq), "preserved": len(src_eq) - len(eq_missing),
                 "missing": eq_missing, "pass": verdict(eq_missing, len(src_eq))}
    citations = {"expected": len(src_cites), "preserved": len(src_cites) - len(cite_missing),
                 "missing": cite_missing, "pass": verdict(cite_missing, len(src_cites))}

    return {
        "numbers": numbers,
        "units": units,
        "equation_numbers": equations,
        "citation_markers": citations,
        "negation": negation,
        "modality": modality,
    }


def merge_conservation(pairs):
    """Aggregate per-segment conservation into document totals."""
    keys = ("numbers", "units", "equation_numbers", "citation_markers",
            "negation", "modality")
    total = {}
    for key in keys:
        expected = 0
        preserved = 0
        missing = []
        applicable = False
        failed = False
        for pair in pairs:
            item = pair[key]
            expected += item.get("expected", 0)
            preserved += item.get("preserved", 0)
            missing.extend(item.get("missing", []))
            if item.get("pass") not in (True, "not_applicable"):
                failed = True
            if item.get("pass") != "not_applicable":
                applicable = True
        if not applicable:
            verdict = "not_applicable"
        else:
            verdict = not failed
        total[key] = {
            "expected": expected,
            "preserved": preserved,
            "missing": missing[:50],
            "pass": verdict,
        }
    return total


def glossary_conflicts(entries):
    """Return entries whose source_term maps to more than one target_term."""
    by_source = {}
    for entry in entries:
        source = norm_key(entry.get("source_term", ""))
        target = (entry.get("target_term") or "").strip()
        if source and target:
            by_source.setdefault(source, []).append(target)
    conflicts = []
    for source, targets in by_source.items():
        if len(set(targets)) > 1:
            conflicts.append({"source_term": source, "target_terms": sorted(set(targets))})
    return conflicts


def term_check(entries, source_text, target_text):
    """Term consistency: every locked term used where its source occurs."""
    checked = []
    missing = []
    for entry in entries:
        source = entry.get("source_term", "")
        target = entry.get("target_term") or ""
        if not source or not target:
            continue
        src_hits = len(re.findall(re.escape(source), source_text, re.I))
        tgt_hits = target_text.count(target)
        item = {"source_term": source, "target_term": target,
                "source_occurrences": src_hits, "target_occurrences": tgt_hits,
                "consistent": not (src_hits > 0 and tgt_hits == 0)}
        checked.append(item)
        if not item["consistent"]:
            missing.append(item)
    rate = (len(checked) - len(missing)) / len(checked) if checked else 1.0
    return {"checked": checked, "missing": missing, "rate": round(rate, 4)}


def term_check_segments(entries, translation):
    """Stricter lock: a term present in one source segment must appear in that same
    segment's translation, not merely somewhere in the document."""
    locked = [(e.get("source_term", ""), e.get("target_term") or "")
              for e in entries if e.get("source_term") and e.get("target_term")]
    violations = []
    checked = 0
    for item in translation:
        source = item.get("source_text") or ""
        target = item.get("target_text") or ""
        if not target:
            continue
        for source_term, target_term in locked:
            if not re.search(re.escape(source_term), source, re.I):
                continue
            checked += 1
            if target_term not in target:
                violations.append({
                    "seg_id": item.get("seg_id"),
                    "source_term": source_term,
                    "locked_target": target_term,
                })
    return {"pairs_checked": checked, "violations": violations,
            "pass": not violations}


PROTECTED_RE = re.compile(
    r"\$[^$]{1,160}\$|\\\([^)]{1,160}\\\)|\\\[[^\]]{1,160}\\\]|\\ce\{[^}]{1,160}\}|"
    r"[A-Za-z]{1,4}_\{?[A-Za-z0-9]{1,8}\}?")


def _compact(text):
    return re.sub(r"\s+", "", text or "")


def protected_tokens(source, target):
    """Inline math and subscripted symbols must survive translation verbatim."""
    tokens = unique([m.group(0) for m in PROTECTED_RE.finditer(source or "")])
    tokens = [t for t in tokens if len(_compact(t)) > 2]
    target_flat = _compact(target)
    missing = [t for t in tokens if _compact(t) not in target_flat]
    return {"expected": len(tokens), "preserved": len(tokens) - len(missing),
            "missing": missing,
            "pass": "not_applicable" if not tokens else not missing}


def result_checks(result, segments, tolerance=0):
    """Deterministic checks used by consistency.py and selfcheck.py."""
    problems = []
    translation = result.get("translation")
    if not isinstance(translation, list):
        return {"ok": False, "problems": ["translation must be a list"]}
    seg_list = segments if isinstance(segments, list) else (
        segments.get("segments", []) if isinstance(segments, dict) else [])
    expected_ids = [s.get("seg_id") for s in seg_list]
    got_ids = [t.get("seg_id") for t in translation]

    if got_ids != expected_ids:
        missing = [i for i in expected_ids if i not in got_ids]
        extra = [i for i in got_ids if i not in expected_ids]
        problems.append("seg_id order/set mismatch (missing=%s extra=%s)" % (
            missing[:8], extra[:8]))

    for item in translation:
        if not item.get("source_text") and "no_text_layer" not in (item.get("flags") or []):
            problems.append("%s: source_text empty" % item.get("seg_id"))
        if not item.get("source_location"):
            problems.append("%s: source_location empty" % item.get("seg_id"))
        if not item.get("target_text") and item.get("translation_status") != "untranslated":
            problems.append("%s: target_text empty without untranslated status" % item.get("seg_id"))
        if item.get("translation_status") not in SEG_STATUS:
            problems.append("%s: translation_status %r not in %s" % (
                item.get("seg_id"), item.get("translation_status"), list(SEG_STATUS)))

    glossary = result.get("glossary")
    if not isinstance(glossary, list) or not glossary:
        problems.append("glossary missing or empty")
        glossary = []
    for entry in glossary:
        for field in ("source_term", "category", "first_occurrence", "basis"):
            if not entry.get(field):
                problems.append("glossary entry %r: field %s missing" % (
                    entry.get("source_term"), field))
    conflicts = glossary_conflicts(glossary)
    if conflicts and not result.get("glossary_conflicts"):
        problems.append("glossary has %d multi-target conflict(s) not recorded" % len(conflicts))

    coverage = result.get("coverage") or {}
    for key in ("paragraphs", "figure_captions", "table_headers", "equations", "references"):
        item = coverage.get(key) or {}
        if item.get("translated", 0) > item.get("expected", 0):
            problems.append("coverage.%s translated > expected" % key)

    conservation = result.get("conservation") or {}
    for key in ("numbers", "units", "equation_numbers", "citation_markers",
                "negation", "modality"):
        if key not in conservation:
            problems.append("conservation.%s missing (all six counters are required)" % key)
            continue
        item = conservation.get(key) or {}
        if item.get("pass") is False:
            problems.append("conservation.%s failed (%d missing)" % (
                key, len(item.get("missing", []))))

    untranslated = result.get("untranslated")
    if not isinstance(untranslated, list):
        problems.append("untranslated must be a list")
        untranslated = []
    for item in untranslated:
        if not item.get("reason"):
            problems.append("untranslated entry %r lacks reason" % item.get("seg_id"))

    listed_gaps = {item.get("seg_id") for item in untranslated if isinstance(item, dict)}
    known_ids = {t.get("seg_id") for t in translation}
    for item in untranslated:
        if isinstance(item, dict) and item.get("seg_id") not in known_ids:
            problems.append("untranslated entry %r is not a translation seg_id" % item.get("seg_id"))
    for item in translation:
        if (item.get("target_text") or "").strip() and item.get("seg_id") in listed_gaps:
            problems.append("%s: listed untranslated but target_text is non-empty" % item.get("seg_id"))
    silent_gaps = [t.get("seg_id") for t in translation
                   if not (t.get("target_text") or "").strip()
                   and t.get("seg_id") not in listed_gaps]
    for seg_id in silent_gaps:
        problems.append("%s: no target_text and not listed in untranslated" % seg_id)

    known_terms = {norm_key(e.get("source_term", "")) for e in glossary
                   if norm_key(e.get("source_term", ""))}
    for item in translation:
        for term in item.get("locked_terms", []) or []:
            if norm_key(term) not in known_terms:
                problems.append("%s: locked term %r not in glossary" % (item.get("seg_id"), term))

    return {"ok": not problems, "problems": problems,
            "counts": {"segments": len(seg_list), "translation": len(translation),
                       "glossary": len(glossary), "untranslated": len(untranslated)}}
