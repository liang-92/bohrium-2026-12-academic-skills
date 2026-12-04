# NOTES：设计说明与评测记录

## 1 任务理解

题目要求把真实论文读成结构化笔记，评分把“实际效果”拆成完成度、正确性、完整性、可核验性，再加上使用增益、创新增益、可靠体验、生态贡献。四个考察点是：

- **对得上**：笔记与论文章节对齐，不是套模板。
- **留得住**：问题、设计、样本、方法条件、发现、局限都在。
- **找得回**：页码/段落/图表锚点可回查。
- **用得上**：可检索、可比较、可复用。

这四点里，最容易“看起来做到了”的是结构，最容易被识破的是锚点。所以本包把重心放在**证据链的确定性校验**：引句必须逐字命中，数字必须能在引句里找到，页码不能猜，章节不能漏，作者与复核者局限不能混。

## 2 为什么不做成“提示词模板”

如果只给一段提示词，模型每次都会写出格式相似但质量波动的笔记：引句可能被改写，页码可能被编，摘要与正文冲突时可能只挑一个。评分里的“可核验性”和“可靠体验”会直接受损。

本包的选择：

- **索引与校验全部脚本化**，不消耗模型请求，结果可复现。
- **模型只做两件事**：读指定章节、填写草稿。读什么由 `scan`/`read` 引导，写完由 `check` 拦截。
- **所有中间态落盘**：`paragraph-index.json`、`candidates.json`、`notes-draft.json`、`validation-report.json`，失败可恢复。

代价是需要用户/Agent 按 CLI 流程走，不能“一句话出结果”。但换来的是一份可以逐条点回原文的笔记。

## 3 关键设计决策

### 3.1 锚点：段落是一等公民，页码是附加坐标

PDF 页码在跨栏、附录、预印本中经常不稳定；Markdown/TXT 根本没有页码。把页码当主键会诱导编造。

本包用 `paragraph`（`P0001` 稳定编号）+ `section`（`S03`）+ `quote`（逐字引句）作为主锚点，`page` 只在材料确实有 PDF 页码时写整数，否则强制 `not_reported`。`audit` 会检查页码与段落实际页码是否一致，写错直接拦。

表格行也分配 `pid`，因此“腰围 −1.2 cm”可以直接引 Table 2 的表行，不需要把表格转述成正文。

### 3.2 数字账本：结论里的每个数字都要在引句里

`number_ledger(claim, quote)` 提取两边的数字并做缩放匹配：

- 千分位（`1,234`）、正负号、`×10^n`、`million/万`、百分号、p 值都归一化。
- `−28.4` 与 `-28.4` 视为同一个数；`31.0` 与 `31` 不是同一个数，不互相替代。
- 派生值（百分比、差值）如果不在引句里，必须写 `location.derived=true` + `derivation`，否则报错。

这条规则抓住了一类常见错误：笔记写“下降 28.4（p=0.002）”，引句却只有“p=0.002”，点估计是从别处记的。

### 3.3 局限：作者自述与复核者识别分离

- `author_stated`：必须引作者原句，证据责任在论文。
- `reviewer_identified`：必须写 `basis`，并用 `location.quote` 或 `absence_check` 证明。
- `absence_check` 是“声称未报告”的专用证据：给检索词、范围、命中数，脚本全文核对命中数是否一致。比如“未报告样本量计算”，检索 `sample size/power calculation/样本量计算/检验效能`，命中 0 才允许写。

这条设计针对评审常见质疑：“你说作者没报告，凭什么？”——凭可复现的检索。

### 3.4 冲突：双边记录，不强行裁决

摘要与正文冲突时，`conflicts[]` 同时保存 `abstract` 与 `body` 的文本、引句、锚点，`status=unresolved`，`resolution_basis` 说明暂以哪边为准、为什么。只有材料给出明确更正（勘误、正文说明）才允许 `resolved_text/resolved_data`。`scan` 的候选先按同指标、同单位、数字不等做交集，并输出 `shared_metric/shared_units`，减少跨指标误报。

