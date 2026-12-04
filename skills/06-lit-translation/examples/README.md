# 示例（全部为合成虚构内容）

`example-case/paper.md` 是一篇两页的虚构论文，标题与 DOI 风格内容均为接口测试编造，**不是真实文献**。示例产物 `example_result.json` 带 `"EXAMPLE": true`，`status: partial` 只因第 2 页是无文字层扫描页；正式论文全部有文字层且逐段译完时状态为 `success`。

## 演示了什么

1. **公式与编号**：行内 `k = 2.5×10-3 s-1 (1)` 与独立公式 `k = A exp(-Ea/(RT)) (2)`，译文保留公式、单位和两个编号。
2. **引用标记**：`[12,14]` 原样保留，不被改写成“文献 12”。
3. **表格与表头**：`Table 1` 表题 + 竖线表头 + 两条数据行，分别成段、统一计入 `table_headers`。
4. **图注**：`Figure 1` 题注进入 `figure_captions` 桶。
5. **术语多译名冲突**：`carbonaceous deposit` 同时出现“碳质沉积物/积碳沉积物”，`glossary_conflicts` 记录取舍，最终统一为“碳质沉积物”。
6. **扫描页无文字层**：第 2 页只有 `[[no_text_layer]]`，该段 `untranslated`，整体 `status: partial`。
7. **六类守恒**：数字 34、单位 13、公式编号 2、引用标记 3、否定 2、模态 0，全部通过。
8. **批次规划**：22 段中 21 段可译，切成 4 批（含 1 段不可译），每批带前文上下文与已锁术语。
9. **逐段术语锁与符号保护**：44 个段-术语对、21 个已译段的公式/下标全部通过。
10. **独立公式与数据行回归**：主示例的 `S0009` 是独立公式（`equations 1/1`）；`formula-fixture/` 另用 9 段小样本验证 `equation` 与 `table_row` 分类，防止表行被误判成 `heading`。

## 公式与表格夹具

`formula-fixture/source.txt` 是另一个合成小样本，只测分段：独立公式行 → `equation`，表头后的 `| A | ... |` → `table_row`。预期 9 段、`equation: 1`、`table_row: 2`；`fill.json` + `expected.json` 再走一遍 `run_all` 与 `selfcheck --expected`，断言 `S0003` 公式原样、`S0006/S0007` 表行结构不丢。复现命令见 `formula-fixture/README.md`。它不参与 `example_result.json`，避免把两个案例的段号混在一起；主示例自己的公式覆盖见 `S0009` 与 `coverage.equations`。

## 复现

```bash
cd submissions/product-arena-01-5a9928c1

python scripts/prepare.py \
  --input examples/example-case/paper.md \
  --out examples/example-case/source.txt

python scripts/segment.py \
  --text examples/example-case/source.txt \
  --out examples/example-case/segments.json

python scripts/extract_terms.py \
  --segments examples/example-case/segments.json \
  --out examples/example-case/glossary.json

python scripts/plan_batches.py \
  --segments examples/example-case/segments.json \
  --glossary examples/example-case/glossary.json \
  --out examples/example-case/batches.json

python scripts/consistency.py assemble \
  --segments examples/example-case/segments.json \
  --glossary examples/example-case/glossary.json \
  --fill examples/example-case/fill.json \
  --case examples/example-case/case.json \
  --out examples/example_result.json

python scripts/selfcheck.py --result examples/example_result.json
python scripts/selfcheck.py --selftest
python scripts/consistency.py check --result examples/example_result.json
python scripts/consistency.py export --result examples/example_result.json \
  --out examples/bilingual.md
```

预期输出：

- `segment: 22 segments`，其中 `title 1 / body 7 / heading 6 / equation 1 / table_caption 1 / table_header 1 / table_row 2 / figure_caption 1 / reference 2`；
- `plan: 21 segment(s) -> 4 batch(es), 1 untranslatable`；
- `assemble: 22 segments (21 translated)`，`coverage paragraphs 14/13`、`figure_captions 1/1`、`table_headers 4/4`、`equations 1/1`、`references 2/2`；
- `term locks: 44 segment pair(s), 0 violation(s)`、`protected tokens: 21 segment(s), 0 failure(s)`；
- `selfcheck: ok True`，`selftest: all 9 fixtures behaved as expected`；
- `check` exit 0，`term_consistency_rate 1.0`，六类守恒全过。

如果按批写译文，改用 `--fill-dir`，输出应与单文件 `--fill` 的 `translation/coverage/conservation/glossary` 完全一致：

```bash
python scripts/run_all.py --input examples/example-case/paper.md \
  --case examples/example-case/case.json \
  --fill-dir examples/example-case/fill-batches \
  --glossary examples/example-case/glossary.json \
  --work /tmp/batch06-work --out /tmp/batch06-result.json
python scripts/selfcheck.py --result /tmp/batch06-result.json \
  --segments /tmp/batch06-work/segments.json
```

预期 `fill-dir: merged 3 batch file(s)`、`run_all exit 0`、`selfcheck ok True`；重复 `seg_id` 若译文不一致，或同段一批有非空译文、另一批列为不可译，会在合并阶段报错。

## 文件

| 文件 | 说明 |
| --- | --- |
| `paper.md` | 合成论文原文，含页标记与 `[[no_text_layer]]` |
| `source.txt` | `prepare.py` 的标准化输出（与原文一致） |
| `segments.json` | 22 段及类型、页码、flags |
| `glossary.json` | 21 条术语，15 条预锁、6 条待锁 |
| `fill.json` | 逐段译文、术语锁定、冲突与未译说明 |
| `fill-batches/` | 同一份 `fill.json` 按 8/7/7 段拆成的 3 个批次，用于验证 `--fill-dir` 合并 |
| `batches.json` | 批次规划（4 批，含上下文与已锁/待锁术语） |
| `case.json` | 示例 case_id 与输入清单 |
| `example_result.json` | 最终契约产物，`EXAMPLE: true` |
| `bilingual.md` | 双语对照 Markdown（段号/原文/译文/校验标记） |
| `selfcheck-report.json` | `selfcheck` 的检查明细 |

示例中的数值、作者、刊名、DOI 均为虚构；不要把它们当作真实文献引用。

## PDF 整链（`pdf-case/`）

`pdf-case/paper.pdf` 是 2 页合成 PDF：第 1 页有文本层，含独立公式 `k = A exp(-Ea/(RT)) (2)`、竖线表格和 2 条参考文献；第 2 页是空白扫描页。这里的页码是**合成 PDF 的文件页序**，不是期刊页码。复现：

```bash
python scripts/run_all.py --input examples/pdf-case/paper.pdf \
  --case examples/pdf-case/case.json --fill examples/pdf-case/fill.json \
  --glossary examples/pdf-case/glossary.json --work /tmp/pdf06-work \
  --out examples/pdf-case/example_result.json
python scripts/pdf_check.py --segments examples/pdf-case/segments.json \
  --result examples/pdf-case/example_result.json
```

预期：`prepare` 2 页、`segment` 22 段、`coverage.equations 1/1`、`selfcheck ok True`、`pdf_check: OK 22 segments / page 1-2 boundary / equation 1 / table rows 2 / no-text page`。`pdf-case/README.md` 有逐文件说明。
