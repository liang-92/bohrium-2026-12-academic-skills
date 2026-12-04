---
name: grounded-manuscript-writer
description: 把输入材料写成可回查的学术论文，适用于原创研究论文、期刊/会议投稿初稿、课程论文、研究报告的成稿与改写；需要摘要、引言、方法、结果、讨论、结论、参考文献齐全，且每个数值、文献、图表引用都能落到材料原文；也适用于只写单节、只写摘要、中英双语摘要或只统一参考文献格式（GB/T 7714、APA、Vancouver、MLA）的轻量任务。不适用于纯文献综述（无原始数据）、需要编造数据或代写的请求。
---

# 接地式学术论文写作

## 0. 何时用

用：用户给了一批材料（方案、数据表、文献、图注、草稿、任务说明），要求写成一篇结构完整的论文/研究报告；或要求把已有草稿补全、改写、核对引用与数值。

不用：没有材料却要求“写一篇能发表的论文”；要求编造数据、文献、DOI、伦理批号；只做 PDF/Word 格式转换；纯综述且无原始数据（可改用文献综述流程）。

## 1. 输入

平台约定：

- 运行输入：`/input/case.json`、`/input/task.md`、`/input/materials/`
- 工作目录：`/app/work`
- 产物：`/app/output/result.json`

本 Skill 不假设 `case.json` 的字段名，也不假设材料目录结构：递归扫描 `/input` 全部文本，按角色分类。支持 `.txt .md .csv .tsv .json .yaml .yml .html .xml`；`.pdf` 用 `pdftotext` 可选降级，`.docx` 用 `python-docx` 可选降级，缺库时跳过并在 `warnings` 记录。

## 2. 输出

`/app/output/result.json` 必须含：

- `case_id`
- `status`：`success / partial / cannot_determine / refused`
- `status_reason`
- `result.manuscript`：`title / abstract / sections[] / figures[] / tables[] / references[] / limitations[]`
- `result.argument_map[]`：`claim_id / claim / section / status / support`
- `result.evidence[]`：`claim / value / location / quote`
- `result.fact_check`：`checks / issues / counts / all_pass`
- `result.limitations[]`
- `uncertainties[]`
- `checks`（布尔）
- `contract_coverage`：`declared / mapped / missing`
- `output_contract`：逐字镜像 `case.json` 声明的字段
- `provenance`、`EXAMPLE`（示例必须为 true）

同时写 `manuscript.md`（可继续编辑的全文）与 `fact-check.md`（问题清单）。

## 3. 执行流程

### 快捷入口

```bash
python3 scripts/run.py --input /input --work /app/work --out /app/output
# 不想从空白页起写，可加 --draft-from-outline：
# 生成 work/manuscript.md 的章节骨架（带【待写】占位段），替换后重跑
```

第一次运行：索引 → 骨架 → 写 `work/writing-plan.md` 与早期 `partial result.json`，打印 `NEED_MANUSCRIPT` 后退出。加 `--draft-from-outline` 时改为写 `work/manuscript.md` 骨架并打印 `SKELETON_READY`；骨架里有章节职责与论证节点，但所有占位段都标 `【待写】`，不能当结果提交。把成稿写成 `work/manuscript.md`（推荐，`#`/`##` 标题分节，脚本自动转 JSON 并生成 claim/evidence），或手写 `work/manuscript.json` + `work/argument.json`，再重跑：自动核验 → 装配 → 自检。手写 JSON 却漏了 `argument.json` 时，第二次运行会打印 `NEED_ARGUMENT` 并停在核验前，不会给出自检失败的结果。也可按下面 Step 0–7 分步执行。

### 推荐写法：先写 Markdown

模型直接手拼嵌套 JSON 容易因为一个括号丢失整篇稿。把论文写成普通 Markdown：

```markdown
# 论文标题

## Abstract

## 1 引言

## 2 材料与方法

## 3 结果

## 4 讨论

## 5 结论

## References

1 作者. 2020. 题名. 期刊
```

再跑 `python3 scripts/md2json.py --work /app/work --argument auto`：自动识别中英文标题（`摘要/引言/方法/结果/讨论/结论/参考文献/局限`）、把 `Table 1.`/`图1` 归入图表、把参考文献行拆成 `authors/year/title/journal/doi`、从讨论/结论抽取限制句；`--argument auto` 还会把带数值的结果句建成 claim，并逐值回查材料行生成 evidence。示例见 `examples/example_manuscript.md`（同一份稿走通 28/28 自检）。

### Step 0：读任务与材料

