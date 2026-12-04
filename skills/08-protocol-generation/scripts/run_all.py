#!/usr/bin/env python3
"""run_all.py — 一条命令跑完 08 的整条链路，任何情况下都产出结构完整的 result.json。

用法：
  python3 run_all.py --case /input/case.json --work /app/work --out /app/output
  python3 run_all.py --case /input/case.json --fill /app/work/fill.json      # 有模型判断时
  python3 run_all.py --case /input/case.json --power-spec /app/work/power_spec.json

模式：
  full      fill.json 存在 → parse_case → design_builder → power → consistency → assemble
  baseline  无 fill → 用 design_builder 选出的候选方案当基底，六要素原样搬运，
            rationale/optimizations 置空并逐条写入 missing_info，status=partial + provisional

功效计算规格来源优先级：
  --power-spec > work/power_spec.json > 从 case 合同数值里识别 delta/sd/alpha/power/k > 跳过
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import core  # noqa: E402

DELTA_RX = re.compile(r"delta|effect|difference|mde|差值|效应|差异", re.I)
SD_RX = re.compile(r"(^|[._])(sd|sigma|std|stdev|deviation)($|[._])|标准差|方差", re.I)
ALPHA_RX = re.compile(r"alpha|显著性|一类错误", re.I)
POWER_RX = re.compile(r"(^|[._])power($|[._])|功效|检验效能", re.I)
K_RX = re.compile(r"(^|[._])(k|groups|n_groups|arm_count)($|[._])|组数|分组数", re.I)


def run(script, args, optional=False):
    r = subprocess.run([sys.executable, str(HERE / script)] + args, capture_output=True, text=True)
    out = (r.stdout or "") + (r.stderr or "")
    print(f"[{script}] exit={r.returncode}")
    if out.strip():
        print(out.rstrip())
    if r.returncode != 0 and not optional:
        raise SystemExit(f"{script} 失败，退出码 {r.returncode}")
    return r.returncode


def pick(rows, rx):
    hits = [x for x in rows if rx.search(x["path"] + " " + str(x.get("label", "")))]
    hits.sort(key=lambda x: (len(x["path"]), x["path"]))
    for h in hits:
        if core.as_decimal(h["value"]) is not None:
            return h
    return None


def derive_power_spec(index):
    rows = index.get("contract_numbers") or []
    delta, sd = pick(rows, DELTA_RX), pick(rows, SD_RX)
    if not delta or not sd:
        return None
    d, s = core.as_decimal(delta["value"]), core.as_decimal(sd["value"])
    if not d or not s or s == 0:
        return None
    alpha = pick(rows, ALPHA_RX)
    power = pick(rows, POWER_RX)
    k = pick(rows, K_RX)
    spec = {
        "design": "two_sample",
        "delta": float(d), "sd": float(s),
        "alpha": float(core.as_decimal(alpha["value"])) if alpha else 0.05,
        "power": float(core.as_decimal(power["value"])) if power else 0.8,
        "derived_from": {"delta": delta["path"], "sd": sd["path"],
                         "alpha": alpha["path"] if alpha else "default 0.05",
                         "power": power["path"] if power else "default 0.8"},
    }
    kk = int(core.as_decimal(k["value"])) if k and core.as_decimal(k["value"]) else 0
    if kk > 2:
        spec["design"] = "k_group"
        spec["k"] = kk
        spec["derived_from"]["k"] = k["path"]
    return spec


def baseline_fill(skeleton, has_power=False):
    plan = skeleton.get("plan") or {}
    missing = []
    for m in skeleton.get("missing") or []:
        missing.append({"item": str(m), "why": "候选方案原文未写", "how_to_resolve": "补写该要素或从文献/设备手册取值"})
    for m in skeleton.get("detail_gaps") or []:
        missing.append({"item": str(m), "why": "要素存在但细节不足", "how_to_resolve": "补齐参数、依据或判读标准"})
    if not plan.get("hypothesis"):
        missing.append({"item": "假设", "why": "基线搬运未生成假设", "how_to_resolve": "把研究目标改写成可检验假设"})
    for item, why in [
        ("设计依据 rationale", "基线模式只搬运候选方案，未生成设计选择依据"),
        ("风险清单 risks", "基线模式未做失效模式与缓解分析"),
        ("优化点 optimizations", "基线模式未生成可量化优化点"),
        ("确认项 confirmations / uncertainties", "基线模式未列伦理、设备、排期确认与假设"),
    ]:
        missing.append({
            "item": item,
            "why": why,
            "how_to_resolve": "读 case_brief.md 后写 fill.json 补齐，再重跑 run_all.py",
        })
    if not has_power:
        missing.append({
            "item": "样本量依据（功效计算或文献 n）",
            "why": "case 未给 delta/sd，也没有 power_spec.json，无法做功效驱动的样本量",
            "how_to_resolve": "从预实验/文献取 delta 与 sd，写 power_spec.json 后重跑",
        })
    return {
        "baseline_auto": True,
        "status_reason": "未提供 fill.json：仅把候选方案原样搬运为结构化方案，未做优化、风险与依据补全",
        "plan": plan,
        "base_plan_id": skeleton.get("base_plan_id", ""),
        "rationale": [],
        "risks": [],
        "optimizations": [],
        "missing_info": missing,
        "confirmations": [],
        "uncertainties": [{
            "uncertainty": "基线模式未做模型判断，未生成设计依据、风险、优化点与确认项",
            "why": "没有提供 fill.json，只搬运候选方案骨架",
            "next": "按 case_brief.md 补齐 fill.json 后重跑",
        }],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--fill", default="")
    ap.add_argument("--power-spec", dest="power_spec", default="")
    ap.add_argument("--example", action="store_true", help="示例模式：给结果打 EXAMPLE 标记（case 文件名含 example 时自动开启）")
    args = ap.parse_args()

    work, out = Path(args.work), Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    if not Path(args.case).exists():
        core.save_json(out / "result.json", {
            "case_id": "unknown", "status": "cannot_determine",
            "status_reason": f"输入中找不到 case.json（{args.case}）",
            "plan": {"hypothesis": "", "variables": {"independent": [], "dependent": [], "controls": [], "confounders": []},
                     "groups": [], "steps": [], "parameters": [], "resources": [], "readout": {}},
            "rationale": [], "risks": [], "optimizations": [], "missing_info": [
                {"item": "case.json 不存在", "why": "输入目录未提供案例", "how_to_resolve": "确认 /input/case.json"}],
            "confirmations": [], "uncertainties": [], "checks": {"case_file_present": False},
            "limits": ["无输入文件，未生成方案"], "provenance": {"case": Path(args.case).name},
        })
        print("WARN: case.json 不存在，已写最小 result.json")
        return 0

    run("parse_case.py", ["--case", args.case, "--task", args.task, "--work", str(work)])
    index = core.load_json(work / "case_index.json")
    run("design_builder.py", ["--index", str(work / "case_index.json"), "--out", str(work / "plan_skeleton.json")])
    skeleton = core.load_json(work / "plan_skeleton.json")

    spec_path = None
    for cand in [args.power_spec, str(work / "power_spec.json")]:
        if cand and Path(cand).exists():
            spec_path = cand
            break
    if not spec_path:
        derived = derive_power_spec(index)
        if derived:
            spec_path = str(work / "power_spec.derived.json")
            core.save_json(spec_path, derived)
            print(f"power spec 由 case 数值推导：{derived['derived_from']}")
    power_path = work / "power.json"
    if spec_path:
        run("power.py", ["--spec", spec_path, "--out", str(power_path)])
    else:
        print("WARN: 无功效计算输入（case 未给 delta/sd，也没有 power_spec.json），样本量按方案原文，不反推")

    fill_path = Path(args.fill) if args.fill else work / "fill.json"
    mode = "full"
    if not fill_path.exists():
        mode = "baseline"
        fill_path = work / "fill.baseline.json"
        core.save_json(fill_path, baseline_fill(skeleton, has_power=bool(spec_path)))
        print("WARN: 未找到 fill.json，使用基线模式（仅搬运候选方案，status=partial）")

    run("consistency.py", ["--index", str(work / "case_index.json"), "--skeleton", str(work / "plan_skeleton.json"),
                           "--fill", str(fill_path), "--power", str(power_path),
                           "--case", args.case, "--out", str(work / "consistency.json")], optional=True)
    ex = ["--example"] if ("example" in Path(args.case).name.lower() or args.example) else []
    run("assemble.py", ["--index", str(work / "case_index.json"), "--skeleton", str(work / "plan_skeleton.json"),
                        "--fill", str(fill_path), "--consistency", str(work / "consistency.json"),
                        "--power", str(power_path), "--case", args.case, "--out", str(out / "result.json")] + ex)

    sc = run("selfcheck.py", ["--result", str(out / "result.json"), "--power", str(power_path),
                              "--skeleton", str(work / "plan_skeleton.json")] + ex, optional=True)
    print(f"mode={mode} selfcheck_exit={sc}")
    print(f"result={out / 'result.json'}")
    if mode == "baseline":
        if sc != 0:
            print("说明：baseline 模式的失败项对应缺失的模型判断（rationale/risk/optimization 等）与未做的功效，"
                  "不是脚本故障；补齐 fill.json 后重跑应降到 0。")
        print("下一步：读 case_brief.md / plan_skeleton.json 的 missing 与 detail_gaps，写 fill.json 后重跑本命令")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
