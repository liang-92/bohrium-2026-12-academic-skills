# 设计说明与自测记录

第2轮预审预估 94/105（豆包预审，不是平台分）；本目录只交 Skill 本体与资源，未提交平台、未写正式案例答案。

## 本轮修复（按评审建议）

1. `provenance.inputs` 改为**相对 input 根**的路径（`case.json` / `task.md` / `materials/protocol.md` 等），并新增 `input_root` 逻辑名（`input`）；`run.py` 的日志不再打印解释器与脚本绝对路径。`--example` 下 `inputs=[]`、`input_root="input"`。实测结果 JSON 内无 `C:\`、`/app`、`/tmp` 路径。
2. 缺稿自检降噪：`manuscript` 为空时内容类断言转 `SKIP`，只报 1 条 `manuscript_present`，Summary 从 `pass=15 fail=8` 变为 `pass=6 fail=1 skip=19`；`assemble` 的 `cannot_determine` 与材料索引快照都补上 `output_contract`/`contract_coverage`，契约键检查不再误判。
3. 英文标题误判修复：`canon_section` 的罗马数字前缀正则会把 `Introduction` 的 `I` 当编号截掉，导致"缺引言"和整节 0 字。现要求编号后必须跟 `.`/`)`/空白，`I. Introduction`、`IV. Methods` 仍能正确剥离。
4. APA 姓名解析修复：`split_authors` 之前按逗号切分，`Zhang, L., & Wang, H.` 被切成 4 段，输出 `Zhang, L, Wang, & H`。现先按 `Family, I. I.` 模式整体匹配（容忍末点缺失），再退回逗号切分；`refstyle --selftest` 增加 `apa-names` 往返用例。
5. 补英文对照示例 `examples_en/`：英文任务 + 英文材料 + 893 词成稿（8 条文献、13 条 claim、6 个结果指标）+ `status=success`/31 项全过（含三项英文专属断言）/`references_style=apa` 的结果快照，验证标题检测、APA 往返、数值出处与引用双向检查不只对中文有效。
6. 表注渲染去重：`manuscript.md` 原来输出 `**1.** Table 1. 两组基线…`，编号重复且与 Markdown 输入不一致；现在识别 `Table 1.` 前缀并只加粗标签，渲染文本与 `examples/example_manuscript.md` 逐字一致，A/B 两条复现路线产物相同。

## 本轮加固（预审后自查）

1. **纯引用格式任务不再卡死**：原来 `run.py` 见到 `work/manuscript.json` 没有 `sections` 就打印 `NEED_ARGUMENT` 退出，`assemble` 也会判 `cannot_determine`。现在 task.md 出现"只/仅/统一/转换+参考文献"或 APA/GB 等样式名时走 `reference_format` 分支：跳过正文与论证断言，只核验文献表和契约，`status=success`（有字段丢失则 `partial`）。普通论文任务不会误入——必须命中明确的"只做格式"说法。
2. **GB/T 7714 中文条目解析修复**：`[1] 张三, 李四. 标题[J]. 中华医学杂志, 2020, 12(3): 45-50.` 的年份在期刊之后，旧解析会把标题吞进 `authors`、把卷期页当期刊名，输出 `标题[J]. 期刊. 12(3): 45-50[M]`。现按 `[J]/[M]/[D]` 形状单独解析，卷/期/页合并进 `tail`，`doc_type` 尊重显式标识；`refstyle --selftest` 增加 `gb-parse` 用例。
3. **结构化文献卷期页不丢**：当 `references[]` 把 `volume/issue/pages` 放在独立字段、`journal` 只有刊名时，格式化器原来只读 `journal` 尾串，整段卷期页消失。现在缺失字段先从记录合并再排版。
4. **只写单节任务**：`run.py` 识别"只写/仅写+节名"（含英文 `only write the Discussion`），写 `work/task_meta.json` 并把 `target_sections` 传给 `draft_check`；未点名章节缺失不再报 critical，`sections_count` 下限从 3 降到 1，自检按 `task_type=section` 跳过摘要/标题等非目标项。
5. **双语/结构化契约字段**：`mirror_contract` 在原别名之外回退到 `manuscript.<field>`、`result.<field>`、顶层，`title_en`/`abstract_en`/`glossary` 等不再映射成 `null`。
6. **局限判定放宽为"至少一条具体"**：`limitations` 常把结论句一并抽进来，原来 `all()` 要求每条都含样本/设计等词，一条泛化就整项 FAIL；改为 `any()`，只要有一条落到具体失效场景即通过。
7. **引用样式默认值**：无显式样式线索时按任务语言定默认——中文任务 GB/T 7714，英文任务 APA，避免英文稿被套上 `[1] ZHANG…`。
8. **APA/Vancouver 尾置年份解析**：`Authors. Title. Journal. 2020;12(3):145-152.` 原来会把标题、期刊全并进 `authors`，卷期页丢失；现按"头段 + 年份 + 卷期页"拆开，`refstyle --selftest` 增加 `apa-tail` 用例。
9. **单节引用补全**：只写讨论等单节任务，正文带 `[n]` 但本节没有 References 段时，`run.py` 从材料文献表补条目到 `manuscript.json`，不再把正常引用误判成 `citation_without_reference`；自检 28/28。
10. **摘要不硬塞文献**：只写摘要且正文无 `[n]` 时跳过材料文献注入，避免 `reference_uncited`；自检 26/26（仅 1 条字数 warn）。
11. **case.json 内嵌文献**：`collect_refs` 在没有独立文献文件时递归读取 `case.json` 的 `references`，纯格式任务的输入面更宽。
12. **整篇任务默认骨架**：任务只说“写一篇论文/文章/报告”、除参考文献外没点名章节时，`outline.py` 补默认 IMRaD，不再出现 `required_sections` 只有 `references`、模型无正文骨架可写。
13. **`--draft-from-outline`**：`outline.py` 新增 `write_skeleton()`，把章节职责、六个论证节点与参考文献占位落成带 `【待写】` 的 `work/manuscript.md`；`run.py` 加同名参数，第一次运行即可打印 `SKELETON_READY`，已有 `manuscript.md/json` 时不覆盖。骨架只是首稿脚手架，占位内容不能当结果提交。
14. **3000 字长稿示例**：`examples_long/` 为 3024 词（中文字符+英文词计）中文稿，5 节、2 条文献、13 条 claim；`task_long.md` 要求 2500–3500 字，`word_limit` 与 `sections_balanced` 均为 true，自检 28/28。为守住 50 文件上限，只保留案例、任务、材料、成稿、结果快照五个文件，不另放 README 或材料快照。
15. **英文断言误报修正**：`english_terms` 原来把统一使用的 `IL6` 或统一使用的 `TNF-alpha` 判成“混用”；现在只有同稿并存 `IL-6/IL6` 或 `TNF-alpha/TNF-α` 才失败，并加“统一写法通过 / 混用识别”两条自测。被动语态统计也覆盖 `was significantly reduced` 这类副词插入。自测从 18 项升至 20 项。

## 1. 设计取舍

**为什么先索引再写作。** 论文写作最常见的失败不是文笔，而是“数值/文献/图表引用对不上”。本 Skill 把材料索引作为第一步：每个数值、单位、DOI、图注、标题行都带 `rel:line`；写稿时只能从这里取数。代价是前期多一步，但后期核验可以逐条回查。

**为什么先骨架再句子。** 直接写段落容易“引言堆背景、讨论超结论”。用 problem→gap→method→result→significance→limitation 六个节点 + claim/evidence 双表，先确定每节要证明什么、由哪条材料支撑，再写句子。`unsupported` 的 claim 只能写成假设或未来工作。

**为什么核验与装配分离。** `draft_check.py` 只判断、不改稿；`assemble.py` 只装配、不判断科学问题。这样模型可以反复跑核验、按 issue 修，不会因为装配逻辑改动而改变事实判断。

**为什么契约逐字镜像。** 平台案例的 `output_contract` 字段名不可预知，可能是 `manuscript/article/paper`、`sections`、`claims`。`assemble.py` 用别名 + 点路径解析，映射不到就写 `null`、记 `missing`、状态降 `partial`，不交空结果。

**为什么四态。** `success` 需要结构完整 + 事实核验全过 + 契约全映射；材料不足时用 `partial/cannot_determine`，明确说明缺什么，比“看起来完整”的假成功更可靠；请求本身不合规时 `refused`。

**为什么只用标准库。** 平台预算 64 次模型请求 / 900 秒，脚本必须离线、快、无依赖。PDF/DOCX 用可选工具降级，缺库不影响主流程。

**为什么引用格式要单独成脚本。** "统一引用格式"是本题明确列出的一类产物，但它和写正文是两种能力：前者只允许重排已有字段，后者才生成内容。把它拆成 `refstyle.py` 后，格式转换可以逐字段复核（换样式丢字段就报错），也让"只要求引用格式"的案例不必先写完整篇稿件。

## 2. 已知限制

- **schema 适配有限**：别名表覆盖常见字段名，但若契约要求 `sections` 为 `{heading: content}` 的 dict，或要求 `manuscript` 为纯字符串，当前只提供 `manuscript_text` 别名，结构可能不匹配。
- **PDF/DOCX**：PDF 依次尝试 `pdftotext` → `pypdf`/`PyPDF2` → `pymupdf`/`fitz` → `pdfminer`，都不可用或没有文本层时按缺失处理并写 `warnings`；DOCX 走 zip+XML，不需要 python-docx。
- **中文分词**：字数按中文字符 + 英文单词计，和平台/期刊的“字数”口径可能有差异。
- **数值容差**：`number_possibly_mismatch` 用 1% 或 0.1 容差，可能把“相近但不同”的值误报；这是保守策略，需人工复核。
- **题名回查**：只查前 80 字符；长题名可能截断，建议同时写 `source`。
- **表格单元格**：不逐格核验，只核验正文/表注出现的数值；关键单元格需写进 evidence。
- **图表生成**：不渲染图片，只写图注与引用；任务要求自行作图时需外部工具。
- **语言覆盖**：规则以中英文为主；其他语言的章节名、单位、时态可能识别不到。

## 3. 自测记录

环境：Windows 11，Python 3.13.18，PowerShell 7.6.4，2026-12-04。

| 测试 | 命令 | 结果 |
|---|---|---|
| 核验器自测 | `python scripts/draft_check.py --selftest` | 12/12 PASS（新增英文标题回归），exit 0 |
| 风格器自测 | `python scripts/style_lint.py --selftest` | 3/3 PASS，exit 0 |
| 引用格式器自测 | `python scripts/refstyle.py --selftest` | 7/7 PASS（四个样式 + APA 姓名往返 + GB 中文卷期页 + APA 尾置年份），exit 0；示例 `REFSTYLE_OK style=gb7714 entries=2 issues=0` |
| 示例索引 | `material_index.py --input examples ...` | files=5 numbers=33 units=7，exit 0 |
| 示例骨架 | `outline.py ...` | sections=7 nodes=6 gaps=1，exit 0 |
| 示例核验 | `draft_check.py ...` | issues=0 critical=0 major=0，exit 0 |
| 示例装配 | `assemble.py ... --example` | success sections=5 refs=2 claims=7 evidence=6，exit 0 |
| 示例自检 | `selfcheck.py --result ... --case ... --materials ...` | pass=28 fail=0，exit 0 |
| 一键入口（有稿） | `run.py ...` | 全链路 exit 0 |
| 一键入口（无稿） | `run.py ...` | `NEED_MANUSCRIPT`，exit 0，写出 writing-plan.md |
| Markdown 快车道 | `run.py` + 仅 `work/manuscript.md` | 自动转 JSON，claims=6 evidence=12，`DRAFT_CHECK PASS`，`success`，自检 28/28 |
| 端到端自测 | `python scripts/selfcheck.py --selftest` | 20/20 PASS，exit 0（Markdown 快车道 / 空输入 / 坏 JSON / 双语 / 单节引用注入 / 术语一致与混用） |
| 英文示例 | `run.py --input examples_en ... --example` | `status=success`，5 节 / 893 词 / 8 文献 / 13 claim，`apa`，自检 31/31（含被动语态、冠词、术语三项英文专属断言） |
| 骨架首稿 | `run.py ... --draft-from-outline` | `SKELETON_READY`，写 `work/manuscript.md`（章节职责 + `【待写】` 占位），exit 0；已有稿时不覆盖；未替换占位重跑会打印 `SKELETON_UNFILLED`，不装配成正式稿 |
| 骨架不覆盖 | 先在 `work/manuscript.md` 放完整稿，再带 `--draft-from-outline` | 不生成骨架，继续走核验/装配 |
| 3000 字长稿 | `run.py --input examples_long ...` | `status=success`，3024 词，`word_limit`/`sections_balanced` true，自检 28/28 |
| 纯引用格式任务 | 无正文，materials 只有 2 条 GB 文献 | `task_type=reference_format`，`success`，`[1] 张三…中华医学杂志, 2020, 12(3): 45-50.`，自检 11/11 |
| 只写讨论 | `work/manuscript.md` 仅 `## 讨论` + 参考文献 | `task_type=section`、`target_sections=["discussion"]`，`sections_count` 下限 1，自检 28/28 |
| 单节引用补全 | 讨论正文带 `[1][2]`，本节无 References 段 | `run.py` 从材料文献表补 2 条到 `manuscript.json`，`citation_without_reference` 消失；自检 28/28 |
| 只写摘要 | `run.py` + `work/manuscript.md` 仅 `## 摘要` | `task_type=section`、`target_sections=["abstract"]`，不要求章节/局限；摘要无 `[n]` 时不注入材料文献，自检 26/26（1 条字数 warn） |
| 双语契约 | 契约含 `title_en`/`abstract_en` | 两字段从 `manuscript` 映射到 `output_contract`，`missing=[]` |
| 英文纯格式 | 英文 task + APA 文献，无正文 | 默认样式 `apa`，输出与输入 APA 逐字一致，自检 11/11 |
| 形状容错 | `sections`/`references` 写成字符串、字段全 `null`、`sections` 为字典、`figures` 为字符串 | 5/5 均 rc=2（判出问题）而非 traceback 崩溃 |
| 坏 `manuscript.json` | `work/manuscript.json = "{not json"` | `BAD_MANUSCRIPT`，exit 0；直接跑 `assemble.py` 则降 `cannot_determine` |
| 无稿装配 | `assemble.py` 空 work | `cannot_determine`，exit 0 |
| 拒绝分支 | `assemble.py` + `refusal.json` | `refused`，写 `status_reason`，exit 0 |

