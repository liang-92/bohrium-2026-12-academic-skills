# 输入适配与排障

本题的真实案例字段名没有公开样例，`run.py` 采用“按结构识别 + 分区兜底”，不依赖固定文件名。本文件说明识别规则、常见形状与排障方法。

## 1. 扫描顺序

1. 先读 `/input/case.json`，按语义键提取 `queries` / `records` / `reference_set` / `documents` / `citation_graph` / `import_state` / `output_contract`；`--input` 也可以直接指向单个 `case.json`。
2. 再递归扫描 `/input` 下所有 `.json` / `.csv` / `.tsv` / `.html` / `.htm` / `.xml`，按路径与字段形状补充识别。
3. `.pdf` 只登记为 `seed_document` 节点，不解析正文；`task.md` / `README` 不登记为文献。
4. 无法识别的结构写入 `run.harvest.notes`，不静默丢弃。

## 2. 结构识别规则

| 目标 | 规则 | 备注 |
| --- | --- | --- |
| 检索式 | 含 `query_string` / `queryString` / `query` / `q` / `string` / `term` / `expression`，且不含 `doi` / `title` | 含 `message` / `resultList` / 记录列表的外包层不算 |
| 检索记录 | 有标题（`title` / `Title` / `title_list`）+ 任一标识（`doi` / `pmid` / `id` / `year` / `issued` / `authors`），或只有 DOI | 列表元素 ≥60% 符合才当作记录列表；DOI-only 记录也采集 |
| 参考记录 | 路径/键名含 `reference` / `bibliography` / `citation` / `seed` / `known` / `gold` / `target` | 也支持 `case.json` 的 `reference_set` / `seed_set` / `known_set` |
| 种子文献 | 列表元素含 `references` / `bibliography` / `cited_references` / `refs` | 其 `references` 并入参考集并记 `cited_by` |
| 引用图 | 含 `nodes` + `edges` / `links` | 也支持 `citation_graph.json` 文件 |
| 导入状态 | 键名含 `imported` / `indexed` / `pending` / `queue` / `last_sync` | 也支持 `import_state.json` / `sync.json` |

## 3. 常见响应形状

Crossref：

```json
{"query_id": "Q1", "query": "…", "message": {"total-results": 7, "items": [{"DOI": "…", "title": ["…"], "issued": {"date-parts": [[2020]]}}]}}
```

EuropePMC：

```json
{"query_id": "Q3", "query": "…", "resultList": {"result": [{"doi": "…", "title": "…", "pubYear": "2020", "authorString": "Smith J, …"}]}}
```

出版社：

```json
{"query_id": "Q9", "query": "…", "records": [{"doi": "…", "title": "…", "authors": ["Smith J"], "year": 2020, "journal": "…"}]}
```

无外包层的列表（`crossref_q1.json` 直接是数组）也支持：按文件名推断来源，按列表元素识别记录。

`case.json` 内嵌响应也支持：

```json
{"responses": {"Q1": {"message": {"items": []}}, "crossref_q2": {"resultList": {"result": []}}}}
```

`queries` / `records` / `reference_set` / `documents` 既可以是数组，也可以是 `{id: object}` 或 `{id: [objects]}`。`responses` 顶层可直接放单条记录（含 `doi` / `title`），也可以按 `Q1`、`crossref_q1`、`Q1-R2` 绑定轮次。

出版社 HTML/XML 默认按 `<meta name="citation_title">`、`citation_doi`、`citation_publication_date`、`citation_author`、`dc.*`、`og:title` 抽取一条记录；没有 DOI/作者/日期等书目信号时跳过，不把页面标题当文献。

## 4. 检索式与记录的绑定

优先级：

1. 记录或响应外包层的 `query_id` / `queryId` / `qid`；嵌套键 `{Q1: {...}}`、`{crossref_q1: {...}}`、`{Q1-R2: {...}}` 会先归一成 `Q1` / `Q1-R2`。
2. 记录自带的 `found_by` / `queries`。
3. 同一来源只有一个检索式时，把该来源的未绑定记录归给它（`binding=single-query-source`）。
4. 仍无法绑定：矩阵记 `binding=reported_only`（有报告命中数但无明细）或 `unresolved`，不硬塞给某条检索式。

