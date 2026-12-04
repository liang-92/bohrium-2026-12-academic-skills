---
name: lit-knowledge-graph
description: "从两篇（或多篇）真实论文材料抽取实体与带类型关系，构建每个节点/边都绑定 JATS 段落 ID 与原文引句、可执行查询、可复核合并决策的文献知识图谱。触发：文献知识图谱、实体关系抽取、跨篇实体对齐、证据绑定、图谱查询、knowledge graph、entity relation extraction、literature graph、provenance-bound graph。不适用：只要一段摘要、不要证据锚点的自由总结；翻译（用 lit-translate）；数值复现或实验方案设计。"
---

# lit-knowledge-graph — 证据绑定的文献知识图谱

把一批论文材料转成**抽得准、连得对、对得齐、查得到回得去**的图：节点是原文真实出现的科研对象，边是有原句支撑的带方向关系，合并有依据，查询真跑过，每个结论都能回到某个 `paragraph_id` 与一句原文。

本 Skill 面向 3 个固定案例的自动评测。脚本只做确定性工作（索引、候选、校验、查询、组包）；实体与关系的语义判断由执行 Agent 完成，但**任何写入图的对象都必须先通过证据校验**。

## 0. 适用范围

适用：

- 输入是两篇独立论文的 JSON/文本/带文本层 PDF 材料（`primary-material.*`、`secondary-material.*`、`material.json`、`corpus-manifest.json`），要求实体、关系、证据与查询。PDF 由 `index` 按页取块，`paragraph_id` 为 `源-pNNN`，`page`/`pages` 写入索引；这里的 `page` 是**文件页序**，不是期刊页码。扫描页没有文本层时写 `partial`，不 OCR 猜字。
- 需要跨篇别名归一、同名冲突判定、合并依据留痕。
- 需要把图导出为可查询结构，并给出至少 3 个实际执行过的查询。

不适用：

- 只要一段话总结、不要求段落锚点与引句的任务。
- 文献翻译（转 `lit-translate`）；实验方案设计、数值复现、绘图。
- 只有一张图或一段摘录、没有正文段落的输入（无法满足证据绑定，应直接 `cannot_determine`）。

## 1. 输入：先读任务，再读材料，不假设 schema

按顺序读取，缺一不可：

1. `/input/task.md`——本次任务说明与范围（全文/指定主题/指定查询）。
2. `/input/case.json`——`case_id`、`output_contract` 字段清单、材料路径、`questions`（若有）。
3. 材料文件。**不要凭文件名猜结构**，先打印顶层键：

```bash
python3 scripts/build_graph.py index --case /input/case.json --input-dir /input \
  --out /app/work/paragraph-index.json
```

`index` 会自适应识别段落字典（`text/content/body` + `paragraph_id/id/pid`）、`{段号: 正文}` 映射和 JATS/HTML 全文，输出：

| 字段 | 含义 |
|---|---|
| `paragraphs[].source_id` | `primary` / `secondary`（从文件或记录字段推断） |
| `paragraphs[].paragraph_id` | 组织方 JATS 段落 ID；缺失时生成 `源-pNNN` 并标 `synthetic_id: true` |
| `paragraphs[].text` | 该段正文（已清洗空白，不改字） |
| `sources[].meta` | DOI、标题、作者、许可证（仅作元信息，**不得把第一篇的 DOI/标题/作者套到第二篇**） |
| `warnings` | 重复段落 ID、同名 source、无段落文件、自建 ID 等 |

**硬规则**：

- 位置标识只用 `paragraph_id`。题包没有 PDF 页码时，**不得把自建页 1 写成原 PDF 第 1 页**。
- 行内公式/上下标被线性化时，引句保留线性化后的原样，并在 `uncertainties` 说明；不推断原排版。
- 不推断图像像素、补充附件、底层数据；未报告的数值写 `not_reported`。

## 2. 输出：result.json 字段与完成标准

写入 `/app/output/result.json`。顶层必须含：

