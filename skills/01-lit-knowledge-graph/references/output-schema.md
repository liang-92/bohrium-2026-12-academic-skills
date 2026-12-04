# result.json 字段规范

## 一、顶层字段

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `case_id` | string | 是 | 与 `/input/case.json` 一致；示例写 `EXAMPLE-…` |
| `status` | enum | 是 | `success` / `partial` / `cannot_determine` / `refused` |
| `status_reason` | string | 是 | 具体原因，含未完成边界 |
| `graph.nodes[]` | array | 是 | 见下 |
| `graph.edges[]` | array | 是 | 见下 |
| `queries[]` | array | 是 | ≥3 条，见下 |
| `merges[]` | array | 是 | 跨篇对齐记录 |
| `coverage` | object | 是 | 类型计数 + 按来源计数 + 总数 |
| `uncertainties[]` | array | 是 | `item/why/next` |
| `checks` | object | 是 | 自检结果 |
| `provenance` | object | 推荐 | inputs/scripts/parser/generated_at |
| `result` | object | 推荐 | 把 graph/queries/merges/coverage 再包一层，兼容通用 result 封装 |
| `evidence` | array | 推荐 | 每个节点 `{node_id, source_id, paragraph_id, quote}` |
| `EXAMPLE` | bool | 示例必需 | 正式结果为 true 会被判为"把示例当结果" |
| `payload` | object | 可选 | 契约未要求但需保留的附加信息；不要混入契约字段 |

## 二、节点

```json
{"id":"n-p1","type":"Method","label":"zinc-rich epoxy primer",
 "source_id":"primary","paragraph_id":"PRI-P01",
 "quote":"The primer uses a zinc dust filler at 80 wt%.",
 "quote_truncated":false,
 "aliases":["zinc-rich primer"],
 "merged_from":[{"source_id":"secondary","paragraph_id":"SEC-Q02","quote":"…","basis":"…"}]}
```

| 字段 | 必填 | 约束 |
|---|---|---|
| `id` | 是 | 全图唯一；建议 `n-<source首字母><序号>` |
| `type` | 是 | schema 中 12 类之一 |
| `label` | 是 | 原文规范名词，不是翻译改写 |
| `source_id` | 是 | `primary` / `secondary`（与索引一致） |
| `paragraph_id` | 是 | 必须是索引里真实存在的段落 ID |
| `quote` | 是 | ≤80 字符，且是该段连续子串 |
| `quote_truncated` | 否 | 截断过则 true |
| `aliases` | 否 | 原文中的别名/缩写 |
| `merged_from` | 否 | 仅 merge 后的规范节点使用 |

## 三、边

```json
{"id":"e-p1","type":"uses","source":"n-p2","target":"n-p3",
 "source_id":"primary","paragraph_id":"PRI-P01",
 "quote":"The primer uses a zinc dust filler at 80 wt%.",
 "direction":"method->material","condition":"80 wt% zinc dust loading",
 "conflict":false,"conflict_group":null}
```

| 字段 | 必填 | 约束 |
|---|---|---|
| `id` / `type` / `source` / `target` | 是 | 端点必须是已存在节点；不得自环（自环会被警告） |
| `source_id` / `paragraph_id` / `quote` | 是 | 证据五件套，同节点 |
| `direction` | 是 | 如 `experiment->finding`；与原文语义一致，缺失直接失败 |
| `condition` | 推荐 | 否定/限定/条件（only/at 720 h/not under UV） |
| `conflict` | 否 | true 时必须给 `conflict_group`，且同组 ≥2 条 |
| `attribution` | 否 | 转述他人时 `cited` |

## 四、查询

```json
{"query":"哪些方法使用了哪些材料？","executed":true,
 "engine":"query_graph.py --path Method>uses>Material",
 "hits":[{"kind":"edge","id":"e-p1"},{"kind":"node","id":"n-p3"}],
 "answer":"2 path(s): …",
 "evidence":[{"kind":"edge","id":"e-p1","paragraph_id":"PRI-P01","quote":"…"}]}
```

约束：`executed` 必须为 `true`；`hits` 的 id 必须在图中；有 hits 必须有 evidence；无 hits 时 `answer` 必须说明未命中原因。

## 五、合并

```json
{"a":"primary::barrier resistance","b":"secondary::barrier resistance",
 "decision":"keep_separate",
 "basis":"Same measured quantity but two independent measurement instances; values 1.2 and 0.8 GPa cm must not be pooled.",
 "conflict":"values differ, conditions differ"}
```

## 六、coverage

由 `build_graph.py pack` 自动计算，不要手写：

```json
{"entity_types":{"Method":3,"Material":4,"Experiment":3,"Metric":3,"Finding":7,"Limitation":1,"Problem":1},
 "relation_types":{"uses":2,"evaluates":2,"reports_value_of":4,"reports":3,"inhibits":1,"measures":2,"limits":1},
 "by_source":{"primary":{"nodes":11,"edges":9},"secondary":{"nodes":11,"edges":6}},
 "paragraphs":{"total":8,"covered":8,"uncovered":0,"uncovered_paragraphs":[]},
 "totals":{"nodes":22,"edges":15}}
```

`paragraphs` 是索引里有节点或边锚定的段数；`uncovered` 不是错误，但应在
`uncertainties` 或 `status_reason` 说明（通常是背景/局限段，没有可抽实体）。
只要自检能读到段落索引（`--index` 或示例自动发现），`coverage.paragraphs` 就是必填：
缺整块会直接判失败，理由是"有索引却不肯报覆盖率"。

## 七、常见失败与修法

| 失败 | 原因 | 修法 |
|---|---|---|
| `paragraph_id not found` | 段落 ID 抄错/跨篇错绑 | 回 `paragraph-index.json` 复制真实 ID |
| `quote is not a substring` | 引句被改写、跨段拼接、加了省略号 | 回原文复制连续子串；超长用 `pack` 截断 |
| `coverage counts do not match` | 手工改过节点/边但没重算 | 重跑 `pack` |
| `conflict_group has fewer than 2 edges` | 只标了一条冲突边 | 找到相反结论的另一条；找不到就取消 conflict |
| `status is success but graph has no edges` | 只抽到实体、没连关系却报成功 | 补关系；补不出就把 `status` 降为 `partial` |
| `EXAMPLE=true` in formal output | 把示例结果直接交了 | 正式运行不得带该标记 |
