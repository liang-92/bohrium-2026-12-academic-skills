# 评测：怎么证明这包“真的有用”

题目 100 分 = 实际效果 40（完成度 15 / 正确性 15 / 完整性 5 / 可核验性 5）+ 使用增益 25 + 创新增益 15 + 可靠体验 10 + 生态贡献 10；GitHub 公开链接额外 +5。

本文件不承诺分数，只说明每个维度可以用什么证据支撑，以及如何复现。

## 1 实际效果 40

### 1.1 完成度 15

证据：

- `result.json` 顶层字段齐全（`status/case_id/summary/notes/evidence/uncertainty/change_log`）。
- `notes` 固定 14 个字段齐全；`structure` 覆盖全部实质章节。
- `answers` 与 case 问题一一对应。
- `result.md`/`result.csv` 可直接阅读/进表格。

复现：

```bash
python scripts/notes.py pack --draft examples/example_draft.json \
  --index work/paragraph-index.json --case examples/example-case/case.json \
  --out examples/example_result.json
python -c "import json;r=json.load(open('examples/example_result.json'));print(r['status'],len(r['notes']['results']),len(r['notes']['limits']),len(r['notes']['answers']))"
```

示例输出：`success 5 7 5`。

### 1.2 正确性 15

证据：

- 43/43 锚点逐字命中（`coverage.evidence.verified == claims`）。
- 5 条结果全部有 `value/unit/direction`，`numbers_missing=0`。
- 作者自述 5 条、复核者 2 条分离；复核者条目有 `basis` 与 `absence_check`。
- 摘要 31.0 与正文 −28.4 冲突双边记录，未强行裁决。
- 示例论文的算术自洽：干预 −30.5、对照 −2.1、组间差 −28.4。

这不是“模型说它对”，而是脚本逐条回查的结果。评审可随机抽 3 条 `evidence`，用 `read --pids` 对照原文。

### 1.3 完整性 5

证据：

- 问题、设计、样本、方法条件、测量、统计、结果、结论强度、局限、复用、不确定性、章节、冲突、图表、答案 15 类信息均有字段。
- 方法条件单独列（`conditions`），不是把干预描述重复一遍。
- 结论带 `strength_scope`，明确不外推到心血管代谢风险。

### 1.4 可核验性 5

证据：

- 每个锚点四元组：`paragraph + page + section + quote`。
- `evidence[]` 去重后 39 条，每条有 `fields` 记录被哪些字段复用。
- `coverage` 给出 claims/verified/unique_quotes/numbers_checked/numbers_missing。
- `change_log` 记录索引、阅读、冲突、降级、校验、打包。

评审可直接用 `result.json` 的 `evidence[].location.paragraph` 回到 `paragraph-index.json` 查原文。

## 2 使用增益 25

“增益”指相对“直接让模型写一段笔记”的额外价值。本包的增益点：

1. **可执行的流程**：index → scan → read → template → check → pack → selfcheck，每步有明确输入输出。
2. **失败可定位**：错误码 + path + hint，不用猜。
3. **模板减负**：`template` 预填章节骨架与问题，模型只填内容。
4. **中间态可复用**：索引与候选落盘，多轮阅读不用重复解析。
5. **人读产物**：`result.md` 可直接贴文档，`result.csv` 可进 Excel。
6. **契约适配**：`output_contract` 任意字段名可映射，未映射进 `contract_extra`。

可演示的场景：

- 给一篇新论文，从 `index` 到 `selfcheck` 全流程跑通，记录耗时与错误数。
- 故意改坏一条引句，展示 `check` 拦住、`pack` 拒绝。
- 把 `--status partial` 的结果与 `success` 对比，说明状态不是拍脑袋。

## 3 创新增益 15

相对常见“论文总结 prompt/模板”，本包的新增机制：

1. **锚点双绑定**：段落 `pid` + 逐字 `quote`，页码只作附加坐标；无页码时强制 `not_reported`，从机制上防编造。
2. **数字账本**：claim 与 quote 的数字集合对账，支持缩放、区间、p 值、千分位；派生值必须声明。
3. **作者/复核者局限分离**：`origin` 强制二选一；复核者条目必须 `basis` + 证据（quote 或 absence_check）。
4. **absence_check**：把“作者没报告”变成可复现的检索声明（terms/scope/hits），并核对全文命中。
5. **冲突双边记录**：摘要与正文不一致时保留双方，`unresolved` 是合法状态，不强行选一个。
6. **章节覆盖 + 答案缺口**：实质章节未覆盖、问题未答，都会阻断 success。
7. **图表降级**：`unable_to_read` + `reason` + `impact`，`major` 自动拉低状态。
8. **包体自检**：文件数/大小/文本 UTF-8/可选 PDF/无本机路径/无符号链接/`GITHUB_URL.txt` 格式，一次跑完。

