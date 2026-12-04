---
name: paper-notes-anchored
description: 把论文（PDF/Markdown/TXT/JATS/DOCX/HTML）读成可核验的结构化笔记：章节对齐、问题-设计-样本-方法条件-数字结果-结论强度、作者与复核者局限分离、逐字引句与段落/页码锚点、摘要正文冲突对账、图表不可读降级、答案缺口检查。适用于文献阅读、证据抽取、综述前的资料整理，以及要求“每条结论都能回到原文”的笔记任务。
---

# 文献总结与结构化笔记（锚点版）

这个 Skill 解决的不是“写一段论文摘要”，而是产出一份**可以逐条回查**的阅读记录：每个判断都带原文引句与段落锚点，每个数字都带单位与方向，作者说的局限和读者发现的局限分开，摘要与正文冲突时两边都留下。

它不调用大模型，不联网，全部是确定性脚本。模型负责读与写，脚本负责索引、定位、对账和拦截。

## 何时使用

- 读一篇论文，要产出结构化笔记、文献卡片、证据表。
- 做系统综述/范围综述前的资料提取，需要统一字段与可追溯锚点。
- 需要回答“样本量多少”“主要结局怎么测”“组间差是多少”“作者自述局限是什么”这类问题。
- 需要检查一份笔记有没有编造页码、改写引句、漏掉章节、把“显著”当结果。

不适用：纯翻译、纯摘要润色、没有原文材料的二手解读。没有材料时不要假装读过论文。

## 五条硬规则

1. **没有原文就不写。** 材料没报告的字段写 `not_reported`，并在 `uncertainty[]` 说明为什么；不要用常识补。
2. **每条结论都要有引句。** `location.quote` 必须能在指定段落里逐字找到（允许空格/破折号/引号归一化，不允许改写、拼接、翻译）。
3. **数字要带单位与方向。** `value` + `unit` + `direction` 三件套；不能只写“显著改善”。p 值、CI 放在 `claim` 或 `note`，不要替代点估计。
4. **页码不猜。** 材料没有 PDF 页码时 `page` 只能写 `not_reported`，用 `paragraph` 与 `section` 锚定；有页码时必须与段落实际页码一致。
5. **冲突不抹平。** 摘要与正文数值不一致时，两条都记录，`status` 先写 `unresolved`，在处理依据里说明暂以哪边为准，但不要擅自判定另一边是错的。

## 运行契约

平台通常给出：

- `/input/case.json`：case_id、问题列表、output_contract、材料路径。
- `/input/task.md`：题目与输出要求。
- `/input/`：论文材料（PDF/MD/TXT/JSON/XML/DOCX/HTML）。
- 工作区 `/app/work/`，最终产物 `/app/output/result.json`。

本 Skill 的所有中间文件默认写 `/app/work/`（该目录不存在时回退到当前目录的 `work/`），最终结果写 `/app/output/result.json`。示例与本地自检用 `examples/`。

预算参考：64 次模型请求、900 秒、16384 token。索引与校验不消耗模型请求；把模型调用留给“读章节”和“写笔记”。

## 快速开始

在 Skill 根目录执行（Linux 用 `python3`，Windows 用 `python`）：

```bash
python scripts/notes.py prepare          # 一次完成 index + scan + template
python scripts/notes.py read --outline   # 看章节，再按需 read --section
# 或者分步：index / scan / template
# 读取章节，填写 /app/work/notes-draft.json
python scripts/notes.py check --draft /app/work/notes-draft.json
python scripts/notes.py pack --draft /app/work/notes-draft.json --out /app/output/result.json
python scripts/selfcheck.py --result /app/output/result.json
```

`check` 有阻断错误时 exit 1；`pack` 在未加 `--force` 时拒绝打包。`selfcheck` 必须 exit 0 才算交付完成。

## 命令说明

### index：建立段落索引

```bash
python scripts/notes.py index --case /input/case.json --task /input/task.md --out /app/work/paragraph-index.json
```

输出 `/app/work/paragraph-index.json`（本地演示可用 `work/`），包含：

- `sections[]`：`sid`、标题、层级、起止页、段落列表、字符数、角色（abstract/methods/results/discussion/conclusion）。`paper_title` 单独保存从标题/首段识别出的论文题目。
- `paragraphs[]`：`pid`（如 `P0012`）、`page`（无页码为 `null`）、`sid`、`kind`（body/heading/table_row/table_caption/figure_caption）、`object`、`text`。
- `objects[]`：Table/Fig 编号、题注段、表体行、是否可读。
- `questions[]`：从 case.json 提取的问题。
- `contract[]`：output_contract 字段。
- `warnings[]`：材料质量提示（无页码、无标题、扫描件等）。

