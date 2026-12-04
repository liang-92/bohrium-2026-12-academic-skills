#!/usr/bin/env python3
"""extract_fields.py — 按维度给每篇文档找候选锚点，产出字段骨架与 fill 模板。

它不替模型下结论：每个维度给出 top-3 候选段落（含 paragraph_id/page/quote），
抽不到就标 candidate_absent；模型读原文后决定 reported / not_reported / unclear。

产出：
  <work>/field_skeleton.json
  <work>/fill_template.json
  <work>/field_brief.md

用法：
  python3 extract_fields.py --index /app/work/corpus_index.json --out /app/work/field_skeleton.json
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

DEFAULT_DIMS = [
    {"dimension_id": "research_question", "name": "研究问题", "definition": "论文要回答的主问题/目标", "unit_rule": "文本"},
    {"dimension_id": "material", "name": "材料/对象", "definition": "吸附剂、催化剂、样品或研究对象", "unit_rule": "文本"},
    {"dimension_id": "pollutant", "name": "目标污染物/底物", "definition": "被吸附、降解或转化的目标物（染料、污染物、底物）", "unit_rule": "文本"},
    {"dimension_id": "dataset", "name": "数据来源", "definition": "数据集、样本来源、样本量与数据规模", "unit_rule": "文本+数值"},
    {"dimension_id": "method_setting", "name": "方法与体系", "definition": "实验/计算/观测方法、反应体系、模型", "unit_rule": "文本"},
    {"dimension_id": "conditions", "name": "关键条件", "definition": "pH、温度、时间、剂量、光照等", "unit_rule": "文本+数值"},
    {"dimension_id": "evaluation_metric", "name": "评价指标", "definition": "主指标、单位与口径", "unit_rule": "指标+单位"},
    {"dimension_id": "main_conclusion", "name": "主要结论", "definition": "结论方向与强度", "unit_rule": "文本"},
    {"dimension_id": "limitations", "name": "局限", "definition": "作者明确写的局限/未做项", "unit_rule": "文本"},
    {"dimension_id": "budget", "name": "成本/预算", "definition": "材料、能耗或实验成本", "unit_rule": "金额+币种"},
]

LEX = {
    "research_question": ["研究", "目标", "question", "objective", "aim", "investigat", "we studied", "we examined", "吸附", "降解"],
    "material": ["biochar", "activated carbon", "tio2", "catalyst", "adsorbent", "material", "材料", "生物炭", "活性炭"],
    "pollutant": ["methylene blue", "methyl orange", "dye", "pollutant", "adsorbate", "target compound", "亚甲基蓝", "甲基橙", "染料", "污染物", "吸附质", "底物"],
    "dataset": ["dataset", "data set", "samples were", "sample size", "n =", "collected from", "purchased from", "数据集", "样本", "数据来源", "取自", "购自"],
    "method_setting": ["batch", "method", "protocol", "experiment", "reactor", "column", "photocatal", "langmuir", "模型", "方法", "实验"],
    "conditions": ["ph", "temperature", "temp", "time", "dosage", "concentration", "rpm", "light", "uv", "温度", "时间", "浓度", "光照"],
    "evaluation_metric": ["qmax", "mg/g", "degradation", "removal", "capacity", "rate", "%", "指标", "去除率", "吸附容量"],
    "main_conclusion": ["conclusion", "we found", "results show", "indicate", "suggest", "outperform", "higher", "lower", "结论", "表明", "优于"],
    "limitations": ["limitation", "future work", "not tested", "drawback", "uncertain", "局限", "未", "不足"],
    "budget": ["cost", "budget", "usd", "cny", "￥", "$", "price", "成本", "价格", "费用"],
}


NAME_ALIAS = {
    "研究问题": "research_question", "研究目标": "research_question", "目标": "research_question",
    "question": "research_question", "objective": "research_question",
    "材料": "material", "材料/对象": "material", "研究对象": "material", "对象": "material", "material": "material",
    "污染物": "pollutant", "目标污染物": "pollutant", "吸附质": "pollutant", "底物": "pollutant", "pollutant": "pollutant", "dye": "pollutant",
    "数据来源": "dataset", "数据集": "dataset", "样本": "dataset", "样本来源": "dataset", "dataset": "dataset",
    "方法与体系": "method_setting", "方法": "method_setting", "体系": "method_setting", "method": "method_setting",
    "关键条件": "conditions", "实验条件": "conditions", "条件": "conditions", "参数": "conditions", "conditions": "conditions",
    "评价指标": "evaluation_metric", "指标": "evaluation_metric", "性能指标": "evaluation_metric", "metric": "evaluation_metric",
    "主要结论": "main_conclusion", "结论": "main_conclusion", "conclusion": "main_conclusion",
    "局限": "limitations", "局限性": "limitations", "不足": "limitations", "limitation": "limitations",
    "成本/预算": "budget", "成本": "budget", "预算": "budget", "费用": "budget", "cost": "budget",
}


def norm_id(s):
    return re.sub(r"[^\w]+", "_", str(s).strip().lower(), flags=re.UNICODE).strip("_")


def dims_of(index):
    dims = index.get("dimensions") or []
    if not dims:
        return DEFAULT_DIMS
    out = []
    for i, d in enumerate(dims):
        if isinstance(d, str):
            d = {"name": d}
        raw_id = norm_id(d.get("dimension_id") or d.get("id") or f"dim{i + 1}")
        raw_name = str(d.get("name") or raw_id)
        canon = NAME_ALIAS.get(raw_name) or NAME_ALIAS.get(raw_id) or raw_id
        did = canon if canon in LEX or canon in [x["dimension_id"] for x in DEFAULT_DIMS] else raw_id
        base = next((x for x in DEFAULT_DIMS if x["dimension_id"] == did), None)
        definition = d.get("definition") or (base["definition"] if base else "")
        if not definition:
            # workorder 自定义维度没有库定义：只声明「按声明的维度名抽取」，不替用户下定义
            definition = f"按 workorder 声明的「{d.get('name') or did}」维度抽取；workorder 未给定义"
        out.append({
            "dimension_id": did,
            "name": raw_name if raw_name != raw_id else (base["name"] if base else raw_id),
            "definition": definition,
            "unit_rule": d.get("unit_rule") or d.get("unit") or (base["unit_rule"] if base else ""),
            "comparability": d.get("comparability") or "partially_comparable",
            "comparability_basis": d.get("comparability_basis") or "",
            "keywords": d.get("keywords") or LEX.get(did, []),
        })
    return out


EN_ZH = {
    "capacity": ["吸附容量", "容量", "qmax", "mg/g"],
    "adsorption": ["吸附", "adsorb"],
    "adsorption_capacity": ["吸附容量", "qmax", "mg/g"],
    "removal": ["去除率", "去除", "%"],
    "removal_rate": ["去除率", "去除效率", "%"],
    "degradation": ["降解率", "降解"],
    "degradation_rate": ["降解率", "降解效率"],
    "efficiency": ["效率", "去除率"],
    "rate": ["速率", "rate"],
    "kinetics": ["动力学", "kinetic"],
    "isotherm": ["等温线", "isotherm", "langmuir", "freundlich"],
    "surface_area": ["比表面积", "surface area", "bet"],
    "ph": ["ph", "酸碱"],
    "temperature": ["温度", "temperature"],
    "time": ["时间", "time", "min"],
    "dosage": ["投加量", "剂量", "dosage", "g/l"],
    "concentration": ["浓度", "concentration", "mg/l"],
    "yield": ["产率", "产量", "yield"],
    "selectivity": ["选择性", "selectivity"],
    "stability": ["稳定性", "循环", "stability", "reus"],
    "cost": ["成本", "价格", "费用", "cost"],
    "sample": ["样本", "样品", "sample"],
    "sample_size": ["样本量", "n =", "样本数"],
}


def keywords_for(dim):
    if dim.get("keywords"):
        kws = [str(x).lower() for x in dim["keywords"]]
    elif dim["dimension_id"] in LEX:
        kws = LEX[dim["dimension_id"]]
    else:
        words = re.split(r"[^a-zA-Z0-9\u4e00-\u9fff]+", dim.get("name", ""))
        kws = [w.lower() for w in words if len(w) >= 2]
    extra = []
    for k in list(kws) + [str(dim.get("dimension_id") or "").lower()]:
        extra.extend(EN_ZH.get(k, []))
    for w in re.split(r"[^a-zA-Z0-9\u4e00-\u9fff]+", str(dim.get("name") or "")):
        extra.extend(EN_ZH.get(w.lower(), []))
    return list(dict.fromkeys(kws + extra))


def sentence_around(text, pos):
    left = max(text.rfind("。", 0, pos), text.rfind(".", 0, pos), text.rfind("；", 0, pos),
               text.rfind(";", 0, pos), text.rfind("\n", 0, pos))
    right_candidates = [x for x in (text.find("。", pos), text.find(".", pos), text.find("；", pos),
                                    text.find(";", pos), text.find("\n", pos)) if x >= 0]
    right = min(right_candidates) if right_candidates else len(text)
    q = text[left + 1:right + 1].strip()
    if len(q) < 8:
        q = text[max(0, pos - 120): min(len(text), pos + 160)].strip()
    return q[:300]


def candidates_for(doc_blocks, dim):
    kws = keywords_for(dim)
    hits = []
    for b in doc_blocks:
        text = b.get("text", "")
        low = text.lower()
        count = sum(low.count(k) for k in kws)
        section_bonus = 0.8 if any(k in str(b.get("section", "")).lower() for k in kws) else 0
        if count <= 0 and section_bonus <= 0:
            continue
        pos = min([low.find(k) for k in kws if low.find(k) >= 0], default=0)
        hits.append({
            "paragraph_id": b["paragraph_id"], "page": b.get("page", 1),
            "section": b.get("section", ""), "score": round(count + section_bonus, 2),
            "quote": sentence_around(text, pos), "chars": b.get("chars", 0),
        })
    hits.sort(key=lambda x: (-x["score"], x["paragraph_id"]))
    return hits[:3]


def make_template(index, dims):
    rows = []
    for d in index.get("documents", []):
        for dim in dims:
            rows.append({
                "doc_id": d["doc_id"], "dimension_id": dim["dimension_id"],
                "value": "", "unit": "", "status": "not_reported",
                "location": None,
                "quote": "",
                "context": {"task": "", "metric": "", "unit": "", "material": "", "pollutant": "", "budget": ""},
                "note": "待填：确认原文是否报告；未报告写原因",
            })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="/app/work/corpus_index.json")
    ap.add_argument("--out", default="/app/work/field_skeleton.json")
    args = ap.parse_args()
    index = core.load_json(args.index)
    dims = dims_of(index)
    docs, candidates, warnings = [], [], []
    for d in index.get("documents", []):
        did = d["doc_id"]
        bp = Path(index.get("workorder_path", "")).parent / ".." / "work" / "docs" / did / "blocks.json"
        # 优先按 work 目录找，其次按 index 同目录
        candidates_paths = [Path("/app/work/docs") / did / "blocks.json",
                            Path(args.out).parent / "docs" / did / "blocks.json",
                            Path(args.index).parent / "docs" / did / "blocks.json"]
        blocks = []
        for p in candidates_paths:
            if p.exists():
                blocks = core.load_json(p).get("blocks", [])
                break
        if not blocks:
            warnings.append(f"{did}: 找不到 blocks.json，字段全部 candidate_absent")
        doc_cands, covered = {}, 0
        for dim in dims:
            c = candidates_for(blocks, dim)
            doc_cands[dim["dimension_id"]] = c
            if c:
                covered += 1
            for row in c:
                candidates.append({"doc_id": did, "dimension_id": dim["dimension_id"], **row})
        docs.append({"doc_id": did, "blocks_total": len(blocks), "dimensions_with_candidates": covered,
                     "dimensions_total": len(dims), "candidates": doc_cands})

    template = make_template(index, dims)
    skeleton = {
        "case_id": index.get("case_id", ""),
        "task": index.get("task", ""),
        "documents": index.get("documents", []),
        "dimensions": dims,
        "candidates": candidates,
        "matrix_template": template,
        "coverage": [{"doc_id": d["doc_id"], "blocks_total": d["blocks_total"],
                      "dimensions_with_candidates": d["dimensions_with_candidates"],
                      "dimensions_total": d["dimensions_total"]} for d in docs],
        "warnings": warnings,
        "stats": {"docs": len(docs), "dimensions": len(dims), "candidates": len(candidates)},
    }
    core.save_json(args.out, skeleton)
    core.save_json(Path(args.out).with_name("fill_template.json"), {
        "case_id": index.get("case_id", ""),
        "documents": index.get("documents", []),
        "dimensions": dims,
        "matrix": template,
        "agreements": [], "conflicts": [],
        "synthesis": {"certainty": [], "conditional": [], "unresolved": []},
        "coverage": skeleton["coverage"],
        "uncertainties": [], "missing_info": [],
    })

    L = [f"# 字段骨架 {index.get('case_id', '')}", ""]
    L.append("## 候选覆盖")
    L.append("| doc_id | 段落 | 有候选维度 |")
    L.append("|---|---|---|")
    for d in docs:
        L.append(f"| {d['doc_id']} | {d['blocks_total']} | {d['dimensions_with_candidates']}/{d['dimensions_total']} |")
    L.append("")
    L.append("## 每篇候选（top-2）")
    for d in docs:
        L.append(f"### {d['doc_id']}")
        for dim in dims:
            c = d["candidates"].get(dim["dimension_id"], [])
            L.append(f"- **{dim['name']}**：" + ("无候选，需确认是否未报告" if not c else ""))
            for x in c[:2]:
                L.append(f"  - `{x['paragraph_id']}` p.{x['page']}：{x['quote'][:180]}")
        L.append("")
    L.append("下一步：写 `fill.json`。每个 reported 格必须有 value + location{source_document_id, paragraph_id, page} + quote；")
    L.append("未报告格 status=not_reported、quote 空、note 写原因。")
    core.write_text(Path(args.out).with_name("field_brief.md"), "\n".join(L))
    print(f"docs={len(docs)} dims={len(dims)} candidates={len(candidates)}")
    print(f"skeleton={args.out}")
    for w in warnings:
        print("WARN " + w)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
