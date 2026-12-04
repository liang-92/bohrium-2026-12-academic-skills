---
name: experiment-plan-design
description: 根据研究目标、候选方案与组织方资源合同，生成或优化可执行实验方案：可检验假设、变量测量、对照矩阵、步骤参数、资源数量、判读标准、风险处置与可量化优化点；内置功效驱动样本量（t/ANOVA/比例）与六要素一致性检查，产出 result.json。触发词：实验方案、方案生成、方案优化、样本量、功效、power、对照设计、六要素、protocol design、experiment plan。
---

# 实验方案生成与优化

## 0. 这个 Skill 解决什么

输入一个研究目标（通常还带 3 个 versioned candidate plans、资源/价格/排期合同、有限参数域），输出一份**能被执行、能被复核**的实验方案：

- 六要素齐全：假设、变量、分组、步骤、参数、资源、判读；
- 每条关键设计选择有依据（文献/预实验/设备手册/约束/假设）；
- 样本量由效应量与功效算出，不是先写 n 再凑理由；
- 对照逐组说明排除什么替代解释；
- 风险有可能性、影响、缓解、残留；
- 优化点写成可测指标（时间↓x%、成本↓y、功效↑z）；
- 缺什么、要谁确认、哪里不确定，全部写清。

**核心机制：模型只写判断，脚本负责算术与验收。** 不手写分数，不手算 n，不手填结论。

## 1. 触发与边界

触发：用户要求「生成实验方案 / 优化实验方案 / 设计对照 / 算样本量 / 评估方案能否执行 / 写 protocol」，或提供了 `case.json` + `task.md` 的方案设计案例。

不适用：纯文献综述、纯数据分析、只改写论文方法段落（那是写作题，不是方案设计）。

红线：

- 不编造文献、货号、试剂纯度、设备型号能力、价格、货期、审批状态。
- 不省略对照，也不把「以自身为对照」当对照。
- 不写不可量化判读（「效果明显改善」）。
- 涉及伦理/安全必须列确认项，不得假设已批准。
- 候选版本是素材，不是答案；必须重新论证，不能照抄。

### 1.1 迁移到相邻任务

同一套「六要素 + 对照 + 功效 + 资源算术」可迁移，但先换字段与判据：

- 动物实验：组别从处理组换成剂量梯度/假手术/阳性药，判读改成存活率、组织评分或生化指标，功效按效应量与 dropout 重算；必须新增伦理批件、麻醉/安乐死与饲养条件确认。
- 田间/中试：对照改成地块/批次/季节对照，重复单位是小区或批次而不是孔/瓶；资源算术加种子、灌溉、人工与采样窗口，结论不能直接外推到实验室尺度。
- 分析检测方法开发：六要素改为标准品/基质/校准曲线/检出限/回收率/精密度，判据用回收率区间与 RSD 阈值；样本量由置信区间宽度决定，不再套 ANOVA 功效。
- 只改字段映射与领域规则，不放松三条硬规则：无对照不出方案、判读不可量化不出方案、未批准不写成可执行。

## 2. 输入

默认读取：

| 路径 | 必需 | 说明 |
|---|---|---|
| `/input/case.json` | 是 | 研究目标、材料、约束、候选版本、参数域、资源合同、output_contract |
| `/input/task.md` | 否 | 题面补充说明；用于确认评分点与输出契约 |
| `/input/` 其他文件 | 否 | 文献 PDF/补充材料；只在需要引用时读 |

`case.json` 字段别名很多，`parse_case.py` 会按 `goal/objective`、`plans/candidates/candidate_plans`、`parameter_domains/domains` 等自动识别；识别不到会写 WARN，不静默编造。

## 3. 输出契约

`result.json` 顶层：

