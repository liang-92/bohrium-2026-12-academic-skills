#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py - offline invariant checks for the logic auditor (no network, no files).

Run: python3 scripts/selftest.py
Exit 0 only when every check passes; prints "PASS n/n".
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_core  # noqa: E402
import check_logic  # noqa: E402

CHECKS = []


def check(name, cond):
    CHECKS.append((name, bool(cond)))


def index_of(text):
    blocks = audit_core.segment([{"source": "selftest", "text": text}])
    return {"blocks": blocks, "items": audit_core.index_blocks(blocks), "sections": [], "stats": {}}


def rules_of(text):
    return check_logic.run(index_of(text))


def main():
    check("heading dotted number", audit_core.is_heading("2. Methods") == "2 Methods")
    check("reference line is not a heading",
          audit_core.is_heading("1. Smith J. A study of things. 2020.") is None)

    table_missing = rules_of("Methods\n\nWe enrolled 40 patients.\n\nTable 2\n\nBaseline data.\n\n"
                             "Results\n\nTable 3 shows the outcome (p=0.04).\n")
    check("missing table is flagged", any("Table 3" in r["finding"] and "不存在" in r["finding"]
                                         for r in table_missing))

    dangling = rules_of("Introduction\n\nPrior work supports this [5].\n\nReferences\n\n"
                        "1. Smith J. A study. 2020.\n2. Lee K. Another. 2021.\n3. Wang L. Third. 2022.\n")
    check("numbered reference list catches dangling citation",
          any("悬空引用" in r["finding"] for r in dangling))

    ref_gap = rules_of("References\n\n1. Smith J. A study. 2020.\n2. Lee K. Another. 2021.\n"
                       "4. Wang L. Third. 2022.\n")
    check("reference numbering gap is flagged", any("缺号 3" in r["finding"] for r in ref_gap))

    cohort = rules_of("Discussion\n\nSedentary time causes pain in office workers.\n\n"
                      "Methods\n\nThis was a cohort study of 200 adults.\n")
    check("cohort causal claim is flagged", any("超出设计" in r["finding"] for r in cohort))
    hedged = rules_of("Discussion\n\nSedentary time may cause pain in office workers.\n\n"
                      "Methods\n\nThis was a cohort study of 200 adults.\n")
    check("hedged causal claim is not flagged", not any("超出设计" in r["finding"] for r in hedged))

    blocks = audit_core.segment([{"source": "selftest", "text": "Methods\n\nWe enrolled 40 patients.\n"}])
    item = audit_core.index_blocks(blocks)[0]
    block = blocks[0]
    finding = check_logic.mk("X", "norm_gap", "norm_violation", "minor", block, item["sentence"],
                             "f", "b", "fix")
    check("anchor without page has no pNone", "pNone" not in finding["location"]["anchor"])

    clash = rules_of("Abstract\n\nSymptom score fell by 57% (p=0.03) after treatment.\n\n"
                     "Results\n\nSymptom score fell by 47% after treatment (p=0.03).\n")
    check("abstract/result percentage clash is flagged", any("不一致" in r["finding"] for r in clash))

    direction = rules_of("Abstract\n\nSymptom scores increased by 20% after treatment (p=0.03).\n\n"
                         "Results\n\nSymptom scores decreased by 20% after treatment (p=0.03).\n")
    check("abstract/result direction conflict is flagged", any("方向相反" in r["finding"] for r in direction))

    no_table = rules_of("Results\n\nAs shown in Table 2, the effect was large.\n")
    check("table cited with no table anywhere is flagged", any("Table 2" in r["finding"] for r in no_table))

    cn_dir = rules_of("摘要\n\n治疗后症状评分升高20%（p=0.03）。\n\n结果\n\n治疗后症状评分下降20%（p=0.03）。\n")
    check("chinese direction conflict is flagged", any("方向相反" in r["finding"] for r in cn_dir))

    cn_over = rules_of("摘要\n\n横断面调查显示久坐导致腰痛。\n\n方法\n\n本研究为横断面调查。\n")
    check("chinese observational causal claim is flagged", any("因果" in r["finding"] or "导致" in r["finding"] for r in cn_over))

    failed = [name for name, ok in CHECKS if not ok]
    print(("PASS %d/%d" % (len(CHECKS) - len(failed), len(CHECKS))) if not failed
          else ("FAIL: " + "; ".join(failed)))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
