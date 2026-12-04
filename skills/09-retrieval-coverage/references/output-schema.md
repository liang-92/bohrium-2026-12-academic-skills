# result.json 字段契约

本文件是 `scripts/run.py` 实际写出的结构说明。字段名保留英文，正文中文。除 `case_id` 与 `output_contract` 要求的字段外，其余字段用于复核，不建议删减。

## 顶层

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `case_id` | string | 是 | 来自 `case.json`；缺失时写 `unknown`，不猜 |
| `status` | enum | 是 | `success` / `partial` / `cannot_determine` / `refused` |
| `status_reason` | string | 是 | 一句话说明完成到哪、卡在哪；`partial` 必须列出待复核项 |
| `result` | object | 是 | 主结果轻量封装：`query_ids` / `record_ids` / `coverage` 摘要 / `citation_graph` 计数 / `iterations` / `supplement_plan` 摘要 / `quality.stats`；完整数据在顶层同名字段 |
| `queries` | array | 是 | 检索式清单，见下 |
| `records` | array | 是 | 去重后的候选记录，见下 |
| `coverage` | object | 是 | 参考集、矩阵、覆盖率、缺口、逐条遗漏 |
| `citation_graph` | object | 是 | 节点、边、分量、割点、桥、孤立、图外记录 |
| `iterations` | array | 是 | 每轮检索的触发、新增命中、累计覆盖率、决策 |
| `supplement_plan` | array | 是 | 对残余遗漏的计划补检式，全部 `executed=false` |
| `quality` | object | 是 | 记录级完整度与核验状态 |
| `uncertainties` | array | 是 | 每条含 `item` / `why` / `next` |
| `checks` | object | 是 | 布尔自检断言 + `counts` |
| `evidence` | array | 是 | 关键结论的 `type`（`quote`）/ `claim` / `location` / `quote` |
| `provenance` | object | 是 | `input_root`（相对当前工作目录，不写用户绝对路径）/ `inputs` / `snapshot_only` |
| `change_log` | array | 是 | 处理链的计数变化 |
| `output_contract` | object | 由契约决定 | 回显 `required_fields` / `required_files` 与原始契约 |
| `field_status` | array | 由契约决定 | 每个契约字段的来源（`builtin` / `alias:*`） |

## queries[]

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 检索式编号，同一案例内唯一 |
| `query_string` | string | 检索式原文，不改写 |
| `source` | enum | `crossref` / `europepmc` / `publisher` / `unknown` |
| `executed` | bool | 是否有响应或命中数；无响应必须 false |
| `executed_note` | string | 未执行原因；`executed=false` 时必填 |
| `hits` | int/null | 输入报告的命中数；没有就 null，不估算 |
| `purpose` | string | 这条检索式想解决什么 |
| `iteration` | int | 轮次，≥1 |
| `field_scope` | enum | `title` / `abstract` / `author` / `mixed` / `all` |
| `year_from` / `year_to` | int/null | 时间窗；从检索式解析或输入给出 |
| `origin` | string | 输入文件与路径，便于回查 |
| `raw` | object | 原始检索式对象（去掉内部键） |

## records[]

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `record_id` | string | `R` + 稳定哈希；同一 DOI 跨来源合并后不变 |
| `doi` | string/null | 规范化 DOI；无 DOI 为 null |
| `title` | string | 输入标题（保留原文；内部 `title_norm` 不输出） |
| `year` | int/null | 出版年 |
| `authors` | array | 作者名列表 |
| `venue` | string | 期刊/会议/站点 |
| `source_log` | array | 每条含 `source` / `query_id` / `iteration` / `rank` / `binding` |
| `source_names` | array | 去重后的来源名 |
| `query_ids` | array | 命中该记录的检索式编号 |
| `found_by_sources` | array | 同 `source_names`，供矩阵使用 |
| `found_by_queries` | array | 同 `query_ids`，供矩阵使用 |
| `duplicate_count` | int | 合并了多少条原始记录 |
| `conflict` | bool | 是否存在跨来源字段冲突 |
| `conflict_fields` | object | 冲突字段 → `{values, sources}` |
| `included` | bool | 是否纳入候选集；未纳入不等于不相关 |
| `reason` | string | 纳入/未纳入的具体理由 |
| `relevance` | object | `score` / `matched_terms` / `matched_refs` |
| `rank` | int | 输出排序位次：纳入优先，其次主题相关度降序 |

