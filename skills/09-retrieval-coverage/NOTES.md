# 自测记录与已知风险

## 本轮修复（按评审建议）

1. `coverage.py` 的 gap 证据分家：`quote` 只放原文/元数据里的可回查片段，检索式、日志串改放 `evidence_note`。时间窗与来源缺失两处原先拿 `query_string` 当引句，已改为引标题、把检索式放 note；示例重生成后 gaps=7、引句全为文献标题，自检通过。
2. 示例结果补 `EXAMPLE=true`，避免与正式产出混淆。
3. 第三轮：`classify_miss` 增加“命中未入库”独立规则——响应 DOI 命中但不在 `import_state.imported_dois` 时直接归 `local_import_lag`，不再只靠 pending 日志推断；`gap-taxonomy.md` 增补 gap_type × 判定条件 × 示例表；新增 `scripts/selftest.py`，用合成状态断言该规则及“导入后不再命中”。

## 第四轮自审（契约与可移植性）

- `provenance.input_root` 不再写绝对主目录：有相对路径就写相对路径，跨盘/跨目录则写 basename；新增 `selfcheck` 断言，绝对路径直接报错。
- `supplement_plan` 的 DOI-only 分支补齐 `planned_query` / `purpose` / `note` / `related_gap`；`result.supplement_plan` 同步导出 `cause`、`note`、`executed_note`，不再出现契约字段缺失。正常计划的 `purpose` 与 `note` 也补齐，便于执行者直接复制检索式。
- “命中未入库”规则把 `import_state.pool_dois` 纳入响应 DOI 集合，避免规则因 `records` 先被匹配过滤而永远不可达；仍以 `imported_dois` 集合差为准，不改用日志推断。
- `queries` 顶层视图剥离 `_has_response` 等内部字段；`selfcheck` 新增内部字段与 provenance 绝对路径检查。
- `selfcheck.py --input <输入目录>` 新增引句回查：把 `evidence[]` 与 `gaps[].evidence[]` 的 `quote` 去空白后在输入 JSON/MD/TXT 里查找，找不到直接 FAIL；已用故意篡改的 `NOT_IN_INPUT` 验证失败路径，示例的 30 条引句全部命中。
- 示例增加第 3 轮零新增命中的检索式（Q10），验证 `iterations[2].decision=stop` 与边际收益递减；示例仍为 `success`、24 refs、19 records、7 gaps、覆盖率 0.6957，`result.json` 约 90KB。
- 用空输入、只有参考集、无参考集、DOI-only、单来源零命中五组临时案例跑过 `run.py + selfcheck`，均可正常落盘并给出状态；示例仍为 `success` / 24 refs / 19 records / 7 gaps / 0.6957。

## 第五轮（第 3 轮复测建议）

- 证据对象增加 `type`：`type=quote` 才带 `quote`；时间窗等派生统计单列为 `type=derived` + `evidence_note`，不带 `quote`，避免“统计串混在引句里”。`normalize_evidence` 统一落地，`selfcheck` 与 `selftest` 均断言该约束；示例证据为 30 条 quote + 2 条 derived。
- `gap-report.md` 对派生证据单独标注“派生证据”，不再打印空引句。
- `GITHUB_URL.txt` 只保留一行仓库子目录地址，去掉第二行 `SKILL.md`，避免粘到浏览器变成 404。
- 示例仍为 24 refs / 19 records / 10 queries / 3 iterations / 7 gaps / 0.6957；`result.json` 约 90KB。

## 第六轮（第 3 轮复测建议：规模、改写式）

- 示例扩到 50 refs / 40 records / 11 queries（新增 Q11 的 21 条独立记录，REF025–REF045 全部有独立 DOI/标题；不是复制同一记录凑数）。新增 REF046–REF050 分别落在字段范围、时间窗、中文/德文语言、检索词缺口，时间窗计数 3、语言计数 3。
- 扩后仍为 `status=success`：参考集 50 条（49 条可匹配）、命中 37 条，覆盖率 37/49=0.7551，严格 37/50=0.74，缺口 8 组；`result.json` 约 150KB，仍低于单文件上限。
- 每条 gap 增加 `planned_query`、`rewrite_template`、`rewrite{strategy, source, basis_refs, why, executed=false}`；`format-contract`、`gap-taxonomy`、`output-schema`、`SKILL` 同步。`selfcheck` 与 `selftest` 断言每条 gap 都有改写式且未执行。

