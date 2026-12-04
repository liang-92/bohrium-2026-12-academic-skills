# 事实核验规则

`draft_check.py` 返回 `{checks, issues[], counts, all_pass}`。每条 issue 有 `code / severity / location / detail / fix`。`critical` 或 `major` 都会让 `all_pass=false`；`minor` 只提示。

## 1. 结构与摘要

| code | 级别 | 触发 | 修法 |
|---|---|---|---|
| `section_missing` | critical | 任务要求某节（引言/方法/结果/讨论/结论），稿件缺该节 | 补节；若任务不要求，改 `outline.required_sections` |
| `section_empty` | critical | 章节存在但段落为空 | 补段落，或删空节 |
| `section_order` | major | 引言→方法→结果→讨论→结论顺序颠倒 | 按 IMRaD 重排；摘要不计入顺序 |
| `title_missing` | critical | 标题为空 | 写与材料一致的标题，不夸大 |
| `abstract_short` | major | 摘要 <80 字符 | 按背景-方法-结果-结论补足 |
| `abstract_number_not_in_results` | major | 摘要数值未在正文任何章节或表注出现 | 摘要只写正文已有数值；或把该数值补进结果 |

`abstract` 计入“已存在章节”，不再误报 `section_missing`；但摘要太短仍单独提示。

## 2. 引用与文献

| code | 级别 | 触发 | 修法 |
|---|---|---|---|
| `references_empty` | critical | 有引用但 references 为空 | 补条目，或删引用 |
| `citation_without_reference` | critical | 正文 `[n]` 在文末无对应条目 | 补条目或改引用编号 |
| `reference_uncited` | major | 文末条目从未在正文引用（数字引用制逐条检查） | 正文补引用，或删条目 |
| `reference_duplicate_id` | major | 多条共用同一 id | 重编号 |
| `citation_numbering` | major | 数字引用不是 1..N 连续，或起始不是 1 | 按顺序编码制重排 |
| `reference_field_missing` | major | 缺 authors/year/title/journal 任一字段 | 用材料原文补齐；缺的字段不要编造 |
| `doi_not_in_materials` | critical | DOI 不在任何材料中且未标 `doi_verified` | 删除 DOI 或标 `needs_confirm`；不得编造 |
| `reference_title_unsourced` | major | 题名（≥12 字符）未在材料中出现且无 `source` | 写 `source: file:line`，或删除该条 |

作者-年份制（`(Zhang, 2020)`）也计入引用键；数字与作者-年份混用时，两种都要能回查。

## 3. 图与表

| code | 级别 | 触发 | 修法 |
|---|---|---|---|
| `figure_ref_dangling` | critical | 正文 `Fig. 3` 但 figures 无 3 | 补图注或改编号 |
| `table_ref_dangling` | critical | 正文 `表 2` 但 tables 无 2 | 补表注或改编号 |
| `figure_uncited` | major | 图存在但正文从未提及 | 正文补 `Fig. N`，或删图 |
| `table_uncited` | major | 表存在但正文从未提及 | 正文补 `表 N`，或删表 |
| `figure_numbering` / `table_numbering` | major | 编号不是 1..N 连续 | 按出现顺序重编号 |
| `figure_caption_missing` | major | 图注为空 | 补图注，数值与图面一致 |

材料没有图/表时，正文不得自造 `Fig. 1`、`表 1`；`outline.gaps` 会提示。

## 4. 数值与单位

| code | 级别 | 触发 | 修法 |
|---|---|---|---|
| `number_unsourced` | major | 正文数值不在 `number_index`，也不是 evidence 的 derived 值 | 改为材料值；派生值写 `derived: true` + `inputs` |
| `number_possibly_mismatch` | major | 数值与材料中某值接近但不相等（容差 1% 或 0.1） | 逐字核对，避免四舍五入/抄错 |
| `unit_unsourced` | major | 数值+单位不在材料，且单位字面也未在材料出现 | 补单位或改量纲；单位字面出现即可通过 |
| `number_no_evidence` | major | 结果段的关键数值（带单位或 `p/r/OR/HR`）没有 evidence 的 value/quote 命中 | 补 evidence 条目 |

数值键归一：`42.0=42`、`0.160=0.16`、去千分位。`IL-6` 中的 6 会被当普通数值，材料里存在 `IL-6` 即可通过。

## 5. 证据与论证

| code | 级别 | 触发 | 修法 |
|---|---|---|---|
| `evidence_invalid` | critical | evidence 缺 location/quote、location 不是 `file:line`、文件不存在、行号越界、quote 不是该行原文 | 逐字复制 quote，写完整 `rel:line`；允许空白差异与 basename 唯一匹配 |
| `claim_schema` | critical | claim 缺 id/claim/section，或 status 不在三值 | 补齐字段 |
| `claim_without_support` | critical | status=supported 但 support 为空或指向不存在的文件 | 补 support，或改 `weak/unsupported` |
| `planned_as_done` | critical | 结果/讨论用“将/拟/计划/预计/有望/will”描述尚未完成的事，且同句有结果词 | 改为过去时/已观察，或移到 future work 并写“后续/未来” |

`evidence.location` 允许 `materials/protocol.md:5` 或 `protocol.md:5`；后者仅当 basename 唯一时解析成功。

## 6. 局限、伦理、字数

| code | 级别 | 触发 | 修法 |
|---|---|---|---|
| `limitation_generic` | major | 局限列表为空，或没有任何一条含具体维度（样本/设计/随访/剂量/人群/单中心/非随机/统计/偏倚/混杂/外推/安慰剂/盲法/对照/周期/终点/依从性） | 至少一条写清限制的是哪类推断 |
| `ethics_missing` | major | 任务要求伦理，但方法/摘要无“伦理/知情同意/IRB/consent” | 补批号与知情同意 |
| `word_limit_exceeded` | major | 字数 > 上限 110% | 压缩到范围 |
| `word_limit_short` | major | 字数 < 下限 80% | 补论证与证据，不灌水 |

字数口径：中文字符数 + 英文单词数，不含空白与标点。

## 7. 修复顺序

1. 先修 `critical`：缺节、引用悬空、证据不可回查、claim 无支撑、计划当完成。
2. 再修 `major`：数值/单位、图表编号、文献字段、摘要数值、局限、伦理、字数。
3. 最后处理 `minor` 与风格；不要为了消 warning 删掉真实限定。

## 8. 已知边界

- 数值容差可能把“相近但不同”的值判为 mismatch，这是故意的保守策略；请回到材料逐字核对。
- `reference_title_unsourced` 只查题名前 80 字符；长题名可能被截断，建议同时写 `source`。
- 中文分词未引入第三方库，字数按字符计；英文按单词计，缩写可能被拆分。
- 表格单元格内的数值若不在正文或表注出现，不会逐格核验；需要时把关键单元格写进 evidence。
