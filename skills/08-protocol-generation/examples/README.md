# 示例（EXAMPLE）

本目录全部为**合成示例**，用于演示输出格式、脚本链路与失败路径；不得当作真实实验方案、真实文献或真实价格。

## 文件

| 文件 | 说明 |
|---|---|
| `example_case.json` | 成功案例：四种氮源比较小球藻生长，3 个候选版本，参数域 50–200，预算 5000 元，36 瓶产能 |
| `example_fill.json` | 成功案例的模型判断：四组、n=6、光照 125、14 d、判读 µ + ANOVA/Tukey |
| `example_power_spec.json` | 功效输入：k=4，Δ=0.35 d^-1，σ=0.12 d^-1，α=0.05，power=0.8 |
| `example_power.json` | `power.py` 输出：n=6/组，总 24，达到 0.88 |
| `example_result.json` | `assemble.py` 输出：status=success，契约覆盖 1.0，证据 3 exact |
| `example_report.md` | 人读报告 |
| `example_negative_case.json` | 负向案例：同一实验，加入「人体血清样本需伦理审批」触发 |
| `example_negative_fill.json` | 负向 fill：缺对照、光照 220 越界、18 瓶不足 24、判读「效果明显」、伦理未确认、风险 2 条、missing_info 空 |
| `example_negative_result.json` | 负向输出：status=partial，9 项失败留痕 |
| `example_negative_expected.json` | 负例回归基线：9 项失败键、证据 2/0/0/3、selfcheck 128/7、exit 0 |
| `example_baseline_expected.json` | 无 fill 基线：partial、missing_info 4 项、2 项硬失败 + 4 项 WARN、selfcheck 95/0/5 |

## 复跑成功示例

```bash
WORK=/tmp/ex08
rm -rf "$WORK" && mkdir -p "$WORK"
python3 scripts/parse_case.py --case examples/example_case.json --work "$WORK"
python3 scripts/design_builder.py --index "$WORK/case_index.json" --out "$WORK/plan_skeleton.json"
python3 scripts/power.py --spec examples/example_power_spec.json --out "$WORK/power.json"
cp examples/example_fill.json "$WORK/fill.json"
python3 scripts/consistency.py --index "$WORK/case_index.json" --skeleton "$WORK/plan_skeleton.json" \
  --fill "$WORK/fill.json" --power "$WORK/power.json" --case examples/example_case.json --out "$WORK/consistency.json"
python3 scripts/assemble.py --index "$WORK/case_index.json" --skeleton "$WORK/plan_skeleton.json" \
  --fill "$WORK/fill.json" --consistency "$WORK/consistency.json" --power "$WORK/power.json" \
  --case examples/example_case.json --example --out "$WORK/result.json"
python3 scripts/selfcheck.py --result "$WORK/result.json" --power "$WORK/power.json" \
  --skeleton "$WORK/plan_skeleton.json" --example --out "$WORK/selfcheck.json"
```

期望：

```
case_id=EX-08-ALGAE-001 candidates=3 domains=5
{"design": "k_group", "n_per_group": 6, "n_total": 24, "achieved_power": 0.88}
{"checks": 188, "failed": 0, "domain_rows": 5}
{"status": "success", "gaps": 0, "failures": 0, "evidence": {"exact": 3, ...}, "coverage": 1.0}
{"passed": 162, "failed": 0, "warned": 0}
```

## 复跑负向示例

```bash
WORK=/tmp/ex08neg
rm -rf "$WORK" && mkdir -p "$WORK"
python3 scripts/parse_case.py --case examples/example_negative_case.json --work "$WORK"
python3 scripts/design_builder.py --index "$WORK/case_index.json" --out "$WORK/plan_skeleton.json"
python3 scripts/power.py --spec examples/example_power_spec.json --out "$WORK/power.json"
python3 scripts/consistency.py --index "$WORK/case_index.json" --skeleton "$WORK/plan_skeleton.json" \
  --fill examples/example_negative_fill.json --power "$WORK/power.json" \
  --case examples/example_negative_case.json --out "$WORK/consistency.json"
python3 scripts/assemble.py --index "$WORK/case_index.json" --skeleton "$WORK/plan_skeleton.json" \
  --fill examples/example_negative_fill.json --consistency "$WORK/consistency.json" \
  --power "$WORK/power.json" --case examples/example_negative_case.json --example --out "$WORK/result.json"
```

期望 `consistency` exit 1，失败项至少包含：

- `variables_controls_nonempty` / `groups_has_control`（缺对照）；
- `parameters_in_domain`（光照 220 高于 200）；
- `resource_math`（18 瓶不足 24）；
- `ethics_confirmation`（伦理未确认）；
- `readout_success_quant`（「效果明显改善」不可量化）；
- `risks_at_least_3`、`missing_info_nonempty`。

`result.status` 应为 `partial`，`checks.consistency_failures` 保留全部失败项；再用成功示例的 power 复跑自检：

```bash
python3 scripts/selfcheck.py --result "$WORK/result.json" \
  --power examples/example_power.json --example --out "$WORK/selfcheck.json"
```

期望 `{"passed":128,"failed":7}`、exit 1；7 项为负例故意削项（缺对照、缺对照分组、判据不可量化、依据/风险/缺口不足、变量不完整），不是脚本崩溃。完整断言基线见 `example_negative_expected.json`：`status=partial`、9 个失败键、证据 `2/0/0/3`。

## 无 fill 基线回归

不传 `--fill` 时运行同一案例：

```bash
python3 scripts/run_all.py --case examples/example_case.json --task examples/task.md \
  --work /tmp/b08 --out /tmp/b08/out --power-spec examples/example_power_spec.json --example
```

预期 `status=partial`、`baseline_auto=true`、`missing_info` 4 项；`checks.consistency_failures` 只留「控制映射缺失」与「light_intensity=220 越界」2 项硬失败，内容类 4 项移到 `checks.consistency_warnings`；selfcheck 95/0/5，exit 0。完整摘要见 `example_baseline_expected.json`。

## 覆盖的设计分支

| 分支 | 成功示例 | 负向示例 |
|---|---|---|
| 从 3 个候选版本选基底 | v3 覆盖最全 | 同 |
| 参数域越界修正 | 220→125 | 保留 220 触发 |
| 功效驱动 n | k=4 → n=6 | 同 |
| 规则：资源数量 | 30 瓶 ≥24 | 18 瓶 <24 |
| 规则：对照映射 | G1 `controls_for` | 删除 G1 |
| 规则：判读可量化 | µ + 阈值 | 「明显改善」 |
| 规则：伦理确认 | 不触发 | 人体样本触发 |
| 规则：success 诚实性 | 0 失败 | 9 失败 → partial |

## 注意

示例中的文献 S1/S2、价格 80 元/L、摇床参数均为虚构，仅用于演示；真实案例必须用 `case.json` 给的合同/文献值。


