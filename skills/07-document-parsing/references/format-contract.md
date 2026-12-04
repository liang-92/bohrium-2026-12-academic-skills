# 输出契约

## 顶层字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `case_id` | str | 取自 `case.json`；没有则 `unknown` |
| `status` | str | `success` / `partial` / `cannot_determine` / `refused`（交付前按 case 的 `status_enum` 映射，`cannot_determine` 与 `refused` 映射为 `unable`） |
| `status_reason` | str | 人可读的一句话，写清为什么不是 success |
| `document` | obj | `page_count`、`title`、`authors`、`authors_uncertain`、`pages[]`（每页 `page/width/height/rotation/no_text_layer`；`no_text_layer` 指原始页无文字层，OCR 成功后仍为 `true`。OCR 页另带 `ocr_used/ocr_engine/ocr_confidence/ocr_lines`，供抽样核对） |
| `blocks` | arr | 统一阅读单元，见下；表格块 `text="[TABLE n]"` 且 `caption_block` 回指，caption 块带 `table_id`/`caption_for`，表题只保留一处文本 |
| `structure` | obj | `sections[]`：`title/level/start_block/end_block/start_page/end_page`；OCR 页补回的编号标题另带 `source="ocr_heuristic"` 与 `confidence`，不冒充字体层级 |
| `tables` | arr | `table_id/table_no/page/pages/bbox/n_rows/n_cols/cells[]/caption/detection/confidence` |
| `formulas` | arr | `formula_id/number/page/bbox/latex/raw_text/latex_confidence/dropped_chars` |
| `references` | arr | `ref_id/marker/year/has_doi/block_id` |
| `evidence_index` | arr | `{claim, anchors[]}` 的索引，锚点可落到 block/table cell/formula |
| `checks` | obj | coverage/cross_engine/encoding/no_text_layer/geometry/tables/page_order + `totals` |
| `uncertainty` | obj | 分类列：未报告、无法判断、材料冲突 |
| `gap_report` | arr | 每个缺口：`page/kind/severity/detail/impact/next` |
| `change_log` | arr | 本次运行做过什么（合并、降级、重试） |
| `provenance` | obj | `inputs`（相对输入根）、`input_root`（相对当前工作目录，跨目录退化为 basename）、`scripts` |
| `main_result` | obj | 审阅方直接读取的紧凑主结果；`tables[]` 含 `cells/cell_count/merged_cell_count/data_rows` |

## block

```json
{
  "block_id": "p01-b004",
  "page": 1,
  "bbox": [50.0, 121.74, 283.63, 313.09],
  "text": "…",
  "type": "paragraph",
  "role": "body",
  "order": 4,
  "font_size": 10.1,
  "break_reason": "vertical-gap",
  "spans": [...]
}
```

`type` 约定：title / heading / paragraph / table / table-caption / figure / figure-caption / formula / reference / header / footer / page-number。文本块的 `bbox` 一律 4 个数字，不允许缺；表格空单元格按下一节例外处理。`order` 是全局阅读序，升序。

## table cell

```json
{"row": 0, "col": 0, "rowspan": 1, "colspan": 2,
 "bbox": [310.0, 390.0, 464.0, 412.0], "text": "Group"}
```

- 合并单元格通过 `rowspan/colspan` 表达，坐标保持原样。
- 没有检出文字的格：保留 `row/col`，`bbox: null`，`text: ""`；不估算坐标，不按行号推断内容。
- `n_rows` 含表头；`data_rows = n_rows - 1`。

## 四态判定

- `success`：没有 high/medium 缺口，且所有页覆盖率 ≥ 0.95（OCR 页覆盖率记 null，不算达标分母）。
- `partial`：有 high/medium 缺口（低覆盖、无文字层、OCR 重建、表格空格、OCR 页章节层级未完整重建等），但已有可用文本。
- `cannot_determine`：一个文本块都没有；或全部页面无文字层且 OCR 未产出。
- `refused`：输入不满足前提（加密、文件损坏、脚本异常）。

## 证据写法

`evidence[]` 每条：`anchor`（页码/章节/表号/单元格/公式编号）+ `quote`（原文逐字片段）+ `note`（判定依据）。`quote` 必须能在对应 block 或单元格文本里逐字找到；找不到就说明锚点错了。
