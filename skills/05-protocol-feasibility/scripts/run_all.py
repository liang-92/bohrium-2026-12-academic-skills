#!/usr/bin/env python3
"""run_all.py — 一条命令跑完整条链路，任何情况下都产出结构完整的 result.json。

用法：
  python3 run_all.py --case /input/case.json --work /app/work --out /app/output
  python3 run_all.py --case /input/case.json --fill /app/work/fill.json      # 有模型判断时

两种模式：
  full      fill.json 存在 → parse_case → build_result（模型判断 + 机器核对）
  baseline  fill.json 不存在 → 生成 baseline fill（七类全部 not_stated，附原文候选句）
            → 仍然跑完 build_result，结论标 provisional，status=partial

baseline 的意义：模型没来得及写判断时，也不交空结果、也不把"方案没写"当"满足"，
而是把每条约束的原文候选句摆出来，让人看到缺什么。
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import core  # noqa: E402

FACETS = [
    ("assumptions_variables", "假设与变量", ["假设", "hypothesis", "假定", "前提", "变量", "variable", "模型"]),
    ("control_groups", "对照组", ["对照", "control", "blank", "空白", "阴性", "阳性", "vehicle"]),
    ("equipment_materials", "设备材料", ["设备", "仪器", "型号", "试剂", "材料", "耗材", "equipment", "instrument", "kit", "reagent"]),
    ("time_cost", "时间成本", ["天", "小时", "工期", "周期", "预算", "费用", "成本", "价格", "day", "hour", "budget", "cost", "price"]),
    ("parameter_range", "参数范围", ["℃", "°c", "温度", "ph", "浓度", "转速", "rpm", "体积", "时间", "剂量", "temperature", "concentration"]),
    ("risk_handling", "风险与异常", ["风险", "异常", "失败", "偏差", "应急", "降级", "risk", "failure", "deviation", "troubleshoot"]),
    ("ethics_safety", "伦理与安全", ["伦理", "审批", "知情", "irb", "iacuc", "安全", "防护", "废弃物", "ethic", "approval", "safety"]),
]


def run(script, args, optional=False):
    cmd = [sys.executable, str(HERE / script)] + args
    r = subprocess.run(cmd, capture_output=True, text=True)
    out = (r.stdout or "") + (r.stderr or "")
    print(f"[{script}] exit={r.returncode}")
    if out.strip():
        print(out.rstrip())
    if r.returncode != 0 and not optional:
        raise SystemExit(f"{script} 失败，退出码 {r.returncode}")
    return r.returncode


def sentences(text):
    parts = [s.strip() for s in re.split(r"(?<=[。！？；.!?;])\s*|\n+", text) if s and s.strip()]
    return parts


def candidates_for(text, words, limit=2):
    hits = []
    for s in sentences(text):
        low = s.lower()
        if any(w.lower() in low for w in words) and len(s) <= 400:
            hits.append(s)
        if len(hits) >= limit:
            break
    return hits


def baseline_fill(index):
    plans = []
    for rec in index.get("plans", []):
        text = core.text_blob(rec.get("raw"))
        constraints = []
        for facet, label, words in FACETS:
            quotes = candidates_for(text, words)
            constraints.append({
                "facet": facet,
                "state": "not_stated",
                "evidence": quotes[0] if quotes else "",
                "judgement": ("基线模式：原文出现与「%s」相关的表述（见 evidence），但未做判定；"
                              "需人工确认后才可写 met/violated" % label) if quotes else
                             ("基线模式：原文未出现与「%s」相关的表述，按未写明处理，不能默认满足" % label),
                "fix": "补充该项的原文位置、参数依据或审批状态后重新判定",
                "candidate_quotes": quotes,
            })
        plans.append({"plan_id": rec["plan_id"], "constraints": constraints})
    return {
        "baseline_auto": True,
        "status_reason": "未提供 fill.json：已输出基线结构（七类全部 not_stated + 原文候选句），未做可行性判定",
        "plans": plans,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input-dir", dest="input_dir", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--fill", default="")
    args = ap.parse_args()

    work = Path(args.work)
    out = Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    case_path = args.case if Path(args.case).exists() else ""

    if not case_path:
        payload = {
            "case_id": "unknown", "status": "cannot_determine",
            "status_reason": f"输入中找不到 case.json（{args.case}）；未做任何判断",
            "plans": [], "arithmetic": [], "risks": [], "confirmations": [], "missing_info": [
                {"item": "case.json 不存在", "why": "输入目录未提供案例文件", "impact": "无法审查", "how_to_resolve": "确认 /input/case.json 挂载", "source": "auto"}
            ], "version_diff": [], "uncertainties": [], "evidence": [], "checks": {"case_file_present": False},
            "limits": ["无输入文件，未做任何判断"], "sources": {"case": Path(args.case).name},
            "resource_status": [],
            "contract_gaps": [{"field": "*", "why": "case.json 不存在，无法读取 output_contract"}],
            "output_contract_coverage": {"fields": [], "covered": [], "gaps": []},
            "result": {"plans": [], "arithmetic": [], "risks": [], "confirmations": [], "missing_info": [], "checks": {"case_file_present": False}},
        }
        core.save_json(out / "result.json", payload)
        print("WARN: case.json 不存在，已写最小 result.json")
        return 0

    run("parse_case.py", ["--case", case_path, "--task", args.task, "--input-dir", args.input_dir, "--work", str(work)])

    fill_path = Path(args.fill) if args.fill else work / "fill.json"
    mode = "full"
    if not fill_path.exists():
        mode = "baseline"
        fill_path = work / "fill.baseline.json"
        core.save_json(fill_path, baseline_fill(core.load_json(work / "case_index.json")))
        print("WARN: 未找到 fill.json，使用基线模式（结论标 provisional，status=partial）")

    run("build_result.py", ["--case", case_path, "--index", str(work / "case_index.json"),
                            "--fill", str(fill_path), "--work", str(work), "--out", str(out)])

    sc = run("selfcheck.py", ["--result", str(out / "result.json"), "--out", str(work / "selfcheck.json")], optional=True)
    print(f"mode={mode} selfcheck_exit={sc}")
    print(f"result={out / 'result.json'}")
    if mode == "baseline":
        print("下一步：读 case_brief.md 与 result.json 的 candidate_quotes，写 fill.json 后重跑本命令")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