示例里摘要写 31.0（95% CI −43.8 to −18.2; p=0.001），正文/Table 2 写 −28.4（95% CI −41.2 to −15.6; p=0.002）。正文可由干预组 −30.5 与对照组 −2.1 复算，摘要不能；笔记仍保留冲突，不判定摘要“错误”。

### 3.5 图表：读不出就降级

- 只有题注、没有表体/图像：`unable_to_read` + `reason` + `impact`。
- 正文只提到、材料没有：`referenced_at` 指向正文引用句，不假装读过。
- `impact=major` 会拉低 `status=partial`，防止“关键证据缺失还报 success”。

示例里 Fig. 1 只有图题、Table 1 只被正文引用，两者都标 `unable_to_read`，并在 `uncertainty` 写下一步。

### 3.6 状态：覆盖度与证据强度，不是态度

`decide_status` 的顺序：无可读段落 → `cannot_determine`；有阻断错误 → `partial`；`case` 没有 `questions` → `partial`（无法验证问题覆盖）；章节 <80%、结果 <3、问题未答完、关键图表 major、核心字段空 → `partial`；全过 → `success`。`refused` 只由调用方显式指定。

阈值（80%、3 条）是工程选择：低于 80% 通常意味着有整节没读；少于 3 条结果很难支撑“发现”字段。它们不是学术标准，可在 `audit.py` 调整。

### 3.7 输出契约映射

`case.json` 的 `output_contract` 可能是任意字段名。`audit.contract_status` 用别名表映射到固定 schema，`pack` 再写一份 `contract_status` 汇总（declared/filled/missing/extra）：

- `notes/structured_notes/paper_card` → `notes`
- `sections/section_notes` → `notes.structure`
- `findings/results` → `notes.results`
- `limitations` → `notes.limits`
- `evidence/sources` → `evidence`
- `qa/questions` → `answers`

未映射字段进 `contract_extra`，状态 `not_provided`，并注明“内容见 notes”，不静默丢失。

## 4 实现细节

### 4.1 索引

`ingest.py` 按扩展名分派解析器；每个段落带 `source_id/pid/page/sid/kind/object/order/text`。章节由标题层级构建，`is_substantive` 过滤纯容器标题（Methods/Results/Discussion 且无正文）。`attach_objects` 把题注与后续表行关联；`scan_objects` 额外发现“只被正文引用”的表/图。

### 4.2 候选扫描

`scan.py` 输出数字、局限线索、强度线索、冲突候选。冲突候选的收敛经过三轮误报修复：

- 最初把 “12 weeks” 与 “standing vs sitting” 当成冲突，因为只比较数字集合。
- 加入“效应数字必须带非时间单位 + 指标词交集”过滤后，示例收敛为 1 条真实冲突（31.0 vs −28.4）。
- 再把指标词从“数字前 7 个词”改成整句，并把 `standing desk` 这类干预术语从指标集合剔除；摘要 31.0 与 Results 正文段的 −28.4 命中，摘要 standing 19.7 不再误配讨论段的 sitting 28.4。
- 候选评分对 `kind=body` 的 Results 段落加分，优先选正文叙述而不是 Table 2 表行或讨论段复述；示例候选落在 P0025。

候选写入 `conflicts`（同时保留 `abstract_conflicts` 兼容别名），评测和下游按 `conflicts` 读取。

### 4.3 校验

`audit.py` 的 `_check_location` 是核心：

1. 引句非空且长度 ≥8；
2. 指定段落存在，`quote_match` 命中（exact 或 space_insensitive）；
3. 引句不在指定段落但在别处出现 → `E-ANCHOR-RELOCATED`，并给出实际段落；
4. 页码与段落实际页码一致，或 `not_reported`；
5. section 与段落归属一致；
6. 数字账本无缺失（结果/结论/答案/局限等强字段报错，其余告警）；
7. 数值结果的 `value` 必须逐字出现在同一引句，否则 `E-VALUE-MISMATCH`；hint 会区分“接近但不等（四舍五入）”与“可由引句数字派生”，提醒模型把派生计算写进 claim/uncertainty；
8. `direction` 与 CI 全正/全负、原文动词交叉核对，矛盾时 `E-DIRECTION-MISMATCH`（CI 跨 0 不误报 `no_change`）。