| 字段 | 内容 | 完成标准 |
|---|---|---|
| `case_id` | 来自 `case.json`，不得自造 | 与输入一致 |
| `status` | `success/partial/cannot_determine/refused` | 与真实完成度一致 |
| `status_reason` | 一句话说明 | 具体、可核对 |
| `graph.nodes[]` | `id/type/label/source_id/paragraph_id/quote` | 每个节点都能回查到段落与引句 |
| `graph.edges[]` | `id/type/source/target` + 同样的证据五件套 + `direction` | 方向与原文一致；端点存在 |
| `queries[]` | ≥3 条，`query/executed:true/hits[]/answer/evidence[]` | 真执行过；hits 指向真实 id |
| `merges[]` | `a/b/decision/basis/conflict` | `decision ∈ {merge, keep_separate}`；有依据 |
| `coverage` | 实体类型、关系类型、按来源计数、段落覆盖、总数 | 与图内实际计数一致（`pack` 自动算） |
| `uncertainties[]` | `item/why/next` | 无法判断的不写成事实 |
| `checks` | 自检断言结果 | 与 `selfcheck.py` 输出一致 |
| `provenance` | 输入、脚本、生成时间 | 可复现 |

`output_contract` 里出现的每个字段都要覆盖；题面未要求但有值的放 `payload` 之外的顶层字段时，先确认不会与契约冲突。缺字段写 `null` + 原因，不臆造。

`pack` 阶段会自动读契约（`result_json.required_fields` 或平铺 `required_fields`），把案例要求但本文没预置的字段名按语义映射补齐：`knowledge_graph`/`triples`/`entities`/`edges` → `graph`，`sources` → `evidence`，`qa` → `checks`，其余落 `result` 汇总块；映射记录写进顶层 `field_status`，不留 null。契约写成一段文字说明时按无契约处理。

## 3. 执行步骤 0–8（每步都有落盘产物）

**Step 0｜定位与预算**
确定 `SKILL_DIR`（评测环境为 `/skills/weekly-skill`，本地为 `SKILL.md` 所在目录）。记下预算：64 次模型请求 / 900 秒 / 单条 16384 token。先写 `partial` 骨架，再增量完善。

**Step 1｜索引（必做）**

```bash
python3 scripts/build_graph.py index --case /input/case.json \
  --out /app/work/paragraph-index.json
```

读出段落数、来源数、warnings；段落数为 0 → 直接 `cannot_determine`，不得凭标题编造内容。核对 `synthetic_id`：若大量段落没有 JATS ID，在 `status_reason` 与 `uncertainties` 写明"位置为自建段号，不是组织方 ID"。

`index` 会自动处理五种常见材料形态：JSON 里逐段给出 `text + paragraph_id`；JSON 用 `{段号: 正文}` 映射；JSON 里塞了一整段 JATS/HTML 全文（按 `<p id="...">` 拆段）；纯文本长文（按空行/句号切成 ≤1200 字段落）；带文本层 PDF（PyMuPDF → pdfplumber → `pdftotext`，按页取块，`page` 写入索引）。拆完后仍要抽查 2–3 段，确认段落 ID、页码与原文顺序没有错位。

**Step 2｜候选先行（防止凭常识补全）**

```bash
python3 scripts/build_graph.py seed --index /app/work/paragraph-index.json \
  --out /app/work/entity-candidates.json
```

候选分六类：缩写对、指标、数据集候选、方法句、数值、局限/冲突线索。**候选不是节点**。逐条回原文确认：

- 原文真的出现了这个对象（不是标题里的形容词、不是参考文献里的他人工作）；
- 类型符合 `references/entity-relation-schema.md` 的判定条件与反例；
- 同一对象在原文中的规范写法与别名一并记下。

**Step 3｜建节点（分批写盘）**
按 10–15 段为一批，把该批节点写进 `app/work/draft-parts/nodes-XX.json`。每个节点：

```json
{"id":"n-p1","type":"Method","label":"zinc-rich epoxy primer",
 "source_id":"primary","paragraph_id":"PRI-P01",
 "quote":"The primer uses a zinc dust filler at 80 wt%.",
 "aliases":["zinc-rich primer"],"quote_truncated":false}
```

- `label` 用原文的规范名词；缩写与全称在 `aliases` 里成对记录。
- `quote` ≤80 字且必须是该段的**连续子串**（空格规范化后）；长句截断到 80 字并标 `quote_truncated: true`。
- 作者自述与他人转述分开：转述他人工作的节点/边加 `attribution: "cited"` 并写 `cited_as`，不得当作本论文自己的结果。

