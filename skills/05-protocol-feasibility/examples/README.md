# 示例（EXAMPLE）

本目录全部是**合成示例**：`example_case.json` 的价格、样本量、审批状态均为演示用，不代表真实实验室、供应商报价或伦理批件。示例结果 `example_result.json` 顶部有 `"EXAMPLE": true` 与 `example_notice`，不是平台正式案例结果。

## 文件

| 文件 | 说明 |
|---|---|
| `example_case.json` | 合成案例：血清 IL-6 ELISA，3 个版本方案 + 合同 + 参数域 + 输出契约 |
| `example_task.md` | 与案例配套的合成任务说明（EXAMPLE），演示 `/input/task.md` 的输入形态 |
| `example_fill.json` | 人工写的七类判断与算术规格（演示 fill.json 写法） |
| `example_result.json` | 由 `build_result.py` 装配出的完整结果 |
| `example_report.md` | 同一结果的约束矩阵/报告版 |
| `example_malformed_case.json` | 合成负例：`incubation_temp_c` 参数域 `min=999 > max=0`，触发参数域矛盾 |
| `example_malformed_expected.json` | 上述负例的预期结果摘要（不存整份 result） |

## 复跑命令

```bash
SKILL_DIR=<本 Skill 目录>
python3 "$SKILL_DIR/scripts/parse_case.py" \
    --case "$SKILL_DIR/examples/example_case.json" \
    --task "$SKILL_DIR/examples/example_task.md" \
    --work /tmp/ex05 --input-dir "$SKILL_DIR/examples"

python3 "$SKILL_DIR/scripts/build_result.py" \
    --case "$SKILL_DIR/examples/example_case.json" \
    --index /tmp/ex05/case_index.json \
    --fill "$SKILL_DIR/examples/example_fill.json" \
    --work /tmp/ex05 --out /tmp/ex05/out

python3 "$SKILL_DIR/scripts/selfcheck.py" \
    --result /tmp/ex05/out/result.json
```

期望：`selfcheck.py` 输出 `{"passed": 230, "failed": 0, "warned": 0}`，exit 0；示例标记由 `example_notice` 断言覆盖。

## 示例覆盖的分支

1. **预算超限**：v2 五块板 ×2100 元 = 10500 元 > 6000 元。
2. **设备/参数量程不足**：v1 孵育温度 42 ℃ > 参数域上限 39 ℃。
3. **缺伦理审批 + 等待周期**：v1 未提交、v2 进行中（15 工作日），15+18=33 天 > 21 天截止。
4. **三版本差异**：样本量 40/80/30、板数 2/5/1、伦理状态三级变化。
5. **方案本身缺口**：v3 只有 n=30，没有功效计算；三版都缺风险处置路径。

示例结论：v1、v2 `infeasible`，v3 `conditional`（补功效计算与边缘效应处置后可开工）。

## 负例：参数域自身矛盾

把 `example_case.json` 中 `incubation_temp_c` 的 `min` 改成 999、`max` 改成 0，得到 `example_malformed_case.json`。复跑时仍用 `example_fill.json`：

```bash
python3 scripts/run_all.py \
    --case examples/example_malformed_case.json \
    --task examples/example_task.md \
    --input-dir examples \
    --work /tmp/n05 --out /tmp/n05/out \
    --fill examples/example_fill.json
```

预期 `status=partial`、`checks_fail=1`、`checks.domain_definitions_valid=false`，`domain_audit` 中 `incubation_temp_c` 的 `status=malformed_domain`，`parameter_range` 被降为 `not_stated` 并写入风险与 `missing_info`；自检 `{"passed": 218, "failed": 0, "warned": 2}`，exit 0（两条 WARN 属负例预期）。完整摘要见 `example_malformed_expected.json`。

## 不要做的事

- 不要把 `example_result.json` 当作正式提交结果；
- 不要把示例价格写进任何真实案例；
- 不要为了通过自检改 `result.json` 而不改 `example_fill.json`（会被引句回验与 checks 诚实性检查抓住）。