`validate_draft` 再检查核心字段、结果三件套、局限来源、章节覆盖、问题覆盖、冲突、图表、答案缺口、`absence_check`。

### 4.4 打包

`pack.py` 归一化草稿、补页码/章节、运行校验、判定状态、生成摘要、去重证据、写 coverage/field_status/contract_status/change_log，并输出 `result.md`/`result.csv`。`EXAMPLE` 只按输出路径是否在 `examples/` 下决定，避免正式结果误带。`check`/`pack` 读入 `--case` 时会用当前 case 的 `questions` 覆盖旧索引的问题列表；case 缺 `questions` 不会被旧索引“补回”。

### 4.5 自检

`selfcheck.py` 做两层：

- **结果级**：结构、四态、核心字段、结果三件套、局限分离、冲突双边、图表、问题覆盖、evidence 完整性与数字对账、`EXAMPLE` 规则、本机路径。
- **包体级**：≤50 个文件（文本 + 可选 PDF）、单文件 ≤500KB、整包 ≤2MB、文本 UTF-8、无符号链接、无本机绝对路径、`GITHUB_URL.txt` 为单行公开 URL（兼容旧的两行 URL + `SKILL.md`；未公开时用 `REPO_URL_PENDING`）、SKILL.md frontmatter。
- **`--selftest`**：构造十七个坏样本，确认校验器能拦住改引句、多写数字、非法局限来源、漏章节、编造页码、value 与引句不一致、direction 与正/负 CI 矛盾；另检查冲突候选命中摘要 31.0 vs 正文 −28.4、`conflicts` 与 `abstract_conflicts` 一致，以及 case 无 `questions` 时降级为 `partial`、pack 写 uncertainty。

## 5 示例与测试记录

示例论文为合成文本（不是真实文献，避免版权与“编造文献”问题），包含 16 个 section、41 个 paragraph、12 个实质章节、2 个可索引图表 + 1 个仅引用表。

实测结果：

- `index`：16 sections / 41 paragraphs / 12 substantive / 5 questions。
- `scan`：58 个数字候选、6 条局限线索、9 条强度线索、1 条真实冲突。
- `check`：0 errors / 0 warnings。
- `pack`：`status=success`，5 条结果、7 条局限（5 作者 + 2 复核者）、5/5 问题（4 答 + 1 未报告）、12/12 章节、43/43 锚点、39 条去重证据、78 个数字检查、0 缺失。
- `selfcheck --result`：exit 0。
- `selfcheck --selftest`：17 个坏样本全部命中预期错误码，另 7 个结构断言通过（冲突候选唯一性/命中/`conflicts` 别名一致、无 questions 两次降级、pack 的 partial 与 uncertainty）。
- PDF 样例：`examples/pdf-case/paper.pdf` 为 2 页合成文字层 PDF；`pages=2`、`page_mode=pdf_pages`、35 段、16 个 section、5,385 字符；本机 PyMuPDF 解析下摘要 Results 在 `P0009/page=1`，正文 Primary outcome 在 `P0026/page=2`，`scan` 得到 1 条 `conflicts` 候选（换解析器时段落编号可能变化，以 quote/page 为准）。该样例是测试夹具，不是真实论文；`selfcheck` 会同时校验 `anchors.json` 的 page/sid/quote 与预期候选数。

构建过程中修过的真实问题：

