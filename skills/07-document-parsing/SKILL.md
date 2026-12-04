---
name: pdf-structure-parser
description: 把 PDF 论文/报告解析成可复核的结构化结果：逐页保留 bbox 与 block_id，重建双栏阅读顺序、章节树、表格（含合并单元格与跨页续表）、带编号公式与参考文献；无文字层的扫描页走 OCR 或明确降级，绝不猜字。适用于文献解析、正文/表格/公式抽取、解析质量核查与证据回查。
---

# pdf-structure-parser

把“看得见的版面”变成“可回到原文的结构化结果”。所有输出都带页码与 bbox，允许别人逐条复核；解析不出来就写进 gap_report，而不是用看起来合理的文本填满。

## 何时用

- 需要从 PDF 论文里取标题、作者、章节、正文、表格、公式、参考文献，并且要求能标注来源位置。
- 触发词：PDF 解析、文献解析、论文解析、版面还原、阅读顺序、双栏、表格抽取、合并单元格、跨页续表、公式抽取、参考文献抽取、扫描件 OCR、bbox 回查。
- 页面上有双栏、跨页续表、合并单元格、扫描页、编码乱码等“普通抽取会错”的情况。
- 需要对一份已解析结果做质量核查（覆盖率、跨引擎一致性、bbox 合法性、表格网格自洽）。
- 需要在结果上做定点查询（某章、某表、某公式、关键词），并拿到 block_id 作为引用锚点。

不适用：纯图片版面设计分析、需要理解图表趋势的定量读图、加密且无密码的 PDF（会直接报 `encrypted_pdf_requires_password`）。

## 输入

- 一个 PDF 文件，或一个用例目录（目录里含 `case.json` 与 `input/*.pdf`）。
- 可选：页码范围（`--pages 1-6`）、后端（`--backend pymupdf|pdfplumber|pdftotext`）、是否关闭 OCR（`--no-ocr`）、OCR 语言（`--ocr-lang`）。
- 不依赖外部服务；后端按可用性自动回退：PyMuPDF → pdfplumber → poppler `pdftotext -bbox-layout`。OCR 后端：tesseract（若系统有二进制）→ `rapidocr_onnxruntime`（纯 Python）。都没有时只记录缺口。

## 输出

一次运行产出（目录结构固定，文件名小写连字符）：

- `result.json`：契约主体。含 `document`（page_count/title/authors/pages 的 width/height；OCR 页另带 `ocr_used/ocr_engine/ocr_confidence/ocr_lines`）、`blocks[]`（block_id/page/bbox/text/type/order，段落另带 break_reason）、`structure.sections[]`（层级、起止 block）、`tables[]`（cells 带 row/col/rowspan/colspan/bbox/text，空单元格 bbox=null）、`formulas[]`（latex/number/raw_text/confidence）、`references[]`、`evidence_index`、`checks`（coverage/cross_engine/encoding/no_text_layer/geometry/tables/page_order）、`uncertainty`、`gap_report`、`change_log`。`main_result.tables[]` 另带精简的 `cells`、`cell_count`、`merged_cell_count`、`data_rows`，审阅方无需从顶层 `tables` 反推表结构。
- 按 `case.json` 的 `required_files` 生成对应文件：`body.md`、`structure.md`、`tables/table_1.md|csv`、`formulas.md`、`refs.md`、`ocr_text.md`、`uncertain.md` 等；未知文件名走通用 markdown。
- `evidence/*.svg`：逐页叠加图，画出每个 block 的 bbox、阅读序号与 block_id（双栏页另画栏间灰带），供人工抽查。
- `run.json`：本次运行的参数、后端、耗时与事件，便于复现。

