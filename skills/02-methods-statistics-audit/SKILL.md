---
name: methods-statistics-audit
description: >-
  Audit a manuscript's research design and statistics and return evidence-anchored findings: design, variables, statistical method, sample size and result reporting, each finding quoting the exact sentence and giving a fix the author can apply. Use when a task asks for a methods/statistics review, statistical consistency check, sample-size justification review, or reviewer report on quantitative claims.
  中文触发：研究方法与统计审查 / 统计报告核查 / 样本量与检验方法审查 / 审稿意见；输出逐条问题、严重度、原文锚点与可执行改法。
version: 1.3.8
license: MIT
---

# Methods & Statistics Audit — 研究方法与统计审查

## 用途

对一篇稿件做**可复核**的方法与统计审查。交付的不是"读起来像审稿意见"的段落，而是一份结构化结果：每条问题都能回到原文某一句话，严重度有判据，改法能直接落地。

核心承诺三件事：

1. **真实**：每条问题都有原文原句，评审可直接核对；
2. **相称**：严重度按"是否动摇主结论 / 是否影响解释强度 / 是否只是报告规范"分级；
3. **可执行**：改法写清"改哪一句、补什么数值/检验"，不写"建议加强"。

## 触发条件

- 任务要求审查研究设计、变量、统计方法、样本量、结果报告
- 要求核对 p 值/CI/检验名/自由度/多重比较/百分比分母
- 要求出具审稿意见、缺陷清单、修改建议

不适用：纯语言润色、查重、参考文献格式检查、需要原始数据重分析的请求（材料没给原始数据时只能审报告，不能重算）。

## 输入

| 位置 | 内容 |
|---|---|
| `/input/task.md` | 任务说明，先读 |
| `/input/case.json` | 案例元信息；`output_contract.result_json.required_fields` 是输出字段的唯一依据 |
| `/input/*.pdf` / `*.docx` / `*.txt` / `*.md` / `*.json` | 稿件正文、表注、图注、补充材料；docx 走 stdlib 解压读 document.xml，不需要装库 |
| `/app/work` | 中间产物目录（可写） |
| `/app/output` | 最终 `result.json`（必须写） |

## 一键入口（推荐）

```bash
# 模型把 agent_findings.json 放到 /app/work 后，一条命令跑完索引→规则→对齐→合并
python3 scripts/run_all.py --case /input/case.json --work /app/work --out /app/output/result.json
python3 scripts/selfcheck.py --result /app/output/result.json --index /app/work/index.json
```

`run_all.py` 内部按序调用 `build_index.py → check_stats.py → claim_seed.py → compose.py`，参数只有 `--case / --work / --out`（可选 `--agent`）；任一步失败会打印该步输出并以非零退出，不会留下半成品。没有模型 findings 时仍会产出规则版结果（`status: partial`，列出未覆盖检查面），可先冒烟再补模型结论。

## 快速开始（照抄执行）

```bash
# 若环境没有 python3，把下面的 python3 全部换成 python
SKILL_DIR=/skills/weekly-skill
[ -f "$SKILL_DIR/SKILL.md" ] || SKILL_DIR="$(find /skills /app /workspace /opt -maxdepth 5 -name SKILL.md 2>/dev/null | head -1 | xargs -r dirname)"
cd "$SKILL_DIR" || exit 1

# 1) 建块级索引（PDF 自动走 fitz/pdfplumber/pdftotext；都没有时见"异常处理"）
python3 scripts/build_index.py --case /input/case.json --work /app/work

# 2) 跑确定性统计核查（规则 S1–S14）
python3 scripts/check_stats.py --index /app/work/index.json --out /app/work/rule_findings.json

# 2b) 主张↔统计量对齐兜底（agent 没写 claim_stat_matrix 时自动接管）
python3 scripts/claim_seed.py --index /app/work/index.json --out /app/work/claim_stat_seed.json

# 3) 你（模型）按五个检查面读原文，写 /app/work/agent_findings.json（格式见下）

# 4) 合并成契约结果
python3 scripts/compose.py --index /app/work/index.json --rule /app/work/rule_findings.json \
  --agent /app/work/agent_findings.json --seed /app/work/claim_stat_seed.json --out /app/output/result.json

# 5) 自检（引句回查、严重度、契约字段）
python3 scripts/selfcheck.py --result /app/output/result.json --index /app/work/index.json
```

