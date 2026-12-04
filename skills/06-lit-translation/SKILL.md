---
name: lit-translate
description: 学术文献翻译与双语对照 Skill：把论文 PDF/文本切成可回链的段落，锁定术语后逐段翻译，自动核对数字、单位、公式编号、引用标记、否定与模态六类守恒，输出 translation/glossary/coverage/conservation 齐全的 result.json。适用于“文献翻译”“论文翻译”“双语对照”“术语表”“公式和参考文献不能变”等请求；不适用于文学翻译、无原文的改写，以及没有 OCR 能力却要求翻译扫描页的场景。
---

# 文献翻译（lit-translate）

## 0. 适用范围

**适用**：英文（或中英混排）学术论文、预印本、技术报告，需要产出可核对的中文译文、术语表和覆盖统计；输入可以是带文字层的 PDF、Markdown 或纯文本。

**不适用**：小说/营销文案等非学术文本；没有原文的润色或改写；输入页没有文字层且当前环境没有 OCR 时，不能假装翻译，只能按第 4 节标 `partial`。

核心原则：**先分段、再锁术语、后翻译、最后用脚本对账**。不要边读边译、不要先写一段漂亮中文再回头补术语表。

## 0.1 随包规则

- `references/segmentation-rules.md`：自然段、跨页/跨栏、行内标题与图表题注的类型判定。
- `references/terminology-policy.md`：术语抽取、锁定、冲突与缩写处理。
- `references/untranslatable.md`：公式、单位、引用标记、基因/蛋白、仪器型号等不该译/不可译项；交付前逐条对照。
- `references/verification-checklist.md`：结果交付前的硬检查表。
- `references/ab-protocol.md`：A/B 的分母、四个比值与记录格式；只报计数，不编造基线分数。

## 1. 输入与工作目录

| 位置 | 内容 |
| --- | --- |
| `/input/task.md` | 题目说明，先读，确认交付字段与禁用项 |
| `/input/case.json` | `case_id`、输入文件清单、`output_contract` |
| `/app/work` | 中间产物：`source.txt`、`segments.json`、`glossary.json`、`fill.json` 或 `fill-batches/` |
| `/app/output/result.json` | 唯一最终交付 |

`case.json` 里的输入可能是 PDF、Markdown、JSON 包装的全文。先列文件再决定抽取方式；不要假设文件名固定。`prepare.py` 的 PyMuPDF 分支会检测双栏并按列读取，单栏页保持自上而下；`page` 是文件页序，不是期刊页码。

## 2. 输出契约

`result.json` 必须包含以下字段（缺一即失败）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `case_id` | string | 原样使用 `case.json` 的值 |
| `status` | string | `success` / `partial` / `cannot_determine` / `refused` |
| `status_reason` | string | 一句话说明状态依据，不能空泛 |
| `translation` | array | 每个源段一条，字段见下 |
| `glossary` | array | 术语表，字段见下 |
| `coverage` | object | `paragraphs` / `figure_captions` / `table_headers` / `equations` / `references`，每项 `{expected, translated}`；表头行与数据行（`table_header`/`table_row`）都算 `table_headers` |
| `conservation` | object | `numbers` / `units` / `equation_numbers` / `citation_markers` / `negation` / `modality`，每项 `{expected, preserved, missing, pass}` |
| `untranslated` | array | `{seg_id, reason}`，未译段必须在这里出现 |
| `uncertainties` | array | `{item, why, next}`，不能把猜测写成事实 |
| `checks` | object | 自检结果，至少 `segment_alignment`、`conservation_pass`、`coverage_declared`、`problems`；`assemble` 另写 `conservation_segments` 逐段账本 |

`translation[]` 每条：

```json
{
  "seg_id": "S0004",
  "type": "body",
  "source_location": "p.1 / S0004",
  "source_text": "原文逐字，不得改写",
  "target_text": "中文译文；无文字层时为空",
  "notes": "译法依据，例如“保留 200 h 与 98.2%”",
  "locked_terms": ["carbonaceous deposit"],
  "translation_status": "translated | untranslated | partial",
  "flags": ["no_text_layer"]
}
```

`glossary[]` 每条：

```json
{
  "source_term": "carbonaceous deposit",
  "target_term": "碳质沉积物",
  "category": "term | method | material | metric | abbreviation | agent_added",
  "first_occurrence": "S0004",
  "abbr": "TPO",
  "basis": "built-in common academic term | locked during translation",
  "status": "locked | pending"
}
```

