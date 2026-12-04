# 合同字段怎么读

本题的硬约束来自组织方给的「prospective resource / price / booking contracts」，不是真实供应商报价。合同字段可能长这样，也可能换名；读的是语义，不是键名。

## 一、资源四态

| 状态词（中/英） | 含义 | 对方案的影响 |
|---|---|---|
| available / 可用 / 空闲 | 当前可用 | 仍要核对量程与档期 |
| booked / 已预约 / 排满 | 已被占用，需等档期 | 可起始日必须 ≥ 方案第一步 |
| on order / 采购中 / 货期 N 天 | 尚未到货 | 到货验收时间计入工期 |
| unavailable / 不具备 / 无 | 没有 | 需外协或替代，否则相关步骤不可行 |

「需采购」不等于「不可行」，但必须把货期与验收写进 `time_cost`；只写「可采购」而不给货期，判 `not_stated`。

## 二、价格单位

常见陷阱：

1. **每板 vs 每样本**：`unit_price_cny_per_plate = 1800` 不能直接乘样本数；先算板数（`ceil(孔数/96)`）。
2. **每台时 vs 每天**：`600 CNY/day` 与 `80 CNY/hour` 不能混用；先统一到天。
3. **含耗材 vs 不含**：合同写「试剂盒单价」时，耗材要另加；缺耗材价就判 `not_stated`，不要估。
4. **阶梯价/最低起订量**：合同给 `min_order` 时，实际成本按起订量算，不按需求算。

成本核算顺序：`总孔数/板数 → 试剂盒数 → 耗材 → 检测费 → 返工缓冲`，每一步用 `arithmetic` 记 operands。

## 三、时间

- `lead_time_days`：下单到到货，不等于「可用」；还要加验收/校准。
- `booking_window_days` / `booked_until_day`：设备可用的最早日期；方案第 1 天要用设备就冲突。
- `turnaround_working_days`：审批/检测周转按**工作日**算，遇到周末要顺延；没有日历信息时按「工作日≈自然日」保守处理，并在 uncertainties 说明。
- 方案只写步骤时长、不写等待周期：`time_cost` 判 `not_stated`，不能拿「步骤和」当总工期。

## 四、样本量

- `available_samples`：可用样本份数；技术重复（同一样本多个孔）不重复消耗样本，生物学重复才消耗。
- `sample_volume_ul` × 份数 vs 每份需求：体积不够要判 `violated`。
- 样本保存条件（−80 ℃、冻融次数）没写：进 `missing_info`，不默认满足。

## 五、预算

- `budget_cny` 是上限，不是报价；方案自报 `budget_cny` 要与合同口径一致。
- 方案自报成本低于合同算出的成本 → `conflict`（两处都记），不要取平均。
- 预算含税/不含税、含人工/不含人工：合同没写就进 uncertainties，不要默认。

## 六、伦理与安全

| 合同写法 | 判据 |
|---|---|
| `approval_required: true` + `turnaround_working_days: 15` | 审批是硬前置；未获批 → `violated` |
| `status: "未提交" / "pending" / "in progress"` | 未获批，不得开工 |
| 有批件号/批准日期 | `met`，但仍要核对批件范围（样本类型、数量） |
| `approval_required: false` + 明确「无人体/动物样本」 | `met`；若方案实际用了人样本 → `conflict` |

危险试剂（强酸、有机溶剂、放射性）没有安全评估/SOP：`not_stated`，不是 met；废液处置没写：进 `missing_info`。

## 七、契约缺失时

不要用「经验价」补。做法：

1. 在 `missing_info` 写「缺 X 的单价/货期/审批状态」；
2. 把相关约束标 `not_stated`；
3. 在 `uncertainties` 写「无法核算，需组织方补充合同字段」；
4. 仍可给出 `conditional`，但条件必须写「补齐 X 后再核算」，不能给具体金额。