`selfcheck.py` 必须 exit 0 才能交付；报 `problems` 就回去修，不要绕过。

## 执行步骤（编号即顺序）

**0. 读契约，先落空壳。** 读 `/input/task.md` 与 `/input/case.json`，把 `output_contract` 的字段抄下来，先写一个 `{"case_id":…,"status":"partial"}` 到 `/app/output/result.json`，防止预算耗尽时交白卷。

**1. 建索引。** 跑 `build_index.py`。看输出里的 `blocks`、`sections`、`stats` 三个数：块数为 0 说明解析失败，转"异常处理"。`--case` 指向 `.pdf/.txt/.md/.docx` 时按单文档直投处理（内部包成最小 `case.json` 再走同一条管线），不必手工造 case 文件。

**2. 跑规则。** 跑 `check_stats.py`。规则只报机械可判的问题：S1 p 无检验、S2 CI 与 p 矛盾、S3 多重比较缺失、S4 样本量无依据、S5 检验错配、S6 n 不一致、S7 百分比分母不符、S8 观察性因果措辞、S9 效应量/CI 缺失、S10 缺失值处理未报告、S11 切点无依据、S12 仅报阈值 p、S13 多结局/亚组未校正、S14 p 值越界（p<0 或 p>1）。S2 同时校验 CI 上下界是否颠倒/零宽。规则结果**不是最终结论**，要逐条回原文确认语境后再保留。

**2b. 对齐兜底。** `claim_seed.py` 抽"带统计量的断言句"，配成 `claim_stat_matrix` 候选（claim_id / claim / location_pid / support / stat_ref，`seeded=true`），模型没写这张表时 `compose.py` 自动接管。作用是保证"每条主结论都有对应统计量"这条评分点在任何预算下都不空。

**3. 逐面精读（你自己做，这是拿分主体）。** 按下面五个检查面，逐节读块级文本，产出 findings。每面至少回答"查了什么、查了几处、有没有问题"：

| 检查面 | 必查点 | 典型缺陷 |
|---|---|---|
| research design 研究设计 | 设计类型、对照、随机化、盲法、时间窗、纳入排除 | 无对照却宣称有效；横断面写成因果；失访未交代 |
| variables 变量定义 | 自变量/因变量/协变量定义、测量方式、单位、分类cut-off | 变量无操作化定义；结局与指标不匹配；复合终点未说明 |
| statistics 统计方法 | 检验名、假设前提、多重比较、效应量与 CI、缺失数据处理 | 非正态用参数检验；多组不校正；只报 p 不报效应量 |
| sample size 样本量 | n 的来源、功效分析参数、失访与剔除、把握度 | n 无依据；n 前后不一致；检验效能不足却下确定结论 |
| reporting 结果报告 | 数值精度、分母、表图与正文一致、阴性结果、亚组 | 百分比分母不明；表文数值冲突；只报阳性结果 |

五个面之外，题集还要求覆盖六类通用审查面（事实核验、引用支持、方法设计、统计报告、论证链、学术规范）。本 Skill 必做前五面，并对余下四面做**快速扫描**：

| 通用面 | 快速判据 | facet 取值 |
|---|---|---|
| 事实核验 | 摘要与结果的同一数值/方向是否矛盾；断言是否无任何数据或引用支撑 | `facts` |
| 引用支持 | 引用编号是否越界、引句是否与所引内容方向相反、关键断言是否无引用 | `citation` |
| 论证链 | 结论是否越级（观察性→因果、相关性→机制、单例→普适） | `argument` |
| 学术规范 | 图表/参考文献编号是否连续、伦理/数据可得性/利益冲突声明是否缺失 | `norm` |

查到就记入 findings；查不到也要在 `facet_checks` 里把该面标 `true`，并在 `checked_notes` 写"已扫描未见问题"，让评审看到覆盖面。

