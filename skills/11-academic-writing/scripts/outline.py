# -*- coding: utf-8 -*-
"""Step 2: derive the required section contract and an argument skeleton
(problem -> gap -> method -> results -> significance -> limitation) before
writing any sentence.

Usage:
  python3 outline.py --input /input --work /app/work

Writes work/outline.json, work/writing_template.json and work/writing-plan.md.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

CANON = {
    "abstract": ["摘要", "abstract"],
    "introduction": ["引言", "前言", "introduction", "background"],
    "methods": ["材料与方法", "方法与材料", "实验方法", "方法", "methods",
                "materials and methods", "experimental"],
    "results": ["结果", "results"],
    "discussion": ["讨论", "discussion"],
    "conclusion": ["结论", "conclusions", "conclusion"],
    "references": ["参考文献", "references", "reference list"],
}
CN_NAME = {"abstract": "摘要", "introduction": "引言", "methods": "材料与方法",
           "results": "结果", "discussion": "讨论", "conclusion": "结论",
           "references": "参考文献"}

NODE_SPEC = [
    ("problem", "introduction", "研究问题：该领域要解决什么实际问题", "statement"),
    ("gap", "introduction", "研究缺口：已有工作缺了什么、本文补什么", "citation"),
    ("method", "methods", "方法：用什么设计/材料/步骤回答该问题", "method_step"),
    ("result", "results", "结果：最关键的一个可量化发现", "number"),
    ("significance", "discussion", "意义：结果相对缺口的推进", "statement"),
    ("limitation", "discussion", "局限：具体失效场景与适用范围", "statement"),
]


def read_task(input_dir):
    for name in ("task.md", "TASK.md", "instructions.md"):
        p = os.path.join(input_dir, name)
        if os.path.isfile(p):
            return common.read_text(p)[0]
    for path in common.list_text_files(input_dir):
        rel = common.rel_of(path, input_dir)
        if "task" in rel.lower() or "要求" in rel:
            return common.read_text(path)[0]
    # fallback: long string fields inside case*.json (task/prompt/requirements)
    for name in sorted(os.listdir(input_dir)):
        if not (name.startswith("case") and name.endswith(".json")):
            continue
        data = common.read_json(os.path.join(input_dir, name), {}) or {}
        found = []

        def walk(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    if isinstance(v, str) and len(v) >= 40 and \
                            re.search(r"章节|摘要|方法|结果|讨论|section|abstract|"
                                      r"method|result|discussion", v, re.I):
                        found.append(v)
                    else:
                        walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)

        walk(data)
        if found:
            return "\n\n".join(found[:20])
    return ""


def detect_sections(task_text):
    low = task_text.lower()
    found = []
    for canon, names in CANON.items():
        if any(n.lower() in low for n in names):
            found.append(canon)
    if not found:
        return ["abstract", "introduction", "methods", "results", "discussion",
                "conclusion", "references"]
    if "references" not in found:
        found.append("references")
    # 任务只说“写一篇论文/文章/报告”，除参考文献外没点名任何章节：
    # 按默认 IMRaD 给骨架；否则会出现“required_sections 只有 references”，
    # 模型没有正文骨架可写。纯“统一参考文献格式”不会命中写论文的动词。
    content = [s for s in found if s != "references"]
    if not content and re.search(
            r"(?:写|撰写|起草|生成|完成|组织)[^。；\n]{0,16}"
            r"(?:论文|文章|正文|初稿|稿件|报告|paper|manuscript|article)", task_text, re.I):
        found = ["abstract", "introduction", "methods", "results", "discussion",
                 "conclusion", "references"]
    order = ["abstract", "introduction", "methods", "results", "discussion",
             "conclusion", "references"]
    return [s for s in order if s in found]


def detect_constraints(task_text):
    out = {}
    m = re.search(r"(\d+)\s*[-–~至]\s*(\d+)\s*(字|词|words?)", task_text, re.I)
    if m:
        out["word_range"] = {"min": int(m.group(1)), "max": int(m.group(2)),
                             "unit": m.group(3)}
    m = re.search(r"(?:不超过|最多|within|no more than)\s*(\d+)\s*(字|词|words?)",
                  task_text, re.I)
    if m:
        out["word_max"] = {"max": int(m.group(1)), "unit": m.group(2)}
    for style in ("GB/T 7714", "APA", "MLA", "Vancouver", "Chicago", "顺序编码",
                  "numeric", "author-year"):
        if style.lower() in task_text.lower():
            out["citation_style"] = style
            break
    if re.search(r"英文|English", task_text, re.I):
        out["language"] = "en"
    elif re.search(r"中文|Chinese", task_text, re.I):
        out["language"] = "zh"
    for genre in ("期刊论文", "学位论文", "综述", "基金", "proposal", "manuscript",
                  "article", "thesis", "review", "report"):
        if genre.lower() in task_text.lower():
            out["genre"] = genre
            break
    if re.search(r"(不要|不得|不需要).{0,12}(局限|limitation)", task_text):
        out["skip_limitations"] = True
    if re.search(r"伦理|ethics|知情同意|consent", task_text, re.I):
        out["needs_ethics"] = True
    return out


SHARE = {"abstract": 0.09, "introduction": 0.21, "methods": 0.24,
         "results": 0.21, "discussion": 0.20, "conclusion": 0.05}
MIN_PARA = {"abstract": 1, "introduction": 2, "methods": 3, "results": 2,
            "discussion": 2, "conclusion": 1}


def section_budget(sections, cons):
    """Split the task word range across sections so none is starved."""
    total = None
    rng = cons.get("word_range")
    if isinstance(rng, dict) and rng.get("max"):
        total = int((int(rng.get("min") or rng["max"]) + int(rng["max"])) / 2)
    elif isinstance(cons.get("word_max"), dict) and cons["word_max"].get("max"):
        total = int(int(cons["word_max"]["max"]) * 0.85)
    content = [s for s in sections if s in SHARE]
    if not total or not content:
        return {}
    share_sum = sum(SHARE[s] for s in content)
    budget = {}
    for s in content:
        target = int(total * SHARE[s] / share_sum)
        budget[s] = {"target": target, "min": int(target * 0.6),
                     "max": int(target * 1.6),
                     "min_paragraphs": MIN_PARA.get(s, 1)}
    budget["_total"] = {"target": total, "unit": (rng or cons.get("word_max") or {}).get("unit", "字")}
    return budget


def write_skeleton(outline, work):
    """Write a clearly-marked prose skeleton, never pretending it is a draft.

    The goal is to remove the blank-page step: headings, section duties and the
    six argument nodes are laid out in Markdown so the model can fill paragraphs
    instead of hand-building JSON.  Existing work/manuscript.md is never
    overwritten.
    """
    path = os.path.join(work, "manuscript.md")
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        return ""
    sections = [s for s in (outline.get("required_sections") or [])
                if s != "references"]
    lines = ["# [待定标题：按材料主题命名]", "",
             "> 本文件是 outline 生成的写作骨架，方括号内容必须替换；不得把占位句当结果提交。", ""]
    for sec in sections:
        heading = CN_NAME.get(sec, sec.title())
        lines += ["## %s" % heading, ""]
        if sec == "abstract":
            lines.append("【待写】目的、方法、主要结果（含关键数值）、结论；数值必须与正文一致。")
        else:
            duties = [n.get("claim") for n in (outline.get("nodes") or [])
                      if n.get("section") == sec and n.get("claim")]
            duty = "；".join(duties) if duties else "按本节职责补写"
            lines.append("【待写】%s。只使用 /input 材料中的数值、文献与图表；材料没有的写进 uncertainties，不补造。" % duty)
        lines.append("")
    if "references" in (outline.get("required_sections") or []):
        lines += ["## 参考文献", "", "【待补】只列材料中实际出现的条目；没有条目就保留本行并在 uncertainties 说明。", ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--min-results", type=int, default=1)
    ap.add_argument("--draft-from-outline", action="store_true",
                    help="also write a clearly-marked work/manuscript.md skeleton")
    args = ap.parse_args(argv)
    os.makedirs(args.work, exist_ok=True)
    mats = common.read_json(os.path.join(args.work, "materials.json"), {}) or {}
    task = read_task(args.input)
    sections = detect_sections(task)
    cons = detect_constraints(task)
    stats = mats.get("stats", {})

    nodes, gaps = [], []
    for cid, (kind, section, template, ev) in enumerate(NODE_SPEC, 1):
        node = {"claim_id": "C%d" % cid, "kind": kind, "section": section,
                "claim": template, "evidence_type": ev, "support": [],
                "status": "unsupported"}
        nodes.append(node)
        if ev == "number" and stats.get("numbers", 0) == 0:
            gaps.append("结果节点缺可引用数值：材料里没有抽取到数字")
        if ev == "citation" and (stats.get("dois", 0) == 0 and not mats.get("headings")):
            gaps.append("缺口/引言节点缺文献：材料里没有参考文献条目")
        if ev == "method_step" and not any(
                f.get("role") in ("protocol", "data") for f in mats.get("files", [])):
            gaps.append("方法节点缺步骤材料：未识别到 protocol/data 文件，需在正文标'材料未提供'")

    if "limitation" not in [n["kind"] for n in nodes]:
        nodes.append({"claim_id": "C%d" % (len(nodes) + 1), "kind": "limitation",
                      "section": "discussion", "claim": "局限：具体失效场景与适用范围",
                      "evidence_type": "statement", "support": [],
                      "status": "unsupported"})

    if stats.get("figures", 0) == 0 and stats.get("tables", 0) == 0:
        gaps.append("材料未提供图/表：正文不得自造图表编号，除非任务要求自行作图")

    content_sections = [s for s in sections if s != "references"]
    template = {"title": "", "abstract": "",
                "sections": [{"heading": CN_NAME.get(s, s).title(), "paragraphs": []}
                             for s in content_sections],
                "figures": [], "tables": [], "references": []}

    outline = {
        "case_id": mats.get("case_id", "unknown"),
        "task_excerpt": task[:2500],
        "required_sections": sections,
        "constraints": cons,
        "nodes": nodes,
        "gaps": gaps,
        "section_budget": section_budget(sections, cons),
        "material_stats": stats,
        "writing_order": ["title", "argument_map", "sections", "figures",
                          "tables", "references", "evidence", "fact_check"],
    }
    common.write_json(os.path.join(args.work, "outline.json"), outline)
    common.write_json(os.path.join(args.work, "writing_template.json"), template)
    if args.draft_from_outline:
        skel = write_skeleton(outline, args.work)
        if skel:
            print("SKELETON_WRITTEN work/manuscript.md")

    plan = ["# 写作计划（自动生成）", "",
            "- case_id: `%s`" % outline["case_id"],
            "- 材料统计: %s" % json.dumps(stats, ensure_ascii=False), "",
            "## 任务约束", ""]
    if cons:
        for k, v in cons.items():
            plan.append("- `%s`: %s" % (k, json.dumps(v, ensure_ascii=False)
                                        if not isinstance(v, str) else v))
    else:
        plan.append("- 未从 task.md 抽取到约束；按默认 IMRaD + 800–1200 字执行，并在 uncertainties 注明")
    plan += ["", "## 章节与论证节点", ""]
    budget = outline["section_budget"]
    if budget:
        plan.append("字数预算（总目标 %s %s）：" % (
            budget["_total"]["target"], budget["_total"]["unit"]))
        plan.append("")
        plan.append("| 章节 | 目标字数 | 区间 | 最少段数 |")
        plan.append("|---|---|---|---|")
        for s, b in budget.items():
            if s.startswith("_"):
                continue
            plan.append("| %s | %d | %d–%d | %d |" % (
                CN_NAME.get(s, s), b["target"], b["min"], b["max"],
                b["min_paragraphs"]))
        plan.append("")
    for sec in sections:
        plan.append("### %s" % CN_NAME.get(sec, sec))
        if sec == "abstract":
            plan.append("- 背景 1 句、方法 2 句、结果 2–3 句（关键数值 + p 值）、结论 1 句；数值必须正文可见。")
        elif sec == "references":
            plan.append("- 只用材料中的条目；正文 `[n]` 与条目一一对应，编号连续。")
        elif sec == "conclusion":
            plan.append("- 只复述正文能支持的结论；阴性结果写“未显著/未支持”，不引入新数据。")
        else:
            for n in [x for x in nodes if x["section"] == sec]:
                plan.append("- **%s %s**（证据类型 `%s`）：%s"
                            % (n["claim_id"], n["kind"], n["evidence_type"], n["claim"]))
        plan.append("")
    plan += ["## 可用素材（前 8 条，完整见 materials.json）", ""]
    numbers = mats.get("number_index") or {}
    material_rels = {f["rel"] for f in mats.get("files", [])
                     if f.get("role") in ("protocol", "data", "reference",
                                          "figure_table", "draft")}
    usable = [(k, v) for k, v in numbers.items()
              if v and any(o.get("rel") in material_rels for o in v)]
    for key, occ in usable[:8]:
        pick = next((o for o in occ if o.get("rel") in material_rels), occ[0])
        plan.append("- 数值 `%s` @ `%s:%s`" % (key, pick.get("rel"), pick.get("line")))
    for d in (mats.get("dois") or [])[:4]:
        plan.append("- DOI `%s` @ `%s:%s`" % (d.get("doi"), d.get("rel"), d.get("line")))
    for f in (mats.get("figures") or [])[:3]:
        plan.append("- 图 `%s` @ `%s:%s` — %s"
                    % (f.get("id"), f.get("rel"), f.get("line"), f.get("caption", "")[:80]))
    for t in (mats.get("tables") or [])[:3]:
        plan.append("- 表 `%s` @ `%s:%s` — %s"
                    % (t.get("id"), t.get("rel"), t.get("line"), t.get("caption", "")[:80]))
    plan += ["", "## 缺口（写正文时必须避开或标不确定）", ""]
    plan += ["- " + g for g in gaps] or ["- 无自动识别缺口；仍需人工核对材料完整性"]
    plan += ["", "## 交稿顺序", "",
             "1. `manuscript.json`：标题、摘要、章节、图表、文献、局限。",
             "2. `argument.json`：claim 与 evidence，`quote` 逐字来自材料。",
             "3. `draft_check.py` → 按 issue 修。",
             "4. `assemble.py` → `selfcheck.py`。", ""]
    with open(os.path.join(args.work, "writing-plan.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(plan))

    print("OUTLINE_OK sections=%s nodes=%d gaps=%d"
          % (",".join(sections), len(nodes), len(gaps)))
    for g in gaps:
        print("  GAP " + g)
    return 0


if __name__ == "__main__":
    sys.exit(main())
