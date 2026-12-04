# 边界与修法

## 1. 找不到 workorder

`ingest.py` 先试 `--workorder`，再在 `/input` 递归找 `comparison-workorder.json`。仍找不到：

- 列出 `/input` 文件，确认是否叫 `comparison-workorder.json` / `workorder.json` / `case.json`；
- 用 `--workorder` 显式指定；
- 不要把 `task.md` 当 workorder，也不要用 `case.json` 的方案字段硬套。

## 2. PDF 无文本/扫描件

`ingest.py` 依次尝试 pypdf、PyPDF2、pdfplumber、PyMuPDF、`pdftotext`。全失败：

- `needs_ocr=true`，blocks 为空文本；
- 先 OCR（平台若提供 OCR 工具，按工具说明；没有就写 `uncertainties` 并标 `partial`）；
- OCR 文本的 quote 可能只能到 near；`selfcheck` 允许 near 但会 warn，需人工复核；
- 不要把空文本写成「未报告」——这是解析失败，不是作者没写。

## 3. PDF 加密/损坏

- `extract_engine` 记录失败原因；
- 该文档矩阵格标 `unclear` 或 `not_reported`，note 写「PDF 无法解析」；
- `coverage.blocks_total=0`，`blocks_read=0`；
- `status=partial`，`uncertainties` 写清哪篇缺失。

## 4. 文档主题不相关

- 保留 documents 与矩阵行；
- 每维 `not_reported`/`unclear`，note 写「主题不相关」；
- 不纳入 agreements/conflicts；
- `uncertainties` 写「D4 与任务不相关，未纳入共识」；
- 不要为了凑「多文档」把不相关论文塞进结论。

## 5. 同一论文多版本

- 用不同 `doc_id`（D1_preprint / D1_published）；
- `uncertainties` 写版本关系与更新日期；
- 共识计数按研究去重，不能同一研究算 2 篇；
- 版本结论不同：先看方法/样本/定义差异；都相同才考虑 measurement_diff/true_contradiction。

## 6. 指标/单位不可换算

- qmax mg/g 与 mmol/g：需要吸附质摩尔质量与分子量；没有就 `incomparable`；
- 去除率 % 与 qmax mg/g：没有初始浓度/体积/剂量就无法换算；不要写「约等于」；
- 降解率 % 与速率常数 k：不同量纲；不能互换；
- 不同币种：没有汇率与年份，不合并。

处理：`status:"incomparable"` 或维度 `comparability:"incomparable"`；在 `comparability_basis` 写清「缺 X 无法换算」。

## 7. 某维度全篇未报告

- 整列 `not_reported`，每格 note 写原因；
- `dimensions.comparability` 可标 `partially_comparable`，`comparability_basis` 写「该维无可用证据」；
- 不要删维度；删维度等于掩盖「没比较」；
- `checks.comparability` 会显示 `reported_cells` 少于文档数。

## 8. 文档重复/同一 DOI

- 先按 DOI/标题/哈希去重；
- 若保留两行，`uncertainties` 写「D1/D1b 为同一论文，共识不重复计票」；
- 不要用重复文档抬高 agreements 的支撑数。

## 9. 长文档/多表

- `blocks.json` 已按段落切；只读候选段与关键章节；
- 表格：`location.table` 记表号，`paragraph_id` 指表题/表注段；
- 图：`location.figure` 记图号，quote 用图注；
- 不要因为表格难读就编数值；读不到标 `unclear`。

## 10. 结论矛盾无法归因

- 标 `true_contradiction`，`can_merge:false`；
- `resolution` 写「同任务/同材料/同指标/同条件，方向相反；现有证据无法归因」；
- 进 `synthesis.unresolved`，写 `why` 与 `what_needed`；
- 不要用「可能」「也许」把它写成确定性结论。

## 11. 矩阵漏格

`compare.py` 会把缺格补成 `not_reported` 并标 `auto_filled`，同时把 `status` 降为 `partial`。修法：

- 回 `fill.json` 补该格（reported 或 not_reported + note）；
- 不要删 `auto_filled` 字段或改脚本；
- 全网格是硬要求，不能只填「有话说」的格。

## 12. quote 回验失败

`evidence_status`：

- `exact`：归一化后逐字命中；
- `near`：模糊 ≥0.82，需人工复核；
- `missing`：找不到，视为编造风险；
- `missing_quote` / `missing_paragraph_id` / `paragraph_not_found`：四件套缺失。

修法：

- 回原文复制整句，不要手打；
- 确认 `doc_id` 与 `paragraph_id` 对应；
- OCR 文本标 near，并在 `uncertainties` 说明；
- 不要为了 exact 改原文。

## 13. 运行超时

- 先 `ingest`，只读 `case_brief.md`；
- `extract_fields` 后只读 `field_brief.md` 的候选，不全文灌入；
- 先写全网格骨架，再逐篇补；
- `compare` 失败只修 1–2 轮；
- 900 s 内做不完：交 `partial` + 已验矩阵 + 未读章节清单，不编造。

## 14. 输出路径

默认 `/app/output/result.json`；若平台约定 `/output/result.json`，复制过去，保留 `comparison_report.md` 作为人读版。不要把示例结果当正式结果提交。
