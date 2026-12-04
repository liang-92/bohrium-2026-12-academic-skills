# 缺口分类与归因顺序

对应 `scripts/coverage.py` 的 `classify_miss` / `build_gaps`。归因不是“贴标签”，而是按固定顺序排除，先排除“不该算漏”，再找检索环节的问题。

## 1. 五类契约字段

| type | 什么时候用 | 证据要求 |
| --- | --- | --- |
| `not_indexed` | 检索式、字段、时间窗、来源或本地索引导致没检到 | 检索式原句 / 时间窗 / 来源响应缺失 / 导入状态 |
| `version` | 同题不同版本，DOI 不同（预印本、正式版、勘误） | 参考 DOI 与命中记录 DOI、标题相似度 |
| `language` | 参考记录语言不在检索式覆盖内 | 参考记录 `language` 与检索式语种 |
| `publisher_only` | 记录只能从出版社来源命中，Crossref/EuropePMC 未返回 | 记录 `source_log` 全部为 publisher |
| `metadata_missing` | 缺 DOI 或标题太短，无法构造可靠匹配键；或撤稿/不可得 | 标题原文片段；DOI/标题词数写入 `note` |

## 1.1 缺陷类型库（条件与例子）

| type / cause | 判定条件 | 示例参考记录 | 首选证据 |
| --- | --- | --- | --- |
| `not_indexed` / `query_term_gap` | 最接近检索式覆盖 <0.34，或区分性术语从未出现 | `Anion exchange kinetics in cesium lead halide nanocrystals` | 参考标题原文 + 检索式原句 |
| `not_indexed` / `time_window` | 相关检索式的时间窗不覆盖参考年份 | `Machine learning guided discovery of stable perovskite nanocrystals`（窗口 2010–2021） | 检索式原句 + 年份写入 `note` |
| `not_indexed` / `local_import_lag` | 响应记录或响应池 DOI 不在 `imported_dois`，或在 `pending_dois` | `Colloidal stability of perovskite nanocrystal inks` / `10.0000/ex.2021.024` | DOI 原文 + 导入状态写入 `note` |
| `version` | 同题记录 sim≥0.90 但 DOI 不同 | `Ligand passivation mechanisms in cesium lead halide nanocrystals` | 参考标题原文；两个 DOI 写 `note` |
| `language` | 参考语言非英文，已执行检索式全为 ASCII | `钙钛矿纳米晶的配体钝化与稳定性` | 参考标题原文 + `language` |
| `publisher_only` | 记录只出现在出版社来源，Crossref/EuropePMC 无响应 | `Stability of organic photovoltaics under damp heat` | 期刊名/来源名原文 |
| `metadata_missing` | 无 DOI 且标题实词 <3；或状态为撤稿/不可得 | `Precursor route` | 标题原文；词数/状态写 `note` |

这张表只用于归因，不是“命中/未命中”的判定表；归一化匹配仍以 `matching-rules.md` 为准。

## 2. 归因顺序（先排除，再归因）