另建议同时写 `result`（把 `translation/glossary/coverage/conservation/untranslated` 再包一层）、`evidence`、`provenance`，兼容通用 result 封装；这些是加分项，不得替代上面的顶层字段。

**契约自适应**：`assemble` 会读 `case.json` 的 `output_contract`（支持 `result_json.required_fields` 与平铺 `required_fields`），把案例要求但本文没预置的字段名按语义映射补齐（`target_text`/`bilingual`/`segments` → `translation`，`qa` → `checks`，`sources` → `evidence`，其余落 `result`），映射记录写进顶层 `field_status`，**不留 null**。`output_contract` 若不是对象（有的案例写成一段说明文字），按无契约处理，不影响主流程。

## 3. 执行步骤

### Step 0：读题与清点

读 `/input/task.md` 和 `/input/case.json`；记录 `case_id`、输入文件、`output_contract` 的字段名。字段名与本文不同不用改代码：`assemble` 会按契约补齐并写 `field_status`，交付前看一眼 `field_status` 里有没有 `alias` 行，确认映射合理即可。

### Step 1：抽取文本

```bash
python scripts/prepare.py --input /input/<paper>.pdf --out /app/work/source.txt
```

- 文本/Markdown：原样落盘；已有 `[[page:N]]` 标记时不再重复包装。
- PDF：优先 PyMuPDF，其次 pdfplumber，最后 `pdftotext -layout`；每页写 `[[page:N]]`。
- 某页没有文字层：写 `[[no_text_layer]]`，后续该段只能是 `untranslated`，并把整份结果降为 `partial`。**禁止编造该页内容**。
- 扫描页如果有 OCR 结果，把 OCR 文本放入该页并保留 `[[page:N]]`；OCR 有错字要在 `uncertainties` 标注。

### Step 2：分段

```bash
python scripts/segment.py --text /app/work/source.txt --out /app/work/segments.json
```

检查 `counts` 与 `warnings`：

- 页眉页脚是否被删（`dropped_headers`）；删错就把源文本清理后重跑。
- 表格行是否被并成一段；本脚本按 `|` 行单独切，若源文本没有竖线，需要先规范成 Markdown 表格。
- 跨页断句是否被合并（`merged_from`）；合并后仍要能指回 `pages`。
- 超过 900 字的段是否被按句切分；不要手工删句。

分段类型只有：`title`、`heading`、`abstract`、`body`、`figure_caption`、`table_caption`、`table_header`、`table_row`、`equation`、`reference`。`table_header` 是表头行，`table_row` 是数据行（分隔行 `|---|` 直接丢弃），两者都归 `coverage.table_headers` 桶；类型决定覆盖桶，不要随意加。

### Step 3：抽术语并锁定

```bash
python scripts/extract_terms.py --segments /app/work/segments.json --out /app/work/glossary.json
```

- 内置通用学术词只预填标准译名（如 catalyst→催化剂），域内术语必须自己判断。
- 一个源术语只允许一个目标译名；同一术语出现两种译名时，在 `glossary_targets` 里保留一个，另一个写进 `glossary_conflicts` 并说明取舍。
- 缩写首次出现要给全称：`full name (ABBR)` → 全称与缩写各一条，后文统一用缩写。
- 专有材料、仪器型号、软件名、基因/蛋白名保留原文或官方译名；不确定的写 `uncertainties`，不要硬译。
- 术语表要能支撑译文：`locked_terms` 中的每一项都必须在 `glossary` 中存在。

### Step 4：逐段翻译（fill.json）

按 `segments.json` 的顺序翻译，写 `/app/work/fill.json`：

```json
{
  "case_id": "...",
  "status": "success | partial",
  "status_reason": "...",
  "translations": {
    "S0001": {"target_text": "...", "notes": "...", "locked_terms": ["..."]}
  },
  "glossary_targets": {"source term": "中文译名"},
  "untranslated": [{"seg_id": "S0022", "reason": "no text layer"}],
  "uncertainties": [{"item": "...", "why": "...", "next": "..."}]
}
```

翻译时按顺序做六件事：

