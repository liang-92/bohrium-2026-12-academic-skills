# -*- coding: utf-8 -*-
"""Step 6: self-check result.json for the grounded manuscript writer.

Usage:
  python3 selfcheck.py --result /app/output/result.json
  python3 selfcheck.py --result examples/example_result.json --materials examples/materials.json

Exit 0 only when every hard assertion passes.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import draft_check  # noqa: E402

STATUS = {"success", "partial", "cannot_determine", "refused"}


def _as_dict(value):
    return value if isinstance(value, dict) else {}


def _as_list(value):
    return value if isinstance(value, list) else []


REQUIRED_CHECKS = ["sections_complete", "sections_nonempty", "title_present",
                   "abstract_present", "citations_bidirectional",
                   "figures_consistent", "tables_consistent", "numbers_sourced",
                   "units_sourced", "evidence_locations_valid",
                   "claims_supported", "tense_consistent",
                   "abstract_consistent", "limitations_specific",
                   "fact_check_all_pass", "manuscript_title", "sections_count"]
SPECIFIC = re.compile(r"样本|例数|设计|随访|剂量|浓度|条件|人群|时间窗|单中心|"
                      r"非随机|测量|统计|偏倚|混杂|外推|cohort|sample|dose|"
                      r"follow-?up|single-?cent|non-?random|安慰剂|盲法|对照|"
                      r"周期|终点|依从性|placebo|blind", re.I)


def english_term_conflicts(body):
    """Return gene-name spelling pairs that are mixed within one manuscript.

    Consistent use of either side is fine: ``IL6`` alone is a valid journal
    style, and ``TNF-alpha`` alone is a valid spelling.  Only the coexistence
    of two forms is a real consistency defect.
    """
    il6_hyphen = len(re.findall(r"\bIL-6\b", body, re.I))
    il6_plain = len(re.findall(r"\bIL6\b", body, re.I))
    tnf_alpha = len(re.findall(r"\bTNF[-\s]?alpha\b", body, re.I))
    tnf_symbol = len(re.findall(r"\bTNF[-\s]?α\b", body, re.I))
    mixed = []
    if il6_hyphen and il6_plain:
        mixed.append("IL-6/IL6")
    if tnf_alpha and tnf_symbol:
        mixed.append("TNF-alpha/TNF-α")
    return mixed


SELF_PROTOCOL = """# 研究方案

- 设计：单中心、非随机对照研究
- 样本量：共 42 例，干预组 22 例，对照组 20 例
- 干预：复方颗粒每次 5 g，每日 3 次，随访 12 周
- 主要终点：血清 IL-6（pg/mL）
"""

SELF_RESULTS = """group,n,il6_baseline,il6_week12,p
intervention,22,32.4,24.1,0.16
control,20,31.8,29.6,0.21
"""

SELF_REFS = """1 Zhang L, Wang H. 2020. Compound granule and inflammation. J Ethnopharmacol, 12(3):45.
2 Li M. 2021. Cytokine profiles in type 2 diabetes. Diabetes Res, 8(2):101.
"""

SELF_MD = """# 复方颗粒对 2 型糖尿病患者血清 IL-6 的影响

## 摘要

背景：2 型糖尿病常伴慢性低度炎症，复方颗粒被用于辅助治疗。方法：单中心非随机对照研究，
共 42 例，干预组 22 例、对照组 20 例，随访 12 周。结果：干预组 IL-6 由 32.4 pg/mL 降至
24.1 pg/mL，对照组由 31.8 pg/mL 降至 29.6 pg/mL，组间差异未达统计学显著（p=0.16 与
p=0.21）。结论：结果提示可能的方向，尚不能支持确定疗效。

## 引言

2 型糖尿病患者的慢性低度炎症与胰岛素抵抗相关[2]。复方颗粒在临床中被用于辅助治疗，但
对照证据有限[1]。本研究在单中心条件下观察其对血清 IL-6 的影响。

## 方法

本研究为单中心、非随机对照设计，共纳入 42 例患者，其中干预组 22 例、对照组 20 例。
干预组给予复方颗粒每次 5 g、每日 3 次，随访 12 周。主要终点为血清 IL-6（pg/mL）。
组间比较采用非参数检验，显著性水平取 0.05。

## 结果

