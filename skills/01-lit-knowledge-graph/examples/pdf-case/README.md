# PDF 材料示例（01）

这两个 PDF 是从 `example-case/primary-material.json` 与 `secondary-material.json` 的合成段落生成的，**不是真实论文**，只用于验证 PDF 文本层到知识图谱的整链：

- 2 个 PDF × 2 页；
- 每页 2 个正文块；
- `paragraph_id` 由 PDF 块顺序生成：`primary-p001`…`primary-p004`、`secondary-p001`…`secondary-p004`；
- 页码写入 `paragraph-index.json` 的 `page` / `pages`，是**合成 PDF 的文件页序**，不是期刊页码；节点/边仍绑定 `paragraph_id + quote`。
- PyMuPDF 分支检测双栏并按“全宽块分段、左栏先于右栏”读取；本示例是单栏页，顺序与页内文本一致。

复现：

```bash
python scripts/build_graph.py index \
  --case examples/pdf-case/case.json \
  --input-dir examples/pdf-case \
  --out examples/pdf-case/paragraph-index.json

python scripts/build_graph.py pack \
  --index examples/pdf-case/paragraph-index.json \
  --draft examples/pdf-case/graph-draft.json \
  --queries examples/pdf-case/query-records.json \
  --case examples/pdf-case/case.json \
  --out examples/pdf-case/example_result.json

python scripts/selfcheck.py \
  --result examples/pdf-case/example_result.json \
  --index examples/pdf-case/paragraph-index.json

python scripts/pdf_check.py \
  --index examples/pdf-case/paragraph-index.json \
  --result examples/pdf-case/example_result.json
```

预期：`index: 8 paragraphs from 2 source(s)`；`pack: 22 nodes / 15 edges / 5 queries`；`selfcheck: ok True`；`pdf_check: OK 2 PDFs / 2 pages each / 8 paragraphs / 22 nodes / 15 edges`。

PDF 读取顺序为 PyMuPDF → pdfplumber → `pdftotext -layout`；三者都不可用时 `index` 直接报错，不静默产出空图。
