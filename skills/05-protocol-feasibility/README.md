# experiment-feasibility-review

把 2–3 个版本化实验方案，逐条对照组织方给的资源、价格、预约、样本与伦理契约，产出 **3×7 约束矩阵 + 可复现评分 + 可执行结论**。面向「方案写得漂亮，但设备、预算、排期、审批到底够不够」的真实审查场景。

## 快速开始

```bash
# 在 Skill 目录下执行；一条命令跑完，没有 fill.json 时自动降级为基线结果（status=partial、score=null）
python3 scripts/run_all.py --case /input/case.json --task /input/task.md \
    --work /app/work --out /app/output

# 看过 case_brief.md 与 texts/*.txt 后写 /app/work/fill.json，再跑同一条命令即升级为正式判定
```

分步跑（需要看中间产物时）：

```bash
python3 scripts/parse_case.py --case /input/case.json --task /input/task.md --work /app/work
python3 scripts/build_result.py --case /input/case.json \
    --index /app/work/case_index.json --fill /app/work/fill.json --work /app/work --out /app/output
python3 scripts/selfcheck.py --result /app/output/result.json
```

`build_result.py` 会自动跑算术、参数域审计、三重预算核对与引句回验；`selfcheck.py` exit 0 才可交付。
`run_all.py` 的基线模式不会把「方案没写」当「满足」：七类全部 `not_stated`、每方案 `provisional=true`，并在 `limits` 首条写明「未获得模型判断，结论不具判定效力」。

## 输入

| 位置 | 内容 |
|---|---|
| `/input/task.md` | 任务说明、输出契约、案例边界 |
| `/input/case.json` | 候选方案、合同/资源/价格/预约、有限参数域、科学来源 |
| `/input/*` | 其他材料（文本、PDF、表格、配置），按实际内容读，不按标签猜 |

字段名不固定。`parse_case.py` 先枚举实际字段，再按结构识别方案列表、合同数值、参数域与 `output_contract`；识别不到的会在 `case_brief.md` 的 warnings 里列明。

## 输出

| 文件 | 内容 |
|---|---|
| `/app/output/result.json` | 主结果：`plans[]`（七类约束）、`arithmetic[]`、`resource_status[]`（资源四态）、`risks[]`、`confirmations[]`、`missing_info[]`、`version_diff[]`、`uncertainties[]`、`evidence[]`、`checks` |
| `/app/output/constraint_matrix.md` | 人读版：3×7 矩阵、逐项判断、算术表、版本差异、风险与确认项 |
| `/app/output/review_report.md` | 同上（同一份报告，便于按文件名取用） |
| `/app/work/*` | 过程件：`case_index.json`、`case_brief.md`、`texts/`、`calc_spec.json`、`feasibility.json` |

## 方法：五个可复核机制

1. **七类×版本约束矩阵**：假设与变量、对照、设备材料、时间成本、参数范围、风险、伦理安全，逐项给状态与补救，避免「只评技术合理性」。
2. **参数域端点审计**：对 `min/max/step/allowed_values` 做越界与格点检查；越界自动标 `violated`，不靠模型记忆。
3. **三重预算核对**：预算、工期、样本量/设备产能用 Decimal 算，操作数逐一绑到 case.json 路径；对不上判 `mismatch`。
4. **引句机器回验**：每条 `evidence` 回到原文/合同字段，输出 `exact | near | missing`；找不到就进 `uncertainties`，防止编造。
5. **版本差异数值 diff**：同名字段跨版本自动比对，补进 `version_diff`，并指出影响哪条约束。

评分口径写死在 `scripts/feasibility.py`：七类权重 + 状态系数 + 违反惩罚，`verdict` 由脚本判定，不采信手写的 `verdict_hint`。

## 目录结构

```
SKILL.md
README.md
GITHUB_URL.txt
NOTES.md
references/
  review-protocol.md     七类判定规则与常见误判
  scoring-rubric.md      权重、惩罚、verdict 规则与分档
  schemas.md             中间件与 result.json schema
  contract-reading.md    资源四态、价格单位、时间与伦理读法
  edge-cases.md          输入异常与降级
scripts/
  core.py                路径解析、归一化、引句回验、数值清单
  parse_case.py          解析 case.json，产出索引与简报
  arithmetic.py          Decimal 算术 + 操作数来源回验
  feasibility.py         七类矩阵、评分、参数域审计、三重预算
  build_result.py        装配 result.json 与报告
  selfcheck.py           独立自检（exit 0 才交付）
  run_all.py             一键入口（full / baseline 双模式）
examples/
  example_case.json      合成案例（EXAMPLE）
  example_fill.json      示例判断
  example_result.json    示例结果（EXAMPLE）
  example_report.md      示例报告
  README.md              示例说明
```

## 适用与不适用

**适用**：版本化实验方案的可行性审查；预算/排期/样本/设备量程/伦理状态核对；三版本对比；「有条件可行」条件清单。

**不适用**：实验执行、数据分析、文献综述、论文写作；替伦理委员会作批准决定；编造供应商报价或设备真实状态。

## 限制

1. 合同字段名千变万化，`parse_case.py` 只做结构识别；识别不到时仍需模型按 `contract-reading.md` 人工映射路径。
2. 扫描版 PDF 需要环境提供 OCR；无 OCR 时只能 `cannot_determine` 或降覆盖率。
3. 引句回验是字符串级（去标点后子串/近似匹配），不能判断语义是否被曲解；语义仍需人工复核。
4. 评分是「按当前版本能否开工」的口径，不评价研究方向价值。
5. 示例价格与审批状态为合成数据，禁止带入真实案例。

## 自检

```bash
python3 scripts/selfcheck.py --result examples/example_result.json
```

示例期望：`passed=228, failed=0, warned=1`（唯一 WARN 为示例标记），exit 0。自检项包括七类覆盖、算术来源、引句回验、资源四态归类、missing_info 对应、风险/确认项字段、checks 诚实性、输出契约覆盖。

## 复用

- 检查项库（`references/review-protocol.md`）可直接用于其他实验类型的方案评审；
- `arithmetic.py` 的 operands-source 机制可迁移到任何「报价/排期/样本量」核对任务；
- `core.py` 的 `verify_quote` / `get_path` 可复用到其他需要原文锚点的 Skill；
- `examples/example_fill.json` 可作为新案例的填写模板。

## 维护

版本 `1.0.0`。改动评分口径必须同步改 `references/scoring-rubric.md`、`scripts/feasibility.py` 与 `NOTES.md`，否则复跑分数不可比。


