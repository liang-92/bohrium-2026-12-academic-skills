# defensive-redundancy-trimmer

清理学术稿件中的**冗余防御性表达**，同时保住**必要科学限定**。逐句最小编辑，
每条修改可回滚，并用守恒守卫核对数字、单位、引用、图表指向、否定极性与情态强度。

快速开始：`python3 scripts/run.py --input /input --work /app/work --out /app/output`（扫描 → 装配 → 自检）。
分步执行：`python3 scripts/defensive_scan.py --input /input --work /app/work --out /app/output`
→ 写 `work/edits.json`（可跳过）→ `python3 scripts/assemble.py --case /input/case.json --work /app/work --out /app/output`。
只想验证环境：`python3 scripts/selfcheck.py --selftest`，期望 `SELFTEST pass=13 fail=0`。

## 安装

```bash
# 平台：把本目录放到 /skills/weekly-skill
ls /skills/weekly-skill/SKILL.md

# 本地：任意目录即可，脚本按自身位置定位，不依赖当前工作目录
python3 scripts/defensive_scan.py --help
```

依赖：Python ≥3.8 标准库。可选 `pdftotext`（poppler）读取 PDF；没有则 PDF 记为不可读，
不会猜内容。无第三方包、无网络请求。

## 调用（三步）

```bash
SKILL_DIR=/skills/weekly-skill

# 1) 扫描：生成原稿快照、句表、必要限定清单、冗余候选，并先写一份 partial result.json
python3 "$SKILL_DIR/scripts/defensive_scan.py" \
    --case /input/case.json --input /input --work /app/work --out /app/output

# 2) 由 Agent 读 work/scan.json，写 work/edits.json（每句四选一，见 references/taxonomy.md）
#    若用 run.py 且输入目录自带 edits.json，会先复制到 work/edits.json 再装配；
#    若 work 仍无 edits，assemble 用 suggest.py 生成只删冗余 span 的保守改稿（edits_source=auto-suggest）
#    若明确写 {"edits": []}，视为“原稿已准确”，不触发 auto-suggest（edits_source=none）

# 3) 装配 + 守恒回验 + 自检
python3 "$SKILL_DIR/scripts/assemble.py" \
    --case /input/case.json --work /app/work --out /app/output
python3 "$SKILL_DIR/scripts/selfcheck.py" --result /app/output/result.json
```

`assemble.py` 同时产出：

- `result.json`：机器结果（`case_id`、`status`、`task`、`result.text`、`edits`、`kept`、
  `conservation`、`evidence`、`uncertainties`、`checks`、`output_contract` 镜像）；
- `revision.md`：完整修订稿，可直接在 Word/Markdown 续改；
- `edit-ledger.md`：before → after → reason → risk 的修改账。

## 输入

| 位置 | 内容 |
|---|---|
| `/input/case.json` | `case_id`、材料路径、`output_contract`；字段名不固定，按实际键读 |
| `/input/task.md` | 任务与编辑要求、锁定范围 |
| `/input/materials/*` | 研究记录、完整原稿、编辑要求（`.md/.txt/.docx/.pdf/.csv/.json`） |

找不到原稿时输出 `status=cannot_determine`，列材料清单，不臆造正文。

## 输出契约

`result.json` 逐字段覆盖 `output_contract`；无法映射的字段写 `null` 并在
`contract_coverage.missing` 说明。完整字段表见 `references/output-contract.md`。
`status` 四态：`success / partial / cannot_determine / refused`。

## 判定要点

- **可删**：无具体对象的免责、双重否定、同义 hedge 堆叠、无信息范围词、
  先扩界再否认、模板化局限、自我贬抑、无据干扰因素清单；
- **必留**：样本/设计/条件/剂量/时间窗、阴性结果、统计不确定性、引用他人结论、
  伦理与授权、忠实翻译锁定段、相关≠因果的措辞；
- **不得动**：数字、单位、引用编号、图表指向、否定极性、情态等级。

一句速记：**有具体对象的限定是科学，没有对象的谨慎是冗余。**

## 自检与示例

```bash
python3 scripts/run.py --input examples --work /tmp/c04work --out /tmp/c04out
# 一键：扫描 → 装配 → 自检；无 edits.json 时自动保守改稿

python3 scripts/selfcheck.py --result examples/example_result.json --case examples/case_mixed.json
# 期望：SUMMARY pass=27 fail=0 warn=0，exit 0

python3 scripts/selfcheck.py --selftest
# 期望：SELFTEST pass=13 fail=0，exit 0

python3 scripts/verify_example.py
# 期望：EXAMPLE_DIFF pass edits=16 kept=7 draft_chars=3025 revised_chars=2810

python3 scripts/rewrite_guard.py --selftest
# 期望：SELFTEST pass=3 fail=0（普通删除 / PDF 断词引句 / 数字丢失必失败）

python3 scripts/suggest.py --selftest
# 期望：SELFTEST pass=2 fail=0（中文/英文句首删除不吞整段、不从单词中间切）

python3 scripts/common.py --selftest
# 期望：DOCX_SELFTEST pass（标准库 zip+XML 读取真实 docx 容器，含 &amp; 与 <tag> 转义）
```

