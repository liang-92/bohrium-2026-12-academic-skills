# lit-knowledge-graph — 使用说明

## 这是什么

一个可被 Agent 加载的文献知识图谱 Skill：从两篇（或多篇）论文材料抽取实体与带类型关系，每个节点/边绑定 `source_id + paragraph_id + quote`，支持合并决策留痕、冲突边分组与真实可执行查询。

核心文本/JSON 路径纯 Python 标准库，无网络依赖；PDF 输入按可用性调用 PyMuPDF、pdfplumber 或 poppler `pdftotext -layout`，三者都没有时明确报错，不会静默产出空图。

## 安装

把整个目录放到（或软链到）Agent 的 Skill 搜索路径。评测环境安装位置为：

```
/skills/weekly-skill/
├── SKILL.md
├── references/
├── scripts/
└── examples/
```

`SKILL.md` 的 frontmatter 只有 `name` 与 `description` 两个字段，符合平台要求。脚本按自身所在目录定位，不依赖当前工作目录。

要求 Python ≥3.8。文本/JSON 路径无第三方包；PDF 路径优先 PyMuPDF，其次 pdfplumber，最后系统 `pdftotext`。

## 快速开始

```bash
SKILL_DIR=/skills/weekly-skill
cd "$SKILL_DIR"

# 1) 建段落索引（自适应 JSON/文本/PDF 材料）
python3 scripts/build_graph.py index --case /input/case.json --input-dir /input \
  --out /app/work/paragraph-index.json

# 2) 列规则候选（不是节点，必须逐条回原文确认）
python3 scripts/build_graph.py seed --index /app/work/paragraph-index.json \
  --out /app/work/entity-candidates.json

# 3) Agent 写节点/边草稿（分批写 app/work/draft-parts/，再合并为 graph-draft.json）

# 4) 列跨篇合并候选
python3 scripts/build_graph.py align --index /app/work/paragraph-index.json \
  --graph /app/work/graph-draft.json --out /app/work/merge-candidates.json

# 5) 跑查询（≥3 条，记录原样并入 queries[]）
python3 scripts/query_graph.py --graph /app/work/graph-draft.json \
  --path "Method>uses>Material" --save /app/work/query-records.json

# 6) 校验并组包（失败非 0，不写结果）
python3 scripts/build_graph.py pack --index /app/work/paragraph-index.json \
  --draft /app/work/graph-draft.json --queries /app/work/query-records.json \
  --out /app/output/result.json

# 6.5) 导出可读图谱（Mermaid + CSV）
python3 scripts/build_graph.py export --result /app/output/result.json \
  --out /app/output/graph --format both

# 7) 自检
python3 scripts/selfcheck.py --result /app/output/result.json \
  --index /app/work/paragraph-index.json
```

草稿就绪后也可以一条命令走完索引、对齐、组包、导出，并跑一次覆盖审计：

```bash
python3 scripts/run_all.py --case /input/case.json --input-dir /input \
  --draft /app/work/graph-draft.json --queries /app/work/query-records.json \
  --out /app/output/result.json --work /app/work --export-prefix /app/output/graph
```

增量更新：给 `pack` 加 `--base /app/output/result-v1.json`，旧节点沿用原 `id` 并标 `carried_over: true`，边端点自动重映射，只给新对象发新编号。`merges[]` 每条必须有非空 `basis` 与已归类的 `conflict`，否则 `pack` 直接 exit 2；`merge` 还要求两侧条件一致。

## 输入

| 文件 | 用途 | 是否必需 |
|---|---|---|
| `/input/task.md` | 任务说明与范围 | 是 |
| `/input/case.json` | `case_id`、`output_contract`、材料路径 | 是 |
| `primary-material.json` / `.pdf` | 第一篇论文（DOI/标题/作者属于它） | 是（题面给定） |
| `secondary-material.json` / `.pdf` | 第二篇论文 | 是（题面给定） |
| `material.json` | 两篇正文段落的汇总索引 | 视题包 |
| `corpus-manifest.json` | DOI、作者、来源哈希、许可证 | 视题包 |

