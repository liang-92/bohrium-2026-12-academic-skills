# 边界情况与修法

## 1. 找不到 case.json

`parse_case.py` 会先试 `--case`，再在 `/input` 里递归找第一个 `case.json`。仍找不到时：

- 列出 `/input` 文件，确认案例是否叫 `case.json` / `task.json` / `challenge.json`；
- 用 `--case` 显式指定；
- 不要猜路径，也不要把 `task.md` 当 case。

## 2. 候选版本字段不熟

`design_builder` 按七类别名提取；如果候选版本是纯文本：

- 六要素全部记 missing；
- 从 `texts/*.txt` 原文读目标、材料、分组、参数；
- 最终方案自己写，不硬套文本。

如果候选版本嵌套在 `case["data"]["plans"]`，`core.detect_plans` 会搜索多层；仍找不到时读 `case_brief.md` 的 `top_keys`，手工在 fill 里写 `base_plan_id`。

## 3. 没有参数域

参数依据只能来自：

1. 设备手册（量程、精度、步长）；
2. 文献（区间与条件）；
3. 预实验（实测值）；
4. 案例约束（预算、瓶型、样本量）；
5. 以上都没有 → `basis:"assumption"`，进 `uncertainties`，并写「正式实验前用 X 预实验复核」。

不要写「按常规设置」。常规不是依据。

## 4. 没有合同/价格

价格、货期、设备产能只能引用案例；缺就：

- `resources[].source` 写「库存/共享平台/待采购」；
- `missing_info` 写「X 价格未给，无法核对预算」；
- `confirmations` 写「向管理员确认价格/排期」，`blocking: true`；
- 不要在 `cost` 里估算价格，除非案例给了单价，且写明「按合同单价」。

## 5. 伦理/安全

案例出现人体、动物、临床、生物安全、重组 DNA、病原、放射性时：

- `plan.ethics_status` 必填；
- `confirmations` 有伦理/安全项且 `blocking: true`；
- 已批准必须带批件号（`IRB-2026-...` / `IACUC-...`）；没有就写未提交/审批中；
- 涉及人体样本写知情同意、去标识化；动物写 3R；生物安全写 BSL 与废弃物灭活。

案例没触发词，但方案自己引入动物/人体/病原时，同样按触发处理。

## 6. 样本量无法算

以下情况不要硬套 power：

- 定性探索、机制发现，样本由资源上限决定；
- 固定样本的回顾性分析；
- 罕见病/珍贵样本，n 由可得性决定；
- 非劣效/等效设计，需要专门公式。

处理：

- `readout.sample_size_basis` 写「资源上限/文献惯例/可得样本」，并说明局限；
- `uncertainties` 写「功效不足，阴性结果只能作探索性」；
- `confirmations` 写「统计学家复核」。

## 7. 资源数量与 n 不匹配

`assemble.py` 的 `resource_math` 会检查：

- `per_sample`：`quantity ≥ per_sample × n_total × 重复`；
- 瓶/孔/管：`quantity ≥ n_total`（`n_total` 来自 power 或各组 n 之和）。

修法：

1. 加数量（在库存/预算内）；
2. 分批：`批次数 = ceil(所需/单批产能)`，总工期累加；
3. 减组/减 n（会降功效，必须重跑 power 并写代价）；
4. 写 `partial`，把缺口进 `missing_info`。

不要改脚本绕过检查。

## 8. 参数越界/离格

`consistency.py` 的 `parameters_in_domain` 检查：

- 低于 min / 高于 max → violated；
- 不在 `(value-min)/step` 整数格点 → off_grid。

修法：

- 落回最近格点（如 120→125）；
- 换设备/换参数并写依据；
- 若案例参数域本身不合理，写 `confirmations` 请组织方确认，不要偷偷越界。

## 9. 步骤参数未声明

`steps[].parameters` 里出现的键必须在 `parameters[].name`：

- 补声明（值/单位/依据）；
- 或从步骤里删掉（如果只是描述性文字，不要放 `parameters`）；
- 大小写不敏感，但建议统一 snake_case。

## 10. 证据引句回验

`assemble.py` 对 `rationale[].evidence` / `optimizations[].evidence` 回验：

- `exact`：归一化后逐字命中；
- `near`：模糊匹配 ≥0.82，需人工复核；
- `missing`：找不到，视为编造风险。

修法：

- 只引原文里真实存在的句子；
- 路径写 `case:goal` / `case:materials.incubator` / `source:S1`；
- OCR 不确定的引句标 near，并在 `uncertainties` 说明；
- 不要为了凑 exact 改原文。

## 11. selfcheck 失败

常见：

| 失败 | 原因 | 修法 |
|---|---|---|
| `plan_hypothesis` | 空/无方向 | 补方向 + 阈值 |
| `variables_*_measurement` | 变量只有名字 | 补操作定义与测法 |
| `groups_has_control` | 没有对照 | 加阴性/溶剂/空白对照 |
| `group_i_n` | n 非正数 | 用 power 的 n |
| `parameter_i_basis` | 缺依据 | 补枚举依据或 assumption |
| `readout_success_quant` | 判据不可量化 | 加阈值/比较符 |
| `risk_i_residual` | 缺残留 | 写「剩余风险 + 监测」 |
| `opt_i_gain_quant` | 收益不可测 | 写 +x%/↓y/具体数值 |
| `power_matches_groups` | n 小于 power | 加 n 或重跑 power |
| `status_honest` | success 但有失败 | 降 partial，修完再升 |

## 12. 多语言/单位

- 中文单位（小时、天、转/分）可以，但同一字段统一；
- `µ` 与 `μ` 视为不同字符，写 `µmol` 时全篇一致；
- 离心写 `×g`，不要用 `rpm` 当离心力；
- 温度写 `°C`，不要写 `C`；
- 浓度 `mM` 与 `mmol/L` 等价，但不要混用。

## 13. 运行超时

- 先跑 `parse_case` + `design_builder`，只读 brief；
- power 只跑一次；
- 不要把所有 candidate 原文拼进 prompt；
- 大 PDF 用 `web_fetch` 分页或本地抽取，只取需要段落；
- 900 s 内完不成时，先交 `partial` + 已验部分，不编造未验结论。