干预组 IL-6 由基线 32.4 pg/mL 降至 24.1 pg/mL，对照组由 31.8 pg/mL 降至 29.6 pg/mL。
组间差异均未达统计学显著（p=0.16 与 p=0.21）。两组均未报告严重不良事件。

## 讨论

观察到的下降幅度与既往报道方向一致[1][2]，但本研究为单中心、非随机设计，样本量 42 例，
随访仅 12 周，且未设盲法，因而不能排除混杂与回归到均值的影响。上述局限使结果只能作为
假设生成，不能外推为疗效结论。

## 结论

复方颗粒组的 IL-6 下降幅度大于对照组，但差异未达统计学显著，需更大样本的随机对照研究
验证。

## 参考文献

1 Zhang L, Wang H. 2020. Compound granule and inflammation. J Ethnopharmacol, 12(3):45.
2 Li M. 2021. Cytokine profiles in type 2 diabetes. Diabetes Res, 8(2):101.
"""


def _write(path, body):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if isinstance(body, str):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
    else:
        common.write_json(path, body)


def selftest():
    """Run run.py over three input shapes; assert the terminal state of each."""
    here = os.path.dirname(os.path.abspath(__file__))
    root = tempfile.mkdtemp(prefix="c11selftest-")
    rows = []

    def run(name, files, contract=None, work_files=None):
        base = os.path.join(root, name)
        inp, work, out = (os.path.join(base, d) for d in ("in", "work", "out"))
        for d in (inp, work, out):
            os.makedirs(d, exist_ok=True)
        case = {"case_id": name.upper()[:6], "task": "写一篇 IMRaD 论文"}
        if contract:
            case["output_contract"] = {"fields": contract}
        _write(os.path.join(inp, "case.json"), case)
        for rel, body in files.items():
            _write(os.path.join(inp, rel), body)
        for rel, body in (work_files or {}).items():
            _write(os.path.join(work, rel), body)
        proc = subprocess.run(
            [sys.executable, os.path.join(here, "run.py"), "--input", inp,
             "--work", work, "--out", out],
            capture_output=True, text=True)
        blob = proc.stdout + proc.stderr
        res_path = os.path.join(out, "result.json")
        res = common.read_json(res_path, {}) if os.path.isfile(res_path) else {}
        return proc.returncode, blob, res

    md_files = {
        "task.md": "# 任务\n\n根据 materials 写一篇 IMRaD 论文，含摘要、方法、结果、讨论。\n",
        "materials/protocol.md": SELF_PROTOCOL,
        "materials/results.csv": SELF_RESULTS,
        "materials/references.md": SELF_REFS,
    }
    contract = ["case_id", "status", "result.manuscript.title", "result.text",
                "review", "manuscript.references"]
    # 成稿在 work/，不在 input/：先落盘再跑 run.py，模拟"人写完稿再重跑"。
    rc, blob, res = run("md_lane", md_files, contract=contract,
                        work_files={"manuscript.md": SELF_MD})
    ms = (res.get("result") or {}).get("manuscript") or {}
    rows.append(("md_fast_lane", rc == 0 and "Traceback" not in blob,
                 "rc=%d 崩溃" % rc))
    rows.append(("md_status", res.get("status") in ("success", "partial"),
                 "status=%r" % res.get("status")))
    rows.append(("md_title", bool(str(ms.get("title") or "").strip()), "标题为空"))
    rows.append(("md_sections", len(ms.get("sections") or []) >= 4,
                 "sections=%d" % len(ms.get("sections") or [])))
    missing = (res.get("contract_coverage") or {}).get("missing")
    rows.append(("md_contract", missing == [], "missing=%r" % (missing,)))

    rc, blob, res = run("empty_case", {})
    rows.append(("empty_rc", rc == 0 and "Traceback" not in blob, "rc=%d" % rc))
    rows.append(("empty_status", res.get("status") in ("partial", "cannot_determine"),
                 "status=%r" % res.get("status")))

    rc, blob, res = run("bad_json", {"task.md": "写论文"},
                        work_files={"manuscript.json": "{not json"})
    rows.append(("bad_json_rc", rc == 0 and "Traceback" not in blob, "rc=%d" % rc))
    rows.append(("bad_json_msg", "BAD_MANUSCRIPT" in blob, "未给出可读的修复提示"))
    rows.append(("bad_json_status",
                 res.get("status") in ("partial", "cannot_determine", "refused"),
                 "status=%r" % res.get("status")))

    # 双语/结构化任务：title_en、abstract_en、glossary 必须原样出现在结果里。
    ms_bi = {"title": "复方颗粒对 IL-6 的影响", "abstract": "背景与目的：……",
             "title_en": "Effect of the compound granule on IL-6",
             "abstract_en": "Background: ... Methods: ... Results: ...",
             "glossary": {"IL-6": "interleukin-6"},
             "sections": [{"heading": "引言", "paragraphs": ["2 型糖尿病伴慢性低度炎症[1]。"]},
                          {"heading": "方法", "paragraphs": ["单中心非随机设计，共 42 例。"]},
                          {"heading": "结果", "paragraphs": ["IL-6 由 32.4 pg/mL 降至 24.1 pg/mL。"]},
                          {"heading": "讨论", "paragraphs": ["样本量 42 例、随访 12 周，不能排除混杂。"]}],
             "references": [{"id": "1", "authors": "Zhang L", "year": "2020",
                             "title": "Compound granule and inflammation",
                             "journal": "J Ethnopharmacol"}]}
    rc, blob, res = run("bilingual", {"task.md": "写一篇中文论文，附英文摘要",
                                       "materials/protocol.md": SELF_PROTOCOL},
                        work_files={"manuscript.json": ms_bi,
                                    "argument.json": {"claims": [], "evidence": []}})
    got_ms = (res.get("result") or {}).get("manuscript") or {}
    rows.append(("bi_rc", rc == 0 and "Traceback" not in blob, "rc=%d" % rc))
    rows.append(("bi_status", res.get("status") in ("success", "partial"),
                 "status=%r" % res.get("status")))
    rows.append(("bi_title_en", bool(got_ms.get("title_en")), "title_en 丢失"))
    rows.append(("bi_abstract_en", bool(got_ms.get("abstract_en")), "abstract_en 丢失"))
    rows.append(("bi_glossary", bool(got_ms.get("glossary")), "glossary 丢失"))

    # 单节任务：sections[].paragraphs 里的 [1] 必须触发材料文献注入；
    # 旧实现只读 sections[].text，md2json/手写 JSON 的 paragraphs 会漏触发。
    ms_sec = {"title": "单节讨论", "abstract": "", "sections": [
        {"heading": "讨论", "paragraphs": [
            "干预组 IL-6 由 32.4 pg/mL 降至 24.1 pg/mL（p=0.16），"
            "与既往研究[1-2]方向不完全一致。"]}], "references": []}
    rc, blob, res = run(
        "section_refs",
        {"task.md": "只写讨论：请根据材料写讨论一节，正文引用[1]。",
         "materials/protocol.md": SELF_PROTOCOL,
         "materials/references.md": SELF_REFS},
        work_files={"manuscript.json": ms_sec,
                    "argument.json": {"claims": [], "evidence": []}})
    got_refs = ((res.get("result") or {}).get("manuscript") or {}).get("references") or []
    rows.append(("section_rc", rc == 0 and "Traceback" not in blob, "rc=%d" % rc))
    rows.append(("section_refs_injected", "SECTION_REFS" in blob and bool(got_refs),
                 "SECTION_REFS 未触发或 references 为空"))
    rows.append(("section_target", (res.get("target_sections") or []) == ["discussion"],
                 "target_sections=%r" % (res.get("target_sections"),)))

    # Gene-name consistency is independent of the end-to-end fixtures: a
    # consistently plain spelling must pass, a mixed manuscript must fail.
    rows.append(("english_terms_plain_ok",
                 not english_term_conflicts(
                     "IL6 and TNF-alpha were measured at baseline."),
                 "一致写法被误报"))
    rows.append(("english_terms_mixed",
                 bool(english_term_conflicts(
                     "IL-6 and IL6 were both reported; TNF-α and TNF-alpha too.")),
                 "混用未被识别"))

    failed = [r for r in rows if not r[1]]
    for name, ok, detail in rows:
        print("%s %-16s %s" % ("PASS" if ok else "FAIL", name, "" if ok else detail))
    print("SELFTEST pass=%d fail=%d" % (len(rows) - len(failed), len(failed)))
    return 0 if not failed else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--case", default=None)
    ap.add_argument("--materials", default=None)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--selftest", action="store_true",
                    help="run five end-to-end shapes through run.py")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()

    rows = []
    state = {"no_content": False}

    # assertions that cannot be judged without a manuscript; when the pipeline
    # legitimately degrades to cannot_determine they are skipped, not failed
    skip_when_empty = {
        "title", "abstract", "sections_count", "sections_nonempty", "limitations",
        "references", "reference_ids_unique", "refs_formatted_count",
        "refs_formatted_nonempty", "citations_bidirectional",
        "figures_consistent", "tables_consistent", "argument_map",
        "evidence_schema", "fact_check_present", "fact_check_all_pass",
        "limitations_specific", "checks_all_true", "success_consistent",
        "no_critical", "contract_coverage", "english_passive_ratio",
        "english_articles", "english_terms",
    }

    def check(name, ok, detail="", warn=False):
        if state["no_content"] and name in skip_when_empty:
            rows.append({"name": name, "ok": True, "detail": "skipped",
                         "warn": False, "skip": True})
            return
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
    check("case_id", bool(str(res.get("case_id") or "").strip()), "case_id 为空")
    check("status_enum", res.get("status") in STATUS, "status=%r" % res.get("status"))
    check("status_reason", bool(str(res.get("status_reason") or "").strip()),
          "status_reason 为空")

    if res.get("task_type") == "reference_format":
        # 纯引用格式任务：没有任何正文断言，只核验文献表本身与契约。
        res_obj = res.get("result") or {}
        formatted = res_obj.get("references_formatted") or res.get("references_formatted") or []
        check("refs_formatted_present", bool(formatted), "references_formatted 为空")
        check("refs_formatted_nonempty", all(str(f or "").strip() for f in formatted),
              "有条目为空")
        style = res_obj.get("references_style") or res.get("references_style")
        check("refs_style", bool(style), "references_style 为空")
        checks = _as_dict(res.get("checks"))
        check("references_only", checks.get("references_only") is True,
              "checks.references_only 不为 true")
        coverage = _as_dict(res.get("contract_coverage"))
        check("contract_coverage", not coverage.get("missing"),
              "未覆盖字段: %s" % coverage.get("missing"))
        if args.case and os.path.isfile(args.case):
            case = common.read_json(args.case, {}) or {}
            import assemble
            fields = assemble.contract_fields(case)
            expected_id = assemble.find_case_id(case)
            if expected_id:
                check("case_id_matches", str(res.get("case_id")) == str(expected_id),
                      "结果 %r 与 case %r 不一致" % (res.get("case_id"), expected_id))
            if fields:
                out = res.get("output_contract") or {}
                check("contract_keys", all(f in out for f in fields),
                      "缺 %s" % [f for f in fields if f not in out])
        return report(rows, args)

    ms = res.get("manuscript") or _as_dict(res.get("result")).get("manuscript") or {}
    ms = common.normalize_manuscript(ms)
    sections = ms.get("sections") or []
    abstract = str(ms.get("abstract") or "")
    state["no_content"] = not sections and not abstract.strip()
    section_mode = res.get("task_type") == "section"
    targets = set(res.get("target_sections") or [])
    check("manuscript_object", isinstance(ms, dict))
    check("title", bool(str(ms.get("title") or "").strip()) or section_mode, "标题为空")
    abstract = str(ms.get("abstract") or "")
    check("abstract", len(abstract.strip()) >= 80 or
          (section_mode and "abstract" not in targets), "摘要 %d 字符 <80" % len(abstract))
    check("sections_count", (len(sections) + (1 if abstract.strip() else 0)) >=
          (1 if section_mode else 3), "章节数 %d <3" % len(sections))
    bad_sec = [s.get("heading") for s in sections
               if not str(s.get("heading") or "").strip()
               or not (s.get("paragraphs") or [])
               or not any(str(p).strip() for p in s.get("paragraphs") or [])]
    check("sections_nonempty", not bad_sec, "空章节: %s" % bad_sec[:4])

    # English-specific prose assertions.  They are skipped for Chinese
    # manuscripts; keeping them here (not only in the English example) means
    # a future English case gets the same hard checks, not just schema checks.
    body = "\n".join("\n".join(sec.get("paragraphs") or []) for sec in sections)
    cjk = len(re.findall(r"[\u4e00-\u9fff]", body))
    case_obj = common.read_json(args.case, {}) if (args.case and os.path.isfile(args.case)) else {}
    lang = str(case_obj.get("language") or "").lower()
    if not lang:
        lang = "zh" if cjk >= 20 else "en"
    if lang == "en":
        sents = [s for s in common.split_sentences(body) if s.strip()]
        passive = sum(1 for s in sents if re.search(
            r"\b(?:is|are|was|were|be|been|being)\s+(?:\w+ly\s+)?\w+(?:ed|en)\b",
            s, re.I))
        ratio = passive / max(1, len(sents))
        check("english_passive_ratio", ratio <= 0.40,
              "被动句 %d/%d = %.2f > 0.40" % (passive, len(sents), ratio))
        # Only high-confidence article slips: no attempt to judge uncountable
        # nouns or pronunciation-based "a/an" cases.
        article_bad = re.findall(
            r"\ba\s+(?:apple|effect|increase|important|analysis|article|open|"
            r"outcome|argument|estimate|association)\b|"
            r"\ban\s+(?:study|patient|group|trial|result|model|table|figure)\b",
            body, re.I)
        check("english_articles", not article_bad,
              "明显冠词误用: %s" % article_bad[:4])
        mixed = english_term_conflicts(body)
        check("english_terms", not mixed,
              "术语混用: %s" % mixed)
    check("limitations", bool(ms.get("limitations") or res.get("limitations"))
          or (section_mode and "discussion" not in targets),
          "limitations 为空")

    refs = ms.get("references") or []
    check("references", bool(refs) or section_mode, "参考文献为空")
    ids = []
    for i, r in enumerate(refs, 1):
        ids.append(draft_check.ref_id(r, i))
    check("reference_ids_unique", len(ids) == len(set(ids)), "重复 id")

    formatted = (res.get("result") or {}).get("references_formatted")
    if formatted is not None:
        check("refs_formatted_count", len(formatted) == len(refs),
              "格式化条目 %d 条，参考文献 %d 条" % (len(formatted), len(refs)),
              warn=not refs)
        check("refs_formatted_nonempty", all(str(f or "").strip() for f in formatted),
              "有条目为空")

    text = paper_text = res.get("manuscript_text") or ""
    if not text:
        text = "\n".join([str(ms.get("title") or ""), abstract] +
                         ["\n".join(s.get("paragraphs") or []) for s in sections] +
                         [str(f.get("caption") or "") for f in ms.get("figures") or []] +
                         [str(t.get("caption") or "") for t in ms.get("tables") or []])

    cited = set()
    for m in draft_check.BRACKET.finditer(text):
        cited.update(draft_check.expand_numbers(m.group(1)))
    numeric_ids = {i for i in ids if i.isdigit()}
    if numeric_ids:
        dangling = sorted(cited - numeric_ids)
        check("citations_bidirectional", not dangling, "悬空引用: %s" % dangling[:6])

    for key, label in (("figures", "figure"), ("tables", "table")):
        items = ms.get(key) or []
        rx = draft_check.FIG_MENTION if key == "figures" else draft_check.TAB_MENTION
        mentions = {m.group(1) for m in rx.finditer(text)}
        got = {draft_check.norm_id(x.get("id") or x.get("label") or "") for x in items}
        check("%s_consistent" % key, not (mentions - got),
              "正文引用不存在的%s: %s" % (label, sorted(mentions - got)))

    claims = _as_list(res.get("argument_map") or _as_dict(res.get("result")).get("argument_map") or [])
    claim_bad = []
    for c in claims:
        if c.get("status") not in ("supported", "weak", "unsupported"):
            claim_bad.append(c.get("claim_id"))
        if not c.get("claim_id") or not str(c.get("claim") or "").strip():
            claim_bad.append(c.get("claim_id"))
        if c.get("status") == "supported" and not c.get("support"):
            claim_bad.append("%s:no-support" % c.get("claim_id"))
    check("argument_map", not claim_bad, "问题 claim: %s" % claim_bad[:6])

    evidence = _as_list(res.get("evidence") or _as_dict(res.get("result")).get("evidence") or [])
    ev_bad = []
    mats = common.read_json(args.materials, {}) if args.materials else None
    files = {f["rel"]: f for f in (mats or {}).get("files", [])}
    for i, ev in enumerate(evidence, 1):
        if not str(ev.get("claim") or "").strip() or not str(ev.get("location") or "").strip() \
                or not str(ev.get("quote") or "").strip():
            ev_bad.append(i)
            continue
        if files:
            m = re.match(r"(.+?):(\d+)", str(ev["location"]))
            f = draft_check.find_file(m.group(1), files) if m else None
            if not f:
                ev_bad.append(i)
                continue
            lines = f["text"].split("\n")
            n = int(m.group(2))
            if n < 1 or n > len(lines):
                ev_bad.append(i)
                continue
            q = re.sub(r"\s+", "", common.canon(str(ev["quote"])))
            if q not in re.sub(r"\s+", "", common.canon(lines[n - 1])):
                ev_bad.append(i)
    check("evidence_schema", not ev_bad, "evidence 不合规: %s" % ev_bad[:6])

    fact = _as_dict(res.get("fact_check") or _as_dict(res.get("result")).get("fact_check") or {})
    check("fact_check_present", isinstance(fact, dict) and bool(fact),
          "fact_check 缺失")
    check("fact_check_all_pass", fact.get("all_pass") is True,
          "事实核验未通过: %s" % [i.get("code") for i in fact.get("issues") or []][:6])
    checks = _as_dict(res.get("checks"))
    missing = [c for c in REQUIRED_CHECKS if not checks.get(c)]
    check("checks_all_true", not missing, "未通过/缺失: %s" % missing,
          warn=(res.get("status") != "success"))
    coverage = _as_dict(res.get("contract_coverage"))
    check("contract_coverage", not coverage.get("missing"),
          "未覆盖字段: %s" % coverage.get("missing"))
    check("limitations_specific", any(SPECIFIC.search(str(x))
                                     for x in (ms.get("limitations") or res.get("limitations") or []))
          or (section_mode and "discussion" not in targets),
          "局限未落到具体失效场景")

    if res.get("status") == "success":
        check("success_consistent", fact.get("all_pass") is True and not missing,
              "success 但核验未全过")
        check("no_critical", not [i for i in fact.get("issues") or []
                                  if i.get("severity") == "critical"],
              "success 仍存在 critical")
    if res.get("status") in ("partial", "cannot_determine", "refused"):
        check("non_success_reason", bool(res.get("status_reason")), "缺少原因")

    if args.case and os.path.isfile(args.case):
        case = common.read_json(args.case, {}) or {}
        import assemble
        fields = assemble.contract_fields(case)
        expected_id = assemble.find_case_id(case)
        if expected_id:
            check("case_id_matches", str(res.get("case_id")) == str(expected_id),
                  "结果 %r 与 case %r 不一致" % (res.get("case_id"), expected_id))
        else:
            check("case_id_matches", True, "case 未声明 id，跳过", warn=True)
        if fields:
            out = res.get("output_contract") or {}
            check("contract_keys", all(f in out for f in fields),
                  "缺 %s" % [f for f in fields if f not in out])

    if state["no_content"]:
        check("manuscript_present", False,
              "未找到成稿（sections 为空），内容类断言已跳过；补 work/manuscript.md "
              "后重跑即可（预期降级，不是崩溃）")

    return report(rows, args)


def report(rows, args):
    fails = [r for r in rows if not r["ok"] and not r["warn"] and not r.get("skip")]
    warns = [r for r in rows if not r["ok"] and r["warn"] and not r.get("skip")]
    skips = [r for r in rows if r.get("skip")]
    for r in rows:
        tag = "SKIP" if r.get("skip") else (
            "PASS" if r["ok"] else ("WARN" if r["warn"] else "FAIL"))
        print("%s %-28s %s" % (tag, r["name"], "" if r["ok"] else r["detail"]))
    print("SUMMARY pass=%d fail=%d warn=%d skip=%d"
          % (len([r for r in rows if r["ok"] and not r.get("skip")]),
             len(fails), len(warns), len(skips)))
    if args.strict and warns:
        return 1
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