材料发现顺序：`case.json` 里的 `paper.path` / `materials[]`，其次是 `/input` 下除 case/task 外的文件。PDF 解析三级回退：PyMuPDF → pdfplumber → `pdftotext`；再不行就 `status=missing` 并在 uncertainty 说明。

### scan：先看候选，再精读

```bash
python scripts/notes.py scan --index /app/work/paragraph-index.json --out /app/work/candidates.json
```

输出四类候选，帮你决定读哪里：

- `numbers[]`：数字 + 单位 + 所在段落，用于结果提取。
- `limitations[]`：局限线索句（limitation / limited by / small sample / 单中心 / 不能排除…）。
- `strength[]`：因果/关联措辞线索。
- `conflicts[]`：摘要与正文的候选冲突（同一指标、效应数字、单位交集，且排除时间单位等假阳性）。
- `objects[]`：表格/图，含 `readable` 与 `referenced_only`。

`scan` 只是候选，不是结论；冲突候选必须回到两段原文核对后再写入 `notes.conflicts`。`scan` 输出的候选主键是 `conflicts`，`abstract_conflicts` 是兼容别名，两者内容一致。

### read：带锚点读章节

```bash
python scripts/notes.py read --outline
python scripts/notes.py read --section S11 --max-chars 6000
python scripts/notes.py read --section "3.2" --kind body,table_row
python scripts/notes.py read --pids P0025,P0033
python scripts/notes.py read --grep "between-group difference"
```

每行格式：`[P0025 p.3 S11] 原文……`。`p.---` 表示材料没有页码，写笔记时用 `not_reported`。表格行是独立段落，可以直接引表格行；引表格行时 `object` 写 `Table 2`。

### template：生成待填草稿

```bash
python scripts/notes.py template --index /app/work/paragraph-index.json --case /input/case.json --out /app/work/notes-draft.json
```

会预填：12 个左右实质章节的骨架、问题列表、图表清单（含 `unable_to_read` 的初始判断）。你只需要补 `purpose/gist/text/claim/value/...` 与 `quote`。

### check：校验草稿

```bash
python scripts/notes.py check --draft /app/work/notes-draft.json --index /app/work/paragraph-index.json --case /input/case.json
```

阻断错误（节选）：

| 错误码 | 含义 | 修法 |
|---|---|---|
| `E-ANCHOR-QUOTE` | 引句全文找不到 | 回到 read 输出整句复制 |
| `E-ANCHOR-RELOCATED` | 引句在别的段落 | 改 `paragraph` 或改引句 |
| `E-ANCHOR-PID` | 缺段落号/段落号不存在 | 补 `P` 编号 |
| `E-ANCHOR-PAGE` | 页码与段落不符或编造 | 改为实际页码或 `not_reported` |
| `E-ANCHOR-SECTION` | 章节与段落不符 | 改成段落所属 `sid` |
| `E-NUMBER-NOT-IN-QUOTE` | 结论数字不在引句 | 换含该数字的句子，或删数字 |
| `E-VALUE-MISMATCH` | 数值结果的 `value` 与引句数字不一致（四舍五入/派生/手填错） | 逐字复制点估计；四舍五入或派生值写进 claim/uncertainty，不能替代 `value` |
| `E-UNIT-MISSING` | 数值缺单位 | 补 `min/day`、`cm`、`%` 等 |
| `E-DIRECTION-MISSING` | 缺方向 | `increase/decrease/no_change/mixed/not_applicable` |
| `E-DIRECTION-MISMATCH` | `direction` 与数值、95% CI 或原文动词矛盾 | 按 CI 全正/全负或原文措辞改方向 |
| `E-SIGNIFICANCE-ONLY` | 只写“显著”没有点估计 | 补数值、单位、方向 |
| `E-LIMIT-ORIGIN` | 局限来源非法 | `author_stated` / `reviewer_identified` |
| `E-LIMIT-BASIS` | 复核者局限没写依据 | 补 `basis` |
| `E-LIMIT-EVIDENCE` | 复核者局限没证据 | 补 `location.quote` 或 `absence_check` |
| `E-SECTION-UNCOVERED` | 实质章节未覆盖 | 补 `structure` 或 `unread_sections` |
| `E-ANSWER-MISSING` | 问题没回答 | 补 `answers[]` |
| `E-ANSWER-STATE` | 答案状态不是 answered/not_reported/cannot_determine | 改成合法状态 |
| `E-NOT-REPORTED-UNEXPLAINED` | 写“未报告”但 uncertainty 没说明 | 在 uncertainty 补该问题 |
| `E-ABSENCE-MISMATCH` | 声称“未报告”但全文有命中 | 改 `hits` 或改结论 |
| `E-ABSENCE-SCOPE` | `absence_check.scope` 不存在 | 改 `full_text` 或实际 `Sxx` |
| `E-ABSENCE-TERMS` | `absence_check` 缺失或没有检索词 | 补 `terms/scope/hits` |
| `E-DUPLICATE-ID` | `qid` / `rid` / `lid` / `sid` / 图表 id 重复 | 改成唯一 id |

