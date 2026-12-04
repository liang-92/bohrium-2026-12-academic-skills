# -*- coding: utf-8 -*-
"""Step 3: conservation guard. Compare the original and the revised draft
item by item, so "cleaner" never silently becomes "changed the science".

Usage:
  python3 rewrite_guard.py --draft /app/work/draft.json \
      --revised /app/work/revised.txt --edits /app/work/edits.json \
      --out /app/work/guard.json

Exit 2 when a hard conservation check fails; 0 otherwise.  assemble.py imports
check() directly and embeds the returned dict as result.conservation.
"""
import argparse
import collections
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

NUM = re.compile(r"(?<![A-Za-z0-9_.])\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?")
UNIT = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|‰|mg|g|kg|μg|ug|ng|pg|mL|ml|L|μL|uL|mM|μM|uM|nM|pM|"
    r"mol/L|mmol/L|kDa|Da|bp|kb|nm|μm|um|mm|cm|m|s|min|h|d|wk|yr|°C|℃|K|Pa|"
    r"kPa|MPa|V|mV|mA|W|J|kJ|kcal|Hz|kHz|MHz|rpm|Gy|Sv|IU|U|copies|CFU|"
    r"log10|log2)", re.I)
CITE_BRACKET = re.compile(r"\[\s*(\d+(?:\s*[-,–]\s*\d+)*)\s*\]")
CITE_AUTHOR = re.compile(r"[A-Z][A-Za-z\-]+\s+et\s+al\.?\s*[\[(]?\s*(\d{4})")
FIG = re.compile(r"(?:Fig(?:ure)?\.?|图)\s*\d+[A-Ca-c]?|"
                 r"(?:Table|表)\s*\d+[A-Ca-c]?|"
                 r"(?:Eq\.?|Equation|式)\s*[\(（]?\d+[\)）]?", re.I)
NEG = re.compile(r"并非|不无|未必|未能|未|没有|无显著|无|不能|无法|不得|"
                 r"尚不能|尚未|从未|不再|不含|不具|不符合|not\b|no\b|never\b|"
                 r"none\b|cannot\b|can't\b|without\b|neither\b|nor\b", re.I)
WEAK = re.compile(r"可能|或许|也许|推测|倾向于|尚未|未排除|有待|尚需|尚待|"
                  r"may\b|might\b|could\b|possibly\b|perhaps\b|likely\b|arguably\b",
                  re.I)
MID = re.compile(r"提示|表明|说明|暗示|suggest|indicate|imply|point\s+to", re.I)
STRONG = re.compile(r"证明|证实|确认|确定|确立|show|demonstrate|confirm|prove|"
                    r"establish", re.I)
CAUSAL = re.compile(r"caus(?:e|es|ed|ing)|leads?\s+to|result(?:s|ed|ing)?\s+in|"
                    r"driv(?:e|es|en)|induc(?:e|es|ed)|导致|引起|造成|使得|归因于", re.I)
CORREL = re.compile(r"associat(?:e|ed|ion)|correlat(?:e|ed|ion)|related\s+to|"
                    r"相关|关联|伴随|有关", re.I)
SCOPE = re.compile(r"in\s+this\s+(?:cohort|population|sample|dataset)|"
                   r"in\s+our\s+(?:cohort|sample)|在本队列|在本研究人群|本研究样本|"
                   r"in\s+vitro|体外|ex\s+vivo|in\s+vivo|体内|"
                   r"under\s+these\s+conditions|在本条件下|at\s+this\s+dose|在此剂量", re.I)

ALLOWED_KINDS = {"redundant_defensive", "necessary_hedge_kept",
                 "fact_strength_preserved", "style"}
KEPT_CRITERIA = {"sample_limit", "design_limit", "condition_limit",
                 "dose_time_limit", "negative_result", "stat_uncertainty",
                 "attribution", "ethics_or_authorization", "translation_lock",
                 "author_stated_limit", "fact_strength_scope",
                 "negated_alternative", "other"}


def _counter(regex_or_iter):
    return collections.Counter(regex_or_iter)


def _nums(text):
    return [m.group(0).replace(",", ".") for m in NUM.finditer(text)]


def _units(text):
    out = []
    for m in UNIT.finditer(text):
        out.append(re.sub(r"\s+", "", m.group(0)).lower())
    return out