`examples_long/` 是 68 句、22 段、3026 字的长稿回归案例：16 条 edits、7 条 kept、ratio 0.929，
覆盖双重否定与"先扩界再否认"各 2 例；`ASSEMBLE success | issues=0`，
`SUMMARY pass=27 fail=0`。它证明长稿不会因句数增加而漏判，也不把
`不能排除选择偏倚` 这类具体否定误删。

## A/B 对照口径（防误删，不伪造模型分）

本仓库没有模型调用，因此不声称跑过"裸模型 vs 本 Skill"的模型分。可复现的是
**同一份 `examples_long` 上的守卫基线**：

| 口径 | 无守卫的候选直删 | 本 Skill |
|---|---|---|
| protected 句被触及 | 3/28 句（P6.S1、P7.S1 及新增的测量不确定性句） | 0/28 句 |
| 候选处理 | 36 个候选 span 全删，包含必要边界 | 16 条最小 edits + 7 条 kept；候选 span 由显式 edit 或整句保留处理 |
| 结果自检 | 无守恒检查 | `SUMMARY pass=27 fail=0` |

裸模型 A/B 的复现方法：同一 `materials/draft.md` 分别让裸模型改写一次、让本 Skill
的 `scan → edits → assemble` 跑一次，按 `protected` 句是否被改、候选句是否漏改
两项人工计数；不要用模型自评代替。表里的 3/28 与 0/28 是脚本可复算的守卫基线，
不是平台分，也不是裸模型分。

`--selftest` 会在临时目录里造 13 种输入形状（字符串/数组/嵌套 draft、null、
空目录、纯英文、中英混排、JSON 原稿、只有元数据的 JSON、Markdown 项目符号稿、
PDF 断词、畸形 edits、显式零改动 edits），各自跑一遍 scan → assemble → selfcheck，用来验证“换形状不崩、
没原稿就降级、显式零改动不被 auto-suggest 覆盖”。它不依赖 `examples/`，可单独作为回归测试。

`examples/` 是**示例，不是正式案例结果**：
`case_mixed.json` + `draft.md` + `research_record.md` + `edit_requirements.md` 是输入，
`edits.json` 是判定账，`example_scan.json` 是扫描输出，`example_result.json` 是示意结果
（含 `"EXAMPLE": true`）。示例覆盖五个分支：全冗余段（P1）、必要限定段（P2）、
事实力度段（P3/P6）、混合段（P4+P5）、陷阱段（P7，"不能排除选择偏倚"形似双重否定、
删掉即反转事实，进 `kept[]` 与 `kept_counterexamples[]`）——见 `examples/README.md`。

## 限制

- 不做纯翻译/纯风格润色；不判断学术观点是否正确；
- 不替作者决定结论范围；`record_support=absent` 只提示"材料未报告"，不等于作者写错；
- PDF 扫描件无文本层时无法处理（`cannot_determine`）；
- 英文稿件的模式覆盖常见 hedge/否定/引用写法，罕见搭配需人工复核；
- 修改量不作为质量指标：准确稿可以零改动。

## 复用

- 换学科：`references/taxonomy.md` 的白名单按学科补 criterion（如剂量-反应、时间窗）；
- 换语言：`defensive_scan.py` 的 `REDUNDANT`/`PROTECT` 表加正则即可，其余流程不变；
- 换期刊：把 `references/rewrite-rules.md` 的情态阶梯替换为目标期刊的 house style；
- 批量：`python3 scripts/run.py --input caseA caseB --work /app/work --out /app/output`，
  每个输入写 `work/<name>/` 与 `out/<name>/`；单输入仍使用给定的 `work`/`out`，不嵌套。

## 文件

```
SKILL.md
README.md
references/{taxonomy,rewrite-rules,guard-spec,output-contract,checklist}.md
scripts/{common,defensive_scan,rewrite_guard,suggest,assemble,selfcheck,verify_example,run}.py
examples/{case_mixed.json,draft.md,research_record.md,edit_requirements.md,
          edits.json,example_scan.json,example_result.json,example_revision.md,
          README.md}
examples_long/{case.json,task.md,edits.json,example_scan.json,
               example_result.json,example_revision.md,edit-ledger.md,
               README.md,materials/*}
GITHUB_URL.txt
NOTES.md
```