| 字段 | 类型 | 要求 |
|---|---|---|
| `case_id` | str | 原样回填 |
| `status` | str | `success` / `partial` / `cannot_determine` / `refused` |
| `baseline_auto` | bool | 仅无 fill 基线为 true：表示只搬运骨架，未做模型判断 |
| `status_reason` | str | 写清通过项、失败项与关键数字 |
| `plan` | obj | 六要素，见下 |
| `rationale` | list | ≥3 条关键设计选择 → 依据；`source` 可空但 `basis_type` 必填 |
| `risks` | list | ≥3 条，每条 `risk/likelihood/impact/mitigation/residual` |
| `optimizations` | list | ≥1 条，每条 `change/why/expected_gain/cost`，收益必须可量化 |
| `missing_info` | list | ≥1 条，与骨架缺口对应 |
| `confirmations` | list | ≥1 条，安全/伦理/设备/排期确认，写 `blocking` |
| `uncertainties` | list | ≥1 条，假设型参数必须在此说明 |
| `limits` | list | 本结果的限制：未做功效、六要素缺口、一致性失败、引句未命中、契约缺字段；非成功结果必须非空 |
| `sources` | obj | `case`、`plan_skeleton`、`power`、`quoted_fields`，便于第三方回查 |
| `checks` | obj | 一致性检查、证据回验、资源算术、契约覆盖 |
| `candidate_versions` | list | 候选版本审计（覆盖/缺口），不冒充最终方案 |
| `power_analysis` | obj | 功效计算结果；没有就空对象并在 readout 写依据 |

`plan` 六要素：

```json
{
  "hypothesis": "自变量→因变量的方向性预期，含可检验的差异/阈值",
  "variables": {
    "independent": [{"name","definition","measurement","unit"}],
    "dependent":   [{"name","definition","measurement","unit"}],
    "controls":    [{"name","definition","measurement","unit"}],
    "confounders": [{"name","definition","measurement","unit"}]
  },
  "groups": [{"group_id","name","treatment","control_type","controls_for","purpose","n"}],
  "steps": [{"step_id","action","duration","parameters":{},"output"}],
  "parameters": [{"name","value","unit","basis","source"}],
  "resources": [{"item","spec","quantity","unit","source","per_sample"}],
  "readout": {"primary_metric","unit","stat_method","success_criterion","failure_criterion","sample_size_basis"}
}
```

`basis` 枚举：`literature` / `pre_experiment` / `device_manual` / `constraint` / `assumption`（中文同义也可）。`assumption` 必须同时进 `uncertainties`。

## 4. 执行流程（严格按顺序）

### 步骤 0：先保底，再精修（必做）

时间紧时先跑这一条，保证 `/app/output/result.json` 一定存在且结构完整：

```bash
python3 scripts/run_all.py --case /input/case.json --task /input/task.md \
    --work /app/work --out /app/output
```

- `--fill` 省略时自动找 `/app/work/fill.json`；存在 → full 模式出正式结果。
- 不存在 → baseline 模式：把七要素骨架原样搬进 `plan`，`rationale`/`optimizations` 留空并写两条 `missing_info`（模型判断缺失、样本量依据缺失），`status=partial`，**不伪造功效结论**。
- 有 `work/power_spec.json`（或合同数值可推 delta/sd/alpha/power）时会自动跑功效；都没给则 `power_analysis.available=false` 并进 `uncertainties`。
- 需要看中间产物时再按步骤 0b–6 手工分步；写回 `fill.json` 后重跑同一条命令即升级为正式结果。

### 步骤 0b：解析案例

```bash
python3 scripts/parse_case.py --case /input/case.json --task /input/task.md --work /app/work
```

先读 `work/case_brief.md`，再看 `work/texts/*.txt` 原文。确认：

- 研究目标、材料、约束（预算/工期/样本/设备产能/伦理）；
- 候选版本数量与六要素覆盖；
- 参数域与单位；
- 资源/价格/排期合同数值（只能引用，不能编造）；
- `output_contract` 要求。

### 步骤 1：搭骨架，先诊断再设计

```bash
python3 scripts/design_builder.py --index /app/work/case_index.json --out /app/work/plan_skeleton.json
```

输出 `plan_skeleton.json`：

