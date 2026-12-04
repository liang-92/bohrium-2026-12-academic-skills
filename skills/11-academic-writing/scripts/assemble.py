# -*- coding: utf-8 -*-
"""Step 5: assemble result.json from manuscript/argument/fact_check.

Usage:
  python3 assemble.py --case /input/case.json --work /app/work --out /app/output

Writes result.json, manuscript.md (editable full text) and fact-check.md.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import draft_check  # noqa: E402

ALIASES = {
    "manuscript": "manuscript", "article": "manuscript", "paper": "manuscript",
    "title": "manuscript.title", "abstract": "manuscript.abstract",
    "sections": "manuscript.sections", "figures": "manuscript.figures",
    "tables": "manuscript.tables", "references": "manuscript.references",
    "text": "manuscript_text", "final_text": "manuscript_text",
    "manuscript_text": "manuscript_text", "paper_text": "manuscript_text",
    "article_text": "manuscript_text", "result.text": "manuscript_text",
    "manuscript_markdown": "manuscript_text", "markdown": "manuscript_text",
    "review": "review_md", "self_review": "review_md", "result.review": "review_md",
    "argument_map": "argument_map", "claims": "argument_map",
    "evidence": "evidence", "sources": "evidence",
    "fact_check": "fact_check", "checks": "checks",
    "limitations": "limitations", "uncertainties": "uncertainties",
    "status": "status", "status_reason": "status_reason", "case_id": "case_id",
    "task": "task", "task_description": "task", "instruction": "task",
    "result": "result",
}


def read_task(input_dir):
    """Return the original task text, if the harness provided one."""
    for name in ("task.md", "TASK.md", "instruction.md"):
        path = os.path.join(input_dir, name)
        if os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read()
    return ""


def contract_fields(case):
    """Collect declared output fields from any plausible contract shape.

    Handles: {output_contract: {fields: [...]}}, {output_contract: [...]},
    {output_contract: "a,b"}, [[{name: ...}]], {required_fields: ...},
    {output: {schema: {required: [...]}}}.
    """
    found = []

    def find(node, depth=0):
        if depth > 8:
            return
        if isinstance(node, dict):
            for k, v in node.items():
                lk = str(k).lower()
                if lk in ("output_contract", "output_schema", "contract",
                          "required_fields", "output_fields", "expected_fields"):
                    found.append(v)
                find(v, depth + 1)
        elif isinstance(node, list):
            for v in node:
                find(v, depth + 1)

    find(case)
    names = []
    for obj in found:
        items = []
        if isinstance(obj, dict):
            for key in ("fields", "required", "properties", "keys", "items"):
                if isinstance(obj.get(key), list):
                    items = obj[key]
                    break
                if isinstance(obj.get(key), dict):
                    items = list(obj[key].keys())
                    break
                if isinstance(obj.get(key), str):
                    items = re.split(r"[,;\s]+", obj[key])
                    break
            if not items:
                items = [k for k in obj.keys()
                         if k not in ("description", "notes", "version")]
        elif isinstance(obj, list):
            items = obj
        elif isinstance(obj, str):
            items = re.split(r"[,;\s]+", obj)
        for it in items:
            if isinstance(it, str):
                names.append(it.strip())
            elif isinstance(it, dict):
                n = it.get("name") or it.get("field") or it.get("key") or it.get("id")
                if isinstance(n, str):
                    names.append(n.strip())
    seen, out = set(), []
    for n in names:
        if n and n not in seen and not n.startswith("#"):
            seen.add(n)
            out.append(n)
    return out


def find_case_id(case):
    """Case id may live at top level or inside case_info/task/meta."""
    if not isinstance(case, dict):
        return ""
    for key in ("case_id", "id", "task_id", "challenge_id"):
        v = case.get(key)
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v).strip()
    for key in ("case_info", "case", "task", "meta", "metadata", "info"):
        sub = case.get(key)
        if isinstance(sub, dict):
            got = find_case_id(sub)
            if got:
                return got
    return ""



def resolve(payload, path):
    cur = payload
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None, False
    return cur, True


def manuscript_md(ms):
    out = ["# %s" % (ms.get("title") or "Manuscript"), ""]
    if ms.get("abstract"):
        out += ["## Abstract", "", ms["abstract"], ""]
    for s in ms.get("sections") or []:
        out += ["## %s" % s.get("heading", ""), ""]
        for p in s.get("paragraphs") or []:
            out += [p, ""]
    figs = ms.get("figures") or []
    if figs:
        out += ["## Figures", ""]
        for f in figs:
            out.append(_caption_line("figures", f))
        out.append("")
    tabs = ms.get("tables") or []
    if tabs:
        out += ["## Tables", ""]
        for t in tabs:
            out.append(_caption_line("tables", t))
        out.append("")
    refs = ms.get("references") or []
    if refs:
        out += ["## References", ""]
        for r in refs:
            bits = [r.get("authors", ""), str(r.get("year", "")), r.get("title", ""),
                    r.get("journal", ""), r.get("doi", "")]
            out.append("%s %s" % (r.get("id", ""),
                                  ". ".join([b for b in bits if b])))
        out.append("")
    return "\n".join(out)


def review_md(ms, claims, evidence, fact, mats, status):
    out = ["# 交稿复核", "",
           "- status: `%s`" % status,
           "- 字数: %s" % (fact.get("counts") or {}).get("words"),
           "- issues: %d（critical %d / major %d）" % (
               len(fact.get("issues") or []),
               len([i for i in fact.get("issues") or [] if i.get("severity") == "critical"]),
               len([i for i in fact.get("issues") or [] if i.get("severity") == "major"])),
           "", "## 章节字数", "", "| 章节 | 字符 |", "|---|---|"]
    for s in ms.get("sections") or []:
        body = "\n".join(s.get("paragraphs") or [])
        out.append("| %s | %d |" % (s.get("heading", ""), len(body)))
    out += ["", "## 论证覆盖", "",
            "| 状态 | 数量 |", "|---|---|"]
    for st in ("supported", "weak", "unsupported"):
        out.append("| %s | %d |" % (st, len([c for c in claims if c.get("status") == st])))
    out += ["", "## 证据", "",
            "- evidence 条数: %d" % len(evidence),
            "- 带 quote: %d" % len([e for e in evidence if str(e.get("quote") or "").strip()]),
            "- 带 location: %d" % len([e for e in evidence if str(e.get("location") or "").strip()]),
            "", "## 引用矩阵", "", "| id | 正文出现次数 |", "|---|---|"]
    text = "\n".join([ms.get("abstract", "")] +
                     ["\n".join(s.get("paragraphs") or []) for s in ms.get("sections") or []])
    for i, r in enumerate(ms.get("references") or [], 1):
        rid = draft_check.ref_id(r, i)
        n = len(re.findall(r"\[%s\]" % re.escape(rid), text))
        out.append("| %s | %d |" % (rid, n))
    out += ["", "## 数值出处（前 40 条）", "",
            "| 数值 | 材料位置 | 状态 |", "|---|---|---|"]
    numbers_idx = (mats or {}).get("number_index") or {}
    material_rels = {f["rel"] for f in (mats or {}).get("files", [])
                     if f.get("role") in ("protocol", "data", "reference",
                                          "figure_table", "draft")}
    seen = set()
    prose = "\n".join(p for s in ms.get("sections") or []
                      for p in (s.get("paragraphs") or []))
    for key, raw, _ in draft_check.iter_significant(
            draft_check.clean_for_numbers(prose)):
        if raw in seen:
            continue
        seen.add(raw)
        occ = numbers_idx.get(key) or []
        if occ:
            pick = next((o for o in occ if o.get("rel") in material_rels), occ[0])
            out.append("| %s | %s:%s | sourced |" % (
                raw, pick.get("rel"), pick.get("line")))
        else:
            out.append("| %s | — | UNSOURCED |" % raw)
        if len(seen) >= 40:
            break
    return "\n".join(out)


def case_refs(case_path, input_root, example=False):
    """Provenance inputs as paths relative to the input root, never machine paths."""
    if example or not case_path or not os.path.isfile(case_path):
        return []
    try:
        rel = os.path.relpath(os.path.abspath(case_path),
                              os.path.abspath(input_root or "."))
    except ValueError:
        return [os.path.basename(case_path)]
    if rel.startswith(".."):
        return [os.path.basename(case_path)]
    refs = [rel.replace("\\", "/")]
    # 除 case.json 外，把 task.md 与 materials 下的实际输入也列成相对路径，
    # 方便复核“这份稿用了哪些材料”，同时不泄露本机绝对路径。
    root = os.path.abspath(input_root or ".")
    for sub in ("task.md", "TASK.md"):
        p = os.path.join(root, sub)
        if os.path.isfile(p):
            refs.append(sub)
            break
    mat = os.path.join(root, "materials")
    if os.path.isdir(mat):
        for cur, _dirs, files in os.walk(mat):
            for name in sorted(files):
                relp = os.path.relpath(os.path.join(cur, name), root).replace("\\", "/")
                if relp not in refs:
                    refs.append(relp)
                if len(refs) >= 30:
                    break
            if len(refs) >= 30:
                break
    return refs


def root_label(path):
    """Logical name of a root ("input"/"work"/"output"), not a machine path."""
    base = os.path.basename(os.path.normpath(path or ""))
    return base or "input"


def _caption_line(kind, item):
    """'Table 1. caption' once; never '**1.** Table 1. caption'."""
    label = str(item.get("id") or item.get("label") or "").strip()
    caption = str(item.get("caption") or "").strip()
    word = "Table" if kind == "tables" else "Fig."
    m = re.match(r"^((?:Table|Fig(?:ure)?\.?)\s*\d+)[.:]?\s*", caption, re.I)
    if m:
        return "**%s.** %s" % (m.group(1), caption[m.end():])
    if label:
        return "**%s %s.** %s" % (word, label, caption)
    return caption


def mirror_contract(payload, case):
    """Map every declared output_contract field into payload["output_contract"]."""
    fields = contract_fields(case)
    out, coverage = {}, {"declared": fields, "mapped": {}, "missing": []}
    for f in fields:
        target = ALIASES.get(f, f)
        val, ok = resolve(payload, target)
        if not (ok and val is not None):
            # 双语/结构化字段常直接叫 title_en、abstract_en、keywords；先落到稿件对象，
            # 再退到 result 与顶层，避免契约里出现一个能取到却映射成 null 的字段。
            for cand in ("manuscript." + f, "result." + f, f):
                val, ok = resolve(payload, cand)
                if ok and val is not None:
                    target = cand
                    break
        if ok and val is not None:
            out[f] = val
            coverage["mapped"][f] = target
        else:
            out[f] = None
            coverage["missing"].append(f)
    payload["output_contract"] = out
    payload["contract_coverage"] = coverage
    return coverage


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input", default="/input", help="input root, used for provenance")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--example", action="store_true")
    ap.add_argument("--refs-only", action="store_true",
                    help="task asks only for reference formatting: no body required")
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    task = read_task(args.input)

    mats = common.read_json(os.path.join(args.work, "materials.json"), {}) or {}
    mats = mats if isinstance(mats, dict) else {}
    outl = common.read_json(os.path.join(args.work, "outline.json"), {}) or {}
    outl = outl if isinstance(outl, dict) else {}
    ms = common.normalize_manuscript(
        common.read_json(os.path.join(args.work, "manuscript.json"), {}) or {})
    arg = common.read_json(os.path.join(args.work, "argument.json"), {}) or {}
    arg = arg if isinstance(arg, dict) else {}
    meta = common.read_json(os.path.join(args.work, "task_meta.json"), {}) or {}
    meta = meta if isinstance(meta, dict) else {}
    targets = meta.get("target_sections") or []
    case = common.read_json(args.case, {}) if os.path.isfile(args.case) else {}
    case = case if isinstance(case, dict) else {}
    case_id = str(ms.get("case_id") or find_case_id(case)
                  or case.get("case_id") or case.get("id")
                  or mats.get("case_id") or "unknown")

    refusal = common.read_json(os.path.join(args.work, "refusal.json"), {}) or {}
    refusal = refusal if isinstance(refusal, dict) else {}
    if refusal.get("reason"):
        empty_ms = {"title": "", "abstract": "", "sections": [], "figures": [],
                    "tables": [], "references": [], "limitations": []}
        fields = contract_fields(case)
        payload = {
            "case_id": case_id, "status": "refused",
            "status_reason": str(refusal["reason"]),
            "task": task,
            "result": {"manuscript": empty_ms, "argument_map": [],
                       "evidence": [], "fact_check": {}, "limitations": []},
            "manuscript": empty_ms, "argument_map": [], "evidence": [],
            "fact_check": {}, "limitations": [],
            "uncertainties": [{"item": "请求被拒绝", "why": str(refusal["reason"]),
                               "next": "改为只使用材料重写，或补充合规材料"}],
            "checks": {"refused": True}, "counts": {},
            "contract_coverage": {"declared": fields, "mapped": {},
                                  "missing": fields},
            "output_contract": {f: None for f in fields},
            "provenance": {"inputs": case_refs(args.case, args.input, args.example),
                           "input_root": root_label(args.input),
                           "scripts": ["scripts/assemble.py"]},
            "EXAMPLE": bool(args.example),
        }
        common.write_json(os.path.join(args.out, "result.json"), payload)
        print("ASSEMBLE refused: %s" % refusal["reason"])
        return 0

    refs_fmt = common.read_json(os.path.join(args.work, "references.json"), {}) or {}
    ref_rows = refs_fmt.get("entries") or []
    if args.refs_only and ref_rows:
        # "统一参考文献格式" case: a body is not requested, so absence of sections
        # must not degrade to cannot_determine. Deliver the reformatted list only.
        formatted = [str(r.get("formatted") or "") for r in ref_rows]
        refs = ms.get("references") or [
            {k: r.get(k) for k in ("id", "authors", "year", "title", "journal",
                                   "volume", "issue", "pages", "doi", "raw")}
            for r in ref_rows]
        ms_refs = dict(ms)
        ms_refs["references"] = refs
        issues = refs_fmt.get("issues") or []
        status = "partial" if issues else "success"
        reason = ("仅完成参考文献格式统一（%d 条，%s），任务未要求正文"
                  % (len(formatted), refs_fmt.get("style") or "auto"))
        if issues:
            reason += "；%d 条存在字段丢失，见 fact-check/references" % len(issues)
        payload = {
            "case_id": case_id, "status": status, "status_reason": reason,
            "task": task,
            "task_type": "reference_format",
            "result": {"manuscript": ms_refs, "argument_map": [], "evidence": [],
                       "fact_check": {}, "limitations": [],
                       "references_formatted": formatted,
                       "references_style": refs_fmt.get("style")},
            "manuscript": ms_refs, "manuscript_text": "",
            "argument_map": [], "evidence": [], "fact_check": {},
            "limitations": [], "references_formatted": formatted,
            "references_style": refs_fmt.get("style"),
            "uncertainties": [u for u in [
                {"item": "文献字段缺失",
                 "why": "换格式后仍有字段为空（%s）" % "、".join(
                     sorted({m for r in ref_rows for m in (r.get("missing_fields") or [])})),
                 "next": "按原文补齐或标注无法取得"}
                if any(r.get("missing_fields") for r in ref_rows) else None] if u],
            "checks": {"references_only": True, "references_found": True,
                       "references_formatted": all(formatted)},
            "counts": {"references": len(formatted)},
            "provenance": {"inputs": case_refs(args.case, args.input, args.example),
                           "input_root": "input" if args.example else root_label(args.input),
                           "work": ["work/references.json"],
                           "scripts": ["scripts/refstyle.py", "scripts/assemble.py"]},
            "EXAMPLE": bool(args.example),
        }
        coverage = mirror_contract(payload, case)
        if coverage["missing"] and payload["status"] == "success":
            payload["status"] = "partial"
            payload["status_reason"] = ("output_contract 有字段无法映射：%s"
                                        % coverage["missing"])
        payload["checks"]["contract_full"] = not coverage["missing"]
        common.write_json(os.path.join(args.out, "result.json"), payload)
        with open(os.path.join(args.out, "references.md"), "w", encoding="utf-8") as fh:
            fh.write("# 参考文献（%s）\n\n" % (refs_fmt.get("style") or ""))
            for row in ref_rows:
                fh.write("- %s\n" % row.get("formatted"))
        print("ASSEMBLE refs-only | %d entries style=%s issues=%d"
              % (len(formatted), refs_fmt.get("style"), len(issues)))
        return 0

    if not ms.get("sections") and not (targets == ["abstract"] and
                                       str(ms.get("abstract") or "").strip()):
        fields = contract_fields(case)
        result = {
            "case_id": case_id, "status": "cannot_determine",
            "status_reason": "未找到 manuscript.json 或章节为空；材料索引与骨架已保存，未臆造正文",
            "task": task,
            "result": {"manuscript": ms, "argument_map": [], "evidence": [],
                       "fact_check": {}, "limitations": []},
            "manuscript": ms, "argument_map": [], "evidence": [],
            "fact_check": {}, "limitations": [],
            "uncertainties": [{"item": "成稿缺失",
                               "why": "work/manuscript.json 无 sections，且未发现 "
                                      "work/manuscript.md；按材料重写前不输出正文",
                               "next": "把成稿写成 work/manuscript.md（推荐）或 "
                                       "work/manuscript.json 后重跑 run.py"}],
            "checks": {"material_index": bool(mats), "manuscript": False},
            "contract_coverage": {"declared": fields, "mapped": {}, "missing": fields},
            "output_contract": {f: None for f in fields},
            "EXAMPLE": bool(args.example),
            "provenance": {"inputs": case_refs(args.case, args.input, args.example),
                           "input_root": root_label(args.input),
                           "scripts": ["scripts/material_index.py", "scripts/outline.py"]},
        }
        common.write_json(os.path.join(args.out, "result.json"), result)
        print("ASSEMBLE cannot_determine: no manuscript")
        return 0

    fact = common.read_json(os.path.join(args.work, "fact_check.json"), None)
    if not isinstance(fact, dict):
        fact = draft_check.check(ms, arg, mats, outl, targets=targets)
        common.write_json(os.path.join(args.work, "fact_check.json"), fact)

    claims = arg.get("argument_map") or []
    evidence = arg.get("evidence") or []
    limitations = ms.get("limitations") or arg.get("limitations") or []
    uncertainties = list(arg.get("uncertainties") or [])
    if not mats:
        uncertainties.append({"item": "材料索引缺失", "why": "未运行 material_index.py",
                              "next": "先跑脚本再成稿"})
    if any(not str(e.get("quote") or "").strip() for e in evidence):
        uncertainties.append({"item": "部分 evidence 缺 quote",
                              "why": "无法逐字回查来源", "next": "补 quote 或标 needs_confirm"})
    _counts = fact.get("counts") or {}
    if not _counts.get("figures"):
        uncertainties.append({"item": "材料未提供图",
                              "why": "正文没有可引用的图，图注与编号无法核对",
                              "next": "拿到图后补图注、编号并在结果段引用"})
    _refs = len(ms.get("references") or [])
    if _refs < 3:
        uncertainties.append({"item": "参考文献仅 %d 条" % _refs,
                              "why": "引言与讨论的文献支撑面窄于常见期刊要求",
                              "next": "补到期刊常规引用量，或把结论限定在现有文献范围内"})

    checks = dict(fact.get("checks") or {})
    checks["manuscript_title"] = bool(ms.get("title"))
    checks["sections_count"] = (len(ms.get("sections") or []) +
                                (1 if str(ms.get("abstract") or "").strip() else 0)) >= (
                                    1 if targets else 3)
    checks["fact_check_all_pass"] = bool(fact.get("all_pass"))
    counts = {"sections": len(ms.get("sections") or []),
              "references": len(ms.get("references") or []),
              "claims": len(claims), "evidence": len(evidence)}
    counts.update(fact.get("counts") or {})
    checks["counts"] = counts

    status, reason = "success", ""
    has_body = bool(ms.get("sections")) or (
        targets == ["abstract"] and str(ms.get("abstract") or "").strip())
    if not fact.get("all_pass"):
        status = "partial"
        crit = [i for i in fact.get("issues") or [] if i["severity"] == "critical"]
        major = [i for i in fact.get("issues") or [] if i["severity"] == "major"]
        reason = "事实核验未全通过：critical %d、major %d（见 fact_check.issues）" \
                 % (len(crit), len(major))
    elif not (ms.get("title") and has_body):
        status = "partial"
        reason = "稿件结构不完整（缺标题或章节）"
    else:
        reason = ("完成 %d 节稿件、%d 条参考文献、%d 条论断映射；事实核验全通过"
                  % (len(ms.get("sections") or []), len(ms.get("references") or []),
                     len(claims)))

    result_obj = {"manuscript": ms, "argument_map": claims, "evidence": evidence,
                  "fact_check": fact, "limitations": limitations}
    ms_text = manuscript_md(ms)
    # 引用格式：refstyle.py 的结果随稿一起交付，供"只要求引用/格式"的任务直接取用。
    refs_fmt = common.read_json(os.path.join(args.work, "references.json"), {}) or {}
    ref_entries = refs_fmt.get("entries") or []
    if ref_entries:
        result_obj["references_formatted"] = [r.get("formatted") for r in ref_entries]
        result_obj["references_style"] = refs_fmt.get("style")
    payload = {
        "case_id": case_id, "status": status, "status_reason": reason,
        "task": task,
        "result": result_obj,
        "manuscript": ms, "manuscript_text": ms_text,
        "argument_map": claims, "evidence": evidence,
        "fact_check": fact, "limitations": limitations,
        "uncertainties": uncertainties, "checks": checks,
        "counts": counts,
        "provenance": {
            "inputs": case_refs(args.case, args.input, args.example),
            "input_root": "input" if args.example else root_label(args.input),
            "work": ["work/materials.json", "work/outline.json",
                     "work/manuscript.json", "work/argument.json",
                     "work/fact_check.json", "work/style.json",
                     "work/references.json"],
            "scripts": ["scripts/run.py", "scripts/material_index.py",
                        "scripts/outline.py", "scripts/md2json.py",
                        "scripts/draft_check.py", "scripts/style_lint.py",
                        "scripts/refstyle.py", "scripts/assemble.py",
                        "scripts/selfcheck.py"],
            "checker_version": "grounded-1.0",
        },
        "EXAMPLE": bool(args.example),
    }
    review_text = review_md(ms, claims, evidence, fact, mats, status)
    payload["review_md"] = review_text
    payload["task_type"] = meta.get("task_type") or "full"
    payload["target_sections"] = targets
    # review 与 review_md 同源：契约只写 "review" 时不能落一个空串。
    payload["review"] = review_text

    coverage = mirror_contract(payload, case)
    if coverage["missing"] and status == "success":
        payload["status"] = "partial"
        payload["status_reason"] = ("output_contract 有字段无法映射：%s"
                                    % coverage["missing"])
        checks["contract_full"] = False
    elif coverage["declared"]:
        checks["contract_full"] = not coverage["missing"]

    common.write_json(os.path.join(args.out, "result.json"), payload)
    with open(os.path.join(args.out, "manuscript.md"), "w", encoding="utf-8") as fh:
        fh.write(ms_text)
    with open(os.path.join(args.out, "review.md"), "w", encoding="utf-8") as fh:
        fh.write(review_text)
    if ref_entries:
        with open(os.path.join(args.out, "references.md"), "w", encoding="utf-8") as fh:
            fh.write("# 参考文献（%s）\n\n" % (refs_fmt.get("style") or ""))
            for row in ref_entries:
                fh.write("- %s\n" % row.get("formatted"))
            if refs_fmt.get("issues"):
                fh.write("\n## 待人工确认\n\n")
                for issue in refs_fmt["issues"]:
                    fh.write("- [%s] 字段丢失：%s\n" % (issue.get("id"),
                                                       "、".join(issue.get("lost") or [])))
    with open(os.path.join(args.out, "fact-check.md"), "w", encoding="utf-8") as fh:
        fh.write("# 事实核验\n\n")
        fh.write("- all_pass: %s\n- words: %s\n\n"
                 % (fact.get("all_pass"), (fact.get("counts") or {}).get("words")))
        fh.write("| severity | code | location | detail | fix |\n")
        fh.write("|---|---|---|---|---|\n")
        for i in fact.get("issues") or []:
            fh.write("| %s | %s | %s | %s | %s |\n" % (
                i.get("severity"), i.get("code"), str(i.get("location")).replace("|", "\\|"),
                str(i.get("detail")).replace("|", "\\|"),
                str(i.get("fix")).replace("|", "\\|")))

    print("ASSEMBLE %s | sections=%d refs=%d claims=%d evidence=%d issues=%d"
          % (payload["status"], len(ms.get("sections") or []),
             len(ms.get("references") or []), len(claims), len(evidence),
             len(fact.get("issues") or [])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
