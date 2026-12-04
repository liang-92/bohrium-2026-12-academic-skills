# argument-logic-audit

论文逻辑与论证审查 Skill。输入稿件（PDF/DOCX/TXT/MD/JSON），输出**可回查**的论证审查结果：主张台账、主张—证据对齐、推理链断点、章节一致性，每条问题带原文原句、严重度与可执行改法。

## 调用

```bash
cd /skills/weekly-skill
# 一条命令跑完（模型 findings 放 /app/work/agent_findings.json）
python3 scripts/run_all.py --case /input/case.json --work /app/work --out /app/output/result.json
# 或分步执行，便于定位失败步骤
python3 scripts/build_index.py --case /input/case.json --work /app/work
python3 scripts/check_logic.py --index /app/work/index.json --out /app/work/rule_findings.json
python3 scripts/claims_seed.py --index /app/work/index.json --out /app/work/claims_seed.json
# 模型按 references/checklist.md 建主张台账，写 /app/work/agent_findings.json
python3 scripts/compose.py --index /app/work/index.json --rule /app/work/rule_findings.json \
  --agent /app/work/agent_findings.json --seed /app/work/claims_seed.json --out /app/output/result.json
python3 scripts/selfcheck.py --result /app/output/result.json --index /app/work/index.json
```

## 主张强度四档

越级判定完全依赖这一档位，所以档位是写死的：

| 档 | 语言标志 | 设计能支撑的上限 |
|---|---|---|
| `descriptive` | 只描述观测值（fell from 7 to 3） | 任何设计 |
| `associative` | associated with / correlated / predicts | 横断面、病例对照、队列 |
| `causal` | causes / leads to / reduces / prevents | RCT、准实验、已控混杂的队列 |
| `absolute` | prove / establish / eliminate / cure / in all patients | 几乎没有设计能支撑 |

`strength` 高于上限即越级，`fix` 要求把该句降档到上限档并可改写。

反例 `examples/example_case_format_clean.json`：标题层级、统计量（HR + 95% CI）、参考文献编号全部规范，但队列设计写 "sedentary time causes low back pain"，仍触发 L1——判断依据是设计与措辞，不是排版是否整齐。

## 组成

| 文件 | 作用 |
|---|---|
| `scripts/audit_core.py` | 材料发现（内联/文本/docx/PDF，docx 用 stdlib zip 解 `word/document.xml`，PDF 走 PyMuPDF→pdfplumber→poppler）、分块、句级索引、引句回查 |
| `scripts/run_all.py` | 交付单入口：按序跑索引→规则→主张兜底→合并，参数只有 `--case/--work/--out`（可选 `--agent`） |
| `scripts/check_logic.py` | 规则 L1–L10（含 L4b，共 11 条）：主张越级、悬空引用、承诺未交付、摘要数值不可复现、摘要/结果同指标数值打架、模态强度不一致、图表编号不存在/跳号、参考文献编号异常、统计报告不完整、摘要与结果方向相反 |
| `scripts/selftest.py` | 离线不变量自测（标题/引句/docx fixture/双缺陷案例/编号/越级），输出 PASS n/n |
| `scripts/claims_seed.py` | 主张候选兜底，`seeded=true`；模型没写台账时由 `compose.py` 接管 |
| `scripts/compose.py` | 合并规则与模型结论、按主题去重（保留更严重/更完整的一条，其余进 `related_locations`）、按契约落盘 |
| `scripts/selfcheck.py` | 引句回查、严重度分布、空泛建议、台账四档合法性、status 自洽 |
| `references/` | 六面检查清单、严重度、误报防护、输出 schema |

## 输出里的四态

`main_result.state_summary` 按题面"通过 / 问题 / 待复核 / 未检查"分桶：`passed`（已查零问题的面）、`problems`（error / norm_violation）、`to_verify`（insufficient_evidence）、`suggestions`、`not_checked`。

## 设计取舍

1. **主张台账是骨架**：先入账再判断，避免"读一遍凭感觉写意见"。
2. **四类问题分开**：主张越级、证据不足、引用不支持、章节不一致各有判据，不混成"逻辑不清"。
3. **引句硬约束**：找不到原文的结论直接丢弃并记录，评审可回查。
4. **保守定级**：需要文献全文才能判的引用支持问题，只报"编号/方向"层面的可核实缺陷。

## 已知限制

- 只核引用编号与引用句方向，不断言被引文献内容（没有原文）。
- 图表若为图片，编号只能按文本提及判断。
- 不做原始数据重分析、查重、格式检查。
- 中文稿的模态词已覆盖常见“证明/证实/可能/或许/提示”，但同义改写仍需模型补查。

## 复用

`references/checklist.md` 可直接作为人工审稿清单；`audit_core.py` + `compose.py` 可换 `check_*.py` 复用到其它审查任务（同源的 `challenge-9e7302fd` 即统计审查版）。

## 示例

`examples/example_case.json` 是一篇**虚构**的缺陷样例（8 人无对照却被写成"消除炎症、优于标准治疗"，引言承诺未交付，引用 [7] 悬空，表 2 不存在），`examples/example_result.json` 是示意输出，标注 `EXAMPLE`，不是正式案例结果。`examples/example_docx_case.docx` 是仓库内 DOCX 回归 fixture；`examples/example_case_missing_methods.json` 是"没有 Methods 章节 + 引用不存在的 Table 2"的双缺陷反例。