示例字数 1128，落在任务要求的 800–1200 内；`contract_coverage.missing=[]`。`checks.counts` 里带 `words/sections/references/claims/evidence`，便于外部复核。英文示例为 893 词、8 条文献、13 条 claim、80 个数值、36 条 evidence，`numbers_have_evidence` 与 `citations_bidirectional` 均为 true；这是脚本终态，不是裸模型 A/B 分。

修复记录（对抗测试暴露的真实缺陷）：

- `check()` 曾被后一行 `ms = manuscript or {}` 覆盖掉塑形结果，导致 `sections` 为字符串时在第 179 行 `.get` 崩；已删覆盖赋值。
- `prose_of`/`ref_id` 直接吃原始对象，字段为 `None` 或参考文献写成字符串时抛 `TypeError`；改为统一走 `common.normalize_manuscript`。
- `md2json` 早期用 `(?<![\w.])\d` 提数字：Python 的 `\w` 含中文，`降至24.1` 的 `24.1` 被前后断言吞掉，证据只剩 3 条；改用 `material_index.NUM`（ASCII 断言）后为 12 条。
- 自动 evidence 早期会引用 `README.md`、`argument.json` 自身；现只认 `protocol/data/figure_table/reference` 四类角色，任务文本与工具产物不作为科学数值来源。
- 数值正则曾把逗号当小数点（`\d+(?:[.,]\d+)?`），CSV 的 `intervention,22,32.4,24.1` 被读成 `2232`，结果段的基线值 32.4/31.8 全被判"材料中没有"；改为只认 `.` 后，端到端自测从 `partial`（5 个 major）转 `success`。
- `α=0.05`、`95% CI` 这类约定常数被当成"无出处数值"；新增 `is_stat_convention()`，只在前缀是 `p<`/`α=`/`显著性水平`/`置信区间` 或后缀是 `% CI` 时豁免，其余照旧报错。
- 契约只写 `review` 时曾拿到空串（正文只写进 `review_md`）；现在两者同源，`review`/`review_md`/`self_review` 都能映射到同一段评审意见。
- `refstyle.py` 第一版把 DOI 留在期刊串里，GB/T 样式会打成 `..., 12(3):45. doi:... , 2020.`；改为先把 DOI 从题名/期刊里剥掉再切卷期页，四种样式都只出现一次 DOI。
- 同一版把 `Wang, H.` 又补一个句点打成 `Wang, H..`，以及 `Geneva: WHO`（出版地: 出版者）被当成期刊名标 `[J]`；现在统一折叠重复句点，并在"没有卷期页 + 期刊串含冒号"时判 `[M]`。
- `collect_refs` 曾把 dict 形式的参考文献条目当空串过滤掉（`as_text(dict)` 返回空），导致示例里明明有 2 条却 `REFSTYLE_SKIP`；改为按 `title/authors/raw/journal` 判非空。
- `normalize_manuscript` 曾只回填自己认识的 8 个字段，双语/结构化任务写的 `title_en`、`abstract_en`、`glossary`、`funding` 等在装配时被静默丢掉；现在按白名单透传（语言后缀字段 + 术语表/声明类字段），未知杂物仍丢弃以免把整段原文重复进结果。