| 顺序 | 判定 | cause | 产出 |
| --- | --- | --- | --- |
| 0 | 参考记录状态为 `retracted` / `withdrawn` / `unavailable` | `retracted_or_unavailable` | 说明“按分母口径单独统计，不计入应检未检” |
| 1 | 无 DOI，且标题实词 <3 | `metadata_missing` | 标题原文片段；`title_tokens=n` 写入 `note` |
| 2 | DOI 在待导入队列；或 DOI 在响应记录/响应池但不在 imported 集合 | `local_import_lag` | `import_state` 的 `last_sync` / `pending_dois` / `pool_dois` |
| 3 | 参考语言非英文，而所有已执行检索式为 ASCII | `language` | 语言代码 + “检索式均为英文” |
| 4 | 有主题相关检索式（标题实词覆盖 ≥0.34），其时间窗不覆盖参考年份 | `time_window` | 该检索式原句 + 时间窗 + 参考年份 |
| 5 | 参考期刊在 `publisher_venues` 且没有 publisher 响应 | `publisher_only` | 期刊名 + 缺失来源 |
| 6 | 存在同题记录（sim≥0.90）但 DOI 不同 | `version` | 标题原文 + 两个 DOI（写入 `note`） |
| 6.5 | 最相关检索式未执行/无响应，且其词覆盖率高于任何已执行检索式 | `query_not_executed` | 检索式原句 + 覆盖率 + “未执行”状态 |
| 7 | 最接近检索式的标题实词覆盖 <0.34 | `query_term_gap` | 检索式原句 + 覆盖率 + 缺失词 |
| 8 | 最接近检索式限定 `title` / `abstract` 字段 | `field_scope_narrow` | 字段作用域 + 缺失词所在字段 |
| 8.5 | 区分性术语（长度 ≥5）从未出现在任何已执行检索式 | `query_term_gap` | 未出现术语列表 + 覆盖率 |
| 9 | 覆盖率 ≥0.75 仍无命中 | `query_syntax_or_truncation` | 检索式原句 + “疑短语/布尔/截断” |
| 10 | 以上都不成立 | `unexplained` | 覆盖率与候选情况，明确“需人工复核” |

`TYPE_BY_CAUSE` 把 cause 映射到五类；`query_term_gap`、`field_scope_narrow`、`time_window`、`query_syntax_or_truncation`、`source_not_queried`、`query_not_executed`、`source_not_indexed`、`local_import_lag`、`unexplained` 都归 `not_indexed`。

## 3. 区域级缺口

除了逐条参考记录的缺口，`build_gaps` 还会补两类“区域级”缺口：

- `source_not_queried`：某来源本次没有任何响应。`count=null`、`refs=[]`，`implicated_queries` 是该来源的检索式。它表示“该来源覆盖率为空而不是 0”，不能写成“该来源覆盖 0%”。
- `publisher_only`：有记录的全部来源都是 publisher。`count` 是记录数，`records` 是记录 id，`refs` 为空。它表示 Crossref/EuropePMC 的覆盖边界，不等于这些记录是漏检。
- `version`：有参考记录以另一版本命中。`count` 是记录数，`refs` 是参考 id。它不影响分子，但必须在结论里说明版本口径。

## 4. 证据写法

每条 gap 的 `evidence[]` 至少一条，格式：

```json
{"anchor": "REF.../title", "type": "quote", "quote": "参考记录标题原文", "note": "为什么这条证据支持该归因"}
{"anchor": "query:Q1", "type": "derived", "evidence_note": "该式时间窗 2020–2024", "note": "窗口截断的派生统计，没有原文引句"}
```

`type=quote` 必须带 `quote`；`type=derived` 只带 `evidence_note`，**不带 `quote` 键**，避免调用方把统计串误读成原文。派生证据至少要和一条 quote 证据配合，不能整条 gap 只有派生统计。

`anchor` 取值约定：

- `REF.../title`、`REF.../doi`、`REF.../language`、`REF.../status`、`REF.../metadata`
- `query:Q3`、`query:Q3/field_scope`、`query:Q3/syntax`、`query:Q3/terms`
- `record:R...`、`import_state/pending`、`import_state/imported`、`source:crossref`

`quote` 必须是输入里能检索到的原文（标题、检索式、状态值、DOI、来源名），不能写“数据库覆盖不足”这类无法核对的判断。统计量、覆盖率和“pending/imported”等运行日志写进 `note`（或作为 `type=derived` 的 `evidence_note`），不要混进 `quote`；截断原文时不加省略号，保证仍是连续子串。

## 5. 处置动作

