# 表格重建与合并单元格

## 目标

从 PDF 的矢量线或文本对齐中恢复“逻辑网格”，而不是只把文字按 y 行拼在一起。每个单元格必须有 `row/col/rowspan/colspan`；没有文字的空单元格保留结构位置但 `bbox=null`，不推断补字。

## 有线框：先找列边界，再逐行判断

1. 横向线段按 y 聚类，按 x 重叠分组，得到表格的 `bbox` 与 `ys`。
2. 竖直线段按 x 聚类。关键点：合并表头会让某条内部竖线只出现在部分行，不能要求它贯穿整张表。只要它与表格 `bbox` 的重叠达到表高的 20%，就纳入候选 `xs`。
3. `grid_cells` 对每个 `(row, col)`：
   - 右侧竖线 `xs[c+1]` 在该行缺失 → 与右格合并，最终得到 `colspan`；
   - 下方横线 `ys[r+1]` 在该列缺失 → 与下格合并，最终得到 `rowspan`。
4. 单元格文字只接受中心在格内、宽度不超过格宽 2.2 倍的 span；跨列长行回到正文，不塞进表里。

## 合并表头的最小验收

`examples/demo.pdf` 表 1：

- `n_rows=4`、`n_cols=3`；
- `cells[0]`：`row=0,col=0,colspan=2,text="Group"`；
- `cells[1]`：`row=0,col=2,colspan=1,text="Value"`；
- 数据行：`alpha/12.3/low`、`beta/19.2/mid`、`gamma/30.1/high`；
- 结构断言：2 个表头单元 × 3 行数据；`data_rows=3`，不是把 `Group` 和 `Value` 当两列数据；
- `html` 首行两个 `<th>`，第一个带 `colspan="2"`；
- `markdown` 首行前写“合并单元格：row=0 col=0 colspan=2 …；Markdown 不表达 colspan，完整网格见 html”，表格行仍保留三列占位（Markdown 语法不支持 colspan，不能靠空单元格假装合并）；
- `csv` 第一行保留表头，其后是数据行；不把表头重复写成数据。

## 表题只出现一次

表题行保留为独立的 `type=caption` 块，带 `table_id` 与 `caption_for`；表格块只写 `[TABLE n]`，并带 `caption_block` 回指。`tables[].caption` 存表题原文，禁止再把表题拼进表格块文本，否则正文会出现两份表题且无法判断哪份是阅读顺序中的主副本。

## 跨页续表

合并条件三选一：表号相同；续页题注含 `(continued)/(cont.)`；几何上“上页表底 > 0.52 页高、下页表顶 < 0.40 页高、列锚点差 ≤6.5pt”。合并时若续页首行与主表表头逐字相同，丢弃该行并记 `header_repeat_dropped=true`；`parts[]` 记录每个续页的页码、bbox、增加行数。

## 无线框表

用单元格左边界聚类成列锚点，向后扩行时允许最多跳过 3 行不匹配；至少 3 行匹配才成表，且需至少两列在 ≥2 行出现。用短单元格占比和数字占比拒掉双栏正文误判；输出 `confidence=0.62` 并在 `gap_report` 写 `table_no_ruling_lines`，提示引用数值前抽查列归属。

## 扫描页表格

OCR 只提供文字和 bbox，不提供矢量线。表格仍按 OCR 行的几何聚类；单字 OCR 漏检的单元格保留结构位置但 `text=""`、`bbox=null`，并写 `table_cells_empty`。禁止按行号或相邻单元格推断缺失值。

## 复核命令

```bash
python scripts/run.py --input examples/demo_case --out ./out_demo
python scripts/check.py --result ./out_demo/result.json --case examples/demo_case/case.json --strict
python scripts/query.py --result ./out_demo/result.json --table 1
python scripts/selftest.py
```

`check.py` 会检查表格填充率、空单元格、几何越界、表号冲突，以及 `rowspan/colspan` 占格重叠与 `n_rows × n_cols` 缺格；`query.py --table 1` 直接打印单元格矩阵和 `table_id`，用于人工对照原表。