| 字段 | 内容 | 复核方式 |
| --- | --- | --- |
| `document` | 页数、标题、作者、每页宽高、sha256、实际后端 | 与 `case.json`/PDF 首页对照 |
| `blocks[]` | block_id、page、bbox、text、type、order、break_reason | 用 bbox 在 `evidence/*.svg` 上定位 |
| `structure.sections[]` | 章节层级、起止 block、标题原文 | 与正文标题逐条对照 |
| `tables[]` | 行/列/rowspan/colspan、cell bbox、空单元格 bbox=null | 对照原表与 `tables/table_*.csv` |
| `formulas[]` | latex、number、raw_text、confidence | 对照原公式与编号 |
| `references[]` | 编号、原文、block_id | 与文末参考文献逐条对照 |
| `checks` / `gap_report` | 覆盖率、跨引擎、编码、几何、表格、页序与缺口 | 每条缺口带页码/block_id |
| `uncertainty` | 阅读顺序、OCR、字体等未决项 | 不把未决项写成确定结论 |

## 触发与输入契约

| 场景 | 常见说法 | 走哪条 |
| --- | --- | --- |
| 双栏论文 | 双栏、阅读顺序、左右栏串了、通栏标题 | 栏缝/XY-cut + `column-change` |
| 表格抽取 | 表格、合并单元格、表头、跨页续表 | `ruled_grid` 或列锚点 + 续表合并 |
| 扫描件 | 扫描页、没有文字层、OCR、图片 PDF | 300dpi OCR；不可用则降级，成功后可抽样核对 |
| 证据回查 | bbox、页码、block_id、原文在哪 | `evidence_index` + `evidence/*.svg` |
| 质量核查 | 覆盖率、跨引擎、编码、表格自洽 | `check.py` / `selfcheck.py` |

`case.json` 最少给 `case_id`、`input_files`、`required_files`；有 `output_contract` 时按别名表逐字对齐，未知字段进 `contract_unmapped` 并写 `field_status`，不静默丢字段。

## 三种场景的照抄命令

双栏论文，先确认阅读顺序：

```bash
python scripts/run.py --input examples/demo_case --out ./out_demo
python scripts/query.py --result ./out_demo/result.json --sections
python scripts/query.py --result ./out_demo/result.json --search "Reading order" --limit 3
python scripts/check.py --result ./out_demo/result.json --case examples/demo_case/case.json --strict
```

有线框/合并表头，重点看单元格矩阵：

```bash
python scripts/query.py --result ./out_demo/result.json --table 1
python -c "import json; t=json.load(open('./out_demo/result.json',encoding='utf-8'))['tables'][0]; print(t['n_rows'], t['n_cols'], [(c['row'],c['col'],c['colspan'],c['text']) for c in t['cells'][:3]])"
```

预期 demo 表 1 为 `4 3`，首格 `(0,0,2,'Group')`；若得到 `4 2` 且 `alpha 12.3` 粘在一格，说明内部分隔竖线被当成“必须贯穿全表”，检查 `pk_table.ruled_grids` 的候选 `xs`。

扫描页，先看 OCR 是否可用：

```bash
python scripts/run.py --probe
python scripts/run.py --pdf scan.pdf --out ./out_scan
python scripts/check.py --result ./out_scan/result.json --strict
```

有文字层页 + 无文字层页混合时，扫描页会写 `no_text_layer` 缺口，状态为 `partial`；全部页面都没有文字层且 OCR 不可用时为 `cannot_determine`，不会用空白块冒充成功。

## 本地验收基线

| 样例 | 预期 | 说明 |
| --- | --- | --- |
| `examples/demo_case` | `partial`，25 blocks，1 table 4×3，1 formula | 双栏 + 合并表头 + 扫描页 |
| `examples/single_column.pdf` | `success`，10 blocks，1 table 3×2 | 单栏对照，`rule=y-order` |
| N01-C01 | `success`，38 blocks，表 1 4×4 | 双栏真实样例 |
| N01-C02 | `success`，7 blocks，表 1 31×5 | 跨页续表 |
| N01-C03 | `partial`，8 blocks，表 1 4×3 | 扫描页，空单元格不补 |

这些数字是本机实测基线，不是平台分数；换 PDF 或换 OCR 引擎后 block 数可能变化，但状态与缺口必须可解释。

`status` 四态：`success`（无高/中缺口且覆盖率达标）、`partial`（有缺口但已解析部分可用，缺口写进 gap_report）、`cannot_determine`（没有任何可用文本）、`refused`（输入不满足前提，例如加密）。交付给平台时另按 `case.json` 的 `status_enum` 映射（本项目把 `cannot_determine`/`refused` 映射为 `unable`）。

