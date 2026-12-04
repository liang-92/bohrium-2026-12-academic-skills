# NOTES — 01 文献知识图谱构建

## 设计取舍

1. **脚本只做确定性工作，语义交给 Agent**。`index/seed/align/pack/query` 都不生成实体或关系文本，避免"脚本编造节点"；同时用 `pack` 把契约与证据校验做成硬门槛。
2. **双绑定校验**：`paragraph_id` 必须存在，`quote` 必须是该段的连续子串（空白规范化后）。只校验"全文出现过"会放过跨段拼接与错绑，故按段校验。
3. **候选先行**：`seed` 的 6 类候选（缩写、指标、数据集、方法句、数值、局限/冲突）只是提示；SKILL.md 明确"候选不是节点"，防止模型凭词表补造。
4. **合并默认不合并**：`align` 只列同规范化 label 的跨篇对；`merge` 需定义/材料/条件三条同时一致，`merge` 后另一篇锚点进 `merged_from`，否则 `keep_separate` 写差异。
5. **冲突不压平**：相反结论保留两条边，`conflict_group` 强制成组；`selfcheck` 对"只有一条冲突边"直接报错。
6. **不假设 schema**：`index` 递归识别段落字典与来源字段，并在 `warnings` 里报告自建 ID、重复 ID、同名 source；`case.json` 的 `output_contract` 只作为字段清单读取，不硬编码字段名。

## 已知限制

1. 支持文本/JSON 与 PDF 材料；PDF 读取按 PyMuPDF → pdfplumber → `pdftotext -layout` 探测，三者都缺失时 `index` 直接报错，不静默产出空图；扫描页没有文字层时需先 OCR，本包不内置 OCR。
2. 段落 ID 若在材料里缺失，只能生成 `源-pNNN`，无法满足"组织方 JATS ID"的可核验性；此时状态应为 `partial` 并写明。
3. `align` 只按规范化 label 找候选，别名（不同写法同指）需模型在节点 `aliases` 中登记后才能被发现。
4. 关系类型选得对不对，脚本无法判断；`selfcheck` 只保证有证据、方向字段存在、端点存在。
5. 大材料（>200 段）需要分批写盘；一次 16384 token 的输出上限下，建议每批 10–15 段。

## 自测记录

环境：Windows 11，Python 3.13.18；JSON/Markdown 链路纯标准库，PDF 自测使用 PyMuPDF，无外网。

### 1) 示例索引

```
> python scripts/build_graph.py index --case examples/example-case/case.json --input-dir examples/example-case --out examples/example-case/paragraph-index.json
index: 8 paragraphs from 2 source(s); 0 warning(s)
```

### 2) 组包

```
> python scripts/build_graph.py pack --index examples/example-case/paragraph-index.json --draft examples/example-case/graph-draft.json --queries examples/query-records.json --case examples/example-case/case.json --out examples/example_result.json
pack: 22 nodes / 15 edges / 5 queries -> examples/example_result.json (truncated quotes: 0)
```

`--queries` 直接读取 `query_graph.py --save` 生成的 5 条真实查询（含 1 条无命中），避免手工粘贴。

### 3) 结果自检

```
> python scripts/selfcheck.py --result examples/example_result.json
ok: True
[PASS] top_fields / status_enum / example_flag
[PASS] graph_shape nodes=22 edges=15
[PASS] node_ids_unique / edge_ids_unique
[PASS] evidence_bound verified against paragraph index
[PASS] queries_count 5 queries (need >=3)
[PASS] merges_shape 4 entries
[PASS] conflict_groups 2 conflict edges in 1 groups
[PASS] coverage_consistent
[PASS] uncertainties_list / checks_object
[PASS] graph_linked orphan nodes: 0
stats: {"nodes":22,"edges":15,"node_types":7,"edge_types":7,"queries":5,"merges":4,"conflict_edges":2,"orphan_nodes":0,"edges_per_node":0.68}
```

### 4) 分支自测（8 个夹具）