`index` 不假设固定 schema：它递归识别含 `text/content/body/paragraph_text/full_text` 的字典，也识别 `{段号: 正文}` 映射（键按 `P01/S1/sec-2` 形式保留为 `paragraph_id`）；JSON 里塞 JATS/HTML 全文时按 `<p id="...">` 拆段，长纯文本按空行/句号切成 ≤1200 字段落。PDF 按页取 `blocks`：PyMuPDF 分支检测双栏并按“全宽块分段、左栏先于右栏”排序，单栏页保持自上而下；pdfplumber/`pdftotext -layout` 分支只做文本顺序。`paragraph_id` 为 `源-pNNN`，`page`/`pages` 写入索引。无法识别的文件会写 warning，不会静默跳过。段落 ID 缺失时会生成 `源-pNNN` 并标 `synthetic_id: true`，`status_reason` 必须说明"这是自建段号，不是组织方 JATS ID"。

## 输出

`/app/output/result.json`，字段见 `references/output-schema.md`。

核心不变量：

- 每个节点/边都能回到 `paragraph_id` 与一句**该段的连续子串**；
- `coverage` 与图内实际计数一致（由 `pack` 计算，含 `paragraphs` 覆盖）；
- `queries[]` ≥3，且来自 `query_graph.py` 的真实输出；
- 冲突边成组存在，不合并、不改写数值。

可选附加产物：`/app/output/selfcheck.json`、`/app/output/result.md`（人工阅读版）。

## 脚本

| 脚本 | 作用 | 关键断言/行为 |
|---|---|---|
| `build_graph.py index` | 段落索引、来源元信息、重复 ID/自建 ID 警告 | 0 段落不报错，写 warning |
| `build_graph.py seed` | 6 类规则候选（缩写、指标、数据集、方法句、数值、局限/冲突线索） | 明确标注"候选不是节点" |
| `build_graph.py align` | 跨篇精确同名 + 模糊候选 + 缩写定义配对 | 只列候选，默认 `keep_separate` |
| `build_graph.py pack` | 截断超长引句、校验证据、重算覆盖率与缺口清单、`--base` 增量沿用编号、组包 | 任一校验失败 → exit 2，不写结果 |
| `build_graph.py export` | Mermaid `.mmd` + 节点/边 CSV | 只读，不改 `result.json` |
| `query_graph.py` | 类型/来源/关键词过滤、1–2 跳路径、邻域查询 | 输出可直接并入 `queries[]` |
| `selfcheck.py` | 契约 + 证据 + 查询 + 合并 + 冲突组校验 | exit 0 才算通过；`--selftest` 跑 8 个边界夹具 |
| `coverage_audit.py` | 量化覆盖：实体/关系类型、段落、引句绑定、来源平衡、查询、合并 `basis` | 只报实际计数，不把“没出现”当“漏抽”；`--strict` 才因未绑定/漏段失败；`--expected` 逐对断言合并决策 |
| `run_all.py` | 单入口：index → align → pack → export → coverage_audit | 任一子步非 0 立即退出；示例一条命令重跑并打印覆盖计数 |
| `pdf_check.py` | 校验 PDF 示例的页数、段落页码与节点/边锚点 | 缺 PDF 引擎、页序错或锚点丢失都 exit 1；`--order` 断言双栏阅读顺序 |

## 自检

```bash
python3 scripts/selfcheck.py --result examples/example_result.json   # 期望 exit 0
python3 scripts/selfcheck.py --selftest                              # 期望 all 8 fixtures pass
python3 scripts/coverage_audit.py --result examples/example_result.json \
  --index examples/example-case/paragraph-index.json                 # 覆盖计数，不判语义
python3 scripts/coverage_audit.py --result examples/three-way-align/example_result.json \
  --expected examples/three-way-align/expected.json                   # 合并决策逐对断言
python3 scripts/pdf_check.py --index examples/two-column-case/paragraph-index.json \
  --pages 2 --order paper-p001,paper-p002,paper-p003,paper-p004,paper-p005,paper-p006,paper-p007,paper-p008,paper-p009,paper-p010,paper-p011,paper-p012
```

示例目录中的 `paragraph-index.json` 会自动被发现；正式运行时请显式传 `--index`。

## 限制