## 流程

1. 探针：`python scripts/run.py --probe` 打印可用后端、poppler 工具、OCR 引擎与版本；先知道能做什么。
2. 逐页取字符：优先 PyMuPDF 的 span（带字体、字号、flags），失败回退 pdfplumber，再回退 `pdftotext -bbox-layout`（此时没有字体信息，字号按行高估计并在 uncertainty 标注）。
3. 版面：按基线聚行、按 x 间距切片段；页眉页脚用“跨页重复（数字归一）”判据剔除，≤2 页时只接受页码行或整页重复的页边行。双栏先找栏缝（左右各 ≥3 行、两侧各至少 2 条 ≥3 词的正文行、跨越缝的行 ≤12%、两栏各占页宽 ≥22%），找到就按“通栏行分带 + 带内先左后右”排；找不到栏缝再退回 XY-cut（要求“完整二分”且两侧各有正文行才切）；跨栏时强制断段（`column-change`），切不动就保持原顺序并记录理由。输出阅读顺序而不是简单按 y 排序。
4. 语义：段落合并记录断段理由（字号变化/垂直间距/缩进/句末+间距）、连字符还原；不单独按“短行”断段，避免段内换行误拆。标题取首页最大字号合并相邻行，作者行去上标、邮箱、机构词后按人名规则校验；章节标题按“已知标题名/编号/编号+短行/字号+加粗短行”判定，层级 = 1 + 编号里的点数量。OCR 页只按“编号+已知标题词”恢复可验证的 level-1 章节，不按 OCR 字号猜层级；子章节未恢复时写 `section_hierarchy_not_reconstructed`。
5. 表格：先用矢量线做网格（并查集算 rowspan/colspan，开边即合并），再用“列锚点法”处理无线框表（单元格左边界聚类，允许跳过少量不匹配行以应对表格与参考文献混排）；跨页续表按“同表号 / 续表题注 / 上页到底部下页从顶部且列位置一致”合并，续页重复表头丢弃并记录 `header_repeat_dropped`。表题保留为独立 `caption` 块并互链 `table_id`/`caption_block`，表格块只写 `[TABLE n]`，不重复拼表题。单元格文字只接受“单元格尺寸”的 span，跨列长行不塞进表里；没有检出的单元格保留结构位置但 `bbox=null`、`text=""`。
6. 公式与参考文献：独立公式行输出 LaTeX（希腊字母/上下标/常见符号映射），同时保留 raw_text、置信度与丢字符数；参考文献按编号切分，无编号续行并入上一条。
7. 扫描页：无文字层且有图 → 渲染 300dpi 后 OCR，OCR 行转成与文字层同构的 span，后续共用同一套版面逻辑；OCR 文本单独写入 `ocr_text.md`。OCR 不改变“这一页原本没有文字层”的事实，checks 里如实记录。OCR 成功后用 `scripts/ocr_check.py` 抽 10 个数字/专名，输出 `ocr_confidence`、bbox、像素裁片与裁片 OCR 的 `verdict/agreement`；`status=sampled` 只表示“已抽样”，不等于逐字核对。口径见 `references/ocr-check.md`。
8. 校验与契约：覆盖率按字符账本（块文本 + 表格单元格文本）对账；跨引擎一致性用 pdftotext 做第二引擎（OCR 页记 `ocr-only`，不给假分数）；编码检查 CID/U+FFFD/私用区/控制符；表格检查填充率、空单元格、合并跨度与占格重叠/缺格；契约字段按别名表逐字对齐，映射不上的进 `contract_unmapped`，每个字段记 `field_status`（filled/missing/derived）。
9. 自检：`python scripts/check.py --result <result.json>` 与 `python scripts/selfcheck.py --result examples/example_result.json` 必须通过；`--strict` 把警告也算失败。`selfcheck.py` 默认允许 `examples/` 下的结果带 `EXAMPLE=true`，也允许直接检查正式产出（`result.json` 不在 `examples/` 时不再要求该标记）；确实要检查一份放在任意路径的示例加 `--production`。

