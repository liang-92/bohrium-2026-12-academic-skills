# 开发与运行说明

## 环境

- Python 3.10+，只用标准库。
- 可选：`pdftotext`（poppler）、`PyMuPDF`、`pdfplumber`，按此顺序尝试；都没有时用标准库简单文字流回退，扫描件再降级。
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
4. 不联网核对全文；来源审计只依据 DOI 前缀、期刊名白名单、内置经典文献表和虚构词做离线结构判断，`verified` 只表示未发现明显虚构信号。
5. 表格型 DOCX 的单元格用制表符连接，复杂合并单元格可能需人工复核。
6. 加密 PDF/DOCX、损坏文件、超长单行可能降级。
7. CSV 按表头与分隔符解析；作者名内部含逗号时应按 CSV 规则加引号，未加引号的畸形行可能整体错列。
8. 无编号、无类型标识的纯文本 GB/T 列表，若每行没有足够强的作者/年份起始特征，仍可能合并为一条；优先使用编号、空行或 `[J]/[M]` 等标识。

## 回归样例

本地已跑通：

| 样例 | 输入 | 预期 |
|---|---|---|
| `examples/example_case` | MD + GB/T 纯文本 | success，11 issues，14 citations，12 refs |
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
- 修复无 `[J]/[M]` 类型标识的 TeX/纯文本条目只把整段当题名的问题：现按“题名. 刊名/出版社, 年份”切出容器、卷期与页码；学位论文的“PhD thesis/博士学位论文, 学校”拆为 degree/institution。
- 修复同一括号内多个著者-年引用（`(Smith, 2020; Lee, 2021)`）转数字编号时只保留最后一个的问题；现分别识别并合并为 `[1-2]`，`[1][2]` 也合并。
- 修复英文紧邻引用 `study[1]`、`(数据)[1]` 因前置字母/括号被拦截的问题；支持 `【1】`、`［1］` 与 `[1][2]`。
- PDF 在无 `pdftotext`/PyMuPDF/pdfplumber 时增加标准库简单文字流回退；扫描件仍降级，不 OCR、不猜。
- APA 学位论文改为 `Title (Doctoral dissertation, University).`，不再输出非 APA 的方括号形式；`apa7.md` 同步。
- 著者-年制转数字编号后，去掉外层中文/英文括号（`（[1]）`→`[1]`），避免正文出现双括号。
- `output_contract` 列表自动区分字段与文件名；`required_files` 支持字符串、对象、字典三种形态。
- 强制 `required_files` 的 `name/filename/path` 统一读取，并支持 `corrected_manuscript.md` 等含 manuscript/reference 的别名。
- `report`/`audit` 字段改映射到 `report_text`，报告正文可直接作为契约字段；未知字段仍在 `field_status` 标注。
- 体例识别不再盲信 `citation_style`：先看正文实际标记，提示只在无标记或票数相同时兜底。
- `_split_authors` 修复 `Smith and Lee` 被误并成一名作者；保留 `Smith, John` 的姓-名合并。
- `load_json` 统一走编码探测（UTF-8/UTF-16/GB18030），避免 BOM/UTF-16 case.json 解析失败。
- 自检的绝对路径正则修正为能识别 Windows 用户目录与 macOS 用户目录；相对路径越界时只显示 basename。
- `_refuse_requested` 收窄：只有明确要求生成/补写伪造文献才拒绝；“检查是否伪造”“不得编造”等审计语境不拒答。
- GB/T 会议论文、图书章节在已有 DOI 时保留 `DOI:`；APA 会议/章节同样保留 DOI。
- APA 报告补 `Publisher/Institution` 输出；APA 学位论文句点与括号位置修正。
- `case.json` 的 `references` 为文件路径列表时按文件读取，不再把文件名当文献正文。
- `input_files` 支持字典值及 `filename` 字段；扫描输入目录时跳过 `case.json`/`task.md`。
- 无 `task.md` 时可用 `case.json` 的 `task`/`instruction`/`prompt` 作为任务文本，继续提取契约与体例。
- GB/T 图书、学位论文、会议、网页、报告的缺字段输出改为条件拼接，避免前导逗号、双句点或空 `//`。
- APA 期刊无 DOI 但有 URL 时保留 URL；GB/T 网页的年份、访问日期与链接之间标点修正。
- `examples/` 最后按最新代码重新生成，示例结果为 success、11 issues、14 citations、12 refs；会议论文不再强制 DOI，避免干净对照的 1 条误报，同时保留事件/数字级 claim 检查。
- `task.md` 未给 `output_contract` 时，从“输出/生成/写入/导出”语句中提取 `.md/.txt/.json/.bib` 等文件名，生成契约别名副本。
- 契约文本里 `result.json`、`manuscript.md`、`references.txt` 同时出现时，缺失文件检查会排除 `result.json`，不误报。
- 修复稿件内参考文献段与独立文献库同时存在时未从正文剥掉内嵌段的问题；以独立库为准并写入 uncertainty。
- `output_contract` 的 `required_fields/required_files` 支持字符串拆分；`required_files` 支持 `path/name/filename`；常见报告/正文/文献/映射字段有别名映射。
- 新增 `pa_tex_opt`、`pa_plain_book`、`pa_plain_thesis`、`pa_ay_gb_multi`、`pa_adjacent2`、`pa_dual` 等回归。
- 新增 `scripts/special.py`：按 `output_contract.required_files` 识别引用插入、编号重排、BibTeX 去重、GB/T 转换、来源核验五类平台形写作任务，直接生成契约点名的 CSV/BibTeX/正文文件。
- 引用插入支持句级 claim 匹配、合并同句多引用、排除 Kohn–Sham 干扰项，并输出 `citation_placement.csv`。
- 编号重排支持 edit_note 的插入/删除解析，先生成旧→新映射再改正文，输出 `id_map.csv`、`manuscript_renumbered.md`、`references_renumbered.md`。
- BibTeX 去重增加中英双版合并、arXiv/bioRxiv 预印本提示，输出 `refs_dedup.bib` 与 `merge_log.csv`；合并时保留中文题名和预印本来源到 `note`。
- GB/T 转换输出 `references_gbt.md` 和 `field_report.csv`；逐条标注 volume/number/pages/doi 缺项，不补造；会议论文保留 `[C]`。
- 来源核验输出 `audit.csv`、`claim_support.csv`；区分 fabricated / mismatch / verified / unverified，claim 与条目分开判断，无法证伪不写 verified。
- 修复 `dedupe.py` 年份后缀 `2020a/2020b` 触发 `int()` 崩溃；年份比较改为提取四位年份。
- 修复 BibTeX 字段值内含 `\"o` 转义引号导致作者字段吞掉 journal/volume 的解析 bug。
- 修复纯文本作者串尾部 `et al.` 被当成题名前缀、作者缩写被截断的问题；GB/T 作者缩写在 `et al./others` 时保留“前 3 人 + et al.”。
- `citecheck.py` 首现编号跳号检查改为比较相邻首现号（4→6 会报），并要求首现序列递增；叙述引用排除 DOI/URL/GB/T 等缩写。
- 通用审计接入 claim 级检查：随机对照试验引综述/ meta-analysis、横断面引机制研究、百分比与条目数字不一致会报 `claim_design_mismatch`/`claim_number_mismatch`；会议论文不再强制 DOI，消除干净对照的 1 条误报。
- 新增 `environment/resources.yaml`，补齐平台运行资源声明。
- 本地 W04-C01..C05 回归：五案例均生成契约文件，`required_files.missing` 为空，`selfcheck` 全部 `ok=True errors=0 warnings=0`；通用示例为 success、11 issues、14 citations、12 refs。
- `special.detect_job` 删除任务文本关键词回退：只认 `output_contract.required_files` 的显式专用产物，任务描述里出现“去重/GB-T”不再误切管线。
- `run._contract_adapter` 对 `required_files` 做真实文件校验；声明文件缺失时把 `success` 强制降为 `partial`，写入 `required_files.missing` 与 `uncertainty`。
- `run_dedupe_bib` 的 `unique` 阶段补写 `merge_log`，并把 group primary 加入 `seen`，避免 6→4 时日志只有表头或重复计合并。
- `special._entries` 按 `citecheck.detect_style` 自动识别 APA/数字制，并在 `bib_records` 少于可解析条目时优先使用文献表全文；T6c 的 APA 列表从只审 1 条恢复到 3 条。
- `run_source_audit` 为无 key 条目分配 `ref1/ref2...`，补 DOI 前缀与期刊名白名单、主题词 claim 匹配和 supported/weak/unsupported 三档判断；T3d 的 ref1/ref3 可判 verified，C01/C03 可判 supported。
- 通用审计与专用 claim 检查支持著者-出版年引用：按首作者姓+年份定位条目，先截取引用所在句，再判断随机对照/综述、横断面/机制等设计错配；T6 的 3 条设计/数字错配现可报出。
- `citecheck.check_author_year` 对“正文 Browne、文献表 Brown”这类只差拼写的引用报一条 `author_mismatch`，不再同时报 dangling + uncited 两条重复问题。
- `dedupe.find_duplicates` 增加 ChemRxiv/medRxiv 预印本、中英双版候选与 `version_primaries`；同一对条目和同一条目的版本候选只报一次，避免 T4/T4b/T4c 候选膨胀。
- 通用审计新增“同题名/年卷期页但缺 DOI 的数据库重复导出”合并（`same_biblio_missing_doi`）；专用 BibTeX 去重仍保留原有 6→4 合并口径，不提前拆组。
- `refparse.infer_type` 与纯文本条目解析优先识别 ChemRxiv/medRxiv/bioRxiv/arXiv/SSRN 等预印本来源，即使导出标记写成 `[J]`，也按预印本检查 URL 与版本关系。
- `run` 的通用审计也能报出“同题名/年卷期页但缺 DOI”的重复导出；专用 BibTeX 去重仍按 6→4、2 条日志处理，并在 issues 中保留重复导出提示。
- 数字制合并重复条目后同步压缩编号：正文引用与 `references_fixed.txt` 从缺口编号恢复连续，不再出现正文 [5] 指向已合并条目、文献表 [1,2,3,4,6] 跳号。
- `formatcheck._gb_author` 去除作者外层花括号，`{NIST}` 输出为 `NIST`，T5 不再残留 BibTeX 花括号。
- 重新生成 `examples/` 产物并同步 README/SKILL/NOTES；示例仍为 success、11 issues、14 citations、12 refs，自检 `ok=True`。
- 第3轮回归：T0 0 issues；T3 4；T4/T4b 各 6（含 4 类核心问题与 2 条字段提示）；T4c 5（6→4、2 条合并日志）；T5 0；T6/T6c 各 3；全部自检 `ok=True`、`required_files.missing` 为空。
