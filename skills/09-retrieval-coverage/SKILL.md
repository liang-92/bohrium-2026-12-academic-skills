---
name: retrieval-coverage-audit
description: >-
  Audit the coverage of a literature search: build the reference set as the denominator, match retrieved records against it, report hit status per reference, estimate recall with a Wilson interval, classify every miss by an actionable cause, audit the citation graph, and plan the next iteration with its marginal gain. Use when a task asks how much of a known literature set a search actually found, what was missed and why, or whether a supplementary search reduced the gap.
  中文触发：检索覆盖率 / 覆盖率审计 / 查全率 / 遗漏分析 / 漏检归因 / 参考集对照 / 补充检索边际收益 / 引用图审计 / 系统综述检索复核。不适用于纯 PDF 解析、纯去重排版或联网实时检索。
version: 1.0.0
license: MIT
---

# 检索覆盖率与遗漏分析

把“有没有漏”从一句感觉，变成一组能回查的数字与条目：分母来自参考集，分子逐条判定，遗漏逐条归因，补检逐条可执行。

## 0. 三个差异点

1. **分母隔离**：分母只来自参考集，永远不用检索结果反推；同时给 strict 与可匹配两套口径，并带 Wilson 区间，小样本不假装精确。
2. **索引时差单列**：`local_import_lag` 把“响应池里有、organizer 本地索引还没有”单独归因，避免把增量导入的时差误判成数据库缺失。
3. **证据锚点 + 决策树**：每条遗漏按固定顺序排除，最终落到五类契约字段之一，并带参考标题/检索式原句/导入状态等可回查证据；归不到因就写 `unexplained` 并降为 `partial`，不硬编原因。

## 1. 适用范围与触发

适用：

- 已有一轮或多轮检索式及其响应快照，另有一份参考集或种子文献参考文献表，需要回答“覆盖了多少、漏了哪些、为什么漏、下一步补什么”。
- 触发词：检索覆盖率、遗漏分析、召回率、参考集、检索式审计、gap 归因、补检计划、来源对比、撤稿排除。
- 需要合并 Crossref、EuropePMC、出版社站点三路结果并做来源对比。
- 需要审计引用图：哪些参考记录没人引、哪些是桥、哪些记录在命中集却不在图里。

触发词：检索覆盖率、覆盖率审计、查全率、漏检、漏检归因、补检、遗漏分析、reference set 对照、citation graph 审计、coverage audit。

不适用：只解析 PDF 版面/表格/公式；只做记录去重与编号；要求实时联网检索或宣称“数据库全量覆盖”。

## 2. 输入：先读，不假设 schema

先读 `/input/task.md` 与 `/input/case.json`，记录 `case_id`、`output_contract.required_fields`、`output_contract.required_files`。真实案例字段名可能和示例不同，加载器按路径与字段形状识别，不按固定文件名硬编码。`--input` 也可以直接指向单个 `case.json` 文件。

| 材料 | 常见形态 | 识别依据 |
| --- | --- | --- |
| 案例元信息 | `case.json` | 顶层键与 `output_contract` |
| 检索式 | `queries.json`，或 `case.json` 的 `queries` | 含 `query_string` / `query` / `q` / `term`，且不含 `doi` / `title` |
| 检索记录 | `crossref_q*.json`、`europepmc_q*.json`、`publisher_q*.html`、`records` / `items` / `resultList.result`、`records.csv` | 有标题+任一标识（doi/pmid/id/year/issued/authors），或只有 DOI 也可采集 |
| 参考集 | `reference_set.json`、`known_set`、综述参考文献 | 路径或键名含 reference / bibliography / citation / seed / known / gold / target |
| 种子文献 | `documents.json`、`/input/*.pdf` | 列表元素含 `references` / `bibliography`；PDF 只登记为节点，不解析正文 |
| 引用图 | `citation_graph.json`、`graph` | 含 nodes + edges / links |
| 本地增量导入 | `import_state.json`、`sync_state`、`organizer_state` | 含 imported / pending / last_sync，或文件名含 import / sync / index-state |

若 `case.json` 内嵌全部区段，直接读取；若分区文件，递归扫描 `.json` / `.csv` / `.tsv` / `.html` / `.htm` / `.xml`。`queries`、`records`、`reference_set`、`documents` 支持 list 与 `{id: object}` 两种形态；嵌套响应支持 `{Q1: {...}}`、`{crossref_q1: {...}}` 与 `rounds` / `iteration` 路径。`task.md` / `README` 不当作文献节点。无法识别的结构写入 `run.harvest.notes`，不静默丢弃。

