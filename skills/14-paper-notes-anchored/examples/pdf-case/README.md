# PDF 页码样例（A/B 中的 B）

这是一份**合成的文字层 PDF**，用于验证 `page` 锚点与摘要/正文双边冲突；它不是真实论文，也不是真实临床试验，不得当作文献引用。

## 与 A 的区别

| | A：`examples/example-case` | B：`examples/pdf-case` |
|---|---|---|
| 材料 | `paper.md` | `paper.pdf`（2 页，有文字层） |
| `page` | `not_reported` | `1` / `2` |
| 页码来源 | 无 PDF 页码，按段落锚定 | PyMuPDF 读取真实页对象 |
| 摘要/正文冲突 | 31.0 vs −28.4，双边 `conflicts` | 同一组 31.0 vs −28.4；`scan` 输出 `conflicts` 候选 |

## 复跑

```bash
python scripts/notes.py prepare --input-dir examples/pdf-case --case examples/pdf-case/case.json
python scripts/notes.py scan --index work/paragraph-index.json --out work/pdf-candidates.json
python scripts/notes.py read --outline
```

预期索引特征：`pages=2`、`page_mode=pdf_pages`、`sections=16`、`paragraphs=35`。下面的 P 编号以本机 PyMuPDF 解析为例；换解析器（pdfplumber/pdftotext）时段落编号可能变化，锚定应以 `quote + page` 为准。关键锚点：

- 摘要 Results：`P0009`，`page=1`，`section=S02`；31.0 min/day。
- 正文 Primary outcome：`P0026`，`page=2`，`section=S11`；−28.4 min/day。
- 作者局限：`P0033`，`page=2`，`section=S15`。

`scan` 的候选键是 `conflicts`，同时保留 `abstract_conflicts` 兼容别名；本样例应得到 1 条候选（31.0 vs −28.4，`min/day`，`sitting`）。`anchors.json` 记录了上述锚点，`paper.pdf` 与 `case.json` 可独立复跑。
