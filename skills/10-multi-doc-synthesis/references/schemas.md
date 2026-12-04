# 数据结构

## 1. `comparison-workorder.json`

```json
{
  "case_id": "EX-10-...",
  "task": "比较任务",
  "documents": [
    {"doc_id": "D1", "title": "...", "year": 2021, "venue": "...", "path": "papers/D1.pdf"}
  ],
  "dimensions": [
    {"dimension_id": "evaluation_metric", "name": "评价指标", "definition": "...",
     "unit_rule": "指标+单位", "comparability": "incomparable", "comparability_basis": "..."}
  ],
  "comparability_keys": ["task", "metric", "units", "material", "pollutant", "budget"],
  "output_contract": ["case_id", "status", "documents", "dimensions", "matrix", "..."]
}
```

别名：

| 语义 | 键 |
|---|---|
| 案例 id | `case_id` / `id` / `challenge_id` |
| 文档 | `documents` / `corpus` / `papers` / `files` / `inputs` |
| 文档 id | `doc_id` / `source_document_id` / `id` / `paper_id` |
| 文档路径 | `path` / `source_path` / `file` / `filename` / `pdf` |
| 维度 | `dimensions` / `comparison_dimensions` / `fields` |
| 输出契约 | `output_contract` / `required_fields` |

## 2. `corpus_index.json`

```json
{
  "case_id": "...",
  "workorder_path": "/input/comparison-workorder.json",
  "task": "...",
  "dimensions": [...],
  "comparability_keys": [...],
  "documents": [
    {"doc_id": "D1", "title": "...", "year": 2021, "venue": "...", "source_path": "...",
     "format": "pdf", "extract_engine": "pypdf", "blocks_total": 120, "chars": 45000,
     "needs_ocr": false, "sha256": "..."}
  ],
  "warnings": ["D2: PDF 无可抽取文本，标 needs_ocr"]
}
```

## 3. `blocks.json`

```json
{"doc_id": "D1", "blocks": [
  {"paragraph_id": "p0007", "page": 1, "section": "3. Results",
   "text": "The Langmuir qmax was 120 mg/g.",
   "char_start": 1234, "char_end": 1260, "chars": 26}
]}
```

`paragraph_id` 全文唯一、稳定；`page` 为 PDF 页码（文本文件为 1）；`char_start/end` 是整篇拼接文本的偏移。

## 4. `field_skeleton.json`

```json
{
  "case_id": "...",
  "documents": [...],
  "dimensions": [{"dimension_id": "...", "name": "...", "definition": "...",
                  "comparability": "...", "comparability_basis": "...", "keywords": ["..."]}],
  "candidates": [{"doc_id": "D1", "dimension_id": "evaluation_metric",
                  "paragraph_id": "p0007", "page": 1, "section": "3. Results",
                  "score": 3.0, "quote": "The Langmuir qmax was 120 mg/g."}],
  "matrix_template": [...],
  "coverage": [...]
}
```

候选只是定位线索：`score` 是关键词命中数，不代表语义正确；必须回原文确认。

## 5. `fill.json` 模板