1. `sample` 核心字段曾按 `text/summary/type` 判断，导致有 `n/population` 仍被判空；`decide_status` 已改为按 `n/population`。
2. 示例正文最初写“干预 −28.4、对照 +2.1、组间差 −28.4”，算术上不自洽；已改为“干预 −30.5、对照 −2.1、组间差 −28.4”，让冲突只剩摘要 vs 正文一条。
3. 表格行引用时，`unit` 不在表行（在表头/题注）会触发 `W-UNIT-NOT-IN-QUOTE`；示例把单位写进表行（`Waist circumference, cm`），并允许该告警作为提示而非错误。
4. `referenced_only` 的 Table 1 曾因不在 `index.objects` 触发 `W-ANCHOR-OBJECT`；`_object_ids` 已并入 `scan_objects` 的仅引用对象。
5. `evidence` 最初按 `(pid, quote)` 去重后把 43 个锚点压成 39 条，coverage 显示 39/43 像失败；已改为 `verified=anchors_ok`、`unique_quotes=39`，语义分开。
6. `value` 只被 `is_numeric` 检查、未回查引句，`-28.0` 能混过 `-28.4`；已加 `E-VALUE-MISMATCH`，并在 selftest 固化为坏样本。
7. `direction` 原来只查合法枚举，`no_change` 能配负 CI；已加 CI 全正/全负与动词交叉检查 `E-DIRECTION-MISMATCH`，CI 跨 0 不误报。
8. case 没有 `questions` 时 `answers_complete` 仍为真，`decide_status` 直接 `success`；已改为 `partial`，并在 `uncertainty` 写 `questions` 缺口、在 warnings 记 `W-CASE-NO-QUESTIONS`；`check`/`pack` 还会用当前 case 覆盖旧索引的问题列表。
9. 按运行契约补 `environment/resources.yaml`：声明 `/input`、`/app/work`、`/app/output`、无网络、900 秒、64 次模型请求与 16384 token 上限，不写本机绝对路径。

## 6 评分维度对应

| 评分维度 | 本包的对应 |
|---|---|
| 完成度 15 | 固定 schema 全字段、12 章节覆盖、5 问全处理（4 答 + 1 未报告）、md/csv 预览 |
| 正确性 15 | 逐字引句、数字账本、单位/方向、作者/复核者分离、冲突双边 |
| 完整性 5 | 问题/设计/样本/方法条件/发现/局限/复用/不确定性 |
| 可核验性 5 | paragraph+page+section+quote、evidence 表、coverage、change_log |
| 使用增益 25 | CLI 全流程、模板、四态、可直接产 result.json、失败可恢复 |
| 创新增益 15 | 锚点双绑定、数字账本、absence_check、冲突对账、章节覆盖 |
| 可靠体验 10 | 0 errors 示例、selfcheck、明确错误码与修法、无外网依赖 |
| 生态贡献 10 | 通用 schema、可复用脚本、文档与示例、可扩展到多材料 |

## 7 已知限制

- 解析器是启发式：双栏 PDF、复杂表格、公式、扫描件可能降级；降级会写进 `warnings/uncertainty`，不静默。
- 不做语义蕴含判断：引句逐字命中不等于引句真的支持结论；这仍需要阅读者判断。脚本只能保证“话有出处”，不能保证“话说得对”。
- `absence_check` 只能证明检索词没命中，不能证明概念不存在；检索词选择需要在 `basis` 说明。
- 冲突检测是候选式：宁可少报，不把不同亚组/时点硬凑；漏掉的冲突需要阅读者补。
- 没有真实论文的版权授权，示例使用合成文本；这不影响脚本对真实 PDF 的处理，但真实材料的解析质量需单独评估。

## 8 后续可做

- 增加 `--section-batch` 一次输出多节，减少 CLI 往返。
- 增加 BibTeX/CSL JSON 导出，便于综述管理。
- 增加“引句支持度”弱判断（关键词重叠、否定词、比较方向），作为 warning 而非 error。
- 增加多篇论文的 `compare` 命令，按统一字段生成对照表。
- 增加 PDF 表格结构化（目前表行按文本行处理）。



