---
name: multi-doc-comparison
description: 把多篇论文/文档做成可复核的比较与整合：统一维度表、doc×dimension 证据矩阵（每格带 paragraph_id 与 quote）、先判可比性再比较、冲突五分类归因、分层整合结论。触发词：多文档比较、论文对比表、方法矩阵、共同字段抽取、跨文档证据、冲突归因、文献整合、comparison matrix、multi-document synthesis。
---

# 多文档比较与整合

## 0. 解决什么

输入 `comparison-workorder.json` + 多篇论文（PDF/文本/结构化），输出：

- 统一的比较维度定义（每维写清口径与可比性）；
- `doc_id × dimension` 证据矩阵，每格有 `value`、`location`（含 `paragraph_id`）、`quote`；
- 共识（≥2 篇支撑）与冲突（五分类 + 归因 + 处置）；
- 分层整合：确定性 / 条件性 / 未决；
- 覆盖情况、不确定性、可复核的 `checks`。

**核心机制：先判「能不能比」，再比较。** 不同任务、指标、单位、材料、污染物、预算的数值，不合并；只做定性对照或标 `incomparable`。模型写判断，脚本验证据、查矩阵完整性、验整合结论是否越界引用。

**A/B 对照下强在哪**（同论文、同维度、同预算）：不加载 Skill 的基线常常把不同体系、不同单位、不同去除对象的数值直接拼成一张表，也不标注哪些格根本没报告；本作品先把口径写进 `dimensions[].comparability`，逐格保留 `location`+`quote`，再把没报告的格显式标 `not_reported`，最后由脚本核对矩阵完整性与整合结论是否引用了矩阵外的内容。差异可逐格抽查，不靠通读全文判断。

## 1. 触发与边界

触发：用户要求比较多篇论文/文档、建对比表/方法矩阵/证据卡片、归纳共识与冲突、做文献整合，或提供 `comparison-workorder.json` + corpus。

不适用：单篇论文摘要、单篇问答、纯翻译、纯数据抽取（没有跨文档比较）。单篇摘要不能冒充多文档比较。

红线：

- 不把不同样本、条件、材料、染料、数据集、指标的数值合并成一个结论。
- 不用综述口吻掩盖单篇证据不足。
- 不遗漏「某篇未报告该维度」；未报告要留格、写原因。
- 不只给摘要级比较；每个 reported 格必须能回到具体段落。
- 不编造页码、段落、引句、 DOI、年份。

### 1.1 迁移到相邻任务

同一套「先判可比性、再建矩阵、最后归因」可迁移：

- 竞品/技术调研：把论文维度换成产品参数、价格口径、测试条件与上市时间；预算与样本量换成报价区间和市场份额来源，仍按同一币种/同一口径比较。
- 临床指南比较：维度换成人群、干预、结局、证据等级与推荐强度；不同人群/剂量不得合并，冲突优先归 `definition_diff` 或 `true_contradiction`。
- 专利/标准比对：维度换成权利要求范围、优先权日、适用地区与强制条款；日期和地区不同先判 `incomparable`，不做数值合并。
- 换任务只换维度字典与可比性键，不放松三条硬规则：没有原文锚点不填 reported、可比性未判不比数值、关系层为空就写 partial。

## 2. 输入

默认：

| 路径 | 必需 | 说明 |
|---|---|---|
| `/input/comparison-workorder.json` | 是 | 任务、文档清单、维度定义、可比性键、output_contract |
| `/input/` 语料 | 是 | PDF/TXT/MD/JSON/CSV/HTML/DOCX；正式案例给原始 PDF |
| `/input/task.md` | 否 | 题面补充 |

workorder 常见字段：

```json
{
  "case_id": "...",
  "task": "比较任务",
  "documents": [{"doc_id": "D1", "title": "...", "year": 2021, "venue": "...", "path": "papers/D1.pdf"}],
  "dimensions": [{"dimension_id": "evaluation_metric", "name": "评价指标", "definition": "...",
                  "comparability": "incomparable", "comparability_basis": "..."}],
  "comparability_keys": ["task", "metric", "units", "material", "pollutant", "budget"],
  "output_contract": ["case_id", "status", "..."]
}
```

别名：`documents/corpus/papers/files`、`dimensions/comparison_dimensions/fields`、`doc_id/source_document_id/id`、`path/source_path/file`。识别不到会 WARN，不静默编造。

## 3. 输出契约

`result.json` 顶层：