```
> python scripts/selfcheck.py --selftest
[empty_material] expected ok=True got=True (0 error(s))
[missing_field] expected ok=False got=False (5 error(s))
[unknown_type] expected ok=False got=False (1 error(s))
[same_paragraph_multi_entity] expected ok=True got=True (0 error(s))
[nodes_only_claims_success] expected ok=False got=False (1 error(s))
[conflict_edges] expected ok=True got=True (0 error(s))
[paragraph_not_found] expected ok=False got=False (2 error(s))
[abbreviation_homonym] pairs=1 reason=shared_abbreviation_different_expansion keep_separate=keep_separate
selftest: all 8 fixtures behaved as expected
```

覆盖：空材料、缺字段、同段多实体、零边却报成功、冲突边、段落 ID 不存在、同缩写不同全称（EIS 双义）。

补充实测：`index` 对 `{ "P01": "正文…" }` 这类段号映射会保留 `P01` 为 `paragraph_id`，不会生成自建段号；对 JATS `<p id="...">` 同样优先保留原 ID。

### 5) 查询执行

| 查询 | 命中 |
|---|---|
| `Method>uses>Material` | 4（2 条边 + 2 个目标节点）|
| `Experiment>measures>Metric` | 2（1 条边 + 1 个节点）|
| keyword `blistering` | 4（2 节点 + 2 边）|
| node-type `Limitation` | 2（1 节点 + 1 条 limits 边）|

## 风险（提交前已知）

1. **官方材料结构未知**：`primary-material.json` 若把段落放在非常规键（如 `body_paragraphs` 的嵌套 HTML 字符串），`index` 可能识别不到；SKILL.md 已要求读 `warnings` 并在 0 段时降级，不会硬编造。概率：中；影响：段落缺失导致 `partial`。
2. **JATS 段 ID 缺失**：若官方只给纯文本，全部段落会变成 `synthetic_id`，可核验性下降（位置不是组织方 ID）；已在 `status_reason`/`uncertainties` 设计说明，但评分可能扣"可核验性"。概率：中低；影响：5 分维度中的定位分。
3. **实体类型判定主观**：不同评审对 `Method` vs `Model`、`Claim` vs `Finding` 的口径可能不同；schema 给了判定条件与反例，但无法完全消除歧义。概率：中；影响：类型正确性。
4. **合并判定依赖模型**：`align` 只按 label 找候选，真正的"同物不同名"（如 `EIS` vs `electrochemical impedance spectroscopy`）需模型主动识别；若漏掉，会表现为重复节点。已在示例中演示 merge 写法，但官方案例是否命中不可预知。
5. **64 次预算**：两篇长论文 + 全部节点/边 + 3 查询，按 SKILL 的分批策略约需 8–12 次请求，余量充足；若模型不按批写盘，仍可能被单次 16384 token 截断。

## 与 A/B 对照的可验证点

- 证据绑定率：节点/边中"`quote` 是对应段子串"的比例（本 Skill 100%，基础 Agent 通常无此字段）。
- 查询可执行率：`queries[]` 中 hits 全部指向真实 id 的比例。
- 跨篇误合并数：`merges[]` 中 `merge` 但材料/条件不一致的条数（目标 0）。
- 冲突保留数：`conflict_group` 组数与组内边数。

## 增量优化（第二轮）

1. `index` 现在能拆 JATS/HTML 全文：`<p id="...">` 逐段成条，长纯文本按空行/句号切成 ≤1200 字，避免整篇被当成 1 段。
2. `index` 的 `sources` 改为按实际记录重建，内部 `source_id=primary` 但文件名不含 primary 时也能正确统计来源。
3. `align` 新增 `fuzzy_pairs`：包含关系、词元重叠、缩写首字母（如 EIS ↔ electrochemical impedance spectroscopy），仍默认 `keep_separate`，只作候选。
4. `coverage` 新增 `paragraphs {total,covered,uncovered}`，能看出哪些段没有被任何节点/边锚定。
5. `pack --queries` 可直接并入 `query_graph.py --save` 的记录，避免“跑过查询但结果里 0 条”。