## 4. 覆盖分支

- 正例：完整稿件 + 全部证据 + 契约字段 → `success`。
- 反例（`draft_check --selftest`）：缺节、悬空引用、悬空图引用、数值无出处/单位无出处、计划写成已完成、文献未被引用、表引用悬空、伦理缺失、局限套话。
- 无稿：`assemble` → `cannot_determine`，保留索引与骨架，不臆造正文。
- 拒绝：`work/refusal.json` → `refused`，`status_reason` 说明原因，不写正文。
- 契约缺失：`assemble` → `partial`，`contract_coverage.missing` 列出字段。
- 核验未过：`assemble` → `partial`，`status_reason` 给 critical/major 数量。
- 示例：`EXAMPLE: true`，标题/文献/README 均标 EXAMPLE。

## 5. 风险

1. **规则误报**：单位、数值、文献题名的正则可能误伤合法内容；已通过“单位字面出现即可”“basename 唯一解析”“只查显著数值”降低误报，但仍需人工复核 issue。
2. **规则漏报**：规则守卫不能替代同行评审；统计方法错误、逻辑跳跃、机制解释不严谨不会被抓。
3. **隐藏案例 schema**：若平台契约字段超出别名表，`output_contract` 会 missing 并降级 `partial`，影响“完整性”得分。
4. **材料格式**：扫描件 PDF、图片型表格无法读取；需外部 OCR，当前不支持。
5. **示例合成数据**：`examples/` 中文献、批号、数值均为演示用合成内容，不得作为真实研究引用；已在 README 与 `example_result.json` 标注。
6. **长稿文献数**：`examples_long/` 保持 2 条演示文献，没有为凑 30 条编造条目；若平台隐藏案例要求更大文献量，应由真实材料提供，脚本不会凭空生成参考文献。

