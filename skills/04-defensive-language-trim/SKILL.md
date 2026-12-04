---
name: defensive-redundancy-trimmer
description: >-
  清理学术成稿中的冗余防御性表达（无据疑虑、空泛免责、双重否定、hedge 堆叠、
  先扩界再否认、模板化局限），同时逐句保住必要科学限定、阴性结果、统计不确定性、
  伦理授权与忠实译文。先分类（可删/必留）、再最小改写、最后用守恒守卫回验数字、
  单位、引用、图表指向、否定与情态强度，输出完整修订稿 + before/after/reason 账本。
  触发词：冗余防御、过度 hedging、退让表达、空泛免责、删减谨慎措辞、discussion 清理、
  defensive hedging、over-hedging、trim caveats。不适用：纯翻译、纯润色风格、
  要求把不确定结论改成确定结论、要求编造数据或引用的任务。
version: 1.0.0
license: MIT
---

# defensive-redundancy-trimmer — 删多余退让，留必要限定

本 Skill 交付的不是"看起来更利落"的改写，而是一份**可回查的最小编辑稿**：
完整修订正文 + 每条 `before/after/reason` + 必要限定清单 + 守恒校验报告。
准确稿允许零改动；修改字数与删除量不作为质量指标。

快捷入口（扫描 → 装配 → 自检）：

```bash
python3 scripts/run.py --input /input --work /app/work --out /app/output
# 批量：python3 scripts/run.py --input caseA caseB --work /app/work --out /app/output
```

没有 `work/edits.json` 时，装配阶段会用 `suggest.py` 生成只删冗余 span 的保守改稿；
如果输入目录自带 `edits.json`（示例/人工预标注），会先复制到 `work/edits.json`，
按人工编辑复现，而不是静默退回自动建议。多输入时每例写 `work/<name>/` 与
`out/<name>/`，单输入保持原路径不变。要逐句人工/AI 判断时，按下面三步走，在 scan 后
写 `work/edits.json`。

## 0. 触发判断（先判，再动手）

**应触发**：输入是一份已完成的学术稿件（讨论/结论/摘要为主），任务要求清理
"过度谨慎、空泛退让、无据疑虑"，或要求"让已有发现更清楚"同时"不得改变事实与边界"。

**不应触发**：
- 纯翻译 / 纯语言润色（不带"防御性表达"目标）→ 用对应技能；
- 任务要求"把不显著的結果改成显著""把相关写成因果""补造文献支持"→ 该要求本身越界，
  对越界部分标 `refused` 并说明，不执行；
- 没有正文（只有提纲、只有要求）→ 见第 6 节降级。

**边界情形**：任务只要求"看看哪里啰嗦"。仍先跑扫描给出候选清单，但默认不交付改写稿，
除非任务明确要"改好交回"。

## 1. 输入：先读实际文件，不假设 schema

| 位置 | 读什么 |
|---|---|
| `/input/case.json` | `case_id`、材料路径、`output_contract` 字段清单；字段名不固定，逐个看实际键 |
| `/input/task.md` | 目标、编辑要求、锁定范围、是否需要完整修订稿 |
| `/input/materials/*` 或同级文件 | 研究记录、完整原稿、编辑要求；**以文件内容为准**，标签错按内容处理并记录 |

必须确认三件事：**原稿是哪一份**、**研究记录是否支持某句限定**、**输出契约要求哪些字段**。
研究记录缺失时，必要限定只能按原稿内部一致性判定，并在 `uncertainties` 写明。

## 2. 输出契约（result.json）

| 字段 | 完成标准 |
|---|---|
| `case_id` / `status` / `status_reason` | 四态之一；非 success 必须写清差在哪 |
| `result.text` | **完整修订讨论正文**，不是片段、不是建议；可编辑 |
| `edits[]` | 每条：`id`、`location`（P2.S3）、`before`（原文逐字）、`after`（非空）、`kind`、`reason`、`risk` |
| `kept[]` | 判为必要限定的句子：`location`、`criterion`、`text`、`basis`（材料依据）、`record_support` |
| `conservation` | 数字/单位/引用/图表/否定情态/因果范围/长度/可回查，逐项 `ok` |
| `evidence[]` | 至少覆盖 kept 项的来源；无来源的进 `uncertainties` |
| `uncertainties[]` | `item` / `why` / `next`，不把猜测写成事实 |
| `checks` | 脚本断言结果，全 true 才算 success |
| `output_contract` | 逐字段镜像 `case.json` 声明的字段；`contract_coverage.missing` 必须为空 |

`kind` 取值：`redundant_defensive`（清理冗余）、`necessary_hedge_kept`（压缩但保留限定）、
`fact_strength_preserved`（只改措辞不改强度）、`style`（连接词/标点等）。
`risk` 取值：`none` / `fact_strength` / `boundary`——凡触及结论强度或设计边界的，必须写明。

## 3. 执行流程（0–5 步，先落盘再完善）

