#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selfcheck.py - validate a composed review result before submission.

It re-reads the source index (not the result) so a passing check means the quotes
really exist, not that the file is self-consistent.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_core import norm, quote_in_text  # noqa: E402

GENERIC = re.compile(r"(建议补充论证|建议加强|进一步完善|有待提高|需要更多研究|建议深入|可能存在一定问题)")
SEV = ["critical", "major", "minor", "info"]


def check(result_path, index_path):
    res = json.load(open(result_path, encoding="utf-8"))
    blocks = []
    if index_path and os.path.exists(index_path):
        index = json.load(open(index_path, encoding="utf-8"))
        blocks = index["blocks"]
    joined = norm(" ".join(b["text"] for b in blocks))
    problems, warnings = [], []
    if not joined:
        warnings.append("索引不可用（%s），只做结构自检，跳过引句回查" % index_path)

    for key in ("case_id", "status", "main_result", "evidence", "uncertainty", "change_log"):
        if key not in res:
            problems.append("缺少顶层字段: " + key)
    if res.get("status") not in ("success", "partial", "cannot_determine", "refused", "unable"):
        problems.append("status 非法: %r" % res.get("status"))

    mr = res.get("main_result") or {}
    findings = mr.get("findings") or []
    if not findings:
        warnings.append("findings 为空：确认稿件确无问题，或检查覆盖是否完整（status=%s）" % res.get("status"))

    matrix = mr.get("claim_stat_matrix") or []
    if not matrix:
        warnings.append("claim_stat_matrix 为空（主张与统计量的对齐表缺失）")
    else:
        for row in matrix:
            cid = row.get("claim_id") or "?"
            if not row.get("claim"):
                problems.append("%s 主张文本为空" % cid)
            if row.get("support") not in ("supported", "partial", "unsupported", "not_reported"):
                problems.append("%s support 非法: %r" % (cid, row.get("support")))
            if not row.get("stat_ref"):
                problems.append("%s 缺 stat_ref" % cid)
            if row.get("seeded") and row.get("support") == "supported":
                warnings.append("%s 由规则抽取却标 supported，需模型复核设计语境" % cid)
        if len(matrix) < 2:
            warnings.append("对齐表仅 %d 条，主结论可能未全部配对" % len(matrix))

    ids, sev_count = set(), {s: 0 for s in SEV}
    for f in findings:
        fid = f.get("id")
        if not fid or fid in ids:
            problems.append("finding id 缺失或重复: %r" % fid)
        ids.add(fid)
        if f.get("severity") not in SEV:
            problems.append("%s 严重度非法: %r" % (fid, f.get("severity")))
        else:
            sev_count[f["severity"]] += 1
        loc = f.get("location") or {}
        q = norm(loc.get("quote") or "")
        # CJK characters carry more meaning per character, so a shorter quote is still locatable
        if len(q) < (4 if re.search(r"[\u4e00-\u9fff]", q) else 8):
            problems.append("%s 引句过短或缺失" % fid)
        elif joined and not quote_in_text(joined, q):
            problems.append("%s 引句无法在原文回查: %s" % (fid, q[:60]))
        if not loc.get("pid"):
            problems.append("%s 缺少 pid" % fid)
        if not (f.get("finding") or "").strip():
            problems.append("%s finding 为空" % fid)
        if GENERIC.search(f.get("fix") or ""):
            problems.append("%s fix 过于空泛" % fid)
        if len(f.get("fix") or "") < 12:
            warnings.append("%s fix 偏短，可能不可执行" % fid)
        if not f.get("basis"):
            warnings.append("%s 缺少 basis（判断依据）" % fid)

    if len(findings) >= 5 and sum(1 for s in SEV if sev_count[s]) < 2:
        warnings.append("严重度分布单一（>=5 条却只用了一种 severity），确认是否漏判了更重的问题")

    ev = res.get("evidence") or []
    if len(ev) < len(findings):
        problems.append("evidence 条数(%d)少于 findings(%d)" % (len(ev), len(findings)))
    for e in ev:
        q = norm(e.get("quote") or "")
        if q and joined and not quote_in_text(joined, q):
            problems.append("evidence 引句无法回查: %s" % q[:60])

    declared = mr.get("severity_counts") or {}
    for sev in SEV:
        if sev in declared and int(declared.get(sev) or 0) != sev_count[sev]:
            problems.append("severity_counts.%s=%s 与实际 %d 条不符" % (sev, declared.get(sev), sev_count[sev]))
    idset = {f.get("id") for f in findings}
    state = mr.get("state_summary") or {}
    for bucket in ("problems", "to_verify", "suggestions"):
        unknown = [x for x in (state.get(bucket) or []) if x not in idset]
        if unknown:
            problems.append("state_summary.%s 含不存在的 finding: %s" % (bucket, ", ".join(map(str, unknown[:3]))))

    cov = mr.get("coverage") or {}
    for facet in ("design", "variables", "statistics", "samplesize", "reporting"):
        if facet not in cov:
            problems.append("coverage 缺检查面: " + facet)
        elif cov[facet].get("checked") is False and res.get("status") == "success":
            problems.append("status=success 但有未检查面: " + facet)

    unc = mr.get("unchecked") or []
    if unc and res.get("status") == "success":
        problems.append("status=success 但 unchecked 非空")
    if res.get("status") == "partial" and not (res.get("uncertainty") or []):
        problems.append("status=partial 但 uncertainty 为空")

    return {"ok": not problems, "problems": problems, "warnings": warnings,
            "counts": {"findings": len(findings), "evidence": len(ev), "severities": sev_count,
                       "blocks": len(blocks)}}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--index", default="/app/work/index.json")
    args = ap.parse_args(argv)
    rep = check(args.result, args.index)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