实测：

```text
JATS 夹具：2 paragraphs from 1 source(s)，段落 ID 为 PRI-P01/PRI-P02
示例 coverage.paragraphs：total 8 / covered 8 / uncovered 0
pack 示例：22 nodes / 15 edges / 5 queries
selfcheck --result：ok True；selfcheck --selftest：7/7
```

## 增量优化（第三轮）

1. **同缩写双义检测**：`align` 新增 `abbreviation_pairs`，从原文抓 `全称 (缩写)` 定义句跨篇归组。同缩写 + 不同全称判 `shared_abbreviation_different_expansion`（默认 `keep_separate`，附两篇锚点）；同缩写 + 同全称才给合并提示。实测 EIS 双义（电化学阻抗谱 / 电子碰撞谱）被正确识别为 1 对、`keep_separate`。
2. **缺口清单**：`coverage.paragraphs` 增加 `uncovered_paragraphs[]`（`source_id`/`paragraph_id`/`section`/首句），`selfcheck` 会校验清单与实际缺口集合一致，不再只给一个数字。
3. **增量更新可执行**：`pack --base result-v1.json` 按 `(type,label,source_id,paragraph_id)` 沿用旧节点 `id` 并标 `carried_over`，边端点自动重映射，合并后重号直接报错。示例自测 22/22 节点沿用原编号。
4. **可读图导出**：`build_graph.py export` 输出 `graph.mmd`（Mermaid）+ `graph.nodes.csv` / `graph.edges.csv`（UTF-8 BOM）。任务书“能导出可读的图谱文件”现在有对应命令。
5. **段号键映射**：`index` 识别 `{"P01": "正文…"}` / `{"PR-P01": …}` 这类映射，保留原段号为 `paragraph_id`；同时排除 `sha256` 这类哈希键，避免把摘要值当段落。
6. **缩写定义裁剪**：`trim_full_form()` 去掉定义句里的动词/介词前缀（`was measured by …`），`full_form` 只留术语本身，避免把整句当实体名。

实测：

```text
align：1 exact + 0 fuzzy + 0 abbreviation（示例本身无跨篇同缩写）
缩写夹具：pairs=1 reason=shared_abbreviation_different_expansion keep_separate
段号映射夹具：2 paragraphs，P01/P02 保留
JATS 夹具：2 paragraphs，PRI-P01/PRI-P02 保留
pack --base：carried 20 of 20，id 仍为 n-p1…
export：22 node(s), 15 edge(s) -> graph.mmd + 2 CSV
selfcheck：ok True；selftest 8/8
```

## 增量优化（第四轮：自查修复）

1. **零边不得报成功**：`validate_result` 增加「`status=success` 必须有 ≥1 条边」；只有实体没有关系时只能写 `partial`。新增夹具 `nodes_only_claims_success`，`same_paragraph_multi_entity` 同步改成 `partial`（更诚实）。
2. **重复段号去歧义**：`index` 把同源同 ID 的第二条改成 `P1#2` 并写 `duplicate_of` 与原 ID，warning 列出改写结果；`coverage.paragraphs` 的 `total/covered/uncovered` 不再因重复计数而破坏恒等式。实测两条同 `P1` 的段落 → `['P1','P1#2']` + 1 条 warning。
3. **Mermaid 标签转义**：`_mm()` 现在把 `[ ] { } | " < >` 全部替换为空格，节点名里带方括号/花括号也不会破坏 `.mmd` 语法。
4. **示例标记与自检同源**：`pack` 的 `--out` 落在 `examples/` 下会自动写 `"EXAMPLE": true`（与 `selfcheck` 的判定同一函数），正式目录不写；只有在正式目录硬要留示例时才用 `--example`。修复了「按文档重跑示例却因缺 EXAMPLE 被判失败」的问题。
5. **自动编号防撞**：draft 里缺 `id` 的节点/边改用「取下一个未占用编号」而不是固定 `n%04d`，与 `--base` 沿用的旧编号不会撞车；实测已有 `n0001` 时新节点拿到 `n0002`，边引用正常解析。

