#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py - offline invariant checks for the stats auditor (no network, no files).

Run: python3 scripts/selftest.py
Exit 0 only when every check passes; prints "PASS n/n".
"""
import os
import sys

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
