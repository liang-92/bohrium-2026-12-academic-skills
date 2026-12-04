# 公式与表格分段夹具（合成，仅用于回归）

`source.txt` 不是真实论文，只用来验证两件事：

1. 独立公式行被切成 `equation`，不是正文；
2. 表头后的数据行被切成 `table_row`，不会因为以 `| A |` 开头被误判成 `heading`。

## 复现

```bash
python scripts/segment.py --text examples/formula-fixture/source.txt \
  --out examples/formula-fixture/segments.json
```

端到端公式/表行保留断言（不写回示例目录，输出到临时目录）：

```bash
python scripts/run_all.py --input examples/formula-fixture/source.txt \
  --case examples/example-case/case.json \
  --fill examples/formula-fixture/fill.json \
  --work /tmp/formula06-work --out /tmp/formula06.json

python scripts/selfcheck.py --result /tmp/formula06.json \
  --segments /tmp/formula06-work/segments.json \
  --expected examples/formula-fixture/expected.json
```

`expected.json` 断言 9 段全部有译文、`S0003` 仍是 `equation` 且公式原样、`S0006/S0007` 仍是带竖线的 `table_row`；`formula_tokens` 里的 `k`、`A`、`Ea`、`RT`、`(2)` 任一丢失都会 exit 1。

## 预期输出

```text
segment: 9 segments {'title': 1, 'body': 2, 'equation': 1, 'table_caption': 1,
                     'table_header': 1, 'table_row': 2, 'figure_caption': 1}; pages=1
```

段号与类型：

| seg_id | type | text |
|---|---|---|
| S0001 | title | Synthetic Formula and Table Fixture |
| S0002 | body | The rate constant follows Eq. (2). As reported previously [3], ... |
| S0003 | equation | k = A exp(-Ea/(RT)) (2) |
| S0004 | table_caption | Table 2. Rate parameters for the synthetic fixture |
| S0005 | table_header | \| Sample \| k (s-1) \| Ea (kJ mol-1) \| |
| S0006 | table_row | \| A \| 2.5×10-3 \| 85 \| |
| S0007 | table_row | \| B \| 1.8×10-3 \| 92 \| |
| S0008 | figure_caption | Figure 1. Synthetic rate comparison. |
| S0009 | body | [1] Example Author. Synthetic reference entry. ... |

公式段进入 `coverage.equations`，两条数据行进入 `coverage.table_headers`；`k`、`Ea`、`(2)`、`[3]` 由 `protected_tokens` 在 assemble 时逐段核对，译文中缺一个就会进 `protected_token_failures`。
