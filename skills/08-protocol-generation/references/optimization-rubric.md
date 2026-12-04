# 质控口径与优化评分（内部使用）

> 这是本 Skill 的自评口径，用于把方案改到「可复核」；不是官方评分公式。官方可能按字段覆盖、人工评审或 Harness 断言，最终以平台为准。

## 1. 总分 100 的构成

| 维度 | 分值 | 合格线 | 扣分点 |
|---|---:|---|---|
| 输出契约完整 | 12 | 顶层字段与 plan 子字段齐全 | 缺 status_reason/checks/uncertainties |
| 六要素齐全 | 18 | 七项全部非空 | 缺对照、缺判读、缺参数依据 |
| 假设可检验 | 8 | 有方向 + 阈值 | 「探究…的影响」 |
| 变量可测量 | 10 | 四类都有定义/测量/单位 | 只有变量名、单位缺失 |
| 对照矩阵 | 10 | ≥1 对照且 controls_for 映射混杂因素 | 自身对照、无对照 |
| 样本量与功效 | 12 | n 与 power 一致，写清 Δ/σ/α/power | n 拍脑袋、功效不足 |
| 参数可追溯 | 8 | 每个参数有依据且在域内 | 「按常规」、越界、离格 |
| 资源算术 | 8 | 数量 ≥ n 与重复 | 瓶数不够、体积不够 |
| 判读可量化 | 8 | 成功/失败判据都有数值/阈值 | 「明显改善」 |
| 风险处置 | 6 | ≥3 条，五字段齐全 | 只有风险名，无残留 |
| 优化可量化 | 4 | ≥1 条，收益可测 + 成本 | 「更科学」 |
| 证据回验 | 4 | 引句 exact/near | 编造引文、来源路径不存在 |

硬惩罚：

- 编造价格/货号/审批/文献数值：−15/项，且不得 `success`；
- 伦理未确认却写已批准：−15，`partial`；
- `status=success` 但 `checks.consistency_failures` 非空：−20（不诚实）；
- 参数越界：−8/项；
- 资源不足：−8/项；
- 无对照：−10；
- 判读不可量化：−8；
- n 与 power 不符：−8。

目标 ≥90：允许 1–2 个软缺口（如证据 not_provided），不允许硬违反。

## 2. 提分优先级

1. 先补硬结构：对照、判读、参数依据、n；
2. 再把 `rationale` 写成「选择 → 依据 → 排除的替代解释」；
3. 再把 `optimizations` 写成「相对 vX：改动 → 可测收益 → 成本」；
4. 最后补证据引句（exact 优先，near 要人工复核）。

## 3. `status` 判定

| 状态 | 条件 |
|---|---|
| `success` | 六要素全、consistency 0 失败、契约覆盖 ≥0.9 |
| `partial` | 有硬缺口但方案主体可读；缺对照/判读/参数越界/资源不足/伦理未确认 |
| `cannot_determine` | 假设与步骤都缺失：不代拟实验设计，只报缺什么 |

`partial` 不是失败，是诚实降级；但 `status_reason` 要写清缺什么、怎么补。

## 4. 版本对比的写法

`candidate_versions` 每项：

```json
{"plan_id": "v2", "completeness": "6/7",
 "missing_elements": ["readout.stat_method"],
 "gaps": ["parameters.light_intensity: 缺取值依据"]}
```

只能写结构审计，不写「v2 更好/更差」这种没有数据支撑的结论。科学优劣放到 `rationale` 与 `optimizations` 里论证。

## 5. 最终报告建议

`plan_report.md` 按以下顺序：

1. 状态与一句话结论；
2. 假设；
3. 变量四类；
4. 分组表（含 n、对照类型、controls_for）；
5. 参数表（值/单位/依据）；
6. 功效与 n；
7. 优化点表（change/why/gain/cost）；
8. 风险表（likelihood/impact/mitigation/residual）；
9. 检查结果（失败项、证据 exact/near/missing、契约覆盖）；
10. 仍需确认项。

## 6. 不要做的「提分」动作

- 把 `partial` 硬改成 `success`；
- 删掉 `checks.consistency_failures`；
- 把 `missing_info` 写成空数组；
- 给每个参数都写 `basis:"literature"` 但无来源；
- 把 `expected_gain` 写成「显著提升」；
- 用更多组数掩盖没有对照；
- 用 technical replicate 把 n 堆大。
