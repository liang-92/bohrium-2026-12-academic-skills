#!/usr/bin/env python3
"""Result-level and package-level self check.

Usage:
  python scripts/selfcheck.py --result examples/example_result.json
  python scripts/selfcheck.py --selftest

Exit code 0 only when every check passes.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import audit  # noqa: E402
import common as C  # noqa: E402
import ingest  # noqa: E402
import pack as P  # noqa: E402
import scan as S  # noqa: E402

REQUIRED_TOP = ("status", "case_id", "notes", "evidence", "uncertainty",
                "change_log", "summary", "checks")
REQUIRED_NOTES = ("question", "design", "sample", "methods", "results",
                  "conclusion", "limits", "reuse", "uncertainty", "structure",
                  "conflicts", "tables_figures", "answers")
TEXT_EXT = {".md", ".py", ".json", ".txt", ".csv", ".html", ".yaml", ".yml"}
BINARY_EXT = {".pdf"}
FORBIDDEN = ("C:" + "\\Users\\", "C:" + "/Users" + "/", "/home/" + "user/",
             "/Users" + "/", "/mnt" + "/", "/private" + "/", "/tmp" + "/")
REQUIRED_FILES = ("SKILL.md", "README.md", "NOTES.md", "GITHUB_URL.txt",
                  "scripts/notes.py", "scripts/selfcheck.py",
                  "examples/example_result.json", "examples/example_draft.json",
                  "examples/pdf-case/paper.pdf", "examples/pdf-case/case.json",
                  "examples/pdf-case/anchors.json",
                  "environment/resources.yaml")


class Checker:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def fail(self, message):
        self.errors.append(message)

    def warn(self, message):
        self.warnings.append(message)

    def check(self, condition, message):
        if not condition:
            self.fail(message)
        return condition

    def report(self, title):
        print("== %s ==" % title)
        print("errors: %d | warnings: %d" % (len(self.errors), len(self.warnings)))
        for item in self.errors:
            print("  FAIL %s" % item)
        for item in self.warnings:
            print("  WARN %s" % item)
        return 0 if not self.errors else 1


def _anchor_set(result):
    seen = set()
    for item in result.get("evidence") or []:
        loc = item.get("location") or {}
        if loc.get("paragraph") and item.get("quote"):
            seen.add((loc["paragraph"], C.norm_key(item["quote"])))
    return seen


def _walk_anchor_quotes(notes):
    for path, claim, location, kind, obj in C.iter_anchor_fields(notes):
        yield path, claim, location or {}, kind


def check_result(result, path, checker):
    checker.check(isinstance(result, dict), "result 必须是 JSON 对象")
    if not isinstance(result, dict):
        return
    for key in REQUIRED_TOP:
        checker.check(key in result, "缺少顶层字段 %s" % key)
    checker.check(result.get("status") in ("success", "partial", "cannot_determine", "refused"),
                  "status 必须四态之一")
    checker.check(bool(result.get("case_id")), "case_id 为空")
    checker.check(bool((result.get("summary") or "").strip()), "summary 为空")
    status = result.get("status")
    if status == "refused":
        checker.check(bool(result.get("uncertainty")), "refused 需要在 uncertainty 说明原因")
        return
    strict = status == "success"

    notes = result.get("notes") or {}
    checker.check(isinstance(notes, dict), "notes 必须是对象")
    for key in REQUIRED_NOTES:
        checker.check(key in notes, "notes 缺少字段 %s" % key)
    for key in ("question", "design", "sample", "conclusion"):
        value = notes.get(key) or {}
        ok = bool(value.get("n") or value.get("population")) if key == "sample" else \
            bool(value.get("text") or value.get("type"))
        if strict:
            checker.check(ok, "核心字段 %s 为空" % key)
        elif not ok:
            checker.warn("核心字段 %s 为空（非 success，需在 uncertainty 说明）" % key)
    if strict:
        checker.check(bool((notes.get("methods") or {}).get("summary")), "methods.summary 为空")

    results = [r for r in notes.get("results") or [] if isinstance(r, dict)]
    if strict:
        checker.check(len(results) >= 3, "结果少于 3 条（%d）" % len(results))
    elif not results:
        checker.warn("没有结果条目（非 success）")
    for i, item in enumerate(results):
        for key in ("id", "claim", "value", "location"):
            if strict:
                checker.check(item.get(key) not in (None, ""), "results[%d] 缺少 %s" % (i, key))
            elif item.get(key) in (None, ""):
                checker.warn("results[%d] 缺少 %s（非 success）" % (i, key))
        numeric = C.is_numeric(item.get("value")) or bool(C.number_tokens(str(item.get("value") or "")))
        if numeric:
            for key in ("unit", "direction"):
                if strict:
                    checker.check(item.get(key) not in (None, ""), "results[%d] 数值结果缺少 %s" % (i, key))
                elif item.get(key) in (None, ""):
                    checker.warn("results[%d] 数值结果缺少 %s（非 success）" % (i, key))
        checker.check(item.get("direction") in C.DIRECTIONS,
                      "results[%d].direction 非枚举值" % i)
        if strict:
            checker.check(len((item.get("location") or {}).get("quote") or "") >= 8,
                          "results[%d] 引句过短" % i)

    limits = [l for l in notes.get("limits") or [] if isinstance(l, dict)]
    origins = [C.norm_key(l.get("origin")) for l in limits]
    if strict:
        checker.check("author_stated" in origins, "没有作者自述局限")
        checker.check("reviewer_identified" in origins, "没有复核者识别局限，作者/复核者未分离")
    else:
        if "author_stated" not in origins:
            checker.warn("没有作者自述局限（非 success）")
        if "reviewer_identified" not in origins:
            checker.warn("没有复核者识别局限（非 success）")
    for i, item in enumerate(limits):
        checker.check(item.get("origin") in C.ORIGINS, "limits[%d].origin 非枚举值" % i)
        checker.check(bool(item.get("text")), "limits[%d] 文本为空" % i)
        if C.norm_key(item.get("origin")) == "reviewer_identified":
            checker.check(bool(item.get("basis")), "limits[%d] 复核者局限缺 basis" % i)
            checker.check(bool((item.get("location") or {}).get("quote")) or bool(item.get("absence_check")),
                          "limits[%d] 缺 quote 或 absence_check" % i)

    conflicts = [c for c in notes.get("conflicts") or [] if isinstance(c, dict)]
    for i, item in enumerate(conflicts):
        checker.check(item.get("status") in C.CONFLICT_STATES, "conflicts[%d].status 非枚举值" % i)
        for side in ("abstract", "body"):
            loc = (item.get(side) or {}).get("location") or {}
            checker.check(bool(loc.get("quote")), "conflicts[%d].%s 缺引句" % (i, side))

    for i, item in enumerate(notes.get("tables_figures") or []):
        if not isinstance(item, dict):
            continue
        checker.check(item.get("readable") in C.READABILITY,
                      "tables_figures[%d].readable 非枚举值" % i)
        if item.get("readable") == "unable_to_read":
            checker.check(bool(item.get("reason")), "tables_figures[%d] unable_to_read 缺原因" % i)

    answers = notes.get("answers") or []
    questions = result.get("questions") or []
    if questions:
        qids = {str(q.get("qid") or q.get("id") or "") for q in questions}
        got = {str(a.get("qid") or "") for a in answers if isinstance(a, dict)}
        if strict:
            checker.check(qids <= got, "有 %d 个问题未回答" % len(qids - got))
        elif qids - got:
            checker.warn("有 %d 个问题未回答（非 success）" % len(qids - got))
    for i, item in enumerate(answers):
        if not isinstance(item, dict):
            continue
        checker.check(item.get("status", "answered") in ("answered", "not_reported", "cannot_determine"),
                      "answers[%d].status 非枚举值" % i)
        if item.get("status", "answered") == "answered":
            if strict:
                checker.check(bool((item.get("location") or {}).get("quote")),
                              "answers[%d] 没有原文引句" % i)
            elif not (item.get("location") or {}).get("quote"):
                checker.warn("answers[%d] 没有原文引句（非 success）" % i)

    evidence = result.get("evidence") or []
    if strict:
        checker.check(len(evidence) > 0, "evidence 为空")
    elif not evidence:
        checker.warn("evidence 为空（非 success）")
    anchor_set = _anchor_set(result)
    for i, item in enumerate(evidence):
        loc = item.get("location") or {}
        checker.check(bool(item.get("quote")), "evidence[%d] 缺 quote" % i)
        checker.check(bool(loc.get("paragraph")), "evidence[%d] 缺 paragraph" % i)
        checker.check(bool(item.get("claim")), "evidence[%d] 缺 claim" % i)
        ledger = item.get("numbers") or {}
        checker.check(not ledger.get("missing"),
                      "evidence[%d] 有数字不在引句中：%s" % (i, ledger.get("missing")))
    missing = []
    for field_path, claim, location, kind in _walk_anchor_quotes(notes):
        if kind == "limit" and not location.get("quote"):
            continue
        quote = location.get("quote") or ""
        pid = location.get("paragraph")
        if quote and pid and (pid, C.norm_key(quote)) not in anchor_set:
            missing.append(field_path)
    if strict:
        checker.check(not missing, "有 %d 个锚点未进入 evidence：%s" % (len(missing), ", ".join(missing[:8])))
    elif missing:
        checker.warn("有 %d 个锚点未进入 evidence（非 success）" % len(missing))

    checks = result.get("checks") or {}
    if result.get("status") == "success":
        checker.check(all(checks.get(k) for k in ("schema_complete", "anchors_verbatim",
                                                  "numbers_traced", "units_and_directions",
                                                  "limits_separated", "sections_covered",
                                                  "answers_complete")),
                      "status=success 但 checks 未全部为 true")
        checker.check(not (result.get("validation") or {}).get("errors"),
                      "status=success 但 validation.errors 非空")
        cov = result.get("coverage") or {}
        checker.check((cov.get("sections") or {}).get("ratio", 0) >= 0.8,
                      "status=success 但章节覆盖率 <80%")
        checker.check((cov.get("evidence") or {}).get("verified", 0) ==
                      (cov.get("evidence") or {}).get("claims", -1),
                      "coverage.evidence verified != claims")

    text = json.dumps(result, ensure_ascii=False)
    for token in ("C:" + "\\Users\\", "C:" + "/Users" + "/"):
        checker.check(token not in text, "result 含有本机绝对路径 %s" % token)

    is_example = "examples" in [p.lower() for p in os.path.abspath(path).replace("\\", "/").split("/")]
    if is_example:
        checker.check(result.get("EXAMPLE") is True, "示例结果必须带 EXAMPLE=true")
    else:
        checker.check("EXAMPLE" not in result or result.get("EXAMPLE") is False,
                      "正式结果不得带 EXAMPLE")


def check_package(checker):
    checker.check(os.path.isdir(ROOT), "包目录不存在")
    for rel in REQUIRED_FILES:
        checker.check(os.path.isfile(os.path.join(ROOT, rel)), "缺少必需文件 %s" % rel)
    count = 0
    total = 0
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git", "work", "output")]
        for name in files:
            path = os.path.join(base, name)
            rel = os.path.relpath(path, ROOT).replace("\\", "/")
            if os.path.islink(path):
                checker.fail("存在符号链接 %s" % rel)
                continue
            ext = os.path.splitext(name)[1].lower()
            checker.check(ext in TEXT_EXT or ext in BINARY_EXT,
                          "非文本/非 PDF 文件 %s" % rel)
            size = os.path.getsize(path)
            count += 1
            total += size
            checker.check(size <= 500 * 1024, "%s 超过 500KB" % rel)
            if ext in TEXT_EXT:
                try:
                    text = open(path, encoding="utf-8").read()
                except UnicodeDecodeError:
                    checker.fail("%s 不是 UTF-8 文本" % rel)
                    continue
                for token in FORBIDDEN:
                    checker.check(token not in text, "%s 含有本机绝对路径 %s" % (rel, token))
                checker.check("file:" + "//" not in text, "%s 含有 file 协议路径" % rel)
            if rel.endswith(".py") and os.path.basename(base) == "scripts":
                pass
    checker.check(count <= 50, "文件数 %d > 50" % count)
    checker.check(total <= 2 * 1024 * 1024, "整包 %.2fMB > 2MB" % (total / 1024 / 1024))

    github = os.path.join(ROOT, "GITHUB_URL.txt")
    if os.path.isfile(github):
        lines = [line.strip() for line in open(github, encoding="utf-8").read().splitlines() if line.strip()]
        pending = lines in (["REPO_URL_PENDING"], ["REPO_URL_PENDING", "SKILL.md"])
        public = (lines and re.match(r"^https://github\.com/[^\s]+$", lines[0]) is not None
                  and (len(lines) == 1 or (len(lines) == 2 and lines[1] == "SKILL.md")))
        checker.check(pending or public,
                      "GITHUB_URL.txt 必须是 REPO_URL_PENDING 或公开 GitHub URL（单行；兼容 URL + SKILL.md 两行）")

    skill = os.path.join(ROOT, "SKILL.md")
    if os.path.isfile(skill):
        text = open(skill, encoding="utf-8").read()
        checker.check(text.startswith("---"), "SKILL.md 缺 YAML frontmatter")
        head = text.split("---", 2)[1] if text.count("---") >= 2 else ""
        checker.check("name:" in head, "SKILL.md frontmatter 缺 name")
        checker.check("description:" in head, "SKILL.md frontmatter 缺 description")
        checker.check("allowed-tools" not in head, "SKILL.md 不应包含 allowed-tools")

    resources = os.path.join(ROOT, "environment", "resources.yaml")
    if os.path.isfile(resources):
        text = open(resources, encoding="utf-8").read()
        checker.check("entrypoint: scripts/notes.py" in text,
                      "resources.yaml 的 entrypoint 不是 scripts/notes.py")
        checker.check("network: false" in text,
                      "resources.yaml 未声明 network: false")
        checker.check("/app/output" in text,
                      "resources.yaml 未声明 /app/output")

    pdf_case = os.path.join(ROOT, "examples", "pdf-case", "paper.pdf")
    pdf_json = os.path.join(ROOT, "examples", "pdf-case", "case.json")
    if os.path.isfile(pdf_case) and os.path.isfile(pdf_json):
        try:
            pdf_index, _ = ingest.build_index(pdf_json, os.path.dirname(pdf_json))
        except Exception as exc:
            checker.warn("PDF 样例未验证（可选 PDF 依赖不可用）：%s" % exc)
        else:
            pages_read = (pdf_index.get("stats") or {}).get("pages") or 0
            if not pages_read:
                checker.warn("PDF 样例未验证（当前环境没有可用的 PDF 解析器）")
            else:
                checker.check(pdf_index.get("page_mode") == "pdf_pages",
                              "PDF 样例未进入 pdf_pages 模式")
                checker.check(pages_read == 2, "PDF 样例页数不是 2")
                paragraphs = pdf_index.get("paragraphs") or []
                checker.check(any(p.get("page") == 1 and "31.0 min/day" in (p.get("text") or "")
                                  for p in paragraphs),
                              "PDF 摘要 31.0 不在第 1 页")
                checker.check(any(p.get("page") == 2 and "-28.4 min/day" in (p.get("text") or "")
                                  for p in paragraphs),
                              "PDF 正文 -28.4 不在第 2 页")
                pdf_scan = S.build_scan(pdf_index)
                checker.check(len(pdf_scan.get("conflicts") or []) == 1,
                              "PDF 样例应得到 1 条 conflicts 候选")
                anchors_path = os.path.join(ROOT, "examples", "pdf-case", "anchors.json")
                if os.path.isfile(anchors_path):
                    try:
                        anchors = C.load_json(anchors_path)
                    except Exception as exc:
                        checker.fail("PDF 锚点文件不是合法 JSON：%s" % exc)
                    else:
                        for item in anchors.get("anchors") or []:
                            quote = item.get("quote") or ""
                            page = item.get("page")
                            sid = item.get("sid") or item.get("section")
                            found = [p for p in paragraphs
                                     if p.get("page") == page
                                     and quote
                                     and quote in (p.get("text") or "")]
                            checker.check(bool(found), "PDF 锚点引句不在第 %s 页：%s" % (
                                page, quote[:45]))
                            checker.check(any(p.get("sid") == sid for p in found),
                                          "PDF 锚点章节不是 %s：%s" % (sid, quote[:45]))
                        checker.check(
                            (anchors.get("conflict") or {}).get("expected_candidates")
                            == len(pdf_scan.get("conflicts") or []),
                            "PDF anchors.json 的 expected_candidates 与 scan 不一致")


def check_selftest(checker):
    case_path = os.path.join(ROOT, "examples", "example-case", "case.json")
    draft_path = os.path.join(ROOT, "examples", "example_draft.json")
    if not (os.path.isfile(case_path) and os.path.isfile(draft_path)):
        checker.fail("selftest 需要 examples/example-case/case.json 与 examples/example_draft.json")
        return
    index, case = ingest.build_index(case_path, os.path.dirname(case_path))
    draft = C.load_json(draft_path)
    report = audit.validate_draft(copy.deepcopy(draft), index, case)
    checker.check(not report["errors"], "基线 draft 存在错误：%s" % [e["code"] for e in report["errors"]])

    scan = S.build_scan(index)
    conflicts = scan.get("conflicts") or []
    checker.check(len(conflicts) == 1,
                  "示例应只有 1 条冲突候选，实际 %d 条" % len(conflicts))
    checker.check(scan.get("abstract_conflicts") == conflicts,
                  "scan 输出的 conflicts 与 abstract_conflicts 不一致")
    checker.check(any(c["abstract"]["pid"] == "P0008" and c["body"]["pid"] == "P0025"
                      and "31.0" in c["abstract"]["numbers"]
                      and "-28.4" in c["body"]["numbers"] for c in conflicts),
                  "冲突候选未识别摘要 31.0 与正文 Results 段 -28.4 的差异")

    no_question_index = copy.deepcopy(index)
    no_question_index["questions"] = []
    no_question_report = audit.validate_draft(copy.deepcopy(draft), no_question_index, case)
    no_question_status, _ = audit.decide_status(draft["notes"], no_question_index, no_question_report)
    checker.check(no_question_status == "partial",
                  "case 无 questions 时状态应为 partial，实际为 %s" % no_question_status)
    forced_status, _ = audit.decide_status(draft["notes"], no_question_index,
                                           no_question_report, explicit="success")
    checker.check(forced_status == "partial",
                  "case 无 questions 时显式 success 也应降级，实际为 %s" % forced_status)
    with tempfile.TemporaryDirectory() as tmp:
        packed, _ = P.build_result(copy.deepcopy(draft), no_question_index, case,
                                   os.path.join(tmp, "result.json"),
                                   status="auto", write_preview=False)
        checker.check(bool(packed) and packed.get("status") == "partial",
                      "pack 在 case 无 questions 时应产出 partial")
        checker.check(bool(packed) and any(
            item.get("field") == "questions" for item in packed.get("uncertainty") or []
            if isinstance(item, dict)), "pack 未在 uncertainty 记录 questions 缺口")

    cases = []
    bad = copy.deepcopy(draft)
    bad["notes"]["results"][0]["location"]["quote"] = "this sentence is not in the paper at all"
    cases.append(("改坏引句", bad, "E-ANCHOR-QUOTE"))
    bad = copy.deepcopy(draft)
    bad["notes"]["results"][0]["claim"] += " 99.9"
    cases.append(("结论多写数字", bad, "E-NUMBER-NOT-IN-QUOTE"))
    bad = copy.deepcopy(draft)
    bad["notes"]["limits"][0]["origin"] = "author"
    cases.append(("局限来源非法", bad, "E-LIMIT-ORIGIN"))
    bad = copy.deepcopy(draft)
    bad["notes"]["structure"] = [s for s in bad["notes"]["structure"] if s["section"] != "S16"]
    bad["notes"]["unread_sections"] = []
    cases.append(("遗漏章节", bad, "E-SECTION-UNCOVERED"))
    bad = copy.deepcopy(draft)
    bad["notes"]["conclusion"]["location"]["page"] = 3
    cases.append(("编造页码", bad, "E-ANCHOR-PAGE"))
    bad = copy.deepcopy(draft)
    bad["notes"]["results"][0]["unit"] = ""
    cases.append(("数值结果缺单位", bad, "E-UNIT-MISSING"))
    bad = copy.deepcopy(draft)
    bad["notes"]["results"][0]["direction"] = ""
    cases.append(("数值结果缺方向", bad, "E-DIRECTION-MISSING"))
    bad = copy.deepcopy(draft)
    bad["notes"]["results"][0]["value"] = -28.0
    cases.append(("value 与引句不一致", bad, "E-VALUE-MISMATCH"))
    bad = copy.deepcopy(draft)
    bad["notes"]["results"][0]["direction"] = "no_change"
    cases.append(("direction 与负 CI 不一致", bad, "E-DIRECTION-MISMATCH"))
    bad = copy.deepcopy(draft)
    bad["notes"]["results"][1]["direction"] = "decrease"
    cases.append(("direction 与正 CI 不一致", bad, "E-DIRECTION-MISMATCH"))
    bad = copy.deepcopy(draft)
    bad["notes"]["answers"].pop(0)
    cases.append(("问题未回答", bad, "E-ANSWER-MISSING"))
    bad = copy.deepcopy(draft)
    bad["notes"]["limits"][5]["basis"] = ""
    cases.append(("复核者局限缺依据", bad, "E-LIMIT-BASIS"))
    bad = copy.deepcopy(draft)
    bad["notes"]["limits"][5]["absence_check"]["hits"] = 99
    cases.append(("未报告声明命中数不符", bad, "E-ABSENCE-MISMATCH"))
    bad = copy.deepcopy(draft)
    bad["notes"]["limits"][5]["absence_check"]["scope"] = "S99"
    cases.append(("未报告声明范围不存在", bad, "E-ABSENCE-SCOPE"))
    bad = copy.deepcopy(draft)
    bad["notes"]["tables_figures"].append({
        "id": "Table 99", "readable": "unable_to_read",
        "reason": "not present", "impact": "none",
    })
    cases.append(("未知图表未给引用证据", bad, "E-OBJECT-UNKNOWN"))
    bad = copy.deepcopy(draft)
    bad["notes"]["answers"].append(copy.deepcopy(bad["notes"]["answers"][0]))
    cases.append(("答案 qid 重复", bad, "E-DUPLICATE-ID"))

    for label, payload, expected in cases:
        result = audit.validate_draft(payload, index, case)
        codes = {e["code"] for e in result["errors"]}
        checker.check(expected in codes, "selftest「%s」未触发 %s（得到 %s）" % (
            label, expected, ", ".join(sorted(codes)) or "无错误"))

    warning_cases = []
    bad = copy.deepcopy(draft)
    bad["notes"]["answers"][1]["answer"] = "本研究采用随机对照设计。"
    warning_cases.append(("答案答非所问", bad, "W-ANSWER-OFFTOPIC"))
    for label, payload, expected in warning_cases:
        result = audit.validate_draft(payload, index, case)
        codes = {w["code"] for w in result["warnings"]}
        checker.check(expected in codes, "selftest「%s」未触发 %s（得到 %s）" % (
            label, expected, ", ".join(sorted(codes)) or "无警告"))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--result", default="", help="result.json to check")
    parser.add_argument("--selftest", action="store_true", help="run validator edge-case tests")
    args = parser.parse_args(argv)

    checker = Checker()
    if args.selftest:
        check_selftest(checker)
    if args.result:
        if not os.path.isfile(args.result):
            checker.fail("结果文件不存在：%s" % args.result)
        else:
            try:
                result = json.load(open(args.result, encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                checker.fail("结果不是合法 JSON：%s" % exc)
                result = None
            if result is not None:
                check_result(result, args.result, checker)
    if not args.selftest and not args.result:
        checker.fail("请指定 --result 或 --selftest")

    check_package(checker)
    return checker.report("selfcheck")


if __name__ == "__main__":
    raise SystemExit(main())
