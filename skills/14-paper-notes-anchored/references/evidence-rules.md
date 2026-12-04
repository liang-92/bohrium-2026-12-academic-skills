# 证据规则：引句、数字、页码、缺失

本文件解释 `audit.py` 的判定逻辑，帮助你一次写对，而不是反复猜错误码。

## 1 引句（quote）

### 1.1 什么是合格引句

- 从 `read` 输出里**整句或完整从句**复制，长度 ≥8 字符。
- 必须能在指定 `paragraph` 的 `text` 中找到。
- 表格行可以整行复制，算合格引句。
- 英文引号/破折号/空格会被归一化，但**词序与词形不能变**。

### 1.2 归一化做了什么

`common.norm` 会：

- NFKC 归一化（全角转半角、兼容字符）；
- 统一破折号：`– — −` → `-`；
- 统一引号：`“”‘’` → `"'`；
- 压缩连续空白为单空格；
- 不改变字母大小写（匹配时用 `norm_key` 再小写）。

`quote_match` 先试 exact，再试 space_insensitive（去掉所有空格）。因此：

- `−28.4` 可以匹配 `-28.4`；
- `p = 0.002` 可以匹配 `p=0.002`；
- 但 `reduced sitting time by 28.4` 不能匹配 `sitting time decreased by 28.4`——词形变了。

### 1.3 常见失败

| 现象 | 原因 | 修法 |
|---|---|---|
| `E-ANCHOR-QUOTE` | 改写、翻译、跨段拼接 | 回到 `read --pids` 整句复制 |
| `E-ANCHOR-RELOCATED` | 引句在别的段落 | 按提示改 `paragraph` |
| `E-ANCHOR-SHORT` | 只引了 `p=0.002` 这种短片段 | 引完整从句 |
| `E-ANCHOR-MISSING` | 没写 quote | 补引句；确实无原文时改用 `not_reported` |

### 1.4 引句与结论的关系

脚本只保证“这句话在原文里”，不保证“这句话支持你的结论”。写作时自己检查：

- 引句是否包含结论的主语、比较对象、方向；
- 是否把“相关”写成“导致”；
- 是否把亚组结果写成总体结果；
- 是否把摘要数字当成正文数字。

## 2 数字（number ledger）

### 2.1 规则

对 `claim` 与 `quote` 分别抽数字，做缩放匹配：

- 千分位：`1,234` → `1234`；
- 正负号：`−28.4` / `-28.4` 视为同一个；
- 科学计数：`1.2 × 10^3`、`1.2e3`；
- 百分号：`28.4%` 与 `28.4` 视为同值但保留 `%` 语义；
- 中文缩放：`万`、`亿`、`million`、`billion`；
- p 值：`p=0.002`、`p < 0.05`、`p=0.21`；
- 区间：`−41.2 to −15.6` 会抽两个数。

### 2.2 什么时候报错

- `kind` 是 `result/conclusion/answer/limit/condition/measurement/statistics`：缺失数字 → `E-NUMBER-NOT-IN-QUOTE`。
- 其他字段（如 `methods` 摘要、`structure` gist）→ `W-NUMBER-NOT-IN-QUOTE` 警告。
- 派生值：`location.derived=true` + `location.derivation="..."` → 降为 `W-NUMBER-DERIVED`。

### 2.2.1 数值与方向回查

- 数值结果的 `value` 必须逐字出现在同一 `location.quote`；`-28.0` 不能替代 `-28.4`，否则 `E-VALUE-MISMATCH`。
- `direction` 必须和 `value`、95% CI、原文动词三者一致：
  - CI 全正（如 `8.9 to 30.5`）→ `increase`；
  - CI 全负（如 `-41.2 to -15.6`）→ `decrease`；
  - CI 跨 0（如 `-2.1 to 6.3`）→ 才允许 `no_change`；
  - CI 全负却写 `no_change`，或 CI 全正却写 `decrease` → `E-DIRECTION-MISMATCH`。
- 方向不靠“数值正负”单独判断：负号只说明差值为负，是否“下降”还要看指标语义；因此 CI 与原文动词优先。
- 表格行的 `value` 若取自组间差列，也要把该列数字写进 quote，不能只引行标题。

### 2.3 派生值怎么写

例：样本 108/132 = 81.8%，但原文只写 108 与 132。