## 环境

Windows 11 + PowerShell 7.6.4，Python 3.13.18，仅标准库；评测环境为 Linux 时脚本路径按 `os.path.dirname(__file__)` 解析，不依赖当前工作目录。

## 自测 1：示例全流程

```bash
python scripts/make_example.py --out examples/example_case --run
python scripts/run.py --input examples/example_case --out <tmp>/ex09
```

输出：参考集 50 条（49 条可匹配）、记录 40 条、检索式 11 条（3 轮），覆盖率 37/49 = 0.7551，严格口径 37/50 = 0.74，缺口 8 组，`status=success`；第 3 轮边际收益为 0，`iterations[2].decision=stop`。`result.json` 约 150KB（紧凑 JSON；顶层保留完整字段，`result` 只放轻量封装，内部规范化字段不再重复输出）。

## 自测 2：selfcheck

```bash
python scripts/selfcheck.py --result examples/example_result.json --input examples/example_case
# 自检通过：status=success，refs=50，records=40，gaps=8，0 项告警

python scripts/selfcheck.py --result <tmp>/ex09/result.json --dir <tmp>/ex09
# 自检通过，同时校验 7 个派生文件存在且非空
```

## 自测 3：确定性

用 `PYTHONHASHSEED=0/1/2/12345` 各跑一次，去掉 `run.seconds` 后对 `result.json` 取 SHA-256：四次一致。说明记录顺序、缺口分组、稳定 ID 不依赖集合迭代顺序。

## 自测 4：契约回填

把 `case.json` 的 `output_contract.required_fields` 换成 11 个不存在的字段名后重跑：11 个字段全部非空，`field_status` 记录 11 条映射（`alias:report` / `builtin`），`result.json` 与 7 个派生文件齐备。

## 自测 5：降级路径

| 输入 | status | status_reason 摘要 |
| --- | --- | --- |
| 空目录 | `refused` | 没有检索式、检索结果或参考集 |
| 只有参考集 | `cannot_determine` | 只有参考集，没有检索式或检索结果，无法计算覆盖率 |
| 只有一条检索结果、没有参考集 | `cannot_determine` | 没有参考集/种子文献参考文献，覆盖率没有分母 |
| 只有检索式、没有响应 | `partial` | 覆盖率 0，3 个来源无响应，缺口逐条归因 |
| 嵌套未知结构（`case.json` 的 `data.search` 下） | `partial` | 识别出 1 条检索式、2 条记录、2 条参考，覆盖率 1.0；缺 publisher/europepmc 响应 |

五种情况都没有退化成“用检索结果当分母”。

## 自测 6：分支覆盖（示例内）

- 空命中检索式：`Q6` 返回 0 条，矩阵 `reported_hits=0`、`binding=reported_only`。
- 同 DOI 年份冲突：`REF003` 在 Crossref 记 2014、EuropePMC 记 2015，合并后 `conflict_fields.year.values=[2014,2015]`，`quality.verification=conflict`。
- 引用图孤立节点：`X34` 无任何边，进入 `isolated`。
- 仅出版社命中：`REF020` 只出现在 `publisher_q9`，产生 `publisher_only` 区域缺口。
- 版本差异：`REF023` 预印本 DOI 与正式版 DOI 不同，`match_status=version_match`，产生 `version` 区域缺口。
- 本地导入时差：`REF024` 在 `pending_dois`，归因 `local_import_lag`，不记为数据库缺失。
- 语言缺口：中文参考 `REF016` 归因 `language`。
- 元数据缺口：无 DOI 且标题仅 2 个实词的 `REF017` 归因 `metadata_missing`，同时被排除出可匹配分母。
- 时间窗：2023/2024 的 `REF015` / `REF021` 归因 `time_window`。
- 检索词缺口：阴离子交换主题的 `REF006` / `REF007` / `REF022` 归因 `query_term_gap`。

## 自测 7：响应绑定与未执行检索式

构造 `queries.json`（Q1 不写 source，Q2 写 crossref）+ `crossref_q1.json`（Crossref `message.items`，不含 query_id）+ `reference_set.json`：