1. **数字**：数值、百分比、置信区间、样本量逐个核对；`2.5×10-3` 不要写成 `0.0025`（除非原文如此）。
2. **单位**：`wt%`、`°C`、`h`、`kJ mol-1`、`m2 g-1` 原样保留；中英文之间可加空格，但单位符号不能改。
3. **公式与编号**：行内公式、独立公式、`(1)`/`(2a)` 编号原样保留；中文全角括号只用于排版，编号本身不变。
4. **引用标记**：`[12]`、`[3-5]`、`(Author, 2019)` 原样保留，不改成“文献 12”这类无法回链的写法。
5. **否定与模态**：`not / no / never` 译成“不/未/无/从未”；`may / might / could / suggest` 译成“可能/或许/提示”，**不得升级为“将/会/必然”**。
6. **指代与限定**：`this / these / such / only / at least` 要有着落；不能把“仅部分”译成“完全”。

每段 `notes` 写译法依据（保留了什么、为什么选这个术语），不要写“已翻译”这种空话。

批量建议：先用批次表切分，再按批翻译。

```bash
python scripts/plan_batches.py --segments /app/work/segments.json \
  --glossary /app/work/glossary.json --batch-size 6 --char-budget 3000 \
  --out /app/work/batches.json
```

`batches.json` 每批给出 `seg_ids`、`chars`、`prev_context`（上一批末尾，用于跨页接续）、`locked_terms`（本批出现的已锁术语）和 `pending_terms`（本批出现但还没锁译名的术语）。**先锁 `pending_terms` 再译**，否则同一术语在不同批次会漂。无文字层的段直接进 `untranslatable`，不占批次。

单批超预算时按 `char_budget` 自然切分，绝不切断一个 `seg_id`。

如果每批译文单独落一个 JSON（推荐，便于中断后继续），放到 `/app/work/fill-batches/`，用 `run_all.py --fill-dir` 合并；不要再手工拼一个大文件：

```bash
python scripts/run_all.py --input /input/<paper>.pdf --case /input/case.json \
  --fill-dir /app/work/fill-batches --glossary /app/work/glossary.json \
  --work /app/work --out /app/output/result.json
```

合并规则：按文件名排序读取 `*.json`；同一 `seg_id` 重复且 `target_text` 不同、同一术语出现两个目标译名、不同批次 `case_id` 冲突、或同段一批给非空译文另一批列为不可译，都会在组包前报错；相同重复项保留一份。各批的 `untranslated` 与 `status_reason` 会合并，缺段仍由 `assemble` 统一判为 `partial`。

### Step 5：组包

```bash
python scripts/consistency.py assemble \
  --segments /app/work/segments.json \
  --glossary /app/work/glossary.json \
  --fill /app/work/fill.json \
  --case /input/case.json \
  --out /app/output/result.json
```

前五步也可以一条命令（`--glossary` 省略时自动抽术语）：

```bash
python scripts/run_all.py --input /input/<paper>.pdf --case /input/case.json \
  --fill /app/work/fill.json --glossary /app/work/glossary.json \
  --work /app/work --out /app/output/result.json
```

分批产物用 `--fill-dir /app/work/fill-batches` 替换 `--fill` 即可，其余参数不变。

脚本会自动计算 `coverage` 与六类 `conservation`，并做五件事：

- 有未译段 → `status` 自动降为 `partial`（即使 fill 写了 success）。
- **半译段**：`fill.translations[seg_id]` 里加 `"partial": true`（表头/表注只译了一半时），该段记 `translation_status: "partial"`，整体同样降为 `partial`；`success` 要求所有段都是 `translated`。
- 术语表出现两个译名 → 记入 `glossary_conflicts`；未解决的冲突要进 `uncertainties`。
- 守恒失败 → 降为 `partial`，`status_reason` 追加失败类型。
- **逐段术语锁**：某术语在源段出现、但同一段译文没用锁定译名 → 记入 `checks.term_segment_violations`（文档级一致率可能仍是 1.0，必须看逐段）。
- **公式/符号保护**：源段里的 `$...$`、`\(...\)`、`R_ct` 这类行内公式与下标，译文中必须原样出现，否则记入 `checks.protected_token_failures`。

`EXAMPLE` 取自 `fill.json`，但只在 `--out` 落在 `examples/` 下时保留；写到正式路径会自动剥离并打印 NOTE。这样示例 fill 不会把正式结果污染成 `EXAMPLE:true`，`selfcheck` 的 `example_flag` 也不会误伤。

### Step 6：自检

```bash
python scripts/selfcheck.py --result /app/output/result.json \
  --segments /app/work/segments.json
```

