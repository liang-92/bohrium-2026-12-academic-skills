# lit-translate

学术文献翻译与双语对照 Skill。把论文切成可回链的段落，先锁术语再逐段翻译，最后用脚本核对数字、单位、公式编号、引用标记、否定与模态六类守恒。

## 安装

把本目录整体放到评测环境的 Skill 目录：

```bash
cp -r lit-translate /skills/weekly-skill/lit-translate
```

核心流程只依赖 Python 3 标准库；PDF 抽取会按 PyMuPDF → pdfplumber → `pdftotext` 顺序探测，都没有时请先自行提供纯文本。

## 快速开始

```bash
# 1) 抽取文本（PDF 每页写 [[page:N]]，无文字层写 [[no_text_layer]]）
python scripts/prepare.py --input /input/paper.pdf --out /app/work/source.txt

# 2) 分段
python scripts/segment.py --text /app/work/source.txt --out /app/work/segments.json

# 3) 抽术语
python scripts/extract_terms.py --segments /app/work/segments.json --out /app/work/glossary.json

# 3.5) 切翻译批次（带上下文与已锁术语）
python scripts/plan_batches.py --segments /app/work/segments.json \
  --glossary /app/work/glossary.json --out /app/work/batches.json

# 4) 按批翻译后写 /app/work/fill.json（格式见 SKILL.md Step 4）

# 5) 组包
python scripts/consistency.py assemble \
  --segments /app/work/segments.json \
  --glossary /app/work/glossary.json \
  --fill /app/work/fill.json \
  --case /input/case.json \
  --out /app/output/result.json

# 6) 自检 + 独立审计 + 中文排版 + 双语导出
python scripts/selfcheck.py --result /app/output/result.json
python scripts/consistency.py check --result /app/output/result.json
python scripts/consistency.py check --result /app/output/result.json --strict-terms
python scripts/style_lint.py --result /app/output/result.json
python scripts/consistency.py export --result /app/output/result.json \
  --out /app/output/bilingual.md
```

`fill.json` 就绪后可一条命令走完前五步。`--glossary` 可省略：`run_all` 会先自动抽术语，`consistency` 用规范化 key 匹配 `Catalyst` 与 `catalyst` 这类大小写差异，PDF 案例已实测不带 glossary 也能跑通。正式交付仍建议传入锁定 glossary，保证跨批术语完全复现；自动词表只作兜底。

```bash
python scripts/run_all.py --input /input/paper.pdf --case /input/case.json \
  --fill /app/work/fill.json --glossary /app/work/glossary.json \
  --work /app/work --out /app/output/result.json
```

模型分多批写译文时，不必手工拼 `fill.json`，给一个目录即可：

```bash
python scripts/run_all.py --input /input/paper.pdf --case /input/case.json \
  --fill-dir /app/work/fill-batches --glossary /app/work/glossary.json \
  --work /app/work --out /app/output/result.json
```

`--fill-dir` 按文件名排序读取 `*.json`，合并 `translations`、`glossary_targets`、`untranslated` 与 `status_reason`；同一 `seg_id` 出现两次但译文不同、同一术语出现两个目标词、不同批次写了不同 `case_id`，或一个批次给出非空译文而另一个批次把同一段列为不可译，都会在组包前直接报错，不静默覆盖。

`assemble` 只在 `--out` 位于 `examples/` 下时保留 `EXAMPLE: true`；正式输出路径会剥离示例标记并打印一行 NOTE，避免把示例 fill 直接当正式结果。

## 输入

- `/input/task.md`：题目说明。
- `/input/case.json`：`case_id` 与输入文件清单；输入可为 PDF、Markdown 或 JSON 包装的全文。
- PDF 的 `page` 是**文件页序**，不是期刊页码；PyMuPDF 分支对双栏页按“全宽块分段、左栏先于右栏”排序，单栏页保持自上而下；pdfplumber/`pdftotext` 分支只做文本顺序。
- 如果 PDF 是扫描件且没有 OCR：该页只能标 `untranslated`，整体 `partial`。

## 输出

`/app/output/result.json` 顶层字段：

- `case_id`、`status`、`status_reason`
- `translation[]`：`seg_id`、`source_location`、`source_text`、`target_text`、`notes`、`locked_terms`、`translation_status`、`flags`
- `glossary[]`：`source_term`、`target_term`、`category`、`first_occurrence`、`abbr`、`basis`、`status`
- `coverage`：段落、图注、表头、公式、参考文献五桶
- `conservation`：数字、单位、公式编号、引用标记、否定、模态六项
- `untranslated[]`、`uncertainties[]`、`checks`（含 `term_segment_violations`、`protected_token_failures`、逐段 `conservation_segments`）
- 兼容字段：`result`（任务字段再包一层）、`evidence`、`provenance`

## 脚本