非阻断警告（不改变 exit code，但交付前应清零）：

| 警告码 | 含义 |
|---|---|
| `W-ANSWER-OFFTOPIC` | 答案没有出现该问题类型的核心词，可能答非所问 |
| `W-CASE-NO-QUESTIONS` | case 未给 questions；结果会降级为 partial 并在 uncertainty 说明 |
| `W-CONTRACT-MISSING` | case 声明的 output_contract 字段未填充（`checks.schema_complete=false`） |
| `W-ANSWER-EXTRA` | 答案 qid 不在 case 问题列表 |
| `W-NUMBER-UNUSED` | 引句里有数字但结论没用到，检查是否漏报 |
| `W-STRENGTH-SCOPE` | 结论强度超出研究设计能支持的范围 |
| `W-UNCERTAINTY-EMPTY` | 状态为 partial/cannot_determine 但 uncertainty 为空 |
| `W-SECTION-EXTRA` | structure 含索引外章节 |

### pack：组装最终结果

```bash
python scripts/notes.py pack --draft /app/work/notes-draft.json --out /app/output/result.json
```

会做：归一化字段、补齐段落页码/章节、运行校验、判定四态、生成 `summary`、去重生成 `evidence[]`、写 `coverage`、`field_status`、`contract_status`、`change_log`，并额外生成 `result.md` 与 `result.csv` 便于人读。

`--status` 可显式指定 `success/partial/cannot_determine/refused`；默认 `auto` 按规则判定。`case` 没有 `questions` 时，即使显式传 `success` 也会降级为 `partial`，因为无法验证问题覆盖。`--force` 只在明确要交付“带错误的 partial”时使用。

### selfcheck：交付前最后一道门

```bash
python scripts/selfcheck.py --result /app/output/result.json
python scripts/selfcheck.py --selftest
```

检查：JSON 结构、四态、核心字段、结果数量与三件套、局限来源分离、冲突双边引句、图表可读性、问题覆盖、evidence 完整性与数字对账、示例 `EXAMPLE` 标记、包体文件数/大小/文本 UTF-8/可选 PDF/无本机绝对路径/无符号链接、`GITHUB_URL.txt` 单行 URL（兼容两行 `SKILL.md`）、SKILL.md frontmatter；PDF 样例存在时还会核对页码、`anchors.json` 的 page/sid/quote 与 `conflicts` 候选数。

`--selftest` 会构造十七个坏样本（改引句、多写数字、非法局限来源、漏章节、编造页码、缺单位、缺方向、value 与引句不一致、direction 与正/负 CI 矛盾、漏答、缺依据、未报告命中不符、scope 不存在、未知图表、qid 重复、答案答非所问），并断言 `conflicts` 键命中摘要 31.0 vs 正文 −28.4、`conflicts` 与 `abstract_conflicts` 一致、case 无 `questions` 时降级为 `partial`。

## 笔记 schema

顶层：

```json
{
  "case_id": "C01",
  "status": "success|partial|cannot_determine|refused",
  "summary": "一段话总结",
  "notes": {},
  "evidence": [],
  "uncertainty": [],
  "change_log": []
}
```

`notes` 固定字段：