## 3. 输出：result.json 与派生文件

`/app/output/result.json` 必须含 `case_id` 与 `output_contract` 的全部字段；未要求的字段也保留，便于复核。

| 字段 | 内容 | 完成标准 |
| --- | --- | --- |
| `case_id` | 输入案例标识 | 与 `case.json` 一致 |
| `status` | `success` / `partial` / `cannot_determine` / `refused` | 与第 6 节判定一致 |
| `status_reason` | 一句话说明状态与边界 | 能看出“完成到哪、卡在哪” |
| `result` | 主结果轻量封装（query/record id、coverage 摘要、graph 计数、iterations、补检摘要、quality.stats） | 与顶层同名字段可交叉核对；完整数据在顶层 |
| `queries` | id、检索式原文、来源、是否执行、报告命中数、目的、轮次 | 未执行必须写 `executed_note` |
| `records` | 去重后记录：`record_id`、`rank`、DOI、标题、年份、`source_log`、`included`、`reason` | 每条都有来源与取舍理由 |
| `coverage.seed_set` | 去重后的参考记录（ref_id/doi/title/year/cited_by/status/inclusion_reason） | 分母可逐条回查 |
| `coverage.matrix` | 检索式 × 来源 × 报告命中/绑定记录/独有记录 | 不把报告命中数当已核验命中 |
| `coverage.recall_estimate` | 分子、分母、覆盖率、strict 口径、Wilson 95% CI、分来源、分轮次 | 分子 ≤ 分母，口径写明 |
| `coverage.gaps` | 五类缺口，每条含 `type`、`cause`、`detail`、`evidence`、`actionable`、`planned_query`、`rewrite` | 每条至少 1 条 `type=quote` 原文锚点；派生统计用 `type=derived` + `evidence_note`，不带 `quote`；每条 gap 必须有一条未执行的改写式 |
| `coverage.omissions` | 逐条参考记录的 hit/review/miss 与归因 | 与 `seed_set` 一一对应 |
| `citation_graph` | 节点、边、连通分量、割点、桥、孤立节点、图外记录 | 边端点必须存在 |
| `iterations` | 每轮触发原因、新增命中、累计覆盖率、决策 | 边际收益为 0 时明确停止 |
| `supplement_plan` | 对残余遗漏的补检式（列表） | 全部 `executed=false`，不冒充已执行 |
| `quality` | 每条记录的元数据完整度与 verified/unverified/conflict | 冲突字段列出取值与来源 |
| `uncertainties` | 无法确认的事项 | 每条有 item/why/next |
| `checks` | 脚本自检断言 | 全为 true 才视为结构自洽 |
| `evidence` | 关键结论的 claim/location/quote | 能按 location 回到原句 |
| `provenance` | 输入文件、`input_root`（相对工作目录，不写用户绝对路径）、是否仅快照 | 只用于回查本次运行，不作为跨机依赖 |
| `change_log` | 原始条数 → 去重条数 → 命中/未命中 → 缺口组数 | 能复盘处理链 |
| `output_contract` / `field_status` | 契约回显与逐字段来源 | 缺失的已知字段用语义块补齐；陌生字段写 `alias_generic` 说明 |

派生文件（同目录）：`coverage-report.md`（总览）、`gap-report.md`（逐条缺口与证据）、`matrix.md`（矩阵）、`graph.md`（引用图摘要）、`records.csv`、`omissions.csv`、`run.json`（运行统计）。

## 4. 执行步骤

