# 核对清单

## 1. 契约

- [ ] `case_id` 与 `case.json` 一致，没有用示例 id 冒充正式 id。
- [ ] `status` 是四个枚举之一；`status_reason` 能解释每一处缺口。
- [ ] `translation` 段序与 `segments.json` 一致，`source_text` 逐字相同。
- [ ] 每段 `source_location` 非空：`p.N / Sxxxx` 或 `para:Sxxxx`。
- [ ] `target_text` 为空时，`translation_status` 必须是 `untranslated`，且 `flags` 含 `no_text_layer` 或已列入 `untranslated`。
- [ ] `glossary` 每条有 `source_term`、`target_term`、`category`、`first_occurrence`（真实 `seg_id`）、`basis`；`locked_terms` 全部能在表中找到。
- [ ] `coverage` 五个桶齐全，`translated ≤ expected`。
- [ ] `conservation` 六项齐全，`pass` 为 true 或 `not_applicable`。
- [ ] `untranslated` 每条有具体 `reason`，且覆盖所有空 `target_text` 的段（`untranslated_complete` 通过）；`uncertainties` 不是套话。
- [ ] `checks` 至少含 `segment_alignment`、`conservation_pass`、`coverage_declared`、`problems`、`term_segment_violations`、`protected_token_failures`。
- [ ] 示例产物带 `"EXAMPLE": true`；正式产物不带。
- [ ] 中文排版过 `style_lint.py`：半角标点不连接中文、无叠字、引号/括号成对、无全角空格；每段 `notes` 非空（译法依据）。

## 1.1 中文排版（`references/style-guide.md`）

| 检查 | 判定 | 修法 |
| --- | --- | --- |
| 硬规则 | 半角 `, ; : ? !` 夹在中文之间、`的的/了了` 之类叠字、引号或括号不成对、全角空格 → `style_lint` 失败 | 按 guide 逐条改目标文本，不要改 lint |
| 提示规则 | 单句 >120 字、中英贴连 ≥6 处、整段英文、`％`、`notes` 缺失 → warning | 拆句、补空格、补译法依据；`--strict` 时算失败 |

## 1.2 术语锁与符号保护

| 检查 | 判定 | 修法 |
| --- | --- | --- |
| 文档级术语一致率 | 某术语在全文出现、译名一次都没用 → 硬失败 | 全文回填锁定译名 |
| 逐段术语锁 `term_segment_violations` | 某术语在**这一段**出现，但这一段译文没用锁定译名 → 记违例 | 就地改这一段，不要靠别处出现蒙混 |
| 公式/符号保护 `protected_token_failures` | 源段的 `$...$`、`\(...\)`、`R_ct` 在译文中找不到（忽略空格）→ 硬失败 | 原样粘回，不要翻译或重排下标 |
| 旧表冲突 `glossary_conflicts` | 同一源术语两个译名 → 必须记录并二选一 | 保留一个，另一条写 `resolution` 与 `resolved: true` |

`check --strict-terms` 会把逐段术语违例也升级为硬失败；正式交付前跑一次。

## 2. 六类守恒

| 类型 | 核对对象 | 常见错误 |
| --- | --- | --- |
| `numbers` | 数值、百分比、样本量、p 值、年份 | 把 `2.5×10-3` 写成 `0.0025`；漏掉区间端点 |
| `units` | `wt%`、`°C`、`h`、`kJ mol-1`、`m2 g-1` | 把 `wt%` 写成 `%`；漏掉 `-1` |
| `equation_numbers` | `(1)`、`(2a)` | 译文用全角括号但编号丢失；把编号当普通括号删掉 |
| `citation_markers` | `[12]`、`[3-5]`、`(Author, 2019)` | 改写成“文献 12”；合并两个引用 |
| `negation` | `not/no/never` 对 `不/未/无/从未` | 否定漏译；双重否定变肯定 |
| `modality` | `may/might/could/suggest` 对 `可能/或许/提示` | 升级成“将/会/必然”；把“提示”译成“证明” |

计数逻辑在 `scripts/common.py` 的 `conservation_pair()`：源文与译文分别抽取 token 多重集，逐项比对。它抓“漏写/改数/丢引用”，不判断语义是否完全等价；语义问题要人工复核。

## 3. 覆盖

| 桶 | 应包含 |
| --- | --- |
| `paragraphs` | 标题、章节标题、摘要、正文、结论 |
| `figure_captions` | `Figure/Fig/图` 题注 |
| `table_headers` | 表题 + 表头行（含竖线行） |
| `equations` | 独立公式行与编号行 |
| `references` | 参考文献条目 |

`expected` 来自 `segments.json` 的类型计数；`translated` 来自有 `target_text` 的段。两者不一致时，先查类型判定，再查是否漏译。

## 4. 审计命令

```bash
python scripts/selfcheck.py --result /app/output/result.json
python scripts/consistency.py check --result /app/output/result.json
python scripts/consistency.py check --result /app/output/result.json --strict-terms
python scripts/consistency.py export --result /app/output/result.json --out /app/output/bilingual.md
```

`selfcheck` 看契约与声明一致性；`check` 重算术语一致率、逐段术语锁、符号保护、六类守恒、覆盖，任何硬失败 exit 1。

## 5. 状态判定

- `success`：无未译段、六类守恒全过、术语无未解决冲突。
- `partial`：扫描页/未译段/未解决术语冲突/守恒失败，至少一项。
- `cannot_determine`：输入不可读、无 `case.json`、抽取不出文本。
- `refused`：要求改写数据、删段、伪造译文。

`assemble` 会在两种情况下自动把 `success` 降为 `partial`：存在未译段；六类守恒有 false。

## 6. 红线

- 不意译改写、不删段、不合并两篇文献的条件。
- 不把 `may/might` 统一译成“将/会”。
- 不改数字、单位、剂量、浓度、p 值。
- 不伪造 DOI、页码、作者、刊名。
- 不把扫描页“补写”成完整译文。
- 不复制他人 Skill 原文或预制答案。
