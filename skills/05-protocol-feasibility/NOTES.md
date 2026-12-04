# NOTES — 05 实验方案可行性评估

## 本轮修复（按评审建议）

1. `arithmetic.py` 新增 `op=power_achieved`：由 delta/sd/alpha/每组 n/k 反算实际功效，与 `power_n` 互为逆运算；`unit_check` 对功效类计算统一返回 not_applicable，避免把效应量/概率当同量纲比较。自测：delta=0.5、sd=1、alpha=0.05 时 `power_n` 得 n=63，回代 `power_achieved` 得 0.8013，闭合。

## 停点

三题计划中的第 1 题已完成：`challenge-2e2c5820` 的 Skill 已可离线运行，示例自检 exit 0。
未提交平台；按分工由主控统一提交。

## 已验项

1. `parse_case.py` 在合成案例上识别 3 个方案、73 个数值、3 个参数域、11 个输出契约字段，零警告。
2. `build_result.py` 装配出 3×7=21 条约束、16 条算术（7 条模型规格 + 9 条契约自动核对）、4 条风险、4 条确认项、6 条缺口、12 条版本差异。
3. 参数域审计抓到 v1 的 42 ℃ 越界；预算核对抓到 v2 的 10500 > 6000；伦理状态判定 v1 未提交、v2 进行中、v3 已批准。
4. 20 条引句 `exact` 回验、0 near、0 missing；另有 2 条 `not_stated` 约束的缺口说明记为 `declared_gap`（不是引句，不参与回验）。
5. `selfcheck.py`：`{"passed": 230, "failed": 0, "warned": 0}`，exit 0；示例标记不再计 WARN。
6. 三个方案结论拉开：v1 18.6 / v2 15.6 → `infeasible`；v3 83.2 → `conditional`。
8. 参数域矛盾负例：`examples/example_malformed_case.json` 把 `incubation_temp_c` 改成 `min=999 > max=0`，运行后 `status=partial`、`domain_definitions_valid=false`、`domain_audit` 记 `malformed_domain`，`parameter_range` 降为 `not_stated` 并进风险/缺口；自检 218/0/2（WARN 为负例预期），摘要见 `examples/example_malformed_expected.json`。
9. 参数域物理越界自动检测：pH 域超出 0–14 或百分比域超出 0–100 时，`domain_audit` 记 `invalid_domain`，`parameter_range` 降级，`domain_definitions_valid=false`，并自动生成 `auto:domain_audit` 风险；已用合成 pH=-1..15 案例实测。
10. 任务书格式实测：同一案例分别用 `--task` 指向 DOCX 与带文本层 PDF，均 `success`、自检 230/0/0；DOCX 用标准库读 `word/document.xml`，PDF 走文本层提取。回归脚本 `scripts/test_task_formats.py` 自动生成最小 DOCX/PDF 并断言 `read_material` 取到「39」与 `n=6`。
11. 参数域越界自动告警实测：示例 v1 的 42 ℃ 高于上限 39，`domain_audit` 记 `out_of_range`，`build_result` 无条件并入 `v1 参数越界：incubation_temp_c`（不再依赖风险数不足才补），自检 230/0/0。

## 自测命令与输出

```bash
python3 scripts/parse_case.py --case examples/example_case.json --work /tmp/ex05 --input-dir examples
# case_id=EX-05-ELISA-001 plans=3 numbers=73 domains=3

python3 scripts/build_result.py --case examples/example_case.json \
    --index /tmp/ex05/case_index.json --fill examples/example_fill.json \
    --work /tmp/ex05 --out /tmp/ex05/out
# status=success plans=3 arithmetic=16 evidence(exact/near/missing)=20/0/0 checks_fail=0

python3 scripts/selfcheck.py --result /tmp/ex05/out/result.json
# {"passed": 230, "failed": 0, "warned": 0}  exit 0
```

## 一键入口

`scripts/run_all.py --case /input/case.json --task /input/task.md --work /app/work --out /app/output`

- 有 `fill.json` → full：解析 → 装配（含算术/参数域/预算核对）→ 自检，示例 `status=success plans=3`。
- 无 `fill.json` → baseline：七类全部 `not_stated` + 原文候选句，`status=partial`、每方案 `score=null`/`provisional=true`，`limits` 首条写明「未获得模型判断，结论不具判定效力」；不会把「没写」当「满足」。
- 中文键案例（`候选方案` / `约束` / `参数域` / `输出契约`）与「方案以整段文字给出」（`plans: ["…", "…"]`）均已实测可识别。

## 未验项

1. 未拿到平台 3 个正式案例，无法验证真实 `case.json` 的字段名是否落在启发式识别范围内（尤其是方案列表嵌套两层、合同用 `booking_slots` 这类名字）。
2. 未验证扫描版 PDF 输入：环境若没有 OCR，`cannot_determine` 路径只做了代码级检查。
3. 未做跨币种/跨单位换算的真实案例验证；目前要求显式换算，缺汇率就进 uncertainties。
4. 未做超长方案（>2 MB 文本）截断后的预算行为测试。

## 三条风险

1. **字段识别风险**：`detect_plans` 依赖 id + 步骤/参数的结构特征；纯文字方案现已按 `text-plans` 收成「整段文字方案」，但七类多为 `not_stated`（不会瞎判满足），基线分不具判定效力。缓解：`plans_how` 与 warnings 显式暴露，Agent 可读 `texts/` 后补 `fill.json`。
2. **自动核对误伤**：样本量 × 重复、plate 产能等单位语义靠字段名推断；已在 `feasibility.py` 里限制为「samples/day 才自动算、plate 跳过」，但仍可能把技术重复当生物重复。缓解：自动项全部带 operands 与 note，报告里可逐条复核；模型判断被强制降级时记 `auto_enforced`。
3. **评分偏严**：硬违反 −10/项 + 状态系数为 0，示例 v1/v2 落到 20–50 分；真实案例若只是「少写一句依据」，分数可能低于评审预期。缓解：`not_stated` 只 −3，且 verdict 仍给 `conditional`，不会把可补材料的方案判死。

## 设计取舍

1. **fill.json 模式**：模型只写判断与算术规格，装配、评分、引句回验交给脚本。好处是可复跑、可审计；坏处是模型要多写一层 JSON，已在 SKILL.md 给最小模板降低负担。
2. **不假设 schema**：显式键优先、结构扫描兜底；识别不到就报缺口，不用「常见字段名」硬编码。
3. **机器强制降级**：契约算出来超预算/超期/越界时，覆盖模型的 `met` 判断，并记 `model_state` 与 `auto_enforced`，避免「模型说满足但契约不成立」。
4. **评分含惩罚项**：防止一项硬违反被其他高分平均掉，符合「严重度不能失真」的评分要求。
5. **示例合成**：没有真实案例可交，示例必须标 `EXAMPLE`，且价格/审批均为合成值，避免被当成正式答案。

## 版本

`1.0.0`（2026-12-04）。评分口径、七类权重、惩罚值如需调整，必须同步改 `references/scoring-rubric.md` 与 `scripts/feasibility.py`。