这些机制不是“多写几个字段”，而是把阅读质量变成可执行约束。

## 4 可靠体验 10

证据：

- 示例 `check` 0 errors / 0 warnings；`pack` 一次成功；`selfcheck` exit 0。
- `selfcheck --selftest` 用 17 个坏样本（含两类 direction 矛盾）验证校验器：改引句、多写数字、非法局限来源、漏章节、编造页码、缺单位、缺方向、value 与引句不一致、direction 与 CI 矛盾、漏答、缺依据、未报告命中不符、scope 不存在、未知图表、qid 重复、答案答非所问，全部命中预期错误码/警告码；另断言冲突候选命中摘要 31.0 vs 正文 −28.4、`conflicts` 与 `abstract_conflicts` 一致、case 无 `questions` 时降级为 `partial`。
- PDF 样例：`examples/pdf-case/paper.pdf` 为 2 页合成文字层 PDF，解析为 35 段、16 个 section、5,385 字符，`page_mode=pdf_pages`，摘要 Results 在 `P0009/page=1`、正文 Primary outcome 在 `P0026/page=2`；`scan` 的 `conflicts` 键得到 1 条候选，`selfcheck` 同时校验 `anchors.json` 的 page/sid/quote 与预期候选数。该样例是测试夹具，不是真实论文。
- 无外网依赖；不调用模型；纯 Python 标准库 + 可选 PDF 库。
- 错误码稳定、可搜索；`hint` 给修法。
- 失败不会静默：`pack` 拒绝、`status=partial`、`validation.errors`、`uncertainty` 三处留痕。

可复现命令：

```bash
python scripts/selfcheck.py --selftest
python scripts/selfcheck.py --result examples/example_result.json
```

## 5 生态贡献 10

- **通用 schema**：不绑定具体学科；医学、社科、工程论文都能用。
- **可复用脚本**：`ingest/scan/audit/pack` 可单独用于其他笔记/证据抽取任务。
- **文档**：SKILL.md（Agent 用）、README（人用）、references（规则/流程/schema）、NOTES（设计记录）。
- **示例**：合成论文 + 草稿 + 结果 + md/csv，覆盖冲突、图表缺失、仅引用表、作者/复核者局限。
- **可扩展**：新增解析器、增加 `compare` 多论文对照、导出 BibTeX/CSL JSON 都有清晰接口。

## 6 GitHub 公开链接 +5

`GITHUB_URL.txt` 当前为：

```
https://github.com/liang-92/bohrium-2026-12-academic-skills/tree/main/skills/14-paper-notes-anchored
SKILL.md
```

仓库已公开，链接指向 skill 子目录；第二行保持 `SKILL.md`，不要填私有链接。

## 7 建议的评审演示（5 分钟）

1. 打开 `examples/example_result.md`，指出摘要 31.0 与正文 −28.4 的冲突条目。
2. 打开 `examples/example_result.json` 的 `evidence[]`，随机抽 3 条，对照 `examples/example-case/paper.md` 原文。
3. 运行 `python scripts/notes.py check --draft examples/example_draft.json ...`，展示 0 errors。
4. 改坏一条引句，再跑 `check`，展示 `E-ANCHOR-QUOTE` 与 `pack` 拒绝。
5. 运行 `python scripts/selfcheck.py --result examples/example_result.json`，展示 exit 0。
6. 打开 `NOTES.md` 的“测试记录”，说明修过的 5 个真实问题。

## 8 评测边界

- PDF 样例证明“从页对象到 page 锚点、再到 conflicts 候选”的链路，不证明双栏/扫描件等真实版式的解析鲁棒性；需要另找 2–3 篇公开论文做盲测（记录章节识别率、锚点通过率、耗时）。
- 没有做多人标注一致性（inter-rater reliability）；`results/limits` 的选择仍有主观性。
- 没有做统计重分析；不能评价论文内部效度以外的偏倚。
- 分数是评审判断，本文件只提供证据与复现路径，不声称必然得分。



