#!/usr/bin/env python3
"""parse_case.py — 解析 /input/case.json 的实际结构，产出可读清单。

产出：
  <work>/case_index.json   结构化索引（方案、数值、参数域、输出契约、输入文件）
  <work>/case_brief.md     给模型读的简报（先读这个再写 fill.json）
  <work>/texts/*.txt       每个候选方案的原文（用于引句回验与阅读）

用法：
  python3 parse_case.py --case /input/case.json --task /input/task.md --work /app/work

不假设字段名：显式键优先，其次按结构特征扫描；识别不到就在 warnings 里写明。
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402


def plan_summary(plan):
    for k in ("summary", "description", "objective", "goal", "hypothesis", "abstract", "title", "name"):
        v = plan.get(k) if isinstance(plan, dict) else None
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def plan_scalars(plan):
    out = {}
    if not isinstance(plan, dict):
        return out
    for k, v in plan.items():
        if isinstance(v, (str, int, float, bool)) and not isinstance(v, bool):
            out[str(k)] = v
        elif isinstance(v, str) and len(v) < 200:
            out[str(k)] = v
    return out


def detect_resources(case):
    """抓设备/材料/资源清单，保留状态与货期原文，供四态归类（已具备/可外协/需采购/不具备）。"""
    rows = []
    keys = ("resources", "resource_list", "equipment", "materials", "supplies",
            "设备", "设备清单", "材料", "材料清单", "资源", "资源清单", "耗材")

    def walk(obj, path="", depth=0):
        if depth > 4:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                p = f"{path}.{k}" if path else str(k)
                if str(k).lower() in keys and isinstance(v, list):
                    if re.search(r"(plans?|candidate|version|方案|版本)", p, re.I):
                        walk(v, p, depth + 1)
                        continue
                    for i, it in enumerate(v):
                        if not isinstance(it, dict):
                            continue
                        name = it.get("name") or it.get("item") or it.get("resource") or it.get("名称") or it.get("品名")
                        if not name:
                            continue
                        rows.append({
                            "path": f"{p}[{i}]",
                            "item": str(name),
                            "status": str(it.get("status") or it.get("availability") or it.get("状态") or ""),
                            "lead_time_days": it.get("lead_time_days", it.get("lead_time", it.get("货期"))),
                            "unit_price": it.get("unit_price_cny_per_plate", it.get("unit_price", it.get("price", it.get("单价")))),
                            "stock": it.get("stock_plates", it.get("stock", it.get("库存"))),
                        })
                walk(v, p, depth + 1)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, f"{path}[{i}]", depth + 1)

    walk(case)
    seen, out = set(), []
    for r in rows:
        key = (r.get("item"), r.get("status"), str(r.get("lead_time_days")))
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def plans_from_files(input_dir, case_path):
    """case.json 没有方案字段时，退回输入目录里的方案文本（plan/方案/版本/protocol 命名优先）。"""
    root = Path(input_dir)
    if not root.exists():
        return []
    files = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in (".md", ".txt")
             and p.name.lower() not in ("task.md", "readme.md") and p.resolve() != Path(case_path).resolve()]
    prefer = [p for p in files if re.search(r"(^|[_\-.])(plan|protocol|design|v\d+)|方案|版本|候选", p.stem, re.I)]
    chosen = prefer or (files if 1 <= len(files) <= 4 else [])
    out = []
    for i, p in enumerate(sorted(chosen)):
        txt = core.read_text(p).strip()
        if len(txt) < 30:
            continue
        out.append({"plan_id": p.stem[:40] or f"p{i + 1}", "title": txt.splitlines()[0][:60], "description": txt})
    return out


def brief(index):
    L = []
    L.append(f"# 案例简报 {index['case_id']}")
    L.append("")
    L.append(f"- 案件文件：`{index['case_path']}`")
    if index.get("task_path"):
        L.append(f"- 任务文件：`{index['task_path']}`（正文前 {index['task_chars']} 字已入索引）")
    L.append(f"- 顶层字段：" + "、".join(f"{k['key']}({k['type']},{k['size']})" for k in index["top_keys"]))
    L.append("")

    L.append("## 1. 输出契约字段")
    if index["output_contract"]:
        L.append("必须逐字段覆盖：" + "、".join(f"`{x}`" for x in index["output_contract"]))
    else:
        L.append("case.json 未给出 output_contract；按 SKILL.md 的默认字段表输出，并在 result.json 里写 `contract_source: default`。")
    L.append("")

    L.append("## 2. 候选方案（需要逐版本审查）")
    L.append(f"识别方式：{index['plans_how']}，路径 `{index['plans_path']}`，共 {index['plan_count']} 个。")
    L.append("")
    for pl in index["plans"]:
        L.append(f"### {pl['plan_id']}（`{pl['path']}`）")
        s = plan_summary(pl["raw"])
        if s:
            L.append(s[:600])
        L.append("")
        key_nums = [n for n in pl["numbers"] if n["kind"] in ("count", "money", "time", "param")]
        if key_nums:
            L.append("| 字段路径 | 值 | 单位 | 类别 |")
            L.append("|---|---|---|---|")
            for n in key_nums[:28]:
                L.append(f"| `{n['path']}` | {n['value']} | {n['unit'] or '-'} | {n['kind']} |")
            L.append("")
        if pl.get("steps_count"):
            L.append(f"步骤数 {pl['steps_count']}；步骤原文见 `texts/{pl['plan_id']}.txt`。")
            L.append("")
    L.append("")

    L.append("## 3. 合同、资源、价格、排期与审批（真实算术只能用这里的值）")
    rows = index["contract_numbers"]
    if rows:
        L.append("| 路径 | 值 | 单位 | 类别 | 原文/标签 |")
        L.append("|---|---|---|---|---|")
        for n in rows[:120]:
            label = (n["label"] or "").replace("|", "/")[:80]
            L.append(f"| `{n['path']}` | {n['value']} | {n['unit'] or '-'} | {n['kind']} | {label} |")
        if len(rows) > 120:
            L.append(f"| … | 其余 {len(rows) - 120} 条见 case_index.json 的 contract_numbers | | | |")
    else:
        L.append("未从 case.json 识别到合同/预算/排期类数值。请读原始输入文件后再判断，不要自行估价。")
    L.append("")

    L.append("## 4. 有限参数域（端点与步长审计依据）")
    if index["domains"]:
        L.append("| 参数 | 下限 | 上限 | 步长 | 单位 | 允许取值 | 来源 |")
        L.append("|---|---|---|---|---|---|---|")
        for d in index["domains"]:
            allowed = ", ".join(d["allowed_values"][:12]) if d["allowed_values"] else "-"
            L.append(
                f"| {d['name']} | {d['min'] or '-'} | {d['max'] or '-'} | {d['step'] or '-'} | "
                f"{d['unit'] or '-'} | {allowed} | {d['source'] or d['path']} |"
            )
    else:
        L.append("未识别到参数域。若方案参数超出设备/试剂能力，必须在 constraints 里写 `not_stated` 并列入 missing_info，不得默认满足。")
    L.append("")

    L.append("## 5. 输入文件与缺口")
    for f in index["input_files"]:
        L.append(f"- `{f['rel']}`（{f['bytes']} B）")
    if index.get("source_pool"):
        L.append(f"- 材料汇总：{index.get('source_chars', 0)} 字符，evidence 可逐字引用上述材料原文，location 写文件名/字段")
    L.append("")
    if index["warnings"]:
        L.append("**解析警告**：")
        for w in index["warnings"]:
            L.append(f"- {w}")
    else:
        L.append("解析警告：无（方案、参数域、合同数值、输出契约均已识别）。")
    L.append("")
    L.append("下一步：读本简报与 `texts/` 原文，写 `<work>/fill.json`（模板见 SKILL.md 第 4 节），再跑 `build_result.py`。")
    return "\n".join(L)


def read_material(p):
    """读文本材料；DOCX/PDF 只做文本层提取，失败返回空串（不猜内容）。"""
    suffix = p.suffix.lower()
    if suffix == ".docx":
        try:
            import zipfile
            from xml.etree import ElementTree as ET
            with zipfile.ZipFile(str(p)) as z:
                xml = z.read("word/document.xml")
            root = ET.fromstring(xml)
            ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            paras = []
            for para in root.iter(ns + "p"):
                buf = []
                for node in para.iter():
                    if node.tag == ns + "t" and node.text:
                        buf.append(node.text)
                    elif node.tag == ns + "tab":
                        buf.append("\t")
                    elif node.tag == ns + "br":
                        buf.append("\n")
                if "".join(buf).strip():
                    paras.append("".join(buf))
            return "\n".join(paras)
        except Exception:
            return ""
    if suffix != ".pdf":
        return core.read_text(p)
    for mod in ("pypdf", "PyPDF2"):
        try:
            m = __import__(mod)
            Reader = getattr(m, "PdfReader")
            reader = Reader(str(p))
            parts = []
            for pg in reader.pages[:80]:
                parts.append(pg.extract_text() or "")
            return "\n".join(parts)
        except Exception:
            continue
    try:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import fitz
        doc = fitz.open(str(p))
        return "\n".join(page.get_text() for page in doc)
    except Exception:
        return ""


def build_source_pool(input_dir, case_path, work):
    """把输入目录里的文本材料汇总成 evidence 回验池；不解读，只提供逐字比对。"""
    root = Path(input_dir)
    if not root.exists():
        return "", 0
    parts, chars = [], 0
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in (".md", ".txt", ".csv", ".pdf", ".docx"):
            continue
        if p.name.lower() in ("task.md", "readme.md") or p.resolve() == Path(case_path).resolve():
            continue
        try:
            if p.stat().st_size > 2_000_000:
                continue
            txt = read_material(p)
        except Exception:
            continue
        if not txt.strip():
            continue
        parts.append(f"### {p.name}\n{txt}")
        chars += len(txt)
    if not parts:
        return "", 0
    out = work / "source_pool.txt"
    core.write_text(out, "\n\n".join(parts))
    return str(out), chars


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
    task_text = read_material(Path(args.task)) if Path(args.task).exists() else ""
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)

    plans, plans_path, how = core.detect_plans(case)
    if not plans:
        file_plans = plans_from_files(args.input_dir, case_path)
        if file_plans:
            plans, plans_path, how = file_plans, "", "text-files"
    all_numbers = core.number_items(case)
    contract_rows = core.contract_numbers(case, plans_path)

    plan_records = []
    texts_dir = work / "texts"
    texts_dir.mkdir(parents=True, exist_ok=True)
    for i, plan in enumerate(plans):
        pid = core.plan_id_of(plan, i)
        pid_safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in pid)[:40] or f"p{i + 1}"
        root = f"{plans_path}[{i}]" if plans_path else f"[{i}]"
        text = core.text_blob(plan)
        core.write_text(texts_dir / f"{pid_safe}.txt", text)
        steps = plan.get("steps") if isinstance(plan, dict) else None
        plan_records.append(
            {
                "plan_id": pid,
                "path": root,
                "summary": plan_summary(plan),
                "raw": plan,
                "text": text,
                "text_path": str(texts_dir / f"{pid_safe}.txt"),
                "steps_count": len(steps) if isinstance(steps, list) else 0,
                "numbers": core.number_items(plan, root),
            }
        )

    warnings = []
    if not plans:
        warnings.append("未识别到候选方案列表：可能字段名特殊或案例给的是单一方案，需人工读 case.json。")
    elif how == "text-files":
        warnings.append(f"case.json 未给方案字段，已把输入目录中的 {len(plans)} 个方案文本当作候选方案；请核对文件名是否确为方案")
        warnings.append("方案来自独立文本文件：location 请写文件名，evidence 必须逐字摘录该文件")
    if not core.find_output_contract(case):
        warnings.append("未识别到 output_contract 字段清单，按默认字段表输出。")
    if not core.detect_domains(case):
        warnings.append("未识别到参数域（min/max/step/values），参数越界只能依据合同或原文判断。")
    if not contract_rows:
        warnings.append("未识别到合同/价格/排期数值，禁止心算或估价。")

    index = {
        "case_id": core.case_id_of(case),
        "case_path": str(case_path),
        "task_path": str(args.task) if Path(args.task).exists() else "",
        "task_chars": len(task_text),
        "task_head": task_text[:2000],
        "top_keys": core.top_keys(case),
        "output_contract": core.find_output_contract(case),
        "plans_path": plans_path,
        "plans_how": how,
        "plan_count": len(plan_records),
        "plans": plan_records,
        "all_numbers": all_numbers,
        "contract_numbers": contract_rows,
        "domains": core.detect_domains(case),
        "resources": detect_resources(case),
        "input_files": core.discover_paths(args.input_dir)[0],
        "warnings": warnings,
        "stats": {
            "numbers": len(all_numbers),
            "contract_numbers": len(contract_rows),
            "domains": len(core.detect_domains(case)),
            "text_chars": len(core.text_blob(case)),
        },
    }
    index["source_pool"], index["source_chars"] = build_source_pool(args.input_dir, case_path, work)
    core.save_json(work / "case_index.json", index)
    core.write_text(work / "case_brief.md", brief(index))

    print(f"case_id={index['case_id']} plans={index['plan_count']} numbers={len(all_numbers)} domains={len(index['domains'])}")
    print(f"brief={work / 'case_brief.md'}")
    if warnings:
        for w in warnings:
            print(f"WARN: {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