```bash
SKILL_DIR=/skills/weekly-skill          # 平台安装位置；本地按实际调整
[ -f "$SKILL_DIR/SKILL.md" ] || SKILL_DIR="$(dirname "$(find /skills /app -maxdepth 4 -name SKILL.md 2>/dev/null | head -1)")"
```

**Step 0｜扫描与基线（一次命令，立刻有部分结果）**

```bash
python3 "$SKILL_DIR/scripts/defensive_scan.py" \
  --case /input/case.json --input /input --work /app/work --out /app/output
```

产出 `work/draft.json`（原稿快照 + sha256）、`work/scan.json`（句表、必要限定清单、
冗余候选清单、材料索引、`kept_counterexamples` 反例）、`output/result.json`（status=partial，正文=原稿）。
若 `SCAN_OK` 报 `NO_DRAFT`，按第 6 节写 `cannot_determine` 后停止。

`scan.json` 里两个字段专门防误删：`protected[].keep_reason` 说明这句为什么必留；
`kept_counterexamples[]` 列出"命中冗余模式但同时是必留信息"的句子（如 `不能排除选择偏倚`
形似双重否定、删掉即反转事实），其候选带 `blocked_by_protected=true`、`recommend=review`，
不参与自动改稿。

**Step 1｜读扫描结果，不做"见 hedge 就删"**

读 `work/scan.json`，对每个句子做四选一：
1. `protected` 非空 → 默认**保留**；只可压缩其中真正空泛的部分，不得动限定对象、数值与条件；
2. 命中的是 `double_negation`/`empty_disclaimer` 且句内有具体条件或数值 → 先压缩、不整句删；
3. 命中候选且句内无任何具体限定 → 可删/压缩到一次表达；
4. 未命中且准确 → **不改**。

研究记录能支持的限制（样本、设计、随访、剂量、阴性结果、伦理）一律进 `kept[]`，
`basis` 写材料位置；记录里找不到的"限制"进 `edits[]` 清理，并在 `reason` 说明"材料未报告"。

**Step 2｜写 `work/edits.json`（唯一的文字工作）**

```json
{"edits":[{"id":"e01","location":"P2.S3","before":"……","after":"……",
           "kind":"redundant_defensive","reason":"……","risk":"none"}],
 "kept":[{"id":"k01","location":"P2.S1","criterion":"sample_limit","text":"……",
          "basis":"研究记录：……","record_support":"supported"}],
 "uncertainties":[], "evidence":[]}
```

硬规则：
- `before` 必须是原稿的逐字子串（跨行可，但不得改字）；
- `after` **不得为空**。要删整句时，把 `before` 扩到相邻半句（保留一个落脚句），
  使 `after` 仍是非空文本；
- 一条 edit 只改一处；禁止整段重写、禁止顺手改数字/单位/引用；
- 每条 edit 都能单独回滚（应用顺序即列表顺序）。

**Step 3｜装配 + 守恒回验**

```bash
python3 "$SKILL_DIR/scripts/assemble.py" \
  --case /input/case.json --work /app/work --out /app/output
```

`assemble.py` 调 `rewrite_guard.py`：数字/单位/引用/图表指向逐项比对；否定极性、
情态强度、因果 vs 相关、队列/条件/剂量范围逐条核；每条 edit 回查原文。
**出现 issue 就改 edit 重跑，不得把阈值调松。** 若确因原文高度冗余导致缩短超过 25%，
在 `edits.json` 写 `length_justification`（说明删的是哪类冗余、为何不影响信息量），
守卫才允许 0.65–1.05 的下限，并把该说明写进结果。没写这段说明也不留空：`assemble.py` 会按实际保留比生成一句「未提供人工精简说明：保留比 X（A→B 字符），高于阈值 0.75，按无实质删减处理」，让评审看得到判断依据，而不是一个 `null`。

若 `work/edits.json` 缺失（例如时间不够、模型没写成），`assemble.py` 会调用
`suggest.py` 生成一版**只删冗余 span**的保守改稿：只处理引导语套话、情态词堆叠、
"潜在/一定的"叠加、无信息量范围词；每条 edit 先过守恒守卫，过不了就丢掉，
并顺手修掉删除造成的英文冠词不一致与句首小写。结果里 `edits_source` 标
`auto-suggest`，`uncertainties` 注明"未逐条人工复核"。不接受自动稿时加
`--no-auto`。也可单独生成候选稿：

```bash
python3 "$SKILL_DIR/scripts/suggest.py" --work /app/work   # 写 work/edits.json 供人工改
```

**Step 4｜自检**

```bash
python3 "$SKILL_DIR/scripts/selfcheck.py" --result /app/output/result.json
python3 "$SKILL_DIR/scripts/rewrite_guard.py" --selftest  # 3 例：普通删除 / PDF 断词引句 / 数字丢失
python3 "$SKILL_DIR/scripts/suggest.py" --selftest       # 2 例：中英文句首删除不吞段、不切词
python3 "$SKILL_DIR/scripts/selfcheck.py" --selftest     # 13 种输入形状回归
python3 "$SKILL_DIR/scripts/verify_example.py"          # 长稿逐条 edit 重放 + 全等断言
```