实测（第四轮）：

```text
同段号夹具：P1 / P1#2，warning: duplicate paragraph ids disambiguated
_mm 转义：'weird [label] {x} | y "q" <t>' -> 'weird label x y q t'
pack 示例（examples/ 路径）：EXAMPLE=true，selfcheck exit 0
pack 正式路径：无 EXAMPLE 字段，selfcheck exit 0
pack --base：22/22 沿用编号，selfcheck exit 0
query --save：输出 1 条记录，可被 pack --queries 直接吃
selftest：8/8
```

## 增量优化（第五轮：按题面收口）

1. **类型词表闭合**：`references/entity-relation-schema.md` 收敛到题面要求的 12 类实体 / 10 类关系（删 `Author`、`part_of`、`addresses`；`extends`/`measured_on` 分别用 `derived_from`/`measures` 表达并在 schema 里给了对应表，补登记示例实际用到的 `inhibits`）；`common.py` 新增 `ENTITY_TYPES`/`RELATION_TYPES`，`validate_result` 对越界 `type` 直接报错，新增夹具 `unknown_type`。此前 13 类实体、11 类关系超出题面上限，且 `inhibits` 是"用了没登记"。
2. **图连通性检查**：`validate_result` 新增 `graph_linked`（无孤立节点）与 `stats.orphan_nodes` / `stats.edges_per_node`，自检表里单列一行，堵住"节点一堆、边没几条"的空图。
3. **示例按证据门槛重做**：删掉引句撑不起 `corrosion protection` 的 `Problem` 节点（原 `n-p1`），改用同段原文可证的 `Material` 节点 `n-p9`（AA2024 aluminium panels）+ `e-p13 evaluates`；现为 22 节点 / 15 边，7 类实体 / 7 类关系，孤立点 0。
4. **评分点对照表**：`SKILL.md` 第 7 节逐条把题面要求映射到字段/脚本/自查命令，评审不用读实现也能核。
5. **补上结果段、拆开错配边**：PRI-P03 原先没有任何节点，现补 `Finding` `n-p10`（barrier resistance 2.0→1.2 GPa cm）与 `n-p11`（80 wt% 锌粉使腐蚀起始延后约 300 h）；PRI-P01 的 1.2 GPa cm 数值原本挂在"no blistering"节点上（引句与节点不符），现拆出 `n-p12` + `e-p16 reports_value_of`，并删掉错配的 `e-p4`；`e-p2 evaluates` 的引句换成明确含 evaluate 的整句；`e-s4 reports` 的来源从 EIS 实验改为新增的 `Experiment n-s11`（salt-spray 480 h, Q235），引句同步换成含盐雾条件的整句。`coverage.paragraphs` 8/8、`uncovered_paragraphs` 为空，边/点密度 0.68。

实测（第五轮）：

```text
unknown_type 夹具：1 error（Concept not in schema）
graph_linked：orphan nodes 0，edges_per_node 0.68
pack：22 nodes / 15 edges / 5 queries，EXAMPLE=true
selfcheck：ok True；selftest 8/8
```

## 增量优化（第六轮：按预审建议）

1. **合并账本硬校验**：`build_graph.py pack` 不再只查 shape——`merges[]` 每条 `decision` 必须是 `merge/keep_separate`，`basis` 非空，`conflict` 已归类；任一不满足直接 exit 2，不写结果。实测把第一条 `basis` 改空 → `problem: merges[0]: basis is empty`。
2. **单入口**：新增 `scripts/run_all.py`，一条命令跑 index → align → pack → export，`--base` 可透传；示例一条命令重建 `example_result.json` 与 `graph.*`。
3. **机制可跑证据**：`SKILL.md` 第 6 节补三条可复制命令（`run_all`、`selfcheck`、`selftest`）与预期输出，评审不用读实现也能复现。
4. **三篇同名反例**：新增 `examples/three-way-align/`——A/B/C 同名 `zinc-rich epoxy primer`，A/C 同基材同锌含量可 `merge`，A/B、B/C 因基材与含量不同必须 `keep_separate`；`align` 只给一组候选，决定写在 `merges[]`，证明“同名 ≠ 合并”。
5. **图表计数与文档**：示例为 22 节点 / 15 边 / 5 查询，`coverage.paragraphs` 8/8，`graph_linked` orphan 0。