```json
{
  "case_id": "...",
  "documents": [{"doc_id": "D1", "title": "...", "year": 2021, "venue": "...", "source_path": "..."}],
  "dimensions": [{"dimension_id": "evaluation_metric", "name": "评价指标", "definition": "...",
                  "comparability": "incomparable", "comparability_basis": "qmax mg/g vs degradation %"}],
  "matrix": [
    {"doc_id": "D1", "dimension_id": "evaluation_metric",
     "value": "qmax = 120 mg/g", "unit": "mg/g", "status": "reported",
     "location": {"source_document_id": "D1", "paragraph_id": "p0007", "page": 1},
     "quote": "The Langmuir qmax was 120 mg/g.",
     "context": {"task": "adsorption", "metric": "qmax", "unit": "mg/g",
                 "material": "rice-husk biochar", "pollutant": "methylene blue", "budget": ""},
     "note": ""}
  ],
  "agreements": [
    {"topic": "...", "statement": "...", "strength": "strong",
     "support": [{"doc_id": "D1", "paragraph_id": "p0003", "quote": "..."},
                 {"doc_id": "D2", "paragraph_id": "p0003", "quote": "..."}]}
  ],
  "conflicts": [
    {"topic": "...", "type": "method_diff",
     "positions": [
       {"doc_id": "D1", "claim": "...",
        "evidence": {"doc_id": "D1", "paragraph_id": "p0009", "quote": "..."},
        "context": {"task": "adsorption", "metric": "qmax", "unit": "mg/g"}},
       {"doc_id": "D2", "claim": "...",
        "evidence": {"doc_id": "D2", "paragraph_id": "p0009", "quote": "..."},
        "context": {"task": "adsorption", "metric": "qmax", "unit": "mg/g"}}
     ],
     "resolution": "能否归并、依据、下一步", "can_merge": false}
  ],
  "synthesis": {
    "certainty": [{"statement": "...", "support": ["D1", "D2"],
                   "evidence_refs": ["D1:evaluation_metric", "D2:evaluation_metric"]}],
    "conditional": [{"statement": "...", "condition": "...", "support": ["D1"],
                     "evidence_refs": ["D1:conditions"]}],
    "unresolved": [{"question": "...", "why": "...", "what_needed": "..."}]
  },
  "coverage": [{"doc_id": "D1", "blocks_total": 11, "blocks_read": 11,
                "sections_read": ["Abstract", "Methods", "Results", "Conclusion"],
                "dimensions_reported": 8, "dimensions_not_reported": 0}],
  "uncertainties": [{"uncertainty": "...", "impact": "...", "resolution": "..."}],
  "missing_info": [{"item": "...", "why": "...", "impact": "..."}]
}
```

## 6. `result.json`

`compare.py` 在 fill 基础上：

- 补全 `matrix` 为全网格；
- 每格加 `evidence_status`（exact/near/missing/not_applicable/missing_quote…）与 `evidence_ratio`；
- `dimensions` 加 `comparability` 审计结果（`checks.comparability`）；
- `checks`：

```json
{
  "matrix_counts": {"cells": 24, "reported": 22, "not_reported": 2, "unclear": 0,
                    "exact": 22, "near": 0, "missing": 0, "auto_filled": 0},
  "comparability": [{"dimension_id": "evaluation_metric", "declared": "incomparable",
                     "audited": "incomparable",
                     "differences": [{"key": "metric", "values": ["qmax", "degradation_rate"]}]}],
  "conflicts_by_type": {"method_diff": 1, "measurement_diff": 1, "true_contradiction": 1},
  "agreements_count": 2,
  "synthesis_counts": {"certainty": 2, "conditional": 2, "unresolved": 2},
  "coverage": [...],
  "failures": [],
  "notes": []
}
```

失败项必须保留，不得为了 `success` 删除。

## 7. 引用语法

- 矩阵格：`D1:evaluation_metric`
- 段落：`D1:p0007`
- 对象：`{"doc_id": "D1", "dimension_id": "evaluation_metric"}`
- 支持文档：`"D1"` 或 `{"doc_id": "D1"}`

`synthesis.evidence_refs` 只接受前三种；纯文档 id 不能当证据引用。

## 8. 单位与口径

| 指标 | 单位 | 备注 |
|---|---|---|
| 吸附容量 qmax | mg/g | 与 mmol/g 换算需摩尔质量；没有就标不可比 |
| 去除率 | % | 必须写初始浓度、时间、剂量 |
| 降解率 | % | 必须写光源、光强、时间 |
| 速率常数 k | min^-1 | 与 qmax 不可互换 |
| 成本 | USD/kg、CNY/批 | 同币种同口径才可比较 |

同一维度的 `context.unit` 要能对齐；不能对齐就 `incomparable`。
