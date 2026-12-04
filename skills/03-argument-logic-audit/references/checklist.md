# 论证审查检查清单（四项，逐项打勾）

## 1. 主张台账 claims

- [ ] 摘要、引言末段、结果首段、讨论首段、结论各抽 1–2 条核心主张
- [ ] 每条标 `kind`：author（作者自己的）/ cited（引述他人）/ hypothetical（假设句）/ background（背景常识）
- [ ] 每条标 `strength`：descriptive / associative / causal / absolute（四档，absolute 才叫"证明/消除/治愈"）
- [ ] 每条挂证据：`result`（本文结果/表/图）、`citation`（引用编号）、`none`
- [ ] `support` 四档：direct / partial / background / none

判断口径：
- "X causes Y" → causal；"X is associated with Y" → associative；"X was 12% higher" → descriptive
- 只有本文结果能支撑 direct；引用只能算 background/partial，除非引用原文被完整核过
- 摘要主张必须能在结果中找到对应数据，否则 support=none

## 2. 证据对齐 evidence

- [ ] 逐条 claim 找本文证据（句/表/图/统计量）
- [ ] 检查证据强度是否支撑措辞：相关数据不能支撑因果句；单组前后比较不能支撑"优于"
- [ ] 检查样本范围：n=8、单中心不能支撑"all patients / 普适"
- [ ] 检查时间范围：4 周不能支撑"长期"
- [ ] 证据为 `none` 的 claim 一律进 findings（claim_overreach 或 reasoning_gap）

## 3. 推理链 reasoning

- [ ] 把核心论证写成「前提 P1…Pn → 结论 C」
- [ ] 找断点：缺前提、隐含假设未说明、替代解释未排除、必要/充分条件混淆
- [ ] 常见断点：
  - 相关→因果
  - 组内前后变化→疗效（缺对照）
  - 替代指标改善→临床获益
  - 动物/体外→人体
  - 亚组显著→全体有效
  - 无差异→无效（缺功效）
- [ ] 每条断点给"补哪一步/排除哪个替代解释"

## 4. 章节一致性 cross_section

- [ ] 引言承诺（aim/hypothesis/we will）→ 结果交付：delivered / missing / weakened
- [ ] 摘要数值 → 结果/表：逐字核对（脚本已查 L4）
- [ ] 方法口径（n、剂量、时长、终点）→ 结果口径：是否一致
- [ ] 讨论是否引入结果中没有的新数据/新结论
- [ ] 图表编号：正文引用 vs 实际图表（脚本 L6）
- [ ] 引用编号：正文 [n] vs 参考文献列表（脚本 L2）

## L1–L10 覆盖表（论证缺陷 × 规则 × 严重度）

| 规则 | 论证缺陷类型 | 默认严重度 | 输出类型 | 不覆盖的情形 |
|---|---|---|---|---|
| L1 | 观察性设计用因果/绝对断言 | major | error | hedge 句、转述他人研究不报 |
| L2 | 正文引用编号超出文献表 | major | error | 仅查编号存在性，不判断引用是否支持主张 |
| L3 | 引言承诺未在结果交付 | major | reasoning_gap | 关键词命中 ≥34% 视为已交付 |
| L4 | 摘要数值在结果中找不到 | major | fact_error | 只查数值，不查方向 |
| L4b | 摘要与结果同指标数值打架 | major | fact_error | 只在同指标、同比较口径时判 |
| L5 | 摘要强断言 vs 讨论 hedge | minor | insufficient_evidence | 需同一指标至少两个实词/四个汉字重叠 |
| L6 | 正文引用不存在的表/图 | minor | fact_error | 题注存在时只报编号不存在 |
| L7 | 图表编号跳号 | minor | norm_violation | 仅当最小题注号到最大号之间缺中间号 |
| L8 | 参考文献编号缺号/重号 | minor | norm_violation | 单条异常大数（卷号/页码）不计入 |
| L9 | 统计报告不完整（阈值 p、缺效应量/CI） | minor | reporting_gap | 无 p 值的定性稿不报 |
| L10 | 摘要与结果对同一指标方向相反 | major | fact_error | 否定句（no/not/未见）不判 |

## L1–L4b 最小反例（人工复核/自测可直接勾）

- [ ] L1：`This cohort study proves that X cures Y in all patients.`（观察性设计 + 绝对断言）
- [ ] L2：正文写 `[5]`，参考文献表只到 `[3]`（悬空编号）
- [ ] L3：引言承诺"剂量优化与 12 个月安全性"，结果只给单一剂量、4 周随访
- [ ] L4：摘要写 `57%`，结果与讨论都没有 `57%`
- [ ] L4b：摘要写 `症状评分下降 57%`，结果同一指标写 `47%`
- [ ] L5：摘要用 `demonstrates`，讨论同一指标改成 `may suggest`

## 六类审查面覆盖

| 审查面 | 最小动作 |
|---|---|
| 事实核验 | 关键数值、表号、图号逐一回查 |
| 引用支持 | 编号存在性 + 引用句与主张方向是否一致 |
| 方法设计 | 设计与主张强度是否匹配 |
| 统计报告 | 只查"结论所依赖的统计是否报告完整"，细节交统计审查 Skill |
| 论证链 | 见第 3 项 |
| 学术规范 | 局限性、伦理、数据可得性是否与结论强度匹配 |
