---
name: argument-logic-audit
description: >-
  Audit a manuscript's argument structure and return evidence-anchored findings: claims and their evidence, reasoning gaps, overreach, citation support, section-to-section consistency, each with the exact sentence and a fix the author can apply. Use when a task asks for a logic/argument review, claim-evidence check, reviewer report on reasoning, or consistency audit between abstract, results and discussion.
  中文触发：论文逻辑与论证审查 / 主张与证据核对 / 推理链审查 / 章节一致性审查 / 审稿意见；输出逐条问题、严重度、原文锚点与可执行改法。
version: 1.4.6
license: MIT
---

# Argument & Logic Audit — 论文逻辑与论证审查

## 用途

审查一篇稿件的**论证结构**：作者主张了什么、证据支撑到什么程度、推理链断在哪、章节之间是否自洽。交付结构化结果，每条问题带原文原句、严重度与可执行改法。

三件承诺：

1. **真实**：每个问题能回到原文某一句，评审可直接核对；
2. **分层**：区分"主张越级""证据不足""引用不支持""章节不一致""事实错误"五类，不混为一谈；
3. **可执行**：改法写清改哪句、补什么证据、把哪个结论降级。

## 触发条件

- 要求审查论文逻辑、论证链、主张与证据的对应
- 要求核对摘要/结果/讨论之间是否一致
- 要求出具审稿意见、缺陷清单、修改建议

不适用：纯语言润色、查重、参考文献格式检查、需要原始数据重分析的请求。

## 输入

| 位置 | 内容 |
|---|---|
| `/input/task.md` | 任务说明，先读 |
| `/input/case.json` | `output_contract.result_json.required_fields` 是输出字段唯一依据 |
| `/input/*.pdf` `*.docx` `*.txt` `*.md` `*.json` | 稿件正文、表注、图注、补充材料；docx 用 stdlib 解压 `word/document.xml`，不需要外部库 |
| `/app/work` | 中间产物 |
| `/app/output` | 最终 `result.json` |

## 一键入口（推荐）

```bash
# 模型把 agent_findings.json 放到 /app/work 后，一条命令跑完索引→规则→主张兜底→合并
python3 scripts/run_all.py --case /input/case.json --work /app/work --out /app/output/result.json
python3 scripts/selfcheck.py --result /app/output/result.json --index /app/work/index.json
```

`run_all.py` 内部按序调用 `build_index.py → check_logic.py → claims_seed.py → compose.py`，参数只有 `--case / --work / --out`（可选 `--agent`）；任一步失败会打印该步输出并以非零退出。没有模型 findings 时仍会产出规则版结果（`status: partial`，列出未覆盖检查面），可先冒烟再补模型结论。

## 快速开始（照抄执行）

```bash
# 若环境没有 python3，把下面的 python3 全部换成 python
SKILL_DIR=/skills/weekly-skill
[ -f "$SKILL_DIR/SKILL.md" ] || SKILL_DIR="$(find /skills /app /workspace /opt -maxdepth 5 -name SKILL.md 2>/dev/null | head -1 | xargs -r dirname)"
cd "$SKILL_DIR" || exit 1

python3 scripts/build_index.py --case /input/case.json --work /app/work
python3 scripts/check_logic.py --index /app/work/index.json --out /app/work/rule_findings.json
python3 scripts/claims_seed.py --index /app/work/index.json --out /app/work/claims_seed.json

# 你（模型）按 references/checklist.md 建主张台账、逐项对齐证据，写 /app/work/agent_findings.json
# 规则只在候选层面：agent_findings.json 里没写 claims 时，compose 自动用 claims_seed.json 兜底

python3 scripts/compose.py --index /app/work/index.json --rule /app/work/rule_findings.json \
  --agent /app/work/agent_findings.json --seed /app/work/claims_seed.json --out /app/output/result.json
python3 scripts/selfcheck.py --result /app/output/result.json --index /app/work/index.json
```

`selfcheck.py` 必须 exit 0 才交付。

## 执行步骤

**0. 读契约，先落空壳。** 读 `/input/task.md` 与 `/input/case.json`，把 `output_contract` 字段抄下来，先写 `{"case_id":…,"status":"partial"}` 到 `/app/output/result.json`。

**1. 建索引。** `build_index.py`。块数为 0 → 见"异常处理"。`--case` 给 `.pdf/.txt/.md/.docx` 时按单文档直投处理（内部包成最小 `case.json`），不必手工造 case 文件。

**2. 跑规则。** `check_logic.py` 覆盖十一条：主张越级（L1）、悬空引用（L2）、承诺未交付（L3）、摘要数值不可复现（L4）、摘要与结果同指标数值打架（L4b）、模态强度不一致（L5）、图表编号不存在（L6）、图表编号跳号（L7）、参考文献编号异常（L8）、统计报告不完整（L9）、摘要与结果方向相反（L10）。规则结果要逐条回原文确认语境。

