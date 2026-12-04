# methods-statistics-audit

研究方法与统计审查 Skill。输入一篇稿件（PDF/DOCX/TXT/MD/JSON 材料），输出**可回查**的审查结果：每条问题带原文锚点、严重度判据与可执行改法。

## 安装与调用

评测环境把本 Skill 装在 `/skills/weekly-skill`；本地克隆到任意目录也能跑（脚本按自身位置定位）。

```bash
cd /skills/weekly-skill
# 一条命令跑完（模型 findings 放 /app/work/agent_findings.json）
python3 scripts/run_all.py --case /input/case.json --work /app/work --out /app/output/result.json
# 或分步执行，便于定位失败步骤
python3 scripts/build_index.py --case /input/case.json --work /app/work
python3 scripts/check_stats.py --index /app/work/index.json --out /app/work/rule_findings.json
python3 scripts/claim_seed.py --index /app/work/index.json --out /app/work/claim_stat_seed.json
# 模型按 references/checklist.md 逐面精读，写 /app/work/agent_findings.json
python3 scripts/compose.py --index /app/work/index.json --rule /app/work/rule_findings.json \
  --agent /app/work/agent_findings.json --seed /app/work/claim_stat_seed.json --out /app/output/result.json
python3 scripts/selfcheck.py --result /app/output/result.json --index /app/work/index.json
```

`selfcheck.py` exit 0 才算可交付。

## 实测精度

| 材料 | 规则输出 | 说明 |
|---|---|---|
| 干净稿（双盲 RCT，功效分析 62/组、ANOVA + Holm、效应量带 95% CI、多重插补敏感性分析、局限性写明不可推断因果） | **0 条** | 无缺陷稿件不产生噪声 |
| 缺陷稿（10 处植入缺陷） | **11 条**（critical 1 / major 7 / minor 2 / info 1） | 植入项全部命中 |
| 反例：作者已声明"未做功效分析、便利样本、underpowered"（`examples/example_case_declared.json`） | **S4 0 条** | 已声明的局限不重复当缺陷；其余规则照常 |

第一版在干净稿上误报 1 条（128 = 2 × 64 被判"n 不一致"），改为样本量角色化判定后归零。这条误报留在 `references/severity.md` 作为守卫示例。

## 组成

| 文件 | 作用 |
|---|---|
| `scripts/audit_core.py` | 发现材料（内联文本/`.txt`/`.md`/`.json`/`.docx`/`.pdf`，PDF 依次尝试 PyMuPDF/pdfplumber/pdftotext）、分块、建句级索引、引句回查；docx 用 stdlib zip 解 `word/document.xml` |
| `scripts/run_all.py` | 交付单入口：按序跑索引→规则→对齐→合并，参数只有 `--case/--work/--out`（可选 `--agent`） |
| `scripts/build_index.py` | 入口；`--text` 可接平台 `pdf-text-tool` 导出的纯文本 |
| `scripts/check_stats.py` | 14 条确定性规则（S1–S14），只报机械可判问题 |
| `scripts/selftest.py` | 离线不变量自测（标题/引句/docx/规则），输出 PASS n/n |
| `scripts/claim_seed.py` | 主张↔统计量对齐兜底；模型没写 `claim_stat_matrix` 时自动接管 |
| `scripts/compose.py` | 合并规则与模型结论、去重、按契约落 `result.json`；引句回查失败的一律丢弃并记录 |
| `scripts/selfcheck.py` | 契约字段、引句回查、严重度分布、空泛建议、对齐表合法性、status 自洽 |
| `references/` | 五面检查清单、严重度判据、误报防护、输出 schema |

## 输出里的四态

`main_result.state_summary` 按题面"通过 / 问题 / 待复核 / 未检查"给出分桶，评审不必自己汇总：

| 键 | 含义 | 来源 |
|---|---|---|
| `passed` | 已查且零问题的检查面 | `coverage` 中 `checked=true` 且 `findings=0` |
| `problems` | 确认的缺陷 | `type` 为 `error` / `norm_violation` |
| `to_verify` | 结论需作者或原始数据才能定 | `type` 为 `insufficient_evidence` |
| `suggestions` | 可选增强 | `type` 为 `suggestion` |
| `not_checked` | 预算内未覆盖的面 | `unchecked` |

## 设计取舍

1. **规则与判断分离**：脚本只做可复算的事（p/CI/n/百分比/检验错配），语义判断交给模型并在 `facet_checks` 记账。这样既有确定性，又不会把规则误报当结论。
2. **引句是硬约束**：`compose.py` 会把找不到原文的结论丢弃，`selfcheck.py` 再查一遍。评审不用相信模型，只要回查。
3. **严重度与"能不能复核"绑定**：需要原始数据才能判的，一律降为 `insufficient_evidence`，不冒充 error。
4. **不编数据**：脚本不生成任何文献、DOI、数值；示例只是形状演示。
5. **空表不许交**：主张↔统计量对齐表和检查面台账都有规则兜底，预算耗尽时结果仍完整，只是条目标 `seeded=true` 等模型复核。

## 已知限制

- PDF 无文字层且系统没有 OCR 时，只能请平台 `pdf-text-tool` 导出文本；否则 `status=unable`。
- 图片表格里的数值不抽取，遇到时写进 `uncertainty`，不据此下结论。
- 不做原始数据重分析、查重、参考文献格式检查。
- 表格若被解析为纯文本，行列结构会丢失；需要表格级结论时先看 `uncertainty` 里是否已标注。

## 复用

- 检查清单可直接用于人工审稿；`severity.md` 可用于其它审查类任务定级。
- `audit_core.py` 与 `selfcheck.py` 与题目无关，换成 `check_*.py` 即可复用到逻辑审查、引用审查等场景（本目录同源的 `challenge-16d4414d` 就是这么做的）。

## 示例

`examples/example_case.json` 是一篇**虚构**的缺陷样例（横断面宣称因果、CI 与 p 矛盾、n 不一致、百分比分母不符），`examples/example_result.json` 是对应的示意输出；`examples/example_agent_findings.json` 给出模型 findings 的填写形状；`examples/example_case_declared.json` 是已声明样本量局限的反例。均标注 `EXAMPLE`，不是正式案例结果。