def _citation_tokens(text):
    out = []
    for m in CITE_BRACKET.finditer(text):
        body = m.group(1)
        body = body.replace("–", "-")
        for part in body.split(","):
            part = part.strip()
            if "-" in part:
                a, b = part.split("-", 1)
                if a.strip().isdigit() and b.strip().isdigit():
                    lo, hi = int(a), int(b)
                    if 0 <= hi - lo <= 60:
                        out.extend("[%d]" % n for n in range(lo, hi + 1))
                        continue
            out.append("[%s]" % part)
    for m in CITE_AUTHOR.finditer(text):
        out.append("author-year:%s" % m.group(1))
    return out


def _apply_edits(original, edits):
    """Apply edits in order with whitespace-tolerant matching."""
    current = original
    applied, problems = [], []
    for ed in edits:
        if not isinstance(ed, dict):
            problems.append({"id": None, "code": "edit_not_object"})
            continue
        before = (ed.get("before") or "").strip()
        after = ed.get("after") or ""
        if not before or not after.strip():
            problems.append({"id": ed.get("id"), "code": "empty_before_or_after"})
            continue
        span = common.find_fragment(current, before)
        if not span:
            problems.append({"id": ed.get("id"), "code": "before_not_found",
                             "before": before[:60]})
            continue
        start, end = span
        matched = current[start:end]
        current = current[:start] + after + current[end:]
        applied.append({"id": ed.get("id"), "start": start,
                        "matched": matched})
    return current, applied, problems


def _modal_profile(text):
    return {"weak": len(WEAK.findall(text)), "mid": len(MID.findall(text)),
            "strong": len(STRONG.findall(text))}


def _grade(text):
    p = _modal_profile(text)
    if p["strong"]:
        return "strong"
    if p["mid"]:
        return "mid"
    if p["weak"]:
        return "weak"
    return "plain"


