# PDF 整链示例（06）

`paper.pdf` 是由 `example-case/paper.md` 的合成段落生成的 **2 页 PDF**：第 1 页有文本层，包含标题、章节、公式 `k = A exp(-Ea/(RT)) (2)`、竖线表格和两条参考文献；第 2 页是无文字层的空白页，用来验证扫描页降级。全部内容均为合成测试数据，不是真实论文。

复现：

```bash
python scripts/run_all.py \
  --input examples/pdf-case/paper.pdf \
  --case examples/pdf-case/case.json \
  --fill examples/pdf-case/fill.json \
  --glossary examples/pdf-case/glossary.json \
  --work /tmp/pdf06-work \
  --out examples/pdf-case/example_result.json

python scripts/selfcheck.py \
  --result examples/pdf-case/example_result.json

python scripts/pdf_check.py \
  --segments examples/pdf-case/segments.json \
  --result examples/pdf-case/example_result.json
```

预期：`prepare: 2 page(s) via pymupdf`；`segment: 22 segments`，其中 `equation 1 / table_header 1 / table_row 2`；`assemble: 22 segments (21 translated)`，`coverage.equations 1/1`；`selfcheck: ok True`；`pdf_check: OK 22 segments / page 1-2 boundary / equation 1 / table rows 2 / no-text page`。

PDF 读取顺序为 PyMuPDF → pdfplumber → `pdftotext -layout`；没有文本层的页会写成 `[[no_text_layer]]`，不会编造译文。
