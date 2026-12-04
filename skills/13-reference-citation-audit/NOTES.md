# 开发与运行说明

## 环境

- Python 3.10+，只用标准库。
- 可选：`pdftotext`（poppler）、`PyMuPDF`、`pdfplumber`，按此顺序尝试；都没有时 PDF 会降级。
- 平台运行时：Skill 挂载在 `/skills/weekly-skill`，输入 `/input/case.json` + `/input/task.md`，工作目录 `/app/work`，输出 `/app/output`。

## 入口

```bash
python scripts/run.py --input /input --out /app/output
```

脚本自行创建输出目录；不依赖当前工作目录。默认 `--style auto --target auto`。

## 输入发现顺序

1. 读 `case.json` 的 `input_files`，按 `role` 识别 `manuscript` / `bibliography`。
2. 若未声明或声明文件不存在，扫描输入目录（递归一层），按扩展名与内容打分。
3. 正文与文献表同文件时，用“参考文献 / References / Bibliography”标题切分；切不出时整篇作为正文，文献表为空并写入 `uncertainty`。

## 关键启发式

- **文献表格式嗅探**：先看扩展名，再看内容特征（`@article{`、`TY  - `、`%0 `、JSON、CSV 表头、`[1]` 编号）。`.txt` 不会被误判为 JSON/CSV。
- **字段来源**：每个字段记录 `given / parsed / missing / unparsed`。`unparsed` 表示“有内容但本版解析不出”，不会误报成缺失。
- **作者**：
  - BibTeX/RIS/EndNote 的 `Family, Given` 保持为一组；`and`/`;` 分隔。
  - 纯文本英文 `Smith, J.` 按“姓, 缩写”处理；`Smith, John, Lee, Kate` 按交替的姓/名配对。
  - 中文按 `，、;` 分隔；`等/等人` 只在匹配时剥离，不写回原文。
- **年份**：优先条目内的出版年；网页优先 `(2023)` / `2023`，访问日期单独存 `accessed`。
- **引句**：`exact_quote` 取原文连续片段，优先完整句；证据必须能在原文或条目原文中逐字找到。
- **编号**：显式编号优先；隐式编号按出现顺序补。存在缺号、同号、悬空引用时 `renumber_ok=False`，不自动重排。
- **去重**：DOI 归一化后完全相同，或题名归一化完全相同 + 首作者相同，才自动合并；其余只报候选。合并后把被删编号映射到保留编号，并同步改写正文数字引用。
- **范围引用**：`[1-3]`、`[1–3]`、`[1~3]` 展开为 1,2,3；倒序/非法范围记 `malformed_citation`。
- **LaTeX**：`\cite{a,b}` 先保留为标记，抽取后按 `.bib` 的 key 映射为编号；有缺失 key 时保留原命令并报 `dangling_key`。
- **脚注**：`[^1]` 按数字引用处理；目标 GB/T 7714 时改写为 `[1]`。

## 状态判定

- `success`：正文与文献表可读，检查完成，产物写出。查出 critical 仍是 `success`，因为“发现错误”是任务结果。
- `partial`：有检查被跳过（如正文无引用标记）、低置信度解析、或自动改写有不确定性。
- `cannot_determine`：读不到正文或文献表；仍尽量写出空文献表和报告。
- `refused`：`task.md` 明确要求伪造/编造文献、页码、DOI。

## 已知限制

1. 扫描 PDF 无文字层：`pdf_text` 返回空，状态降级；不 OCR、不猜。
2. 纯文本英文作者列表的“姓, 名”与“多作者”存在歧义；有 `&`、`and`、`;` 时优先分隔符。
3. 中文 APA 排序按 Unicode，不转拼音；不自动翻译中文作者名。
4. 不验证文献真实性；无网络，DOI 只做格式与重复性检查。
5. 表格型 DOCX 的单元格用制表符连接，复杂合并单元格可能需人工复核。
6. 加密 PDF/DOCX、损坏文件、超长单行可能降级。
7. CSV 按表头与分隔符解析；作者名内部含逗号时应按 CSV 规则加引号，未加引号的畸形行可能整体错列。
8. 无编号、无类型标识的纯文本 GB/T 列表，若每行没有足够强的作者/年份起始特征，仍可能合并为一条；优先使用编号、空行或 `[J]/[M]` 等标识。

## 回归样例

本地已跑通：

