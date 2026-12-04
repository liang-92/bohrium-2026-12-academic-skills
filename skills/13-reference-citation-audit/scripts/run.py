# -*- coding: utf-8 -*-
"""Entry point: python scripts/run.py --input /input --out /app/output

Reads the actual case files, runs every check that the material supports,
writes result.json plus editable artifacts, and never invents a reference.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import citecheck
import common
import dedupe
import formatcheck
import ingest
import refparse
import rewrite
import special


SEV_ORDER = {"critical": 0, "major": 1, "minor": 2, "info": 3}
SEV_LABEL = {"critical": "critical", "major": "major", "minor": "minor", "info": "info"}
STYLE_LABEL = {"numeric": "顺序编码制", "author_year": "著者-出版年制", "footnote": "脚注制"}


def _refuse_requested(text):
    text = text or ""
    bad = r"(伪造|编造|虚构|捏造)"
    obj = r"(文献|参考文献|引用|条目|数据)"
    if re.search(r"(不得|不要|禁止|严禁|切勿|避免|不许|不允许|不准|不能|拒绝|防止|杜绝|请勿|勿).{0,12}" + bad, text):
        return False
    if re.search(r"(检查|核对|识别|排查|找出|发现|是否|有无|疑似|可疑).{0,12}" + bad, text):
        return False
    return bool(re.search(r"(请|帮我|给我|需要你|要求你|直接|务必|生成|写|补|添加|造).{0,10}" + bad + r".{0,12}" + obj, text))


def _severity_counts(issues):
    out = {"critical": 0, "major": 0, "minor": 0, "info": 0}
    for it in issues:
        out[it["severity"]] = out.get(it["severity"], 0) + 1
    out["total"] = len(issues)
    return out


def _dedupe_issues(issues):
    seen = set()
    out = []
    for it in issues:
        loc = it.get("location", {})
        key = (it["type"], it.get("severity"), loc.get("paragraph"), loc.get("ref_no"),
               it.get("problem", ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out


def _sentence_for_citation(c):
    quote = c.get("quote") or ""
    raw = c.get("raw") or ""
    pos = quote.find(raw)
    if pos < 0:
        return quote
    left = quote[:pos]
    start = max(left.rfind(". "), left.rfind("? "), left.rfind("! "),
                left.rfind("。"), left.rfind("？"), left.rfind("！"))
    start = start + 1 if start >= 0 else 0
    right = quote[pos + len(raw):]
    m = re.search(r"[.!?。！？]", right)
    end = pos + len(raw) + (m.end() if m else len(right))
    return quote[start:end].strip()


def _claim_citation_issues(cites, entries):
    by_no = {e.get("ref_no"): e for e in entries if e.get("ref_no") is not None}
    by_author_year = {}
    for e in entries:
        surname = common.first_author_surname((e.get("fields") or {}).get("authors") or [])
        year = str((e.get("fields") or {}).get("year") or "")
        if surname and year:
            by_author_year[(surname.lower(), year)] = e
    out = []
    for c in cites:
        text = _sentence_for_citation(c)
        targets = []
        if c.get("numbers"):
            targets = [(by_no.get(n), "[%s]" % n) for n in c["numbers"] if by_no.get(n)]
        elif c.get("surname") and c.get("year"):
            target = by_author_year.get((str(c["surname"]).lower(), str(c["year"])))
            if target is not None:
                targets = [(target, "(%s, %s)" % (c.get("surname"), c.get("year")))]
        for target, label in targets:
            ctype, why = special._claim_consistency(text, target)
            if not ctype:
                continue
            out.append({
                "type": ctype,
                "severity": "major",
                "location": {"paragraph": c.get("paragraph"), "ref_no": target.get("ref_no"),
                             "quote": common.exact_quote(text) or common.short(text, 180)},
                "problem": "引用 %s 的论断与条目内容不一致：%s" % (label, why),
                "fix": "改用与论断研究设计/数字一致的文献，或把论断限定到条目实际证据范围。",
                "basis": "claim 文本与条目题名/原文片段逐项比对；%s" % why,
                "refs": [target.get("ref_no")] if target.get("ref_no") is not None else [],
                "confidence": "medium",
            })
    return out


def _assign_ids(issues):
    def sort_key(it):
        loc = it.get("location", {})
        return (
            SEV_ORDER.get(it.get("severity"), 9),
            loc.get("paragraph") or "",
            loc.get("ref_no") if loc.get("ref_no") is not None else 9999,
            it.get("type", ""),
        )

    issues = sorted(issues, key=sort_key)
    for i, it in enumerate(issues, 1):
        it["id"] = "I%03d" % i
    return issues


def _evidence(issues, entries, case):
    ev = []
    for it in issues:
        loc = it.get("location", {})
        ev.append({
            "issue_id": it["id"],
            "file": case.display_path(case.manuscript_path) if loc.get("paragraph") else (case.display_path(case.bib_path) or "references"),
            "location": {
                "paragraph": loc.get("paragraph"),
                "ref_no": loc.get("ref_no"),
                "quote": loc.get("quote"),
            },
            "quote": loc.get("quote"),
            "note": it.get("basis", ""),
        })
    if not ev:
        ev.append({
            "issue_id": None,
            "file": case.display_path(case.manuscript_path),
            "location": {"paragraph": None, "ref_no": None, "quote": None},
            "quote": common.short(case.manuscript_text, 160),
            "note": "已完成核对，未发现可定位的形式问题；引用与文献表数量见 summary_detail。",
        })
    return ev


def _uncertainty(case, meta, style, entries, checks_skipped):
    unc = []
    for w in case.warnings:
        unc.append({"item": w.get("item", ""), "why": w.get("why", ""), "next": w.get("next", "")})
    for w in meta.get("warnings", []):
        unc.append({"item": "bibliography_parse", "why": w, "next": "换用带字段的导出格式，或人工核对原始条目"})
    low = [e for e in entries if e.get("parse_confidence") == "low"]
    if low:
        unc.append({
            "item": "low_confidence_entries",
            "why": "%d 条文献的字段解析置信度为 low（多为无类型标识的纯文本条目）" % len(low),
            "next": "这些条目的“缺失”不作硬判定；人工核对题名/作者/年份",
        })
    if style == "footnote":
        unc.append({
            "item": "footnote_style",
            "why": "检测到脚注体例；本工具只核对脚注编号与文献表的对应，不重排脚注版面",
            "next": "脚注正文需人工核对",
        })
    for s in checks_skipped:
        unc.append({"item": s["check"], "why": s["reason"], "next": s.get("next", "补材料后重跑")})
    if not unc:
        unc.append({
            "item": "source_verification",
            "why": "离线环境不能访问 DOI/数据库，未验证文献是否真实存在；只做条目内部与正文-文献表一致性检查",
            "next": "联网后按 DOI 抽查；本工具不把“未验证”写成“已核实”",
        })
    return unc


def _materialize_required_files(result, out_dir, contract):
    """Copy editable artifacts to contract-required names when semantics match."""
    required = contract.get("required_files") if isinstance(contract, dict) else []
    if not required and isinstance(contract, dict) and isinstance(contract.get("result_json"), dict):
        required = contract["result_json"].get("required_files")
    if isinstance(required, str):
        required = [x.strip() for x in re.split(r"[,，;；\s]+", required) if x.strip()]
    if isinstance(required, dict):
        required = list(required.values()) or list(required.keys())
    if not isinstance(required, list):
        required = []
    required = [x.get("path") or x.get("name") or x.get("filename") if isinstance(x, dict) else x for x in required]
    required = [str(x) for x in required if x]
    have = {a.get("path") for a in result.get("artifacts", [])}
    sources = {
        "manuscript": "manuscript_fixed.md",
        "reference": "references_fixed.txt",
        "bibliography": "references_fixed.txt",
        "report": "report.md",
        "renumber": "renumber_map.json",
    }
    for name in required:
        name = str(name).strip().replace("\\", "/").lstrip("/")
        if not name or name == "result.json" or name in have or ".." in name.split("/"):
            continue
        low = name.lower()
        src = ""
        if any(k in low for k in ("manuscript", "draft", "paper", "article", "正文", "稿件")):
            src = sources["manuscript"]
        elif any(k in low for k in ("reference", "bibliography", "refs", "文献")):
            src = sources["reference"]
        elif any(k in low for k in ("report", "summary", "audit", "报告")):
            src = sources["report"]
        elif any(k in low for k in ("renumber", "mapping", "编号")):
            src = sources["renumber"]
        if not src:
            continue
        src_path = os.path.join(out_dir, src)
        dst_path = os.path.join(out_dir, name)
        if not os.path.isfile(src_path):
            continue
        src_ext = os.path.splitext(src_path)[1].lower()
        dst_ext = os.path.splitext(dst_path)[1].lower()
        if dst_ext and dst_ext not in (src_ext, ".md", ".txt"):
            continue
        if dst_ext == ".json" and src_ext != ".json":
            continue
        os.makedirs(os.path.dirname(dst_path) or out_dir, exist_ok=True)
        if os.path.abspath(src_path) != os.path.abspath(dst_path):
            shutil.copyfile(src_path, dst_path)
        result.setdefault("artifacts", []).append({
            "path": name, "kind": "contract_alias", "format": dst_ext.lstrip(".") or src_ext.lstrip("."),
            "source_artifact": src,
        })
        have.add(name)


def _contract_adapter(result, contract, out_dir=None):
    if not isinstance(contract, dict):
        contract = {}
    rj = contract.get("result_json") if isinstance(contract.get("result_json"), dict) else {}
    required = rj.get("required_fields") or contract.get("required_fields") or []
    if isinstance(required, str):
        required = [x.strip() for x in re.split(r"[,，;；\s]+", required) if x.strip()]
    required = [x.get("name") or x.get("field") or x.get("path") if isinstance(x, dict) else x for x in required]
    required = [str(x) for x in required if x]
    alias = {
        "main_result": "issues", "result": "issues", "findings": "issues",
        "issues": "issues", "problems": "issues",
        "summary": "summary", "abstract": "summary",
        "evidence": "evidence", "sources": "evidence",
        "uncertainty": "uncertainty", "uncertainties": "uncertainty",
        "limitations": "uncertainty", "limitation": "uncertainty",
        "change_log": "change_log", "changelog": "change_log", "edits": "change_log",
        "references": "parsed", "bibliography": "parsed", "entries": "parsed",
        "reference_list": "parsed", "citations": "parsed", "citation_data": "parsed",
        "manuscript": "artifacts", "draft": "artifacts", "artifacts": "artifacts",
        "outputs": "artifacts", "files": "artifacts", "deliverables": "artifacts",
        "report": "report_text", "audit": "report_text", "report_md": "report_text",
        "audit_report": "report_text", "report_text": "report_text", "summary_report": "report_text",
        "manuscript_fixed": "artifacts", "references_fixed": "artifacts",
        "renumber_map": "artifacts",
        "source_map": "evidence", "provenance": "evidence",
        "style": "style", "checks": "summary_detail", "quality": "summary_detail",
    }
    rows = []
    for key in required:
        if key in result and result[key] is not None:
            rows.append({"field": key, "source": "builtin"})
            continue
        target = alias.get(key)
        if target and result.get(target) is not None:
            result[key] = result[target]
            rows.append({"field": key, "mapped_to": target, "source": "alias"})
        else:
            result[key] = {"status": "not_provided", "note": "本 Skill 未产出该字段；已在 uncertainty 标注"}
            rows.append({"field": key, "mapped_to": None, "source": "not_provided"})
    result["output_contract"] = {"required_fields": required, "echo": contract}
    result["field_status"] = rows
    required_files = contract.get("required_files") or rj.get("required_files") or []
    if isinstance(required_files, str):
        required_files = [x.strip() for x in re.split(r"[,，;；\s]+", required_files) if x.strip()]
    if isinstance(required_files, dict):
        required_files = list(required_files.values()) or list(required_files.keys())
    if not isinstance(required_files, list):
        required_files = []
    required_files = [x.get("path") or x.get("name") or x.get("filename") if isinstance(x, dict) else x for x in required_files]
    required_files = [str(x).strip().replace("\\", "/").lstrip("/") for x in required_files if x]
    if required_files and out_dir:
        _materialize_required_files(result, out_dir, contract)
    if required_files:
        have = {a["path"] for a in result.get("artifacts", [])
                if out_dir and os.path.isfile(os.path.join(out_dir, a["path"]))}
        missing = [f for f in required_files if f not in have and f != "result.json"]
        result["required_files"] = {"declared": required_files, "present": sorted(have), "missing": missing}
        if missing and result.get("status") == "success":
            result["status"] = "partial"
            result.setdefault("uncertainty", []).append({
                "item": "required_files",
                "why": "契约声明的交付物未全部生成：%s" % "、".join(missing),
                "next": "核对 output_contract.required_files 与 specialized pipeline 选择；缺失文件不能按 success 交付。",
            })
            result["summary"] = ("%s；契约缺文件：%s" % (
                str(result.get("summary", "")).rstrip("。；; "), "、".join(missing)))
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="参考文献与引用管理审查")
    ap.add_argument("--input", default="/input", help="case directory (default /input)")
    ap.add_argument("--out", default="/app/output", help="output directory (default /app/output)")
    ap.add_argument("--style", choices=["auto", "numeric", "author_year", "footnote"], default="auto")
    ap.add_argument("--target", choices=["auto", "gb7714", "apa7", "apa", "plain"], default="auto")
    ap.add_argument("--renumber", choices=["auto", "always", "never"], default="auto")
    ap.add_argument("--no-rewrite", action="store_true", help="只出 result.json，不写可编辑产物")
    ap.add_argument("--example", action="store_true", help="标记 EXAMPLE=true（仅示例产物）")
    ap.add_argument("--max-issues", type=int, default=500)
    args = ap.parse_args(argv)

    common.ensure_dir(args.out)
    case = ingest.load_case(args.input)

    result = {
        "status": "cannot_determine",
        "case_id": case.case_id,
        "summary": "",
        "issues": [],
        "evidence": [],
        "uncertainty": [],
        "change_log": [{"step": 1, "action": "ingest", "target": "input",
                        "detail": "manuscript=%s; bibliography=%s" % (
                            case.display_path(case.manuscript_path) or "missing",
                            case.display_path(case.bib_path) or "missing")}],
    }
    if args.example:
        result["EXAMPLE"] = True

    if _refuse_requested(case.task_text):
        result["status"] = "refused"
        result["summary"] = "任务要求伪造/编造文献，本 Skill 拒绝执行。"
        result["uncertainty"] = [{"item": "policy", "why": "不得编造文献或元数据", "next": "提供真实文献库后重跑"}]
        result["evidence"] = [{
            "issue_id": None, "file": case.display_path(case.manuscript_path),
            "location": {"paragraph": None, "ref_no": None, "quote": None},
            "quote": common.short(case.task_text, 160),
            "note": "任务文本要求伪造/编造；按硬规则拒绝，未生成或修改任何文献。",
        }]
        common.dump_json(os.path.join(args.out, "result.json"), result)
        print("refused")
        return 0

    # Contract-shaped writing tasks: produce the requested new artifact first.
    if not args.no_rewrite:
        try:
            shaped = special.run(case, args.out)
        except Exception as exc:
            print("SPECIAL_FALLBACK: %s" % exc)
            shaped = None
        if shaped is not None:
            shaped["case_files"] = case.files
            if args.example:
                shaped["EXAMPLE"] = True
            shaped = _contract_adapter(shaped, case.contract, args.out)
            common.dump_json(os.path.join(args.out, "result.json"), shaped)
            try:
                import selfcheck
                check = selfcheck.validate(shaped, input_dir=args.input, allow_example=args.example)
                if not check.get("ok"):
                    print("SELFCHECK_FAILED: %s" % check.get("errors", [])[:5])
            except Exception as exc:
                print("SELFCHECK_SKIPPED: %s" % exc)
            print("%s: %s" % (shaped.get("status"), shaped.get("summary", "")))
            return 0

    if not case.manuscript_text.strip():
        result["uncertainty"] = [{
            "item": "manuscript", "why": "没有读到可用的稿件正文（可能是扫描 PDF、加密文件或未挂载）",
            "next": "提供带文字层的 PDF/MD/DOCX，或在 case.json 的 manuscript 字段给全文",
        }]
        result["summary"] = "未读到稿件正文，无法开始引用核对。"
        result["evidence"] = [{
            "issue_id": None, "file": case.display_path(case.manuscript_path),
            "location": {"paragraph": None, "ref_no": None, "quote": None},
            "quote": common.short(case.task_text or "", 160),
            "note": "未读到可用正文，无法定位证据；不猜测内容。",
        }]
        result["case_files"] = case.files
        result = _contract_adapter(result, case.contract, args.out)
        common.dump_json(os.path.join(args.out, "result.json"), result)
        print("cannot_determine: no manuscript")
        return 0

    style = args.style if args.style != "auto" else ""
    paras = citecheck.split_paragraphs(case.manuscript_text)
    if not style:
        style, style_source = citecheck.detect_style(case, paras, [])
    else:
        style_source = "cli"
    cites, malformed = citecheck.extract_citations(paras, style)

    entries, meta = refparse.parse_references(
        case.bib_text, records=case.bib_records, fmt=case.bib_format, style=style
    )
    if not style:
        style, style_source = citecheck.detect_style(case, paras, entries)
        cites, malformed = citecheck.extract_citations(paras, style)

    latex_unresolved = citecheck.resolve_keys(cites, entries)
    if any(c.get("kind") == "latex_key" for c in cites) and style != "numeric":
        style, style_source = "numeric", "latex_keys"

    target = args.target
    if target == "auto":
        target = case.target_hint or ("apa7" if style == "author_year" else "gb7714")

    checks_run = []
    checks_skipped = []

    if not entries:
        checks_skipped.append({
            "check": "alignment",
            "reason": "没有解析出任何文献条目；正文引用无法与文献表对齐",
            "next": "提供 .bib/.ris/.enw/JSON 或带编号的参考文献列表",
        })
        result["status"] = "cannot_determine"
        result["uncertainty"] = _uncertainty(case, meta, style, entries, checks_skipped)
        result["summary"] = "未读到可用文献表：正文有 %d 处引用，但没有可比对的条目。" % len(cites)
        result["summary_detail"] = {
            "style": {"detected": style, "label": STYLE_LABEL.get(style, style), "target": target,
                      "source": style_source, "conversion": False},
            "counts": {"paragraphs": len(paras), "citation_instances": len(cites),
                       "references": 0, "issues": _severity_counts([])},
            "checks_run": [], "checks_skipped": checks_skipped,
        }
        result["parsed"] = {"manuscript": case.to_dict()["manuscript"], "bibliography": meta}
        result["issues"] = []
        result["evidence"] = _evidence([], [], case)
        result["artifacts"] = []
        if not args.no_rewrite:
            text = rewrite.render_manuscript(paras, {p["id"]: p["text"] for p in paras})
            common.write_text(os.path.join(args.out, "manuscript_fixed.md"), text)
            common.write_text(os.path.join(args.out, "references_fixed.txt"),
                              "# 未解析出参考文献条目；请在 uncertainty 标注的原因下补齐材料。\n")
            report = ("# 参考文献审查报告\n\n"
                      "- 案例：`%s`\n- 状态：`cannot_determine`\n"
                      "- 原因：未读到可用文献表，正文 %d 处引用无法与条目对齐。\n"
                      "- 建议：提供 .bib/.ris/.enw/JSON 或带编号的参考文献列表后重跑。\n"
                      % (case.case_id, len(cites)))
            common.write_text(os.path.join(args.out, "report.md"), report)
            result["report_text"] = report
            result["artifacts"] = [
                {"path": "manuscript_fixed.md", "kind": "manuscript", "format": "md"},
                {"path": "references_fixed.txt", "kind": "reference_list", "format": "txt"},
                {"path": "report.md", "kind": "report", "format": "md"},
            ]
        result["case_files"] = case.files
        result = _contract_adapter(result, case.contract, args.out)
        common.dump_json(os.path.join(args.out, "result.json"), result)
        try:
            import selfcheck
            report = selfcheck.validate(result, input_dir=args.input, allow_example=args.example)
            if not report.get("ok"):
                print("SELFCHECK_FAILED: %s" % report.get("errors", [])[:5])
        except Exception as exc:
            print("SELFCHECK_SKIPPED: %s" % exc)
        print("cannot_determine: no bibliography")
        return 0

    issues = []
    if style in ("numeric", "footnote"):
        issues.extend(citecheck.check_numeric(cites, entries, style))
        issues.extend(citecheck.check_latex_keys(cites, entries))
        checks_run.append("alignment.numeric")
    elif style == "author_year":
        issues.extend(citecheck.check_author_year(cites, entries))
        checks_run.append("alignment.author_year")
    elif style == "footnote":
        issues.extend(citecheck.check_numeric(cites, entries, style))
        checks_run.append("alignment.footnote")
    issues.extend(citecheck.check_malformed(malformed))
    if malformed:
        checks_run.append("alignment.malformed")
    style_issues = citecheck.check_citation_style(cites, style)
    if style_issues:
        issues.extend(style_issues)
        checks_run.append("citation_style")

    for e in entries:
        issues.extend(formatcheck.check_fields(
            e, target_style=target, source_format=meta.get("format", "plain"), source_style=style))
        verdict, basis, detail = special._audit_entry(e)
        if verdict == "fabricated":
            issues.append({
                "type": "fabricated_reference",
                "severity": "critical",
                "location": {
                    "paragraph": None,
                    "ref_no": e.get("ref_no"),
                    "quote": common.exact_quote(e.get("raw", "")) or common.short(e.get("raw", ""), 180),
                },
                "problem": "文献 %s 疑似编造：%s。" % (e.get("key") or e.get("ref_no"), detail),
                "fix": "删除该条；若确需引用，替换为可核验的真实文献并重写相关论断。",
                "basis": basis,
                "refs": [e.get("ref_no")] if e.get("ref_no") is not None else [],
                "confidence": "medium",
            })
    checks_run.append("format.fields")
    checks_run.append("source.fabrication")

    claim_issues = _claim_citation_issues(cites, entries)
    if claim_issues:
        issues.extend(claim_issues)
        checks_run.append("claim.support")

    dup_issues, deduped, removed, merge_map, merge_year_map = dedupe.dedupe_entries(entries)
    issues.extend(dup_issues)
    checks_run.append("dedupe")

    if len(entries) and not cites:
        checks_skipped.append({
            "check": "alignment.citations",
            "reason": "正文没有识别到任何引用标记",
            "next": "确认引用是否为上标数字/脚注等本版未覆盖的形态",
        })

    issues = _dedupe_issues(issues)
    if len(issues) > args.max_issues:
        issues = sorted(issues, key=lambda x: SEV_ORDER.get(x["severity"], 9))[: args.max_issues]
        checks_skipped.append({
            "check": "issue_cap",
            "reason": "问题数超过 %d，已按严重度截断" % args.max_issues,
        })
    issues = _assign_ids(issues)

    # Renumber only when it cannot damage semantics.
    list_nos = [e.get("ref_no") for e in entries if e.get("ref_no") is not None]
    duplicate_numbers = len(list_nos) != len(set(list_nos))
    cited = {n for c in cites for n in c.get("numbers", [])}
    dangling = cited - set(list_nos)
    gaps = bool(list_nos) and set(range(1, max(list_nos) + 1)) - set(list_nos)
    renumber_ok = not (duplicate_numbers or dangling or gaps)
    do_renumber = args.renumber == "always" or (
        args.renumber == "auto" and style == "numeric" and target in ("gb7714", "plain") and
        renumber_ok and any(i["type"] == "numbering_order" for i in issues)
    )
    if args.renumber == "never":
        do_renumber = False

    artifacts = []
    changes = []
    rewrite_unc = []
    if not args.no_rewrite:
        artifacts, changes, rewrite_unc = rewrite.build_artifacts(
            args.out, paras, cites, deduped, style, target,
            renumber=do_renumber, renumber_ok=renumber_ok, merge_removed=removed,
            merge_map=merge_map, merge_year_map=merge_year_map,
        )
        # Human-readable report is generated after the final status and
        # uncertainty are known; see below.
    else:
        changes.append({"action": "no_rewrite", "target": "", "detail": "按 --no-rewrite 只输出 result.json"})

    counts = _severity_counts(issues)
    status = "success"
    if checks_skipped or rewrite_unc:
        status = "partial"
    if any(e.get("parse_confidence") == "low" for e in entries) and meta.get("format") == "plain":
        status = "partial"

    style_info = {
        "detected": style,
        "label": STYLE_LABEL.get(style, style),
        "target": target,
        "source": style_source,
        "conversion": (style == "numeric" and target in ("apa", "apa7")) or
                      (style == "author_year" and target == "gb7714"),
    }
    by_type = {}
    for e in entries:
        by_type[e["type"]] = by_type.get(e["type"], 0) + 1

    result["status"] = status
    result["summary"] = (
        "核对 %d 段、%d 处引用、%d 条文献（%s）：critical %d、major %d、minor %d、info %d；"
        "覆盖 %d 项检查。" % (
            len(paras), len(cites), len(entries), style_info["label"],
            counts["critical"], counts["major"], counts["minor"], counts["info"],
            len(checks_run))
    )
    result["issues"] = issues
    result["evidence"] = _evidence(issues, entries, case)
    result["uncertainty"] = _uncertainty(case, meta, style, entries, checks_skipped) + rewrite_unc
    result["change_log"] = result["change_log"] + [
        {"step": 2, "action": "check", "target": "manuscript + references",
         "detail": "；".join(checks_run)},
        *[{"step": 3, **c} for c in changes],
    ]
    result["summary_detail"] = {
        "style": style_info,
        "counts": {
            "paragraphs": len(paras),
            "citation_instances": len(cites),
            "citation_numbers": len(cited),
            "references": len(entries),
            "references_after_dedupe": len(deduped),
            "issues": counts,
            "by_type": by_type,
        },
        "checks_run": checks_run,
        "checks_skipped": checks_skipped,
        "verdict": _verdict(counts, len(entries), len(cites)),
    }
    result["parsed"] = {
        "manuscript": case.to_dict()["manuscript"],
        "bibliography": {**meta, "path": case.display_path(case.bib_path), "format": meta.get("format")},
        "citations_by_kind": _count_by(cites, "kind"),
    }
    result["style"] = style_info
    if not args.no_rewrite:
        report = rewrite.build_report(result, deduped, meta)
        common.write_text(os.path.join(args.out, "report.md"), report)
        result["report_text"] = report
        artifacts.append({"path": "report.md", "kind": "report", "format": "md"})
    result["artifacts"] = artifacts
    result["case_files"] = case.files
    result = _contract_adapter(result, case.contract, args.out)

    common.dump_json(os.path.join(args.out, "result.json"), result)

    # Internal schema check; never hide a failure.
    try:
        import selfcheck

        report = selfcheck.validate(result, input_dir=args.input, allow_example=args.example)
        if not report.get("ok"):
            print("SELFCHECK_FAILED: %s" % report.get("errors", [])[:5])
    except Exception as exc:
        print("SELFCHECK_SKIPPED: %s" % exc)

    print("status=%s issues=%d citations=%d refs=%d out=%s" % (
        status, len(issues), len(cites), len(entries), args.out))
    return 0


def _count_by(items, key):
    out = {}
    for it in items:
        out[it.get(key, "")] = out.get(it.get(key, ""), 0) + 1
    return out


def _verdict(counts, n_refs, n_cites):
    if counts["critical"]:
        return "存在 %d 处必须修复的引用错误（悬空引用/同号），建议先处理 critical。" % counts["critical"]
    if counts["major"]:
        return "无致命错误，但有 %d 处需要人工确认的引用/著录问题。" % counts["major"]
    if counts["minor"]:
        return "引用与文献表基本对齐，剩余 %d 处格式细节可批量修正。" % counts["minor"]
    return "未发现可定位的引用/著录问题（%d 条文献、%d 处引用）。" % (n_refs, n_cites)


if __name__ == "__main__":
    sys.exit(main())