| 脚本 | 作用 |
| --- | --- |
| `scripts/prepare.py` | PDF/文本 → `source.txt`，页标记与无文字层标记 |
| `scripts/segment.py` | 页眉页脚清理、断行/断页合并、行内标题切分、类型识别 → `segments.json` |
| `scripts/extract_terms.py` | 术语候选、缩写全称、通用词预填、旧表合并与冲突 → `glossary.json` |
| `scripts/plan_batches.py` | 按字符预算切翻译批次，带前文上下文与本批已锁术语 → `batches.json` |
| `scripts/consistency.py` | `assemble` 组包；`check` 重算术语/逐段锁/符号保护/守恒/覆盖；`export` 双语 Markdown |
| `scripts/selfcheck.py` | 契约校验、内置中文排版 lint、`--selftest` 九个夹具 |
| `scripts/style_lint.py` | 中文排版硬规则与提示规则（`--strict` 升级）；不评价语义 |
| `scripts/run_all.py` | 单入口：prepare → segment → terms → plan → assemble，任一子步非 0 立即退出；`--fill-dir` 支持多批译文合并 |
| `scripts/pdf_check.py` | 校验 PDF 示例的页边界、公式/表格桶、无文字层页 |

## 自测

```bash
python scripts/selfcheck.py --result examples/example_result.json
python scripts/selfcheck.py --selftest
python scripts/pdf_check.py --segments examples/pdf-case/segments.json \
  --result examples/pdf-case/example_result.json
```

示例产物带 `"EXAMPLE": true`，材料全部是合成的虚构论文，不是真实文献。`selfcheck` 会自动在结果同目录或 `example-case/`、`work/` 找 `segments.json`；结果被单独拷走时必须显式传 `--segments`，否则会因无法做逐段一一对应而失败。`examples/pdf-case/` 用 2 页 PDF（第 1 页有文本层，第 2 页无文字层）走完整条链，`pdf_check.py` 会断言页码、公式桶和未译页。

## 限制

- 不做图片内文字识别；没有 OCR 能力时不翻译扫描页，只诚实报 `partial`。
- 术语预填只覆盖通用学术词；域内术语由调用方锁定，冲突必须显式记录。
- 逐段术语锁与公式符号保护都是字符串级判定：能抓“该用锁定译名却换了写法”“行内公式被丢掉”，不能判断译名本身是否最优。
- `conservation` 是字符串级计数（数字/单位/公式编号/引用标记/否定/模态），不能替代人工语义核对；它擅长抓“漏写、改数、丢引用”，不擅长判断语气是否完全等价。

## 参考文件

| 文件 | 用途 |
| --- | --- |
| `references/segmentation-rules.md` | 分段、跨页接续、类型判定 |
| `references/terminology-policy.md` | 术语抽取、锁定、冲突处理 |
| `references/style-guide.md` | 中文排版与标点 |
| `references/verification-checklist.md` | 交付前逐项核对 |
| `references/untranslatable.md` | 公式、单位、引用、基因/仪器名等“不该译/不可译”清单 |
| `references/ab-protocol.md` | 同篇同术语表下的 A/B 指标、分母与记录格式 |
| `references/output-schema.md` | `result.json` 字段与示例 |

## 复用与改造

- 换学科时只需扩充 `scripts/extract_terms.py` 的 `COMMON` 表，不要改六类守恒规则。
- 换输出契约时改 `scripts/consistency.py` 的组装键与 `scripts/selfcheck.py` 的 `TOP`，并同步 `references/output-schema.md`。
- 不复制其他 Skill 的原文；本目录脚本与文档均为独立实现。

## A/B 对照

同一输入、同一模型，A 组只给“翻译这篇论文”，B 组安装本 Skill。比较：

1. `coverage` 的段落/图注/表头/公式/引用五桶是否齐全；
2. `conservation` 六项缺失数；
3. 术语是否全文一译，以及 `checks.term_segment_violations` 的逐段违例数；
4. `checks.protected_token_failures` 是否为 0（行内公式与下标是否保住）；
5. 扫描页是否诚实报 `partial`；
6. `status_reason` 能否解释每一处缺口。

可复算的口径：

- 段落完整率 = 有 `target_text` 的段落数 / `coverage.paragraphs.expected`（含扫描页，反映真实交付缺口）；另报 `expected - 扫描页段数` 为分母的“可译段完整率”，用来区分材料限制与漏译。示例是 13/14 与 13/13 两个数，不把扫描页从第一个分母里偷偷扣掉。
- 术语一致率 = `1 - 术语违例段-术语对数 / 被检查的段-术语对数`；B 组直接读 `checks.term_segment_violations`，A 组按同一 glossary 人工/脚本回查。
- 事实保持率 = 1 - （数字 + 单位 + 公式编号 + 引用标记的 `missing` 总数）/ 四类 `expected` 总数；否定与模态单列，不以“通顺”替代。
- 只报可复核的计数与分母，不写“显著提升”；同一 case、同一 glossary、同一模型温度下各跑 2 次，记录均值与极差。

本目录不自带 A 组基线答案；平台按相同 case 生成白板后，用上述四个比值即可做同口径对照。

## 示例

`examples/example-case/` 是一篇两页的合成论文（`paper.md`），覆盖行内公式与独立公式及编号、引用标记、表格、图注、术语多译名冲突、扫描页无文字层六种情况；`examples/example_result.json` 是对应产物，`examples/README.md` 有完整复现命令。