| 样例 | 输入 | 预期 |
|---|---|---|
| `examples/example_case` | MD + GB/T 纯文本 | success，13 issues，14 citations，12 refs |
| APA | MD + APA 纯文本 | success，悬空 Miller |
| APA 逐行 | MD + 每行一条 APA 文献表 | success，3 条正确切分 |
| APA 多类型 | MD + 期刊/专著/学位/会议/网页 | success，机构作者与四类条目可解析 |
| APA 年份后缀 | MD + 2020a/2020b | 可区分并转换为 [1]/[2] |
| BibTeX | MD + `.bib` | success，悬空 [4] |
| RIS | MD + `.ris` | success |
| CSL-JSON | MD + `.json` | success，0 issues |
| DOCX | 单文件正文+文献表 | success |
| TeX | `.tex` + `.bib` | success，缺失 key |
| 中文著者-出版年 | MD + 中文纯文本 | success，悬空赵六 |
| 脚注 | MD + `[^1]` | success，悬空 [3] |
| CSV | MD + `.csv` | success |
| 无文献表 | 仅正文 | cannot_determine，最小产物 |
| 空目录 | 无 | cannot_determine |

## 自检

```bash
python scripts/selfcheck.py --result examples/example_result.json
python scripts/selfcheck.py --result examples/example_result.json --json
```

自检覆盖：必填字段、四态、issue 位置、严重度、计数、证据逐字、绝对路径、产物存在、`EXAMPLE` 标记。退出码非 0 时按输出逐条修。

## 变更记录

- 修复 `.txt` 文献表被 JSON/CSV 嗅探误判。
- 修复期刊卷期非贪婪截断（37→3）、页码尾部 DOI、学位论文“年份当授予单位”。
- 修复中文裸名被当作者（仅“等/等人”或拉丁名，且前置边界）。
- 修复中文相邻引用 `时间[3]` 被 `\w` 前瞻拦截。
- 修复 APA 作者列表、全书出版社、网页访问日期。
- 修复 BibTeX/RIS 作者被逗号拆散、`--` 页码。
- 修复 LaTeX `\cite` 被当命令删除。
- 修复作者年→数字编号按段落倒序分配的问题（改为阅读顺序预分配）。
- 修复去重后文献表与正文编号脱节（合并映射同步改写）。
- 修复 APA 无空行列表整段当一条；改为按“作者起始 + 年份”逐行分组。
- 修复 APA 机构作者被反转（`National Center` → `Center, N.`）及对应的悬空引用误报。
- 修复 APA 会议条目 `In In`、重复 URL、学位论文授予单位丢失、章节编辑者解析。
- 支持 APA 年份后缀 `2020a/2020b` 的精确匹配与编号转换。
- 支持 Unicode 上标数字引用（`¹²`）的识别与改写，并排除 `10²` 这类指数。
- 自检重解析改为读取 case 的体例提示，避免把 APA 列表按数字制解析导致计数误报。
- 按 `output_contract.required_files` 生成同名可编辑文件别名（如 `manuscript.md`、`references.txt`）。
- 支持 Markdown 项目符号文献表（`- [1]`、`- Smith, J. (2020)...`）及无编号逐行 GB/T 文献表。
- 支持 LaTeX `thebibliography` 环境：保留 `\bibitem` 键，解析 `\cite` / `\citep` 并解析 `.bib` 外部库；HTML 输入纳入正文候选评分。
- 修复 EndNote 无空行多记录只解析第一条的问题；`%0` 作为记录边界。
- 修复 APA 尾部 `DOI: 10.xxxx/...` 未剥离导致卷期/页码错位、输出重复 `DOI:. DOI:` 的问题。
- 增强 APA 专著识别：无卷期页码的“题名. 出版社.”不再误判为期刊；支持机构作者缩写（WHO / World Health Organization）匹配。
- 支持 case.json 内嵌 `references` 字符串/字符串列表、CSV 表头 `container`、JSON 单条 CSL 记录；修正内嵌 `[1]...` 被误判为 JSON 的问题。
- `output_contract` 支持嵌套 `result_json.required_fields/required_files`、文件对象写法；未知字段写入 `field_status`。
- UTF-16 BOM、`[DB/OL]`、`n.d.`、多作者叙述引用、`fixed_entry`、报告状态与最终状态一致。
- 按目标体例重排的 `fixed_entry` 只重排已有字段，不补造缺失字段；缺字段仍报 `missing_field`。
