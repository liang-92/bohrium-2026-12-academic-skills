# retrieval-coverage-audit

检索覆盖率与遗漏分析 Skill。输入一个检索案例（参考集、检索式、各来源响应、可选的引用图与增量导入状态），输出**可复核**的覆盖率报告：分子分母、逐条命中状态、缺口归因、补检方案与边际收益。

## 安装与调用

评测环境把本 Skill 装在固定目录；本地克隆到任意目录也能跑（脚本按自身位置找模块）。

```bash
cd /path/to/your-skill
python3 scripts/run.py --input /input --out /app/output
```

只写 `result.json`、不生成派生报告：

```bash
python3 scripts/run.py --input /input --out /app/output --no-derived
```

运行约数秒，产出 `result.json`、`coverage-report.md`、`gap-report.md`、`matrix.md`、`graph.md`、`records.csv`、`omissions.csv`、`run.json`；`gap-report.md` 的每条缺口都会打印一条未执行的检索式改写建议。

## 它到底算什么

| 指标 | 定义 | 反例（本 Skill 不做） |
|---|---|---|
| 覆盖率 | 命中的参考记录数 ÷ 参考集可匹配记录数 | 用检索结果条数反推分母，让覆盖率自然接近满分 |
| 命中判定 | DOI 精确 → 标题+作者+年份近似 → 未命中，逐条留 `match_status` | 匹配不上就从清单里删掉 |
| 缺口归因 | 每条未命中落到检索词/字段/时间窗/来源/版本/语言/元数据，附证据 | 只写"数据库覆盖不足" |
| 补检收益 | 每轮新增命中与 `coverage_after`，同分母重算 | 换同义词重跑后声称遗漏下降 |

## 输出结构

`result.json` 顶层：`case_id`、`status`、`status_reason`、`queries`、`records`、`coverage`、`citation_graph`、`iterations`、`supplement_plan`、`quality`、`uncertainties`、`checks`、`evidence`、`provenance`、`change_log`、`result`（轻量主结果封装：query/record id、coverage 摘要、graph 计数、iterations 与补检摘要），另有 `output_contract` 与 `field_status` 记录契约映射。`coverage.recall_estimate` 里同时给 `value`、`wilson_95ci`、`by_source`、`by_iteration`、`excluded_from_denominator`，以及撤稿/不可得记录的排除理由。

`result.json` 采用紧凑 JSON，重复的内部规范化字段（`title_norm`、`venue_norm`、`doi_raw`、`merged_from` 等）不再输出；示例扩到 50 条参考/40 条记录后约 150KB，仍低于单文件上限；不是为凑数复制同一记录，新增记录都有独立 DOI/标题/来源。

## 状态

`success` 覆盖率算出且遗漏全部归类、全部检索式有执行状态、无来源缺响应、无待裁决；`partial` 有未归因遗漏/来源无响应/检索式未执行/匹配待裁决；`cannot_determine` 没有参考集（没有分母）、可匹配分母为 0（全部撤稿/不可得或元数据不足），或只有参考集没有检索过程；`refused` 既没有检索式也没有检索结果、也没有参考集。

## 自检

```bash
python3 scripts/selfcheck.py --result examples/example_result.json --input examples/example_case
python3 scripts/selfcheck.py --result /app/output/result.json --dir /app/output --input /input
python3 scripts/selftest.py   # 断言“命中未入库”独立规则
```

第一条必须 exit 0；第二条同时检查 7 个派生文件。`FAIL` 项逐条修，不跳过。

## 设计取舍

1. **分母独立于结果**：没有参考集就拒绝给覆盖率，宁可 `cannot_determine`，也不编一个好看的数字。
2. **未命中必须留痕**：`every_reference_accounted` 校验参考集条数等于 omissions 条数，任何一条都不能被悄悄丢掉。
3. **归因要有证据**：每条缺口至少一条 `type=quote` 的参考记录标题原文或被牵连检索式原句；时间窗/导入计数等派生量放 `type=derived` + `evidence_note`，不带 `quote`。`every_gap_has_evidence` 兜底；归不到因就写 `unexplained` 并把状态降为 `partial`。
4. **补检不许空转**：`marginal_gain` 按新增命中算，来源集合不变就是 0，报告会直接显示 0。`marginal_gain=0` 时仍给每条 gap 生成一条 `planned_query`，但标 `executed=false`，不把“建议”混成“已执行”。
5. **契约自适应**：读 `output_contract` 补字段，陌生字段名映射后记 `field_status`，不留 null。
6. **引句可回查**：`evidence[].quote` 只放原始标题、检索式、DOI、状态值或来源名；运行日志与统计串放 `note`，或单列为 `type=derived` 的 `evidence_note`，截断不加省略号，避免“看起来像原文但检索不到”。

## 三个差异点

1. **分母隔离**：分母只来自参考集，绝不用检索结果反推；strict 与可匹配两套口径同时给，附 Wilson 95% 区间。
2. **索引时差单列**：`local_import_lag` 区分“响应池里有、本地索引尚无”，不把增量导入时差误判为数据库缺失。
3. **证据锚点 + 归因决策树**：每条遗漏按固定顺序排除，落到五类契约字段之一，带标题/检索式/导入状态原句；归不到因就写 `unexplained` 并降为 `partial`。

## 参考文件

- `references/gap-taxonomy.md`：gap_type × 判定条件 × 最小证据字段，以及每条 gap 的检索式改写模板。
- `references/matching-rules.md`：DOI/标题/作者/年份匹配优先级。
- `references/adapters.md`：输入响应与轮次的自适应读取。
- `references/output-schema.md`：`result.json` 字段、补检计划与 provenance 路径。
- `references/checklist.md`：交付前逐项检查。

## 已知限制

不联网、不调用数据库，输入必须已经包含检索结果；不做全文阅读与正式纳排；PDF 只登记为种子文献节点。参考记录既无 DOI 又标题过短时无法构造匹配键，只能排除出分母并说明原因。

## 示例

`examples/example_case/` 是合成案例（`EXAMPLE: true`，文献与响应均为构造数据），用于演示接口与完整流程，不代表真实检索结果。

## 复用

`scripts/coverage.py` 的匹配与 Wilson 区间、`scripts/dedupe.py` 的稳定 ID、`scripts/refgraph.py` 的图外记录判定都与本题无关，可单独用于其它检索评估、文献计量或引用网络任务。