| 字段 | 类型 | 要求 |
|---|---|---|
| `case_id` | str | 原样回填 |
| `status` | str | `success` / `partial` / `cannot_determine` / `refused` |
| `status_reason` | str | 写清文档数、维度数、格数、失败项 |
| `documents[]` | list | `doc_id`、`source_document_id`、`title`、`year`、`venue`、`source_path`（相对）、`format` |
| `dimensions[]` | list | `dimension_id/name/definition/comparability/comparability_basis` |
| `matrix[]` | list | 每个 doc×dimension 一格：`value/unit/status/location/quote/context/note` |
| `agreements[]` | list | `topic/statement/strength/support[]`，support ≥2 篇，带 paragraph_id+quote |
| `conflicts[]` | list | `topic/type/positions[]/resolution/can_merge`，type 五选一 |
| `synthesis` | obj | `certainty[]/conditional[]/unresolved[]` 三层 |
| `coverage[]` | list | 每篇 `blocks_total/blocks_read/sections_read/dimensions_reported/not_reported` |
| `uncertainties[]` | list | 至少 1 条 |
| `evidence[]` | list | 从矩阵里 `status=reported` 且带逐字引句的格自动汇总：`cell/doc_id/dimension_id/paragraph_id/page/quote`，供第三方按格回查 |
| `limits[]` | list | 本结果的限制：未填格、needs_ocr、引句未命中、关系层为空等；非成功结果必须非空 |
| `sources` | obj | `workorder`、`documents[]`（相对路径 + sha256）、`blocks_total`、`quoted_cells` |
| `checks` | obj | 矩阵计数、证据回验、可比性审计、冲突统计、失败项 |

matrix 格：

```json
{
  "doc_id": "D1", "dimension_id": "evaluation_metric",
  "value": "qmax = 120 mg/g", "unit": "mg/g", "status": "reported",
  "location": {"source_document_id": "D1", "paragraph_id": "p0007", "page": 1},
  "quote": "The Langmuir qmax was 120 mg/g.",
  "context": {"task": "adsorption", "metric": "qmax", "unit": "mg/g",
              "material": "rice-husk biochar", "pollutant": "methylene blue", "budget": "12 USD/kg"},
  "note": ""
}
```

`status`：

- `reported`：有 value + location（doc_id + paragraph_id）+ quote；
- `not_reported`：原文没有该维度；value 空、quote 空、`note` 写为什么；
- `unclear`：原文有相关表述但无法确定口径；必须有 `note`，quote 可选。

全网格必须齐：`documents × dimensions` 每格都要有，不能只填“有话说”的格。

## 4. 执行流程

### 步骤 0：先保底，再精修（必做）

时间紧时先跑这一条，保证 `/app/output/result.json` 一定存在且结构完整：

```bash
python3 scripts/run_all.py --workorder /input/comparison-workorder.json \
    --input-dir /input --work /app/work --out /app/output
```

- `--fill` 省略时自动找 `/app/work/fill.json`；存在 → full 模式出正式结果。
- 不存在 → baseline 模式：逐格取关键词最高分句，命中写 `reported`（`quote` 必为原文逐字、`location` 带 `source_document_id` + `paragraph_id` + `page`、标 `extraction_method=keyword_baseline`），未命中写 `unclear` 并注明「不判定为未报告」；`agreements`/`conflicts`/`synthesis` 留空并进 `limits`，`status=partial`、`provisional=true`。**不会**把「没抽到」说成「文献未报告」。
- 有 workorder 缺失时写最小 `cannot_determine` 结果，不编文档与矩阵。
- 需要看中间产物时再按步骤 0b–5 手工分步；写回 `fill.json` 后重跑同一条命令即升级为正式结果。

### 步骤 0b：ingest

```bash
python3 scripts/ingest.py --workorder /input/comparison-workorder.json --input-dir /input --work /app/work
```

读 `work/case_brief.md`：

- 文档数、格式、段落数、字符数、是否需要 OCR；
- workorder 的维度与可比性键；
- 警告（缺文件、PDF 无文本、扫描件）。

每篇文档产出 `work/docs/<doc_id>/blocks.json`：

```json
{"paragraph_id": "p0007", "page": 1, "section": "3. Results",
 "text": "The Langmuir qmax was 120 mg/g.", "char_start": 1234, "char_end": 1260}
```

PDF 解析顺序：pypdf → PyPDF2 → pdfplumber → PyMuPDF → `pdftotext`。全失败时保留空块并标 `needs_ocr=true`，不编正文。

