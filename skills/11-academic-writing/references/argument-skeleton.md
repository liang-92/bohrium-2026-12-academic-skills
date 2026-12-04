# 论证骨架与 claim/evidence 规范

目标：先定“每一节要证明什么、由什么材料支撑”，再写句子。避免先写漂亮段落、再回头找证据。

## 1. 六个论证节点

| node | 章节 | 要回答的问题 | 常见证据类型 |
|---|---|---|---|
| `problem` | introduction | 这个领域要解决什么实际问题 | statement / citation |
| `gap` | introduction | 既有证据缺什么，为什么还需要本研究 | citation / statement |
| `method` | methods | 用什么设计、样本、干预、统计来回答 | method_step / number |
| `result` | results | 主要与次要终点各是什么结果 | number / figure_table |
| `significance` | discussion | 结果意味着什么，增量在哪 | statement / citation |
| `limitation` | discussion | 哪些条件会推翻或限制结论 | statement / method_step |

节点不是章节模板，而是检查表：每个节点至少一条 claim，claim 必须能指向具体段落或证据。

## 2. claim 字段

```json
{
  "claim_id": "C4",
  "claim": "12周IL-6组间差异无统计学意义（p=0.16）",
  "section": "results",
  "status": "supported",
  "support": ["results.csv:2"]
}
```

- `claim_id`：`C1…Cn`，稳定、不随段落顺序变。
- `claim`：一句可判真的陈述；不要写“效果很好”这类无法核验的话。
- `section`：`introduction/methods/results/discussion/conclusion`。
- `status`：`supported` / `weak` / `unsupported`。
  - `supported`：有 `support`，且 support 指向真实材料或文献编号。
  - `weak`：方向性证据存在，但样本、设计或统计不足以支撑强结论。
  - `unsupported`：没有材料支撑，只能作为假设或未来工作；不得在正文写成已证实。
- `support`：`file:line`、`[n]`、或两者混合。`file:line` 的文件必须存在于 `materials.json`；`[n]` 必须在 references 中存在。

## 3. evidence 字段

```json
{
  "claim": "IL-6基线与12周水平及p值",
  "value": "0.16",
  "location": "results.csv:2",
  "quote": "IL-6 (pg/mL),32.4,24.1,31.8,29.6,0.16"
}
```

- `quote` 必须逐字来自 `location` 指定行（允许空白差异）；不是“意思差不多”。
- `value` 写该条证据最关键的数值；一条 evidence 可覆盖同一行多个数值，但正文出现的关键结果数值至少要有一条 evidence 的 `value` 或 `quote` 命中。
- 派生值（差值、百分比、比值）加 `"derived": true` 与 `"inputs": ["32.4","24.1"]`；不允许只写结果不写输入。
- 负结果、无统计学显著性也要有 evidence，不能只写“未见差异”。

## 4. 写作顺序

1. 读 `task.md` 定章节、字数、引用制、语言、伦理。
2. 读材料索引，列可用数值、文献、图表。
3. 填 6 个节点，每条 claim 标 `supported/weak/unsupported`。
4. 先写 methods 与 results（最容易核验），再写 introduction 与 discussion。
5. 最后写 abstract 与 conclusion，只复述正文已有的数值与结论。
6. 跑 `draft_check.py`，按 issue 修，不靠“感觉通顺”。

## 5. 常见缺口

- `gap` 写成“研究较少”：太泛。要写“缺哪类人群/哪个剂量/哪种对照/哪个终点”。
- `method` 缺样本量或统计方法：结果无法判读。
- `result` 只写 p 值不写方向和数值：读者不知道变化多大。
- `significance` 把相关写成因果、把阴性写成有效：触发事实守卫。
- `limitation` 只写“样本量有限”：必须写清限制的是哪一类推断（外推、效能、混杂、时间窗）。