- Q1 从文件名补出 `source=crossref`，从 `message.total-results` 补出 `hits=1`，记录按文件名 Q1 绑定，矩阵 `binding=query_id`。
- Q2 无响应，`executed=false` 且带 `executed_note`；与 Q2 词覆盖更高的参考记录归因 `query_not_executed`，不再误判成 `query_term_gap`。
- 无 europepmc/publisher 响应时，`by_source` 的对应 `value=null` 且 `available=false`，报告写“未检索（无响应）”，不写 0%。

## 自测 8：引句可回查

`examples/example_result.json` 中 `coverage.gaps[].evidence[].quote` 已改为只收原始标题、检索式、DOI、状态值或来源名；`doi=None, title_tokens=2`、`ref_doi=… matched_doi=…`、`no response in snapshot` 等运行日志全部移到 `note`。`_excerpt` 截断时不加省略号，保证引句仍是原文连续子串。

## 自测 9：输入形态与体积

- `case.json` 的 `queries` / `records` / `reference_set` / `documents` 为 `{id: object}` 或 `{id: [object]}`：均能读取。
- `responses` 为 `{Q1: {...}}`、`{crossref_q1: {...}}`、`{Q1-R2: {...}}`：qid 归一、轮次可推断。
- 出版社 HTML `<meta name="citation_*">`、`queries.csv`、`records.csv`、`reference_set.csv`：均能读取。
- `--input` 直接指向单个 `case.json`：可运行。
- `result.json` 先由 206KB 压到约 90KB（紧凑 JSON、裁剪内部字段、`result` 轻量封装）；第六轮扩到 50 条参考/40 条记录后约 150KB，仍低于单文件上限；当前文件数低于 50。

## 已修缺陷（本轮实测发现）

1. **参考编号冲突会死循环**：`dedupe.py` 重新编号时写成 `while rid in used: rid = base + "b"`，一旦 `base+"b"` 也被占用就永远不改值。现已改为 `b → b2 → b3` 递增，必收敛。触发条件很常见：多个来源文件各自带 `REF001` 这类同号记录。
2. **输入目录里的旧结果会被当成材料**：`harvest()` 原来收所有 `.json/.csv`，把上一轮的 `result.json` / `example_result.json` 也读进来，参考集从 24 条虚增到 166 条、覆盖率被算歪。现跳过 `result.json`、`example_result.json`、`run.json`、`selfcheck.json` 等产物文件，以及 `output/`、`out/`、`work/` 目录。
3. **引用图输出不稳定**：`refgraph.py` 的邻接表用 `set`，遍历顺序随 `PYTHONHASHSEED` 变，`bridges` 顺序与目标编号每次都不同。现改为排序后的列表，重复跑与换种子逐字节一致（md5 稳定）。

## 已知风险

1. 来源靠文件名、响应键与前缀推断（`crossref_*`、`europepmc_*`、`publisher_*`）。若案例用完全无前缀的文件名且记录不带 `source`，记录会归到 `unknown`，来源维度的覆盖分析会变粗，但不会伪造来源。
2. 标题近似匹配依赖实词与年份。中文或非拉丁标题的近似能力弱于英文，可能多报 `not_found`；此时应看 `needs_review` 与 `language` 缺口，而不是直接下结论。
3. `query_term_gap` / `field_scope_narrow` 基于检索式文本与参考标题的词重合；同义改写多时会偏保守，落到 `unexplained` 并把状态降为 `partial`。
4. 真实案例若响应既无 `query_id`、文件名也无 `q\d` 线索，且同来源又有多条检索式，矩阵仍可能出现 `binding=unresolved`；此时只把报告命中数用于矩阵，不计入分子，并写入 `uncertainties`。
5. 不联网、不调用数据库，输入必须已包含检索结果；PDF 只登记为种子文献，不做全文阅读。
6. `publisher_only` 依赖 `publisher_venues` 或“记录只出现在 publisher 来源”；两者都没有时只能记为 `unexplained`。

## 示例声明

`examples/` 下所有文献、DOI、检索式与来源响应均为构造数据（`case.json` 中 `EXAMPLE: true`，DOI 以 `10.0000/` 开头），用于演示接口与完整流程，不代表真实检索结果，也不得当作正式案例答案。


