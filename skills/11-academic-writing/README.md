# grounded-manuscript-writer

把输入材料写成一篇能逐条回查的学术论文：先建材料索引，再定论证骨架，最后成稿并做事实核验。面向原创研究论文、期刊/会议初稿、课程论文、研究报告与已有草稿的补全改写。

## 安装

```bash
cp -r grounded-manuscript-writer /skills/weekly-skill
```

目录内已含 `SKILL.md`、`scripts/`、`references/`、`examples/`，无第三方依赖。

## 三步跑通

```bash
SKILL=/skills/weekly-skill
python3 "$SKILL/scripts/run.py" --input /input --work /app/work --out /app/output
# 第一次会打印 NEED_MANUSCRIPT，并生成 work/writing-plan.md
# 想从骨架起写：加 --draft-from-outline，先得到 work/manuscript.md（带【待写】占位段）
# 把论文写成 work/manuscript.md（推荐）或 work/manuscript.json，再跑一次即完成
```

`work/manuscript.md` 用 `##` 分节即可，`run.py` 会自动调用 `md2json.py` 转成结构、拆参考文献、抽限制句，并生成 claim/evidence。也可单独跑：

```bash
python3 "$SKILL/scripts/md2json.py" --work /app/work --argument auto
```

`--draft-from-outline` 只写章节职责、论证节点与参考文献占位；所有占位段都标
`【待写】`，不覆盖已有 `work/manuscript.md`，也不把占位内容当结果。若未替换占位段
就重跑，`run.py` 打印 `SKELETON_UNFILLED` 并停在 `md2json` 之前，不会把骨架装配成
正式稿。它的作用是减少手工搭 JSON 的首稿成本，最终仍需模型按材料填段并重跑核验。

也可以分步执行：

```bash
python3 "$SKILL/scripts/material_index.py" --input /input --work /app/work --out /app/output
python3 "$SKILL/scripts/outline.py" --input /input --work /app/work
# 写 work/manuscript.json 与 work/argument.json
python3 "$SKILL/scripts/draft_check.py" --work /app/work --out /app/work/fact_check.json
python3 "$SKILL/scripts/refstyle.py" --input /input --work /app/work --style auto
python3 "$SKILL/scripts/assemble.py" --case /input/case.json --work /app/work --out /app/output
python3 "$SKILL/scripts/selfcheck.py" --result /app/output/result.json
```

`selfcheck` exit 0 表示中文 28 项、英文 31 项断言全过（英文额外核验被动语态比例、冠词误用和术语混用）。`draft_check` 的 `all_pass=false` 时，`assemble` 自动把状态降为 `partial`，不会假装成功。

## 任务类型分流

`run.py` 先读 `task.md` 判断产物类型，再决定要查哪些项：

| 任务说法 | `task_type` | 行为 |
|---|---|---|
| 写整篇论文（默认） | `full` | 六节齐全、摘要 ≥80 字、参考文献、图表与数值全查 |
| "只写讨论/仅写方法/只要摘要" | `section` | 只要求点名的章节；其他章节缺失不算缺陷，`target_sections` 记录目标；只写摘要时允许 `sections=[]` |
| "统一参考文献格式/只改引用格式" | `reference_format` | 不要求正文，只输出 `references_formatted`、`references_style`，逐条标缺失字段 |
| 双语（`title_en`/`abstract_en`） | `full` | 契约里的 `title_en`/`abstract_en`/`glossary` 等字段从稿件对象镜像到 `output_contract`，不落 `null` |

整篇任务即使写了"参考文献"也不会误判成纯格式任务——只有明确的"只/仅/统一/转换/APA"等说法才走 `reference_format`，否则缺稿仍如实 `cannot_determine`。

## 输入

- `/input/case.json`：案例元信息，可能含 `output_contract.fields`。
- `/input/task.md`：章节、字数、引用制、语言、伦理要求。
- `/input/materials/`：方案、数据表、文献、图注、草稿，递归扫描。

