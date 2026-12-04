# reference-citation-audit

面向“参考文献与引用管理”赛题的确定性 Skill：读入稿件与文献表，检查正文—文献表双向对齐、编号、重复著录、字段完整性和格式，并输出可编辑的修复版与契约结果。

## 快速开始

```bash
python scripts/run.py --input examples/example_case --out /tmp/out --example
python scripts/selfcheck.py --result /tmp/out/result.json
```

平台运行：

```bash
python scripts/run.py --input /input --out /app/output
```

## 能力范围

- 引用体例：顺序编码制（`[1]`、`[1,2]`、`[1-3]`、`【1】`、`［1］`）、著者-出版年（`(Smith, 2020)`、`Smith et al. (2021)`、`Smith, Lee, & Wang (2020)`、`（张三，2020）`、`n.d.`）、脚注（`[^1]`）、LaTeX `\cite{key}`。
- 文献表：GB/T 7714 纯文本、APA 纯文本、BibTeX、RIS、EndNote、CSL-JSON、CSV；支持 `- [1]`、`- Smith, J. (2020)...` 等 Markdown 列表，以及无编号但逐行带 `[J]/[M]` 的 GB/T 列表；无类型标识的 TeX/纯文本条目会按题名、刊名、年份、卷期页码推断。
- 正文：Markdown、TXT、DOCX、带文字层 PDF、TeX、HTML；正文与文献表可同文件。
- 输出：`result.json`、`manuscript_fixed.md`、`references_fixed.txt`、`report.md`、`renumber_map.json`；格式类问题在 `result.json` 中附 `fixed_entry`（仅重排已有字段，不补造）。
- 契约型写作交付：仅当 `output_contract.required_files` 显式点名专用产物时，才进入五类写作管线并直接生成 `citation_placement.csv`、`id_map.csv`、`refs_dedup.bib`、`merge_log.csv`、`references_gbt.md`、`field_report.csv`、`audit.csv`、`claim_support.csv` 及对应正文文件；仅凭 `task.md` 出现“去重/GB-T”等词不会切换管线。
- 契约适配：`output_contract` 可为对象或字段/文件列表；`required_files` 支持字符串、列表、字典，自动生成 `manuscript.md`、`references.txt`、`audit.md` 等同名副本。声明文件若未真实生成，状态强制降为 `partial`，并在 `required_files.missing` 与 `uncertainty` 中列明。
- 去重日志：`merge_log.csv` 记录强合并与 `unique` 阶段丢弃的重复项；`summary` 的合并次数与日志行数保持一致。
- 著者-出版年文献表：先按正文/案例检测体例，再按实际体例解析全部条目；APA 列表不会再只审计首条。

## 检查项

1. 正文引用编号是否都能在文献表找到（悬空引用）。
2. 文献表条目是否都被正文引用（未被引用条目）。
3. 文献表编号是否重号、缺号、首次出现顺序是否与编号一致。
4. 同一文献是否重复著录（DOI 精确相同；题名归一化相同 + 首作者相同）。
5. 五类条目（期刊/专著/学位论文/会议/网页）七要素是否缺失；GB/T 7714 类型标识、作者截断、DOI、页码、访问日期。
6. 正文提到的作者/年份与所引条目是否一致。
7. 目标格式重排：GB/T 7714—2015 或 APA 7。
8. 引用体例转换：顺序编码 ↔ 著者-出版年；脚注 → 顺序编码；LaTeX key → 顺序编码。

## 设计原则

- **不编造**：缺失字段保留原样或标 `not_reported`；不生成不存在的 DOI、页码、作者。
- **保守改写**：存在缺号、同号、悬空引用时不自动整体重排；只给建议映射。
- **可解释**：每条问题带 `problem`、`fix`、`basis`、`confidence`、`refs` 和原文引句。
- **确定性**：纯本地 Python 标准库；不调用模型、不访问网络，64 次模型预算下无额外消耗。
- **可降级**：扫描 PDF 无文字层、空目录、缺文献表时返回 `cannot_determine` 并写明下一步；PDF 有文字层但无外部库时用内置简单文字流回退。

## 与基础 Agent 的差异

基础 Agent 直接读稿时，容易只做“看起来像引用”的文本检查，常见失败是：把文献表编号当正文引用、只改正文不改文献表、把同名作者的不同文献合并、字段缺失时补造 DOI/页码。本 Skill 把这些动作拆成可复现的确定性步骤：

- 正文与文献表分别解析，双向核对悬空引用、未被引用条目、编号缺口/重号/顺序。
- 去重只在 DOI 精确相同或“归一化题名 + 首作者”完全相同时自动合并；预印本/正式版、中英文题名只报候选并说明依据。
- 编号改写先生成映射，存在缺号、同号、悬空引用时默认不整体重排，避免改坏引用语义。
- 字段缺失标 `missing/unparsed`，不补造；每条问题带原文引句和判定依据。
- 平台预算内不调用模型、不访问外网，适合重复运行和逐条复核。

这些差异是可核验的工程行为，不是效果 benchmark；真实案例上的表现由平台固定案例和评审记录。

## 目录结构

```
.
├── SKILL.md
├── README.md
├── NOTES.md
├── GITHUB_URL.txt
├── environment/
│   └── resources.yaml
├── scripts/
│   ├── common.py
│   ├── ingest.py
│   ├── refparse.py
│   ├── citecheck.py
│   ├── formatcheck.py
│   ├── dedupe.py
│   ├── rewrite.py
│   ├── special.py
│   ├── run.py
│   └── selfcheck.py
├── examples/
│   ├── example_case/
│   │   ├── case.json
│   │   ├── manuscript.md
│   │   └── references.txt
│   ├── example_result.json
│   ├── manuscript_fixed.md
│   ├── references_fixed.txt
│   ├── renumber_map.json
│   └── report.md
└── references/
    ├── contract.md
    ├── gbt7714.md
    ├── apa7.md
    └── checks.md
```

## 示例

`examples/example_case` 是合成数据，明确标注 `EXAMPLE`，不对应真实文献。它覆盖：同号、缺号、悬空引用、未引用条目、重复 DOI、学位论文缺授予单位、网页缺访问日期、首次出现顺序错乱。示例结果只验证工具行为，不证明真实文献处理能力。

## 限制

- 扫描 PDF 无文字层时无法抽取，返回 `cannot_determine`。
- 纯文本英文作者列表存在“Family, Given”与“多作者”歧义；有 `&`/`and`/分号时优先按分隔符解析。
- 中文文献表按字符排序，不自动转拼音；APA 中文条目保留中文字符。
- 不联网核对全文：来源审计只依据 DOI 前缀、期刊名白名单、内置经典文献表和虚构词做离线结构判断；“verified”表示未发现明显虚构信号，不等同于联网确认文献存在或全文支持该论断。
- 不处理加密文档、损坏压缩包、超长表格。

## 自检

```bash
python scripts/selfcheck.py --result examples/example_result.json
```

期望：`ok=True`，退出码 0。示例结果允许 `EXAMPLE=true`；正式结果不得带该字段。