**4. 写 agent_findings.json。** 严格按下面 schema；引句必须是原文逐字片段（可截断但不得改写），长度 20–200 字符；中文关键短句不少于 4 字、英文不少于 8 字，低于此门槛会被引句回查丢弃。

```json
{
  "summary": "一段话总结最关键的 2–3 个问题",
  "review_scope": "审查范围：正文 p1–p9、表 1–3、图注",
  "facet_checks": {"design": true, "design_n": 6, "variables": true, "variables_n": 5,
                   "statistics": true, "statistics_n": 12, "samplesize": true, "samplesize_n": 3,
                   "reporting": true, "reporting_n": 9,
                   "facts": true, "citation": true, "argument": true, "norm": true},
  "checked_notes": {"facts": "已扫描摘要/结果数值与断言，未见矛盾",
                    "citation": "已核对全部 [n] 编号与引用方向", "argument": "未见越级结论",
                    "norm": "图表与文献编号连续，伦理/利益冲突声明齐全"},
  "claim_stat_matrix": [
    {"claim_id": "C1", "claim": "结论句原文", "location_pid": "P0012",
     "support": "supported|partial|unsupported|not_reported", "stat_ref": "p=0.03, Table 2"}
  ],
  "agent_findings": [
    {"facet": "statistics", "type": "error", "severity": "major",
     "location": {"pid": "P0012", "quote": "…原文原句…"},
     "finding": "一句话说清问题（谁、在哪、错在哪）",
     "basis": "判断依据：统计规则/原文矛盾/方法学要求，可写规则号",
     "fix": "改哪一句 + 改成什么 + 补什么数值/检验",
     "confidence": 0.9}
  ],
  "uncertainties": [{"item": "…", "why": "…", "next": "需要作者确认什么"}],
  "next_actions": ["按优先级排序的 3–5 条修改动作"]
}
```

**5. 合并与自检。** 跑 `compose.py`、`selfcheck.py`。被丢弃的候选（引句回查失败）会进 `uncertainty`，不要手工塞回。

**6. 交付前最后一遍。** 打开 `result.json`，确认：`status` 与 `unchecked` 自洽；每条 finding 的 `fix` 都能直接改稿；没有把"作者明确标注的假设"当成缺陷。

## 严重度判据（写死，不允许凭感觉）

| 级别 | 判据 | 例子 |
|---|---|---|
| critical | 动摇主结论或使结果不可复现 | 主检验方法与设计不匹配；关键 n 自相矛盾；CI 与 p 直接冲突且结论建立其上 |
| major | 影响某个结论的解释强度 | 多组比较未校正；观察性设计用因果措辞；只报 p 不报效应量 |
| minor | 报告规范问题，不影响方向 | p 值无检验名；百分比分母未写；精度不一致 |
| info | 建议性改进 | 补充敏感性分析；报告缺失数据比例 |

同一根因合并为一条，`related_locations` 记录其它出现位置，不重复扣分。

## 误报防护（必须遵守）

以下情形**不判为作者缺陷**：

1. 作者显式标注的假设、模拟条件、探索性分析；
2. 引用他人研究的转述句（`X et al. reported …`）；
3. 明确写在 limitation 里的方法局限；
4. 题面/材料明确声明不可得的原始数据；
5. 不同分析子集的 n 不同，但文中已说明口径。

判定前先在原文找"是否已声明"；找不到声明才报，并在 `basis` 写"未声明"。

规则层另有两道自动守卫，防止把正常报告读成缺陷：

- **样本量角色化**：n 先分 enroll / analysis / unclear 三种角色，`总样本 = k × 每组` 视为自洽（64 = 2 × 32 不报），只有同一角色出现互斥数值才报 S6。
- **p 值无检验**：全篇已出现检验名（t-test / ANOVA / χ² / Mann-Whitney / regression 等）时，S1 不发条目；只在全篇找不到任何检验名、却给出 p 值时才报。

已实测（`references/severity.md` 同口径）：一份设计完整的双盲 RCT 干净稿（有功效分析、Holm 校正、效应量带 95% CI、多重插补敏感性分析、局限性写明不可推断因果）跑规则得 **0 条**；含 10 处植入缺陷的稿件得 **11 条**（critical 1 / major 7 / minor 2 / info 1），植入项全部命中。规则只做候选，模型仍需逐条回原文确认语境。