实测（第六轮）：

```text
run_all：index→align→pack→export 全 0，pack 22 nodes / 15 edges / 5 queries
merges 空 basis：pack exit 2，draft 不落盘
three-way-align：3 paragraphs，align 1 exact candidate group，merges 1 merge / 2 keep_separate
selfcheck：ok True；selftest 8/8
```

## 增量优化（第七轮：契约收口）

1. **边方向成为必填**：`common.EDGE_REQUIRED` 加入 `direction`，`pack` 与 `selfcheck` 对缺方向的边直接判错；示例 15 条边全部是 `method->material`、`experiment->method` 这类可核对方向。输出规范同步改为“必填”。
2. **合并账本第二道校验**：`selfcheck` 也检查 `merges[].conflict` 非空，不再只依赖 `pack` 时的那一次校验。
3. **覆盖率两层校验**：除 `entity_types/relation_types` 外，新增 `coverage.totals` 必须等于图内节点/边数；`coverage.paragraphs` 即使没有索引也必须是完整 `total/covered/uncovered` 对象，防止“没传索引就不报覆盖率”。
4. **查询补到 5 条**：新增 `Method>uses>Dataset` 无命中查询，保留空 `hits` 与“材料可能未报告”的 `answer`，证明无结果时没有伪造路径；`queries_count` 5/5 通过。
5. **文档对齐**：查询模板第 8 条从 schema 里不存在的 `measured_by` 改为合法的 `Experiment>reports>Finding>reports_value_of>Metric` 两跳链；SKILL 预算表从“3 条查询”改为“5 条查询（含 1 条无命中）”。

实测（第七轮）：

```text
pack：22 nodes / 15 edges / 5 queries，exit 0
selfcheck：ok True，queries_count 5，coverage_totals 22/15，coverage_paragraphs 8/8
selftest：8/8；run_all：index→align→pack→export 全 0
```

## 增量优化（第八轮：PDF 整链）

1. **PDF 材料进包**：新增 `examples/pdf-case/`，两个合成 PDF（`primary-material.pdf`、`secondary-material.pdf`），各 2 页、每页 2 个正文块；`index` 输出 8 段，每段带 `page`/`pages`。
2. **PDF 取块**：`build_graph.py` 新增 `read_pdf`/`pdf_units`，优先 PyMuPDF `get_text("blocks")`，其次 pdfplumber，最后 poppler `pdftotext -layout`；没有引擎直接报错，不静默产出空图。`case_files` 同时发现 `.pdf` 材料。
3. **整链跑通**：`run_all --case examples/pdf-case/case.json --input-dir examples/pdf-case --draft ... --queries ...` 全 0；`pack` 22 nodes / 15 edges / 5 queries；`selfcheck` ok。
4. **页码断言**：新增 `scripts/pdf_check.py`，检查两个 PDF、各 2 页、8 个段落的 `page` 顺序，以及所有节点/边 `paragraph_id` 都能回到 PDF 索引；输出 `pdf_check: OK 2 PDFs / 2 pages each / 8 paragraphs / 22 nodes / 15 edges`。
5. **文档同步**：README 的输入表/脚本表/限制、SKILL 的适用边界/Step 1/Step 8/评分点对照、examples/README 均增加 PDF 路径与断言命令。

实测（第八轮）：

```text
index：8 paragraphs from 2 source(s)，pdf_engine=pymupdf，pages=2
pack：22 nodes / 15 edges / 5 queries，exit 0
selfcheck：ok True；pdf_check：OK 2 PDFs / 2 pages each / 8 paragraphs / 22 nodes / 15 edges
run_all（PDF 案例）：index→align→pack→export 全 0
```