## coverage

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `seed_set` | array | 去重后的参考记录：`ref_id` / `doi` / `title` / `year` / `cited_by` / `status` / `inclusion_reason` |
| `seed_set_version` | string | 参考集冻结版本：排序后的 `ref_id+DOI/标题` 的 SHA-1 前 12 位 |
| `seed_set_frozen` | bool | 参考集去重后是否冻结；本实现固定为 true |
| `matrix.cells` | array | 每条检索式一行：`query_id` / `source` / `executed` / `reported_hits` / `bound_records` / `unique_records` / `truncated` / `binding` |
| `matrix.pivot` | object | `source → query_id → 绑定数或报告命中数` |
| `matrix.by_source` | object | 每来源的检索式数、执行数、绑定数、报告命中数、独有记录数 |
| `recall_estimate.numerator` | int | 命中且可匹配的参考记录数 |
| `recall_estimate.denominator` | int | 可匹配参考记录数（有 DOI，或标题实词 ≥3；排除 `retracted` / `withdrawn` / `unavailable`） |
| `recall_estimate.value` | float/null | 分子/分母，保留 4 位；分母 0 时为 null |
| `recall_estimate.strict` | object | 全部去重参考为分母的严格口径 |
| `recall_estimate.wilson_95ci` | array[2] | Wilson 95% 区间 |
| `recall_estimate.matched_by_status` | object | 各匹配状态计数 |
| `recall_estimate.needs_review` | int | 待人工裁决数，未计入分子 |
| `recall_estimate.excluded_from_denominator` | array | 被排除的参考记录与原因 |
| `recall_estimate.by_source` | object | 每个来源单独能覆盖多少参考记录：`numerator` / `denominator` / `value`（无该来源响应时为 null） / `available` |
| `recall_estimate.by_iteration` | array | 每轮累计分子、分母、覆盖率、增量 |
| `recall_estimate.definition` | string | 口径原文，防止读者误解 |
| `gaps` | array | 缺口组，见 `gap-taxonomy.md` |
| `omissions` | array | 每条参考记录一行：`ref_id` / `title` / `year` / `doi` / `cited_by` / `status` / `match_status` / `matched_record_id` / `match_score` / `match_rule` / `miss_type` / `miss_cause` |
| `summary` | object | `reference_count` / `matched` / `missed` / `unavailable` / `needs_review` / `gap_groups` / `recall` |

`gaps[]` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `gap_id` | string | `G1`… 唯一 |
| `type` | enum | 五类之一 |
| `cause` | enum | 细分原因，见 `gap-taxonomy.md` |
| `cause_label` | string | 中文标签 |
| `count` | int/null | 涉及记录数；区域级缺口可为 null |
| `refs` | array | 涉及的 `ref_id`；区域级可为空 |
| `records` | array | 区域级缺口的记录 id（可选） |
| `implicated_queries` | array | 被牵连的检索式编号 |
| `detail` | string | 一句话说明 |
| `evidence` | array | 每条含 `type`（`quote` / `derived`）与 `anchor` / `note`；quote 带 `quote`，derived 带 `evidence_note` 且不带 `quote` |
| `per_ref` | array | 每条参考的细节（可选） |
| `severity` | enum | `high` / `medium` / `low` |
| `actionable` | string | 可执行的下一步 |
| `planned_query` | string | 每条 gap 自动生成的一条改写式；只生成，不计入命中 |
| `rewrite_template` | string | 该 cause 的模板（带 `{term}` 占位） |
| `rewrite` | object | `strategy` / `planned_query` / `source` / `basis_refs` / `why` / `template` / `executed=false` / `executed_note` |

`gaps[].planned_query` 与 `gaps[].rewrite.planned_query` 必须一致；`rewrite.executed` 必须为 `false`。`checks.every_gap_has_planned_query` 为 `true`，`gap-report.md` 会逐条打印改写式与依据。

`gaps[].evidence[].quote` 只放输入原文（标题、检索式、状态值、DOI、来源名）；`doi=None, title_tokens=2`、`ref_doi=… matched_doi=…`、`no response in snapshot` 这类运行日志一律放 `note` 或 `type=derived` 的 `evidence_note`，不写入 `quote`。

## citation_graph

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `nodes` | array | 节点：`id` / `label` / `doi` / `year` / `kind` / `in_reference_set` |
| `edges` | array | 边：`source` / `target` / `kind` / `evidence` |
| `components` | array | 连通分量：`component_id` / `size` / `edge_count` |
| `articulation_points` | array | 割点 id |
| `bridges` | array | 桥：`source` / `target` |
| `isolated` | array | 孤立节点 |
| `external_records` | array | 图外记录：`id` / `in_reference_set` / `in_records` / `reason` |
| `stats` | object | `node_count` / `edge_count` / `component_count` / `largest_component` / `isolated_count` / `articulation_count` / `bridge_count` / `dangling_edge_count` / `external_count` |

## iterations[] 与 supplement_plan[]

`iterations[]`：`iteration` / `trigger` / `queries` / `new_records` / `new_matched_refs` / `cumulative_matched_refs` / `coverage_after` / `marginal_gain` / `decision` / `decision_reason`。

`supplement_plan[]`：`ref_id` / `cause` / `planned_query` / `source` / `purpose` / `note` / `executed`（恒为 false）/ `executed_note` / `related_gap`（对应 `G1` 这类 gap_id，不是 cause）。计划检索式只作为建议，不计入分子；`planned_query` 对 DOI-only 参考也必须给出；每条 gap 的 `rewrite` 另见 §coverage.gaps。

## quality

`quality.records[]`：`record_id` / `doi` / `completeness`（0–1）/ `fields_present` / `verification`（`verified` / `unverified` / `conflict`）/ `basis` / `conflict_fields`。

`quality.stats`：`records` / `verified` / `unverified` / `conflict` / `mean_completeness` / `reference_match_confidence`。

## 状态与产物的对应

| status | 必须成立 | 允许缺失 |
| --- | --- | --- |
| `success` | 分母 >0；全部 miss 有 type/cause；全部 query 有 executed；无 needs_review；无 source_not_queried | 可以仍有 version / language / metadata_missing 等已解释缺口 |
| `partial` | 已写出分子分母；`uncertainties` 非空 | 允许 unexplained / 来源缺响应 / 未执行 / needs_review |
| `cannot_determine` | 明确写出缺哪一侧；不得给覆盖率数字 | 允许 `seed_set` 为空或分母为 0 |
| `refused` | 明确写出缺什么；不得给覆盖率数字 | 允许 queries/records/seed_set 全空 |
