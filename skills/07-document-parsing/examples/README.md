# 示例说明（EXAMPLES）

这里的 PDF 是**合成件**，只为演示能力边界，不是真实论文，也不对应任何比赛案例。

- `demo.pdf`：两页。第 1 页双栏、含一个有线框 4×3 表（表头首格 `colspan=2`）与带编号公式 (1)；第 2 页是把文字渲染成图片后插回去的扫描页（无文字层）。
- `single_column.pdf`：一页单栏对照件，含一段正文、一个两级标题、一张 3×2 有框表。用于验证不会把单栏页误判成双栏（`rule=y-order`、`gutters=[]`）。
- `demo_case/`：目录式输入的样例（`case.json` + `demo.pdf`），用于演示 `run.py --input` 的目录解析与 `required_files` 生成。
- `example_result.json`：对 `demo_case` 跑出的结果，顶层带 `EXAMPLE: true`，`status_reason` 为实际缺口说明；预期 `status=partial`、25 blocks、1 个 4×3 表（首格 `colspan=2`）、1 个公式。**不得**把它当作正式案例结论引用。
- `single_column_result.json`：对 `single_column.pdf` 跑出的结果，`status=success`、`blocks=10`、`tables=1`、`EXAMPLE: true`；与双栏结果对照阅读顺序。
- `example_case.json`：样例契约（与 `demo_case/case.json` 内容一致），方便单独查看。

复现：

```bash
python scripts/make_demo_pdf.py --out examples/demo.pdf
python scripts/make_demo_pdf.py --single-out examples/single_column.pdf
python scripts/run.py --input examples/demo_case --out examples/_out
python scripts/run.py --pdf examples/single_column.pdf --out examples/_out_single
python scripts/check.py --result examples/example_result.json
python scripts/selfcheck.py --result examples/single_column_result.json --root .
```

预期：`status=partial`（扫描页触发 `no_text_layer`，OCR 成功），表 1 为 4×3，表头首格 `colspan=2`（`Group` 横跨前两列，`Value` 在第三列），公式 (1) 的 LaTeX 为 `E = m c\^2 (1)`（`^` 在 LaTeX 里需要转义，解析器按原样输出并标注）。
