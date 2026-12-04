# 示例说明（EXAMPLES）

这里的 PDF 是**合成件**，只为演示能力边界，不是真实论文，也不对应任何比赛案例。

- `demo.pdf`：两页。第 1 页双栏、含一个有线框 3×4 表与带编号公式 (1)；第 2 页是把文字渲染成图片后插回去的扫描页（无文字层）。
- `demo_case/`：目录式输入的样例（`case.json` + `demo.pdf`），用于演示 `run.py --input` 的目录解析与 `required_files` 生成。
- `example_result.json`：对 `demo_case` 跑出的结果，顶层带 `EXAMPLE: true`，`status_reason` 以 `EXAMPLE：` 开头。**不得**把它当作正式案例结论引用。
- `example_case.json`：样例契约（与 `demo_case/case.json` 内容一致），方便单独查看。

复现：

```bash
python scripts/make_demo_pdf.py --out examples/demo.pdf
python scripts/run.py --input examples/demo_case --out examples/_out
python scripts/check.py --result examples/example_result.json
```

预期：`status=partial`（扫描页触发 `no_text_layer`，OCR 成功），表 1 为 4×3 且表头为 `Group/Metric/Value`，公式 (1) 的 LaTeX 为 `E = m c\^2 (1)`（`^` 在 LaTeX 里需要转义，解析器按原样输出并标注）。