def check(original, revised, edits=None, min_ratio=0.75, max_ratio=1.05):
    edits = [ed for ed in (edits or []) if isinstance(ed, dict)] if isinstance(edits, list) else []
    issues, warnings = [], []
    on, rn = common.canon(original), common.canon(revised)

    # ---- 1 numbers -----------------------------------------------------
    nb, na = collections.Counter(_nums(on)), collections.Counter(_nums(rn))
    missing = sorted((nb - na).elements())
    added = sorted((na - nb).elements())
    numbers = {"ok": not missing and not added,
               "before_count": sum(nb.values()), "after_count": sum(na.values()),
               "missing": missing, "added": added}
    if missing:
        issues.append({"code": "number_lost", "detail": "删掉了原文数值: %s"
                       % ", ".join(missing[:8])})
    if added:
        issues.append({"code": "number_added", "detail": "改后出现原文没有的数值: %s"
                       % ", ".join(added[:8])})

    # ---- 2 units -------------------------------------------------------
    ub, ua = collections.Counter(_units(on)), collections.Counter(_units(rn))
    umiss = sorted((ub - ua).elements())
    units = {"ok": not umiss, "missing": umiss,
             "before_count": sum(ub.values()), "after_count": sum(ua.values())}
    if umiss:
        issues.append({"code": "unit_lost", "detail": "单位/量纲丢失: %s"
                       % ", ".join(umiss[:6])})

    # ---- 3 citations ---------------------------------------------------
    cb, ca = collections.Counter(_citation_tokens(on)), collections.Counter(_citation_tokens(rn))
    cmiss = sorted((cb - ca).elements())
    cadd = sorted((ca - cb).elements())
    citations = {"ok": not cmiss and not cadd, "missing": cmiss, "added": cadd,
                 "before_count": sum(cb.values()), "after_count": sum(ca.values())}
    if cmiss:
        issues.append({"code": "citation_lost", "detail": "引用编号丢失: %s"
                       % ", ".join(cmiss[:6])})
    if cadd:
        issues.append({"code": "citation_added", "detail": "出现原文没有的引用编号: %s"
                       % ", ".join(cadd[:6])})

    # ---- 4 figure / table pointers --------------------------------------
    fb, fa = collections.Counter(FIG.findall(on)), collections.Counter(FIG.findall(rn))
    fmiss = sorted((fb - fa).elements())
    figure_refs = {"ok": not fmiss, "missing": fmiss,
                   "before_count": sum(fb.values()), "after_count": sum(fa.values())}
    if fmiss:
        issues.append({"code": "figure_ref_lost", "detail": "图表/公式指向丢失: %s"
                       % ", ".join(fmiss[:6])})

    # ---- 5 negation & modal strength ------------------------------------
    # Token counts alone punish legitimate synonym swaps ("不能" -> "尚未").
    # The hard check is polarity: a negated result that becomes affirmative.
    gb, ga = collections.Counter(NEG.findall(on)), collections.Counter(NEG.findall(rn))
    removed_neg = sorted((gb - ga).elements())
    polarity_pairs = [
        (re.compile(r"(?:不|无|未|非|not|no)\s*(?:显著|明显|significan)", re.I),
         "not_significant_to_significant"),
        (re.compile(r"(?:不|无|未|not|no)\s*(?:存在)?\s*(?:差异|差别|difference|effect)", re.I),
         "no_difference_to_difference"),
        (re.compile(r"(?:差异|差别|结果)\s*(?:无|不)\s*(?:具有)?\s*(?:统计学?意义|显著|差异)", re.I),
         "no_difference_to_difference"),
        (re.compile(r"(?:不能|无法|难以|尚未|未|not)\s*(?:.{0,4})?(?:排除|exclude|rule\s+out)", re.I),
         "cannot_exclude_to_exclude"),
    ]
    polarity_flips = []
    for ed in edits:
        for rx, code in polarity_pairs:
            if rx.search(ed.get("before") or "") and not rx.search(ed.get("after") or ""):
                polarity_flips.append({"id": ed.get("id"), "code": code})
    justified_neg = []
    for tok in list(removed_neg):
        for ed in edits:
            b, a = ed.get("before") or "", ed.get("after") or ""
            if tok in b and tok not in a and ed.get("kind") == "redundant_defensive":
                justified_neg.append({"token": tok, "edit": ed.get("id"),
                                      "risk": ed.get("risk", "none")})
                break

    upgrades, downgrades = [], []
    double_neg = re.compile(r"并非不可能|不无可能|未必不能|not impossible|"
                            r"cannot be excluded|cannot rule out")
    for ed in edits:
        grade_b, grade_a = _grade(ed.get("before") or ""), _grade(ed.get("after") or "")
        order = {"plain": 0, "weak": 1, "mid": 2, "strong": 3}
        if double_neg.search(ed.get("before") or ""):
            continue
        if order[grade_a] > order[grade_b]:
            upgrades.append({"id": ed.get("id"), "from": grade_b, "to": grade_a})
        elif order[grade_a] < order[grade_b]:
            downgrades.append({"id": ed.get("id"), "from": grade_b, "to": grade_a})
    if polarity_flips:
        issues.append({"code": "negation_polarity_flip",
                       "detail": "否定结论被改成肯定: %s" % polarity_flips[:3]})
    if upgrades:
        issues.append({"code": "modal_strength_upgraded",
                       "detail": "结论强度被上调: %s" % upgrades[:3]})
    if downgrades:
        issues.append({"code": "modal_strength_downgraded",
                       "detail": "结论强度被下调: %s" % downgrades[:3]})

    negation_modal = {
        "ok": not polarity_flips and not upgrades and not downgrades,
        "negation_before": sum(gb.values()), "negation_after": sum(ga.values()),
        "negation_delta": sum(ga.values()) - sum(gb.values()),
        "removed_negations": removed_neg, "justified": justified_neg,
        "polarity_flips": polarity_flips,
        "strength_upgrade": upgrades, "strength_downgrade": downgrades,
    }

    # ---- 6 causal vs correlation, scope qualifiers ------------------------
    causal_b, causal_a = len(CAUSAL.findall(on)), len(CAUSAL.findall(rn))
    corr_b, corr_a = len(CORREL.findall(on)), len(CORREL.findall(rn))
    causal_upgrade = [ed.get("id") for ed in edits
                      if (CAUSAL.search(ed.get("after") or "")
                          and not CAUSAL.search(ed.get("before") or "")
                          and CORREL.search(ed.get("before") or ""))]
    scope_missing = [m.group(0) for m in SCOPE.finditer(on)
                     if m.group(0).lower() not in rn.lower()]
    causal_scope = {"ok": causal_a <= causal_b
                    and not causal_upgrade and not scope_missing,
                    "causal_before": causal_b, "causal_after": causal_a,
                    "correlation_before": corr_b, "correlation_after": corr_a,
                    "causal_upgrade_edits": causal_upgrade,
                    "scope_removed": scope_missing}
    if causal_a > causal_b:
        issues.append({"code": "causal_upgrade",
                       "detail": "因果表述增加（相关不能写成因果）"})
    if corr_a < corr_b:
        warnings.append({"code": "correlation_wording_reduced",
                         "detail": "相关性措辞数量减少 %d → %d，请确认只删了非科学语句"
                                   % (corr_b, corr_a)})
    if causal_upgrade:
        issues.append({"code": "association_to_causation",
                       "detail": "把相关改写成了因果: %s" % causal_upgrade[:3]})
    if scope_missing:
        issues.append({"code": "scope_removed",
                       "detail": "删掉了队列/条件/剂量范围限定: %s" % scope_missing[:4]})

    # ---- 7 edits traceability -------------------------------------------
    bad = []
    spans = []
    for ed in edits:
        before = ed.get("before") or ""
        span = common.find_fragment(on, before)
        if not span:
            bad.append({"id": ed.get("id"), "code": "before_not_in_original"})
            continue
        spans.append((span[0], span[1], ed.get("id")))
        if ed.get("kind") not in ALLOWED_KINDS:
            bad.append({"id": ed.get("id"), "code": "bad_kind",
                        "kind": ed.get("kind")})
        if not (ed.get("reason") or "").strip():
            bad.append({"id": ed.get("id"), "code": "empty_reason"})
        if not (ed.get("after") or "").strip():
            bad.append({"id": ed.get("id"), "code": "empty_after"})
        if (ed.get("before") or "").strip() == (ed.get("after") or "").strip():
            bad.append({"id": ed.get("id"), "code": "no_change"})
    overlapping = []
    spans.sort()
    for a, b, eid in spans:
        for c, d, eid2 in spans:
            if (a, b) != (c, d) and a < d and c < b:
                overlapping.append([eid, eid2])
    edits_traceable = {"ok": not bad and not overlapping, "checked": len(edits),
                       "bad": bad, "overlapping": overlapping}
    if bad:
        issues.append({"code": "edit_untraceable", "detail": "%d 条 edit 不可回查" % len(bad)})
    if overlapping:
        issues.append({"code": "edit_overlap", "detail": "edit 区间重叠: %s" % overlapping[:3]})

    # ---- 8 revised must equal edits applied to original ---------------------
    expected, applied, apply_problems = _apply_edits(on, edits)
    mismatch = common.canon(expected) != rn
    if apply_problems:
        issues.append({"code": "edit_apply_failed", "detail": apply_problems[:4]})
    if mismatch:
        warnings.append({"code": "revised_differs_from_edits",
                         "detail": "revised 与 edit 顺序应用的结果不完全一致；如为人工额外修订，应补一条 edit"})

    # ---- 9 length -------------------------------------------------------
    ratio = round(len(rn) / len(on), 4) if on else 0.0
    length = {"ok": min_ratio <= ratio <= max_ratio, "before_chars": len(on),
              "after_chars": len(rn), "ratio": ratio,
              "min_ratio": min_ratio, "max_ratio": max_ratio}
    if ratio > max_ratio:
        issues.append({"code": "text_grew", "detail": "改后变长 %.0f%%，疑似重写/加料"
                       % ((ratio - 1) * 100)})
    if ratio < min_ratio:
        issues.append({"code": "text_shrank", "detail": "改后缩短 %.0f%%，超出安全区间"
                       % ((1 - ratio) * 100)})

    hard_codes = {"number_lost", "number_added", "unit_lost", "citation_lost",
                  "citation_added", "figure_ref_lost", "negation_polarity_flip",
                  "modal_strength_upgraded", "modal_strength_downgraded",
                  "causal_upgrade", "association_to_causation",
                  "scope_removed", "edit_untraceable", "edit_overlap",
                  "edit_apply_failed", "text_grew", "text_shrank"}
    all_pass = not any(i["code"] in hard_codes for i in issues)

    return {
        "numbers": numbers, "units": units, "citations": citations,
        "figure_table_refs": figure_refs, "negation_modal": negation_modal,
        "causal_scope": causal_scope, "length": length,
        "edits_traceable": edits_traceable, "revision_consistency": {
            "ok": not mismatch and not apply_problems,
            "apply_problems": apply_problems,
            "note": "revised == original + edits（空白归一化后）" if not mismatch
                    else "不一致，需补 edit 或修正 after"},
        "issues": issues, "warnings": warnings, "all_pass": all_pass,
    }


