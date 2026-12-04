# -*- coding: utf-8 -*-
"""Self-check for a result.json produced by run.py.

Two layers:
1. schema / status / evidence contract (works without the input files);
2. source fidelity (when the case directory is available): every issue quote
   must be an exact substring of the manuscript or a reference entry, and the
   declared counts must match a fresh parse.

Exit 0 only when there are no errors.  Warnings are allowed but printed.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import citecheck
import common
import ingest
import refparse

TOP = ("status", "case_id", "summary", "issues", "evidence", "uncertainty", "change_log")
STATUS = {"success", "partial", "cannot_determine", "refused"}
SEV = {"critical", "major", "minor", "info"}


def _is_example_path(path):
    parts = os.path.abspath(path).replace("\\", "/").split("/")
    return "examples" in parts


def _iter_strings(obj, prefix=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _iter_strings(v, prefix + "/" + str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _iter_strings(v, prefix + "/%d" % i)
    elif isinstance(obj, str):
        yield prefix, obj


def _find_input_dir(result_path, explicit=""):
    if explicit:
        return explicit
    parent = os.path.dirname(os.path.abspath(result_path))
    for cand in (os.path.join(parent, "example_case"), parent,
                 os.path.join(parent, "..", "example_case")):
        if os.path.isfile(os.path.join(cand, "case.json")):
            return cand
    if os.path.isdir("/input"):
        return "/input"
    return ""


def _load_source(input_dir):
    case = ingest.load_case(input_dir)
    paras = citecheck.split_paragraphs(case.manuscript_text)
    style = case.style_hint
    if not style:
        style = citecheck.detect_style(case, paras, [])[0]
    entries, meta = refparse.parse_references(
        case.bib_text, records=case.bib_records, fmt=case.bib_format, style=style
    )
    return case, paras, entries, meta


def validate(result, input_dir="", allow_example=False, result_path=""):
    errors = []
    warnings = []
    stats = {}

    if not isinstance(result, dict):
        return {"ok": False, "errors": ["result.json 不是对象"], "warnings": [], "stats": {}}

    for key in TOP:
        if key not in result:
            errors.append("缺少顶层字段: %s" % key)
    if result.get("status") not in STATUS:
        errors.append("status 不在四态之内: %r" % result.get("status"))
    if not isinstance(result.get("case_id"), str) or not result.get("case_id"):
        errors.append("case_id 必须是非空字符串")
    if not isinstance(result.get("summary"), str) or not result["summary"].strip():
        errors.append("summary 必须是非空字符串")
    if not isinstance(result.get("issues"), list):
        errors.append("issues 必须是数组")
        result["issues"] = []
    if not isinstance(result.get("evidence"), list) or not result.get("evidence"):
        errors.append("evidence 必须是非空数组")
    if not isinstance(result.get("uncertainty"), list):
        errors.append("uncertainty 必须是数组")
    if not isinstance(result.get("change_log"), list) or not result.get("change_log"):
        errors.append("change_log 必须是非空数组")

    if result.get("status") in ("partial", "cannot_determine", "refused") and not result.get("uncertainty"):
        errors.append("status=%s 时 uncertainty 不能为空" % result.get("status"))

    is_example = bool(result.get("EXAMPLE")) or _is_example_path(result_path)
    if is_example and result.get("EXAMPLE") is not True:
        errors.append("示例结果必须带 EXAMPLE=true")
    if not is_example and result.get("EXAMPLE") is True:
        errors.append("正式产出不得带 EXAMPLE=true")

    # Issues.
    ids = set()
    for i, it in enumerate(result.get("issues", [])):
        if not isinstance(it, dict):
            errors.append("issues[%d] 不是对象" % i)
            continue
        for key in ("id", "type", "severity", "location", "problem", "fix", "basis"):
            if key not in it or it[key] in (None, ""):
                errors.append("issues[%d] 缺少 %s" % (i, key))
        if it.get("id") in ids:
            errors.append("issue id 重复: %s" % it.get("id"))
        ids.add(it.get("id"))
        if it.get("severity") not in SEV:
            errors.append("issues[%d] severity 非法: %r" % (i, it.get("severity")))
        loc = it.get("location")
        if not isinstance(loc, dict):
            errors.append("issues[%d].location 不是对象" % i)
            continue
        for key in ("paragraph", "ref_no", "quote"):
            if key not in loc:
                errors.append("issues[%d].location 缺 %s" % (i, key))
        if loc.get("paragraph") is None and loc.get("ref_no") is None:
            errors.append("issues[%d] 位置既无 paragraph 也无 ref_no" % i)
        if not isinstance(loc.get("quote"), str) or not loc.get("quote", "").strip():
            errors.append("issues[%d] quote 为空" % i)
        for key in ("problem", "fix", "basis"):
            if not isinstance(it.get(key), str) or not it[key].strip():
                errors.append("issues[%d].%s 为空" % (i, key))

    # Summary counts.
    sd = result.get("summary_detail", {})
    counts = (sd.get("counts", {}) or {}).get("issues", {}) if isinstance(sd, dict) else {}
    actual = {"critical": 0, "major": 0, "minor": 0, "info": 0}
    for it in result.get("issues", []):
        if it.get("severity") in actual:
            actual[it["severity"]] += 1
    for k, v in actual.items():
        if counts and counts.get(k) != v:
            errors.append("summary_detail.counts.issues.%s=%r，实际 %d" % (k, counts.get(k), v))
    if counts and counts.get("total") != len(result.get("issues", [])):
        errors.append("summary_detail.counts.issues.total=%r，实际 %d" % (
            counts.get("total"), len(result.get("issues", []))))
    stats["issues"] = len(result.get("issues", []))

    # Evidence.
    for i, ev in enumerate(result.get("evidence", [])):
        if not isinstance(ev, dict):
            errors.append("evidence[%d] 不是对象" % i)
            continue
        if "quote" not in ev or "location" not in ev:
            errors.append("evidence[%d] 缺 quote/location" % i)
        if ev.get("issue_id") and ev.get("issue_id") not in ids:
            errors.append("evidence[%d] 指向不存在的 issue %r" % (i, ev.get("issue_id")))

    # No machine-local absolute paths in the package.
    for path, text in _iter_strings(result):
        if re.search(r"[A-Za-z]:\\\\Users\\\\", text) or ("/home/" + "user/") in text:
            errors.append("结果中出现本机绝对路径 %s: %s" % (path, text[:80]))

    # Contract fields.
    contract = result.get("output_contract", {})
    required = contract.get("required_fields") if isinstance(contract, dict) else []
    for key in required or []:
        if key not in result:
            errors.append("output_contract 必填字段未产出: %s" % key)

    # Artifact existence.
    base = os.path.dirname(os.path.abspath(result_path)) if result_path else ""
    for art in result.get("artifacts", []):
        p = art.get("path", "")
        if p and base and not os.path.isfile(os.path.join(base, p)):
            errors.append("artifacts 指向的文件不存在: %s" % p)

    # Source fidelity and counts.
    input_dir = _find_input_dir(result_path, input_dir)
    if input_dir and os.path.isdir(input_dir):
        case, paras, entries, meta = _load_source(input_dir)
        stats["source_paragraphs"] = len(paras)
        stats["source_references"] = len(entries)
        if case.case_id not in ("unknown", "") and result.get("case_id") != case.case_id:
            errors.append("case_id 不一致：result=%r case=%r" % (result.get("case_id"), case.case_id))
        hay = common.norm_ws(case.manuscript_text)
        entry_hay = common.norm_ws("\n".join(e.get("raw", "") for e in entries))
        for it in result.get("issues", []):
            q = common.norm_ws(it.get("location", {}).get("quote", ""))
            if not q:
                continue
            if q not in hay and q not in entry_hay:
                errors.append("issue %s 的 quote 无法在原文逐字找到: %s" % (
                    it.get("id"), q[:60]))
        declared = (sd.get("counts", {}) or {}) if isinstance(sd, dict) else {}
        if declared.get("references") not in (None, len(entries)):
            errors.append("references 计数不一致：声明 %r，实际 %d" % (
                declared.get("references"), len(entries)))
        style = (sd.get("style", {}) or {}).get("detected", "numeric")
        cites, _ = citecheck.extract_citations(paras, style)
        if declared.get("citation_instances") not in (None, len(cites)):
            errors.append("citation_instances 计数不一致：声明 %r，实际 %d" % (
                declared.get("citation_instances"), len(cites)))
        if declared.get("paragraphs") not in (None, len(paras)):
            errors.append("paragraphs 计数不一致：声明 %r，实际 %d" % (
                declared.get("paragraphs"), len(paras)))
    else:
        warnings.append("未找到 case 输入目录，跳过原文逐字校验")

    stats["errors"] = len(errors)
    stats["warnings"] = len(warnings)
    return {"ok": not errors, "errors": errors, "warnings": warnings, "stats": stats}


def main(argv=None):
    ap = argparse.ArgumentParser(description="result.json 自检")
    ap.add_argument("--result", help="待检查的 result.json")
    ap.add_argument("--input", default="", help="case 输入目录（可选）")
    ap.add_argument("--all", action="store_true", help="检查 examples/example_result*.json")
    ap.add_argument("--allow-example", action="store_true", help="允许 EXAMPLE=true（仅示例）")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON 报告")
    args = ap.parse_args(argv)

    paths = []
    if args.result:
        paths = [args.result]
    elif args.all:
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        paths = sorted(glob.glob(os.path.join(here, "examples", "example_result*.json")))
    if not paths:
        print("no result file; pass --result or --all")
        return 2

    all_ok = True
    reports = []
    for path in paths:
        try:
            result = common.load_json(path)
        except Exception as exc:
            print("%s: cannot load: %s" % (path, exc))
            all_ok = False
            continue
        rep = validate(result, input_dir=args.input, allow_example=args.allow_example,
                       result_path=path)
        rep["file"] = os.path.basename(path)
        reports.append(rep)
        all_ok = all_ok and rep["ok"]
        print("%s: ok=%s issues=%d errors=%d warnings=%d" % (
            os.path.basename(path), rep["ok"], rep["stats"].get("issues", 0),
            len(rep["errors"]), len(rep["warnings"])))
        for e in rep["errors"][:20]:
            print("  ERROR %s" % e)
        for w in rep["warnings"][:5]:
            print("  warn  %s" % w)
    if args.json:
        print(json.dumps(reports, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
