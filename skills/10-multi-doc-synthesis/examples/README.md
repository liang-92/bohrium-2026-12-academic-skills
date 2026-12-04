# 示例（EXAMPLE）

本目录全部为**合成示例语料**，用于演示矩阵/可比性/冲突/整合格式；不得当作真实论文、真实 DOI 或真实结论。

## 文件

| 文件 | 说明 |
|---|---|
| `example_workorder.json` | 比较任务、3 篇文档、8 个维度、可比性键、输出契约 |
| `corpus/D1.txt` | 稻壳生物炭吸附 MB；qmax 120 mg/g；pH 5-7 内 qmax 随 pH 升高 |
| `corpus/D2.txt` | 同一稻壳生物炭再测；qmax 95 mg/g；pH 5-7 内 qmax 随 pH 降低 |
| `corpus/D3.txt` | TiO2 P25 光催化降解 MB；降解率 95%/60 min；未报告局限与成本 |
| `example_fill.json` | 3×8=24 格矩阵、2 条共识、3 条冲突、三层整合 |
| `example_negative_fill.json` | 故意删 quote、改非法冲突类型、越界引用、缺格的负向 fill；只用于验证检查器会报错，不是期望输出 |
| `example_result.json` | `compare.py` 输出：success、22 exact、2 not_reported、0 failures |
| `example_report.md` | 人读比较报告 |

## 复跑

```bash
WORK=/tmp/ex10
rm -rf "$WORK" && mkdir -p "$WORK"
python3 scripts/ingest.py --workorder examples/example_workorder.json --input-dir examples --work "$WORK"
python3 scripts/extract_fields.py --index "$WORK/corpus_index.json" --out "$WORK/field_skeleton.json"
python3 scripts/compare.py --index "$WORK/corpus_index.json" --skeleton "$WORK/field_skeleton.json" \
  --fill examples/example_fill.json --example --out "$WORK/result.json"
python3 scripts/selfcheck.py --result "$WORK/result.json" --example --out "$WORK/selfcheck.json"
```

期望：

```
docs=3 blocks=31 chars=2339 dims=8
docs=3 dims=8 candidates=53
{"status": "success", "cells": 24, "reported": 22, "not_reported": 2, "exact": 22, "failures": 0}
{"passed": 363, "failed": 0, "warned": 0}
```

## 覆盖的边界

| 边界 | 示例位置 | 预期 |
|---|---|---|
| 不可比维度 | `evaluation_metric` | qmax mg/g vs degradation % → `incomparable` |
| 真实矛盾 | `conflicts[topic=pH 对 qmax 的方向]` | `true_contradiction`，can_merge=false |
| 测量差异 | `conflicts[topic=qmax 绝对值]` | `measurement_diff`，120 vs 95 |
| 方法/任务差异 | `conflicts[topic=任务与评价指标]` | `method_diff`，吸附 vs 光催化 |
| 未报告项 | D3 `limitations`、`budget` | `not_reported` + note，不写成「没有」 |
| 全网格 | 24 格 | 3 docs × 8 dims 无缺格 |
| 证据锚点 | 22 reported | 全部 `paragraph_id` + exact quote |

## 注意

- 示例中的 DOI、期刊、数值均为虚构，只用于演示。
- 示例结果 `status=success` 只代表本 Skill 的静态检查通过，不代表平台官方分数。
- 负向测试建议：删一个 reported 格的 quote、把 conflict type 改成非法值、把 certainty 的 evidence_refs 指向不存在的格，`compare.py`/`selfcheck.py` 应报失败。