def selftest():
    """Three regression cases for quote traceability, including PDF line wraps."""
    cases = []

    original = "值得注意的是，结果可能具有一定的抗炎作用，共纳入42例患者。"
    edit = {"id": "e1", "kind": "redundant_defensive",
            "before": "值得注意的是，结果", "after": "结果",
            "reason": "引导语套话"}
    cases.append(("plain_delete", original,
                  "结果可能具有一定的抗炎作用，共纳入42例患者。", edit, True, 0.6))

    # PDF 断词：原文 inflam-\nmatory，edit 引句写连续的 inflammatory
    original2 = ("The results were inflam-\nmatory, and notably, "
                 "the effect was small (n = 42).")
    edit2 = {"id": "e2", "kind": "redundant_defensive",
             "before": "inflammatory, and notably, the effect",
             "after": "inflammatory; the effect",
             "reason": "删去 notably 引导语，改写标点"}
    revised2 = "The results were inflammatory; the effect was small (n = 42)."
    cases.append(("wrapped_quote", original2, revised2, edit2, True, 0.75))

    # 事实反转：删掉数字 → 必须失败
    edit3 = {"id": "e3", "kind": "redundant_defensive",
             "before": "共纳入42例患者", "after": "共纳入患者",
             "reason": "假装精简"}
    cases.append(("number_lost", original,
                  "值得注意的是，结果可能具有一定的抗炎作用，共纳入患者。",
                  edit3, False, 0.6))

    failed = 0
    for name, src, rev, ed, want, min_ratio in cases:
        rep = check(src, rev, [ed], min_ratio=min_ratio)
        got = bool(rep["all_pass"])
        if got != want:
            failed += 1
            print("FAIL %-14s all_pass=%s want=%s issues=%s"
                  % (name, got, want, [i["code"] for i in rep["issues"]]))
        else:
            print("PASS %-14s all_pass=%s ratio=%.3f"
                  % (name, got, rep["length"]["ratio"]))
    print("SELFTEST pass=%d fail=%d" % (len(cases) - failed, failed))
    return 0 if not failed else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--draft", default="/app/work/draft.json")
    ap.add_argument("--original", default=None, help="plain text original")
    ap.add_argument("--revised", default="/app/work/revised.txt")
    ap.add_argument("--revised-text", default=None)
    ap.add_argument("--edits", default="/app/work/edits.json")
    ap.add_argument("--out", default="/app/work/guard.json")
    ap.add_argument("--min-ratio", type=float, default=0.75)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()

    if args.original:
        original = open(args.original, encoding="utf-8").read()
    else:
        original = common.read_json(args.draft, {}).get("text", "")
    if args.revised_text is not None:
        revised = args.revised_text
    else:
        revised = open(args.revised, encoding="utf-8").read()
    edits_obj = common.read_json(args.edits, {}) or {}
    edits = edits_obj.get("edits", edits_obj if isinstance(edits_obj, list) else [])

    report = check(original, revised, edits, min_ratio=args.min_ratio)
    common.write_json(args.out, report)
    print("GUARD %s | numbers=%s units=%s citations=%s figures=%s modal=%s "
          "causal=%s traceable=%s ratio=%.3f issues=%d"
          % ("PASS" if report["all_pass"] else "FAIL",
             report["numbers"]["ok"], report["units"]["ok"],
             report["citations"]["ok"], report["figure_table_refs"]["ok"],
             report["negation_modal"]["ok"], report["causal_scope"]["ok"],
             report["edits_traceable"]["ok"], report["length"]["ratio"],
             len(report["issues"])))
    for issue in report["issues"]:
        print("  ISSUE %-26s %s" % (issue["code"], issue["detail"]))
    return 0 if report["all_pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
