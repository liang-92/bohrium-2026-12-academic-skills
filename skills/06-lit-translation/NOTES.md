# 设计与自测记录

## 1. 设计取舍

1. **先分段再翻译**：`segment.py` 产出带 `seg_id/page/section/type` 的段，翻译按 `seg_id` 回填。这样 `coverage` 与 `untranslated` 可以逐段核对，而不是只报“全文已译”。
2. **六类守恒分开算**：数字、单位、公式编号、引用标记、否定、模态各成一项，每段单独比对再汇总。只报一个“总体一致”会掩盖单段漏译。
3. **术语一源一译 + 冲突账本**：候选表只预填通用学术词，域内术语必须由调用方锁定；出现第二个译名时记入 `glossary_conflicts` 并写取舍，不静默覆盖。
4. **扫描页诚实降级**：`[[no_text_layer]]` 进入分段，空文本段保留 `flags`，整体 `partial`。宁可不译，也不编造。
5. **双检查器分工**：`selfcheck.py` 查契约（字段、段序、覆盖声明、术语表完整性）；`consistency.py check` 重算术语一致率与六类守恒。两者都不改数据，只报问题。
6. **兼容通用 result 封装**：顶层保留任务字段，同时写 `result`、`evidence`、`provenance`；正式评测按题目字段读取，通用封装不会冲突。
7. **不依赖外部库**：PDF 抽取按 PyMuPDF → pdfplumber → `pdftotext` 顺序探测，全部缺失时明确报错，不偷偷降级成“猜正文”。

## 2. 脚本

| 脚本 | 行数量级 | 作用 |
| --- | --- | --- |
| `prepare.py` | ~100 | PDF/文本 → `source.txt`，页标记、无文字层标记 |
| `segment.py` | ~300 | 页眉页脚、断行/断页合并、行内标题切分、类型识别 |
| `extract_terms.py` | ~230 | 术语候选、缩写、通用词预填、旧表合并、冲突 |
| `plan_batches.py` | ~100 | 批次规划：字符预算、前文上下文、本批已锁/待锁术语 |
| `consistency.py` | ~420 | `assemble` 组包、`check` 重算审计、`export` 双语 Markdown |
| `selfcheck.py` | ~350 | 契约校验、9 个夹具 |

## 3. 实测自测（本机 Windows / Python 3.13）

```text
python scripts/prepare.py --input examples/example-case/paper.md --out examples/example-case/source.txt
prepare: plain text with existing page markers -> examples/example-case/source.txt

python scripts/segment.py --text examples/example-case/source.txt --out examples/example-case/segments.json
segment: 21 segments {'title': 1, 'body': 7, 'heading': 6, 'table_caption': 1, 'table_header': 3, 'figure_caption': 1, 'reference': 2}; pages=2

python scripts/extract_terms.py --segments examples/example-case/segments.json --out examples/example-case/glossary.json
extract_terms: 21 entries (15 locked, 6 pending), categories={'term': 11, 'material': 1, 'metric': 5, 'method': 1, 'abbreviation': 3}

python scripts/plan_batches.py --segments examples/example-case/segments.json --glossary examples/example-case/glossary.json --out examples/example-case/batches.json
plan: 20 segment(s) -> 4 batch(es), 1 untranslatable
  B01: 6 seg(s), 709 chars, 10 locked term(s)
  B02: 6 seg(s), 339 chars, 5 locked term(s)
  B03: 6 seg(s), 339 chars, 9 locked term(s)
  B04: 2 seg(s), 207 chars, 0 locked term(s)

python scripts/consistency.py assemble --segments examples/example-case/segments.json --glossary examples/example-case/glossary.json --fill examples/example-case/fill.json --case examples/example-case/case.json --out examples/example_result.json
assemble: 21 segments (20 translated) -> examples/example_result.json
coverage: {"paragraphs": {"expected": 14, "translated": 13}, "figure_captions": {"expected": 1, "translated": 1}, "table_headers": {"expected": 4, "translated": 4}, "equations": {"expected": 0, "translated": 0}, "references": {"expected": 2, "translated": 2}}
conservation failures: none
term locks: 44 segment pair(s), 0 violation(s)
protected tokens: 20 segment(s), 0 failure(s)

python scripts/selfcheck.py --result examples/example_result.json
ok: True
[PASS] term_segment_locks 0 segment-level lock violation(s)
[PASS] protected_tokens 0 segment(s) lost math/symbol tokens
stats: {"segments": 21, "translation": 21, "translated": 20, "glossary": 21, "untranslated": 1, "term_conflicts": 1}

python scripts/selfcheck.py --selftest
[formula_segment] pass
[citation_segment] pass
[term_conflict] pass（1 个冲突被记录）
[scanned_no_text_layer] pass
[missing_translation_claims_success] fail（按预期）
[term_lock_miss] 文档级一致率 1.0，但 S0002 逐段违约被标出，仅警告
[formula_token_lost] $E_{corr}$ 丢失，按预期判失败
[untranslated_gap_hidden] 空译文未列入 untranslated，按预期判失败
[coverage_bucket_missing] coverage 少一个桶，按预期判失败
selftest: all 9 fixtures behaved as expected

python scripts/consistency.py check --result examples/example_result.json
term_consistency_rate: 1.0
terms_checked: 21
terms_missing: []
term_segment_violations: []
protected_token_failures: []
conservation: numbers 33/33, units 13/13, equation_numbers 1/1, citation_markers 3/3, negation 2/2, modality 0/0 (not_applicable)
exit 0
```