0. 读 `/input/task.md` 与 `/input/case.json`，记下 `case_id` 与 `output_contract`。不先假设字段名。
1. 一条命令跑主流程：`python3 scripts/run.py --input /input --out /app/output`。脚本内部按 2–9 步执行，任一步失败仍先落盘 `result.json`。
2. 加载：递归扫描，识别检索式、记录、参考集、种子文献、引用图、导入状态；识别不了的结构写入 `run.harvest.notes`。
3. 规范化：DOI 去 `https://doi.org/`、`doi:` 前缀与尾随标点；标题去 HTML/JATS 标签、NFKC、小写；作者取姓氏（支持 `Family, Given`、`Family Initial`、复姓与 Jr./III）；年份支持 `issued.date-parts`、`pubYear`。
4. 去重：同 DOI 直接合并；标题相似度 ≥0.97 且同作者或同年合并；≥0.90 且同作者同年合并。字段冲突写入 `conflict_fields`（doi/year/title/first_author/venue，带取值与来源），不静默取一个。
5. 覆盖判定：分母 = 参考集去重后的可匹配记录（有 DOI，或标题实词 ≥3，且状态不是撤稿/不可得）；逐条按 DOI 精确 → 标题+第一作者+年份 → 模糊标题（sim≥0.88 + 同作者 + 年 ±1）→ 待裁决（sim≥0.80）判定。预印本/正式版 DOI 不同记 `version_match`，计入分子但单列；撤稿/不可得保留在参考集与 strict 口径，不计入可匹配分母。
6. 遗漏归因：按固定顺序，先排除“不该算漏”的情况：撤稿/不可得 → 元数据缺失 → 命中未入库集合差 → 本地导入时差 → 语言 → 年份窗 → 来源缺失/仅出版社 → 版本 → 最相关检索式未执行 → 检索词覆盖 <0.34 → 字段作用域 → 区分性术语从未出现 → 词覆盖 ≥0.75 疑语法/截断 → 未归因。每步都产出 `type=quote` 的原文锚点；时间窗/覆盖率/导入计数等派生量用 `type=derived` + `evidence_note`，不混进 `quote`。`not_indexed` 的“命中未入库”先比较响应 DOI 集合与 `imported_dois`，不靠日志推断。
7. 引用图：只用输入明确给出的引用关系，不推断。输出连通分量、入度（图内被引）、割点、桥、孤立节点、图外记录。
8. 迭代：按 `iteration` / `round` / `stage` / `batch` / `-R2` 分轮；轮次归一成从 1 开始的连续编号；算每轮新增命中与累计覆盖率；边际收益为 0 时停止。对残余遗漏生成 `supplement_plan`，只写计划检索式，不假装执行；每条 `coverage.gaps` 另由 `attach_gap_rewrites` 自动生成一条 `planned_query` 与 `rewrite{strategy, source, basis_refs, executed=false}`，并写入 `gap-report.md`。
9. 质量与契约：算每条记录的元数据完整度与核验状态；按 `output_contract.required_fields` 逐字段检查，缺少的已知字段用语义块补齐，陌生字段映射到覆盖小结并在 `field_status` 记录来源。

## 5. 判定与归因规则（要点）

分母三原则：

- 分母只来自参考集，绝不用检索结果反推。
- 同时给 `strict`（全部去重参考）与可匹配口径（有 DOI 或标题实词 ≥3），并说明被排除项。
- 给 Wilson 95% 区间，避免小样本上把 37/49 说成“75%”。

五类缺口（`type`，契约字段）：

| type | 含义 | 典型 cause |
| --- | --- | --- |
| `not_indexed` | 来源未收录或检索式没覆盖 | `query_term_gap` / `field_scope_narrow` / `time_window` / `query_syntax_or_truncation` / `source_not_queried` / `query_not_executed` / `source_not_indexed` / `local_import_lag` / `unexplained` |
| `version` | 同题不同版本（预印本/正式版） | `version` |
| `language` | 语言不在检索式覆盖内 | `language` |
| `publisher_only` | 仅出版社来源可见 | `publisher_only` |
| `metadata_missing` | 缺 DOI 或标题太短，无法可靠匹配 | `metadata_missing` / `retracted_or_unavailable` |

`local_import_lag` 是本 Skill 的关键区分：先检查响应记录/响应池 DOI 是否命中但不在 `import_state.imported_dois`（命中未入库），再检查 `pending_dois` / `pool_dois`。记录已在响应池或待导入队列，但 organizer 本地索引尚未可见，属于索引时差，不是数据库缺失。证据引 DOI 或原始状态值；`last_sync` / 计数写 `note`。

补检诚实边界：

- 只有快照里确有响应的检索式记 `executed=true`；新构造的补检式一律 `executed=false` + 原因，不计入分子。
- 不换同义词刷指标；不把“报告命中数”当“已核验命中”。
- 低阈值重筛出的候选单列 `needs_review`，交人工裁决，不自动计入分子。

引用图只表达输入明确给出的关系；没有边就说没有边，不用“领域常识”补边。

## 6. 异常与降级（四态）

