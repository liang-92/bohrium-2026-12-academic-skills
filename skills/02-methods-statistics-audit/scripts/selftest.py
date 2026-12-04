#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py - offline invariant checks for the stats auditor (no network; temp files only).

Run: python3 scripts/selftest.py
Exit 0 only when every check passes; prints "PASS n/n".
"""
import os
import sys
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_core  # noqa: E402
import check_stats  # noqa: E402

CHECKS = []


def check(name, cond):
    CHECKS.append((name, bool(cond)))


def index_of(text):
    blocks = audit_core.segment([{"source": "selftest", "text": text}])
    items = audit_core.index_blocks(blocks)
    return {"blocks": blocks, "items": items, "sections": [], "stats": {}}


def rules_of(text):
    return check_stats.run(index_of(text))


def main():
    check("heading dotted number", audit_core.is_heading("1. Introduction") == "1 Introduction")
    check("heading dotted subsection", audit_core.is_heading("2.1 Study design") == "2.1 Study design")
    check("reference line is not a heading",
          audit_core.is_heading("1. Smith J. A study of things. 2020.") is None)
    check("cjk sentence split", len(audit_core.sentences("甲。乙！丙？")) == 3)

    short_cn = audit_core.segment([{"source": "t", "text": "摘要\n\n疼痛下降57%。\n"}])
    check("short cjk paragraph is kept", len(short_cn) == 1)

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    fixture = os.path.join(root, "examples", "example_docx_case.docx")
    check("docx fixture exists", os.path.exists(fixture))
    if os.path.exists(fixture):
        tmp = tempfile.mkdtemp(prefix="docx-case-")
        case_path = os.path.join(tmp, "case.json")
        with open(case_path, "w", encoding="utf-8") as fh:
            json.dump({"manuscript": fixture}, fh)
        docs = audit_core.discover_documents(case_path, tmp)[1]
        blocks = audit_core.segment(docs)
        idx = {"blocks": blocks, "items": audit_core.index_blocks(blocks), "sections": [], "stats": {}}
        check("docx fixture parses into sections",
              len(blocks) >= 5 and len({b["section"] for b in blocks}) >= 4)
        check("docx fixture yields a CI/p contradiction",
              any("跨 1" in r["finding"] for r in check_stats.run(idx)))

    multi = os.path.join(root, "examples", "multidoc", "case.json")
    check("multi-document fixture exists", os.path.exists(multi))
    if os.path.exists(multi):
        case, docs = audit_core.discover_documents(multi, tempfile.mkdtemp(prefix="multi-"))
        blocks = audit_core.segment(docs)
        idx = {"blocks": blocks, "items": audit_core.index_blocks(blocks), "sections": [], "stats": {}}
        expected = json.load(open(os.path.join(os.path.dirname(multi), "expected.json"), encoding="utf-8"))
        marker = expected["finding_markers"][0]
        findings = [r for r in check_stats.run(idx) if marker in r["finding"]]
        check("multi-document case loads both documents",
              len(docs) >= expected["documents"] and len({d["source"] for d in docs}) >= expected["documents"])
        check("multi-document merge keeps both CI/p findings",
              len(findings) >= expected["min_findings"]
              and len(findings[0].get("related_locations", [])) >= expected["min_related_locations"])

    declared = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "examples", "example_case_declared.json")
    if os.path.exists(declared):
        case, docs = audit_core.discover_documents(declared, tempfile.mkdtemp(prefix="declared-"))
        blocks = audit_core.segment(docs)
        idx = {"blocks": blocks, "items": audit_core.index_blocks(blocks), "sections": [], "stats": {}}
        check("declared sample-size limitation is not re-reported",
              check_stats.rule_sample_size(idx) == [])

    text = "All participants completed a self-reported treat-\nment adherence questionnaire."
    blocks = audit_core.segment([{"source": "selftest", "text": text}])
    check("quote tolerates line-break hyphen",
          audit_core.verify_quote(blocks, "completed a self-reported treatment adherence questionnaire"))
    check("quote tolerates ellipsis",
          audit_core.verify_quote(blocks, "All participants … adherence questionnaire"))

    p_bad = rules_of("Results\n\nThe effect was significant (OR 2.1, p=1.2).\n")
    check("p out of range is flagged", any("超出 [0,1]" in r["finding"] for r in p_bad))

    p_neg = rules_of("Results\n\nThe effect was significant (p=-0.03).\n")
    check("negative p is flagged", any("超出 [0,1]" in r["finding"] for r in p_neg))

    ci_bad = rules_of("Results\n\nThe effect was significant (OR 1.4, 95% CI 1.84 to 1.10, p=0.03).\n")
    check("reversed CI is flagged", any("上下界颠倒" in r["finding"] for r in ci_bad))

    ci_zero = rules_of("Results\n\nThe effect was significant (OR 1.4, 95% CI 1.10 to 1.10, p=0.03).\n")
    check("zero-width CI is flagged", any("宽度为 0" in r["finding"] for r in ci_zero))

    ci_ratio = rules_of("Results\n\nThe odds ratio was 0.82 (95% CI 0.70 to 1.05, p=0.04).\n")
    check("ratio CI crossing 1 is flagged", any("跨 1" in r["finding"] for r in ci_ratio))

    or_word = rules_of("Results\n\nPain or disability improved (p=0.03).\n")
    check("the word 'or' is not mistaken for an odds ratio",
          any("未给出任何效应量" in r["finding"] for r in or_word))

    pct_only = rules_of("Results\n\nPain was reported by 45% (n=54).\n")
    check("percentage with only a numerator count is not re-computed",
          not any("百分比与分母不匹配" in r["finding"] for r in pct_only))

    methods_ci = rules_of("Methods\n\nWe calculated the 95% CI for each estimate.\n\n"
                          "Results\n\nPain improved (p=0.03).\n")
    check("a methods-only CI mention does not hide missing effect size",
          any("未给出任何效应量" in r["finding"] for r in methods_ci))

    refs_guard = rules_of("Methods\n\nWe compared three groups with pairwise t-tests.\n\n"
                          "Results\n\nA improved (p=0.01). B improved (p=0.02). C improved (p=0.03).\n\n"
                          "References\n\n1. Smith J. Bonferroni correction in trials. 2020.\n")
    check("a reference title does not silence a multiplicity finding",
          any("多重比较" in r["finding"] for r in refs_guard))

    cited_causal = rules_of("Abstract\n\nSmith et al. (2020) report that sedentary time causes pain.\n\n"
                            "Methods\n\nThis was a cohort study.\n")
    check("a cited causal sentence is not the authors' overreach",
          not any("因果措辞" in r["finding"] for r in cited_causal))

    multi_ci = rules_of("Methods\n\nWe used a linear mixed model.\n\nResults\n\n"
                        "FEV1 changed 0.21 L (95% CI 0.12 to 0.30) and 0.05 L "
                        "(95% CI -0.02 to 0.12); the difference was 0.16 L "
                        "(95% CI 0.05 to 0.27, p=0.004).\n")
    check("a p value after a later CI is not attached to an earlier CI",
          not any("区间与显著性结论矛盾" in r["finding"] for r in multi_ci))

    clean = ("Abstract\n\nWe assessed sedentary time and pain in 120 office workers.\n\n"
             "Methods\n\nWe enrolled 120 participants. Sample size was based on a power analysis "
             "(Cohen's d=0.5, alpha=0.05, power=0.80). Missing data (3%) were handled by multiple "
             "imputation. Bonferroni correction was applied across three outcomes.\n\n"
             "Results\n\nSedentary time was associated with pain in a logistic regression "
             "(OR 1.42, 95% CI 1.10 to 1.84, p=0.03).\n")
    check("clean manuscript yields no rule findings", rules_of(clean) == [])

    cjk = ("方法\n\n我们将受试者分为三组，采用t检验比较组间差异，共纳入120名患者。\n\n"
           "结果\n\n三组之间差异有统计学意义（p=0.01）。\n")
    cjk_rules = rules_of(cjk)
    check("chinese three-group t-test is flagged",
          any("多组" in r["finding"] and "t 检验" in r["finding"] for r in cjk_rules))

    cohort = "Abstract\n\nIn this cross-sectional survey of 120 workers, pain was 45% (n=54), p=0.03.\n\n" \
             "Discussion\n\nSedentary time causes pain.\n"
    check("observational causal wording is flagged",
          any("因果措辞" in r["finding"] for r in rules_of(cohort)))

    failed = [name for name, ok in CHECKS if not ok]
    print(("PASS %d/%d" % (len(CHECKS) - len(failed), len(CHECKS))) if not failed
          else ("FAIL: " + "; ".join(failed)))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