```json
{
  "claim": "完成随访 108 人（随机 132 人，完成率 81.8%）",
  "location": {
    "paragraph": "P0023",
    "quote": "Of 132 randomized participants, 108 completed the 12-week assessment",
    "derived": true,
    "derivation": "81.8% = 108 / 132"
  }
}
```

不加 `derived/derivation`，`81.8` 会被判缺失。

### 2.4 不要把“显著”当结果

```json
// 不合格
{"claim": "干预显著降低了久坐时间", "value": "not_reported", "unit": "", "direction": "decrease"}
```

```json
// 合格
{"claim": "干预组久坐时间下降 28.4 min/day（p=0.002）", "value": "-28.4", "unit": "min/day", "direction": "decrease"}
```

`E-SIGNIFICANCE-ONLY` 的判定：claim 含 `significan/显著`，且 claim+value 里没有任何数字。

## 3 页码（page）

- 材料有 PDF 页码：`page` 写整数，且必须等于该段落实际页码。
- 材料无页码（Markdown/TXT/JSON）：只能写 `not_reported`。
- 写整数但材料无页码 → `E-ANCHOR-PAGE`。
- 写整数但与段落页码不符 → `E-ANCHOR-PAGE`，提示实际页码。
- 不写 `page` 但材料有页码 → `W-PAGE-MISSING`，`pack` 会用段落页码补齐。

页码不是主键。跨页段落以起始页为准；不要用“第 3 页”这种估算。

## 4 章节（section）

- `section` 写 `sid`（`S03`），不是标题。
- 段落必须属于该 `sid`，否则 `E-ANCHOR-SECTION`。
- `structure` 的 `section` 可用 `sid`、标题或编号；`_section_ref` 会解析。
- 纯容器标题（`2 Methods`、`3 Results`、`4 Discussion`）如果没有正文，可以放 `unread_sections`，写“由子节覆盖”。

## 5 图表（object）

- `location.object` 写 `Table 2` / `Fig. 1`。
- 引表格行时，`paragraph` 指向表行 `pid`，`object` 指向表号。
- 对象不在索引里但在正文被引用：在 `tables_figures` 加条目 + `referenced_at.location`，否则 `E-OBJECT-UNKNOWN`。
- 只有题注：`readable=unable_to_read` + `reason`；不要写“如图所示”的结论。

## 6 缺失证据（absence_check）

用于“作者没报告/没做”的主张。结构：

```json
{
  "terms": ["sample size", "power calculation", "样本量计算", "检验效能"],
  "scope": "full_text",
  "hits": 0
}
```

- `scope`：`full_text` 或 `Sxx`（单节）。
- `hits` 必须等于脚本实际命中数；不一致报 `E-ABSENCE-MISMATCH`。
- `scope` 必须是 `full_text` 或存在的章节号；不存在的范围报 `E-ABSENCE-SCOPE`。
- 检索是 `norm_key` 子串匹配，大小写不敏感；`power` 可能命中 `powered`，选词要具体。
- `absence_check` 只能证明“这些词没出现”，不能证明“这个概念不存在”；在 `basis` 写清检索策略与局限。

## 7 答案（answers）

- 每个 case 问题都要有条目；`qid` 对齐。
- `answered` 必须有引句；答案里的数字同样走数字账本。
- `not_reported` 建议给 `absence_check`，并在 `uncertainty` 写“问题 Qx 未报告”。
- `cannot_determine` 用于材料不足、无法判断的情况，不等于“没找”。

## 8 状态与证据的联动

- `status=success`：`evidence.verified == evidence.claims`，`validation.errors=[]`，`checks` 全 true。
- `status=partial`：允许有错误，但必须在 `validation.errors` 与 `uncertainty` 说明；关键图表 `major` 不可读会强制 partial。
- `status=cannot_determine`：通常没有可读段落，或核心字段无法确定。
- `status=refused`：显式拒绝，需写理由。

## 9 快速排查顺序

1. 看 `validation.errors` 第一条的 `path`，定位字段。
2. 若是 `E-ANCHOR-*`：`read --pids` 重新复制引句。
3. 若是 `E-NUMBER-*`：把 claim 里的数字逐个对照 quote；删掉无法回溯的数字。
4. 若是 `E-SECTION-*`：`read --outline` 看章节，补 `structure` 或 `unread_sections`。
5. 若是 `E-ANSWER-*`：补 `answers[]`，确保 `qid` 对齐。
6. 最后跑 `selfcheck --result`，确认包体与结果都过。