### 步骤 1：建字段骨架

```bash
python3 scripts/extract_fields.py --index /app/work/corpus_index.json --out /app/work/field_skeleton.json
```

读 `field_brief.md`：每篇 × 每维的 top-3 候选段落（含 `paragraph_id/page/quote`）。候选只是线索，不是答案；必须回原文确认。

输出：

- `field_skeleton.json`：维度定义、候选、矩阵模板、覆盖；
- `fill_template.json`：空矩阵 + 空 agreements/conflicts/synthesis，复制成 `fill.json` 再填。

### 步骤 2：先判可比性，再比较

对每个维度回答三问：

1. **任务是否相同？** 吸附 vs 光催化降解 vs 毒性测试，不是同一任务。
2. **指标与单位是否同一口径？** qmax mg/g 与降解率 % 不能换算；去除率 % 与 qmax 不能合并。
3. **材料/污染物/样本/预算是否同一？** 不同染料、不同吸附剂、不同数据集、不同币种，不能直接合并数值。

判定：

- `comparable`：任务、指标、单位、材料、污染物、预算都对齐，可做定量比较；
- `partially_comparable`：部分对齐，可定性对照或子集比较，不能合并效应量；
- `incomparable`：任务/指标/单位/材料至少一项根本不同；只做旁证，不进入定量共识。

写进 `dimensions[].comparability` 与 `comparability_basis`；矩阵格的 `context` 记录 `task/metric/unit/material/pollutant/budget`，脚本会审计。

### 步骤 3：写 `fill.json`

复制 `fill_template.json`，填：

- `documents` 元数据；
- `dimensions` 定义与可比性；
- `matrix` 全网格，每格按上面规则；
- `agreements`：≥1 条，每条 ≥2 篇支撑，quote 逐字；
- `conflicts`：每条 type 五选一、≥2 个立场、resolution、can_merge；
- `synthesis`：三层，certainty 每条 ≥2 篇且 `evidence_refs` 指向矩阵内格/段；
- `coverage`：每篇读了多少段/哪些章节/多少维有报告；
- `uncertainties`、`missing_info`。

引用写法：

- 矩阵格：`"D1:evaluation_metric"`；
- 段落：`"D1:p0007"`；
- 也可用对象 `{"doc_id":"D1","dimension_id":"evaluation_metric"}`。

### 步骤 4：compare 装配

```bash
python3 scripts/compare.py --index /app/work/corpus_index.json --skeleton /app/work/field_skeleton.json \
  --fill /app/work/fill.json --out /app/output/result.json
```

脚本会：

- 补全缺失格为 `not_reported` 并标 `auto_filled`（这会阻止 `success`）；
- 逐格回验 quote 是否真在 `doc_id:paragraph_id` 的段落里（exact/near/missing）；
- 审计维度可比性（指标/单位/任务/材料/污染物差异）；
- 检查 agreements 支撑 ≥2 篇、conflicts 类型/立场/证据、synthesis 引用是否越界；
- 算 coverage，判 `success/partial`，生成 `comparison_report.md`。

退出码 0 不代表全过；看 `checks.failures`。有失败改 `fill.json`，不要改检查器。

### 步骤 5：selfcheck

```bash
python3 scripts/selfcheck.py --result /app/output/result.json --out /app/work/selfcheck.json
```

独立断言：全网格、reported 格四件套、not_reported note、agreements ≥2 篇、conflicts 五字段、synthesis 三层与引用、coverage、`status=success` 时无失败/无 auto_filled。

### 步骤 6：交付

- 主交付 `/app/output/result.json`；`comparison_report.md` 供人读；
- 若约定 `/output/result.json`，复制过去；
- 报告写：路径、文件清单、自检输出、3 条主要风险、预计得分理由。

## 5. 默认维度字典

workorder 没给维度时用这 10 维（覆盖题目要求的「对象、数据、方法、条件、指标、结论、局限」，可按任务增删，但每维必须给定义与可比性）：

