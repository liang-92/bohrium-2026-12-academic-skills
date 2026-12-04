#!/usr/bin/env python3
"""parse_case.py — 解析 case.json，产出实验方案生成所需的索引与简报。

产出：
  <work>/case_index.json     结构化索引（目标、材料、约束、候选版本、六要素覆盖、参数域、合同数值）
  <work>/case_brief.md       给模型读的简报
  <work>/texts/*.txt         每个候选版本的原文

用法：
  python3 parse_case.py --case /input/case.json --task /input/task.md --work /app/work
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

ELEMENTS = [
    ("hypothesis", "假设", ["hypothesis", "hypotheses", "objective", "aim", "research_question", "假设", "研究目标"]),
    ("variables", "变量", ["variables", "independent", "dependent", "factors", "变量"]),
    ("groups", "分组", ["groups", "arms", "conditions", "treatments", "分组", "组别"]),
    ("steps", "步骤", ["steps", "procedure", "protocol", "workflow", "步骤", "流程"]),
    ("parameters", "参数", ["parameters", "params", "settings", "conditions_detail", "参数", "设置"]),
    ("resources", "资源", ["resources", "materials", "equipment", "reagents", "资源", "材料", "设备"]),
    ("readout", "判读", ["readout", "readouts", "outcomes", "endpoints", "metrics", "analysis", "判读", "指标"]),
]


def has_key(plan, names):
    if not isinstance(plan, dict):
        return False
    keys = {str(k).lower() for k in plan.keys()}
    for n in names:
        if n.lower() in keys:
            v = plan.get(next(k for k in plan if str(k).lower() == n.lower()))
            if isinstance(v, (list, dict)):
                return len(v) > 0
            if isinstance(v, str):
                return bool(v.strip())
            if v is not None:
                return True
    return False


def element_map(plan):
    return {k: has_key(plan, names) for k, label, names in ELEMENTS}


def find_goal(case):
    if not isinstance(case, dict):
        return ""
    for k in ("goal", "objective", "aim", "research_goal", "task", "question", "title",
              "研究目标", "研究问题", "目标", "任务", "课题", "题目"):
        v = case.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    for k, v in case.items():
        if isinstance(v, str) and len(v.strip()) > 10 and re.search(r"目标|研究|实验|question|goal|aim", str(k), re.I):
            return v.strip()
    return ""


def find_constraints(case):
    """列出约束类键值（预算、工期、样本、伦理、设备产能等），只做展示。"""
    rows = []
    if not isinstance(case, dict):
        return rows
    for k in ("constraints", "limits", "boundary", "conditions", "budget", "timeline", "deadline_days",
              "约束", "限制", "条件", "合同", "资源约束"):
        v = case.get(k)
        if isinstance(v, dict):
            for kk, vv in v.items():
                if isinstance(vv, (str, int, float, bool)):
                    rows.append({"key": f"{k}.{kk}", "value": str(vv)})
        elif isinstance(v, (str, int, float)):
            rows.append({"key": k, "value": str(v)})
    return rows


def brief(index):
    L = [f"# 方案生成简报 {index['case_id']}", ""]
    L.append(f"- 案例文件：`{index['case_path']}`")
    if index["goal"]:
        L.append(f"- 研究目标：{index['goal'][:400]}")
    L.append("- 顶层字段：" + "、".join(f"{k['key']}({k['type']},{k['size']})" for k in index["top_keys"]))
    L.append("")

    L.append("## 1. 输出契约字段")
    if index["output_contract"]:
        L.append("必须逐字段覆盖：" + "、".join(f"`{x}`" for x in index["output_contract"]))
    else:
        L.append("case.json 未给 output_contract；按 SKILL.md 默认字段表输出，并写 `contract_source: default`。")
    L.append("")

    L.append("## 2. 现有候选版本（先审后改，不要从零拍脑袋）")
    L.append(f"识别方式：{index['plans_how']}，路径 `{index['plans_path']}`，共 {index['plan_count']} 个版本。")
    L.append("")
    if index["plans"]:
        L.append("| 版本 | 摘要 | 假设 | 变量 | 分组 | 步骤 | 参数 | 资源 | 判读 |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for p in index["plans"]:
            em = p["elements"]
            mark = lambda x: "有" if em.get(x) else "缺"
            summary = (p["summary"] or "").replace("|", "/")[:60]
            L.append(f"| {p['plan_id']} | {summary} | {mark('hypothesis')} | {mark('variables')} | {mark('groups')} | "
                     f"{mark('steps')} | {mark('parameters')} | {mark('resources')} | {mark('readout')} |")
    else:
        L.append("未识别到候选版本：按研究目标从零生成，六要素仍必须齐全。")
    L.append("")

    L.append("## 3. 参数域（参数取值必须落在域内或写明依据）")
    if index["domains"]:
        L.append("| 参数 | 下限 | 上限 | 步长 | 单位 | 来源 |")
        L.append("|---|---|---|---|---|---|")
        for d in index["domains"]:
            L.append(f"| {d['name']} | {d['min'] or '-'} | {d['max'] or '-'} | {d['step'] or '-'} | {d['unit'] or '-'} | {d['source'] or d['path']} |")
    else:
        L.append("未识别到参数域：参数依据只能来自设备手册/文献/预实验，缺依据必须写 `basis: assumption` 并进 uncertainties。")
    L.append("")

    L.append("## 4. 合同与资源（数量/价格/排期只能引用这里的值）")
    rows = index["contract_numbers"]
    if rows:
        L.append("| 路径 | 值 | 单位 | 类别 | 原文/标签 |")
        L.append("|---|---|---|---|---|")
        for n in rows[:100]:
            label = (n["label"] or "").replace("|", "/")[:70]
            L.append(f"| `{n['path']}` | {n['value']} | {n['unit'] or '-'} | {n['kind']} | {label} |")
    else:
        L.append("未识别到合同数值；不得编造价格、货期或设备产能。")
    L.append("")

    L.append("## 5. 顶层约束")
    if index["constraints"]:
        for c in index["constraints"][:30]:
            L.append(f"- `{c['key']}` = {c['value']}")
    else:
        L.append("未识别到显式约束；请从 task.md 与 case.json 原文里找预算/工期/样本/伦理边界。")
    L.append("")

    L.append("## 6. 输入文件")
    for f in index["input_files"]:
        L.append(f"- `{f['rel']}`（{f['bytes']} B）")
    L.append("")
    if index["warnings"]:
        L.append("**解析警告**：")
        for w in index["warnings"]:
            L.append(f"- {w}")
    L.append("")
    L.append("下一步：读 `texts/` 原文 → 写 `power_spec.json` 跑 `power.py` 定 n → 写 `fill.json` → 跑 `assemble.py`。")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input-dir", default="/input")
    args = ap.parse_args()

    case_path = Path(args.case)
    if not case_path.exists():
        _, found = core.discover_paths(args.input_dir)
        case_path = Path(found) if found else case_path
    if not case_path.exists():
        print(f"ERROR: 找不到 case.json：{args.case}", file=sys.stderr)
        return 2
    case = core.load_json(case_path)
    task_text = core.read_text(args.task) if Path(args.task).exists() else ""
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)

    plans, plans_path, how = core.detect_plans(case)
    texts_dir = work / "texts"
    texts_dir.mkdir(parents=True, exist_ok=True)

    plan_records = []
    for i, plan in enumerate(plans):
        pid = core.plan_id_of(plan, i)
        safe = re.sub(r"[^A-Za-z0-9_-]+", "_", pid)[:40] or f"p{i + 1}"
        root = f"{plans_path}[{i}]" if plans_path else f"[{i}]"
        text = core.text_blob(plan)
        core.write_text(texts_dir / f"{safe}.txt", text)
        summary = ""
        for k in ("summary", "description", "title", "name", "abstract"):
            if isinstance(plan, dict) and isinstance(plan.get(k), str):
                summary = plan[k]
                break
        plan_records.append({
            "plan_id": pid, "path": root, "summary": summary.strip(),
            "raw": plan, "text": text, "text_path": str(texts_dir / f"{safe}.txt"),
            "elements": element_map(plan),
            "numbers": core.number_items(plan, root),
        })

    domains = core.detect_domains(case)
    contract_rows = core.contract_numbers(case, plans_path)
    warnings = []
    if not plans:
        warnings.append("未识别到候选版本，按研究目标从零生成方案。")
    if not domains:
        warnings.append("未识别到参数域，参数依据只能来自设备手册/文献/预实验。")
    if not contract_rows:
        warnings.append("未识别到合同/资源数值，禁止编造预算、货期与产能。")
    if not core.find_output_contract(case):
        warnings.append("未识别到 output_contract，按默认字段表输出。")

    index = {
        "case_id": core.case_id_of(case),
        "case_path": str(case_path),
        "task_path": str(args.task) if Path(args.task).exists() else "",
        "task_chars": len(task_text),
        "task_head": task_text[:2000],
        "goal": find_goal(case),
        "top_keys": core.top_keys(case),
        "output_contract": core.find_output_contract(case),
        "plans_path": plans_path,
        "plans_how": how,
        "plan_count": len(plan_records),
        "plans": plan_records,
        "domains": domains,
        "contract_numbers": contract_rows,
        "constraints": find_constraints(case),
        "input_files": core.discover_paths(args.input_dir)[0],
        "warnings": warnings,
        "stats": {"numbers": len(core.number_items(case)), "domains": len(domains),
                  "text_chars": len(core.text_blob(case))},
    }
    core.save_json(work / "case_index.json", index)
    core.write_text(work / "case_brief.md", brief(index))
    print(f"case_id={index['case_id']} candidates={index['plan_count']} domains={len(domains)} numbers={index['stats']['numbers']}")
    print(f"brief={work / 'case_brief.md'}")
    for w in warnings:
        print(f"WARN: {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
