# 输出结构

## 1. 顶层

```json
{
  "case_id": "example-001",
  "status": "partial",
  "status_reason": "21/22 segments translated; 1 scanned page has no text layer.",
  "translation": [],
  "glossary": [],
  "glossary_conflicts": [],
  "coverage": {},
  "conservation": {},
  "untranslated": [],
  "uncertainties": [],
  "checks": {},
  "provenance": {},
  "evidence": []
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `case_id` | 是 | 来自 `case.json`；示例用 `EXAMPLE-...` |
| `status` | 是 | `success` / `partial` / `cannot_determine` / `refused` |
| `status_reason` | 是 | 具体到“缺几段/哪类守恒失败/哪页无文字层” |
| `translation` | 是 | 每段一条，见第 2 节 |
| `glossary` | 是 | 非空，见第 3 节 |
| `glossary_conflicts` | 否 | 有冲突必须写 |
| `coverage` | 是 | 五桶，见第 4 节 |
| `conservation` | 是 | 六项，见第 5 节 |
| `untranslated` | 是 | 每条 `{seg_id, reason}` |
| `uncertainties` | 是 | 每条 `{item, why, next}` |
| `checks` | 是 | 自检结果对象 |
| `provenance` | 建议 | 输入文件、脚本、生成时间 |
| `evidence` | 建议 | 每段 `{seg_id, source_location, quote}` |
| `result` | 建议 | 把任务字段再包一层，兼容通用封装 |

## 2. translation

```json
{
  "seg_id": "S0008",
  "seq": 8,
  "type": "body",
  "section": "3. Results",
  "source_location": "p.1 / S0008",
  "page": 1,
  "source_text": "The rate constant ... k = 2.5×10-3 s-1 (1).",
  "target_text": "积碳烧除的速率常数 k = 2.5×10-3 s-1（1）。",
  "notes": "公式编号 (1) 原样保留；保留 2.5×10-3。",
  "locked_terms": ["rate constant", "coke"],
  "translation_status": "translated",
  "flags": []
}
```

- `source_text` 必须与 `segments.json` 的 `text` 逐字一致（NFKC + 空白归一后比较）。
- `target_text` 为空时 `translation_status` 必须是 `untranslated`。
- `translation_status: "partial"` 表示该段只译了一部分（fill 里写 `"partial": true`）；整体 `status` 会跟着降为 `partial`，`success` 要求全部段为 `translated`。
- `flags` 可含 `hyphen_joined`、`no_text_layer`。

## 3. glossary

```json
{
  "source_term": "temperature-programmed oxidation",
  "target_term": "程序升温氧化",
  "category": "method",
  "first_occurrence": "S0006",
  "abbr": "TPO",
  "basis": "built-in common academic term",
  "status": "locked"
}
```

- `source_term` 必须是原文出现过的形式；大小写、单复数按首次出现记录。
- `target_term` 为空只允许 `status: pending`（`untranslated` 作为旧写法仍被接受）。
- `category` 见 `references/terminology-policy.md` 第 4 节。

## 4. coverage

```json
{
  "paragraphs": {"expected": 14, "translated": 13},
  "figure_captions": {"expected": 1, "translated": 1},
  "table_headers": {"expected": 4, "translated": 4},
  "equations": {"expected": 1, "translated": 1},
  "references": {"expected": 2, "translated": 2}
}
```

`expected` 必须等于 `segments.json` 中对应类型的段数；`translated` 等于其中有译文的段数。

## 5. conservation

```json
{
  "numbers": {"expected": 34, "preserved": 34, "missing": [], "pass": true},
  "units": {"expected": 13, "preserved": 13, "missing": [], "pass": true},
  "equation_numbers": {"expected": 2, "preserved": 2, "missing": [], "pass": true},
  "citation_markers": {"expected": 3, "preserved": 3, "missing": [], "pass": true},
  "negation": {"expected": 2, "preserved": 2, "missing": [], "pass": true},
  "modality": {"expected": 0, "preserved": 0, "missing": [], "pass": "not_applicable"}
}
```

- `pass` 只允许 `true`、`false`、`"not_applicable"`。
- 没有可核对项时用 `not_applicable`，不要伪造 `true`。
- 汇总计数来自每个已译段的 `conservation_pair()`；`selfcheck` 会重算并比对声明。

## 6. 常见失败与修法

| 报错 | 含义 | 修法 |
| --- | --- | --- |
| `missing top-level fields` | 缺 `translation/glossary/...` | 用 `assemble` 重生成，不要手写残缺 JSON |
| `segment_alignment` | 段序或段数不一致 | 检查 `segments.json` 是否被重跑覆盖 |
| `source_text differs` | 源文被改写 | 从 `segments.json` 重新取原文 |
| `coverage_consistent` | 五桶计数与段数不符 | 查类型判定与漏译 |
| `conservation.* failed` | 数字/单位/公式/引用/否定/模态缺失 | 逐段对照 `missing` 修译文 |
| `glossary ... category missing` | 术语表字段缺失 | 补 `category` 与 `basis` |
| `locked term not in glossary` | 段内锁定了表外词 | 补进 `glossary` 或从 `locked_terms` 删除 |
| `status is success but some segments are untranslated` | 有未译段却报成功 | 改 `partial` 并写 `untranslated` |

## 7. checks

```json
{
  "segment_alignment": true,
  "conservation_pass": true,
  "coverage_declared": true,
  "conservation_segments": [
    {"seg_id": "S0008", "failed": [], "missing": {}}
  ],
  "conservation_failed_segments": [],
  "problems": []
}
```

`conservation_segments` 是逐段账本：每段列出失败的守恒类型与缺失 token；未译段记为 `failed: ["untranslated"]`。`conservation_failed_segments` 只收真正的守恒失败（不含未译），方便评审快速定位。

## 8. 文件与编码

- UTF-8，字段名英文，正文中文；不要写 BOM。
- 单个结果文件建议 <500KB；全目录 ≤50 个文本文件、合计 ≤2MB。
- 示例产物第一层加 `"EXAMPLE": true`；正式产物不得带。