| dimension_id | 名称 | 定义 | 典型单位/口径 |
|---|---|---|---|
| `research_question` | 研究问题 | 主问题/目标 | 文本 |
| `material` | 材料/对象 | 吸附剂、催化剂、样品 | 文本 |
| `pollutant` | 目标污染物/底物 | 被吸附/降解/转化的目标物 | 文本 |
| `dataset` | 数据来源 | 数据集、样本来源、样本量 | 文本+数值 |
| `method_setting` | 方法与体系 | 批式/柱式/光催化/模型 | 文本 |
| `conditions` | 关键条件 | pH、温度、时间、剂量、光照 | 数值+单位 |
| `evaluation_metric` | 评价指标 | 主指标与口径 | mg/g、%、min^-1 |
| `main_conclusion` | 主要结论 | 方向与强度 | 文本 |
| `limitations` | 局限 | 作者写的未做项 | 文本 |
| `budget` | 成本/预算 | 材料/能耗成本 | USD/kg、CNY/批 |

workorder 自带 `dimensions` 时以它为准；自定义维度没有库定义时，`definition` 写「按 workorder 声明的「X」维度抽取；workorder 未给定义」，不替用户编定义。

字段字典要落到可比较的粒度：`qmax (mg/g)` 不是「吸附性能」，`degradation_rate (%) at 60 min` 不是「降解效果」。

## 6. 可比性闸门

比较前逐维检查六个键：

| 键 | 问题 | 不同时 |
|---|---|---|
| `task` | 吸附 / 降解 / 毒性 / 分离？ | 标 `incomparable`，只做旁证 |
| `metric` | qmax / 去除率 / 降解率 / k？ | 标 `incomparable`，不换算 |
| `units` | mg/g / % / min^-1 / mmol/g？ | 同指标不同单位才考虑换算；无换算依据标 `incomparable` |
| `material` | 同一吸附剂/催化剂/样品？ | 不同材料只能定性比较，不合并容量 |
| `pollutant` | 同一染料/污染物/数据集？ | 不同染料/数据集不合并 |
| `budget` | 同一币种/口径（材料/能耗/总成本）？ | 不同币种/口径不合并，标 `not_reported` 或 `partial` |

硬规则：

- 不能把不同材料的 qmax 平均成一个「平均容量」；
- 不能把不同染料的去除率合成「该材料去除率」；
- 不能把 qmax 与降解率换算成同一分数；
- 不能把不同 pH 区间的结论说成「一致」或「矛盾」，先看区间是否重叠。

判定表（每维各判一次，不按整篇文档一刀切）：

| 判定 | 判定条件 | 示例 | 允许的输出 |
|---|---|---|---|
| `comparable` | 六键全部对齐，且样本量/口径差异 <2 倍 | D1/D2 同为稻壳生物炭、同批式条件、同为 qmax mg/g，n=6 vs 8 | 定量比较、合并均值、算差值 |
| `partially_comparable` | 任务/指标/单位相同，但材料、样本量或条件有一部分不同 | 同指标 qmax，但材料分别为稻壳炭与咖啡渣；或样本量 6 vs 60 | 定性对照、分亚组合并；禁止跨亚组合并 |
| `incomparable` | 任务、指标、单位或污染物至少一项根本不同 | qmax mg/g vs 降解率 %；吸附 vs 光催化 | 只做旁证，不进入共识、不换算 |

判定必须写 `comparability_basis`，并在 `matrix[].context` 留同一组键；声明 `comparable` 但审计发现样本量差 ≥2 倍时，脚本直接记失败项。

## 7. 冲突五分类与归因

`conflicts[].type` 只能是：

| 类型 | 判据 | 处置 |
|---|---|---|
| `method_diff` | 批式 vs 柱式、静态 vs 动态、不同模型 | 分层报告；不合并；建议统一方法 |
| `sample_diff` | 样本/材料/批次/来源/剂量不同 | 子集比较；不外推 |
| `definition_diff` | 同一词定义不同（去除率 vs 降解率、qmax vs qe） | 先统一口径，再比较 |
| `measurement_diff` | 同口径但测法/仪器/拟合不同（qmax 120 vs 95） | 保留差异；要原始数据/第三方复核 |
| `true_contradiction` | 同任务、同材料、同指标、同条件，结论方向相反 | 不强行归并；列未决；需重复实验 |

归因优先级（题面给定）：**方法差异 > 样本差异 > 定义差异 > 测量差异 > 真实矛盾**。能归因到前四类的，不要标 `true_contradiction`。

每条冲突必须有：

- ≥2 个立场，每个有 `doc_id`、`claim`、`evidence{paragraph_id,quote}`；
- `resolution` 写「能否归并、依据、下一步」；
- `can_merge` 布尔；
- `true_contradiction` 的立场 `context` 里 task/metric/unit 必须一致，否则脚本会报错。

## 8. 共识与整合

`agreements`：

