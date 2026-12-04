# 示例：合成论文与完整笔记

这个目录是一个**接口演示**，不是真实文献。论文是合成的，目的是把真实阅读中常见的难点压缩进一篇短文：

- 摘要与正文的主要结局数值冲突（31.0 vs −28.4）；
- 一个只有题注、没有图像内容的 Fig. 1；
- 一个只被正文引用、没有表体的 Table 1；
- 5 条作者自述局限 + 2 条复核者识别局限；
- Table 2 的表行作为一等段落，可直接引用；
- A 样例（`example-case`）无 PDF 页码，所有 `page` 必须写 `not_reported`；B 样例（`pdf-case`）有 2 页文字层和真实页对象，页码写 `1` / `2`。

## 文件

| 文件 | 说明 |
|---|---|
| `example-case/paper.md` | 合成论文全文（Markdown） |
| `example-case/case.json` | 模拟输入：case_id、5 个问题、output_contract |
| `example_draft.json` | 已填好的笔记草稿（43 个锚点） |
| `example_result.json` | `pack` 产物，`status=success`，带 `EXAMPLE=true` |
| `example_result.md` | 人读预览 |
| `example_result.csv` | 结果/局限/复用/章节/答案的扁平表 |
| `pdf-case/paper.pdf` | 2 页合成文字层 PDF（B 样例；不是真实论文） |
| `pdf-case/case.json` | PDF 样例的 case 输入 |
| `pdf-case/anchors.json` | PDF 的 P0009/page=1、P0026/page=2 锚点记录 |
| `pdf-case/README.md` | PDF 样例的 A/B 说明与复跑命令 |

## 复现

```bash
cd ..
python scripts/notes.py index --case examples/example-case/case.json --out work/paragraph-index.json
python scripts/notes.py check --draft examples/example_draft.json --index work/paragraph-index.json --case examples/example-case/case.json
python scripts/notes.py pack --draft examples/example_draft.json --index work/paragraph-index.json --case examples/example-case/case.json --out examples/example_result.json
python scripts/selfcheck.py --result examples/example_result.json
python scripts/selfcheck.py --selftest
```

预期：`check` 输出 `errors: 0 | warnings: 0`；`pack` 输出 `status: success`；`selfcheck` exit 0。

PDF 页码样例（B）单独复跑：

```bash
python scripts/notes.py prepare --input-dir examples/pdf-case --case examples/pdf-case/case.json
python scripts/notes.py scan --index work/paragraph-index.json --out work/pdf-candidates.json
```

预期 `pages=2`、`page_mode=pdf_pages`、`P0009` 在第 1 页、`P0026` 在第 2 页，`scan` 的 `conflicts` 为 1 条。

## 读示例时看什么

1. `notes.conflicts[0]`：摘要与正文两边都有引句，`status=unresolved`，`resolution_basis` 说明暂以正文为准但不判摘要错误。
2. `notes.results[3]`：R4 直接引 Table 2 的表行，`location.object=Table 2`。
3. `notes.limits`：L1–L5 是 `author_stated`，L6–L7 是 `reviewer_identified`；后者用 `absence_check` 证明“全文未报告”。
4. `notes.tables_figures`：Fig. 1 与 Table 1 都 `unable_to_read`，各写 `reason` 与 `impact`。
5. `evidence`：43 个锚点去重为 39 条，`fields` 记录同一引句被哪些字段复用。

## 不要照抄

示例中的数值、作者、期刊都是虚构的。真实任务里：

- 不要复制示例的数字到别的论文；
- 不要把 `not_reported` 改成估算页码；
- 不要因为示例有 5 条结果就硬凑 5 条；按材料实际写。


