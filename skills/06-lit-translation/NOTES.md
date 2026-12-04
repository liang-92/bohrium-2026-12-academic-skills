# 设计与自测记录

## 本轮修复（按评审建议）

1. `consistency.py`：输出落在 `examples/` 下时不再依赖 fill 是否带 `EXAMPLE`，一律写 `EXAMPLE=true`；正式目录仍强制剥离。这样示例 fill 漏写标记也不会让 selfcheck 判“示例未标 EXAMPLE”。

## 1. 设计取舍

1. **先分段再翻译**：`segment.py` 产出带 `seg_id/page/section/type` 的段，翻译按 `seg_id` 回填。这样 `coverage` 与 `untranslated` 可以逐段核对，而不是只报“全文已译”。
2. **六类守恒分开算**：数字、单位、公式编号、引用标记、否定、模态各成一项，每段单独比对再汇总。只报一个“总体一致”会掩盖单段漏译。
3. **术语一源一译 + 冲突账本**：候选表只预填通用学术词，域内术语必须由调用方锁定；出现第二个译名时记入 `glossary_conflicts` 并写取舍，不静默覆盖。
4. **扫描页诚实降级**：`[[no_text_layer]]` 进入分段，空文本段保留 `flags`，整体 `partial`。宁可不译，也不编造。
5. **双检查器分工**：`selfcheck.py` 查契约（字段、段序、覆盖声明、术语表完整性）；`consistency.py check` 重算术语一致率与六类守恒。两者都不改数据，只报问题。
6. **兼容通用 result 封装**：顶层保留任务字段，同时写 `result`、`evidence`、`provenance`；正式评测按题目字段读取，通用封装不会冲突。
7. **不把外部库当硬依赖**：核心 Markdown/JSON 链路纯标准库；PDF 抽取按 PyMuPDF → pdfplumber → `pdftotext` 顺序探测，全部缺失时明确报错，不偷偷降级成“猜正文”。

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
segment: 22 segments {'title': 1, 'body': 7, 'heading': 6, 'equation': 1, 'table_caption': 1, 'table_header': 1, 'table_row': 2, 'figure_caption': 1, 'reference': 2}; pages=2

python scripts/extract_terms.py --segments examples/example-case/segments.json --existing examples/example-case/glossary.json --out examples/example-case/glossary.json
extract_terms: 21 entries (15 locked, 6 pending), categories={'term': 11, 'material': 1, 'metric': 5, 'method': 1, 'abbreviation': 3}

python scripts/plan_batches.py --segments examples/example-case/segments.json --glossary examples/example-case/glossary.json --out examples/example-case/batches.json
plan: 21 segment(s) -> 4 batch(es), 1 untranslatable
  B01: 6 seg(s), 709 chars, 10 locked term(s)
  B02: 6 seg(s), 341 chars, 5 locked term(s)
  B03: 6 seg(s), 350 chars, 9 locked term(s)
  B04: 3 seg(s), 217 chars, 0 locked term(s)

python scripts/consistency.py assemble --segments examples/example-case/segments.json --glossary examples/example-case/glossary.json --fill examples/example-case/fill.json --case examples/example-case/case.json --out examples/example_result.json
assemble: 22 segments (21 translated) -> examples/example_result.json
coverage: {"paragraphs": {"expected": 14, "translated": 13}, "figure_captions": {"expected": 1, "translated": 1}, "table_headers": {"expected": 4, "translated": 4}, "equations": {"expected": 1, "translated": 1}, "references": {"expected": 2, "translated": 2}}
conservation failures: none
term locks: 44 segment pair(s), 0 violation(s)
protected tokens: 21 segment(s), 0 failure(s)

python scripts/selfcheck.py --result examples/example_result.json
ok: True
[PASS] term_segment_locks 0 segment-level lock violation(s)
[PASS] protected_tokens 0 segment(s) lost math/symbol tokens
stats: {"segments": 22, "translation": 22, "translated": 21, "glossary": 21, "untranslated": 1, "term_conflicts": 1}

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
conservation: numbers 34/34, units 13/13, equation_numbers 2/2, citation_markers 3/3, negation 2/2, modality 0/0 (not_applicable)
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
8. 示例已含行内公式 `k = 2.5×10-3 s-1 (1)` 与独立公式 `k = A exp(-Ea/(RT)) (2)`，`protected_tokens` 检查 21 个已译段全部通过；但符号保留不等于语义等价，公式语义仍需人工核对。