1. PDF 只处理带文本层的内容；扫描页/图片页没有 OCR 时写 `partial/cannot_determine`，不猜字。文本/JSON 材料不依赖 PDF 库。
2. 不推断未报告的数值；`not_reported` 是合法结论。
3. 实体/关系语义判断由执行 Agent 完成，脚本只校验"是否绑到了原文"，不判断"这个关系类型选得对不对"。
4. 中文/英文混合材料可索引，但段落 ID 的可靠性取决于输入是否给 ID。
5. `align` 的精确/模糊/缩写候选都不做语义判定；`abbreviation_pairs` 只指出"同缩写不同全称"或"同缩写同全称"，合并仍须按 `merge-policy.md` 三条门槛完成。
6. `--base` 增量按 `(type, label, source_id, paragraph_id)` 匹配旧节点；若旧节点是合并节点（一个节点带多个 `merged_from`），第二篇的锚点键可能对不上，会当成新节点处理——合并节点建议手工核对一次编号。

## 复用与改造

- 换学科：只改 `references/entity-relation-schema.md` 的类型表与反例，脚本无需改。
- 换语言：`quote`/`label` 保持原文语言；`answer` 可按任务语言生成。
- 增量更新：把新论文按同一 `index` 流程加入，保留既有节点 id；新节点用新前缀（如 `n-t3-…`），合并/冲突照 `merges[]` 记录。
- 导出：`result.json` 的 `graph` 可直接被 Neo4j/Cytoscape 类工具读取（nodes/edges 均为扁平结构）。

## 参考文件

| 文件 | 用途 |
| --- | --- |
| `references/entity-relation-schema.md` | 12 类实体、10 类关系的判定条件与反例 |
| `references/merge-policy.md` | 跨篇合并/不合并规则与冲突裁定 |
| `references/query-templates.md` | 8 个可复用查询模板与预期返回形态 |
| `references/output-schema.md` | `result.json` 字段、示例与常见失败 |
| `references/coverage-matrix.md` | 示例每类实体/关系的实际计数、缺失原因与审计命令 |

## 对照（A/B）怎么证明增益

同一输入、同一预算，只切换"是否加载本 Skill"：

1. 基础 Agent 通常给"一段总结 + 少量实体"，无段落锚点、无查询、无合并记录；
2. 本 Skill 强制产出带 `paragraph_id + quote` 的节点/边、覆盖率、≥3 条真实查询、合并决策账本；
3. 可比指标：节点证据绑定率、关系方向正确率、跨篇错误合并数、查询可执行率。逐项计数，不写"显著提升"。

节点/边召回率需要同一份人工金标准，按下面的口径算，不拿“节点多”冒充召回高：

- 金标准：在 `paragraph_id` 级标出应出现的节点与边，节点键为 `(type, 规范化 label, source_id, paragraph_id)`，边键为 `(type, source_node_key, target_node_key, paragraph_id)`。
- 节点召回 = 命中金标准的节点数 / 金标准节点数；节点精确率 = 命中金标准的节点数 / 系统输出节点数。边同理，端点先映射到节点键。
- 证据绑定率 = 同时有 `paragraph_id` 与原文连续子串 `quote` 的对象数 / 输出对象数；方向正确率 = 方向与金标准一致的边数 / 金标准边数。
- 跨篇错误合并数 = `decision: merge` 中金标准判为不同实体的条数；查询可执行率 = `executed: true` 且 `hits`/`evidence` id 全部存在的查询数 / 查询总数。
- 同一 case、同一模型、同一温度各跑 2 次，报告均值与极差；本目录不预置金标准，也不写“预计召回 X%”。

没有金标准时，至少跑 `coverage_audit.py`，把 `7/12` 类实体、`7/10` 类关系、段落覆盖、引句绑定、查询命中与 `merges.basis` 计数原样报出；`missing` 类只表示材料未出现，不等于脚本漏抽。

## 示例声明

`examples/` 下所有材料均为**合成虚拟材料**（DOI 前缀 `10.0000/example.*`），仅用于演示接口；`examples/example-case/` 是 JSON 路径，`examples/pdf-case/` 是同一内容的 2 页合成 PDF 路径（含文本层，2 页 × 2 段）。PDF 示例里的 `page` 是**该合成文件自身的页序**，不是期刊页码；正式题包的 JATS 材料仍只认 `paragraph_id`。两个 `example_result.json` 都是**示例，不是正式案例结果**，带 `"EXAMPLE": true`。
