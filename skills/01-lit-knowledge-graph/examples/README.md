# 示例（EXAMPLE，非正式案例结果）

本目录所有内容都是**为演示接口而编写的合成虚拟材料**，不是真实论文：

- DOI 前缀 `10.0000/example.*` 是刻意不可解析的占位符；
- 作者名为 `Example Author A/B/C`；
- 数值（1.2 / 0.8 GPa cm、80 / 60 wt%、720 / 480 h）均为演示用虚构值。

**不得引用、不得当作领域事实、不得作为正式案例答案提交。**

## 文件

| 文件 | 说明 |
|---|---|
| `example-case/primary-material.json` | 第一篇虚拟论文（4 段，JATS 风格段号 `PRI-P01…`） |
| `example-case/secondary-material.json` | 第二篇虚拟论文（4 段，段号 `SEC-Q01…`） |
| `example-case/material.json` | 两篇段落的汇总索引（与上面内容一致） |
| `example-case/corpus-manifest.json` | DOI/作者/哈希/许可证占位 |
| `example-case/case.json` | 案例描述与 `output_contract` |
| `example-case/graph-draft.json` | 手工编写的图草稿（22 节点 / 15 边 / 4 合并决策） |
| `example-case/paragraph-index.json` | `build_graph.py index` 生成的真实索引 |
| `example-case/merge-candidates.json` | `align` 输出的跨篇候选（精确/模糊/缩写定义） |
| `example_result.json` | `pack` 组包 + 5 条真实查询后的示意结果，`"EXAMPLE": true` |
| `graph.mmd` / `graph.nodes.csv` / `graph.edges.csv` | `export` 生成的可读图与表格视图 |
| `query-records.json` | 5 条查询的原始执行记录（含 1 条无命中） |
| `three-way-align/` | 三篇同名材料的对齐夹具：1 组候选、1 merge / 2 keep_separate |
| `three-way-align/expected.json` | 合并决策期望：3 条、1 merge / 2 keep、每对含 decision |
| `three-way-align/example_result.json` | 用 `pack` 组出的夹具结果，供 `coverage_audit --expected` 断言 |
| `two-column-case/` | 1 份 2 页双栏合成 PDF + 固定顺序断言，验证全宽标题分 band、左栏先于右栏 |
| `README.md` | 本说明 |

## 复现

```bash
cd <skill-dir>

python3 scripts/build_graph.py index \
  --case examples/example-case/case.json --input-dir examples/example-case \
  --out examples/example-case/paragraph-index.json

python3 scripts/build_graph.py align \
  --index examples/example-case/paragraph-index.json \
  --graph examples/example-case/graph-draft.json \
  --out examples/example-case/merge-candidates.json

python3 scripts/build_graph.py pack \
  --index examples/example-case/paragraph-index.json \
  --draft examples/example-case/graph-draft.json \
  --queries examples/query-records.json \
  --case examples/example-case/case.json \
  --out /tmp/example_result.json

python3 scripts/build_graph.py export --result /tmp/example_result.json \
  --out /tmp/graph --format both

python3 scripts/query_graph.py --graph /tmp/example_result.json \
  --path "Method>uses>Material" --query "哪些方法使用了哪些材料？" \
  --save /tmp/query-records.json

python3 scripts/selfcheck.py --result examples/example_result.json
python3 scripts/coverage_audit.py --result examples/example_result.json \
  --index examples/example-case/paragraph-index.json
```

覆盖审计输出 `7/12 entity types, 7/10 relation types`、段落 8/8、引句绑定 37/37、查询 5/5（4 条有命中）、合并 4/4 有 `basis`。缺失的 5 类实体是合成材料没有出现，不是脚本漏抽；不通过补造节点凑数。

## 这个示例演示了什么

1. 两篇材料的段落分别带 `primary` / `secondary` 来源，节点/边不串篇；
2. 22 个节点覆盖 7 类实体，15 条边覆盖 7 类关系；
3. 4 条合并决策：1 条 `merge`（EIS 全称/缩写），3 条 `keep_separate`（同名不同样品、他人转述、同指标不同测量实例）；
4. 1 组冲突边（`g-blistering`，两条 `reports` 结论相反，条件不同，均保留）；
5. 5 条真实执行的查询，其中 1 条 `Method>uses>Dataset` 无命中，保留空 `hits` 与「材料可能未报告」的 `answer`，证明没有伪造结果。
6. `export` 生成的可读视图：Mermaid 图可直接渲染，CSV 可进 Excel 复核每个节点/边的 `paragraph_id` 与引句。
7. `three-way-align/` 单独演示三篇同名材料：候选只有一组，决定是 1 条 `merge` + 2 条 `keep_separate`，证明“同名 ≠ 合并”。
8. `pdf-case/` 用两个 2 页 PDF 走通同一条链：`index: 8 paragraphs`、`page` 1/2、`pack: 22 nodes / 15 edges / 5 queries`，并由 `pdf_check.py` 断言页码与锚点；详见 `pdf-case/README.md`。
9. `two-column-case/` 用 1 份 2 页双栏 PDF 固定 12 段阅读顺序：全宽标题切 band、左栏优先，`pdf_check.py --order` 只在顺序完全一致时 exit 0。