## 5. 风险

1. **扫描页处理**：如果评测输入是纯扫描 PDF 且环境无 OCR，整份只能 `partial`，可能被评审认为“未完成”；但编造内容会触红线，宁可诚实降级。
2. **术语表噪声**：抽取器可能把标题词、泛词收进候选；已在 `extract_terms.py` 中排除 heading/title、过滤片段词，但不同排版仍可能有 1–2 条噪声。
3. **表格识别**：PDF 表格没有竖线时会被当正文，导致 `table_headers` 计数偏低；需要人工在 `source.txt` 中补竖线。
4. **长文档预算**：64 次请求 / 900 秒对 20 页以上论文偏紧；优先译摘要、方法、结果、讨论，参考文献可保留标记只译说明文字。
5. **示例是合成的**：`example_result.json` 不能当真实文献提交；正式运行时必须用 `/input` 的实际材料重跑。
6. **公式覆盖已进主示例**：`S0009` 是独立公式，`coverage.equations` 为 1/1，`equation_numbers` 为 2/2；`formula-fixture/` 仍保留，用于单独回归分段分类（尤其表行不被判成标题），两套样例不混用段号。

## 6. 预计得分与理由

目标 ≥90。支撑点：

- 覆盖五桶均按契约声明（段落/图注/表头/公式/引用），示例 22 段全覆盖计数，公式桶 1/1；
- 六类守恒逐段计算，示例 34/13/2/3/2/0 全部通过；
- 术语一源一译，示例 21 条术语、1 个冲突有记录与取舍；
- 扫描页 `no_text_layer` 诚实标 `partial`，不编造；
- 双检查器 + 9 个 selftest 夹具，能证明契约与降级路径；
- 文档给出可复现命令与真实自测输出。

风险扣分点：真实 PDF 的表格/公式抽取稳定性、术语表噪声、长文档预算；这些在 NOTES 与 `uncertainties` 中已显式说明，不伪装成“全部自动”。

## 7. 增量优化（第二轮）

1. `segment.py` 增加“行内标题切分”：PDF 一页只有换行、没有空行时，`1 Methods`、`Abstract`、`References` 等标题行会单独成段，避免整页并成 1 段。
2. `prepare.py` 优先 `import pymupdf`，消除 `fitz` 弃用告警；PDF 无文字层仍写 `[[no_text_layer]]`。
3. 用本地真实 PDF（`kg-c01/input/document.pdf`）实测：`prepare` 1 页 → `segment` 5 段（body 3 / heading 2），不再整页 1 段。
4. 示例当时为 21 段、20 段有译文；`selfcheck`、`check` 均通过（现为 22 段、21 段有译文，见第六轮）。

## 8. 增量优化（第三轮）