不假设目录结构；`.txt .md .csv .tsv .json .yaml .yml .html .xml` 直接读。PDF 依次尝试
`pdftotext`、`pypdf`/`PyPDF2`、`pymupdf`/`fitz`、`pdfminer`，都没有或没有文本层时按缺失处理并写入
`warnings`；DOCX 用 zip+XML 读，不依赖 python-docx。

## 输出

`/app/output/result.json` 的必备字段：

```text
case_id, status, status_reason
result.manuscript {title, abstract, sections[], figures[], tables[], references[], limitations[]}
result.argument_map[] {claim_id, claim, section, status, support}
result.evidence[] {claim, value, location, quote}
result.fact_check {checks, issues, counts, all_pass}
result.limitations[]
result.references_formatted[], result.references_style   # 引用格式任务时附带
task, task_type, target_sections                          # 原任务文本 / full / section / reference_format
uncertainties[], checks, contract_coverage, output_contract, provenance, EXAMPLE
```

同时写 `manuscript.md`、`fact-check.md`、`review.md`（章节字数、论证覆盖、引用矩阵、数值出处）
与 `references.md`（重排后的文献表），方便人复核。

## 核验覆盖

30+ 条 issue code，分 critical / major / minor：

- 结构：缺节、空节、顺序、标题、摘要长度、摘要数值不在正文。
- 引用：悬空引用、未被引用条目、重复 id、编号不连续、字段缺失、DOI 不在材料、题名无出处。
- 格式：换引文样式后字段丢失（`reference_field_lost`）；`α=0.05`、`95% CI` 等约定常数不算"无出处数值"。
- 图表：悬空引用、未被引用、编号不连续、图注缺失。
- 数值：不在材料、近似但不相等、单位无出处、结果数值无 evidence。
- 论证：claim 字段缺失、supported 无 support、计划写成已完成。
- 质量：局限套话、伦理缺失、字数超限/不足。
- 风格（建议性）：中式英语、套话、模糊限定、超长句、同段重复。

完整表见 `references/fact-check-rules.md`。

## A/B 对照口径（不伪造模型分）

本仓库不调用模型，不能声称跑过"裸模型写 5 节 vs 本 Skill"的模型分。可复现的终态指标如下：

| 示例 | 字数 | 文献 | claim | 数值 | evidence | numbers_have_evidence | citations_bidirectional |
|---|---:|---:|---:|---:|---:|---|---|
| 中文 `examples/` | 1128 | 2 | 6 | 44 | 12 | true | true |
| 中文长稿 `examples_long/` | 3024 | 2 | 13 | 58 | 17 | true | true |
| 英文 `examples_en/` | 893 | 8 | 13 | 80 | 36 | true | true |

做真正的裸模型 A/B 时，用同一 `case.json`、`task.md`、`materials/` 跑两遍：A 不加载本
Skill，直接把 5 节写成 `manuscript.md`；B 走 `run.py` 的索引 → 骨架 → 核验 → 装配。
统计两项即可：数值溯源率 = `evidence` 覆盖的正文数值 / 正文数值总数；引用双向率 =
正文 `[n]` 与文献表双向一致的条目 / 文献总数。A 组没有材料索引与事实核验，B 组由
`draft_check` 给出 `numbers_sourced`、`citations_bidirectional` 布尔值和 `issues[]`。
不要把本表的示例数字当成平台分或模型对比分。

## 设计要点

1. **材料索引先于写作**：每个数值、单位、DOI、图注、标题行都带 `rel:line`；`number_index` 用 Decimal 归一，`42.0` 与 `42` 视为同一值。
2. **论证骨架先于句子**：6 个节点（problem/gap/method/result/significance/limitation）+ claim/evidence 双表，避免“先写漂亮话再找证据”。
3. **契约逐字镜像**：`case.json` 声明的字段名通过别名与点路径映射；映射不到写 `null` 并降级，不交空结果。
4. **四态明确**：`success / partial / cannot_determine / refused`；材料不足时保留索引与骨架，不臆造正文。
5. **确定性脚本**：全部标准库文本处理，不调用模型、不联网，运行预算可控。
6. **形状先容错再评判**：稿件字段写成字符串/`null`、参考文献写成一行，都先被 `common.normalize_manuscript` 塑成文档类型，再由规则判对错——不会因为 JSON 形状直接崩在异常上。

