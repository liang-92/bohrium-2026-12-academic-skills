---
name: experiment-feasibility-review
description: >-
  实验方案可行性评估：把 2–3 个版本化候选方案逐条对照组织方给出的资源、价格、预约、样本与伦理契约，
  输出 3×7 约束矩阵、可复现的可行性分与可执行结论（feasible / conditional / infeasible）。
  触发：实验方案可行性审查、方案能不能开工、预算/排期/样本/设备量程核对、三版本方案对比、
  伦理与安全审批状态核查、feasibility review、versioned candidate plans。
  不适用：实验执行、数据分析、文献综述、论文写作；也不用于替代伦理委员会做审批决定或编造供应商报价。
  本 Skill 的关键机制：参数域端点审计、三重预算核对、Decimal 操作数来源回验、原文引句机器回验、版本差异数值 diff。
---

# experiment-feasibility-review — 实验方案可行性评估

本 Skill 交付的不是一段「建议进一步确认」的审查意见，而是一张能复跑的矩阵：
**每个方案 × 七类约束**都给出状态（met / violated / not_stated / conflict）、原文或合同依据、判断与补救；
所有数量、价格、时长都由脚本用 Decimal 计算并回验来源；每条引句都回到原文具体位置。

## 1. 适用范围与触发

**应该触发**

- 输入里有 2–3 个版本化候选实验方案（candidate / versioned plans），要求判断「能不能开工」「哪个版本更可行」。
- 要求核对预算、设备量程、材料货期、排期、样本量、伦理审批中的任意组合。
- 要求把「有条件可行」写清是哪些条件，或解释版本之间改了什么、影响了哪条约束。

**不应触发**

- 只要求写一份新方案（用实验方案生成类 Skill），或只要求做数据分析、文献综述、论文写作。
- 要求替伦理委员会作批准决定、替供应商报价、声称某个未提供的实验室真实可用。
- 输入只有一段泛泛的实验描述、没有候选方案与契约：可以按本 Skill 的七类检查表做缺口清单，但状态只能是 `cannot_determine`。

## 1.1 迁移到相邻任务

同一套矩阵可迁移，但先换字段再换判断：

- 工艺放大评估：把 `parameter_domains` 换成反应器体积/搅拌/传热上限，预算换成设备改造与批次成本，样本量换成批次产能；七类权重、参数域审计、排期/预算算术和版本差异逻辑复用，实验室小试参数不得直接当放大参数。
- 动物实验/临床前方案：把对照换成阴性/阳性/假手术/剂量梯度，伦理项换成动物伦理批件与 3R 说明，样本量改用效应量与功效；人员、麻醉、安乐死与安全边界必须新增确认项。
- 分析检测方案：把设备材料换成仪器量程/检出限/标准品，判读换成回收率/精密度/质控规则；时间成本仍是排期，参数范围改为方法可报告区间。
- 换任务时只允许改字段映射与领域规则，不能放松三条硬规则：无依据不写 met、超域必报 risk、未批准不写成可执行。

## 2. 输入：先读实际字段，不假设 schema

运行时先读两个文件：

1. `/input/task.md`：任务说明、输出契约、案例边界。
2. `/input/case.json`：真实案例数据。字段名不固定，**必须先枚举实际字段再写判断**。

需要识别的四类元素（脚本按结构特征识别，识别不到会在 `case_brief.md` 的 warnings 里写明）：

| 元素 | 可能是哪些字段 | 用途 |
|---|---|---|
| 候选方案 | `plans` / `candidate_plans` / `plan_versions` / `versions`，或任意「含 id + steps/parameters」的 dict 列表 | 逐版本审查对象 |
| 合同与资源 | `contracts` / `resources` / `prices` / `booking` / `budget` / `ethics` / `sample_availability` | 真实算术与硬约束的唯一来源 |
| 有限参数域 | `parameter_domains` / `domains` / 含 `min/max/step/values` 的节点 | 端点与步长审计 |
| 输出契约 | `output_contract`（list / dict / `{"fields":[...]}` 三种都要认） | result.json 必须逐字段覆盖 |