```json
{
  "question": {"text": "", "location": {"paragraph": "P0011", "page": "not_reported", "section": "S03", "quote": ""}},
  "design": {"type": "", "text": "", "location": {}},
  "sample": {"n": "", "population": "", "setting": "", "source": "", "location": {}, "setting_location": {}},
  "methods": {
    "summary": "",
    "conditions": [{"text": "", "location": {}}],
    "measurements": [{"text": "", "location": {}}],
    "statistics": {"text": "", "location": {}},
    "location": {}
  },
  "results": [
    {"id": "R1", "claim": "", "value": "", "unit": "", "direction": "decrease", "location": {}}
  ],
  "conclusion": {"text": "", "strength": "causal|associative|descriptive", "strength_scope": "", "location": {}},
  "limits": [
    {"id": "L1", "origin": "author_stated", "text": "", "basis": "", "impact": "", "location": {}},
    {"id": "L6", "origin": "reviewer_identified", "text": "", "basis": "", "impact": "",
     "absence_check": {"terms": ["power"], "scope": "full_text", "hits": 0}}
  ],
  "reuse": [{"type": "method|measure|dataset|control|analysis|material|other", "item": "", "note": "", "location": {}}],
  "uncertainty": [{"item": "", "why": "", "next": ""}],
  "structure": [{"section": "S11", "heading": "3.2 Primary outcome", "purpose": "", "gist": "", "location": {}}],
  "unread_sections": [{"section": "S13", "reason": "纯容器标题"}],
  "conflicts": [{"topic": "", "abstract": {"text": "", "location": {}}, "body": {"text": "", "location": {}}, "status": "unresolved", "resolution_basis": ""}],
  "tables_figures": [{"id": "Table 2", "readable": "readable", "reason": "", "impact": "none", "location": {}}],
  "answers": [{"qid": "Q1", "question": "", "answer": "", "status": "answered", "location": {}}]
}
```

`location` 统一为：

```json
{"paragraph": "P0025", "page": "not_reported", "section": "S11", "object": "Table 2", "quote": "原文逐字引句"}
```

- `paragraph` 必填（除纯文本没有段落号的情况，脚本仍会生成 P 编号）。
- `page` 只能是整数或 `not_reported`；没有 PDF 页码时写整数会被拦。
- `section` 用 `sid`，不是标题；脚本会校验段落归属。
- `object` 仅引表格行/图题时写。

## 局限怎么写

- `author_stated`：作者在 Limitations/Discussion 明确说的，必须带原文引句。
- `reviewer_identified`：作者没说的、你从材料里发现的。必须写 `basis`（为什么构成局限），并二选一：
  - `location.quote`：能指向体现该问题的原文（如“完成 108/132”）。
  - `absence_check`：声称“未报告/未做”时，给出检索词、范围、命中数；`hits` 必须与全文实际命中一致，通常为 0。

两者不能混在一个条目里；`origin` 写错会被 `E-LIMIT-ORIGIN` 拦住。

## 冲突怎么处理

只记录**同一指标、同一时点、同一比较**的摘要/正文不一致，不要把不同亚组、不同结局、不同单位的数字硬凑成冲突。

```json
{
  "topic": "12 周久坐时间组间变化",
  "abstract": {"text": "31.0 min/day", "location": {"paragraph": "P0008", "page": "not_reported", "section": "S02", "quote": "..."}},
  "body": {"text": "−28.4 min/day", "location": {"paragraph": "P0025", "page": "not_reported", "section": "S11", "quote": "..."}},
  "status": "unresolved",
  "resolution_basis": "正文与 Table 2 一致且可复算；摘要无法复现，暂以正文为准但不判定摘要错误"
}
```

`status` 只能是 `unresolved/resolved_text/resolved_data`；非 `unresolved` 必须写 `resolution_basis`。

## 图表读不出怎么办

- 只有题注、没有表体/图像：`readable: "unable_to_read"`，写 `reason`，给 `impact`（none/minor/major）。
- 正文只提到表/图、材料没有：在 `tables_figures` 里加条目，并在 `referenced_at.location` 放正文引用句；不要假装读过。
- `impact=major` 会让 `status` 降为 `partial`，这是有意的：关键证据缺失时不要报 success。

## 状态判定

`pack` 默认规则：

- 材料没有可读段落 → `cannot_determine`。
- 有阻断错误且已有内容 → `partial`；没有内容 → `cannot_determine`。
- 章节覆盖 <80%、结果 <3 条、问题未答完、`case` 未提供 `questions`、关键图表 `major` 不可读、核心字段为空 → `partial`。
- 全部通过 → `success`。
- 用户/任务明确要求拒答 → `refused`（需写理由）。

`status=success` 时 `checks` 必须全为 true，且 `validation.errors` 为空；`selfcheck` 会复核。

## 四步阅读法（省 token）