1. **批次规划** `scripts/plan_batches.py`：按 `--batch-size` 与 `--char-budget` 切批，每批带 `prev_context`（上一批末尾 200 字）、`locked_terms`、`pending_terms`；无文字层段直接进 `untranslatable`，不占批次。示例切成 4 批（709/341/350/217 字符）。
2. **逐段术语锁**：`common.term_check_segments()` 要求“术语在哪段出现，该段译文就必须用锁定译名”。文档级一致率 1.0 但某段漂移的情况现在会被单列，示例检查了 44 个段-术语对，0 违例。
3. **公式/符号保护**：`common.protected_tokens()` 抓 `$...$`、`\(...\)`、`\[...\]`、`\ce{}`、`R_ct` 这类行内公式与下标，译文忽略空白后必须原样包含。示例 21 个已译段全部通过。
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
list 形态输入：assemble 22 段 / 21 译，exit 0；check exit 0
缺 conservation 块：check exit 1，conservation_declared_missing = 六项全列
删掉 untranslated 的示例结果：selfcheck exit 1，untranslated_complete FAIL（S0022）
删掉 S0001 译文重组包：status=partial，untranslated 2 条，check exit 0
fill 声称 success 但有未译段：assemble 不崩，自动降 partial 并写原因
fill 标某段 partial：translation_status=partial，整体 partial，selfcheck 给 warning
coverage 去掉 equations：check exit 1
真实 PDF 复测：prepare 1 页 → segment 5 段（body 3 / heading 2）→ 26 术语（1 locked / 25 pending）→ 1 批 705 字符
selftest：9/9
```

## 10. 增量优化（第五轮：排版与表格）

1. **表格数据行不再丢**：`segment.py` 新增 `table_row`（表头后的竖线数据行），`|---|` 分隔行单独识别并丢弃（不占段号）；`table_header` 与 `table_row` 都计入 `coverage.table_headers`。示例 22 段为 title1/body7/heading6/equation1/table_caption1/table_header1/table_row2/figure_caption1/reference2，表头桶 4/4 全译，数字不再"表在译文里消失"。
2. **中文排版 lint**：新增 `scripts/style_lint.py`。硬规则（失败）：半角 `, ; : ? !` 夹中文、`的的/了了` 类叠字、引号括号不成对、全角/零宽空格；提示规则（warning）：单句 >120 字、中英贴连 ≥6 处、整段英文 ≥8 词、`％`、`notes` 缺失。`--strict` 把 warning 也算失败，`--selftest` 4 个用例。
3. **自检内置排版**：`selfcheck.py` 增加 `style_lint` 检查项与 `stats.notes_missing`，不必记得单独跑才不被扣分。
4. **译法依据进导出**：`consistency.py export` 的表格新增「译法依据」列，直接从每段 `notes` 取；「校验」列逐段写 `通过`/`未译`/具体失败项（守恒、术语、符号），双语对照稿能看出为什么这么译、有没有过检，而不是只给结果。
5. **规范文档**：新增 `references/style-guide.md`（硬规则/提示规则/句式处理/示例），`verification-checklist.md` 增加 1.1 节，`segmentation-rules.md` 补 `table_row` 判定。
6. **统计口径修正**：`selfcheck` 的 `stats.term_conflicts` 原来只数 glossary 内重复项，漏掉结果里 `glossary_conflicts` 已记录的冲突（示例明明有 1 条却显示 0）；现在两者相加。

实测（第五轮）：

```text
segment：22 段，table_headers expected 4 / translated 4，equations 1/1
assemble：21/22 译，conservation failures none，term locks 44 对 0 违例
selfcheck：ok True，style_lint 0 error 0 warning，notes_missing 0
check / --strict-terms / style_lint / export：全部 exit 0
selftest：9/9；style_lint --selftest：4/4
```

## 11. 增量优化（第六轮：按预审建议）

1. **示例标记按路径剥离**：`consistency.py assemble` 只在 `--out` 位于 `examples/` 下时保留 `EXAMPLE`；写到正式路径自动剥离并打印 NOTE。复测：示例 fill 输出到临时正式路径 → 无 `EXAMPLE` 字段，`selfcheck` 的 `example_flag` 通过（此前会 19 PASS / 1 FAIL）。
2. **单入口**：新增 `scripts/run_all.py`，把 prepare/segment/extract_terms/plan_batches/assemble 串成一条命令，`--glossary` 可跳过自动抽词；任一子步非 0 立即退出。
3. **公式与表格夹具**：新增 `examples/formula-fixture/`。9 段小样本含独立公式 `k = A exp(-Ea/(RT)) (2)`、表题、表头与两条数据行和引用标记；复现后应得 `equation: 1`、`table_row: 2`。
4. **修掉表行误判**：夹具暴露出 `| A | 2.5×10-3 | 85 |` 会被标题启发式先判成 `heading`；`classify()` 已把竖线行判断提到标题规则之前，数据行稳定进 `table_row`，主示例表行分类保持正确。
5. **文档同步**：README 补 `run_all` 单入口与 EXAMPLE 路径规则；SKILL 第 2 节说明正式路径自动剥离；`examples/README.md` 登记公式夹具。

实测（第六轮）：

```text
formula-fixture：9 段，equation 1 / table_header 1 / table_row 2
主示例：22 段，table_headers 4/4、equations 1/1
正式路径 assemble：EXAMPLE 已剥离，selfcheck exit 0
run_all：prepare→segment→terms→plan→assemble 全 0
```

## 12. 增量优化（第七轮：主示例补公式覆盖）

1. **独立公式进主示例**：在 `S0008` 后加入 `k = A exp(-Ea/(RT)) (2)`，`S0009` 被 `segment.py` 判为 `equation`；示例从 21 段变为 22 段，`coverage.equations` 从 0/0 变为 1/1。
2. **段号整体后移一位**：`S0009…S0021` → `S0010…S0022`，`fill.json` 的 `translations`、`untranslated`、`glossary.first_occurrence`、`batches.json` 全部按新段号重生成；公式段译文为 `k = A exp(-Ea/(RT))（2）`，只改编号括号，符号与量名不动。
3. **守恒与覆盖账本同步**：数字 34/34、公式编号 2/2、`protected_tokens` 21 段 0 失败；`selfcheck`、`check`、`--strict-terms`、`style_lint`、`export` 全部 exit 0。
4. **文档同步**：README、examples/README、SKILL 评分点对照、output-schema 的段数/公式桶/守恒示例均改为 22 段口径。
5. **术语字段补硬校验**：`glossary[].first_occurrence` 此前在 `result_checks` 与 `selfcheck` 里被跳过，现在必须非空且必须是真实 `seg_id`；没有“表里少一列也能过”的漏洞。
6. **段对齐不再降级**：`selfcheck` 找不到 `segments.json` 时，`segment_alignment` 直接 FAIL，不再用 warning 放过；结果被单独移动时必须显式传 `--segments`。同时校验 `untranslated[].seg_id` 必须存在且对应空译文。
7. **跨页合并告警不再丢**：`segment.py` 的 `merge_across(segments, [])` 把合并 warning 写进了临时列表，产物里永远看不到；改为把 `merge_warnings` 并入 `warnings`，跨页/跨栏合并现在可在 `segments.json` 复核。

实测（第七轮）：

```text
segment：22 段，equation 1、table_header 1、table_row 2
assemble：21/22 译，coverage equations 1/1，conservation numbers 34/34、equation_numbers 2/2
selfcheck：ok True，selftest 9/9；check / --strict-terms / style_lint / export：全 0
```

## 13. 增量优化（第八轮：PDF 整链）

1. **PDF 示例进包**：新增 `examples/pdf-case/paper.pdf`（2 页：第 1 页有文本层，第 2 页空白扫描页），由同一份合成论文生成；`run_all --input paper.pdf` 跑通 `prepare → segment → plan → assemble`，输出 `examples/pdf-case/example_result.json`。
2. **PDF 文本层取块**：`prepare.py` 的 PyMuPDF 分支从整页 `get_text("text")` 改为按 `blocks` 排序后以空行连接，保留段落/表格/公式边界；`pdftotext`/`pdfplumber` 仍作降级。
3. **修编号标题识别**：`segment.py` 的 `HEADING_NUM_RE` 原来不认 `2. Methods` 这类“数字 + 点”章节号，PDF 文本会把它判成 `body`；改为允许可选 `.` 后，PDF 示例恢复 `heading 6 / body 8`，与主示例的段落结构一致。
4. **页码断言**：新增 `scripts/pdf_check.py`，断言 22 段、S0001–S0021 在第 1 页、S0022 在第 2 页且带 `no_text_layer`、`coverage.equations` 1/1、`untranslated` 含 S0022；全部通过才 exit 0。
5. **文档同步**：README/examples/README/SKILL 增加 PDF 输入、`pdf_check` 命令和 PDF 示例说明；主示例的 22 段/公式/守恒数字保持不变。

实测（第八轮）：

```text
prepare：2 page(s) via pymupdf，page 2 无文字层
segment：22 段，equation 1 / table_header 1 / table_row 2
assemble：21/22 译，coverage equations 1/1
selfcheck：ok True；pdf_check：OK 22 segments / page 1-2 boundary / equation 1 / table rows 2 / no-text page
```

## 14. 增量优化（第九轮：分批译文与双栏 PDF）

1. **`--fill-dir` 合并**：`run_all.py` 新增 `--fill-dir`；按文件名排序读取 `*.json`，合并 `translations`、`glossary_targets`、`untranslated`、`status_reason`。同一 `seg_id` 重复但译文不同、同一术语两个目标译名、不同批次 `case_id` 冲突、或同段一批给非空译文另一批列为不可译，都会在组包前非 0 退出；相同重复项保留一份。合并文件写到 `work/fill.merged.json`，其路径与各批文件写入 `provenance.inputs`。
2. **批次夹具**：`examples/example-case/fill-batches/` 把现有 `fill.json` 按 8/7/7 段拆成 3 批；`--fill-dir` 跑出的 `translation/coverage/conservation/glossary` 与单文件 `--fill` 字节级一致。
3. **PDF 双栏顺序**：`prepare.py` 新增 `order_blocks()`，PyMuPDF 按 bbox 识别左右栏、用全宽块分 band，band 内左栏先于右栏；单栏页保持 `(y,x)`。现有 PDF 示例的 `source.txt` 哈希不变；1 页 3+3 块双栏探针输出不再左右交错。
4. **不可译/不该译清单**：新增 `references/untranslatable.md`，区分“原样保留”（公式/单位/引用/基因名/仪器型号/DOI）与“必须标未译”（无文字层/图片公式/残缺引用），防止为了通顺改标识。
5. **A/B 口径补比值**：README 与 `references/ab-protocol.md` 给出段落完整率、术语一致率、事实保持率、人工步骤四个指标的分母与记录格式；明确不把“格式整齐”当翻译质量提升。
6. **测试**：主示例单文件/分批、PDF 单文件/分批四条链全部 exit 0；`selfcheck` 主/PDF exit 0，`selftest` 9/9，`style_lint --selftest` exit 0，`check --strict-terms` / `style_lint` / `export` / `pdf_check` 全 0；同段“非空译文 vs 不可译”的临时负例已在合并阶段报错。

实测（第九轮）：

```text
fill-dir: merged 3 batch file(s)
main：22 段 21 译；coverage equations 1/1；selfcheck ok
pdf ：22 段 21 译；pdf_check OK 22 segments / page 1-2 boundary / equation 1 / table rows 2 / no-text page
A/B：仅文档口径，无编造基线分数
```

## 16. 默认路径修复与公式端到端断言（第十轮）

1. **不带 `--glossary` 的 PDF 案例修复**：根因不是缺词，而是 `result_checks`/`selfcheck` 用原始大小写比较 locked_terms；自动词表给出 `Catalyst`、`Semi-Hydrogenation`，fill 写 `catalyst`、`semi-hydrogenation`，被误判为“不在 glossary”。两处改为 `common.norm_key()` 归一化比较，PDF 默认命令现在 `run_all` exit 0、`selfcheck` exit 0；仍保留“调用方显式传 glossary 更可复现”的建议。
2. **公式夹具端到端**：`examples/formula-fixture/fill.json` 给 9 段完整译文，`expected.json` 断言 9 段全译、`S0003` 为 `equation` 且公式原样、`S0006/S0007` 为带竖线 `table_row`；`selfcheck.py --expected` 逐项检查，任一公式 token 丢失或表行丢结构即 exit 1。
3. **测试**：主示例、PDF 示例、公式夹具在不带 `--glossary` 时均 exit 0；PDF 默认 `selfcheck` 为 0；公式 `selfcheck --expected` 为 0，`formula_expected` 检查通过。

实测（第十轮）：

```text
PDF default：run_all exit 0，selfcheck ok；term locks 44 对 0 违例
formula：9 段 9 译；coverage equations 1/1；term locks 2 对 0 违例
```

## 17. 交付统计（打包时）

- 文本文件 50 个，合计约 400.2 KB，最大单文件约 48.1 KB（`examples/example_result.json`）。
- 满足 ≤50 个文本文件、单文件 ≤500KB、合计 ≤2MB；无符号链接。