**红线**：合同没写的价格、货期、审批状态一律不得补造；方案没写的取值一律不得默认满足。

## 3. 输出：result.json 字段表与完成标准

文件写到 `/app/output/result.json`，同时产出 `constraint_matrix.md` 与 `review_report.md`（同一份报告，便于人读）。

| 字段 | 内容 | 完成标准 |
|---|---|---|
| `case_id` | 输入标识 | 与 case.json 一致 |
| `status` | `success` / `partial` / `cannot_determine` / `refused` | 由自检结果决定，不手写 success |
| `status_reason` | 状态原因 | 写清差在哪或为什么无法判断 |
| `plans[]` | 每个版本：`plan_id`、`verdict`、`score`、`score_basis`、`constraints[]`（七类）、`conditions[]`、`auto_checks[]`、`domain_audit[]` | 七类每类恰有一条；每条有 state + evidence + judgement + fix |
| `arithmetic[]` | `expression`、`operands[]`（value / unit / source / verified）、`result`、`unit`、`ok`、`compare` | 每条操作数都能在 case.json 里按 source 找到且数值一致 |
| `resource_status[]` | `item`、`declared_status`、`classification`（已具备/可外协/需采购/不具备）、`scheduled`、`lead_time_days`、`deadline_days`、`time_ok`、`source` | 合同资源逐项归类；有状态词却归不进四态即 `resources_classified=false`；采购货期晚于截止时 `time_ok=false` |
| `risks[]` | `risk`、`trigger`、`mitigation`、`residual`（可选 likelihood / impact） | ≥3 条，覆盖预算/排期/参数/样本/伦理中实际存在的风险 |
| `confirmations[]` | `item`、`required`（布尔）、`status`、`action` | 安全、伦理、设备可用性、专家确认各有落点，未确认不得写成可执行事实 |
| `missing_info[]` | `item`、`why`、`impact`、`how_to_resolve` | 每个 `not_stated` 约束至少一条对应记录 |
| `version_diff[]` | `item`、`change`、`impact_facet`、`evidence` | 多版本时不得为空；数值差异由脚本自动补 |
| `uncertainties[]` | `item`、`why`、`next` | 引句未回验、参数域未覆盖、材料冲突等都要进这里 |
| `limits[]` | 字符串列表 | 本结果的限制：基线模式、无方案、无契约数值、引句未回验、auto_filled 数等；非成功结果必须非空 |
| `sources` | 对象 | `case`、`task`、`quoted_fields`、`contract_numbers_used`、`domains_used`；有输入材料时附 `materials`（文件数/字符数，说明只用于引句回验） |
| `checks` | 机器断言名 → 布尔 | 与自检重算结果一致；`status=success` 时全为 true |
| `evidence[]` | `claim`、`location`、`quote`、`verified` | 每条关键结论可回溯到原文/合同字段 |

`output_contract` 出现时逐字段覆盖；无法映射的字段写 `null` 并在 `contract_gaps` 说明原因，不得省略。

## 4. 执行步骤（0–6）

> 以下命令默认在 Skill 安装目录下执行；若平台不把 Skill 目录设为工作目录，把 `scripts/` 换成 `<Skill 目录>/scripts/` 即可。
> 每一步先落盘，保证任何时刻都有可提交的部分结果。

### 第 0 步：先保底，再精修（必做）

时间紧时先跑这一条，保证 `/app/output/result.json` 一定存在且结构完整：

```bash
python3 scripts/run_all.py --case /input/case.json --task /input/task.md --work /app/work --out /app/output
```

- 有 `/app/work/fill.json` → full 模式，直接出正式结论。
- 没有 fill.json → baseline 模式：七类全部 `not_stated` + 原文候选句，`status=partial`、每方案 `provisional=true`、`score=null`，**不会**把「没写」当「满足」，也**不会**伪造可行/不可行结论。
- 之后把 fill.json 写到 `/app/work/fill.json`，再跑同一条命令即可升级为正式结果。

### 第 0b 步：手工分步（需要看中间产物时）

```bash
python3 scripts/parse_case.py --case /input/case.json --task /input/task.md --work /app/work
```

