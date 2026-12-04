# 术语政策

## 1. 一源一译

同一个源术语在全文只能有一个目标译名。允许的差异只有：

- 单复数、大小写（`Catalyst` / `catalysts` 视为同一条）；
- 缩写与全称（首次出现给全称，后文可用缩写）；
- 官方译名与原文并列（如 `Pd/zeolite` 保留 `Pd`）。

锁定流程：

1. `extract_terms.py` 产出候选与预填；
2. 人工确认域内术语，写进 `fill.json` 的 `glossary_targets`；
3. `consistency.py` 把每个 `source_term` 归一（NFKC + casefold）后只保留一个 `target_term`；
4. 译文里的 `locked_terms` 必须来自最终 `glossary`。

## 2. 缩写

首次出现必须展开：

```
Temperature-programmed oxidation (TPO)
→ 程序升温氧化（TPO）
```

`glossary` 同时收全称与缩写两条：

- `Temperature-programmed oxidation` → `程序升温氧化`
- `TPO` → `TPO`（缩写保留拉丁字母）

后文统一用 `TPO`；不要把 `TPO` 译成“程序升温氧化”再与缩写混用。

## 3. 专有名词

| 类别 | 处理 |
| --- | --- |
| 材料/合金 | `AA2024`、`Q235` 原样保留 |
| 仪器/软件 | 官方名保留，必要时括号注中文 |
| 基因/蛋白 | 官方符号保留，中文名放括号 |
| 公司/机构 | 官方译名或原文；不确定写 `uncertainties` |
| 计量单位 | 符号原样保留（`wt%`、`°C`、`h`） |

## 4. 类别

`category` 只用以下六个值：

- `term`：一般术语；
- `method`：方法、表征手段；
- `material`：材料、试剂、催化剂；
- `metric`：指标、变量；
- `abbreviation`：缩写；
- `agent_added`：翻译过程中新增、原候选表没有的词。

类别影响评审对“术语表是否覆盖方法/材料/指标”的判断，不要全部写 `term`。

## 5. 冲突

同一源术语出现两个译名时：

1. 以首次出现、且有定义/上下文的译名为准；
2. 在 `result.glossary_conflicts` 记录 `source_term`、`target_terms`、`resolution`、`resolved`；
3. 在 `uncertainties` 写一句为什么选它；
4. 全文统一替换为保留的译名，再跑 `consistency.py check`。

示例：

```json
{
  "source_term": "carbonaceous deposit",
  "target_terms": ["碳质沉积物", "积碳沉积物"],
  "resolution": "kept the locked term '碳质沉积物'; fill variant rejected",
  "resolved": true
}
```

未解决的冲突不能写 `success`；至少 `partial`，并在 `status_reason` 说明。

## 6. 禁止

- 同一术语在不同段落换译名；
- 把缩写当普通词硬译；
- 把 `may/might` 升级成“将/会/必然”；
- 为了术语表好看而收录原文没有出现的词；
- 把通用词典释义当“已锁定”而不给 `basis`。