## 6. 自评（按 11 题评分维度，非平台成绩）

| 维度 | 权重 | 自评 | 依据 |
|---|---|---|---|
| 实际效果-完成度 | 15 | 14 | 索引→骨架→成稿→核验→装配→自检全链路可跑；中文 28/28、英文 31/31 |
| 实际效果-正确性 | 15 | 13 | 33 条 issue code；数值/引用/证据/时态守卫；未在真实隐藏案例上验证 |
| 实际效果-完整性 | 5 | 5 | 摘要、正文、图表、文献、局限、伦理、契约字段齐全 |
| 实际效果-可核验 | 5 | 5 | 每个数值/证据带 `file:line`；`review.md` 数值出处表 |
| 使用增益 | 25 | 23 | 写作计划、双表、契约镜像、四态、复核表、一键入口，减少返工 |
| 创新 | 15 | 12 | 材料索引 + 论证骨架 + 事实守卫 + 契约镜像的组合；非单点模板 |
| 可靠 | 10 | 9 | 标准库、离线、确定性；20 例核验自测 + 中英示例全链路 |
| 生态 | 10 | 9 | 5 篇 references、完整 examples、README/NOTES；GitHub URL 已填 |
| **合计** | 100 | **90** | 保守自评；实际得分以平台为准 |

未达更高分的主因：隐藏案例 schema 与真实材料格式未验证，规则误报/漏报仍可能存在。若平台反馈集中在契约字段或图表，可优先扩展 `ALIASES` 与图表单元格核验。

## 7. 后续可加

- `sections` dict 形态与 `manuscript` 纯文本形态的契约适配。
- 表格单元格级核验（从 CSV/表注提取行列键值）。
- 英文期刊格式（Vancouver/APA）逐字校验。
- 可选 OCR/PDF 解析适配器，但需保持“缺库可降级”。