- `base_plan_id`：六要素覆盖最全的候选版本（同分取版本号大者；只代表完整，不代表科学最优）；
- `missing`：整项缺失（hypothesis/variables/groups/...）；
- `detail_gaps`：细缺口（变量缺测量方式、参数缺依据、判读缺判据）；
- `domain_candidates`、`constraint_candidates`。

**动作**：逐条读 `detail_gaps`。能补的补；不能补的进 `missing_info`，不要装懂。

### 步骤 2：先定效应量与功效，再定 n

写 `work/power_spec.json`：

```json
{"design":"two_sample|paired|proportion|k_group","k":2,"delta":0.35,"sd":0.12,"alpha":0.05,"power":0.8,"seed":20261204}
```

- `two_sample`：两组独立 t，给 `delta`（组间均值差）与 `sd`；
- `paired`：配对 t，给 `delta` 与 `sd_diff`；
- `proportion`：给 `p1`、`p2`；
- `k_group`：多组，给 `k`、`delta`（预期最大组间差）、`sd`；脚本按 Bonferroni 校正到两两比较，偏保守。

```bash
python3 scripts/power.py --spec /app/work/power_spec.json --out /app/work/power.json
```

`power.json` 会给：`n_per_group`、`n_total`、`achieved_power`、95% CI、解析初值、临界值、公式、假设。**把 n 写进各组，把结论写进 `readout.sample_size_basis`。**

没有功效条件时（如定性探索、固定样本回顾），不要硬套公式；在 `readout.sample_size_basis` 写文献 n 或资源上限，并进 `uncertainties`。

### 步骤 3：写 `fill.json`

只写判断与设计，不写派生分数。模板见 `references/schemas.md`。最小要求：

- 假设有方向、有阈值；
- 每个变量有定义、测量方式、单位；
- 每组有 n、处理、对照类型；对照写 `controls_for`（对应哪个混杂因素）；
- 每个步骤有操作、时长、关键参数、产出；步骤里出现的参数必须在 `parameters[]` 声明；
- 每个参数有取值、单位、依据；依据为 assumption 的进 uncertainties；
- 每个资源有规格、数量、单位、来源；数量要支撑 n（脚本会算术核对）；
- 判读有指标、单位、统计方法、成功判据、失败判据；
- rationale ≥3、risks ≥3、optimizations ≥1、missing_info ≥1、confirmations ≥1。

### 步骤 4：一致性检查，修到 0 失败

```bash
python3 scripts/consistency.py \
  --index /app/work/case_index.json --skeleton /app/work/plan_skeleton.json \
  --fill /app/work/fill.json --power /app/work/power.json \
  --case /input/case.json --out /app/work/consistency.json
```

退出码 1 表示有硬缺口。按输出逐条修 `fill.json`，不要改检查器，不要把失败藏进 `missing_info` 之外。

### 步骤 5：装配 result

```bash
python3 scripts/assemble.py \
  --index /app/work/case_index.json --skeleton /app/work/plan_skeleton.json \
  --fill /app/work/fill.json --consistency /app/work/consistency.json \
  --power /app/work/power.json --case /input/case.json \
  --out /app/output/result.json
```

装配器会：归一化、资源算术、证据引句回验（exact/near/missing）、契约覆盖、状态判定，并生成 `plan_report.md`。

功效互算：`checks.power_audit` 机械核对 `n_total = n_per_group × k`、各分组 n ≥ `n_per_group`、分组数 = k、`achieved_power ≥ power_target`、`n_per_group ≥ analytic_n_per_group`；任一矛盾写入 `consistency_failures`，不能仍判 success。需要自行复算时用 `arithmetic.py` 的 `op=power_n`（args: delta, sd, alpha, power, k），加减法还会检查单位一致性。

### 步骤 6：独立自检，exit 0 才算完成

```bash
python3 scripts/selfcheck.py --result /app/output/result.json \
  --power /app/work/power.json --skeleton /app/work/plan_skeleton.json \
  --out /app/work/selfcheck.json
```

自检不信任装配器的自评：重新断言六要素、变量四元组、对照、参数依据、判读量化、风险五字段、优化收益可量化、power 与 n 一致、`status=success` 时无失败项。