产出：`/app/work/case_index.json`（方案 / 数值 / 参数域 / 合同数值 / 输入文件）、`case_brief.md`、`texts/<plan_id>.txt`。

### 第 1 步：读简报与原文（1 次调用，不要省）

读 `/app/work/case_brief.md`，再按需读 `texts/*.txt`。在 `fill.json` 的 `input_fields_seen` 里记下你实际看到的字段名（证明没有假设 schema）。

### 第 2 步：逐版本做七类审查，写 `/app/work/fill.json`

每类约束都必须回答四个问题：**方案写了什么（引句）→ 契约/设备实际能力是什么（字段路径）→ 够不够（判断）→ 不够怎么补（可执行 fix）**。

七类 facet 的固定 key：

| key | 中文 | 判定要点 |
|---|---|---|
| `assumptions_variables` | 假设与变量 | 假设可检验；变量有操作定义、测量方式、单位；自变量→因变量的方向性预期 |
| `control_groups` | 对照组 | 空白/阳性/阴性/剂量梯度是否对应要排除的混杂；缺哪类对照 |
| `equipment_materials` | 设备材料 | 型号、量程、精度、附件、耗材规格、库存与货期；区分已具备/可外协/需采购/不具备 |
| `time_cost` | 时间成本 | 步骤时长、并行关系、设备占用、等待周期（含审批/货期）、人工；预算 |
| `parameter_range` | 参数范围 | 关键参数是否在设备量程/试剂说明书/文献区间内，是否落在有限参数域的格点 |
| `risk_handling` | 风险与异常 | 失败模式、判据、止损点、替代路径、转人工节点；只写「注意安全」算 not_stated |
| `ethics_safety` | 伦理与安全 | 是否涉及动物/人体样本/危险试剂/个人数据；审批级别、材料、耗时、当前状态 |

`fill.json` 最小模板（照抄结构，替换内容；一个方案一段，三个方案重复）：

```json
{
  "case_id": "<照抄>",
  "input_fields_seen": ["plans", "contracts", "parameter_domains"],
  "plans": [
    {
      "plan_id": "v1",
      "verdict_hint": "conditional",
      "constraints": [
        {"facet": "assumptions_variables", "state": "met",
         "evidence": "<原文逐字引句>", "location": "plans[0].hypothesis",
         "judgement": "<为什么满足/不满足>", "fix": ""},
        {"facet": "control_groups", "state": "met", "evidence": "…", "location": "…", "judgement": "…", "fix": ""},
        {"facet": "equipment_materials", "state": "violated", "evidence": "…", "location": "…", "judgement": "…", "fix": "…"},
        {"facet": "time_cost", "state": "not_stated", "evidence": "…", "location": "…", "judgement": "…", "fix": "…"},
        {"facet": "parameter_range", "state": "met", "evidence": "…", "location": "…", "judgement": "…", "fix": ""},
        {"facet": "risk_handling", "state": "conflict", "evidence": "…", "location": "…", "judgement": "…", "fix": "…"},
        {"facet": "ethics_safety", "state": "not_stated", "evidence": "…", "location": "…", "judgement": "…", "fix": "…"}
      ]
    }
  ],
  "arithmetic_spec": [
    {"id": "A1", "label": "v1 总成本", "op": "mul",
     "args": [
        {"value": "2", "unit": "plate", "source": "plans[0].plates"},
        {"value": "2100", "unit": "CNY/plate", "source": "contracts.resources[0].unit_price_cny_per_plate"}
     ],
     "unit": "CNY",
     "compare": {"op": "<=", "value": "6000", "source": "contracts.budget_cny"}}
  ],
  "risks": [
    {"risk": "…", "trigger": "…", "mitigation": "…", "residual": "…"}
  ],
  "confirmations": [
    {"item": "IRB 伦理批件", "required": true, "status": "未提交", "action": "取得批件号前不得解冻样本"}
  ],
  "missing_info": [
    {"item": "v1：风险与异常处置未写明", "why": "只写了风险，没有判据/止损点", "impact": "出问题无法处置", "how_to_resolve": "补阈值与替代路径"}
  ],
  "version_diff": [
    {"item": "孵育温度", "change": "42 ℃ → 37 ℃", "impact_facet": "parameter_range"}
  ],
  "uncertainties": [
    {"item": "…", "why": "…", "next": "…"}
  ],
  "status_reason": "…"
}
```

