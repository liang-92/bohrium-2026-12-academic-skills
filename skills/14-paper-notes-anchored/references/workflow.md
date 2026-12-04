# 工作流：在 64 次请求与 900 秒内读完一篇论文

本文件给 Agent 用的操作顺序。目标不是“读完全文”，而是“用最少调用，产出可核验的完整笔记”。

## 0 预算分配（建议）

| 阶段 | 模型调用 | 时间 | 产出 |
|---|---|---|---|
| 索引 + 扫描 | 0 | <10s | `paragraph-index.json`、`candidates.json` |
| 骨架阅读 | 3–5 | 2–3 min | 章节列表、核心问题 |
| 重点精读 | 8–15 | 5–8 min | 方法、结果、局限的引句 |
| 填草稿 | 2–4 | 3–5 min | `notes-draft.json` |
| 校验修复 | 3–6 轮 | 3–5 min | 0 errors |
| 打包 + 自检 | 0 | <5s | `result.json`、`result.md/csv` |

总计 16–30 次模型调用，留一半余量给长论文与返工。`python scripts/notes.py prepare` 一次完成第 1、2 步和模板生成。

## 1 索引：先确认材料真的可读

```bash
python scripts/notes.py index --case /input/case.json --task /input/task.md
```

看输出：

- `section_quality: high/medium/low`：low 表示没识别到标题，需要按段落组织。
- `page_mode: pdf_pages/none`：none 表示不能写页码。
- `objects`：表格/图数量；`questions`：问题数量。
- `warnings`：扫描件、缺文件、无页码等。

如果 `sources` 里某篇 `status=missing`，不要猜内容；在 `uncertainty` 写清缺哪篇。

## 2 扫描：用候选决定读哪里

```bash
python scripts/notes.py scan
```

输出四类：

- `numbers`：按段落列数字，优先看 Results 与 Abstract。
- `limitations`：局限线索句，通常在 Discussion 末段。
- `strength`：因果/关联措辞，帮助定 `conclusion.strength`。
- `conflicts`：摘要 vs 正文候选；只当线索，必须回原文核对。
- `objects`：`readable` 与 `referenced_only`，决定图表降级。

## 3 骨架：读大纲与核心节

```bash
python scripts/notes.py read --outline
python scripts/notes.py read --section S02 --max-chars 3000   # Abstract
python scripts/notes.py read --section S08 --max-chars 4000   # Methods 核心
python scripts/notes.py read --section S11 --max-chars 3000   # Primary outcome
python scripts/notes.py read --section S15 --max-chars 3000   # Limitations
```

每读一节，在草稿的 `structure` 里写：

- `purpose`：这一节在论文里干什么（背景/设计/对象/干预/结局/结果/讨论/局限/结论）。
- `gist`：这一节说了什么，**不要写引句里没有的数字**。
- `location`：该节第一个段落的 `pid` + 标题引句。

## 4 精读：只读要引的句子

写 `results/limits/answers` 前，用 `--pids` 精确读：

```bash
python scripts/notes.py read --pids P0025,P0027,P0033
```

从输出整句复制 `quote`，同时记下 `pid/page/sid`。不要凭记忆写数字。

对每个结果，填：

- `claim`：一句话，包含比较对象、方向、点估计、CI/p（如果原文有）。
- `value/unit/direction`：三件套。
- `location`：pid + page + section + quote。

对每条局限，判断来源：

- 作者明确写的 → `author_stated` + 引句。
- 你发现的 → `reviewer_identified` + `basis`；声称“没报告”时用 `absence_check`。

## 5 冲突对账

`scan` 的冲突候选只作线索。候选会给出 `shared_metric` 与 `shared_units`；没有共同指标/单位的配对已经在扫描阶段排除。候选优先选 Results 正文段，其次才是 Table 表行/讨论复述；回原文仍要核对三件事：

1. 是否同一指标（都是 sitting time，不是 standing time）。
2. 是否同一时点（都是 12 周，不是基线）。
3. 是否同一比较（都是组间差，不是组内变化）。

三条都满足才写入 `conflicts`；两边都放引句，`status=unresolved`，`resolution_basis` 说明暂以哪边为准。

## 6 填草稿的顺序

推荐顺序（减少返工）：