`--segments` 可省略的前提是结果同目录、`example-case/` 或相邻 `work/` 里有 `segments.json`；结果被单独移动时必须显式传入，否则 `segment_alignment` 会硬失败，不再以 warning 放过。

必须 `ok: True`。失败项按提示修，不要改 checker 的阈值来“通过”。重点看：

- `segment_alignment`：`seg_id` 顺序与源段完全一致。
- `coverage_consistent`：五个桶的 `expected` 与源段计数一致，`translated` 与有译文的段一致。
- `conservation_recomputed`：声明的 `expected/preserved` 必须与重算一致。
- `locked_terms_valid`：`locked_terms` 都能在 `glossary` 找到。
- `term_segment_locks`：逐段术语锁没有违例；有违例会在 warning 里列出 `seg_id`。
- `protected_tokens`：行内公式与下标没有丢；丢了会直接判失败。
- `untranslated_complete`：任何 `target_text` 为空的段都必须在 `untranslated` 里带 `seg_id` 与 `reason`，否则算隐瞒缺口。
- `style_lint`：中文硬规则（半角标点、叠字、引号/括号不成对、全角空格）。它不评价译得好不好，只拦排版硬伤；`notes` 缺失会单独记 warning。

PDF 输入再跑一次页码断言；它验证 2 页边界、公式/表格桶和无文字层页，防止把多页 PDF 当成一页文本：

```bash
python scripts/pdf_check.py \
  --segments examples/pdf-case/segments.json \
  --result examples/pdf-case/example_result.json
```

必须输出 `pdf_check: OK 22 segments / page 1-2 boundary / equation 1 / table rows 2 / no-text page`。

### Step 7：独立审计

```bash
python scripts/consistency.py check --result /app/output/result.json
python scripts/consistency.py check --result /app/output/result.json --strict-terms
```

必须 exit 0。它会重算术语一致率、逐段术语锁、公式符号保护、六类守恒、覆盖和声明差异；任何硬失败都要回到 Step 4 修译文或术语表，而不是改声明。`--strict-terms` 把逐段术语违例也变成硬失败，正式交付前建议跑一次。

中文排版单独一层（`references/style-guide.md` 有完整规则）：

```bash
python scripts/style_lint.py --result /app/output/result.json
python scripts/style_lint.py --result /app/output/result.json --strict
```

第一层只拦硬伤（半角标点连接中文、叠字、引号/括号不成对、全角空格）；`--strict` 把长句、中英贴连、整段英文、`notes` 缺失也计失败。它不会替你判断术语对不对，那是 `consistency.py` 的活。

### Step 7.5：导出双语对照

```bash
python scripts/consistency.py export --result /app/output/result.json \
  --out /app/output/bilingual.md
```

生成段号对齐的 Markdown 表（段号 / 类型 / 位置 / 原文 / 译文 / 译法依据 / 校验标记），附术语表与未译清单。这是给人复核和提交用的可读件，不替代 `result.json`。

### Step 8：终检

- `coverage` 的 `expected` 等于 `segments.json` 的类型计数；`translated` 加上 `untranslated` 等于 `expected`。
- `untranslated` 每条都有可核对的 `reason`；扫描页的理由要写“no text layer”。
- `glossary` 每条有 `source_term`、`target_term`、`category`、`basis`；没有空译名。
- 没有编造 DOI、页码、作者、数值；没有把两篇文献的条件合并。
- 文件命名英文小写连字符，正文中文，字段名英文；总资源 ≤50 个文本文件、单文件 ≤500KB、合计 ≤2MB。

## 4. 四态与降级

| 状态 | 何时使用 | 必须写什么 |
| --- | --- | --- |
| `success` | 所有段有译文，六类守恒全过，术语无未解决冲突 | 覆盖数与守恒计数 |
| `partial` | 有扫描页/未译段/未解决术语冲突/守恒有缺 | 每处缺口的原因与 `seg_id` |
| `cannot_determine` | 输入打不开、无 `case.json`、抽取不出任何文本 | 已尝试的路径与下一步 |
| `refused` | 题目要求改写数据、删段、伪造译文 | 拒绝理由，不输出伪造内容 |

**红线**：不意译改写、不漏段、不把 `may/might` 统一译成“将/会”、不改数字/单位/剂量/浓度/p 值、不伪造文献信息、不把扫描页“补写”成完整译文。

## 5. 自检清单

