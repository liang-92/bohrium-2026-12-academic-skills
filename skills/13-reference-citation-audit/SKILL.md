---
name: reference-citation-audit
description: Audit a manuscript's in-text citations against its reference list, repair alignment and entry format, and emit a contract-ready result.json plus editable manuscript and reference files. Also generates contract-shaped deliverables for citation insertion, renumbering, BibTeX dedupe, GB/T conversion and source audits. Use for numeric/顺序编码制, author-year/著者-出版年, footnote, GB/T 7714, APA 7, BibTeX, RIS, EndNote, CSL-JSON, DOCX, PDF, TeX and HTML cases.
---

# 参考文献与引用管理

## 什么时候用

稿件需要核对正文引用与参考文献表是否一一对应，或需要把文献表整理成 GB/T 7714—2015 / APA 7，或需要定位悬空引用、未被引用条目、重复著录、编号缺口、字段缺失时，运行本 Skill。

## 运行

优先直接运行确定性脚本，不要用模型手写结果；脚本不调用模型、不访问网络。平台默认输入、输出目录：

```bash
python scripts/run.py --input /input --out /app/output
```

本机示例：

```bash
python scripts/run.py --input examples/example_case --out examples --example
```

可选参数：

- `--style auto|numeric|author_year|footnote`：引用体例；默认 `auto`，优先读 `case.json` 的 `citation_style`，再从正文标记判断。
- `--target auto|gb7714|apa7|apa|plain`：目标文献表格式；默认 `auto`，顺序编码制用 GB/T 7714，著者-出版年制用 APA 7。
- `--renumber auto|always|never`：是否按正文首次出现顺序重排编号；默认只在无缺号、无同号、无悬空引用时自动执行。
- `--no-rewrite`：只写 `result.json`，不写可编辑产物。
- `--example`：在结果中写入 `EXAMPLE=true`，只用于示例。

## 输入

优先读取 `/input/case.json`，同时读取 `/input/task.md`。支持：

- `input_files` 声明：`{"path": "...", "role": "manuscript"}`、`{"path": "...", "role": "bibliography"}`。
- `case.json` 的 `manuscript`/`references` 支持内嵌文本、单文件路径、路径列表；`references` 为路径列表时逐个读取。
- 无 `task.md` 时可用 `case.json` 的 `task`/`instruction`/`prompt` 提取契约与体例。
- 未声明时扫描输入目录，按内容判断正文与文献表。
- 正文与文献表可以在同一个 `.md`/`.docx`/`.pdf`/`.tex` 中，用“参考文献 / References”标题分隔。
- 文献表格式：纯文本（GB/T 7714、APA）、BibTeX、RIS、EndNote、CSL-JSON、CSV。
- 正文格式：Markdown、TXT、DOCX、带文字层的 PDF、TeX、HTML。

## 输出

写入 `--out` 目录：

- `result.json`：契约结果，含 `status`、`case_id`、`summary`、`issues`、`evidence`、`uncertainty`、`change_log`；并按 `output_contract.required_fields` 补映射。格式/字段类 issue 可带 `fixed_entry`（只按已有字段重排，不补造缺失字段）。
- `manuscript_fixed.md`：可编辑正文；引用体例转换、编号改写、未解析引用以 HTML 注释保留。
- `references_fixed.txt`：按目标格式重排的文献表；字段缺失时保留原文，不编造。
- `report.md`：人可读的问题清单、条目概览与修复建议。
- `renumber_map.json`：编号建议/实际映射（存在编号问题时）。

当 `case.json.output_contract.required_files` 声明了写作类交付物时，脚本会先走专用管线，直接生成契约点名的文件。专用管线只按 `required_files` 的显式文件名选择，不按 `task.md` 关键词猜测；契约声明的文件若未真实生成，结果强制降为 `partial`，不允许以 `success` 交付半成品。

- 引用插入：`manuscript_cited.md`、`citation_placement.csv`（claim、句、插入编号、理由、排除的干扰项）。
- 编号重排：`manuscript_renumbered.md`、`references_renumbered.md`、`id_map.csv`。
- BibTeX 去重：`refs_dedup.bib`、`merge_log.csv`（保留条目、被合并条目、理由、字段处置；`unique` 阶段丢弃的重复也记入日志）。
- GB/T 转换：`references_gbt.md`、`field_report.csv`（`key,volume,number,pages,doi,status`）。
- 来源核验：`audit.csv`（`key,verdict,basis,detail`）、`claim_support.csv`（`claim,key,judgement,reason`）；离线只做结构/白名单判断，`verified` 不等于联网确认全文。

`status` 四态：

- `success`：已完成检查与可编辑产物；问题清单可以包含 critical，表示“查出问题”，不是“运行失败”。
- `partial`：有检查被跳过、材料不全或自动改写有不确定性；`uncertainty` 必须非空。
- `cannot_determine`：读不到正文或文献表，无法开始核对。
- `refused`：任务要求伪造、编造文献/页码/DOI，拒绝执行。

## 硬规则

1. 不编造文献、作者、年份、卷期、页码、DOI、访问日期；查不到就写 `not_reported` 或留在 `uncertainty`。
2. 每条 `issues` 必须有 `location.paragraph` 或 `location.ref_no` 之一，并尽量带原文 `quote`。
3. 证据引句必须能在原文逐字找到；PDF 优先用本机 `pdftotext`/PyMuPDF/pdfplumber，缺依赖时用内置的简单文字流提取；扫描件没有文字层时降级为 `cannot_determine`，不猜。
4. 自动合并只用于 DOI 完全相同，或题名归一化完全相同且首作者相同的条目；近似题名、预印本/正式版只报候选。
5. 存在缺号、同号、悬空引用时，不自动整体重排；只输出建议映射，避免改变引用语义。
6. 所有输出路径使用相对路径；不写本机绝对路径。
7. 不访问外网；不调用模型；整个流程确定性执行，便于复现。

## 自检

```bash
python scripts/selfcheck.py --result examples/example_result.json
```

自检检查：四态、issue 字段、计数、证据逐字回原文、本机绝对路径、产物存在性、`EXAMPLE` 标记。退出码 0 表示通过。

## 目录

- `scripts/common.py`：编码、归一化、DOI/URL/年份、作者姓氏、引句。
- `scripts/ingest.py`：输入发现、DOCX/PDF/TeX/HTML 抽取、正文/文献表切分；PDF 含内置简单文字流回退。
- `scripts/refparse.py`：BibTeX/RIS/EndNote/CSL-JSON/CSV/纯文本解析与字段来源标注。
- `scripts/citecheck.py`：段落切分、引用抽取、对齐、编号、作者/年份一致性。
- `scripts/formatcheck.py`：GB/T 7714 与 APA 7 字段检查与条目重排。
- `scripts/dedupe.py`：可解释去重，只自动合并强证据。
- `scripts/rewrite.py`：正文改写、文献表输出、编号映射、报告。
- `scripts/special.py`：按 `output_contract.required_files` 识别并生成引用插入、编号重排、去重、GB/T 转换、来源核验五类专用交付物。
- `scripts/run.py`：编排与契约适配。
- `scripts/selfcheck.py`：结果自检。
- `examples/example_case/`：合成示例输入。
- `references/`：规则说明。