1. **先骨架**：`read --outline`，确认章节与页码分布；`scan` 看数字/局限/冲突候选。
2. **再核心**：优先读 Abstract、Methods（设计/样本/干预/结局/统计）、Results（主要结局 + 表）、Discussion 的 Limitations 与 Conclusion。每个实质章节至少一条 `structure`。
3. **补证据**：只对要写进 `results/limits/answers` 的句子做 `read --pids` 精读，整句复制 quote；不要通读全文再凭记忆写。
4. **对账**：`check` 修错 → `pack` → `selfcheck`；`uncertainty` 写清材料缺口与下一步。

经验值：一篇 6–10 页论文，12–20 次 `read` 调用、3–5 轮 `check` 足够；不要把 64 次预算花在重复读全文。

## 支持的材料

- PDF：PyMuPDF（有页码）；pdfplumber；`pdftotext`。扫描件没有文本层时 `source_quality=low`，需要 OCR 或声明 `cannot_determine`。
- Markdown：按标题层级分节；代码块与表格行保留。
- 纯文本：按空行分段，标题启发式识别；无页码。
- JSON：支持 `paragraphs[]`/`sections[]` 段落集合（自带 id 优先保留）。
- JATS/XML：抓 `sec/title/p`；DOCX：`word/document.xml`；HTML：标题与段落。

多材料时按 `case.json` 顺序合并，`sid` 连续编号；引用时 `source_id` 区分。

## 目录

```
SKILL.md                 本文件
README.md                给人看的说明
NOTES.md                 设计说明、取舍与评测记录
GITHUB_URL.txt           仓库链接（单行 URL；兼容旧两行 URL + SKILL.md；未公开时第一行写 REPO_URL_PENDING）
scripts/
  common.py              归一化、引句匹配、数字账本、路径与 JSON 工具
  ingest.py              材料解析、段落索引、章节/图表/问题抽取
  scan.py                数字/局限/强度/冲突候选
  audit.py               校验引擎、状态判定、证据构建、契约映射
  pack.py                组装 result.json 与 result.md/result.csv
  render.py              result.md/result.csv 渲染
  notes.py               CLI 入口
  selfcheck.py           结果级 + 包体自检，含 --selftest
examples/
  example-case/          合成示例论文与 case.json
  pdf-case/              2 页合成文字层 PDF、page=1/2 锚点与 A/B 复跑说明
  example_draft.json     示例笔记草稿
  example_result.json    示例最终结果（带 EXAMPLE=true）
  example_result.md/.csv 人读预览
references/
  schema.md              字段级 schema 与枚举
  evidence-rules.md      引句/数字/页码/缺失证据规则
  workflow.md            阅读流程与 token 预算
  evaluation.md          评分维度映射与演示方法
environment/
  resources.yaml         容器运行声明（输入/工作/输出路径、无网络、预算）
```

## 常见故障

- **引句找不到**：多半是跨段拼接、改了时态、把中文翻译当引句。回到 `read --pids` 整句复制。
- **数字对不上**：`−28.4` 与 `-28.4` 会归一化；但 `31.0` 与 `31` 不是同一个数，不要互相替代。派生值（如百分比、差值）要么在引句里有，要么声明 `derived` + `derivation`。
- **页码报错**：材料是 Markdown/TXT 时没有页码，全部写 `not_reported`；不要用“第 3 页”这种估算。
- **章节覆盖不足**：先看 `unread_sections` 是否合理；纯容器标题（Methods/Results/Discussion）可以声明未读，但实质子节必须覆盖。
- **状态一直是 partial**：看 `validation.errors` 与 `coverage`；最常见是结果少于 3 条、问题没答完、`sample.n` 为空。

## 示例

```bash
python scripts/notes.py index --case examples/example-case/case.json --out work/paragraph-index.json
python scripts/notes.py check --draft examples/example_draft.json --index work/paragraph-index.json --case examples/example-case/case.json
python scripts/notes.py pack --draft examples/example_draft.json --index work/paragraph-index.json --case examples/example-case/case.json --out examples/example_result.json
python scripts/selfcheck.py --result examples/example_result.json
```

示例论文是合成的 12 周站立桌 RCT，故意包含：摘要 31.0 与正文 −28.4 的冲突、只有题注的 Fig. 1、只被正文引用的 Table 1、5 条作者局限与 2 条复核者局限。示例结果 43 个锚点全部逐字通过，可作为填写范本。

## 边界

- 不做统计重分析，不做 meta 分析，不判断论文质量等级（risk of bias 需专门工具）。
- 不替代 OCR；扫描 PDF 无文本层时只报告缺口。
- 不联网检索补充材料；材料没有的，写 `not_reported`。
- 不追求“写得像摘要”，追求“每条都能回原文”。