### 步骤 7：交付

- 主交付：`/app/output/result.json`；`plan_report.md` 供人读；
- 若运行环境约定 `/output/result.json`，复制过去；
- 报告里写：路径、文件清单、自检输出、3 条主要风险、预计得分理由。

## 5. 六要素强制结构

缺一项即 `partial`，不要用「文字很详细」掩盖结构缺失。

1. **假设**：写成「X 升高/降低 Y，差异≥阈值」；不要写「探究 X 对 Y 的影响」。
2. **变量**：四类齐全；每个有操作定义、测量方式、单位。混杂因素确实没有时，写 `confounders_note: "none identified: 理由"`。
3. **分组**：至少对照 + 处理；每组 n、处理、对照类型、`controls_for`、用途。n 来自功效，不拍脑袋。
4. **步骤**：编号、操作、时长、关键参数、产出；步骤参数与 `parameters[]` 双向对上。
5. **参数**：名称、取值、单位、依据、来源；取值落在参数域内（含步长）。
6. **资源**：设备/材料/试剂、规格、数量、单位、来源；数量支撑 n 与重复；价格只引用合同。
7. **判读**：主要指标、单位、统计方法、成功判据、失败判据；成功判据必须含数值/阈值/比较符。

## 6. 对照矩阵

逐组回答「排除什么替代解释」：

| 对照 | 作用 | 写法 |
|---|---|---|
| 阴性/空白 | 排除溶剂、载体、操作本身 | `control_type: 阴性对照`，`controls_for: 批次/操作` |
| 阳性 | 证明体系能检出效应 | 用已知有效处理；写清不用于比较新处理 |
| 溶剂/载体 | 排除溶剂效应 | 与处理组等体积等浓度 |
| 自身前后 | 只排除个体差异，不能替代组间对照 | 必须另有平行对照 |

硬规则：`controls_for` 要指向一个具体混杂因素（温度、批次、位置、操作者、时间），或 `purpose` 写清「排除/控制/抵消/基线」。写「以自身为对照」不算对照。

## 7. 功效与样本量

先定最小可检测差异 Δ、标准差 σ、α、power，再算 n。常见公式：