**2b. 主张候选兜底。** `claims_seed.py` 从摘要/结论/讨论里按断言动词抽 3–8 条候选主张，带上 pid、章节、强度档、段落内证据（表号/图号/引用号/p 值），`seeded=true` 标明"待模型确认"。作用有二：预算耗尽或模型没写台账时，结果里不会出现空 `claims`；模型写台账时，它与自己抽的条目对表，避免漏掉讨论段的强断言。

**3. 建主张台账（拿分主体，你自己做）。** 从摘要、引言末段、结果首段、讨论首段、结论抽核心主张，一条一条入账：

```json
{"id": "C1", "claim": "主张原句（≤120 字）", "pid": "P0012", "section": "Abstract",
 "kind": "author|cited|hypothetical|background",
 "strength": "descriptive|associative|causal|absolute",
 "evidence": [{"type": "result|table|figure|citation|none", "ref": "Table 2 / [12] / p=0.03", "pid": "P0021"}],
 "support": "direct|partial|background|none"}
```

**强度四档**（`strength` 只能取这四值，判错档就是判错越级）：

| 档 | 语言标志 | 例 |
|---|---|---|
| descriptive | 只描述观测到的量 | "symptom score fell from 7 to 3" |
| associative | associated with / correlated / predicts | "sleep duration was associated with SBP" |
| causal | causes / leads to / reduces / prevents | "the drug lowers mortality" |
| absolute | prove / establish / eliminate / cure / in all patients / demonstrates | "proves X eliminates inflammation in all patients" |

越级 = `strength` 高于设计所能支撑的档；设计支撑上限：横断面/病例对照 = associative，单臂前后 = descriptive（无对照不能判 causal），RCT = causal，绝对档基本无设计能支撑（除非是全因死亡这类硬终点且效应极大）。

**4. 六类对齐检查（每类至少给结论，没有问题也要记 checked）。** 评分要求覆盖事实核验、引用支持、方法设计、统计报告、论证链、学术规范六个面；本 Skill 的强项是后四面，前两面做快速扫描并在 `checked_notes` 留痕。

| 检查面 | 必查内容 | 典型缺陷 |
|---|---|---|
| facts 事实核验 | 摘要/结果/讨论中同一数值、方向、样本量是否自相矛盾；断言是否有数据或引用支撑 | 摘要 n 与结果 n 不同；同一指标两个值 |
| citation 引用支持 | 引用编号是否存在；被引句是否支持该主张（仅能核编号与措辞，不断言文献内容） | 悬空引用 [9]；引用句与主张方向相反 |
| methods 方法设计 | 设计能否支撑该主张；对照、随机化、盲法是否与结论强度匹配 | 单组实验写"优于标准治疗" |
| statistics 统计报告 | p 值/CI/效应量是否齐全；显著性是否被写成重要性 | 只报 p<0.05；无 CI 却断言效应大小 |
| argument 论证链 | 前提→结论是否缺步；是否漏掉替代解释；是否把必要条件写成充分条件 | "A 与 B 相关，故 A 导致 B"；样本代表性推全体 |
| norms 学术规范 | 图表/参考文献编号是否连续；伦理、数据可得性、利益冲突声明是否缺失 | 表 2 不存在；参考文献重号 |
| 章节一致（附加） | 摘要承诺 vs 结果交付；讨论是否引入新数据 | 引言承诺未做；讨论出现结果中没有的数字 |

**5. 写 agent_findings.json。**

```json
{
  "summary": "最关键 2–3 个论证问题",
  "review_scope": "摘要、引言、结果、讨论、结论；表 1–2",
  "claims": [ … 主张台账 … ],
  "cross_section": [
    {"promise": "引言承诺原句", "promise_pid": "P0004", "delivery": "对应结果原句或 none",
     "delivery_pid": "P0019", "status": "delivered|missing|weakened"}
  ],
  "facet_checks": {"facts": true, "facts_n": 4, "citation": true, "citation_n": 8,
                   "methods": true, "methods_n": 3, "statistics": true, "statistics_n": 5,
                   "argument": true, "argument_n": 6, "norms": true, "norms_n": 4},
  "checked_notes": {"facts": "摘要与结果数值已逐条对照", "methods": "设计强度与结论措辞已核对",
                    "norms": "图表与文献编号连续"},
  "agent_findings": [
    {"facet": "claim_overreach|citation_unsupported|reasoning_gap|section_mismatch|fact_error|norm|argument_jump",
     "type": "error|insufficient_evidence|norm_violation|suggestion",
     "severity": "critical|major|minor|info",
     "location": {"pid": "P0012", "quote": "原文原句"},
     "finding": "一句话说清：哪句主张、缺什么、断在哪",
     "basis": "判断依据（规则号/原文对照/推理规则）",
     "fix": "改哪一句 + 补什么证据 + 把哪个结论降级",
     "confidence": 0.9}
  ],
  "uncertainties": [...],
  "next_actions": ["按优先级排序的 3–5 条"]
}
```

