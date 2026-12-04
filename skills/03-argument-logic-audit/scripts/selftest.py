#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py - offline invariant checks for the logic auditor (no network; temp files only).

Run: python3 scripts/selftest.py
Exit 0 only when every check passes; prints "PASS n/n".
"""
import os
import sys
import json
import tempfile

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
        check("docx fixture yields the abstract/result number clash",
              any("数值不一致" in r["finding"] for r in check_logic.run(idx)))

    double = os.path.join(root, "examples", "example_case_missing_methods.json")
    check("double-defect fixture exists", os.path.exists(double))
    if os.path.exists(double):
        case, docs = audit_core.discover_documents(double, tempfile.mkdtemp(prefix="double-"))
        blocks = audit_core.segment(docs)
        idx = {"blocks": blocks, "items": audit_core.index_blocks(blocks), "sections": [], "stats": {}}
        findings = check_logic.run(idx)
        check("double-defect case without Methods still flags the overclaim",
              any("强断言" in r["finding"] for r in findings))
        check("double-defect case still flags the missing Table 2",
              any("Table 2" in r["finding"] and ("不存在" in r["finding"] or "没有检出" in r["finding"])
                  for r in findings))

    clean = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "examples", "example_case_format_clean.json")
    if os.path.exists(clean):
        case, docs = audit_core.discover_documents(clean, tempfile.mkdtemp(prefix="clean-"))
        blocks = audit_core.segment(docs)
        idx = {"blocks": blocks, "items": audit_core.index_blocks(blocks), "sections": [], "stats": {}}
        check("format-perfect overclaim is still flagged",
              any("超出设计" in f["finding"] or "causes" in f["finding"] for f in check_logic.run(idx)))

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
    diff_metric = rules_of("Abstract\n\nAnxiety scores increased after treatment.\n\n"
                           "Results\n\nDepression scores decreased after treatment.\n")
    check("different metrics are not called a direction conflict",
          not any("方向相反" in r["finding"] for r in diff_metric))

    no_table = rules_of("Results\n\nAs shown in Table 2, the effect was large.\n")
    check("table cited with no table anywhere is flagged", any("Table 2" in r["finding"] for r in no_table))

    or_word = rules_of("Results\n\nPain or disability improved (p=0.03).\n")
    check("the word 'or' is not mistaken for an odds ratio",
          any("效应量" in r["finding"] for r in or_word))

    cn_dir = rules_of("摘要\n\n治疗后症状评分升高20%（p=0.03）。\n\n结果\n\n治疗后症状评分下降20%（p=0.03）。\n")
    check("chinese direction conflict is flagged", any("方向相反" in r["finding"] for r in cn_dir))

    cn_short = rules_of("摘要\n\n疼痛下降57%。\n\n结果\n\n疼痛上升57%。\n")
    check("short chinese direction conflict is flagged", any("方向相反" in r["finding"] for r in cn_short))

    cn_over = rules_of("摘要\n\n横断面调查显示久坐导致腰痛。\n\n方法\n\n本研究为横断面调查。\n")
    check("chinese observational causal claim is flagged", any("因果" in r["finding"] or "导致" in r["finding"] for r in cn_over))

    cited_causal = rules_of("Abstract\n\nSmith et al. found that sedentary time causes low back pain.\n\n"
                            "Methods\n\nThis was a cohort study.\n")
    check("a cited causal claim is not treated as the author's overreach",
          not any("强断言" in r["finding"] for r in cited_causal))

    procedural = rules_of("Discussion\n\nAll patients completed the 4-week follow-up.\n\n"
                          "Methods\n\nThis was a cohort study.\n")
    check("a procedural 'all patients' sentence is not an absolute claim",
          not any("强断言" in r["finding"] for r in procedural))

    rct = rules_of("Methods\n\nThis single-centre randomized controlled trial enrolled 80 adults.\n\n"
                   "Discussion\n\nThe drug reduces mortality.\n")
    check("a single-centre RCT is not treated as an observational design",
          not any("强断言" in r["finding"] for r in rct))

    short_cn = rules_of("摘要\n\n疼痛下降57%。\n\n结果\n\n疼痛下降47%（p=0.03）。\n")
    check("short chinese paragraph survives segmentation",
          any("57%" in r["location"]["quote"] for r in short_cn))
    check("chinese abstract/result percentage clash is flagged",
          any("数值不一致" in r["finding"] for r in short_cn))

    failed = [name for name, ok in CHECKS if not ok]
    print(("PASS %d/%d" % (len(CHECKS) - len(failed), len(CHECKS))) if not failed
          else ("FAIL: " + "; ".join(failed)))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