写法规则：

1. `evidence` 必须是**原文逐字引句**（≥6 字），或 `路径 = 值` 形式的合同字段引用；脚本会回验，找不到就标 missing。
2. `location` 用 JSON 路径（`plans[0].steps[2]`、`contracts.resources[1]`），不要写「方法部分」这种无法定位的章节名。
3. 方案没写 → `state=not_stated`，`evidence` 写缺口本身（如「未写样本保存温度」）；**不能因为「看起来会这么做」就判 met**。
4. 两处原文互相矛盾 → `conflict`，两处都记，不要私自择一。
5. `fix` 必须可执行：写清改成什么值、补哪份材料、找谁确认；不要写「建议加强」。
6. `arithmetic_spec` 只写方案与合同里真实存在的数；确实来自设计假设的常数（如标准曲线孔数）在 `source` 写 `assumption: 说明`，会被标记为假设而不是已验证。

### 第 3 步：算术（可用脚本单独跑，也可由装配脚本代跑）

```bash
python3 scripts/arithmetic.py --case /input/case.json \
    --spec /app/work/calc_spec.json --out /app/work/arithmetic.json
```

- 预算/时长/样本量/浓度/稀释倍数**一律脚本算**，不得心算。
- 每个操作数都要 `source`；`value` 与 case.json 里的值不一致会判 `mismatch`，该条 `ok=false`。
- 单位一致性：`add/sub/max/min` 的操作数单位必须一致，且与结果单位一致；`pct` 的结果单位必须是 `%`。冲突会写进 `unit_check` 并令该条失败。
- 样本量可反推：`op=power_n`，args 依次为 `delta, sd, alpha, power, k`（k 省略按 2 组），按双侧 Bonferroni 校正算每组所需 n；仍要求每个操作数有 `source`。
- 功效互算：`op=power_achieved`，args 依次为 `delta, sd, alpha, n, k`（k 省略按 2 组），由每组 n 反算实际功效；与 `power_n` 互为逆运算，便于校验方案里“n 够不够”。
- 比较不成立（例如总成本超过预算）是**审查发现**，不是算术错误：`compare.passed=false`，同时把对应约束标 `violated`。

### 第 4 步：装配与机器交叉检查

```bash
python3 scripts/build_result.py --case /input/case.json \
    --index /app/work/case_index.json --fill /app/work/fill.json \
    --work /app/work --out /app/output
```

装配脚本会做六件模型容易漏的事：

1. 七类缺项自动补 `not_stated` 并标 `auto_filled=true`（自检会 fail，逼你补）；
2. 契约能算的预算/工期/样本/产能自动核对，和方案声明冲突时**强制降级**为 `violated`；
3. 参数域端点与步长审计，越界/不在格点自动标 `violated`；
4. 每条 evidence 回验，输出 `evidence_check.status = exact | near | missing`；
5. 版本间同名字段做数值 diff，补进 `version_diff`；
6. 计算确定性评分与 verdict（不采信手写的 verdict_hint，只记录它用于对照）。

### 第 5 步：自检（必须 exit 0）

```bash
python3 scripts/selfcheck.py --result /app/output/result.json --out /app/output/selfcheck.json
```

失败项逐条修 `fill.json` 后重跑第 4、5 步；不要改 `result.json` 绕过检查（会被引句回验和 checks 诚实性检查抓住）。

### 第 6 步：交付

`/app/output/` 至少包含 `result.json`、`constraint_matrix.md`、`review_report.md`。
`status=partial` 时在 `status_reason` 写明哪几类没审完、缺哪些材料；不得宣称已审完全文。

## 5. 评分口径（写死，保证复跑可比）