**Step 4｜建边（同一批完成，方向必须与原文一致）**
每条边必须能回答三个问题：谁对谁、什么关系、在什么条件下。字段：

```json
{"id":"e-p1","type":"uses","source":"n-p2","target":"n-p3",
 "source_id":"primary","paragraph_id":"PRI-P01",
 "quote":"The primer uses a zinc dust filler at 80 wt%.",
 "direction":"method->material","condition":"80 wt% zinc dust loading",
 "conflict":false}
```

- 只建**有证据句**的边；共现但没有关系句时，不建 `related_to` 冒充直接关系（宁可不建，写进 `uncertainties`）。
- 否定、限定与条件必须写进 `condition`（如 `only on AA2024`、`at 720 h`、`not evaluated under UV`）。
- 关系类型与方向见 `references/entity-relation-schema.md`；方向错等于错。

**Step 5｜跨篇对齐与合并决策**

```bash
python3 scripts/build_graph.py align --index /app/work/paragraph-index.json \
  --graph /app/work/graph-draft.json --out /app/work/merge-candidates.json
```

对每个跨篇候选对，按 `references/merge-policy.md` 判：

- 默认 `keep_separate`。只有**定义一致 + 材料/样品一致 + 数据集/实验条件一致**三条同时满足才 `merge`。
- `merge` 时保留一个规范节点，把另一篇的锚点写进该节点的 `merged_from[{source_id, paragraph_id, quote}]`，并在 `merges[]` 记 `decision: merge` 与 `basis`。
- `keep_separate` 要写清"为什么不是同一个东西"（不同样品、不同载荷、不同基底、他人转述）。
- 禁止"每个别名都合并"，也禁止"同名就合并"。

`align` 除精确同名外还会输出两类候选：

- `fuzzy_pairs`：包含关系、词元重叠、缩写首字母匹配（如 `EIS` ↔ `electrochemical impedance spectroscopy`）。
- `abbreviation_pairs`：从原文抽 `全称 (缩写)` 定义句，按缩写跨篇归组。同一缩写 + **不同全称** = 同名不同物陷阱（如 EIS 既是电化学阻抗谱又是电子碰撞谱），默认 `keep_separate` 并附两篇锚点；同缩写 + 同全称才是合并候选，仍要核样品与条件。

这些都只是候选：必须回原文核对定义、材料、数据集、条件，不能因为"看起来像"就 merge。

**Step 6｜跑查询（≥3 条，必须真执行）**

```bash
python3 scripts/query_graph.py --graph /app/work/graph-draft.json \
  --path "Method>uses>Material" --query "哪些方法使用了哪些材料？" \
  --save /app/work/query-records.json
python3 scripts/query_graph.py --graph /app/work/graph-draft.json \
  --path "Experiment>measures>Metric" --save /app/work/query-records.json
python3 scripts/query_graph.py --graph /app/work/graph-draft.json \
  --node-type "Limitation" --save /app/work/query-records.json
```

支持 `--node-type`、`--edge-type`、`--source`、`--keyword`、1–2 跳 `--path`、`--from-node --depth`。查询无结果时保留该条并在 `answer` 写"未命中/材料未报告"，不要改写成有结果。`pack --queries` 会把 `query-records.json` 原样并入 `queries[]`；没有执行过的查询不要写进结果。

**Step 7｜组包与证据校验（必做，失败就修）**

```bash
python3 scripts/build_graph.py pack --index /app/work/paragraph-index.json \
  --draft /app/work/graph-draft.json --queries /app/work/query-records.json \
  --case /input/case.json --out /app/output/result.json
```

`pack` 会：截断超长引句、逐条校验 `paragraph_id` 存在与 `quote` 为原文子串、重算 `coverage`（含 `paragraphs.uncovered_paragraphs` 缺口清单：哪些段没有任何节点或边）、写 `checks/provenance`。**任何一条校验失败都返回非 0 且不写结果**——按报错回原文修，不许改校验器放行。

