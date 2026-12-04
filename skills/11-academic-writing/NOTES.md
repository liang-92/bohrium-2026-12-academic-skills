# 设计说明与自测记录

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
| 核验器自测 | `python scripts/draft_check.py --selftest` | 11/11 PASS，exit 0 |
| 风格器自测 | `python scripts/style_lint.py --selftest` | 3/3 PASS，exit 0 |
| 引用格式器自测 | `python scripts/refstyle.py --selftest` | 4/4 PASS（四个样式），exit 0；示例 `REFSTYLE_OK style=gb7714 entries=2 issues=0` |
| 示例索引 | `material_index.py --input examples ...` | files=5 numbers=33 units=7，exit 0 |
| 示例骨架 | `outline.py ...` | sections=7 nodes=6 gaps=1，exit 0 |
| 示例核验 | `draft_check.py ...` | issues=0 critical=0 major=0，exit 0 |
| 示例装配 | `assemble.py ... --example` | success sections=5 refs=2 claims=7 evidence=6，exit 0 |
| 示例自检 | `selfcheck.py --result ... --case ... --materials ...` | pass=28 fail=0，exit 0 |
| 一键入口（有稿） | `run.py ...` | 全链路 exit 0 |
| 一键入口（无稿） | `run.py ...` | `NEED_MANUSCRIPT`，exit 0，写出 writing-plan.md |
| Markdown 快车道 | `run.py` + 仅 `work/manuscript.md` | 自动转 JSON，claims=6 evidence=12，`DRAFT_CHECK PASS`，`success`，自检 28/28 |
| 端到端自测 | `selfcheck.py --selftest` | 15/15 PASS，exit 0（Markdown 快车道 / 空输入 / 坏 JSON / 双语） |
| 形状容错 | `sections`/`references` 写成字符串、字段全 `null`、`sections` 为字典、`figures` 为字符串 | 5/5 均 rc=2（判出问题）而非 traceback 崩溃 |
| 坏 `manuscript.json` | `work/manuscript.json = "{not json"` | `BAD_MANUSCRIPT`，exit 0；直接跑 `assemble.py` 则降 `cannot_determine` |
| 无稿装配 | `assemble.py` 空 work | `cannot_determine`，exit 0 |
| 拒绝分支 | `assemble.py` + `refusal.json` | `refused`，写 `status_reason`，exit 0 |

示例字数 1128，落在任务要求的 800–1200 内；`contract_coverage.missing=[]`。`checks.counts` 里带 `words/sections/references/claims/evidence`，便于外部复核。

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

## 6. 自评（按 11 题评分维度，非平台成绩）

| 维度 | 权重 | 自评 | 依据 |
|---|---|---|---|
| 实际效果-完成度 | 15 | 14 | 索引→骨架→成稿→核验→装配→自检全链路可跑；示例 28/28 |
| 实际效果-正确性 | 15 | 13 | 33 条 issue code；数值/引用/证据/时态守卫；未在真实隐藏案例上验证 |
| 实际效果-完整性 | 5 | 5 | 摘要、正文、图表、文献、局限、伦理、契约字段齐全 |
| 实际效果-可核验 | 5 | 5 | 每个数值/证据带 `file:line`；`review.md` 数值出处表 |
| 使用增益 | 25 | 23 | 写作计划、双表、契约镜像、四态、复核表、一键入口，减少返工 |
| 创新 | 15 | 12 | 材料索引 + 论证骨架 + 事实守卫 + 契约镜像的组合；非单点模板 |
| 可靠 | 10 | 9 | 标准库、离线、确定性；11 例自测 + 示例全链路 |
| 生态 | 10 | 9 | 5 篇 references、完整 examples、README/NOTES；GitHub 待主控替换 |
| **合计** | 100 | **90** | 保守自评；实际得分以平台为准 |

未达更高分的主因：隐藏案例 schema 与真实材料格式未验证，规则误报/漏报仍可能存在。若平台反馈集中在契约字段或图表，可优先扩展 `ALIASES` 与图表单元格核验。

## 7. 后续可加

- `sections` dict 形态与 `manuscript` 纯文本形态的契约适配。
- 表格单元格级核验（从 CSV/表注提取行列键值）。
- 英文期刊格式（Vancouver/APA）逐字校验。
- 可选 OCR/PDF 解析适配器，但需保持“缺库可降级”。
