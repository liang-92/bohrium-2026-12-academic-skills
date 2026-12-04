# -*- coding: utf-8 -*-
"""Step 1: index every input file into file:line units, numbers, units,
citations, figure/table captions and section hints.

Usage:
  python3 material_index.py --input /input --work /app/work --out /app/output

Writes work/materials.json (machine index), work/brief.md (reading brief),
and an early partial result.json so a deliverable always exists.
"""
import argparse
import json
import os
import re
import sys
from decimal import Decimal, InvalidOperation

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

# 小数点只认 "."：把逗号也当小数点会把 CSV 的 "22,32.4" 读成 2232，
# 让结果段的基线值全部变成"材料里没有的数值"。
NUM = re.compile(r"(?<![A-Za-z0-9_.])\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
UNIT = re.compile(
    r"\d+(?:\.\d+)?\s*(?:mg/mL|μg/mL|ug/mL|ng/mL|pg/mL|mg/L|g/L|mmol/L|"
    r"μmol/L|umol/L|mol/L|%|‰|mg|g|kg|μg|ug|ng|pg|mL|ml|μL|uL|L|mM|μM|uM|nM|"
    r"kDa|Da|bp|kb|nm|μm|um|mm|cm|m|s|min|h|d|wk|yr|°C|℃|K|Pa|"
    r"kPa|MPa|V|mV|mA|W|J|kJ|kcal|Hz|kHz|MHz|rpm|Gy|Sv|IU|U|copies|CFU|"
    r"log10|log2|例|人|名|次|周|天|月|年|小时)", re.I)
DOI = re.compile(r"10\.\d{4,9}/[^\s,;)\]】]+")
FIG_CAP = re.compile(r"^(?:Fig(?:ure)?\.?|图)\s*(\d+[A-Ca-c]?)[.:：\s]|"
                     r"^(?:Table|表)\s*(\d+[A-Ca-c]?)[.:：\s]", re.I)
HEAD = re.compile(r"^(?:#{1,4}\s+|\d+(?:\.\d+)*\s*[、.)]?\s*)(.{2,40})$")


def num_key(token):
    token = token.replace(",", "")
    try:
        d = Decimal(token)
        if d == d.to_integral_value():
            return str(int(d))
        return format(d.normalize(), "f")
    except (InvalidOperation, ValueError):
        return token


def role_of(rel, text):
    low = rel.lower()
    if re.search(r"(task\.md|readme|instruction|requirement|要求|指南)", low):
        return "requirements"
    if re.search(r"(ref|bib|citation|文献|参考文献)", low):
        return "reference"
    if re.search(r"(protocol|sop|流程|方案|method)", low):
        return "protocol"
    if re.search(r"(caption|figure|fig|table|图注|表注)", low):
        return "figure_table"
    if re.search(r"(data|dataset|measure|结果|记录|log|csv|tsv|xlsx)", low):
        return "data"
    if re.search(r"(draft|manuscript|paper|正文|原稿|草稿)", low):
        return "draft"
    return "other"


def split_lines(text):
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def show(obj):
    if isinstance(obj, float):
        return ("%.3f" % obj).rstrip("0").rstrip(".")
    return str(obj)


# fact patterns: (key, label, regex, group, value_template)
FACT_SPEC = [
    ("design", "设计", r"(单中心|多中心|随机(?:双盲|对照)?|非随机|前瞻性|回顾性|"
                      r"横断面|队列研究|病例对照|交叉设计|单臂|RCT|randomi[sz]ed|"
                      r"single-?cent(?:er|re)|multi-?cent(?:er|re)|"
                      r"cross-?sectional|case-?control|retrospective|prospective)", 1, None),
    ("sample", "样本量", r"(?:共|总计|纳入|入组|样本(?:量)?[为：:]?)\s*(\d{1,5})\s*"
                        r"(例|名|人|位|participants|patients|subjects|cases)", 1, None),
    ("groups", "分组", r"([^\n。；]{0,24}组\s*\d{1,4}\s*例[^\n。；]{0,24})", 1, None),
    ("duration", "疗程/随访", r"(\d{1,3})\s*(周|天|月|年|weeks?|days?|months?|years?)",
     1, None),
    ("dose", "剂量", r"(\d+(?:\.\d+)?)\s*(mg|g|μg|ug|ng|mL|ml|IU|U)\s*(?:/kg)?"
                    r"[^\n。；]{0,10}?(?:每日|每天|q\.?d\.?|bid|tid|qd)", 1, None),
    ("endpoint", "终点", r"(主要终点|次要终点|primary (?:end ?point|outcome)|"
                        r"secondary (?:end ?point|outcome))[^\n。；]{0,60}", 1, None),
    ("pvalue", "p 值", r"p\s*[=<>≤≥]\s*0?\.\d+", 0, None),
    ("ci", "置信区间", r"(?:95%\s*CI|95%\s*confidence interval)[^\n。；]{0,30}", 0, None),
    ("ethics", "伦理", r"((?:伦理|知情同意|ethics|IRB|consent)[^\n。；]{0,60})", 0, None),
    ("registration", "注册号", r"((?:ChiCTR|NCT|ISRCTN)[-:\s]*[A-Za-z0-9-]{4,})", 0, None),
]

FACT_ROLES = ("protocol", "data", "figure_table", "draft")


def extract_facts(index):
    """Pull the small set of facts a writer must not paraphrase wrongly.

    Only evidence-bearing roles are scanned: task requirements and reference
    titles routinely contain words like "cohort" or "ethics" and would turn
    into misleading "facts".
    """
    facts = {}
    for rel_file in index.get("files", []):
        rel = rel_file["rel"]
        if rel_file.get("role") not in FACT_ROLES:
            continue
        for i, line in enumerate(split_lines(rel_file["text"]), 1):
            for key, label, pattern, group, template in FACT_SPEC:
                for m in re.finditer(pattern, line, re.I):
                    if key in ("duration", "sample", "dose") and (m.lastindex or 0) >= 2:
                        val = "%s %s" % (m.group(1), m.group(2))
                    else:
                        val = m.group(group) if group else m.group(0)
                    val = re.sub(r"\s+", " ", val).strip(" ，,。;；")
                    if not val or len(val) > 120:
                        continue
                    bucket = facts.setdefault(key, {"label": label, "items": []})
                    if any(x["value"].lower() == val.lower() for x in bucket["items"]):
                        continue
                    if len(bucket["items"]) < 12:
                        bucket["items"].append({"value": val, "rel": rel, "line": i,
                                                "quote": line.strip()[:160]})
    return facts


def facts_md(facts, index):
    out = ["# 事实卡（写稿时逐条对齐，不得改写数值与限定）", ""]
    if not facts:
        out.append("- 未从材料提取到结构化事实；正文只写材料原句能支撑的内容。")
        return "\n".join(out)
    order = ["design", "sample", "groups", "duration", "dose", "endpoint",
             "pvalue", "ci", "ethics", "registration"]
    for key in order:
        if key not in facts:
            continue
        bucket = facts[key]
        out.append("## %s" % bucket["label"])
        for it in bucket["items"]:
            out.append("- `%s` — %s:%d" % (it["value"], it["rel"], it["line"]))
        out.append("")
    missing = [facts_k for facts_k in ("design", "sample", "duration")
               if facts_k not in facts]
    if missing:
        out += ["## 缺口", "",
                "- 未提取到：%s；正文不得臆造，写进 uncertainties"
                % "、".join({"design": "研究设计", "sample": "样本量",
                             "duration": "疗程/随访"}.get(m, m) for m in missing), ""]
    out += ["## 用法", "",
            "1. 方法段逐条覆盖“设计/样本/分组/疗程/剂量/终点/统计/伦理”。",
            "2. 结果段每个数值必须与事实卡一致；本卡没有的数值不写。",
            "3. p 值与置信区间照抄，不合并、不换算、不改写为“显著/不显著”以外的判断。",
            ""]
    return "\n".join(out)


def build(input_dir, work):
    case_path = common.find_case(input_dir)
    case = common.read_json(case_path, {}) if case_path else {}
    case_id = str(case.get("case_id") or case.get("id") or "unknown")

    files, number_index, unit_index, doi_list = [], {}, {}, []
    fig_caps, table_caps, headings, warnings = [], [], [], []
    total_chars = 0

    for path in common.list_text_files(input_dir):
        rel = common.rel_of(path, input_dir)
        text, note = common.read_text(path)
        if not text.strip():
            warnings.append("%s: %s" % (rel, note))
            continue
        role = role_of(rel, text)
        lines = split_lines(text)
        if len(text) > 120000:
            warnings.append("%s: 超过 120k 字符，索引仅保留前 120k" % rel)
            text, lines = text[:120000], split_lines(text[:120000])
        total_chars += len(text)
        files.append({"rel": rel, "role": role, "chars": len(text),
                      "line_count": len(lines), "text": text, "note": note})

        for i, line in enumerate(lines, 1):
            for m in NUM.finditer(line):
                key = num_key(m.group(0))
                number_index.setdefault(key, []).append(
                    {"rel": rel, "line": i, "quote": line.strip()[:220]})
            for m in UNIT.finditer(line):
                unit_index.setdefault(re.sub(r"\s+", "", m.group(0)).lower(),
                                      []).append({"rel": rel, "line": i})
            for m in DOI.finditer(line):
                doi_list.append({"doi": m.group(0), "rel": rel, "line": i})
            fm = FIG_CAP.search(line.strip())
            if fm:
                (fig_caps if re.match(r"(?:Fig|图)", line.strip(), re.I)
                 else table_caps).append({"id": (fm.group(1) or fm.group(2)),
                                          "rel": rel, "line": i,
                                          "caption": line.strip()[:200]})
            hm = HEAD.match(line.strip())
            if hm and len(hm.group(1)) <= 40 and not NUM.fullmatch(hm.group(1)):
                headings.append({"rel": rel, "line": i, "text": hm.group(1)})

    index = {
        "case_id": case_id,
        "case_path": case_path,
        "files": files,
        "number_index": number_index,
        "unit_index": unit_index,
        "dois": doi_list,
        "figures": fig_caps,
        "tables": table_caps,
        "headings": headings,
        "warnings": warnings,
        "stats": {"files": len(files), "chars": total_chars,
                  "numbers": len(number_index), "units": len(unit_index),
                  "dois": len(doi_list), "figures": len(fig_caps),
                  "tables": len(table_caps)},
    }
    common.write_json(os.path.join(work, "materials.json"), index)

    # human/machine brief
    by_role = {}
    for f in files:
        by_role.setdefault(f["role"], []).append(f["rel"])
    brief = ["# 材料索引简报", "",
             "- case_id: `%s`" % case_id,
             "- 文件: %d，字符: %d" % (len(files), total_chars),
             "- 图注: %d，表注: %d，DOI: %d" % (len(fig_caps), len(table_caps), len(doi_list)),
             "", "## 按角色", ""]
    for role, rels in sorted(by_role.items()):
        brief.append("- **%s**：%s" % (role, "、".join(rels)))
    brief += ["", "## 关键数值（出现次数 ≥2 或带单位）", ""]
    ranked = sorted(number_index.items(), key=lambda kv: -len(kv[1]))[:40]
    for key, occ in ranked:
        brief.append("- `%s` ×%d，首见 %s:%d — %s"
                     % (key, len(occ), occ[0]["rel"], occ[0]["line"],
                        occ[0]["quote"][:90]))
    if fig_caps or table_caps:
        brief += ["", "## 图表线索", ""]
        for f in fig_caps[:20]:
            brief.append("- Fig %s @ %s:%d — %s" % (f["id"], f["rel"], f["line"], f["caption"][:100]))
        for t in table_caps[:20]:
            brief.append("- Table %s @ %s:%d — %s" % (t["id"], t["rel"], t["line"], t["caption"][:100]))
    if warnings:
        brief += ["", "## 警告", ""] + ["- " + w for w in warnings]
    with open(os.path.join(work, "brief.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(brief))

    facts = extract_facts(index)
    index["facts"] = facts
    index["stats"]["facts"] = sum(len(v["items"]) for v in facts.values())
    common.write_json(os.path.join(work, "materials.json"), index)
    with open(os.path.join(work, "facts.md"), "w", encoding="utf-8") as fh:
        fh.write(facts_md(facts, index))

    return index, brief


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args(argv)
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    index, _ = build(args.input, args.work)
    stats = index["stats"]
    if not stats["files"]:
        # 输入目录里一个材料都没有：不是"等成稿"，而是根本无从判断
        early_status = "cannot_determine"
        early_reason = "输入目录 %s 中没有可读材料（0 文件），无法建立材料索引" % args.input
    else:
        early_status = "partial"
        early_reason = ("已完成材料索引（%d 文件 / %d 数值 / %d 图注）；等待成稿与核验"
                        % (stats["files"], stats["numbers"], stats["figures"]))
    case = common.read_json(index["case_path"], {}) if index.get("case_path") else {}
    case = case if isinstance(case, dict) else {}
    try:
        import assemble  # no cycle: assemble imports common/draft_check only
        fields = assemble.contract_fields(case)
    except Exception:  # noqa: BLE001 - contract mirror is best-effort at this stage
        fields = []
    rel_case = ""
    if index.get("case_path"):
        try:
            rel_case = os.path.relpath(index["case_path"], args.input).replace("\\", "/")
        except ValueError:
            rel_case = os.path.basename(index["case_path"])
        if rel_case.startswith(".."):
            rel_case = os.path.basename(index["case_path"])
    early = {
        "case_id": index["case_id"], "status": early_status,
        "status_reason": early_reason,
        "result": {"manuscript": {"title": "", "abstract": "", "sections": [],
                                  "figures": [], "tables": [], "references": []},
                   "argument_map": [], "evidence": [], "fact_check": {},
                   "limitations": []},
        "manuscript": {"title": "", "abstract": "", "sections": [],
                       "figures": [], "tables": [], "references": []},
        "argument_map": [], "evidence": [], "fact_check": {}, "limitations": [],
        "uncertainties": [{"item": "成稿待写",
                           "why": "当前只是材料索引快照，manuscript 为空，内容类字段写 null",
                           "next": "把成稿写到 work/manuscript.md 后重跑 run.py"}],
        "checks": {"material_index": True, "manuscript": False},
        "contract_coverage": {"declared": fields, "mapped": {}, "missing": fields},
        "output_contract": {f: None for f in fields},
        "EXAMPLE": False,
        "provenance": {"inputs": [rel_case] if rel_case else [],
                       "input_root": os.path.basename(os.path.normpath(args.input)) or "input",
                       "scripts": ["scripts/material_index.py"]},
    }
    common.write_json(os.path.join(args.out, "result.json"), early)
    print("INDEX_OK files=%d numbers=%d units=%d figures=%d tables=%d dois=%d facts=%d"
          % (index["stats"]["files"], index["stats"]["numbers"],
             index["stats"]["units"], index["stats"]["figures"],
             index["stats"]["tables"], index["stats"]["dois"],
             index["stats"].get("facts", 0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