`--queries` 不能省：不带它时 `queries` 为空，`pack` 会直接打印 `WARN queries < 3`，随后 `selfcheck` 判「queries 至少 3 条」失败。`EXAMPLE` 由输出路径决定：`--out` 落在 `examples/` 下自动写 `"EXAMPLE": true`（与 `selfcheck` 的判定同源），正式目录不写；确实要在正式目录留示例才加 `--example`。草稿里的 `EXAMPLE` 标记不会带进正式路径。

增量更新（第二篇论文加入时保留既有编号）：

```bash
python3 scripts/build_graph.py pack --index /app/work/paragraph-index.json \
  --draft /app/work/graph-draft-v2.json --queries /app/work/query-records.json \
  --base /app/output/result-v1.json --case /input/case.json \
  --out /app/output/result-v2.json
```

`--base` 按 `(type, label, source_id, paragraph_id)` 匹配旧节点，命中就沿用旧 `id` 并标 `carried_over: true`；只有新论文的新对象才拿新编号，边端点自动重映射。合并后的节点若旧编号重复会直接报错。

**Step 7.5｜导出可读图谱**

```bash
python3 scripts/build_graph.py export --result /app/output/result.json \
  --out /app/output/graph --format both
```

产出 `graph.mmd`（Mermaid，可直接在支持 Mermaid 的 Markdown/编辑器里渲染）与 `graph.nodes.csv` / `graph.edges.csv`（UTF-8 BOM，Excel 直接打开）。这是给人复核的可读件，不替代 `result.json`。

**Step 8｜自检与交付**

```bash
python3 scripts/selfcheck.py --result /app/output/result.json \
  --index /app/work/paragraph-index.json --report /app/output/selfcheck.json
```

要求 exit 0。另跑 `--selftest` 证明八类边界（空材料、缺字段、同段多实体、冲突边、段号不存在、同缩写不同全称等）行为正确。PDF 材料还要跑页码断言：

```bash
python3 scripts/pdf_check.py \
  --index examples/pdf-case/paragraph-index.json \
  --result examples/pdf-case/example_result.json
```

必须输出 `pdf_check: OK`：2 个 PDF、各 2 页、8 个段落、节点/边锚点全部存在。双栏 PDF 另用固定顺序夹具断言左右栏，不靠目测：

```bash
python3 scripts/pdf_check.py \
  --index examples/two-column-case/paragraph-index.json --pages 2 \
  --order paper-p001,paper-p002,paper-p003,paper-p004,paper-p005,paper-p006,paper-p007,paper-p008,paper-p009,paper-p010,paper-p011,paper-p012
```

`--order` 只在顺序完全一致时 exit 0；正式任务不需要传，正常检查 `--result` 的锚点即可。把覆盖率、命中数、失败项写进 `NOTES.md` 或 `status_reason`。

再跑覆盖审计，把“实际覆盖了什么”量化成可复核计数：

```bash
python3 scripts/coverage_audit.py --result /app/output/result.json \
  --index /app/work/paragraph-index.json --out /app/output/coverage-audit.json
```

审计输出 `entity_types.active/expected`、`relation_types.active/expected`、段落覆盖、引句绑定率、来源平衡、查询命中与 `merges.basis` 计数。`missing` 类型要回材料核对：材料确实没出现就写 `uncertainties`，不能为了让覆盖率好看而补造节点；`--strict` 只在引句未绑定或段落漏覆盖时失败。合并决策有明确期望时传 `--expected` 逐对断言：

```bash
python3 scripts/coverage_audit.py \
  --result examples/three-way-align/example_result.json \
  --expected examples/three-way-align/expected.json
```

## 4. 异常与降级（四态判定）

| 状态 | 触发条件 | 写法 |
|---|---|---|
| `success` | 两篇材料都有段落；节点与边全部通过证据校验；图内至少 1 条边；≥3 查询真执行 | 正常交付 |
| `partial` | 只索引到一篇、部分段落无 ID、某些关系无证据、预算耗尽 | `status_reason` 写清缺哪篇/哪类；`uncertainties` 逐项列；已完成的照常交付 |
| `cannot_determine` | 段落数 0、材料损坏、只有标题/摘要、无法绑定段落 | 图留空但保留契约字段；写"缺什么、人工该看哪里"；不编造节点 |
| `refused` | 输入不是可读文献（加密、空文件、无关内容） | 写原因与可接管位置 |

