# 命中判定与覆盖率口径

本文件对应 `scripts/normalize.py`、`scripts/dedupe.py`、`scripts/coverage.py` 的实现。读它可以复算每一条 `omissions`。

## 1. 规范化

| 对象 | 规则 | 失败时 |
| --- | --- | --- |
| DOI | 去 `https://doi.org/`、`http://dx.doi.org/`、`doi:` 前缀；去尾随 `.` `,` `;` `)`；小写；正则 `10\.\d{1,9}/\S+` 校验 | 返回 null，不猜 |
| 标题 | 去 HTML/JATS 标签；NFKC；小写；只保留字母、数字、CJK；空白折叠 | 空标题不参与匹配 |
| 作者 | `Family, Given` 取逗号前；`Family Initial` 识别末段缩写；复姓保留 `van der` / `de la`；去 Jr./III 与上标 | 返回空串，不做拼音猜测 |
| 年份 | 支持 `year` / `pubYear` / `issued.date-parts[0][0]` / `published-print` | 无年份不参与年份判定 |
| 来源 | `crossref` / `europepmc`（含 pubmed/pmc）/ `publisher`（含 elsevier/springer/wiley/acs/rsc/ieee 等）/ `unknown` | 记 unknown，不强行归类 |
| 语言 | `en` / `eng` 视为英文；`zh` / `chi` 等保留 | 缺语言不参与语言判定 |

## 2. 匹配状态

对每条参考记录，按以下顺序返回唯一状态：

| 状态 | 条件 | 计入分子 | 说明 |
| --- | --- | --- | --- |
| `doi_exact` | 规范化 DOI 相等 | 是 | 最高置信度 |
| `title_author_year` | 标题相似度 ≥0.96，且同第一作者或同年 | 是 | 常规元数据命中 |
| `fuzzy_title` | 标题相似度 ≥0.88，同第一作者，年份差 ≤1 | 是 | 允许标题小改写 |
| `version_match` | 标题相似度 ≥0.96，同作者/同年，DOI 不同，且一方为预印本 | 是 | 预印本/正式版，单列不计漏 |
| `needs_review` | 标题相似度 ≥0.80，未达自动纳入阈值 | 否 | 交人工裁决，写入 `needs_review` |
| `not_found` | 低于 0.80 或无候选 | 否 | 进入遗漏归因 |

标题相似度：`0.6 × Jaccard(实词集合) + 0.4 × SequenceMatcher`；标题实词 ≤2 时取两者最大值，避免短标题被 Jaccard 过度惩罚。

候选召回（blocking）：参考标题实词倒排、第一作者姓氏、年份 ±1、DOI 精确四路合并，避免全表两两比较。

## 3. 分母

两套口径同时给出：

- 可匹配口径：参考集去重后，满足“有 DOI”或“标题实词 ≥3”，且状态不是 `retracted` / `withdrawn` / `unavailable` 的记录数。主 `value` 用这套。
- 严格口径：全部去重参考记录数。`strict` 字段给出。
- 撤稿/不可得记录保留在参考集和严格口径，但不计入可匹配分母；`excluded_from_denominator` 会写明“撤稿/不可得，保留在参考集与严格口径”；无 DOI 且标题实词 <3 的记录另写“无法构造匹配键”。

分母绝不使用检索结果反推；`records` 只影响分子。

## 4. Wilson 区间

对 `k/n` 给 95% Wilson 区间：

\[
\frac{\hat p+\frac{z^2}{2n}\pm z\sqrt{\frac{\hat p(1-\hat p)}{n}+\frac{z^2}{4n^2}}}{1+\frac{z^2}{n}},\quad z=1.96
\]

小样本（如 16/23）必须带区间，不能只写 69.6%。

## 5. 人工裁决

`needs_review` 的典型来源：

- 标题被改写超过 12%，但作者与年份一致。
- 同一作者同年有多篇同主题论文，标题相似度落在 0.80–0.88。
- 中文/非拉丁标题与英文标题混排，词集合重叠低。

处置：在 `omissions` 保留 `review` 状态，`status` 降为 `partial`；人工确认后把结果写回 `records` 或 `needs_review_note`，不要直接改分子。

## 6. 去重与冲突

同一作品的多来源记录合并，稳定 `record_id` 由 DOI（无 DOI 时用标题+年份+第一作者）哈希得到，重复运行不变。

冲突字段：`doi` / `year` / `title` / `first_author` / `venue`。每个冲突记录：

```json
{"year": {"values": [2014, 2015], "sources": ["crossref:10.0000/ex.2014.003", "europepmc:10.0000/ex.2014.003"]}}
```

有冲突的记录在 `quality.verification` 记 `conflict`，不静默选一个年份。DOI 相同但年份差 ≥1 是典型“在线先发/正式卷期”差异，报告里要保留两个值。

## 7. 复算示例（合成示例）

- 参考集 24 条，其中 1 条无 DOI 且标题仅 2 个实词 → 可匹配分母 23。
- 命中 16 条：15 条 `doi_exact` + 1 条 `version_match`。
- 覆盖率 16/23 = 0.6957；严格口径 16/24 = 0.6667。
- Wilson 95% CI 约 [0.49, 0.84]。
- 8 条未命中：3 条检索词缺口、2 条时间窗、1 条语言、1 条元数据缺失、1 条本地导入时差。

这些数字来自 `examples/example_result.json`，是构造数据，不是真实案例。