**6. 合并与自检。** `compose.py` + `selfcheck.py`。引句回查失败的候选不会进结论，会进 `uncertainty`。

**7. 交付前最后一遍。** 检查：没有把引用他人观点/假设句当成作者矛盾；`cross_section` 每条的 status 有原文依据；`fix` 都能直接改稿。

## 严重度判据

| 级别 | 判据 | 例子 |
|---|---|---|
| critical | 主结论缺关键证据，或论证链断在核心环节 | 摘要结论在结果中无对应；因果结论建立在相关性数据上 |
| major | 某个结论的解释强度被高估 | 单中心样本推全体；把"未发现差异"写成"无差异" |
| minor | 章节衔接/引用规范问题 | 引言承诺未完全交付；图表编号引用错位 |
| info | 可选增强 | 补一个替代解释的排除实验 |

同根因合并一条，其它位置进 `related_locations`。

**边界三例**（定级卡住时照这三条对齐）：

1. critical：摘要主结论「X 降低死亡率」在结果中没有任何死亡数据，只是替代终点改善 → 主结论缺关键证据。
2. major：同一句「X 降低死亡率」有死亡数据但来自单中心 8 人、无对照 → 结论方向有数据，强度被高估，不到 critical。
3. minor：正文写「见表 2」而实际是表 3，数值与结论都不受影响 → 编号规范问题，不升级为 major。

## 误报防护

不判为缺陷：作者显式假设、引用他人结论（`X et al. reported`）、明确写在 limitation 的局限、假设句（`if …`）、材料明确说明不可得的数据。

判定顺序：先在原文找"是否已声明/是否引述"，找不到才报，并在 `basis` 写"未声明"。

## 输出契约

顶层只放 `case.json` 声明字段（默认 `case_id/status/main_result/evidence/uncertainty/change_log`），另附 `output_contract`、`checks`、`provenance`。`main_result` 含 `summary / claims / state_summary / findings / cross_section / coverage / unchecked / severity_counts / next_actions`。

`state_summary` 按题面四态分桶：`passed`（已查且零问题的面）、`problems`（error/norm_violation）、`to_verify`（insufficient_evidence）、`suggestions`、`not_checked`。

**契约适配**：`compose.py` 按 `output_contract.result_json.required_fields` 逐字段填充；陌生字段名按语义映射到 `main_result` / `sources` / `summary`，映射记录进 `field_status`，不留 null；`evidence` / `uncertainty` / `change_log` 始终保留。

`status`：`success` = 六个核心检查面全 checked 且无引句回查失败；`partial` = 有未覆盖或有候选被丢弃；`unable` = 无可用正文。`partial` 必须在 `uncertainty` 写明缺口。

## 预算与降级（64 请求 / 900 秒 / 单条 16384 token）

- 每次读 3–5 块，finding 追加落盘；不要攒到最后一次生成。
- 超过 40 块时优先 摘要/引言末段/结果首段/讨论/结论，其余进 `unchecked`。
- 单条响应接近 16k token 先落盘再继续。

## 异常处理

| 情况 | 处置 |
|---|---|
| 无文字层 PDF 且三引擎失败 | 用平台 `pdf-text-tool` 导出文本到 `/app/work/doc.txt`，再 `build_index.py --text …` |
| 材料里只有摘要 | `partial`，只审摘要与可读段落，`unchecked` 列方法与结果细节 |
| 中文稿 | 规则适用；引句用中文原句 |
| 表格是图片 | `uncertainty` 标注未抽取，不据此下结论 |

## 文件清单

```
SKILL.md
README.md
references/checklist.md            # 主张/证据/推理/章节四项检查清单
references/severity.md
references/false-positive-guard.md
references/output-schema.md
scripts/audit_core.py              # 解析/分块/引句回查（与统计审查同源）
scripts/build_index.py
scripts/run_all.py                   # 交付单入口：build_index→check_logic→claims_seed→compose
scripts/check_logic.py             # 规则 L1–L10（含 L4b）
scripts/selftest.py                 # 离线自测：python3 scripts/selftest.py 应输出 PASS n/n
scripts/claims_seed.py             # 主张候选兜底（seeded=true）
scripts/compose.py
scripts/selfcheck.py
examples/example_case.json
examples/example_agent_findings.json
examples/example_result.json
examples/example_case_format_clean.json
examples/example_docx_case.docx     # DOCX 回归 fixture（5 段）
examples/example_case_missing_methods.json  # 缺 Methods + Table 2 不存在的双缺陷反例
GITHUB_URL.txt
NOTES.md
```