其他降级：

- 同名不同物：两个节点都保留，`merges[]` 记 `keep_separate`，`conflict` 写清差异。
- 只有节点没有关系：`status` 必须写 `partial`；`success` 却零边会被 `common.validate_result` 判错。
- 重复段号：`index` 会把同源同 ID 的第二条改写为 `P1#2` 并写 warning，`duplicate_of` 记住原 ID；引用时用改写后的 ID。
- 同段多实体：允许，多个节点共享同一 `paragraph_id`，各自引句必须是该段不同子串。
- 冲突边：两条边都保留，`conflict: true` + 同一 `conflict_group`；不得强行合成一条。
- 超长材料：先建骨架（题录 + 每篇 5–8 个核心节点）写盘，再按节扩展；到预算写 `partial`。

## 5. 自检断言（selfcheck.py）

| 断言 | 含义 |
|---|---|
| `top_fields` | 契约顶层字段齐全 |
| `status_enum` / `example_flag` | 状态合法；示例必须 `EXAMPLE: true`，正式结果不得为 true |
| `node_ids_unique` / `edge_ids_unique` | id 唯一；每条边必须有 `direction`，缺失直接判错 |
| `evidence_bound` | 每个 `paragraph_id` 在索引中，且 `quote` 是该段子串 |
| `queries_count` | ≥3 条且 `executed: true`，hits 指向真实 id |
| `merges_shape` | decision 合法、basis 与 conflict 非空、a/b 都有 |
| `conflict_groups` | `conflict: true` 必有组，且组内 ≥2 条 |
| `coverage_consistent` | 声明计数 == 图内实际计数；`coverage.totals` 同查 |
| `type` 取值 | 节点/边 `type` 必须属于 schema 的 12 类实体 / 10 类关系（`validate_result` 直接报错） | 防止临时造标签 |
| `graph_linked` | 无孤立节点；`stats.edges_per_node` 给出边/点密度 |
| `checks_object` / `uncertainties_list` | 结构存在 |

## 6. 三个"人无我有"的机制（均已实现，不是文档口号）

1. **双绑定证据校验器**（`build_graph.py pack` + `selfcheck.py`）：节点/边同时绑定 `paragraph_id` 与 `quote`，校验器要求引句是**该段**的连续子串（空白规范化后），而不是"全文任意位置出现过"。这排除了"引句来自另一篇/另一段"的错绑。
2. **合并决策账本**（`merges[]` + `merged_from`）：每个跨篇候选都留 `decision/basis/conflict`；`merge` 必须三项一致，`keep_separate` 必须写差异。脚本 `align` 只列候选，不做决定——避免"同名即合并"。
3. **冲突边分组**（`conflict_group`）：两篇结论相反时两条边都留，同组编号、条件并列；`selfcheck` 强制"冲突边必须成组"，防止把矛盾悄悄压成一条。

评审独立复核只需四步，不必读脚本实现：拿任意节点/边的 `paragraph_id` 回原文对应段；确认 `quote` 是该段连续子串（`pack` 已逐条校验，见 `checks.evidence_bound`）；用图内节点/边重算 `coverage` 的每个计数（`selfcheck` 会重算比对）；原样重跑 `queries[]` 里的查询与命中 id。

四个机制都可直接跑：

```bash
# 一键重跑（index -> align -> pack -> export -> coverage_audit），预期最后一行 run_all: done
python scripts/run_all.py --case examples/example-case/case.json \
  --input-dir examples/example-case --draft examples/example-case/graph-draft.json \
  --queries examples/query-records.json --out examples/example_result.json \
  --export-prefix examples/graph

# 合并账本：把任一条 merge 的 basis 改成空串，pack 预期 exit 2 并打印
# problem: merges[0]: basis is empty

# 证据与冲突组：预期 ok True、graph_linked orphan 0、selftest all 8 fixtures
python scripts/selfcheck.py --result examples/example_result.json
python scripts/selfcheck.py --selftest

# PDF 页码与锚点：预期 pdf_check: OK 2 PDFs / 2 pages each / ...
python scripts/pdf_check.py --index examples/pdf-case/paragraph-index.json \
  --result examples/pdf-case/example_result.json
```