1. `question` + `design` + `sample`：先定“研究什么、在谁身上、什么设计”。
2. `methods`：summary + conditions + measurements + statistics。
3. `results`：先写 3–5 条最重要的，确保每条有数字与引句。
4. `conclusion`：写强度与边界。
5. `limits`：先抄作者自述，再补复核者识别。
6. `structure`：12 个实质章节补齐。
7. `tables_figures`：可读/不可读/仅引用。
8. `answers`：逐题回答，qid 对齐。
9. `uncertainty`：材料缺口、冲突、降级、下一步。
10. `change_log`：读、扫描、冲突、降级、校验。

> `case.json` 是输入契约。`check`/`pack` 即使读到旧索引，也会用当前 case 的 `questions` 覆盖索引中的问题列表；case 没有 `questions` 时结果降级为 `partial`，不会因为旧索引仍有问题而误报 `success`。

## 7 校验与修复

```bash
python scripts/notes.py check --draft work/notes-draft.json
```

按错误码修：

- `E-ANCHOR-*`：引句/段落/页码/章节。
- `E-NUMBER-*`：数字不在引句。
- `E-UNIT/E-DIRECTION`：三件套缺失。
- `E-LIMIT-*`：来源/依据/证据。
- `E-SECTION-*`：章节覆盖。
- `E-ANSWER-*`：问题未答。
- `E-ABSENCE-*`：未报告声明与全文命中不一致。

每轮修完重跑，直到 `errors: 0`。警告可以保留，但要在 `uncertainty` 或 `validation.warnings` 里能解释。

## 8 打包与自检

```bash
python scripts/notes.py pack --draft work/notes-draft.json --out /app/output/result.json
python scripts/selfcheck.py --result /app/output/result.json
```

`pack` 会自动：

- 补页码/章节；
- 生成 `summary`（若草稿为空）；
- 生成 `evidence`（去重）；
- 写 `coverage/field_status/checks`；
- 生成 `result.md`/`result.csv`。

`selfcheck` 必须 exit 0。若失败：

- 结果级失败：按提示修 `result.json` 或草稿后重打包。
- 包体失败：文件数/大小/路径/`GITHUB_URL.txt`/SKILL.md frontmatter。

## 9 不同材料类型的注意点

### PDF

- 有文本层才有页码；扫描件会 `source_quality=low`。
- 双栏 PDF 可能段落顺序错乱；用 `read --outline` 检查章节是否合理。
- 表格可能被拆成多行；引表行时确认 `object` 与 `pid`。

### Markdown

- 标题层级决定 `sid`；没有标题时全部归 `S01`，需要按段落组织。
- 表格行是独立段落，可直接引。
- 无页码，全部 `not_reported`。

### 纯文本

- 按空行分段；标题启发式可能误判，`section_quality` 可能低。
- 无页码；引用时用 `pid`。

### JSON 段落集合

- 材料自带 `id` 会优先保留为 `pid`；没有则生成 `P0001`。
- 适合已有 OCR/转写结果的场景。

### JATS/XML、DOCX、HTML

- 抓标题与段落；复杂表格可能降级为文本。
- 页码通常没有，写 `not_reported`。

## 10 失败恢复

- `index` 失败：检查 `case.json` 的 `paper.path` 是否存在、扩展名是否支持。
- `read` 找不到章节：先 `--outline`，用 `sid` 或标题关键词。
- `check` 一直报同一错误：用 `read --grep` 找原句，确认不是跨段拼接。
- `pack` 拒绝：看 `validation.errors`，不要直接 `--force`；`--force` 只用于明确要交付 partial。
- 环境无 `pdftotext`：PyMuPDF/pdfplumber 仍可用；都不可用时报告 `cannot_determine`。

## 11 质量检查清单（交付前）

- [ ] 12 个实质章节都有 `structure` 或 `unread_sections`。
- [ ] 至少 3 条数值结果，每条有 value/unit/direction/quote。
- [ ] 作者局限 ≥1 条，复核者局限 ≥1 条（若材料确实没有作者局限，在 uncertainty 说明）。
- [ ] 摘要与正文数值一致，或有 `conflicts` 双边记录。
- [ ] 图表可读性逐项说明；`unable_to_read` 有 reason/impact。
- [ ] 每个 case 问题都有 `answers`，qid 对齐。
- [ ] `uncertainty` 覆盖冲突、缺失图表、缺失字段。
- [ ] `check` 0 errors；`selfcheck` exit 0。
- [ ] `result.json` 不含本机绝对路径；示例带 `EXAMPLE=true`，正式结果不带。

