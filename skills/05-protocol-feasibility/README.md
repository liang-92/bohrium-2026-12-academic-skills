# 实验方案可行性评估 Skill（challenge-2e2c5820）

对一个实验案例里的 3 个版本化候选方案做七类约束审查：假设与变量、对照组、设备材料、时间成本、参数范围、风险与异常、伦理与安全。模型只写判断，脚本负责算术、参数域审计、引句回验、状态判定和独立自检。

## 快速开始

```bash
# 一步跑完：解析 → 模型写 fill.json → 装配 → 自检
python3 scripts/parse_case.py --case /input/case.json --task /input/task.md --work /app/work
# 读 /app/work/case_brief.md 与 /app/work/texts/*.txt 后写 /app/work/fill.json
python3 scripts/build_result.py --case /input/case.json \
  --index /app/work/case_index.json --fill /app/work/fill.json \
  --work /app/work --out /app/output
python3 scripts/selfcheck.py --result /app/output/result.json

# 也可以一条命令（没有 fill 时自动基线降级）
python3 scripts/run_all.py --case /input/case.json --task /input/task.md \
  --work /app/work --out /app/output --fill /app/work/fill.json
```

示例（合成数据，标 EXAMPLE）：

```bash
python3 scripts/run_all.py \
  --case examples/example_case.json --task examples/example_task.md \
  --input-dir examples \
  --work /tmp/w05 --out /tmp/o05 --fill examples/example_fill.json
```

期望输出：`status=success plans=3 arithmetic=16 evidence(exact/near/missing)=20/0/0 checks_fail=0`；自检 `{"passed": 230, "failed": 0, "warned": 0}`，exit 0。

任务书格式回归：`python3 scripts/test_task_formats.py`。临时生成 DOCX 与带文本层 PDF，先断言 `read_material` 能取到「温度上限」与 `n=6`，再跑 `parse_case.py` 断言 `task_chars>0` 且识别出 3 个方案；无 PyMuPDF 时 PDF 项跳过，DOCX 仍必须通过。

## 输入

| 输入 | 内容 |
|---|---|
| `/input/case.json` | 候选方案、合同/资源/价格/预约、有限参数域、科学来源 |
| `/input/task.md` | 任务说明与输出契约 |
| `/input/*` | 其他材料（文本、PDF、表格、配置），按实际内容读，不按标签猜 |
| `/app/work/fill.json` | 模型判断：七个 facet 的 state/evidence/judgement/fix，算术规格，风险等 |

字段名不固定。`parse_case.py` 先枚举实际字段，再按结构识别方案列表、合同数值、参数域与 `output_contract`；识别不到的会在 `case_brief.md` 的 warnings 里列明。`case.json` 没有方案字段时，会退回输入目录中 `plan/方案/版本/protocol` 命名的方案文本；仍没有则明确报缺口。

## 输出

`/app/output/result.json` 顶层字段：

| 字段 | 说明 |
|---|---|
| `case_id` / `status` / `status_reason` | 输入标识与运行状态（success / partial / cannot_determine / refused） |
| `plans[]` | 每个方案：`plan_id`、`verdict`、`score`、`score_basis`、`constraints[]`（facet/state/evidence/location/judgement/fix）、`conditions[]`、`auto_checks[]`、`domain_audit[]` |
| `arithmetic[]` | Decimal 算术：`operands` 带 source 与回验结果、`result`、`compare`、`unit_check` |
| `resource_status[]` | 资源四态：已具备 / 可外协 / 需采购 / 不具备，含货期与 `time_ok` |
| `risks[]` / `confirmations[]` / `missing_info[]` / `version_diff[]` / `uncertainties[]` | 风险、确认项、缺口、版本差异、不确定性 |
| `evidence[]` | 全局引句：claim、location、quote、verified（exact/near/field/declared_gap/missing） |
| `checks` | 机器检查：七类齐全、无 auto_filled、算术、证据、资源、契约覆盖等 |
| `limits[]` / `sources` | 限制与来源；有输入材料时 `sources.materials` 记录文件数与字符数 |
| `constraint_matrix` / `score_rubric` / `provenance` / `change_log` | 矩阵、评分口径、溯源、变更记录 |
| `contract_gaps` / `output_contract_coverage` / `result` | 输出契约缺口、覆盖率、按契约组织的子结果 |

