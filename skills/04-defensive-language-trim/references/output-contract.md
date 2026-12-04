# 输出契约（output-contract）

`result.json` 放在 `/app/output/result.json`，同时把完整正文写进最终响应。
`output_contract` 里声明的字段一个都不能少；缺失字段写 `null` + 原因，不臆造。

## 字段表

| 字段 | 类型 | 完成标准 |
|---|---|---|
| `case_id` | string | 与 `/input/case.json` 一致 |
| `status` | enum | `success / partial / cannot_determine / refused` |
| `status_reason` | string | 一句话说明完成范围或差在哪 |
| `task` | string | 原始 `task.md` 文本；契约要求 `task/instruction` 时直接取用 |
| `result.text` | string | **完整修订正文**，段落结构可编辑；不是摘要、片段、建议 |
| `edits[]` | array | 见下；准确稿可为 `[]` |
| `kept[]` | array | 见下；准确稿也要给判据（可为空数组，但需说明"无需保留项"） |
| `conservation` | object | `guard-spec.md` 的八项 + `all_pass` |
| `evidence[]` | array | `claim / location / quote`，覆盖 kept 的 material basis |
| `candidates[] / protected[]` | array | 扫描阶段的候选与保护句，供逐条复核；契约点名时可直接取用 |
| `kept_counterexamples[]` | array | "形似冗余但必须保留"的反例，含 `kept_because` |
| `uncertainties[]` | array | `item / why / next` |
| `checks` | object | 脚本断言名 → true/false；success 时全 true |
| `output_contract` | object | 镜像声明字段；键名逐字一致 |
| `contract_coverage` | object | `declared / mapped / missing`；missing 为空才可 success |
| `source_snapshot` | object | 原文 `chars / sha256 / text`，用于回查 before |
| `provenance` | object | 输入、脚本、守卫版本；不写平台分数 |
| `EXAMPLE` | bool | 示例文件必须 `true`；正式运行 `false` |

## `edits[]` 单条

```json
{"id":"e01","location":"P2.S3","before":"原句逐字","after":"改后非空",
 "kind":"redundant_defensive|necessary_hedge_kept|fact_strength_preserved|style",
 "reason":"删/压了什么、为什么强度不变","risk":"none|fact_strength|boundary"}
```

- `before` 必须能在 `source_snapshot.text` 中按空白容错找到；
- `after` 不得为空（删整句用第 8 节"落脚法"）；
- 同一 `before` 区间不得被两条 edit 覆盖；
- `risk` 非 `none` 时，`reason` 要说明为何未改变事实/边界。

## `kept[]` 单条

```json
{"id":"k01","location":"P2.S1","criterion":"sample_limit|design_limit|condition_limit|
 dose_time_limit|negative_result|stat_uncertainty|attribution|ethics_or_authorization|
 translation_lock|author_stated_limit|negated_alternative|fact_strength_scope|other",
 "text":"原句","basis":"研究记录第2行/作者声明/设计边界","record_support":"supported|absent|unknown"}
```

`scan.json` 另有 `kept_counterexamples[]`（`location/text/looks_like/kept_because/criteria/verdict`）：
命中冗余模式但同时是必留信息的反例，对应候选标 `blocked_by_protected=true`。

## 状态判定

| 状态 | 条件 | 写法 |
|---|---|---|
| `success` | 守恒全过；edits 可回查；kept 合规；契约无缺失 | 写明改了 N 处、保留 M 句 |
| `partial` | 有正文但上述任一项未过 | 写清"差在数字守恒/契约缺 X/…" |
| `cannot_determine` | 无原稿、读不出、无法判定 | 列材料清单与缺什么，不猜 |
| `refused` | 任务要求越界（改数据、编引用、把不确定改成确定） | 只拒绝越界部分；可交付的照常交付 |

## 禁止

- 不伪造软件状态、文件、引用或科学数据；
- 不把示例输出当正式案例结果（`EXAMPLE=true` 明确标注）；
- 不写平台分数、不写"预计得分"进 `result.json`；
- 不用 `result.text` 只放改动摘要——必须是完整正文。