- 每条 ≥2 篇独立支撑；同一篇的多个段落不算多篇；
- `strength`: `strong`（≥3 篇、同口径、证据 exact）/ `moderate`（2 篇）/ `weak`（2 篇但条件部分重叠）；
- 支撑必须带 `paragraph_id` + `quote`，quote 逐字。

`synthesis` 三层：

1. **确定性**：≥2 篇、同口径、证据强；每条 `support` ≥2 篇，`evidence_refs` 只引用矩阵内已有格/段；
2. **条件性**：写清 `condition`（样本/材料/条件/指标），不能无条件外推；
3. **未决**：写 `question`、`why`（为什么现有证据不足）、`what_needed`（需要什么数据/实验）。

禁止：

- 用「总体来看」「综上所述」把不可比结果合并；
- 确定性结论只引用 1 篇；
- 引用矩阵里不存在的证据；
- 把 `not_reported` 当「没有该现象」。

## 9. 覆盖与未报告

`coverage[]` 每篇：

```json
{"doc_id": "D3", "blocks_total": 9, "blocks_read": 9,
 "sections_read": ["Abstract", "2. Methods", "3. Results", "4. Conclusion"],
 "dimensions_reported": 6, "dimensions_not_reported": 2}
```

- `blocks_read` ≤ `blocks_total`；只读了摘要就写只读摘要，不能冒充全文。
- 每篇至少一行矩阵；未报告格要写 `note`（「全文无 Limitations 段」「未给成本」）。
- `needs_ocr=true` 的文档要在 `uncertainties` 说明，不能把空文本当「未报告」。

## 10. 异常处理

| 情况 | 处理 |
|---|---|
| 找不到 workorder | 在 `/input` 搜 `comparison-workorder.json`；列出文件；不要拿 `task.md` 当 workorder |
| PDF 无文本/扫描件 | `needs_ocr=true`；先 OCR；OCR 不确定的 quote 标 near 并人工复核；不要编正文 |
| PDF 加密/损坏 | 记录 `extract_engine/errors`；该文档矩阵格标 `unclear` 或 `not_reported`，进 uncertainties |
| 文档主题不相关 | 保留文档与覆盖；矩阵格写 `not_reported` 或 `unclear`；不要强行纳入共识 |
| 同一论文多版本 | 用 `doc_id` 区分；在 `uncertainties` 写版本关系；不要重复计票 |
| 结论矛盾无法归因 | 标 `true_contradiction`，`can_merge:false`，进 `unresolved`；不要和稀泥 |
| 指标无法换算 | 标 `incomparable`；不写「约等于」；需要原始数据才能换算 |
| 某维度全篇未报告 | 整列 `not_reported`；在 `dimensions.comparability_basis` 写「该维无可用证据」 |
| workorder 维度与语料不匹配 | 按 workorder 维度建矩阵；语料没有的写 `not_reported`；不要自创维度替代 |

## 11. 运行预算（64 requests / 900 s / 16k tokens）

1. `ingest` 一次；只读 `case_brief.md` 与需要的 `blocks.json`；
2. `extract_fields` 一次；用 `field_brief.md` 的候选定位，不全文灌入；
3. 先写矩阵骨架（全网格），再逐篇补 reported 格；不要边读边写综述；
4. `compare` 后按 `checks.failures` 修 1–2 轮；
5. 大 PDF 分页/分段读，只取候选段；
6. 900 s 内做不完：先交 `partial` + 已验矩阵，明确未读章节，不编造。

## 12. 自检清单

- [ ] `ingest`、`extract_fields`、`compare`、`selfcheck` 都跑过；
- [ ] 全网格 `documents × dimensions` 无缺格、无重复；
- [ ] 每个 reported 格有 value + doc_id + paragraph_id + quote，quote exact；
- [ ] 每个 not_reported 格有 note，quote 为空；
- [ ] 每个维度有定义与 comparability；incomparable 有依据；
- [ ] 至少 1 条 agreement，每条 ≥2 篇、quote exact；
- [ ] 每条 conflict 有 type/resolution/can_merge/≥2 立场/证据；
- [ ] synthesis 三层非空；certainty ≥2 篇；refs 都在矩阵内；
- [ ] coverage 覆盖每篇；blocks_read ≤ blocks_total；
- [ ] `checks.failures` 为空才 `success`；有 auto_filled 必须 `partial`；
- [ ] 示例结果含 `EXAMPLE` 标记，`selfcheck --example` exit 0。
