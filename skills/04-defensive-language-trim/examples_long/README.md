# 长稿回归案例（EXAMPLE-LONG-04，非平台案例）

用于验证长稿规模化不漏判：同一稿件有 22 段、68 句、3026 字，覆盖 16 处可删冗余、
7 处必须保留的边界句，其中包含 2 处双重否定（e03、e15）和 2 处“先扩界再否认”
（e04、e16）。结果不是平台分，只用于回归脚本与审稿人复核。

## 文件

| 文件 | 作用 |
|---|---|
| `case.json` | `case_id=EXAMPLE-LONG-04`，声明 9 个输出字段 |
| `task.md` | 纯任务要求；正文只在 `materials/draft.md`，避免把稿件混进任务 |
| `materials/draft.md` | 68 句长稿，含重复情态、空泛扩界、读者建议等 |
| `materials/research_record.md` | 设计、42 例、12 周、p=0.16、p=0.21、NF-κB 18%、伦理批号 |
| `edits.json` | 16 条 edits、7 条 kept、`length_justification` |
| `example_scan.json` | 扫描快照：候选、保护句、反例 |
| `example_result.json` | `assemble.py --example` 生成，`status=success`，ratio 0.929 |
| `example_revision.md` | 改写后的正文 |
| `edit-ledger.md` | 逐条改动台账 |

## 复现

```bash
mkdir -p /tmp/long04/work /tmp/long04/out
cp examples_long/edits.json /tmp/long04/work/edits.json
python3 scripts/defensive_scan.py --input examples_long \
    --work /tmp/long04/work --out /tmp/long04/out
python3 scripts/assemble.py --case examples_long/case.json \
    --work /tmp/long04/work --out /tmp/long04/out --example
python3 scripts/selfcheck.py --result /tmp/long04/out/result.json \
    --case examples_long/case.json
python3 scripts/verify_example.py
```

预期：`ASSEMBLE success | edits=16 kept=7 ratio=0.929 issues=0`，
`SUMMARY pass=27 fail=0`，`EXAMPLE_DIFF pass edits=16 kept=7`。长度比为 0.929，
落在带 `length_justification` 的 0.65–1.05 区间内；`verify_example.py` 会逐条核对
`edits.json` 的 before/after，并把重放正文与 `example_result.result.text` 做全等比较。