```bash
SKILL=/skills/weekly-skill
python3 "$SKILL/scripts/material_index.py" --input /input --work /app/work --out /app/output
python3 "$SKILL/scripts/outline.py" --input /input --work /app/work
cat /app/work/brief.md
```

产出 `work/materials.json`、`work/brief.md`、`work/outline.json`、`work/writing_template.json`、`work/writing-plan.md`。此时 `output/result.json` 是早期 `partial`，只含索引，不含正文。

### Step 1：定骨架

读 `work/outline.json`：

- `required_sections`：任务要求的章节（中英文别名已归一）。
- `constraints`：字数区间/上限、引用格式、语言、genre、是否需要伦理。
- `nodes`：problem → gap → method → result → significance → limitation 六个论证节点。
- `gaps`：材料缺项（如图表、样本量、统计方法），写正文时必须避开或标不确定。
- `work/writing-plan.md`：按章节列出要写的节点、可用数值/文献位置、缺口与交稿顺序；成稿前先读它。

### Step 2：写 claim 与 evidence

在 `work/argument.json` 里先写 `argument_map` 与 `evidence`，再写正文。规则见 `references/argument-skeleton.md`：

- 每条 claim 标 `supported / weak / unsupported`；`supported` 必须有 `support`（`file:line` 或 `[n]`）。
- 每条 evidence 的 `quote` 必须逐字来自材料行，`location` 写 `rel:line`。
- 派生值写 `derived: true` 与 `inputs`。

### Step 3：成稿

写 `work/manuscript.json`，字段见 `references/output-contract.md`。写法见 `references/writing-playbook.md`：

`work/argument.json` 必须与 `manuscript.json` 同时存在。`run.py` 会在装配前检查：`manuscript.json` 里没有 `argument_map` / `claims` / `evidence`，且 `work/argument.json` 缺失时，打印 `NEED_ARGUMENT` 并停在这一步（此时 `result.json` 是 `status=partial`，reason 写明等待成稿与核验），不会产出注定自检失败的结果。补齐方式：写 `work/argument.json`，或改用 `work/manuscript.md` 让 `md2json.py --argument auto` 一次生成两个文件。

- 方法/结果先写，引言/讨论后写，摘要/结论最后写。
- 结果只报告，不解释；讨论再解释。
- 阴性结果写“未观察到显著差异”，不写“无效/有效”。
- 数字保留材料精度；摘要数值必须能在正文找到。
- 局限每条落到样本/设计/随访/剂量/人群/统计等具体维度。

### Step 4：事实核验与风格建议

```bash
python3 "$SKILL/scripts/draft_check.py" --work /app/work --out /app/work/fact_check.json
python3 "$SKILL/scripts/style_lint.py" --work /app/work --out /app/work/style.json
python3 "$SKILL/scripts/refstyle.py" --input /input --work /app/work --style auto
```

`refstyle.py` 处理"引用/格式"这一小类任务：把 `manuscript.json` 的 `references`（或
materials 里的参考文献文件）统一成 GB/T 7714-2015 / APA 7 / Vancouver / MLA 9 之一，
样式从 task.md 的 `GB/T 7714`、`APA`、`author-year`、`Vancouver`、`MLA` 等字样自动判定，
也可 `--style` 指定。它只重排已有字段：缺卷期页/DOI 就留空并写进 `missing_fields`，
绝不为凑格式编造；每条格式化结果都要通过"原字段逐词仍在"的复核，丢了字段就报
`reference_field_lost`。产物 `work/references.json` 会被装配成
`result.references_formatted` 与 `output/references.md`，只做引用格式的案例可直接取用。
这类案例不需要正文：`run.py` 从 task.md 识别"只/仅/统一/转换+参考文献"或显式样式名后走
`reference_format` 分支，跳过章节与论证断言，只核验文献表与契约字段。

规则与修复顺序见 `references/fact-check-rules.md`。`critical` 必须先修；`major` 至少修到不影响结论；`minor` 可保留但要在 `uncertainties` 说明。`style_lint` 是建议性的：它给句级改写方向（中式英语、套话、模糊限定、长句、重复），不阻塞交付，不改写事实。

### Step 5：装配

```bash
python3 "$SKILL/scripts/assemble.py" --case /input/case.json --work /app/work --out /app/output
```

产出 `output/result.json`、`output/manuscript.md`、`output/fact-check.md`、`output/review.md`（章节字数、论证覆盖、引用矩阵、数值出处表）。装配时：

