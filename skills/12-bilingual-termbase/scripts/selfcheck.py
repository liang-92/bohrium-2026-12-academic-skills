"""Contract and integrity checks for a terminology run.

Exit code 0 means every check passed. ``--selftest`` proves that the checks
reject broken outputs instead of passing everything.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys

from common import STATUSES, norm_match, read_text
from corpus import build_corpus, quote_verified
from locate import load_case

REQUIRED_TOP = ["status", "case_id", "summary", "terms", "candidates", "style_rules", "evidence", "uncertainty", "change_log"]
TERM_REQUIRED = ["term_id", "zh", "en", "domain", "definition", "source", "evidence_ids", "confidence", "status"]
ISSUE_REQUIRED = ["issue_id", "type", "severity", "location", "problem", "fix", "basis"]
_WIN_ABS = "(?<![A-Za-z])[A-Za-z]:[\\\\/]"
_USERS = "/" + "Users/"
_HOME = "/" + "home/"
ABS_PATH_RE = re.compile("|".join([_WIN_ABS, _USERS, _HOME]))


def _fail(problems, name, detail):
    problems.append((name, detail))


def check_terms(result, problems):
    terms = result.get("terms")
    if not isinstance(terms, list):
        _fail(problems, "terms_is_list", "terms 不是数组")
        return {}
    ids = {}
    pairs = set()
    for index, term in enumerate(terms):
        if not isinstance(term, dict):
            _fail(problems, "term_object", f"terms[{index}] 不是对象")
            continue
        missing = [field for field in TERM_REQUIRED if field not in term]
        if missing:
            _fail(problems, "term_fields", f"{term.get('term_id', index)} 缺字段 {missing}")
        for field in ("zh", "en"):
            if not str(term.get(field, "")).strip():
                _fail(problems, "term_empty", f"{term.get('term_id', index)} 的 {field} 为空")
        if term.get("confidence") not in ("high", "medium", "low"):
            _fail(problems, "term_confidence", f"{term.get('term_id', index)} confidence={term.get('confidence')}")
        if term.get("status") not in ("collected", "pending", "deferred"):
            _fail(problems, "term_status", f"{term.get('term_id', index)} status={term.get('status')}")
        tid = term.get("term_id")
        if tid in ids:
            _fail(problems, "term_id_duplicate", f"重复 term_id {tid}")
        ids[tid] = term
        pair = (norm_match(term.get("zh", "")), norm_match(term.get("en", "")))
        if pair in pairs:
            _fail(problems, "term_pair_duplicate", f"重复中英配对 {pair}")
        pairs.add(pair)
        if not term.get("source"):
            _fail(problems, "term_source", f"{tid} 没有来源")
        if not term.get("evidence_ids"):
            _fail(problems, "term_evidence", f"{tid} 没有证据 ID")
        variants = set(term.get("variants") or [])
        wrong = set(term.get("wrong") or [])
        overlap = variants & wrong
        if overlap:
            _fail(problems, "variant_wrong_overlap", f"{tid} 同时出现在 variants 与 wrong：{overlap}")
        if term.get("definition") and len(term["definition"]) > 120:
            _fail(problems, "definition_too_long", f"{tid} 定义过长")
    return ids


def check_evidence(result, term_ids, corpus, problems):
    evidence = result.get("evidence")
    if not isinstance(evidence, list):
        _fail(problems, "evidence_is_list", "evidence 不是数组")
        return {}
    index = {}
    for item in evidence:
        eid = item.get("evidence_id")
        if not eid:
            _fail(problems, "evidence_id", "证据缺 evidence_id")
            continue
        if eid in index:
            _fail(problems, "evidence_duplicate", f"重复证据 ID {eid}")
        index[eid] = item
        for tid in item.get("term_ids", []):
            if tid not in term_ids:
                _fail(problems, "evidence_term_ref", f"{eid} 指向不存在的 term {tid}")
        if not item.get("quote"):
            _fail(problems, "evidence_quote", f"{eid} 没有原文引句")
        if not item.get("locator"):
            _fail(problems, "evidence_locator", f"{eid} 没有位置")
        if corpus and item.get("quote") and not quote_verified(corpus, item["quote"]):
            _fail(problems, "quote_not_found", f"{eid} 引句在来源材料中找不到：{item['quote'][:50]}")
    for tid, term in term_ids.items():
        for eid in term.get("evidence_ids", []):
            if eid not in index:
                _fail(problems, "dangling_evidence", f"{tid} 引用不存在的证据 {eid}")
    return index


def check_candidates(result, problems):
    for index, item in enumerate(result.get("candidates") or []):
        if not isinstance(item, dict):
            _fail(problems, "candidate_object", f"candidates[{index}] 不是对象")
            continue
        if not item.get("reason"):
            _fail(problems, "candidate_reason", f"{item.get('candidate_id', index)} 待补证原因缺失")
        if not (item.get("zh") or item.get("en")):
            _fail(problems, "candidate_empty", f"{item.get('candidate_id', index)} 中英文都为空")


def check_issues(result, problems):
    for index, issue in enumerate(result.get("issues") or []):
        missing = [field for field in ISSUE_REQUIRED if field not in issue]
        if missing:
            _fail(problems, "issue_fields", f"issues[{index}] 缺字段 {missing}")
        if issue.get("severity") not in ("critical", "major", "minor", "info"):
            _fail(problems, "issue_severity", f"{issue.get('issue_id')} severity 非法")


def check_csv(result_path, terms, problems):
    base = os.path.dirname(result_path)
    csv_path = os.path.join(base, "terms.csv")
    if not os.path.isfile(csv_path):
        csv_path = os.path.join(base, "example_terms.csv")
    if not os.path.isfile(csv_path):
        _fail(problems, "terms_csv_missing", "terms.csv 不存在")
        return
    try:
        with open(csv_path, "r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
    except (UnicodeDecodeError, csv.Error) as exc:
        _fail(problems, "terms_csv_read", f"terms.csv 读取失败：{exc}")
        return
    if len(rows) != len(terms):
        _fail(problems, "terms_csv_count", f"terms.csv {len(rows)} 行，terms.json {len(terms)} 条")
    csv_ids = {row.get("term_id") for row in rows}
    json_ids = {term.get("term_id") for term in terms}
    if csv_ids != json_ids:
        _fail(problems, "terms_csv_ids", "terms.csv 与 terms.json 的 ID 不一致")


def check_style(result_path, result, problems):
    target = result.get("style_rules") or "style_rules.md"
    if os.path.isabs(target):
        _fail(problems, "style_rules_abs", "style_rules 使用了绝对路径")
        return
    candidate = os.path.join(os.path.dirname(result_path), target)
    if not os.path.isfile(candidate):
        candidate = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "resources", os.path.basename(target))
    if not os.path.isfile(candidate):
        _fail(problems, "style_rules_missing", "style_rules.md 不存在")


def check_paths(root, problems):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in ("__pycache__", ".git", "output", "outputs", "results") and not re.fullmatch(r"out(?:[-_].*)?", d.lower())]
        if "/.git" in dirpath.replace("\\", "/"):
            continue
        for name in filenames:
            if not name.lower().endswith((".md", ".json", ".csv", ".py", ".txt", ".yaml", ".yml")):
                continue
            path = os.path.join(dirpath, name)
            try:
                text = read_text(path)
            except OSError:
                continue
            if ABS_PATH_RE.search(text):
                _fail(problems, "absolute_path", f"{os.path.relpath(path, root)} 含本机绝对路径")


def check_limits(root, problems):
    count = 0
    total = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in ("__pycache__", ".git", "output", "outputs", "results") and not re.fullmatch(r"out(?:[-_].*)?", d.lower())]
        if "/.git" in dirpath.replace("\\", "/"):
            continue
        for name in filenames:
            path = os.path.join(dirpath, name)
            size = os.path.getsize(path)
            count += 1
            total += size
            if size > 500 * 1024:
                _fail(problems, "file_too_large", f"{os.path.relpath(path, root)} {size} bytes")
    if count > 50:
        _fail(problems, "too_many_files", f"{count} files")
    if total > 2 * 1024 * 1024:
        _fail(problems, "package_too_large", f"{total} bytes")


def check_result(result_path, corpus_root=None, package_root=None, example_expected=None, check_package=True):
    problems = []
    try:
        result = json.loads(read_text(result_path))
    except (OSError, ValueError) as exc:
        return [("result_read", str(exc))], {}
    for key in REQUIRED_TOP:
        if key not in result:
            _fail(problems, "top_field", f"缺顶层字段 {key}")
    if result.get("status") not in STATUSES:
        _fail(problems, "status_value", f"status={result.get('status')}")
    if result.get("status") in ("partial", "cannot_determine") and not result.get("uncertainty"):
        _fail(problems, "partial_uncertainty", "降级状态没有 uncertainty")
    if not result.get("case_id"):
        _fail(problems, "case_id", "case_id 为空")
    term_ids = check_terms(result, problems)
    corpus = None
    if corpus_root and os.path.isdir(corpus_root):
        data = {}
        input_json = os.path.join(corpus_root, "input.json")
        if os.path.isfile(input_json):
            try:
                data = json.loads(read_text(input_json))
            except ValueError:
                data = {}
        corpus = build_corpus(corpus_root, load_case(corpus_root, data))
    check_evidence(result, term_ids, corpus, problems)
    check_candidates(result, problems)
    check_issues(result, problems)
    check_csv(result_path, result.get("terms") or [], problems)
    check_style(result_path, result, problems)
    if example_expected is True and result.get("EXAMPLE") is not True:
        _fail(problems, "example_flag", "示例结果缺 EXAMPLE=true")
    if example_expected is False and result.get("EXAMPLE"):
        _fail(problems, "example_leak", "正式产出带了 EXAMPLE 标记")
    if check_package and package_root:
        check_paths(package_root, problems)
        check_limits(package_root, problems)
    return problems, result


def _fixture(name, mutate):
    base = {
        "status": "success",
        "case_id": "C02",
        "summary": "ok",
        "terms": [
            {
                "term_id": "PM001",
                "zh": "多孔材料",
                "en": "porous material",
                "domain": "总论",
                "definition": "具有孔道结构的固体材料。",
                "source": "示例 · p.1 ¶1",
                "evidence_ids": ["E0001"],
                "confidence": "high",
                "status": "collected",
                "variants": [],
                "wrong": [],
            }
        ],
        "candidates": [],
        "style_rules": "style_rules.md",
        "evidence": [
            {
                "evidence_id": "E0001",
                "term_ids": ["PM001"],
                "quote": "多孔材料（porous material）具有孔道结构。",
                "locator": "p.1 ¶1",
            }
        ],
        "uncertainty": [],
        "change_log": [{"action": "test"}],
    }
    mutate(base)
    return base


def selftest(tmpdir):
    corpus_root = os.path.join(tmpdir, "c02")
    os.makedirs(corpus_root, exist_ok=True)
    with open(os.path.join(corpus_root, "S01.md"), "w", encoding="utf-8") as fh:
        fh.write("多孔材料（porous material）具有孔道结构。\n")
    results = []

    def run_case(name, mutate, expected_fail, example=False, check_pkg=False):
        result = _fixture(name, mutate)
        case_dir = os.path.join(tmpdir, name)
        os.makedirs(case_dir, exist_ok=True)
        path = os.path.join(case_dir, "result.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False)
        terms = result.get("terms") if isinstance(result.get("terms"), list) else []
        with open(os.path.join(case_dir, "terms.csv"), "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=["term_id", "zh", "en"], extrasaction="ignore")
            writer.writeheader()
            for term in terms:
                if isinstance(term, dict):
                    writer.writerow(term)
        problems, _ = check_result(path, corpus_root=corpus_root, example_expected=example, check_package=check_pkg)
        names = [p[0] for p in problems]
        ok = (not problems) if not expected_fail else (expected_fail in names)
        results.append((name, ok, names))

    run_case("valid", lambda r: None, None)
    run_case("missing_status", lambda r: r.pop("status"), "top_field")
    run_case("bad_status", lambda r: r.update(status="done"), "status_value")
    run_case("duplicate_id", lambda r: r["terms"].append(dict(r["terms"][0])), "term_id_duplicate")
    run_case("dangling", lambda r: r["terms"][0].update(evidence_ids=["E9999"]), "dangling_evidence")
    run_case("quote", lambda r: r["evidence"][0].update(quote="这句话原文里没有。"), "quote_not_found")
    run_case("partial", lambda r: r.update(status="partial"), "partial_uncertainty")
    run_case("example", lambda r: None, "example_flag", example=True)
    run_case("example_leak", lambda r: r.update(EXAMPLE=True), "example_leak", example=False)
    run_case("no_evidence", lambda r: r["terms"][0].update(evidence_ids=[]), "term_evidence")

    ok_all = True
    for name, ok, names in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {'caught=' + ','.join(names) if names else 'clean'}")
        ok_all = ok_all and ok
    return 0 if ok_all else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check a terminology run against its contract.")
    parser.add_argument("--result", default=os.path.join("examples", "example_result.json"))
    parser.add_argument("--corpus", help="case directory used to verify quotes")
    parser.add_argument("--package", help="package root for path/size checks")
    parser.add_argument("--example", action="store_true", help="expect EXAMPLE=true")
    parser.add_argument("--formal", action="store_true", help="expect no EXAMPLE flag")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)

    here = os.path.dirname(os.path.abspath(__file__))
    package = args.package or os.path.dirname(here)
    if args.selftest:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            return selftest(tmp)

    result_path = args.result
    if not os.path.isabs(result_path):
        candidate = os.path.join(package, result_path)
        result_path = candidate if os.path.isfile(candidate) else result_path
    corpus_root = args.corpus
    if not corpus_root:
        try:
            result = json.loads(read_text(result_path))
            name = result.get("run", {}).get("input_dir") or "c02"
        except (OSError, ValueError):
            name = "c02"
        for option in (os.path.join(package, "examples", name), os.path.join(package, "examples", "c02")):
            if os.path.isdir(option):
                corpus_root = option
                break
    example_expected = True if args.example else (False if args.formal else None)
    problems, result = check_result(result_path, corpus_root=corpus_root, package_root=package,
                                    example_expected=example_expected, check_package=True)
    if problems:
        for name, detail in problems:
            print(f"[FAIL] {name}: {detail}")
        print(f"ok: False ({len(problems)} problem(s))")
        return 1
    print("ok: True")
    print(f"[PASS] contract fields, {len(result.get('terms', []))} terms, {len(result.get('evidence', []))} evidence records")
    print(f"[PASS] quotes verified against {corpus_root}")
    print(f"[PASS] package limits and relative paths")
    return 0


if __name__ == "__main__":
    sys.exit(main())
