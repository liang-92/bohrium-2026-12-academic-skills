#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selfcheck.py (logic track) - validate a composed review result before submission.

Re-reads the source index so a pass means quotes really exist.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_core import norm, quote_in_text  # noqa: E402

GENERIC = re.compile(r"(建议补充论证|建议加强|进一步完善|有待提高|需要更多研究|建议深入)")
SEV = ["critical", "major", "minor", "info"]
CORE = ["facts", "citation", "methods", "statistics", "argument", "norms"]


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
    if not mr.get("claims"):
        warnings.append("claims 为空（主张台账缺失，会削弱逻辑审查的说服力）")
    else:
        ladder = {"descriptive", "associative", "causal", "absolute", "speculative"}
        for c in mr["claims"]:
            cid = c.get("id") or "?"
            if not c.get("claim"):
                problems.append("%s 主张文本为空" % cid)
            if c.get("strength") not in ladder:
                problems.append("%s strength 非法（应为描述/关联/因果/绝对四档）: %r" % (cid, c.get("strength")))
            if c.get("support") not in ("direct", "partial", "none", "indirect"):
                problems.append("%s support 非法: %r" % (cid, c.get("support")))
            if c.get("seeded") and c.get("support") == "direct":
                warnings.append("%s 由规则抽取却标 direct，需模型核实后定稿" % cid)
        if len(mr["claims"]) < 3:
            warnings.append("主张台账仅 %d 条，可能漏掉讨论段的核心断言" % len(mr["claims"]))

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
            problems.append("%s 引句无法回查: %s" % (fid, q[:60]))
        if not loc.get("pid"):
            problems.append("%s 缺少 pid" % fid)
        if not (f.get("finding") or "").strip():
            problems.append("%s finding 为空" % fid)
        if GENERIC.search(f.get("fix") or ""):
            problems.append("%s fix 过于空泛" % fid)
        if len(f.get("fix") or "") < 12:
            warnings.append("%s fix 偏短" % fid)
        if not f.get("basis"):
            warnings.append("%s 缺少 basis" % fid)

    if len(findings) >= 5 and sum(1 for s in SEV if sev_count[s]) < 2:
        warnings.append("严重度分布单一，确认是否漏判了更重的问题")

    ev = res.get("evidence") or []
    if len(ev) < len(findings):
        problems.append("evidence 条数少于 findings")
    for e in ev:
        q = norm(e.get("quote") or "")
        if q and joined and not quote_in_text(joined, q):
            problems.append("evidence 引句无法回查: %s" % q[:60])

    cov = mr.get("coverage") or {}
    for key in CORE:
        if key not in cov:
            problems.append("coverage 缺: " + key)
        elif cov[key].get("checked") is False and res.get("status") == "success":
            problems.append("status=success 但未覆盖: " + key)
    if mr.get("unchecked") and res.get("status") == "success":
        problems.append("status=success 但 unchecked 非空")
    if res.get("status") == "partial" and not (res.get("uncertainty") or []):
        problems.append("status=partial 但 uncertainty 为空")

    return {"ok": not problems, "problems": problems, "warnings": warnings,
            "counts": {"findings": len(findings), "evidence": len(ev),
                       "severities": sev_count, "blocks": len(blocks)}}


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
