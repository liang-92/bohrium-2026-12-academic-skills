# Schema：字段、枚举与必填规则

本文件是 `result.json` 的字段级契约。`scripts/audit.py` 是权威实现；这里解释“为什么”和“怎么填”。

## 顶层

```json
{
  "case_id": "C01",
  "status": "success",
  "status_reason": "章节、结果、证据与问题均通过校验",
  "summary": "一段话总结",
  "paper": {
    "title": "",
    "authors": "",
    "year": 2024,
    "venue": "",
    "doi": "not_reported",
    "source_id": "SRC-001"
  },
  "notes": {},
  "answers": [],
  "evidence": [],
  "coverage": {},
  "uncertainty": [],
  "change_log": [],
  "checks": {},
  "field_status": {},
  "contract_extra": {},
  "contract_status": {},
  "provenance": {}
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `case_id` | 是 | 与 `/input/case.json` 一致；不一致报 `E-CASE-ID` |
| `status` | 是 | `success/partial/cannot_determine/refused` |
| `status_reason` | 是 | 一句话说明为什么是这个状态 |
| `summary` | 是 | 3–6 句，包含设计、样本、首要结果、冲突/缺口 |
| `paper` | 建议 | 标题、作者、年份、期刊；未知写 `not_reported` |
| `notes` | 是 | 固定 schema，见下 |
| `answers` | 是 | 与 `notes.answers` 相同，便于契约字段直接取 |
| `evidence` | 是 | 去重后的证据表，由 `pack` 生成 |
| `coverage` | 是 | 章节/结果/局限/答案/证据统计 |
| `uncertainty` | 是 | 材料缺口与下一步；`status != success` 时不应为空 |
| `change_log` | 是 | 读、扫描、冲突、降级、校验、打包的时间线 |
| `checks` | 是 | 七项布尔检查 |
| `field_status` | 是 | output_contract 每个字段的 filled/empty/unmapped |
| `contract_extra` | 否 | 未映射的契约字段 |
| `contract_status` | 是 | declared/filled/missing/extra 的契约完成度摘要 |
| `provenance` | 是 | 输入 basename、脚本、索引统计、生成时间；不得含本机绝对路径 |
| 原 `output_contract` 字段 | 是 | `pack` 把映射到的别名复制到顶层；未映射字段写 `null` 并在 `field_status` 标 `unmapped` |

`EXAMPLE` 只允许出现在 `examples/` 下的结果，值为 `true`；正式结果不得出现该键。

## notes 固定字段

### question

```json
{"text": "研究问题", "location": {"paragraph": "P0011", "page": "not_reported", "section": "S03", "quote": "原文"}}
```

问题要写成“可检验的问题”，不是“本文研究XX”。有假设时写进 `text` 或 `design.text`。

### design

```json
{"type": "随机对照试验（RCT）", "text": "两臂平行组、单中心、1:1 随机、分配隐藏", "location": {}}
```

`type` 是枚举式短语：RCT、队列、横断面、病例对照、前后对照、定性、建模、系统综述等。`text` 补关键设计条件。观察性设计标 `conclusion.strength=causal` 会触发 `W-CAUSAL-OBSERVATIONAL`。

### sample

```json
{"n": "132", "population": "全职办公室职员，18–65 岁", "setting": "单中心大学校园", "source": "校园招募", "location": {}, "setting_location": {}}
```

`n` 与 `population` 至少一个非空；都空报 `E-FIELD-EMPTY`。`n` 写数字或 `not_reported`，不要写“约一百人”。`setting` 单独给出 `setting_location` 时，该引句也会被逐字核对。

### methods

```json
{
  "summary": "一段话概括干预/暴露、测量、分析",
  "conditions": [{"text": "剂量、时长、设置、对照条件", "location": {}}],
  "measurements": [{"text": "主要/次要结局及工具", "location": {}}],
  "statistics": {"text": "模型、校正、显著性阈值", "location": {}},
  "location": {}
}
```

`conditions` 是“让结论成立的条件”，不是重复干预描述。没有条件会触发 `W-NO-CONDITIONS`；建议 1–3 条，各带引句。

### results

```json
{
  "id": "R1",
  "claim": "干预组相对对照组的久坐时间组间差为 −28.4 min/day（95% CI −41.2 to −15.6；p=0.002）。",
  "value": "-28.4",
  "unit": "min/day",
  "direction": "decrease",
  "location": {"paragraph": "P0025", "page": "not_reported", "section": "S11", "quote": "corresponding to a between-group difference of −28.4 min/day (95% CI −41.2 to −15.6; p=0.002)"}
}
```

- `id` 唯一，建议 `R1…Rn`。
- `value` 是点估计，不是 p 值；未报告写 `not_reported`。
- `unit` 必填（数值时）；比值写 `ratio/dimensionless`。
- `direction`：`increase/decrease/no_change/mixed/not_applicable/not_reported`。
- `claim` 里的每个数字都要能在 `quote` 找到；CI、p 值可以写，但必须同句有。
- `value` 必须逐字出现在同一 `quote`；`-28.0` 不能替代 `-28.4`，否则 `E-VALUE-MISMATCH`。
- `direction` 与 CI 全正/全负、原文动词必须一致；负 CI 配 `no_change` 会报 `E-DIRECTION-MISMATCH`，CI 跨 0 才允许 `no_change`。
- 只有“显著”没有点估计 → `E-SIGNIFICANCE-ONLY`。

### conclusion

```json
{"text": "结论", "strength": "causal", "strength_scope": "仅限 12 周行为结局", "location": {}}
```

- `strength`：`causal/associative/descriptive/not_reported`。
- `strength_scope` 写边界：人群、时长、结局、场景。没有边界，结论容易被过度外推。
- 观察性设计 + `causal` 会告警；RCT 的次要/亚组结果仍可能只能写 `associative`。

### limits

```json
{
  "id": "L1",
  "origin": "author_stated",
  "text": "单中心，限制外推。",
  "basis": "作者在 Limitations 首条自述。",
  "impact": "外部有效性受限。",
  "location": {"paragraph": "P0039", "page": "not_reported", "section": "S15", "quote": "First, it was conducted at a single university campus..."}
}
```

复核者条目：

```json
{
  "id": "L6",
  "origin": "reviewer_identified",
  "text": "材料未报告样本量计算或检验效能。",
  "basis": "全文检索不到 sample size/power 相关描述。",
  "impact": "无法判断主要结局的把握度。",
  "absence_check": {"terms": ["sample size", "power calculation", "样本量计算", "检验效能"], "scope": "full_text", "hits": 0}
}
```

规则：

- `origin` 只能是 `author_stated/reviewer_identified`。
- `author_stated` 必须有 `location.quote`。
- `reviewer_identified` 必须有 `basis`，以及 `location.quote` 或 `absence_check` 二选一。
- `absence_check.hits` 必须等于脚本全文命中数；不一致报 `E-ABSENCE-MISMATCH`。
- `absence_check.scope` 只能是 `full_text` 或存在的 `Sxx`；否则报 `E-ABSENCE-SCOPE`。
- 同一问题不要既写作者又写复核者两条；若要写“作者提到但未展开”，放 `author_stated` 并在 `basis` 说明。

### reuse

```json
{"type": "measure", "item": "大腿佩戴 activPAL 连续 7 天测量久坐时间", "note": "可复用于职业人群", "location": {}}
```

`type`：`method/measure/dataset/control/analysis/material/other`。`item` 是可被别人拿走的“方法/测量/数据/对照/分析/材料”，不是论文结论的复述。

### uncertainty

```json
{"item": "摘要与正文数值冲突", "why": "31.0 vs −28.4，无法判断最终分析", "next": "向作者核对最终数据集"}
```

字符串也接受，但推荐对象。`status != success` 时至少一条；`not_reported` 字段要在这里解释。

### structure

```json
{"section": "S11", "heading": "3.2 Primary outcome", "purpose": "主要结局", "gist": "组间久坐时间下降，数值与摘要不一致", "location": {}}
```

- 每个实质章节一条；`purpose`/`gist` 至少一个非空。
- `gist` 不要写引句里没有的数字，否则触发数字告警。
- 纯容器标题（Methods/Results/Discussion）可放 `unread_sections`，写清“由子节覆盖”。

### unread_sections

```json
{"section": "S13", "reason": "纯容器标题，无独立正文"}
```

实质章节既不在 `structure` 也不在 `unread_sections` → `E-SECTION-UNCOVERED`。

### conflicts

```json
{
  "topic": "12 周久坐时间组间变化",
  "abstract": {"text": "31.0 min/day", "location": {}},
  "body": {"text": "−28.4 min/day", "location": {}},
  "status": "unresolved",
  "resolution_basis": "正文与 Table 2 一致且可复算，暂以正文为准"
}
```

- 必须双边都有 `location.quote`。
- `status`：`unresolved/resolved_text/resolved_data`；非 `unresolved` 必须有 `resolution_basis`。
- 只记录同指标、同时点、同比较的冲突。

### tables_figures

```json
{"id": "Fig. 1", "readable": "unable_to_read", "reason": "只有图题，无图像内容", "impact": "minor", "location": {}}
```

- `id` 格式 `Table N` / `Fig. N` / `Figure N`。
- `readable`：`readable/unable_to_read/not_reported`。
- `unable_to_read` 必须写 `reason`；`impact`：`none/minor/major`。
- 只被正文引用的表/图：加 `referenced_at.location`，指向正文引用句。

### answers

```json
{"qid": "Q1", "question": "设计类型是什么？", "answer": "两臂平行组 RCT……", "status": "answered", "location": {}}
```

- `qid` 与 case 的 `id` 对齐。
- `status`：`answered/not_reported/cannot_determine`。
- `answered` 必须有引句；`not_reported` 建议给 `absence_check` 并在 `uncertainty` 说明。
- 有 case 问题未答 → `E-ANSWER-MISSING`。
- case 没有 `questions` 时不能报 `success`：脚本会把结果降为 `partial`，并在 `uncertainty` 写 `questions` 缺口。

## evidence

由 `pack` 从所有锚点生成，按 `(paragraph, quote)` 去重：

```json
{
  "id": "E001",
  "claim": "……",
  "field": "results[0]",
  "fields": ["results[0]", "conclusion"],
  "kind": "result",
  "location": {"page": "not_reported", "section": "S11", "paragraph": "P0025", "object": null},
  "quote": "原文",
  "match": "exact",
  "numbers": {"claimed": ["-28.4"], "missing": [], "extra": ["95", "-41.2"]}
}
```

`fields` 记录同一引句被哪些字段复用；`numbers.missing` 必须为空。

## coverage

```json
{
  "sections": {"total": 12, "covered": 12, "ratio": 1.0, "missing": [], "unread": []},
  "fields": {"required": [], "filled": [], "empty": []},
  "results": {"total": 5, "numeric": 5, "with_unit": 5, "with_direction": 5},
  "limits": {"author_stated": 5, "reviewer_identified": 2},
  "answers": {"total": 5, "questions": 5, "answered": 5},
  "evidence": {"claims": 43, "verified": 43, "unique_quotes": 36, "numbers_checked": 85, "numbers_missing": 0}
}
```

`claims` 是锚点字段数，`unique_quotes` 是去重后的证据条数；`verified` 应等于 `claims`（全部通过校验）。

## change_log

```json
{"step": "conflict", "action": "record_conflict", "detail": "摘要 31.0 与正文 −28.4 并列", "at": "2026-12-04T10:10:00+08:00"}
```

至少包含：索引、阅读、冲突（如有）、降级（如有）、校验、打包。时间用 ISO 8601。

## 枚举速查

- `status`：`success/partial/cannot_determine/refused`
- `direction`：`increase/decrease/no_change/mixed/not_applicable/not_reported`
- `strength`：`causal/associative/descriptive/not_reported`
- `origin`：`author_stated/reviewer_identified`
- `reuse.type`：`method/measure/dataset/control/analysis/material/other`
- `conflict.status`：`unresolved/resolved_text/resolved_data`
- `readable`：`readable/unable_to_read/not_reported`
- `impact`：`none/minor/major`
- `answer.status`：`answered/not_reported/cannot_determine`
