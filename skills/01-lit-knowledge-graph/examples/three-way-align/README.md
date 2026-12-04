# 三篇同名材料的 keep-separate 反例（合成）

三篇虚构材料用了同一个方法名 `zinc-rich epoxy primer`，但只有 A/C 的基材与锌含量一致；B 是 Q235 钢、60 wt%，不能因为同名就并进 A/C。

## 复现

```bash
python scripts/build_graph.py index --case examples/three-way-align/case.json \
  --input-dir examples/three-way-align --out examples/three-way-align/paragraph-index.json

python scripts/build_graph.py align --index examples/three-way-align/paragraph-index.json \
  --graph examples/three-way-align/graph-draft.json \
  --out examples/three-way-align/merge-candidates.json

python scripts/build_graph.py pack --index examples/three-way-align/paragraph-index.json \
  --draft examples/three-way-align/graph-draft.json \
  --case examples/three-way-align/case.json \
  --out examples/three-way-align/example_result.json --example

python scripts/coverage_audit.py \
  --result examples/three-way-align/example_result.json \
  --index examples/three-way-align/paragraph-index.json \
  --expected examples/three-way-align/expected.json
```

## 预期

```text
index: 3 paragraphs from 3 source(s); 0 warning(s)
align: 1 exact + 0 fuzzy + 0 abbreviation cross-paper candidate pair(s)
```

`merge-candidates.json` 只给出一个候选组（n-a / n-b / n-c），`default_decision` 是 `keep_separate`；真正的决定写在 `graph-draft.json` 的 `merges[]`：

| 对 | 决定 | 依据 |
|---|---|---|
| A ↔ B | `keep_separate` | 基材 AA2024 vs Q235、锌含量 80 vs 60 wt% 不同 |
| B ↔ C | `keep_separate` | 基材 Q235 vs AA2024、锌含量 60 vs 80 wt% 不同 |
| A ↔ C | `merge` | 同方法、同基材、同锌含量，同一涂层概念 |

预期 `merges` 共 3 条：1 条 `merge`、2 条 `keep_separate`。`coverage_audit --expected` 会逐对比较 `a`、`b` 与 `decision`，并检查每条都有非空 `basis`；不一致时 exit 1。`example_result.json` 是这份夹具的 3 节点、0 边、0 查询结果，只用于决策断言，不是正式图谱样例。这份夹具不参与 `example_result.json`，只用于演示“同名候选 ≠ 合并决定”。