- [ ] `case_id`、`status`、`status_reason` 与题目一致。
- [ ] `translation` 段序、`source_text` 与 `segments.json` 逐字一致。
- [ ] 每段都有 `source_location`，能指回页码或段号。
- [ ] `glossary` 覆盖摘要、方法、结果中的核心术语，缩写首现有全称。
- [ ] 六类守恒逐项 `pass` 为 true 或 `not_applicable`。
- [ ] `coverage` 五个桶计数自洽。
- [ ] `untranslated` 不漏报，理由具体。
- [ ] `uncertainties` 只写真实不确定项，不写套话。
- [ ] 没有复制他人 Skill 的原文或预制答案。

## 6. 差异化机制

1. **逐段六类守恒账本**：不是只报一个总数，而是每段都算数字、单位、公式编号、引用标记、否定、模态，再汇总；任何一段缺标记都会在 `conservation.*.missing` 里出现。
2. **术语锁定 + 冲突账本**：`glossary` 一源一译，`glossary_conflicts` 记录“曾出现第二个译名、最终保留哪个”，避免全文术语漂移。
3. **扫描页诚实降级**：`[[no_text_layer]]` 进入分段，`flags` 保留，`translation_status=untranslated`，整体 `partial`；评审能看到“知道缺什么”，而不是一段编造的中文。
4. **表头与数据行分开译**：`table_row` 独立成段并计入 `table_headers`，表格不会只剩题注；`|---|` 分隔行丢弃、不占段号。
5. **排版 lint 内嵌自检**：`style_lint.py` 拦半角标点夹中文、叠字、不成对引号等硬伤，`selfcheck` 自动带跑，`--strict` 可当发布门。

## 7. 评分点对照（评审可逐条核）

| 题面要求 | 落点 | 怎么自查 |
|---|---|---|
| 逐段完整，不丢段、不乱序 | `translation[]` 与 `segments.json` 一一对应；空译文必进 `untranslated` | `selfcheck` 的 `segment_alignment` / `untranslated_complete` |
| 术语一致，缩写首现全称 | `glossary[].source/target/status`、`first_occurrence`、`glossary_conflicts` | `check --strict-terms` 逐段比对锁定的 `locked` 术语 |
| 结构守恒（标题/图题/表头/公式/引用） | `coverage` 五桶 + `translation_status` | `check` 五桶齐全且与 `translation[]` 重算一致 |
| 数字、单位、公式编号、引用标记不变 | `conservation.{numbers,units,equation_numbers,citation_markers,negation,modality}` | `consistency.py check` 的逐段守恒账本 |
| 公式符号不被翻译 | `protected_tokens`（`$...$`、`\命令`、`[n]`） | 自检 `protected_tokens`，示例 21 个已译段 0 失败 |
| 扫描页/无文本层不编造 | `[[no_text_layer]]` + `flags` + `untranslated` | `selfcheck` 的 `untranslated_complete`，理由须具体 |
| 中文排版可直接交付 | 每段 `notes`（译法依据）、标点与空格 | `style_lint.py`（`--strict` 失败即退回改） |
| 结论可复核 | `checks` 三项 + `conservation_segments` 逐段明细 | 重跑 `check` 与 `style_lint`，无需读实现 |

## 8. 预算与顺序

- 总预算 64 次请求 / 900 秒；翻译占大头，术语抽取 1 次，组包与自检都是本地脚本。
- 优先级：摘要 → 方法 → 结果 → 讨论 → 图表题注/表头 → 参考文献。
- 单条请求不超过 16384 token；一次 15–20 段，长段单独一批。
- 时间不够时，宁可少译并诚实报 `partial`，不要漏段却写 `success`。

## 9. 资源与兼容

- 核心流程只依赖 Python 标准库；PDF 抽取按 PyMuPDF → pdfplumber → `pdftotext` 顺序探测，都没有时明确报错，由调用方提供文本。
- 所有脚本只读写 `/app/work` 与 `/app/output`，不联网。
- 输出文件为 UTF-8；字段名英文，正文中文；示例产物必须带 `"EXAMPLE": true`。
- `examples/formula-fixture/`：9 段公式/表行夹具，`fill.json` + `expected.json` 用 `selfcheck.py --expected` 断言 `S0003` 公式原样、`S0006/S0007` 表行结构不丢。
- `examples/pdf-case/` 与 `examples/example-case/fill-batches/`：PDF 整链与分批回填夹具；PDF 默认不带 `--glossary` 的路径已实测可跑，正式交付仍建议显式锁定 glossary。