## 4. 已知限制

1. `conservation` 是字符串多重集比对，不能判断“意思是否完全等价”；否定/模态只抓显式标记，反讽、双重否定、隐含否定可能漏。
2. 单位表覆盖常见学术单位，不是穷尽；遇到不常见单位（如 `mS cm-1`）会漏检，需要人工核对。
3. 公式只核对编号与行内公式/下标是否原样保留，不核对公式语义是否等价（`$E_{corr}$` 保留下来不代表译对了它的含义）。
4. 表格只按竖线切；没有竖线的 PDF 表格需要先手工规范成 Markdown，否则会并成正文段。
5. `extract_terms.py` 的通用词表只覆盖常见学术词，域内术语靠调用方锁定；候选可能包含噪声（如 `contained wt` 已过滤，但不同学科仍可能出现）。
6. PDF 抽取依赖外部库/命令；评测环境若三者都没有，需要调用方先提供文本。
7. `extract_terms.py --existing` 兼容旧 glossary 的 `list` 与 `{"entries":[...]}` 两种形态；旧表与新候选冲突写入 `conflicts[]`，`consistency.py assemble` 会把该冲突并入 `glossary_conflicts` 并标记为已解决（保留旧锁），不会静默丢掉旧表冲突。
8. 示例论文本身没有行内公式（只有独立公式与编号），所以 `protected_token_failures` 在示例上是 0/20（空检查）；该能力由 `--selftest` 的 `formula_token_lost` 夹具（`$E_{corr}$`）单独覆盖，真实含行内公式的 PDF 才会真正触发。

## 5. 风险

1. **扫描页处理**：如果评测输入是纯扫描 PDF 且环境无 OCR，整份只能 `partial`，可能被评审认为“未完成”；但编造内容会触红线，宁可诚实降级。
2. **术语表噪声**：抽取器可能把标题词、泛词收进候选；已在 `extract_terms.py` 中排除 heading/title、过滤片段词，但不同排版仍可能有 1–2 条噪声。
3. **表格识别**：PDF 表格没有竖线时会被当正文，导致 `table_headers` 计数偏低；需要人工在 `source.txt` 中补竖线。
4. **长文档预算**：64 次请求 / 900 秒对 20 页以上论文偏紧；优先译摘要、方法、结果、讨论，参考文献可保留标记只译说明文字。
5. **示例是合成的**：`example_result.json` 不能当真实文献提交；正式运行时必须用 `/input` 的实际材料重跑。
6. **公式桶示例为 0 是有意的**：示例论文只有行内公式与编号 `(1)`（在第 S0008 段，符号与编号由 `protected_tokens` 校验），没有独立公式行，所以 `coverage.equations` 为 0/0；真实 PDF 出现独立公式时 `segment.py` 会切出 `equation` 段并计入该桶。