- 两组 t：\(n/\text{组}=\lceil 2((z_{1-\alpha/2}+z_{power})\sigma/\Delta)^2\rceil\)
- 配对 t：\(n=\lceil ((z_{1-\alpha/2}+z_{power})\sigma_{diff}/\Delta)^2\rceil\)
- 两组比例：按合并比例与各自方差算，再用二项蒙特卡洛确认
- 多组：Bonferroni 校正到两两比较，\(\alpha'=\alpha/(k(k-1)/2)\)，偏保守

`power.py` 的做法：解析初值 → 固定种子蒙特卡洛校准零分布临界值 → 在初值附近逐点找达到目标的最小 n → 用 20k 次复算最终功效与 95% CI。全程可复现（seed 写进结果）。

报告里必须写：design、Δ、σ（或 p1/p2）、α、target power、n/组、总 n、achieved power、假设。σ/Δ 来自假设时，进 `uncertainties` 并给预实验复核方案。

## 8. 优化点可量化

`optimizations[]` 每条：

- `change`：相对哪个版本、改什么（「每组 n 由 4 提到 6」）；
- `why`：为什么改（功效不足/参数越界/资源不够/判读不可量化）；
- `expected_gain`：写成可测指标（功效 +0.26、CV 20%→15%、时间 −2 d、成本 −128 元、风险 ≤5%）；
- `cost`：多花的钱/时间/复杂度。

禁止「提高准确性」「更科学」这类不可测收益。

脚本自动量化：`optimizations[]` 可给 `before`/`after`、`baseline`/`target` 或 `delta` 数值；若带 `parameter`，`assemble.py` 会按 `case_index.domains` 把目标夹到参数域边界并记 `domain_cap`，再折算增量/百分比写 `quantified_by`。没有数值时保持原文并标缺口，不编造收益。

## 9. 伦理与安全

案例或方案出现人体、动物、临床、生物安全、重组 DNA、病原、放射性等词时：

- `confirmations` 必须有伦理/安全项（IRB/IACUC/生物安全备案），写 `blocking: true`；
- `plan.ethics_status` 写 `未提交` / `审批中` / `已批准（批件号 XXX）` / `不适用（理由）`；
- 不得在没批件号时写「已批准/豁免」；
- 涉及人体样本时写知情同意与去标识化；涉及动物时写 3R。

## 10. 资源、预算、时间

- 数量算术：瓶/孔/管数 ≥ 各组 n 之和；试剂体积 ≥ n×单位体积×重复；仪器机时 ≥ 步骤总时长×批次数。
- 价格只引用 `case.json` 合同/库存；缺价格写 `missing_info`，不估算。
- 工期：步骤时长之和 + 伦理等待 + 采购货期 ≤ 截止；超期要么缩范围，要么写 `partial` 并给替代。
- 设备产能不足时写分批方案，并核对批次数×单批时长。

## 11. 异常处理

| 情况 | 处理 |
|---|---|
| 找不到 case.json | 列出 `/input` 文件，按 `--case` 显式指定；不要猜路径 |
| 没有候选版本 | `design_builder` 给空骨架，按目标从零生成；六要素仍必须齐 |
| 没有参数域 | 参数依据只能来自设备手册/文献/预实验；缺依据的进 uncertainties |
| 没有合同数值 | 不编价格/货期；数量用库存或「待确认」，进 missing_info |
| 候选版本字段名不熟 | 先读 `texts/` 原文；`design_builder` 会按别名提取，识别不到就手写映射 |
| consistency 失败 | 按失败项改 `fill.json`；不要改检查器，不要删检查项 |
| selfcheck 失败 | 按断言逐条修；`status=success` 但有失败项时，装配器必须降级为 partial |
| 案例是扫描 PDF | 先 OCR/文本抽取；引句必须逐字回验，OCR 不确定的标 near 并人工复核 |

## 12. 自检清单（提交前逐条打勾）

- [ ] `parse_case`、`design_builder`、`power`、`consistency`、`assemble`、`selfcheck` 全部跑过；
- [ ] `consistency.py` exit 0；`selfcheck.py` exit 0；
- [ ] 六要素非空；变量四类都有定义/测量/单位；
- [ ] 至少 1 个对照，且 `controls_for` 指向具体混杂因素；
- [ ] 每组 n = power 的 n（或写明文献依据）；
- [ ] 参数都在域内（含步长）；步骤参数都在 `parameters[]`；
- [ ] 资源数量 ≥ n 与重复的算术需求；
- [ ] 判读成功/失败判据都可量化；
- [ ] rationale ≥3、risks ≥3、optimizations ≥1、missing_info ≥1、confirmations ≥1；
- [ ] 假设型参数在 uncertainties 出现；
- [ ] 没有编造价格/货号/审批状态/文献数值；
- [ ] 示例结果含 `EXAMPLE` 标记，且 `selfcheck --example` exit 0。

## 13. 运行预算策略（64 requests / 900 s / 16k tokens）

1. 一次 `parse_case` + 一次 `design_builder`，不反复重跑；
2. 读 `case_brief.md` 与 1–2 个关键 `texts/*.txt`，不全文灌入；
3. `power.py` 只跑 1 次；需要换参数时先想清 Δ/σ，再重跑；
4. `consistency`→改 fill→`assemble`→`selfcheck` 最多 2 轮；
5. 大案例只把 `plan` 与 `rationale` 放进上下文，原文留在文件里；
6. 任何脚本失败先读 stderr 与失败项，不盲目重试。

## 14. 反模式

- 先写 n=3 再补「预实验表明」；
- 对照组写「自身对照」；
- 参数写「按常规」；
- 判读写「显著改善」；
- 优化写「更准确」；
- 把候选版本原文当最终方案；
- 把 `missing_info` 当垃圾桶，什么都往里扔而不影响结论；
- 编造「文献表明 σ=0.1」；
- 伦理写「已批准」但无批件号。