排障：如果 `matrix.cells[].bound_records=0` 但 `reported_hits>0`，先看响应文件是否缺 `query_id`；再看同来源是否有多条检索式。不要为了“好看”把记录平均分配。

轮次从 `iteration` / `round` / `stage` / `batch`、路径 `rounds[1]` 或 qid 后缀 `-R2` 推断；输出前归一成从 1 开始的连续编号，避免“只有第 2 轮”导致契约检查失败。

## 5. 导入状态

支持两种形态：

```json
{"last_sync": "2026-11-18T09:00:00Z", "imported_dois": ["10.…"], "pending_dois": ["10.…"]}
```

```json
{"last_sync": "…", "records": [{"doi": "10.…", "status": "imported"}, {"doi": "10.…", "status": "pending"}]}
```

也支持 `imported` / `indexed` / `in_index` 与 `pending` / `queue` / `not_imported` 作为键名；`records` / `entries` / `items` 可以是列表，也可以是 `{doi: status}` 或 `{doi: {"status": "imported"}}`。`run.py` 会把所有记录 DOI 汇总成 `pool_dois`，用于区分“在响应池但本地未导入”和“根本不在池里”。

排障：如果所有遗漏都落到 `unexplained`，先检查导入状态是否被识别（`run.import_state.imported` 是否 >0）。若输入没有导入状态，`local_import_lag` 不会触发，这是预期行为。

## 6. 引用图映射

- 输入图节点可以只有 `id`，也可以带 `doi` / `title` / `label`。
- `run.py` 先按 DOI 映射到参考节点，再按规范化标题映射；映射不上但被边引用的节点，保留为 `graph_node`，计入 `external_records`，不丢弃。
- 节点 id 别名（如 `N-REF001`）会被记录并在边解析时复用，避免同一节点出现两次。
- 文档节点用 `documents.json` 的 `id` 或 `DOC1..DOCn`；`doc → ref` 边来自该文档的 `references`。

排障：如果 `graph.stats.node_count` 明显大于“参考数 + 文档数 + 少量外部节点”，检查输入图节点是否既没有 DOI 也没有可映射标题；这类节点会各建一个 `X…` 节点。

## 7. CSV/TSV

按表头映射：`doi` / `DOI`、`title` / `Title`、`year` / `pubYear`、`source` / `database`、`query_id` / `qid`。`queries.csv` 还会读 `query` / `source` / `executed` / `hits`；`.tsv` 按 Tab 分隔。映射不上的列保留原样，不参与判定。

## 8. 常见失败与处置

| 现象 | 可能原因 | 处置 |
| --- | --- | --- |
| `status=refused`，queries/records 都空 | 输入只有 PDF 或 task.md；或 JSON 结构完全陌生 | 看 `run.harvest.notes`；在 `scan` 加识别规则，不改判定逻辑 |
| `status=cannot_determine`，seed_set 空 | 没有参考集，或参考集在未知键名下 | 检查 `reference_set` / `known_set` / 文档 `references` |
| 覆盖率 0，records 很多 | 记录没有标题也没有 DOI，未被识别；或来源字段缺失 | 检查 `looks_record` 的标题/DOI 入口；补 `title` / `doi` / `source` 映射 |
| 所有记录 `source=unknown` | 文件名没有来源前缀，记录也没有 `source` | 在 `norm_source` 加别名，或在响应外包层写 `source` |
| 缺口全是 `unexplained` | 检索式与标题词表差异大，或参考集语言非英文 | 看 `gaps[].detail` 与 `evidence`；补同义词/语言规则 |
| `selfcheck` 报 `checks.xxx=false` | 结果自相矛盾 | 按报错修数据或逻辑，不要改 selfcheck 绕过 |