| cause | actionable |
| --- | --- |
| `query_term_gap` | 为缺失术语补同义词/缩写/上位词，新增检索式后重跑并记录新增命中 |
| `field_scope_narrow` | 放宽到 title+abstract 或全字段，保留原式做对照 |
| `time_window` | 扩展时间窗到参考集年份范围，单独记录时间窗外的命中 |
| `query_syntax_or_truncation` | 检查短语引号、布尔优先级与结果条数上限，必要时拆分检索式 |
| `source_not_queried` | 补齐该来源响应或明确声明未检索 |
| `query_not_executed` | 补跑该检索式并保存响应；补跑前不要把未命中归因于检索词 |
| `source_not_indexed` | 改用出版社/机构库补检，并记录该来源不收录的证据 |
| `publisher_only` | 把出版社站点纳入检索，或声明 Crossref/EuropePMC 的覆盖边界 |
| `version` | 以 DOI 为准合并版本，记录预印本与正式版的对应关系 |
| `language` | 补充该语言的检索词，或声明语言边界 |
| `metadata_missing` | 回到原文/出版社页面补全 DOI 与作者，再判定是否命中 |
| `local_import_lag` | 等待增量导入完成或手动触发导入后重跑，不要记为数据库缺失 |
| `retracted_or_unavailable` | 在参考集中保留并标注状态，不计入“应检未检” |
| `unexplained` | 人工复核该条：对照原式与记录，补充归因或承认无法归因 |

## 5.1 检索式改写模板（每条 gap 一条）

`attach_gap_rewrites` 在 `build_gaps` 之后运行，给每条 gap 写 `planned_query`、`rewrite_template` 和 `rewrite{}`。模板只提供结构，实际式用该 gap 的 `refs`/`records` 标题词、年份、DOI 填充；`executed=false`，不把建议式写成已执行命中。

| cause | strategy | 模板 | 主要来源 |
| --- | --- | --- | --- |
| `query_term_gap` | `query_term_expansion` | `("{term1}" OR "{term2}" OR "{term3}") AND (perovskite OR nanocrystal)` | crossref |
| `field_scope_narrow` | `field_scope_relax` | `TI/AB:("{term1}" OR "{term2}")` | crossref |
| `time_window` | `time_window_relax` | `("{term}") AND PUB_YEAR:[{year_min} TO {year_max}]` | europepmc |
| `language` | `language_expansion` | `"{title}" AND (TITLE OR ABSTRACT)` | europepmc |
| `metadata_missing` | `metadata_lookup` | `"{title}" OR DOI("{doi}")` | crossref |
| `local_import_lag` | `import_lag_wait` | `"{title}" AND (preprint OR "in press")` | crossref |
| `publisher_only` | `publisher_site_search` | `"{title}" AND SITE:publisher` | publisher |
| `version` | `version_check` | `"{title}" AND (preprint OR published)` | crossref |
| `source_not_queried` | `source_backfill` | `SRC:{source} AND ({base})` | 对应来源 |
| `query_syntax_or_truncation` | `syntax_check` | `"{title}"` | crossref |
| `unexplained` | `known_item_lookup` | `"{title}"` | crossref |

缺口对象里的形状：

```json
{
  "gap_id": "G1",
  "planned_query": "(\"tuning\" OR \"optical\") AND (perovskite OR nanocrystal)",
  "rewrite_template": "(\"{term1}\" OR \"{term2}\" OR \"{term3}\") AND (perovskite OR nanocrystal)",
  "rewrite": {
    "strategy": "query_term_expansion",
    "planned_query": "…",
    "source": "crossref",
    "basis_refs": ["REF006", "REF007"],
    "why": "用参考标题实词构造自由文本式，补同义词/术语表达",
    "executed": false,
    "executed_note": "仅生成改写式，未在本次快照中执行；不得计入命中"
  }
}
```

`checks.every_gap_has_planned_query` 必须为 `true`；`selfcheck.py` 会检查每条 gap 同时有 `planned_query`、`rewrite.strategy`、一致的 `rewrite.planned_query` 和 `executed=false`。

## 6. 不许做的事

- 不把“没检索到”写成“文献不存在”。
- 不把 `source_not_queried` 写成“该来源覆盖 0%”。
- 不把 `local_import_lag` 写成“数据库缺失”。
- 不把 `version_match` 计入遗漏；它计入分子，但要在 `gaps` 的 version 区域缺口里说明。
- 不把 `needs_review` 直接算命中；它不进分子，且让 `status=partial`。
- 不用“领域常识”补引用边或补缺失文献。
