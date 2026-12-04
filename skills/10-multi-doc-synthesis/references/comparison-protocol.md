# 比较与整合规程

## 1. 先建维度，再填矩阵

维度不是「论文写了什么」，而是「比较任务需要什么」。每维必须：

- `dimension_id`：稳定英文 id；
- `name`：中文名；
- `definition`：可操作定义（别人能按同一规则填）；
- `unit_rule`：期望单位/口径；
- `comparability`：`comparable` / `partially_comparable` / `incomparable`；
- `comparability_basis`：为什么可比/不可比，引用具体差异。

默认 8 维见 `SKILL.md`。workorder 给了维度就用 workorder，不要自创替代；语料没有的写 `not_reported`。

## 2. 矩阵填写顺序

1. 先复制 `fill_template.json`，得到 `documents × dimensions` 全网格；
2. 按文档读 `blocks.json`，用 `field_brief.md` 的候选定位；
3. 每格先判 `status`：
   - 原文明确报告 → `reported`；
   - 原文没有该维度 → `not_reported`，`note` 写原因；
   - 原文有相关表述但口径不清 → `unclear`，`note` 写歧义；
4. `reported` 格填 `value/unit`，复制 `location{source_document_id,paragraph_id,page}` 与 `quote`；
5. 填 `context`（task/metric/unit/material/pollutant/budget）；
6. 全网格填完再写 agreements/conflicts/synthesis。

不要「读到哪篇写哪篇」：先全网格，避免漏格。

## 3. 证据锚点规则

- `location.source_document_id` 必须等于行 `doc_id`；
- `location.paragraph_id` 必须是 `blocks.json` 中真实存在的 id；
- `quote` 必须是该段落原文的逐字子串（脚本会 exact/near/missing 回验）；
- 数值格：`value` 写「指标 = 数值 单位」，`unit` 单独写单位；quote 至少包含数值与单位；
- 表格/图：`location.table` 或 `figure` 可加，但仍需 `paragraph_id` 指向表题/图注段；
- 不要用摘要句替代 Results 句；摘要只能作为辅助，不能作为唯一证据。

## 4. 可比性判定

逐维看六个键：

### task

- 同一任务：都是吸附、都是降解、都是毒性测试；
- 不同任务：吸附 vs 光催化降解 → `incomparable`，只做旁证。

### metric

- 同一指标：qmax、去除率、降解率、k；
- 不同指标：qmax vs 降解率 → `incomparable`；
- 同一指标不同表达：qmax mg/g vs mmol/g → 有摩尔质量才换算，否则 `incomparable`。

### units

- 同指标同单位 → 可比；
- 同指标不同单位 → 有换算依据才可比，否则 `incomparable`；
- 复合单位（pH/°C/h/rpm）只作条件摘要，不用于数值合并。

### material

- 同一材料/同一来源/同一批次 → 可定量；
- 不同材料 → 定性比较，不合并容量；
- 同一材料不同批次 → `sample_diff`，保留差异。

### pollutant

- 同一染料/污染物/数据集 → 可比；
- 不同染料/数据集 → 不合并；
- 同一染料不同浓度 → 记录浓度，子集比较。

### budget

- 同币种同口径（材料/能耗/总成本）→ 可比；
- 不同币种/口径 → 不合并，标 `partial` 或 `not_reported`。

硬规则：任一键根本不同，就不要把数值写进「确定性结论」；只能写条件性结论或旁证。

## 5. 覆盖

`coverage[]` 是「读了什么」的账本：

- `blocks_total`：该文档总段落；
- `blocks_read`：实际读过的段落（≤ total）；
- `sections_read`：读过的章节（Abstract/Methods/Results/Conclusion/Limitations）；
- `dimensions_reported/not_reported`：矩阵计数。

只读摘要时 `sections_read` 只写 Abstract，`blocks_read` 只写摘要段数；不能冒充全文。扫描件 `needs_ocr=true` 要在 uncertainties 说明。

## 6. 同一论文多版本

- 预印本/正式版/会议版用不同 `doc_id`；
- 在 `uncertainties` 写版本关系（哪版更新、哪版被撤）；
- 共识计数时同一研究只算 1 篇，不能因版本多重复计票；
- 若版本结论不同，按 `sample_diff`/`method_diff`/`definition_diff` 归因，不直接标真实矛盾。

## 7. 主题不相关文档

- 保留 `documents` 与矩阵行，不能悄悄删；
- 每维写 `not_reported` 或 `unclear`，note 写「主题不相关/未涉及该维」；
- 在 `uncertainties` 写「D4 与任务主题不相关，未纳入共识」；
- 不要为了凑数把不相关文档塞进 agreements。

## 8. 数值合并的边界

允许：

- 同任务、同指标、同单位、同材料/污染物，做范围/均值比较；
- 子集内比较（如仅 pH 7、仅同一材料）；
- 定性排序（高/中/低），但写清依据。

不允许：

- 不同材料 qmax 求平均；
- 不同染料去除率合并；
- qmax 与降解率换算；
- 不同 pH 区间的方向结论说成「一致」；
- 用「总体来看」跳过条件。

## 9. 整合结论的写法

确定性：

> D1 与 D2 使用同一稻壳生物炭、同一批式吸附协议，均报告 Langmuir qmax；材料与方法层面可直接对照。

条件性：

> 在 pH 5-7、25 °C、同一材料条件下，pH 对 qmax 的方向存在真实矛盾；只有第三方同协议重复后才能判定方向。

未决：

> pH 5-7 内 qmax 随 pH 升高还是降低？现有两文同材料同协议但方向相反，无法归因；需要第三方重复与 pH 缓冲核验。

每条确定性结论必须能指到矩阵格；不能指到矩阵外的「常识」。

## 10. 常见错误

| 错误 | 后果 | 修法 |
|---|---|---|
| 只填有内容的格 | 漏未报告事实 | 全网格，not_reported 写 note |
| quote 从摘要抄 | 证据层级低 | 用 Results/Conclusion 段 |
| paragraph_id 写页码 | 无法回验 | 用 blocks.json 的 pXXXX |
| 不同材料合并 | 伪共识 | 标 sample_diff/incomparable |
| 真实矛盾硬归并 | 过度概括 | can_merge=false，列 unresolved |
| 只读摘要 | 覆盖造假 | blocks_read/sections_read 如实写 |
| 同一论文多版本重复计票 | 共识虚高 | 按研究去重 |
