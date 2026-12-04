# 输出 schema 与契约映射

## 顶层字段

以 `/input/case.json` 的 `output_contract.result_json.required_fields` 为准；没有声明时用默认六个：

```json
{
  "case_id": "…",
  "status": "success|partial|unable",
  "main_result": { … },
  "evidence": [ {"anchor": "p3 / Results / P0007", "quote": "…", "note": "F001｜statistics｜…"} ],
  "uncertainty": [ {"item": "…", "why": "…", "next": "…"} ],
  "change_log": [ {"step": "1", "action": "build_index", "detail": "…"} ]
}
```

元数据另放 `output_contract`、`checks`、`provenance`；**不要**把契约未声明的键塞进顶层。

## main_result

```json
{
  "review_scope": "正文 p1–p9、表 1–3、图注",
  "summary": "最关键 2–3 个问题的一段话",
  "findings": [
    {
      "id": "F001",
      "facet": "design|variables|statistics|samplesize|reporting|facts|citation|argument|norm",
      "type": "error|insufficient_evidence|norm_violation|suggestion",
      "severity": "critical|major|minor|info",
      "location": {"pid": "P0007", "section": "Results", "page": 3,
                   "anchor": "p3 / Results / P0007", "quote": "原文逐字片段"},
      "finding": "一句话说清问题",
      "basis": "判断依据（规则号/原文矛盾/方法学要求）",
      "fix": "改哪一句 + 改成什么 + 补什么",
      "confidence": 0.9,
      "source": "rule|agent",
      "related_locations": []
    }
  ],
  "claim_stat_matrix": [ {"claim_id": "C1", "claim": "…", "location_pid": "P0012",
                          "support": "supported|partial|unsupported|not_reported", "stat_ref": "…"} ],
  "coverage": {"design": {"checked": true, "findings": 0, "items_reviewed": 5}, …},
  "unchecked": [],
  "severity_counts": {"critical": 1, "major": 4, "minor": 2, "info": 0},
  "next_actions": ["按优先级排序的修改动作"]
}
```

## 引句规则

- 必须是原文逐字片段，只允许：去掉页眉页脚、合并行末连字符、规范化空白。
- 长度 20–200 字符；一段多句时可截取其中一句，但不得拼接两处。
- 中文稿同样逐字；标点保持原样（全角不转半角）。
- `pid` 必须来自 `index.json`；`anchor` 用 `p{page} / {section} / {pid}`。

## status 判定

| 状态 | 条件 |
|---|---|
| success | 五个核心面都 checked；无引句回查失败；无未覆盖章节 |
| partial | 有面未覆盖、有候选被丢弃、或正文只解析出一部分 |
| unable | 无可用正文（解析失败且平台工具也取不到文字） |

`partial` 时 `uncertainty` 必须写：缺什么、为什么、下一步怎么补。

## 契约不匹配时

若 `required_fields` 出现本 schema 没有的名字（如 `review_report`、`issues`）：

1. 把 `main_result` 映射到该字段（保持内部结构不变）；
2. 在 `field_status.<字段>` 记 `{"method": "alias:main_result", "confidence": 0.8}`；
3. 契约要求字符串而非对象时，输出 `main_result.summary` + findings 的 Markdown 渲染；
4. 契约字段缺失时写 `null` 并在 `uncertainty` 说明，不臆造。