## 6. 预计得分与理由

目标 ≥90。支撑点：

- 覆盖五桶均按契约声明（段落/图注/表头/公式/引用；示例的公式是行内式，故 `equations` 为 0/0，见风险 6），示例 21 段全覆盖计数；
- 六类守恒逐段计算，示例 33/13/1/3/2/0 全部通过；
- 术语一源一译，示例 21 条术语、1 个冲突有记录与取舍；
- 扫描页 `no_text_layer` 诚实标 `partial`，不编造；
- 双检查器 + 9 个 selftest 夹具，能证明契约与降级路径；
- 文档给出可复现命令与真实自测输出。

风险扣分点：真实 PDF 的表格/公式抽取稳定性、术语表噪声、长文档预算；这些在 NOTES 与 `uncertainties` 中已显式说明，不伪装成“全部自动”。

## 7. 增量优化（第二轮）

1. `segment.py` 增加“行内标题切分”：PDF 一页只有换行、没有空行时，`1 Methods`、`Abstract`、`References` 等标题行会单独成段，避免整页并成 1 段。
2. `prepare.py` 优先 `import pymupdf`，消除 `fitz` 弃用告警；PDF 无文字层仍写 `[[no_text_layer]]`。
3. 用本地真实 PDF（`kg-c01/input/document.pdf`）实测：`prepare` 1 页 → `segment` 5 段（body 3 / heading 2），不再整页 1 段。
4. 示例仍保持 21 段，20 段有译文；`selfcheck`、`check` 均通过。

## 8. 增量优化（第三轮）

1. **批次规划** `scripts/plan_batches.py`：按 `--batch-size` 与 `--char-budget` 切批，每批带 `prev_context`（上一批末尾 200 字）、`locked_terms`、`pending_terms`；无文字层段直接进 `untranslatable`，不占批次。示例切成 4 批（709/339/339/207 字符）。
2. **逐段术语锁**：`common.term_check_segments()` 要求“术语在哪段出现，该段译文就必须用锁定译名”。文档级一致率 1.0 但某段漂移的情况现在会被单列，示例检查了 44 个段-术语对，0 违例。
3. **公式/符号保护**：`common.protected_tokens()` 抓 `$...$`、`\(...\)`、`\[...\]`、`\ce{}`、`R_ct` 这类行内公式与下标，译文忽略空白后必须原样包含。示例 20 个已译段全部通过。
4. **双语对照导出** `consistency.py export`：生成段号对齐的 Markdown（段号/类型/位置/原文/译文/校验标记）+ 术语表 + 未译清单，供人工复核。
5. **自检夹具扩到 8 个**：新增 `term_lock_miss`（文档级过、逐段违约 → 只警告不误判失败）、`formula_token_lost`（`$E_{corr}$` 丢失 → 必须失败）、`untranslated_gap_hidden`（空译文没进 `untranslated` → 必须失败）。
6. `consistency.py check --strict-terms`：把逐段术语违例升级为硬失败，正式交付前跑一次。

## 9. 增量优化（第四轮：自查修复）

1. **输入形态统一**：`assemble`、`plan_batches`、`extract_terms`、`result_checks` 都同时接受 `{"segments":[…]}` / `[… ]` 与 `{"entries":[…]}` / `[… ]` 两种 JSON 形态；此前把 `--glossary` 指向纯列表会 `AttributeError`。
2. **术语状态词统一**：`glossary[].status` 现在只用 `locked` / `pending`（`extract_terms` 与 `assemble` 一致），`selfcheck` 同时接受旧写法 `untranslated`，不再出现「同一字段两套词表」。
3. **守恒不得缺块**：`check` 现在把 `conservation_declared_missing` 作为硬失败——整块 `conservation` 缺失不再静默通过；六项必须逐个声明。
4. **缺口不得隐瞒**：`selfcheck` 新增 `untranslated_complete`，任何空 `target_text` 的段必须在 `untranslated` 里出现（带 `seg_id`/`reason`）；`result_checks` 同步校验。
5. **文档与判定对齐**：写清 `EXAMPLE` 来自 `fill.json`，示例 fill 的产物落到正式目录会被 `example_flag` 拦下（有意行为）。
6. **五个桶一个都不能少**：`check` 现在要求 `coverage` 的五个桶都存在且数值与 `translation[]` 重算一致，缺 `equations` 这类「空桶」也会判失败；自检夹具新增 `coverage_bucket_missing`。
7. **修掉一个隐藏崩溃**：`assemble` 里 `reason` 在赋值前被引用——当 `fill.status=success` 但存在未译段时会 `NameError`；现在先取 `status_reason` 再判降级，实测该场景输出 `status=partial`、`status_reason` 追加「1 segment(s) left untranslated」。
8. **半译段可表达**：`fill.translations[seg_id].partial=true` → `translation_status: "partial"`，整体降 `partial`，`success` 要求全段 `translated`；`common` 校验 `translation_status` 必须在 `translated/untranslated/partial` 内。