## 示例

`examples/` 是 EXAMPLE-C11 全链路演示（中文），`examples_en/` 是英文对照（APA、5 节、893 词、8 条文献、13 条 claim），`examples_long/` 是 3024 词中文长稿（5 节、2 条文献、13 条 claim，`word_limit` 与 `sections_balanced` 均为 true），含案例、任务、材料、成稿、结果快照。复现命令与期望输出见各目录下的 `README.md`（`examples_long/` 无独立 README，按本节命令复现）。示例中所有文献、批号、数值均为合成演示数据，`example_result.json` / `example_result_en.json` / `example_result_long.json` 标 `EXAMPLE: true`，不得当作真实研究引用。

## 自测

```bash
python3 scripts/draft_check.py --selftest
# PASS ×12（含英文标题 "Introduction" 不被当成罗马数字 "I"），exit 0
python3 scripts/style_lint.py --selftest
# PASS ×3，exit 0
python3 scripts/refstyle.py --selftest
# PASS ×7（GB/T 7714 / APA / Vancouver / MLA / APA 姓名往返 / GB 中文条目卷期页解析 / APA 尾注），exit 0

python3 scripts/selfcheck.py --result examples/example_result.json \
  --case examples/case.json --materials examples/example_materials.json
# SUMMARY pass=28 fail=0，exit 0

python3 scripts/selfcheck.py --result examples_en/example_result_en.json \
  --case examples_en/case_en.json --materials examples_en/example_materials_en.json
# SUMMARY pass=31 fail=0，references_style=apa，exit 0（含三项英文专属断言）

python3 scripts/selfcheck.py --result examples_long/example_result_long.json \
  --case examples_long/case_long.json
# SUMMARY pass=28 fail=0；字数 3024，word_limit 与 sections_balanced 均 true

python3 scripts/selfcheck.py --selftest
# SELFTEST pass=20 fail=0，exit 0
```

没有成稿时 `selfcheck` 不再刷一屏 FAIL：内容类断言显示 `SKIP`，只留 1 条
`manuscript_present` 说明"补稿后重跑"，Summary 形如 `pass=6 fail=1 skip=19`。

`selfcheck.py --selftest` 起五个临时工程端到端跑 `run.py`：Markdown 快车道（含
`result.manuscript.title`/`review` 这类点路径契约）、空输入、`work/manuscript.json`
是坏 JSON 的情况、双语任务（`title_en`/`abstract_en`/`glossary` 必须原样出现在结果里），
以及单节讨论（`sections[].paragraphs` 里的 `[1]` 必须触发材料文献注入，`target_sections`
必须为 `["discussion"]`）。它断言的是终态而不是"没崩"：该 success 的必须 success 且
自检项全过，坏 JSON 必须打印 `BAD_MANUSCRIPT` 并停在可修复的状态。

反例覆盖：缺节、悬空引用、悬空图引用、数值无出处、计划写成已完成。

## 边界

- 不做统计重算，只核对材料数值与单位。
- 不做文献检索，只用材料条目；没有就写“证据有限”，不造引用。
- 不做图表渲染，只写图注与正文引用。
- 规则守卫不等于同行评审；期刊格式细节需人工复核。
- 示例不是真实研究，不能用于临床、政策或商业决策。

## 文件清单

```text
SKILL.md
README.md
NOTES.md
GITHUB_URL.txt
references/{material-map,argument-skeleton,fact-check-rules,output-contract,writing-playbook,style-guide}.md
scripts/{common,material_index,outline,md2json,draft_check,style_lint,refstyle,assemble,selfcheck,run}.py
examples/{case.json,task.md,manuscript.json,argument.json,README.md,
          example_result.json,example_materials.json,example_fact_check.json,
          example_outline.json,example_writing_plan.md,example_review.md,
          example_references.md,example_manuscript.md,materials/*}
examples_en/{case_en.json,task.md,manuscript_en.md,README.md,
             example_result_en.json,example_materials_en.json,materials/*}
examples_long/{case_long.json,task_long.md,manuscript_long.md,
               example_result_long.json,materials/protocol.md}
```

