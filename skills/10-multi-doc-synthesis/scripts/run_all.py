#!/usr/bin/env python3
"""run_all.py — 一条命令跑完 10 的整条链路，任何情况下都产出结构完整的 result.json。

用法：
  python3 run_all.py --workorder /input/comparison-workorder.json --input-dir /input --work /app/work --out /app/output
  python3 run_all.py ... --fill /app/work/fill.json        # 有模型判断时

模式：
  full      fill.json 存在 → ingest → extract_fields → compare
  baseline  无 fill → 用关键词候选生成矩阵：命中即 reported（quote 必为原文逐字），
            未命中写 unclear（不冒称"文献未报告"），关系部分留空并记入 limits

baseline 的意义：读不到模型判断时也交一份可核验的矩阵，而不是空结果或编造结论。
"""

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import core  # noqa: E402


def run(script, args, optional=False):
    r = subprocess.run([sys.executable, str(HERE / script)] + args, capture_output=True, text=True)
    out = (r.stdout or "") + (r.stderr or "")
    print(f"[{script}] exit={r.returncode}")
    if out.strip():
        print(out.rstrip())
    if r.returncode != 0 and not optional:
        raise SystemExit(f"{script} 失败，退出码 {r.returncode}")
    return r.returncode


def baseline_fill(skeleton, index=None):
    cand = {}
    for c in skeleton.get("candidates") or []:
        key = (c.get("doc_id"), c.get("dimension_id"))
        if key not in cand or (c.get("score", 0) > cand[key].get("score", 0)):
            cand[key] = c
    matrix = []
    for cell in skeleton.get("matrix_template") or []:
        did, dim = cell.get("doc_id"), cell.get("dimension_id")
        hit = cand.get((did, dim))
        if hit:
            matrix.append({
                "doc_id": did, "dimension_id": dim,
                "value": hit.get("quote", ""),
                "unit": "",
                "status": "reported",
                "location": {"source_document_id": did, "paragraph_id": hit.get("paragraph_id", ""),
                             "page": hit.get("page", "")},
                "quote": hit.get("quote", ""),
                "context": {},
                "note": "关键词基线命中；value 直接取原文句，未做归一化或换算",
                "confidence": "low",
                "extraction_method": "keyword_baseline",
            })
        else:
            matrix.append({
                "doc_id": did, "dimension_id": dim,
                "value": "", "unit": "", "status": "unclear", "location": None, "quote": "",
                "context": {},
                "note": "关键词基线未命中：不判定为“未报告”，需人工读全文确认",
                "confidence": "low",
                "extraction_method": "keyword_baseline",
            })
    coverage = []
    for d in (index or {}).get("documents", []):
        total = int(d.get("blocks_total") or 0)
        coverage.append({
            "doc_id": d["doc_id"],
            "blocks_total": total,
            "blocks_read": total,
            "sections_read": [],
            "note": "基线模式：整篇按段落切块后全部纳入候选检索，未逐节精读",
        })
    return {
        "baseline_auto": True,
        "status_reason": "未提供 fill.json：矩阵由关键词基线生成，共识/冲突/整合未做判断",
        "matrix": matrix,
        "agreements": [],
        "conflicts": [],
        "synthesis": {"certainty": [], "conditional": [], "unresolved": []},
        "coverage": coverage or (skeleton.get("coverage") or []),
        "uncertainties": [
            {"item": "关系层（共识/冲突/整合）未生成", "why": "基线只做单篇抽句，没有跨文档比对",
             "next": "读矩阵与 blocks.json 后写 fill.json 的 agreements/conflicts/synthesis"}
        ],
        "missing_info": [
            {"item": "逐格判定（reported / not_reported / unclear）", "why": "基线只给关键词命中的原文句，未逐格核对口径",
             "how_to_resolve": "按 field_brief.md 的候选锚点逐格核对，改写 fill.json 的 matrix"},
            {"item": "共识 / 冲突 / 分层整合", "why": "基线不做跨文档关系判断",
             "how_to_resolve": "在 fill.json 写 agreements / conflicts / synthesis 后重跑"},
        ],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workorder", default="/input/comparison-workorder.json")
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--fill", default="")
    ap.add_argument("--example", action="store_true", help="示例模式：给结果打 EXAMPLE 标记（workorder 文件名含 example 时自动开启）")
    args = ap.parse_args()
    is_example = args.example or "example" in Path(args.workorder).name.lower()

    work, out = Path(args.work), Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    if not Path(args.workorder).exists():
        core.save_json(out / "result.json", {
            "case_id": "unknown", "status": "cannot_determine",
            "status_reason": f"输入中找不到 comparison-workorder.json（{args.workorder}）",
            "documents": [], "dimensions": [], "matrix": [], "agreements": [], "conflicts": [],
            "synthesis": {"certainty": [], "conditional": [], "unresolved": []},
            "coverage": [], "uncertainties": [], "missing_info": [
                {"item": "comparison-workorder.json 不存在", "why": "输入目录未提供比较任务书",
                 "how_to_resolve": "确认 /input/comparison-workorder.json 已挂载"}],
            "evidence": [], "checks": {"workorder_present": False},
            "limits": ["无 workorder，未做任何比较"], "sources": {"workorder": Path(args.workorder).name},
            "contract_coverage": {"expected": 0, "present": 0, "ratio": 0.0, "missing": []},
            "contract_gaps": [], "provenance": {"workorder": Path(args.workorder).name},
        })
        print("WARN: workorder 不存在，已写最小 result.json")
        return 0

    run("ingest.py", ["--workorder", args.workorder, "--input-dir", args.input_dir, "--work", str(work)])
    run("extract_fields.py", ["--index", str(work / "corpus_index.json"), "--out", str(work / "field_skeleton.json")])

    fill_path = Path(args.fill) if args.fill else work / "fill.json"
    mode = "full"
    if not fill_path.exists():
        mode = "baseline"
        fill_path = work / "fill.baseline.json"
        core.save_json(fill_path, baseline_fill(core.load_json(work / "field_skeleton.json"),
                                                core.load_json(work / "corpus_index.json")))
        print("WARN: 未找到 fill.json，使用基线模式（关键词抽句，关系层留空）")

    cmp_args = ["--index", str(work / "corpus_index.json"), "--skeleton", str(work / "field_skeleton.json"),
                "--fill", str(fill_path), "--out", str(out / "result.json")]
    if is_example:
        cmp_args.append("--example")
    run("compare.py", cmp_args)

    sc = run("selfcheck.py", ["--result", str(out / "result.json")] + (["--example"] if is_example else []), optional=True)
    print(f"mode={mode} selfcheck_exit={sc}")
    print(f"result={out / 'result.json'}")
    if mode == "baseline":
        if sc != 0:
            print("说明：baseline 模式的关系层（共识/冲突/整合）为空，自检会报这几项失败，属预期；"
                  "写 fill.json 补齐后重跑应降到 0。")
        print("下一步：读 field_brief.md / matrix_template.json，逐格核对后写 fill.json（含 agreements/conflicts/synthesis）再重跑")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