- 契约字段按 `ALIASES` 做别名与点路径映射；映射不到写 `null`、记 `missing`、状态降 `partial`。
- `fact_check.all_pass=false` → `partial`。
- 没有 `manuscript.json` 或章节为空 → `cannot_determine`，保留索引与骨架，不臆造正文。

### Step 6：自检

```bash
python3 "$SKILL/scripts/selfcheck.py" --result /app/output/result.json
# 有案例与索引时加严：
python3 "$SKILL/scripts/selfcheck.py" --result /app/output/result.json \
  --case /input/case.json --materials /app/work/materials.json
# 可选：五个端到端形状 + 术语规则回归（Markdown 快车道 / 空输入 / 坏 JSON / 双语 / 单节引用注入）
python3 "$SKILL/scripts/selfcheck.py" --selftest
```

28 项中文断言 + 3 项英文专属断言（被动语态比例、明显冠词误用、IL-6/TNF 术语混用），覆盖结构、摘要、引用双向、图表、claim、evidence、fact_check、checks 全 true、契约覆盖、局限具体、success 一致性。exit 0 才算通过。
没有成稿时（`sections` 为空）内容类断言转 `SKIP`，只留 1 条 `manuscript_present`，Summary 形如 `pass=6 fail=1 skip=19`——这是预期降级，补 `work/manuscript.md` 后重跑即可。

### Step 7：交稿

`result.json` 是唯一必需产物；`manuscript.md`、`fact-check.md`、`review.md`、`references.md` 供人复核。不要提交示例结果，不要把 `EXAMPLE` 改成 false 冒充真实研究。

### 任务类型不是"整篇论文"时

固定案例只说"完成指定的学术写作、修改、格式、引用、双语或结构化产物"。同一套脚本按下面的写法适配，不用改代码：

| 案例要求 | 怎么写 | 交付字段 |
|---|---|---|
| 只写某一节（如讨论） | `manuscript.md/json` 只放该节即可；`run.py` 从 task.md 识别"只写/仅写+节名"，把目标章节传给 `draft_check`，其他章节缺失不算缺陷（`task_type=section`）；本节带 `[n]` 而没写 References 时，自动从材料文献表补条目，避免正常引用被判 `citation_without_reference` | `result.manuscript`、`result.text` |
| 统一参考文献格式 | 不必写正文；`run.py` 识别"只/仅/统一/转换+参考文献"或 APA/GB 等样式名后走 `reference_format` 分支，`refstyle.py` 按 task.md 自动选样式，缺字段逐条标出 | `result.references_formatted`、`output/references.md` |
| 中英双语摘要 | `manuscript.json` 加 `title_en` / `abstract_en`；`assemble` 原样透传并映射到 `output_contract`，不翻译（翻译由 Agent 写，脚本只核数值与术语一致） | `result.manuscript.abstract_en`、`output_contract.title_en` |
| 结构化清单（图表清单、术语表） | 写进 `manuscript.json` 的 `tables`/`figures`/`glossary`，图注编号由 `draft_check` 核对 | `result.manuscript` |
| 只做引用核对 | 不写正文也可以：`references` 齐全 + `draft_check` 的 `citations_bidirectional` / `reference_title_unsourced` 就是交付依据 | `result.fact_check` |

### 脚本不可用时

若运行环境不允许执行脚本，按同一顺序手写，并在 `checks` 里逐项标 true/false：

1. 列出正文每个数值 → 材料文件与行号；找不到的写进 `uncertainties`，不写成事实。
2. 列 `[n]` 与 references 双向表；缺条目/多余条目先修。
3. 列 `Fig./表` 正文提及与 `figures/tables` 对照；缺图注先补。
4. 每条 claim 写 support 或改 `unsupported`。
5. 摘要数值逐个回正文；结果段关键数值逐个回 evidence。
6. 局限逐条落到样本/设计/随访/剂量/人群/统计；任务要求伦理则写批号与知情同意。
7. 最后按 `references/output-contract.md` 组装四态与契约字段。

## 4. 关键判定

- **材料不足**：宁可 `partial`，不补“合理猜测”。缺样本量、缺统计方法、缺对照，都在 `uncertainties` 列明。
- **数值冲突**：材料两个文件给出不同值，以任务指定的主数据源为准，并在 `uncertainties` 记录冲突；不要取平均。
- **文献缺失**：正文只写材料给出的文献；没有就改成“现有证据有限”，不造 `[n]`。
- **阴性结果**：照实报告 p 值与方向；讨论可写“可能原因”，结论只能写“未支持疗效主张/仅可作假设生成”。
- **图表缺失**：材料没有图/表时正文不写 `Fig. N`、`表 N`；任务要求自行生成时，图注必须与生成内容一致。
- **语言**：任务中文则正文中文，英文摘要按任务要求；不混用两种引用制。