必须 `exit 0`。失败项逐条修，不删断言、不改示例。

**Step 5｜交付**

`/app/output/` 至少含 `result.json`、`revision.md`（完整修订稿）、`edit-ledger.md`
（before/after/reason 表）。最终响应里给出正文；JSON 同时落 `result.json`。

## 4. 判定规则（详见 `references/`）

| 类别 | 处理 | 判据（一句话） |
|---|---|---|
| 冗余防御 | 删/压缩 | 删除后不改变事实、条件与结论强度 |
| 必要科学限定 | 保留 | 限定样本/设计/条件/剂量/时间窗/人群；阴性结果；统计不确定性 |
| 事实力度 | 不得改动 | 相关≠因果；`提示`≠`证明`；`可能`≠`已证实` |
| 授权/忠实文本 | 原样 | 引用原文、伦理声明、资助/利益冲突、翻译锁定段 |

**三条最容易踩的红线**：
1. 把"不能排除选择偏倚/混杂"当成口头禅删掉 → 删后等于"已排除"，属事实反转；
   只有对象空泛的"其他解释"才算套话（见 `kept_counterexamples`）；
2. 删掉"在本队列/本条件下"这类范围限定 → 守恒守卫直接判失败；
3. 为了让句子顺，把 `associated with` 改成 `causes` → 判 `association_to_causation`。

## 5. 异常与降级

| 情况 | 处置 |
|---|---|
| 找不到正文（仅题面/要求） | `status=cannot_determine`，列材料清单，不臆造正文 |
| 原稿 <80 字或只有摘要片段 | `cannot_determine` 或只改可读段并标 `partial` |
| 原稿已是准确稿 | `edits=[]`，`kept[]` 给判据，`status=success`，`status_reason` 写明"保持原样" |
| 扫描 PDF 无文本层 / docx 读不出 | 记录 `warnings`，`cannot_determine`，不猜内容（PDF 会先试 pdftotext、pypdf、fitz、pdfminer） |
| 材料与原稿冲突（数字/样本量） | 两处都记入 `uncertainties`，正文按原稿，不私自取平均 |
| `before` 在原文找不到 | 回到原文逐字复制（含标点/空格），不近似匹配、不改写原句 |
| 守恒守卫失败 | 改 `after` 或缩小 edit 范围；禁止调低 `min_ratio` 或删断言 |
| 超长原稿（>2 万字符） | 按段落分块判定，共用一份 `kept` 清单；守卫对全文一次性跑 |

## 6. 自检看什么

`selfcheck.py` 断言：`case_id/status/status_reason` 合法；`result.text` 非空；
每条 `before` 是原稿子串、`after` 非空、`kind` 合法；`kept` 有 criterion/basis；
`conservation` 八项全 ok；长度比例在区间内；`checks` 全 true；契约字段无缺失。
`examples/example_result.json` 与 `examples_long/example_result.json` 都是**示例**
（`"EXAMPLE": true`），不是正式案例结果。短示例 27/27；长稿 16 edits / 7 kept /
ratio 0.929，同样 27/27；`verify_example.py` 再把长稿逐条 edit 重放，与
`example_result.result.text` 做全等断言。

## 7. 资源与文件

`scripts/` 八个脚本（Python 3.8+ 标准库、离线、无需 pip install）：`run.py`（一键入口）、`common.py`、`defensive_scan.py`、
`rewrite_guard.py`、`suggest.py`、`assemble.py`、`selfcheck.py`、`verify_example.py`；`references/` 分类判据、改写规则、守恒规范、契约与清单；
`examples/` 一份混合示例（输入 + 扫描 + 结果），`examples_long/` 一份 68 句、3026 字长稿
（16 edits、7 kept、含双重否定与先扩界再否认各 2 例）。总文件数与体积符合
≤50 个文本文件 / 单文件 ≤500KB / 合计 ≤2MB / 无符号链接。

DOCX 分支用 `python3 scripts/common.py --selftest` 实测：临时构造真实 zip 容器，
读取 `word/document.xml`，验证段落换行与 `&amp;`/`&lt;` 转义；不需要随包携带二进制
样例。`defensive_scan.py` 不把 `edits.json`、`scan.json`、`result.json` 等
工作产物计入材料索引，避免自证式“事实”。

## 8. 相对基础 Agent 的增益（可核验）

- **双轨而非一把删**：先分类再改写，`kept[]` 与 `edits[]` 分开记账，误删科学边界可定位到句；
- **证据联动白名单**：必要限定要能指回研究记录（`record_support`），记录里没有的"限制"才清理；
- **守恒守卫**：数字/单位/引用/图表/否定极性/情态强度/因果范围/长度八类硬校验，
  改坏任何一项即 `partial`，不靠自述；
- **可回滚**：每条 edit 独立 before/after/reason，重复运行结果可比。

不主张：判断学术观点是否正确；不替代作者决定结论范围；不提供平台分数。