## 增量优化（第九轮：覆盖审计与双栏阅读）

1. **PDF 双栏阅读顺序**：`build_graph.py read_pdf` 增加 `order_blocks()`；PyMuPDF 按块 bbox 识别左右栏，以全宽块（标题/跨栏表/分隔标题）切分横向 band，band 内先左栏后右栏。单栏页仍走原来的 `(y,x)` 顺序，现有 PDF 示例 8 段顺序不变。用 1 页 3+3 块的双栏探针实测，输出由“左1/右1/左2/右2”交错变为“标题/左1/左2/左3/右1/右2/右3”。
2. **覆盖量化**：新增 `scripts/coverage_audit.py`，读 `result.json`（可选 `--index`）输出实体/关系 active/expected、段落覆盖、引句绑定率、来源平衡、查询执行/命中、合并 `basis` 计数；`--strict` 只因未绑定引句或漏段失败，不因“材料没出现某类型”失败。主示例实测 `7/12 entity types, 7/10 relation types`、段落 8/8、引句 37/37、查询 5/5（4 条有命中）、合并 4/4 有 basis。
3. **覆盖口径文档**：新增 `references/coverage-matrix.md`，按 12 类实体/10 类关系逐类列示例节点/边、判定边界与“为什么没有硬凑 Dataset/Claim/Model/Task/Lab”；明确 `7/12` 是材料未出现，不是脚本漏抽。
4. **A/B 口径补召回**：README 的 A/B 段增加节点/边键定义、节点/边召回率与精确率公式、证据绑定率、方向正确率、错误合并数、查询可执行率，以及“没有金标准时不写预计召回”的边界。
5. **测试**：`selfcheck` 主/PDF 均 exit 0，`selftest` 8/8，`pdf_check` OK，`coverage_audit` 主/PDF 均 exit 0；`run_all` 最后自动跑一次 `coverage_audit`，不因材料缺少某类实体而失败；双栏探针只用于临时验证，不进包。

实测（第九轮）：

```text
01 main：22 nodes / 15 edges / 5 queries；coverage_audit 7/12 + 7/10，quote 37/37
01 PDF：8 paragraphs，pack 22/15/5，pdf_check OK；双栏探针顺序正确
```

## 增量优化（第十轮：期望断言与双栏夹具）

1. **双栏 PDF 进包**：新增 `examples/two-column-case/paper.pdf`（2 页、12 段）与 `case.json`/`paragraph-index.json`；全宽标题切 band，左栏 `p002-p004` 先于右栏 `p005-p007`，第 2 页同样左先于右。
2. **阅读顺序断言**：`pdf_check.py` 增加 `--order` 模式，按 `paragraph_id` 完全匹配才 exit 0；原 `--index + --result` 模式保留，主 PDF 示例仍报 `OK 2 PDFs / 2 pages each / 8 paragraphs / 22 nodes / 15 edges`。
3. **合并决策断言**：`examples/three-way-align/expected.json` 写明 3 条、1 merge / 2 keep；`coverage_audit.py --expected` 逐对比较 `a/b/decision`，并检查每条 `basis` 非空；`three-way-align/example_result.json` 用 `pack` 从 draft 生成，不手工编结果。
4. **PDF 输入替换说明**：`examples/pdf-case/README.md` 补 5 步“换成自己的 PDF”字段说明，明确 `paragraph_id`、`quote`、`page` 与双栏/扫描页边界。

实测（第十轮）：

```text
two-column：index 12 paragraphs；pdf_check --order OK reading order (12 paragraphs, 1 source)
three-way：pack 3 nodes / 0 edges；coverage_audit --expected expected merges OK
```

## 交付统计（打包时）

- 文本文件 49 个，合计约 379.9 KB，最大单文件约 51.8 KB（`scripts/build_graph.py`）。
- 满足 ≤50 个文本文件、单文件 ≤500KB、合计 ≤2MB；无符号链接。