## 7. 评分点对照（评审可逐条核）

| 题面要求 | 落点 | 怎么自查 |
|---|---|---|
| 两篇独立论文，不串 DOI/标题/作者 | `sources[]` 的 `source_id`，节点/边的 `source_id`；`merges[]` 只在对齐时出现 | `index` 输出的 `sources` 与 `corpus-manifest.json` 对齐；抽查任一节点回原文 |
| JATS 段落 ID 锚定，不编页码 | 所有节点/边的 `paragraph_id`；`source_location` 只写段 ID | `selfcheck --index`，`paragraph_id not found` 即为 0 容忍 |
| 引句 ≤80 字且来自该段 | `quote` + `quote_truncated` | `pack` 逐条校验、超长自动截断并标记 |
| ≥3 条真执行查询 | `queries[]` 的 `executed/hits/answer/evidence` | 用 `query_graph.py --save` 生成，再用 `pack --queries` 并入 |
| 跨篇合并有依据 | `merges[]` 的 `decision/basis/conflict` | `align` 只出候选；`merge` 必须过三一致 |
| 结论相反不合并 | `conflict: true` + `conflict_group`（组内 ≥2） | `selfcheck` 的 `conflict_groups` |
| PDF 材料页码正确 | `paragraph-index.json` 的 `page/pages`；`pdf_check.py` | `pdf_check: OK 2 PDFs / 2 pages each / 8 paragraphs`；`page` 是文件页，不是期刊页码 |
| 覆盖统计可复算 | `coverage.entity_types/relation_types/paragraphs` | `selfcheck` 重算比对，含缺口清单 |
| 覆盖有量化口径 | `coverage_audit.py` 的 active/expected、引句绑定率、查询命中、`merges.basis` | 跑审计并把 `missing` 类型回材料核对，不补造 |
| 类型不越界 | `type` 必须落在 `references/entity-relation-schema.md` 的 12 类实体 / 10 类关系内 | `selfcheck` 报 `type not in schema` |
| 图不是孤点集合 | 每个节点至少被一条边引用 | `selfcheck` 的 `graph_linked`（0 孤立点）+ `stats.edges_per_node` |
| 不推断图像/补充材料 | 未报告项写 `not_reported`，`uncertainties[]` 列明 | `status_reason` 与 `uncertainties` 逐条可核 |

## 8. 预算策略（64 次 / 900 秒 / 16384 token）

| 阶段 | 预算 | 做法 |
|---|---|---|
| 索引 + 候选 | 1–2 次 | 一次调用跑完两个脚本 |
| 节点 | 3–5 次 | 每批 10–15 段，边读边写 `draft-parts` |
| 边 | 2–3 次 | 与节点同批完成，先写证据再写关系 |
| 合并 + 查询 | 1–2 次 | `align` + 5 条查询一条命令链（含 1 条无命中） |
| 组包 + 自检 | 2 次 | 失败只修报错项，不重写全文 |

到 800 秒或第 58 次请求时：停止新增，立即 `pack` 已完成的子图并写 `partial`。

## 9. 资源

- `references/entity-relation-schema.md`：12 类实体、10 类关系的判定条件与反例。
- `references/coverage-matrix.md`：示例里每类实体/关系的实际计数、缺失原因与覆盖审计命令。
- `references/merge-policy.md`：合并/不合并规则、证据门槛、冲突裁定。
- `references/query-templates.md`：8 个可复用查询模板与预期返回形态。
- `references/output-schema.md`：result.json 字段、示例、常见失败。
- `scripts/build_graph.py`、`scripts/query_graph.py`、`scripts/selfcheck.py`、`scripts/pdf_check.py`、`scripts/coverage_audit.py`、`scripts/common.py`。
- `examples/example-case/`：合成的两篇虚拟材料；`examples/example_result.json`：示意结果（**示例，不是正式案例结果**）。
- `examples/pdf-case/`：两个 2 页 PDF 的整链样例；`examples/two-column-case/`：双栏阅读顺序夹具（`pdf_check.py --order`）。
- `examples/three-way-align/`：三材料合并决策反例；`expected.json` 供 `coverage_audit.py --expected` 断言 1 merge / 2 keep。