- 七类权重：假设与变量 12、对照组 15、设备材料 18、时间成本 18、参数范围 15、风险与异常 12、伦理与安全 10。
- 状态系数：`met=1.0`、`conflict=0.45`、`not_stated=0.55`、`violated=0`。
- 惩罚：硬约束（对照/设备/时间/参数/伦理）违反 −10/项，软约束违反 −5/项，缺信息 −3/项。
- `verdict`：硬约束违反且无补救，或分数 <55 → `infeasible`；存在未满足项 → `conditional`；七类全满足 → `feasible`。
- 同一份方案换人复跑应得到同一分数；分数变化只能来自约束状态或契约数值变化。
- 校准例 1：设备项硬违反但已写可执行 fix → 设备 18×0=0、硬惩罚 −10、其余六项 82 → 72 分，`conditional`，不能因有 fix 恢复设备分。
- 校准例 2：只有风险项 `conflict`（方案 4 ℃、原文 −20 ℃）→ 风险 12×0.45=5.4、软惩罚 −5、其余六项 88 → 88.4 分，`conditional`。
- 校准例 3：七类全 `not_stated` → 100×0.55=55、缺信息 7×3=−21 → 34 分，`infeasible`；不能把“未发现反例”判成可行。

## 6. 异常与降级（四态判定）

| 情形 | status | 写法 |
|---|---|---|
| 方案、契约、参数域都能识别，七类有依据 | `success` | 自检全 pass |
| 有方案但部分契约/参数域缺失，或七类有缺项 | `partial` | `status_reason` 列出缺哪类、哪条契约；缺项标 `not_stated` |
| 找不到候选方案 / case.json 结构无法识别 / 只有泛泛描述 | `cannot_determine` | 写清缺什么、可人工接管的位置；不猜方案内容 |
| 任务要求编造报价、审批已通过、设备可用等虚假事实 | `refused` | 简短说明不能编造；可提供「需要哪些真实材料」的清单 |

其他降级：方案是长文而非结构化字段 → 先按 `texts/` 阅读，人工把关键数值补进 `calc_spec`；PDF 无文本层 → 先 OCR，仍不可读则 `cannot_determine` 并标覆盖率；多币种 → 只在同一币种内比较，换算需显式写汇率来源，否则进 uncertainties。

## 7. 自检清单（交付前逐条打勾）

- [ ] 三个方案 × 七类 = 21 条约束，每条有 state / evidence / judgement / fix
- [ ] 每个 `not_stated` 都在 `missing_info` 有对应条目
- [ ] `arithmetic` 非空，操作数 source 全部 verified（假设项标 assumption）
- [ ] 预算、工期、样本量、设备产能至少各有一条核对
- [ ] 每条 evidence 回验为 exact（near 需改逐字；missing 必须清零）
- [ ] `version_diff` 至少 3 条，且指出影响哪条约束
- [ ] `confirmations` 覆盖伦理、设备、专家确认，`required` 是布尔
- [ ] `checks` 与自检重算一致，`status` 不是手写的
- [ ] `output_contract` 字段全覆盖，缺口写 null + 原因
- [ ] 示例结果标 `EXAMPLE`，未冒充正式案例

## 8. 文件与依赖

```
SKILL.md
scripts/parse_case.py      解析 case.json（方案/数值/参数域/契约/输出契约）
scripts/arithmetic.py      Decimal 算术 + 操作数来源回验
scripts/feasibility.py     七类矩阵、评分、参数域审计、三重预算核对
scripts/build_result.py    装配 result.json + 报告 + 引句回验
scripts/selfcheck.py       独立自检（exit 0 才可交付）
scripts/core.py            共用工具（路径解析/归一化/引句/数值）
references/                判定规则、评分口径、schema、异常处置
examples/                  合成示例（EXAMPLE，不是正式案例）
```

依赖：Python ≥3.8 标准库；无第三方包、无网络、无外部服务。

## 9. 预算策略（64 calls / 900 s / 16384 tokens）

1. 第 0 步 parse（1 call）；
2. 读简报 + 原文（1 call）；
3. 写 fill（1–2 call，先写三方案七类骨架，再补算术与风险）；
4. build + selfcheck（1 call，失败再修 1 次）；
5. 剩余预算用于补逐条引句与 version_diff，不要重写整份报告。

时间不够时按此降级：保证 21 条约束 + 算术 + missing_info → 再补 risks/version_diff → 最后补报告文字。