同时生成 `review_report.md`（人读报告，含约束矩阵、资源与货期四态表、算术明细、风险与确认项）和 `constraint_matrix.md`。

## 七类约束与评分

权重：假设与变量 12、对照组 15、设备材料 18、时间成本 18、参数范围 15、风险与异常 12、伦理与安全 10。状态系数：met=1.0、conflict=0.45、not_stated=0.55、violated=0；惩罚：硬违反 −10/项、软违反 −5/项、缺信息 −3/项。

verdict：硬违反且无 fix 或分数 <55 → `infeasible`；存在未满足项 → `conditional`；七类全 met → `feasible`。详细口径见 `references/scoring-rubric.md`。

脚本还会做机械核对并强制降级模型判断：预算/工期/样本×重复/设备产能/伦理状态。机器算出来违反的，不能停留在 `met`，会写 `auto_enforced`。

## 目录

```
SKILL.md                 技能说明、输入输出、流程、降级策略
README.md                本文件
NOTES.md                 构建记录、已验证能力、已知限制
GITHUB_URL.txt           公开仓库本题目录链接（单行，仅 URL，不带说明行）
references/
  review-protocol.md     审查流程与证据规则
  scoring-rubric.md      权重、惩罚、verdict、校准示例
  schemas.md             字段与枚举
  contract-reading.md    合同、资源、货期读法
  edge-cases.md          边界与失败案例
scripts/
  core.py                解析、文本、数值、证据回验公共函数
  parse_case.py          生成 case_index.json / case_brief.md / texts
  arithmetic.py          Decimal 算术、操作数来源回验、单位检查、功效反推
  feasibility.py         七类归一、机器核对、评分与 verdict
  build_result.py        装配 result.json 与报告
  selfcheck.py           230 项独立断言
  test_task_formats.py   DOCX/PDF 任务书文本层回归
  run_all.py             一键入口（full / baseline）
examples/
  example_case.json      3 个版本化候选方案的合成案例
  example_fill.json      模型判断示例
  example_task.md        合成任务说明
  example_result.json    最新示例输出（EXAMPLE）
  example_report.md      最新示例报告
  README.md              示例说明与复跑参数
```

## 降级与失败处理

- 没有 `fill.json`：`run_all.py` 进入 baseline，输出结构完整但 `status=partial`、`provisional=true`，七类按 `not_stated` 处理并在 `limits` 说明，不伪造可行/不可行结论。
- 案例缺参数域、合同数值或方案：`case_brief.md` 给 WARN，结果写 `missing_info`/`limits`，不默认满足。
- 引句回验不过：该约束证据标 `missing`，进入 `uncertainties`，`status` 至少 `partial`。
- 参数越界/离格：`out_of_range` / `off_grid` 自动生成 `auto:domain_audit` 风险并保留 `parameter_range` 证据，不静默放过。
- 参数域自身矛盾或物理越界：`malformed_domain` / `invalid_domain` 直接进 `domain_audit` 与自动风险，`parameter_range` 降为 `not_stated`，不按域内处理。
- 材料是 PDF：只提取文本层做逐字回验，扫描页/图表不猜；抽取失败写 `needs_ocr`。
- 材料是 DOCX：用标准库读 `word/document.xml` 的 `w:t` 文本层，保留段落、制表与换行；不解析批注/修订，抽取失败按空材料降级。
- 没有真实报价、审批状态、设备可用性：只能引用输入原文或写 `not_stated`，不得编造。

## 依赖

Python 3.9+，标准库即可；DOCX 用标准库解压读取，PDF 文本提取可选 `pypdf` / `PyPDF2` / `PyMuPDF`（有其一即可，失败不致命）。不依赖网络，不写入 `/input`。

## 已知限制

1. 方案是纯文字且没有结构化字段时，七类多判 `not_stated`，只能作为待补清单，不是可行性结论。
2. 证据回验是逐字子串/近似匹配，不判断引句是否被断章取义；语义判断仍由模型给出并在 `judgement` 说明。
3. 合同资源四态依赖原文状态词；原文没写状态时归「未说明」，不推断已具备。
4. 评分是审查辅助，不是实验室安全或伦理审批的替代；`feasible` 仍需完成 `confirmations`。



