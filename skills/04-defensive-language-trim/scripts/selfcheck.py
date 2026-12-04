# -*- coding: utf-8 -*-
"""Step 5: self-check the delivered result.json.

Usage:
  python3 selfcheck.py --result /app/output/result.json
  python3 selfcheck.py --result examples/example_result.json --case examples/case_mixed.json

Exit 0 = every hard assertion passes. Exit 1 = at least one FAIL.
Warnings never change the exit code unless --strict is given.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import rewrite_guard  # noqa: E402

STATUS = {"success", "partial", "cannot_determine", "refused"}
REQUIRED_CHECKS = ["draft_found", "edits_traceable", "numbers_preserved",
                   "units_preserved", "citations_preserved",
                   "figure_refs_preserved", "negation_modal_preserved",
                   "causal_scope_preserved", "length_in_range",
                   "conservation_all_pass"]


def _dict(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


ZH_A = ("本研究共纳入42例患者，采用单中心非随机对照设计。"
        "值得注意的是，结果可能具有一定的抗炎作用。")
ZH_B = "所有受试者均完成随访，未发生严重不良事件。上述结论尚需更大样本验证。"
EN = ("The pilot study enrolled 42 patients. It should be noted that the results may "
      "suggest a potential anti-inflammatory effect, which could possibly be explained "
      "by reduced cytokine release.")

SELFTEST_CASES = [
    ("plain_string", "success", {"case.json": {"case_id": "S1", "draft": ZH_A + ZH_B}}),
    ("draft_list", "success", {"case.json": {"case_id": "S2", "draft": [ZH_A, ZH_B]}}),
    ("nested_case", "success",
     {"case.json": {"case_id": "S3", "case": {"data": {"draft": ZH_A + ZH_B}}}}),
    ("null_draft", "cannot_determine",
     {"case.json": {"case_id": "S4", "draft": None, "topic": "sepsis"}}),
    ("empty_input", "cannot_determine", {}),
    ("english", "success", {"case.json": {"case_id": "S6", "draft": EN}}),
    ("mixed_lang", "success", {"case.json": {"case_id": "S7", "draft": ZH_A + " " + EN}}),
    ("json_draft_file", "success",
     {"case.json": {"case_id": "S8"},
      "materials/draft.json": {"draft": {"text": ZH_A + ZH_B}}}),
    ("metadata_only", "cannot_determine",
     {"case.json": {"case_id": "S9"},
      "materials/draft.json": {"id": "m1", "lang": "zh"}}),
    ("markdown_bullets", "success",
     {"case.json": {"case_id": "S10"},
      "materials/manuscript.md": "* " + ZH_A + "\n* " + ZH_B + "\n"}),
    ("zero_edits", "success",
     {"case.json": {"case_id": "S11", "draft": ZH_A + ZH_B}}),
    ("pdf_wrap", "success",
     {"case.json": {"case_id": "S12"},
      "materials/draft.md": (
          "The results were inflam-\nmatory, and notably, the effect was "
          "small (n = 42).")}),
    ("bad_edits", "partial",
     {"case.json": {"case_id": "S13", "draft": ZH_A + ZH_B}}),
]


def selftest():
    """Run the three scripts over synthetic input shapes; no fixture files needed."""
    here = os.path.dirname(os.path.abspath(__file__))
    root = tempfile.mkdtemp(prefix="c04selftest-")
    passed = failed = 0
    for name, want, files in SELFTEST_CASES:
        base = os.path.join(root, name)
        inp, work, out = (os.path.join(base, d) for d in ("in", "work", "out"))
        for d in (inp, work, out):
            os.makedirs(d, exist_ok=True)
        for rel, body in files.items():
            path = os.path.join(inp, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if isinstance(body, str):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(body)
            else:
                common.write_json(path, body)
        logs, rc_bad = [], False
        if name == "zero_edits":
            # Explicit empty edit list must mean "already accurate", not
            # "missing edits, run auto-suggest".
            common.write_json(os.path.join(work, "edits.json"),
                              {"edits": [], "kept": []})
        elif name == "pdf_wrap":
            # PDF extraction wraps "inflam-\nmatory"; the hand-written quote is
            # continuous.  apply, guard and result selfcheck must all agree.
            common.write_json(os.path.join(work, "edits.json"), {
                "edits": [{
                    "id": "e01", "kind": "redundant_defensive",
                    "before": "inflammatory, and notably, the effect",
                    "after": "inflammatory; the effect",
                    "reason": "删去 notably 引导语，保留命题与样本量"}]})
        elif name == "bad_edits":
            # Wrong JSON shape must degrade to partial with a reason, never
            # AttributeError inside the guard.
            common.write_json(os.path.join(work, "edits.json"),
                              {"edits": {"not": "a list"}})
        for script, extra in (("defensive_scan.py", ["--input", inp, "--work", work,
                                                    "--out", out]),
                              ("assemble.py", ["--case", os.path.join(inp, "case.json"),
                                               "--work", work, "--out", out])):
            proc = subprocess.run([sys.executable, os.path.join(here, script)] + extra,
                                  capture_output=True, text=True)
            logs.append(proc.stdout + proc.stderr)
            if proc.returncode != 0 or "Traceback" in logs[-1]:
                rc_bad = True
        reason = ""
        got = ""
        if not rc_bad:
            res_path = os.path.join(out, "result.json")
            if not os.path.isfile(res_path):
                rc_bad, reason = True, "no result.json"
            else:
                res = common.read_json(res_path) or {}
                got = res.get("status")
                if got != want:
                    rc_bad, reason = True, "status=%s want=%s" % (got, want)
                elif got == "success":
                    text = (res.get("result") or {}).get("text") or ""
                    if len(text.strip()) < 20:
                        rc_bad, reason = True, "empty revised text"
                    else:
                        check = subprocess.run(
                            [sys.executable, os.path.join(here, "selfcheck.py"),
                             "--result", res_path,
                             "--case", os.path.join(inp, "case.json")],
                            capture_output=True, text=True)
                        if check.returncode != 0 or "Traceback" in check.stdout:
                            rc_bad, reason = True, "selfcheck did not pass"
        if rc_bad:
            failed += 1
            print("FAIL %-16s %s" % (name, reason or "script error"))
            for log in logs:
                if "Traceback" in log:
                    print("     " + log.strip().splitlines()[-1][:160])
        else:
            passed += 1
            print("PASS %-16s status=%s" % (name, got))
    print("SELFTEST pass=%d fail=%d" % (passed, failed))
    return 0 if not failed else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--case", default=None)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--selftest", action="store_true",
                    help="run scan/assemble/selfcheck over synthetic shapes")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()

    rows = []

    def check(name, ok, detail="", warn=False):
        rows.append({"name": name, "ok": bool(ok), "detail": detail, "warn": warn})

    if not os.path.isfile(args.result):
        print("FAIL result_file: %s 不存在" % args.result)
        return 1
    try:
        res = json.load(open(args.result, encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print("FAIL json_parse: %s" % exc)
        return 1
    if not isinstance(res, dict):
        print("FAIL result_is_object: result.json 顶层不是对象")
        return 1
    check("result_is_object", True)
    check("case_id", bool(str(res.get("case_id") or "").strip()),
          "case_id 为空")
    check("status_enum", res.get("status") in STATUS,
          "status=%r 不在四态枚举" % res.get("status"))
    check("status_reason", bool(str(res.get("status_reason") or "").strip()),
          "status_reason 为空")

    result = _dict(res.get("result"))
    text = result.get("text", "") if isinstance(result, dict) else ""
    if not isinstance(text, str):
        text = str(text)
    # cannot_determine / refused are legitimate terminal states: there is no
    # revised text to conserve, so content assertions downgrade to N/A instead
    # of reporting a defect the skill never promised to avoid.
    no_content = res.get("status") in ("cannot_determine", "refused")
    snapshot_obj = _dict(res.get("source_snapshot"))
    snap_len = len(str(snapshot_obj.get("text") or "").strip())
    # A short original legitimately yields a short revision: judge by share of
    # the original, not by an absolute floor meant for full manuscripts.
    floor = max(10, int(snap_len * 0.4)) if snap_len else 80
    check("result_text_nonempty", len(text.strip()) >= floor,
          "result.text 为空或过短 (%d chars, 原稿 %d)"
          % (len(text.strip()), snap_len), warn=no_content)

    snapshot = snapshot_obj.get("text", "")
    if not isinstance(snapshot, str):
        snapshot = str(snapshot)
    check("source_snapshot_present", bool(snapshot.strip()),
          "缺 source_snapshot.text，无法回查 before 是否为原文", warn=True)

    raw_edits = res.get("edits")
    check("edits_is_list", isinstance(raw_edits, list))
    edits = _list(raw_edits)
    seen_ids = set()
    edit_problems = []
    for ed in edits:
        if not isinstance(ed, dict):
            edit_problems.append("edit 不是对象")
            continue
        eid = ed.get("id")
        if not eid or eid in seen_ids:
            edit_problems.append("id 缺失或重复: %r" % eid)
        seen_ids.add(eid)
        if not (ed.get("after") or "").strip():
            edit_problems.append("%s: after 为空" % eid)
        if not (ed.get("reason") or "").strip():
            edit_problems.append("%s: reason 为空" % eid)
        if ed.get("kind") not in rewrite_guard.ALLOWED_KINDS:
            edit_problems.append("%s: kind 非法 %r" % (eid, ed.get("kind")))
        before = (ed.get("before") or "").strip()
        if not before:
            edit_problems.append("%s: before 为空" % eid)
        elif snapshot:
            if not common.find_fragment(snapshot, before):
                edit_problems.append("%s: before 不是原文子串" % eid)
    check("edits_schema", not edit_problems, "；".join(edit_problems[:6]))
    missing_after = [ed.get("id") for ed in edits
                     if isinstance(ed, dict) and (ed.get("after") or "").strip()
                     and not common.find_fragment(text, ed["after"])]
    check("edits_applied", not missing_after,
          "after 未出现在最终文本: %s" % missing_after[:6])

    raw_kept = res.get("kept")
    kept = _list(raw_kept)
    kept_problems = []
    if not isinstance(raw_kept, list):
        kept_problems.append("kept 不是列表")
    for k in kept:
        if not isinstance(k, dict):
            kept_problems.append("kept 记录不是对象")
            continue
        if k.get("criterion") not in rewrite_guard.KEPT_CRITERIA:
            kept_problems.append("%s: criterion=%r" % (k.get("location"),
                                                       k.get("criterion")))
        if not (k.get("basis") or "").strip():
            kept_problems.append("%s: basis 为空" % k.get("location"))
    check("kept_schema", not kept_problems, "；".join(kept_problems[:6]))

    cons = _dict(res.get("conservation"))
    sub = ["numbers", "units", "citations", "figure_table_refs",
           "negation_modal", "causal_scope", "edits_traceable", "length"]
    missing_sub = [k for k in sub if k not in cons]
    check("conservation_present", not missing_sub, "缺 %s" % missing_sub,
          warn=no_content)
    check("conservation_all_pass", cons.get("all_pass") is True,
          "守恒校验未全通过: %s" % [i.get("code") for i in _list(cons.get("issues"))][:6],
          warn=no_content)
    for k in sub:
        if k in cons:
            section = _dict(cons.get(k))
            check("conservation_%s" % k, section.get("ok") is True,
                  "%s 未通过" % k, warn=no_content)

    length = _dict(cons.get("length"))
    ratio = length.get("ratio", 0)
    lo = length.get("min_ratio", 0.75)
    check("length_ratio", lo <= ratio <= 1.05,
          "改动比例 %.3f 超出 %.2f–1.05" % (ratio, lo), warn=no_content)

    checks = _dict(res.get("checks"))
    check("checks_object", isinstance(res.get("checks"), dict), "checks 不是对象")
    missing_checks = [c for c in REQUIRED_CHECKS if not checks.get(c)]
    check("checks_all_true", not missing_checks, "未通过/缺失: %s" % missing_checks,
          warn=no_content)

    coverage = _dict(res.get("contract_coverage"))
    check("contract_coverage", not coverage.get("missing"),
          "未覆盖字段: %s" % coverage.get("missing"))

    if res.get("status") == "success":
        check("success_consistent", cons.get("all_pass") is True
              and not edit_problems and not kept_problems,
              "status=success 但存在未通过项")
    if res.get("status") in ("partial", "cannot_determine", "refused"):
        check("non_success_reason", bool(res.get("status_reason")), "非成功态缺原因")

    if args.case and os.path.isfile(args.case):
        case = _dict(common.read_json(args.case, {}))
        fields = []
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import assemble
            fields = assemble.contract_fields(case)
        except Exception:  # noqa: BLE001
            fields = []
        check("case_id_matches",
              str(res.get("case_id")) in (str(case.get("case_id")),
                                          str(case.get("id"))),
              "与 case 不一致")
        if fields:
            out = res.get("output_contract") or {}
            check("contract_keys", all(f in out for f in fields),
                  "缺 %s" % [f for f in fields if f not in out])

    fails = [r for r in rows if not r["ok"] and not r["warn"]]
    warns = [r for r in rows if not r["ok"] and r["warn"]]
    for r in rows:
        tag = "PASS" if r["ok"] else ("WARN" if r["warn"] else "FAIL")
        print("%s %-28s %s" % (tag, r["name"], "" if r["ok"] else r["detail"]))
    print("SUMMARY pass=%d fail=%d warn=%d"
          % (len([r for r in rows if r["ok"]]), len(fails), len(warns)))
    if args.strict and warns:
        return 1
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