## 5. 异常与四态

| 情况 | 处理 |
|---|---|
| `/input` 无文本 | `cannot_determine`，写明“未找到可读材料”，输出空稿件与索引 |
| 有材料但无任务要求 | 用默认 IMRaD + 参考文献，`uncertainties` 标“章节为默认推断” |
| 有草稿但缺章节 | `partial`，补写缺节；不覆盖用户原有段落 |
| `case.json` 契约字段无法映射 | `partial`，`contract_coverage.missing` 列出 |
| 请求要求编造数据/文献 | `refused`，写 `work/refusal.json`（含 `reason`），说明原因并给“只用材料重写”的替代 |
| 运行中断 | `material_index.py` 已写早期 `partial`，可据此恢复；不重复写已完成的文件 |

## 6. 自检清单

- `result.json` 可解析，`case_id/status/status_reason` 齐全。
- `sections ≥3`，标题、摘要、正文非空。
- `[n]` 与 references 双向一致，编号 1..N 连续。
- 图/表正文引用与 `figures/tables` 一致，编号连续。
- 正文数值全部有材料出处；结果段关键数值有 evidence。
- 每条 `supported` claim 有有效 support。
- 结果/讨论无“将/拟/计划”冒充已完成。
- 摘要数值都在正文出现。
- 局限具体、伦理（如要求）已写。
- `checks` 全为 true；`contract_coverage.missing` 为空；`success` 时 `fact_check.all_pass=true`。

## 7. 资源

| 文件 | 作用 |
|---|---|
| `scripts/common.py` | 读文件、空白归一、句段切分、稿件塑形（字符串/None 容错）、参考文献行解析 |
| `scripts/run.py` | 一键入口：索引→骨架→（Markdown 自动转 JSON）→核验→装配→自检；`--draft-from-outline` 先落一版带【待写】占位段的 `work/manuscript.md` |
| `scripts/material_index.py` | 递归扫材料、数值/单位/DOI/图注索引、事实卡、brief |
| `scripts/outline.py` | 章节检测、约束抽取、6 节点骨架、章节字数预算、gaps |
| `scripts/md2json.py` | Markdown 成稿 → manuscript.json，并自动生成 claim/evidence |
| `scripts/draft_check.py` | 结构/引用/图表/数值/证据/时态/局限/字数核验；`--selftest` 12 例（含 2 条“不该报”的负例与英文标题回归） |
| `scripts/style_lint.py` | 中式英语/套话/模糊限定/长句/重复的句级建议；`--selftest` 3 例 |
| `scripts/refstyle.py` | 参考文献重排为 GB/T 7714 / APA / Vancouver / MLA，带字段保全复核；`--selftest` 7 例（含 APA 姓名往返、GB 中文条目卷期页解析、APA 尾置年份） |
| `scripts/assemble.py` | 契约镜像、四态、result.json/manuscript.md/fact-check.md |
| `scripts/selfcheck.py` | 28 项中文 + 3 项英文专属交付自检 |
| `references/` | 材料索引、论证骨架、核验规则、输出契约、写作手册 |
| `examples/` | EXAMPLE-C11 全链路示例与快照 |

全部 Python 标准库，无网络、无第三方依赖，无需 pip install；脚本是确定性文本处理，不消耗模型请求。

## 8. 增益

- 把“写得好”拆成可核验的 30+ 条规则，减少编造与引用悬空。
- 先索引后写作：每个数值、文献、图表都有 `file:line`，改稿时可逐条回查。
- Markdown 快车道：正文用 `##` 分节写成散文即可，脚本转结构并自动建 claim/evidence，模型不必手拼 JSON。
- 形状容错：`sections` 写成字符串、`references` 写成一行、字段为 `null` 都不会让核验崩掉，只会判出具体问题。
- 契约逐字镜像：适配不同 `output_contract` 字段名，不因 schema 变化交空结果。
- 四态与 `uncertainties`：材料不足时明确降级，不把猜测写成事实。
- 示例可复现：`examples/README.md` 给出完整命令与期望输出。

## 9. 边界

- 不做统计重算；只核对材料给出的数值与单位。
- 不做文献检索；只用材料中的条目。
- 不做 Figure 渲染；只写图注与正文引用。
- 不替代同行评审；`fact_check` 是规则守卫，不是科学判断。
- 不保证期刊格式（APA/Vancouver 等）逐字合规；按任务给的字数/引用制执行，格式细节需人工复核。

