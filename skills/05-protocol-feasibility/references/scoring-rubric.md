# 可行性评分口径

评分写死在 `scripts/feasibility.py`，目的是让「同一份方案换人复跑得到可比较结论」。`result.json` 里的 `score` 与 `score_basis` 都由脚本算，模型只提供约束状态。

## 一、公式

\[
S = \max\left(0,\ \sum_{f \in F} w_f \cdot v(s_f) - P\right)
\]

- \(F\)：七类约束，权重 \(w_f\) 见下表；
- \(s_f\)：该类的状态，\(v(\text{met})=1.0\)、\(v(\text{conflict})=0.45\)、\(v(\text{not\_stated})=0.55\)、\(v(\text{violated})=0\)；
- \(P\)：惩罚项，硬约束违反 10/项、软约束违反 5/项、缺信息 3/项。

| 约束 | key | 权重 | 硬/软 |
|---|---|---:|---|
| 假设与变量 | `assumptions_variables` | 12 | 软 |
| 对照组 | `control_groups` | 15 | 硬 |
| 设备材料 | `equipment_materials` | 18 | 硬 |
| 时间成本 | `time_cost` | 18 | 硬 |
| 参数范围 | `parameter_range` | 15 | 硬 |
| 风险与异常 | `risk_handling` | 12 | 软 |
| 伦理与安全 | `ethics_safety` | 10 | 硬 |

## 二、为什么要扣惩罚

只做加权平均会让「一项硬约束崩掉」被其他六项高分掩盖（85 分看起来还行，但方案根本开不了工）。
惩罚项保证：任何一项硬约束 `violated`，分数至少下降 10 分；配合硬约束判定，结论会落到 `infeasible` 或 `conditional`，不会被平均分洗白。

## 三、verdict 判定顺序

1. 任一硬约束 `violated` 且 `fix` 为空 → `infeasible`（没有补救路径）。
2. 分数 `<55` → `infeasible`（即使给了 fix，整体也不具备开工条件）。
3. 存在任一 `violated` / `not_stated` / `conflict` → `conditional`（列出条件清单）。
4. 七类全部 `met` → `feasible`。

`infeasible` 表示「按当前版本不能开工」，不表示「这个研究方向不行」；`conditional` 表示「改成条件清单后可开工」；`feasible` 表示「当前版本即可开工，仍需完成确认项」。

## 四、分档与校准

| 分数 | 含义 | 典型状态组合 |
|---:|---|---|
| 90–100 | 当前版本可开工 | 七类全 met；最多 1 条软约束 not_stated |
| 75–89 | 有条件可行 | 1–2 条 not_stated，无硬违反 |
| 55–74 | 需实质修改后重审 | 1 条硬违反但有明确 fix，或 3 条以上 not_stated |
| 0–54 | 按当前版本不可行 | ≥1 条硬违反且影响关键路径，或 2 条以上硬违反 |

示例（`examples/example_result.json`）：

- v1：加权 51.6；时间（伦理等待 15 天）、参数（42 ℃ 越界）、伦理（未提交）三项硬违反 −30，风险缺信息 −3 → 18.6 → 低于 55 → `infeasible`。
- v2：加权 48.6；设备（10500 > 6000 预算）、时间、伦理三项硬违反 −30，风险缺信息 −3 → 15.6 → `infeasible`。
- v3：加权 89.2；假设与风险两条缺信息 −6 → 83.2 → `conditional`，条件清单为「补功效计算」「补边缘效应处置」。

### 扣分边界三例（用于校准，不是额外权重）

1. 设备硬违反但已写可执行 fix（改租 384 孔板、货期 3 天）：设备项 18×0=0，硬惩罚 −10，其余六项全 met → 72 分，`conditional`；不能因为「有 fix」就恢复设备分。
2. 只有风险项 `conflict`（方案说 4 ℃ 保存，原文写 −20 ℃）：风险 12×0.45=5.4，软惩罚 −5，其余六项 88 分 → 88.4 分，仍 `conditional`；冲突不能用「问题不大」改成 met。
3. 七类全部 `not_stated`：100×0.55=55，缺信息 7×3=−21 → 34 分；即使没有一条 `violated`，也只能 `infeasible`，不能按「未发现反例」判可行。

## 五、评分可复现的三个前提

1. 约束状态必须由 evidence 支撑，不能凭印象；
2. 所有数值来自 case.json 的真实字段（`arithmetic` 的操作数 source 可回验）；
3. 七类权重、状态系数、惩罚值不得在运行时改动；如需改口径，必须同步改 `references/scoring-rubric.md` 与 `scripts/feasibility.py`，并在 `NOTES.md` 记录版本。

## 六、不要做的三件事

1. 不要为了「看起来客观」给 80 分却写 `infeasible`；分数与 verdict 必须同源。
2. 不要把所有方案都打成 `infeasible`；`conditional` 才是真实审查里最常见的结论。
3. 不要把 `missing_info` 的条数直接换算成分数；它只通过 `not_stated` 状态影响加权分与惩罚。