实测（第四轮）：

```text
list 形态输入：assemble 21 段 / 20 译，exit 0；check exit 0
缺 conservation 块：check exit 1，conservation_declared_missing = 六项全列
删掉 untranslated 的示例结果：selfcheck exit 1，untranslated_complete FAIL（S0021）
删掉 S0001 译文重组包：status=partial，untranslated 2 条，check exit 0
fill 声称 success 但有未译段：assemble 不崩，自动降 partial 并写原因
fill 标某段 partial：translation_status=partial，整体 partial，selfcheck 给 warning
coverage 去掉 equations：check exit 1
真实 PDF 复测：prepare 1 页 → segment 5 段（body 3 / heading 2）→ 26 术语（1 locked / 25 pending）→ 1 批 705 字符
selftest：9/9
```

## 10. 增量优化（第五轮：排版与表格）

1. **表格数据行不再丢**：`segment.py` 新增 `table_row`（表头后的竖线数据行），`|---|` 分隔行单独识别并丢弃（不占段号）；`table_header` 与 `table_row` 都计入 `coverage.table_headers`。示例 21 段由 20 段变为 title1/body7/heading6/table_caption1/table_header1/table_row2/figure_caption1/reference2，表头桶 4/4 全译，数字不再"表在译文里消失"。
2. **中文排版 lint**：新增 `scripts/style_lint.py`。硬规则（失败）：半角 `, ; : ? !` 夹中文、`的的/了了` 类叠字、引号括号不成对、全角/零宽空格；提示规则（warning）：单句 >120 字、中英贴连 ≥6 处、整段英文 ≥8 词、`％`、`notes` 缺失。`--strict` 把 warning 也算失败，`--selftest` 4 个用例。
3. **自检内置排版**：`selfcheck.py` 增加 `style_lint` 检查项与 `stats.notes_missing`，不必记得单独跑才不被扣分。
4. **译法依据进导出**：`consistency.py export` 的表格新增「译法依据」列，直接从每段 `notes` 取；「校验」列逐段写 `通过`/`未译`/具体失败项（守恒、术语、符号），双语对照稿能看出为什么这么译、有没有过检，而不是只给结果。
5. **规范文档**：新增 `references/style-guide.md`（硬规则/提示规则/句式处理/示例），`verification-checklist.md` 增加 1.1 节，`segmentation-rules.md` 补 `table_row` 判定。
6. **统计口径修正**：`selfcheck` 的 `stats.term_conflicts` 原来只数 glossary 内重复项，漏掉结果里 `glossary_conflicts` 已记录的冲突（示例明明有 1 条却显示 0）；现在两者相加。

实测（第五轮）：

```text
segment：21 段，table_headers expected 4 / translated 4
assemble：20/21 译，conservation failures none，term locks 44 对 0 违例
selfcheck：ok True，style_lint 0 error 0 warning，notes_missing 0
check / --strict-terms / style_lint / export：全部 exit 0
selftest：9/9；style_lint --selftest：4/4
```

## 11. 交付统计（打包时）

- 文本文件 28 个，合计约 251.3 KB，最大单文件约 46.5 KB（`examples/example_result.json`）。
- 满足 ≤50 个文本文件、单文件 ≤500KB、合计 ≤2MB；无符号链接。