| 状态 | 判定 | 写法 |
| --- | --- | --- |
| `success` | 分母 >0；全部遗漏已归类；全部检索式有执行状态；无待裁决；无来源缺响应 | 写清分子/分母/区间与残余边界 |
| `partial` | 覆盖率已算出，但存在未归因遗漏、来源缺响应、未执行检索式或待裁决匹配 | `status_reason` 逐项列出“需人工复核什么” |
| `cannot_determine` | 没有参考集（分母缺失）、可匹配分母为 0（全部撤稿/不可得或元数据不足），或只有参考集没有检索过程 | 明确说“不能计算”，给已完成的加载/去重结果 |
| `refused` | 输入没有可识别的检索式、记录或参考集 | 说明缺什么，不输出假覆盖率 |

脚本异常不吞：`result.json` 仍写出 `status=refused` 或 `partial`，附 `traceback` 与 `uncertainties`，先保住部分结果。

## 7. 自检

`python3 scripts/selfcheck.py --result examples/example_result.json --input examples/example_case` 必须 exit 0。检查项：

- 顶层字段齐全，`status` 合法，`status_reason` 非空。
- 每条检索式有 id、原文、来源、`executed` 布尔值；未执行有说明。
- `record_id` / `ref_id` / `gap_id` 唯一；每条记录有 `source_log` 与取舍理由。
- 矩阵行数 = 检索式数；`reported_hits` 与绑定记录分开。
- 覆盖率分子 ≤ 分母；`value` 与分子/分母一致；Wilson 区间合法。
- `omissions` 与 `seed_set` 一一对应；miss 必须有 `miss_type` 与 `miss_cause`。
- 每条 gap 有 `type` ∈ 五类、`detail`、`actionable`、至少一条 `type=quote` 的 `anchor + quote`；`type=derived` 必须有 `evidence_note` 且不带 `quote`；每条 gap 有非空 `planned_query`，`rewrite.strategy` 存在、`rewrite.planned_query` 与之一致、`rewrite.executed=false`。
- 图边端点存在；分量规模之和 = 节点数。
- 轮次连续；覆盖率不下降；`marginal_gain` 非负。
- `quality.records` 与 `records` 数量一致，核验状态合法。
- `checks` 中布尔断言全为 true；`status=success` 时不得有 `unexplained` / `source_not_queried` / 未执行 / 待裁决。
- `--dir` 时检查 7 个派生文件存在且非空。

## 8. 快速开始

```bash
SKILL_DIR="$(pwd)"
[ -f "$SKILL_DIR/SKILL.md" ] || SKILL_DIR="$(find /skills /app /workspace /opt -maxdepth 5 -name SKILL.md 2>/dev/null | head -1 | xargs -r dirname)"
cd "$SKILL_DIR" || exit 1

python3 scripts/run.py --input /input --out /app/output
# 只写 result.json，不生成派生报告：
python3 scripts/run.py --input /input --out /app/output --no-derived
# 交付前自检：
python3 scripts/selfcheck.py --result /app/output/result.json --dir /app/output --input /input
python3 scripts/selftest.py   # 断言“命中未入库”独立规则与 gap 改写式
```

`selfcheck.py` 退出码 0 才算可交付，`FAIL` 项必须回去修，不要绕过。示例可跑：
`python3 scripts/selfcheck.py --result examples/example_result.json --input examples/example_case`，它会把每条 gap/结论 quote 回查输入原文。

## 9. 复用与扩展

- 新来源：在 `normalize.norm_source` 加别名，在 `coverage.build_matrix` 的来源列表加键，在 `build_gaps` 的缺失来源循环加项。
- 新响应形状：在 `run.Harvester.scan` 加一层识别（参考 `message.items` / `resultList.result` 的写法），不要改判定逻辑。
- 新缺口原因：先在 `coverage.CAUSE_LABELS` 与 `TYPE_BY_CAUSE` 注册，再在 `classify_miss` 里给出判定顺序与证据；不要只加标签不加证据。判定表与最小证据见 `references/gap-taxonomy.md`，输出字段见 `references/output-schema.md`。
- 换语言：`normalize.title_tokens` 已保留 CJK；非英文检索式需在 `classify_miss` 的语言判定里补对应语言代码。

## 10. 已知限制

- 只读输入快照，不联网；结论是“本次快照的覆盖”，不是“数据库全量覆盖”。
- 命中判定以元数据为主，不读全文；标题被改写、作者名消歧失败时会进入 `needs_review`。
- 引用图只反映输入给出的边；缺失的引用关系不会被推断补全。
- `publisher_only` 的判定依赖 `publisher_venues` 或“记录只出现在 publisher 来源”；两者都没有时只能记为未归因。
- 示例是合成数据，DOI 以 `10.0000/` 开头，仅用于演示接口与分支，不是真实文献或真实检索结果。