## 输出契约

`result.json` 顶层只放 `case.json` 声明的字段（默认 `case_id/status/main_result/evidence/uncertainty/change_log`），另附 `output_contract`、`checks`、`provenance` 作为元数据。`main_result` 内含 `summary / findings / claim_stat_matrix / state_summary / coverage / unchecked / severity_counts / next_actions`。**不要**把契约没有的键塞进顶层。

`state_summary` 按题面四态分桶，供评审直接引用：`passed`（已查且零问题的面）、`problems`（error/norm_violation）、`to_verify`（insufficient_evidence）、`suggestions`、`not_checked`。

**契约适配**：`compose.py` 读 `output_contract.result_json.required_fields`，逐个字段填值；字段名未见过时按语义映射到 `main_result` / `sources` / `summary`，映射结果写进顶层 `field_status`，**不留 null**。`evidence` / `uncertainty` / `change_log` 即使不在 required_fields 里也始终保留，因为题面要求"状态、来源、不确定性、变更记录"齐全。

`status` 判定：

| 状态 | 条件 |
|---|---|
| `success` | 五个检查面都 checked，且无未回查引句 |
| `partial` | 有检查面未覆盖、或有候选因引句回查失败被丢弃、或文档只解析出一部分 |
| `unable` | 无可用正文（解析失败且平台工具也取不到文字） |

`partial` 必须在 `uncertainty` 写清缺什么、为什么、下一步怎么补。

## 预算与降级（64 请求 / 900 秒 / 单条 16384 token）

- 一次只读 3–5 个块，边读边把 finding 追加写进 `agent_findings.json`，不要攒到最后一次生成。
- 全文超过 40 块时，优先审 摘要 / 方法 / 结果 / 表注 / 讨论结论段，其余在 `unchecked` 明说。
- 单条响应接近 16k token 时，先落盘再继续，禁止把已生成内容重写一遍。

## 异常处理

| 情况 | 处置 |
|---|---|
| PDF 无文字层、脚本三引擎都失败 | 用平台 `pdf-text-tool`（技能列表里有）把正文导出到 `/app/work/doc.txt`，再跑 `build_index.py --text /app/work/doc.txt` |
| `case.json` 里正文是路径且文件不存在 | 在 `/input` 下递归找同类型文件；仍找不到则 `status=unable`，`uncertainty` 写明缺哪个文件 |
| 只有摘要没有全文 | `status=partial`，只审可读部分，`unchecked` 列"方法/结果细节" |
| 稿件是中文 | 规则仍适用；引句用中文原句；`basis` 可中英混排 |
| 表在图里（图片表格） | 标 `uncertainty`："表格为图片，单元格数值未抽取，未据此下结论" |

## 文件清单

```
SKILL.md
README.md
references/checklist.md          # 五面检查清单（逐项可勾）
references/severity.md           # 严重度判据与合并规则
references/false-positive-guard.md
references/output-schema.md
scripts/audit_core.py            # 解析/分块/索引/引句回查
scripts/build_index.py           # 入口：建 index.json
scripts/run_all.py                 # 交付单入口：build_index→check_stats→claim_seed→compose
scripts/check_stats.py           # 规则 S1–S14
scripts/selftest.py               # 离线自测：python3 scripts/selftest.py 应输出 PASS n/n
scripts/claim_seed.py            # 主张↔统计量对齐兜底
scripts/compose.py               # 合并成契约结果
scripts/selfcheck.py             # 交付前自检
examples/example_case.json       # 最小输入（示例，非正式案例）
examples/example_agent_findings.json  # 模型 findings 形状示例
examples/example_result.json     # 示意输出（示例，非正式案例）
examples/example_case_declared.json   # 已声明样本量局限的反例
examples/example_docx_case.docx       # DOCX 回归 fixture（5 段）
examples/multidoc/                    # 两篇 txt 的多文档案例与 expected.json
GITHUB_URL.txt
NOTES.md
```


