# 冲突分类与归因

## 1. 五分类

| type | 判据 | 典型例子 | 处置 |
|---|---|---|---|
| `method_diff` | 方法/体系不同 | 批式 vs 柱式；静态 vs 动态；Langmuir vs Freundlich；UV vs 可见光 | 分层报告，不合并；建议统一方法 |
| `sample_diff` | 样本/材料/批次/来源/剂量不同 | 不同稻壳生物炭批次；不同染料；不同土壤；不同样本量 | 子集比较；不外推；记录批次 |
| `definition_diff` | 同一词定义不同 | 「去除率」= 吸附去除 vs 总去除（含降解）；qmax vs qe；CV 定义不同 | 先统一口径，再比较；不能统一就不可比 |
| `measurement_diff` | 同口径但测法/仪器/拟合不同 | qmax 120 vs 95 mg/g，同材料同协议不同实验室；分光 vs 色谱 | 保留差异；要原始数据/第三方复核；不平均 |
| `true_contradiction` | 同任务、同材料、同指标、同条件，结论方向相反 | 同 pH 区间，一篇说 qmax 随 pH 升，另一篇说降 | 不强行归并；列未决；需重复实验 |

## 2. 归因优先级

题面给定：**方法差异 > 样本差异 > 定义差异 > 测量差异 > 真实矛盾**。

决策顺序：

1. 先看方法/体系是否不同 → `method_diff`；
2. 再看样本/材料/批次/剂量 → `sample_diff`；
3. 再看同一词定义是否不同 → `definition_diff`；
4. 再看同口径测法/仪器/拟合 → `measurement_diff`；
5. 只有前四类都排除，才 `true_contradiction`。

能归因到前四类的，不要标真实矛盾。真实矛盾是「排除了方法/样本/定义/测量差异后，结论方向仍相反」。

## 3. 归因证据

每条冲突至少要有：

- `topic`：一句话说清冲突点（「pH 对 qmax 的方向」）；
- `positions[]`：≥2 个立场，每个有 `doc_id`、`claim`、`evidence{paragraph_id,quote}`；
- `resolution`：能否归并、依据、下一步；
- `can_merge`：布尔；
- `context`（建议）：`task/metric/unit/material/pollutant/budget`。

`true_contradiction` 的 `context` 必须一致：同 task、同 metric、同 unit。若 context 不同，脚本会报错，要求改归因。

## 4. 处置模板

### method_diff

> 两文方法不同（批式 vs 柱式），qmax 不可直接比较；保留各自条件，建议在批式子集内比较，或统一为批式后复测。

### sample_diff

> 材料/批次/染料不同，不能合并容量；只能在同材料同染料子集内比较；外推需注明边界。

### definition_diff

> 「去除率」定义不同（吸附去除 vs 吸附+降解），数值不可比；先统一为「吸附去除率」再比较，或标 `incomparable`。

### measurement_diff

> 同材料同协议，qmax 120 vs 95 mg/g，差异可能来自等温线拟合/仪器/批次；不平均，保留两值；需原始等温线与第三方复核。

### true_contradiction

> 同材料、同任务、同指标、同 pH 区间，方向相反；现有证据无法归因；列为未决，需第三方同协议重复，并核验 pH 缓冲、平衡时间、批次。

## 5. 反模式

| 反模式 | 问题 | 正确做法 |
|---|---|---|
| 「两文结论相反」但不给条件 | 无法复核 | 写清 task/metric/unit/conditions |
| 把不同材料 qmax 平均 | 伪共识 | 标 sample_diff / incomparable |
| 把 qmax 与降解率换算 | 单位不可换算 | 标 incomparable，只做旁证 |
| 用「总体来看」合并 | 掩盖不可比 | 分层结论，条件性写条件 |
| 真实矛盾硬说「一致」 | 过度概括 | 列 unresolved，can_merge=false |
| 只引摘要句 | 证据层级低 | 引 Results/Conclusion 具体段，带 paragraph_id |

## 6. 与共识的边界

- 共识要求 ≥2 篇独立支撑、同口径、quote exact；
- 同一篇的多个段落不算多篇；
- 同一论文多版本（预印本/正式版）算同一证据来源，不能重复计票；
- 冲突立场可以引用与共识相同的段落，但要在 `positions` 写清不同主张。

## 7. 检查清单

- [ ] type 在五类内；
- [ ] ≥2 个立场，doc_id 不同；
- [ ] 每个立场有 claim + paragraph_id + quote；
- [ ] resolution 写清「能否归并 + 依据 + 下一步」；
- [ ] can_merge 是布尔；
- [ ] true_contradiction 的 task/metric/unit 一致；
- [ ] 没有把方法/样本/定义/测量差异误标为真实矛盾。