## 表格重建示例

`examples/demo.pdf` 的表 1 是 4 行×3 逻辑列，表头首格横跨前两列：内部竖线只存在于数据行。`pk_table.ruled_grids` 先收集与表格区域有足够重叠的竖线作为候选列边界，`grid_cells` 再逐行用 `_has_v` 判断该行是否真的有线：

- 表头行缺 x1 竖线 → 前两格并查集合并，输出 `row=0,col=0,colspan=2`；
- 数据行有 x1 竖线 → 保持 `alpha/12.3/low` 三列；
- `html` 写 `colspan="2"`；`markdown` 首行前明确标注“合并单元格 row=0/col=0/colspan=2，Markdown 不表达 colspan，完整网格见 html”，再用三列占位行；`csv` 保留表头行与数据行（第一行是表头）。
- 表题只保留 `type=caption` 块一处，`caption.table_id` 与 `table.caption_block` 互链；表格块文本只有 `[TABLE 1]`，不再重复表题。

复核命令：

```bash
python scripts/run.py --input examples/demo_case --out ./out_demo
python scripts/query.py --result ./out_demo/result.json --table 1
python scripts/check.py --result ./out_demo/result.json --case examples/demo_case/case.json --strict
```

预期：`tables[0].n_rows=4`、`n_cols=3`、`cells[0].colspan=2`、`data_rows=3`；`main_result.tables[0].cells` 同样应给出首格 `colspan=2` 与 `cell_count=11`。若解析器把表头读成 2 列，或把 `alpha 12.3` 合成一格，说明候选竖线被错误地要求“贯穿全表”，应回到 `references/table-reconstruction.md` 检查。

## 命令

```bash
python scripts/run.py --probe
python scripts/run.py --input /input --out /app/output
python scripts/pdf_parse.py --input /input --out /app/output   # 同一入口的兼容脚本名
python scripts/run.py --pdf paper.pdf --out ./out --pages 1-6
python scripts/run.py --pdf scan.pdf --out ./out --no-ocr
python scripts/run.py --input /input --out ./out --backend pdftotext

python scripts/check.py --result ./out/result.json --case /input/case.json
python scripts/selfcheck.py --result examples/example_result.json
python scripts/ocr_check.py --result examples/example_result.json --pdf examples/demo_case/demo.pdf --out examples/ocr_check
python scripts/selftest.py   # 断言 demo 合并表头与单栏对照

python scripts/query.py --result ./out/result.json --sections
python scripts/query.py --result ./out/result.json --section "Methods"
python scripts/query.py --result ./out/result.json --table 1
python scripts/query.py --result ./out/result.json --formula 2
python scripts/query.py --result ./out/result.json --search "PLQY" --limit 5

python scripts/make_demo_pdf.py --out examples/demo.pdf   # 生成双栏示例
python scripts/make_demo_pdf.py --single-out examples/single_column.pdf  # 生成单栏对照
python scripts/run.py --pdf examples/single_column.pdf --out ./out_single
```

## 边界与降级

- bbox 只来自引擎或 OCR 的坐标，绝不估算；合并单元格只改 rowspan/colspan，不改坐标。空单元格宁可 `bbox=null` 也不编坐标。
- 双栏切不开、阅读顺序存疑时保留原顺序并在 `uncertainty.reading_order` 说明，不用启发式硬切。
- 扫描页不得猜字：OCR 不可用 → `partial`/`unable` + `no_text_layer` 缺口；OCR 可用但某格没检出 → 该格留空，`table_cells_empty` 进 gap_report，禁止按行号推断补写。
- 表格与正文/参考文献物理重叠时，只把“单元格尺寸”的 span 归入单元格，长行回到正文；表号缺失时按出现顺序自动编号并标 `table_no_source=auto-sequence`。
- 页眉页脚只在有跨页重复证据时剔除；单页文档不动页边行。
- 不复制他人 Skill 的实现；本包全部代码为本次自写。
- 离线可跑；脚本以提交目录为基准路径（评测时挂到固定目录），不写死绝对路径。

