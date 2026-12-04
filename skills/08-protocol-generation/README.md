# experiment-plan-design

玻尔 12 月赛选题 08（`challenge-cf1995b5`）的提交 Skill：从研究目标与候选版本出发，生成可执行、可复核、可优化的实验方案。

## 安装与调用

把本目录放到平台的 Skill 目录（如 `/skills/<skill-name>`），确保 `SKILL.md`、`scripts/`、`references/`、`examples/` 同层。

最小调用链（一条命令）：

```bash
python3 scripts/run_all.py --case /input/case.json --task /input/task.md \
  --work /app/work --out /app/output
```

- 有 `/app/work/fill.json` → full 模式：解析 → 骨架 → 功效 → 一致性 → 装配 → 自检。
- 没有 → baseline 模式：只搬运候选方案骨架，`status=partial`、`rationale`/`optimizations` 留空并写 `missing_info`，**不伪造功效或优化收益**。
- 功效输入优先级：`--power-spec` > `/app/work/power_spec.json` > 从 case 合同数值推导（`delta/sd/alpha/power/k`）；都没有就 `power_analysis.available=false` 并进 `uncertainties`。

分步调用链（需要看中间产物时）：

```bash
python3 scripts/parse_case.py --case /input/case.json --task /input/task.md --work /app/work
python3 scripts/design_builder.py --index /app/work/case_index.json --out /app/work/plan_skeleton.json
python3 scripts/power.py --spec /app/work/power_spec.json --out /app/work/power.json
python3 scripts/consistency.py --index /app/work/case_index.json --skeleton /app/work/plan_skeleton.json \
  --fill /app/work/fill.json --power /app/work/power.json --case /input/case.json --out /app/work/consistency.json
python3 scripts/assemble.py --index /app/work/case_index.json --skeleton /app/work/plan_skeleton.json \
  --fill /app/work/fill.json --consistency /app/work/consistency.json --power /app/work/power.json \
  --case /input/case.json --out /app/output/result.json
python3 scripts/selfcheck.py --result /app/output/result.json --power /app/work/power.json \
  --skeleton /app/work/plan_skeleton.json --out /app/work/selfcheck.json
```

`fill.json` 由模型按 `references/schemas.md` 写；其余全部由脚本算。

## 输入 / 输出

输入：

- `/input/case.json`：目标、材料、约束、3 个候选版本、参数域、资源/价格合同、`output_contract`；
- `/input/task.md`：题面补充；
- 可选文献/补充材料。

输出：

- `/app/output/result.json`：符合契约的方案结果（plan/rationale/risks/optimizations/missing_info/confirmations/uncertainties/checks）；
- `/app/output/plan_report.md`：人读报告；
- `/app/work/case_index.json`、`plan_skeleton.json`、`power.json`、`consistency.json`：过程证据，便于复核。

## 五个机制

1. **六要素强制结构**：假设、变量、分组、步骤、参数、资源、判读；缺一项 `partial`，不靠文字量掩盖。
2. **先诊断后设计**：`design_builder` 算候选版本覆盖，选最全的作基底（不代表科学最优），缺口逐条补或进 `missing_info`。
3. **功效驱动样本量**：`power.py` 解析初值 + 固定种子蒙特卡洛校准，输出 n、achieved power、CI、公式与假设；n 与组绑定，`consistency` 复核。
4. **参数/资源可追溯**：参数必须落在案例参数域（含步长）；资源数量按 `per_sample × n_total × 重复` 或瓶/孔数 ≥ n 做算术核对；价格只引用合同。
5. **不诚实的 success 会被降级**：`assemble` 与 `selfcheck` 都检查 `status=success` 时不得有 consistency 失败或六要素缺口；伦理未确认、参数越界、资源不足都会留痕。

## 目录

```
.
├── SKILL.md
├── README.md
├── NOTES.md
├── GITHUB_URL.txt
├── references/
│   ├── schemas.md
│   ├── design-protocol.md
│   ├── power-guide.md
│   ├── optimization-rubric.md
│   └── edge-cases.md
├── scripts/
│   ├── core.py
│   ├── parse_case.py
│   ├── design_builder.py
│   ├── power.py
│   ├── consistency.py
│   ├── assemble.py
│   ├── selfcheck.py
│   ├── arithmetic.py
│   └── test_examples.py
└── examples/
    ├── example_case.json
    ├── example_fill.json
    ├── example_power_spec.json
    ├── example_power.json
    ├── example_result.json
    ├── example_report.md
    ├── example_negative_case.json
    ├── example_negative_fill.json
    ├── example_negative_result.json
    ├── example_negative_expected.json
    ├── example_baseline_expected.json
    └── README.md
```

## 示例

成功示例（微藻氮源比较，合成数据）：

```bash
python3 scripts/selfcheck.py --result examples/example_result.json \
  --power examples/example_power.json --example
```

期望：`{"passed":162,"failed":0,"warned":0}`，exit 0。

负向示例（缺对照、光照越界、摇瓶不足、伦理未确认）：

```bash
python3 scripts/selfcheck.py --result examples/example_negative_result.json \
  --power examples/example_power.json --example
```

期望：`{"passed":128,"failed":7}`、exit 1；7 项为负例故意削项（缺对照、缺对照分组、判据不可量化、依据/风险/缺口不足、变量不完整），另在 result 层包含 `parameters_in_domain`、`resource_math`、`ethics_confirmation` 失败。负向示例用于证明检查器真的会抓，不是装饰；完整断言基线见 `examples/example_negative_expected.json`。

无 fill 基线：`status=partial`、`baseline_auto=true`、`missing_info` 4 项，只保留 2 项真实硬失败（控制映射、参数越界），内容项进 `checks.consistency_warnings`；selfcheck 95/0/5，摘要见 `examples/example_baseline_expected.json`。

三套示例自动回归：`python3 scripts/test_examples.py`。一次跑 full / negative / baseline，断言 full `success` + 162/0/0 + 功效与 `example_power.json` 一致、negative `partial` + 128/7 + 9 个失败键、baseline `partial` + 95/0/5 + 2 硬失败/4 WARN；共 25 项断言，失败即 exit 1。

## 边界

- 不适用于纯文献综述、纯数据分析、论文方法段落润色。
- 不编造价格、货号、设备参数、审批状态、文献数值。
- 离线可跑；除 Python 标准库外无依赖。
- 单文件 ≤500 KB、合计 ≤2 MB、文本文件 ≤50；本目录远低于上限。

## 限制

- `power.py` 假设两组独立/配对/比例/多组平行设计；重复测量、生存、非劣效需换公式，脚本会提示 design 不支持。
- 参数域识别依赖字段名与键名别名；若案例用完全自定义 schema，需要手工在 `fill.json` 里写映射，`parse_case` 会留 WARN。
- OCR 扫描件的引句回验可能落到 `near`，需要人工复核；不要把 near 当 exact。
- 候选版本的「科学优劣」不做自动排序，只做结构覆盖审计。

## 复用

`core.py`、`arithmetic.py` 可被其他方案类 Skill 复用（读写、归一化、引句回验、Decimal 算术、参数提取）。复用时保持目录内相对导入，不跨目录引用。




