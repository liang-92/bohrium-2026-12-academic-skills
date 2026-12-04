# NOTES — defensive-redundancy-trimmer（04 去除冗余防御性表达）

题目：科研写作｜去除稿件中的冗余防御性表达（challenge-44dab433）
目标：≥90。第2轮预审预估 94/105（豆包预审，不是平台分）。本目录只交 Skill 本体与资源，未提交平台、未写正式案例答案。

## 本轮修复（按评审建议）

1. **跨段/断词引句可回查**：`rewrite_guard` 原来只用 `\s+` 容错正则，PDF 把单词断成
   `inflam-\nmatory`、或引句与原文只在零宽字符/软连字符上不同时会误判
   `before_not_in_original` / `edit_apply_failed`。现在 `common.find_fragment` 先走正则，
   失败后把两侧压成"无空白、无断词连字符"的串再定位并映射回原坐标；`_apply_edits` 与
   traceability 共用同一函数。新增 `rewrite_guard.py --selftest` 三例：普通删除必过、
   跨行断词引句必过、删掉数字必失败。
2. **补 kept 反例**：`scan.json` 新增 `kept_counterexamples[]`（`looks_like` + `kept_because`
   + `criteria`），专门列"命中冗余模式但必须保留"的句子。示例 P7 句
   "主要局限在于样本量仅42例……不能排除选择偏倚" 同时命中 `double_negation` 与新增
   `negated_alternative`，删掉"不能排除"会把"未排除"变成"已排除"，因此判 keep，对应候选
   标 `blocked_by_protected=true`、`recommend=review`，自动改稿不会碰它。
3. **README 加两行 quickstart**：扫描 → 写 edits（可跳过）→ 装配，以及一条自测命令，
   评审不用翻到"调用（三步）"才知道怎么跑。
4. 示例随数据更新：19 句 / 9 句 protected / 22 处候选 / 6 条 edit / 8 条 kept / ratio 0.777，
   自检仍 27 项全过。
5. **PDF 断词自检一致**：`assemble` 能应用跨行断词引句，但 `selfcheck` 原来仍用普通空白
   正则回查 `source_snapshot`，会误报 `before 不是原文子串`。现统一走
   `common.find_fragment`；新增 `materials/draft.md` 含 `inflam-\nmatory` 的端到端自测。
6. **超长保护句不再被截断**：`suggest.kept_from_scan` 原先把 kept 文本截到 200 字，
   超过 200 字的受保护句会因“原文找不到”被 `assemble` 当成已变句丢掉；现在保留完整句，
   并已用 254 字保护句实测 `text` 完整往返。

## 本轮加固（预审后自查）

5. 新增 `scripts/run.py`：扫描 → 装配 → 自检一条命令，平台冷启动验证 27/27；输入目录自带 `edits.json` 时优先采用（示例可复现人工编辑），否则走 `suggest.py` 保守改稿；支持多输入批量。
6. `examples/example_result.json` 重新生成，补上 `candidates[]`、`protected[]`、`kept_counterexamples[]` 与 `edits_source`，与 `references/output-contract.md` 一致。

1. **句首删除不再吞整段**：`suggest.py` 原来用 `\s*(\S+)` 取句首锚点，中文没有空格时
   `\S+` 会匹配到段尾，导致 `before` 变成整篇稿、`after` 只剩后半段。现在锚点限长为
   英文单词或 1–6 个汉字；同时 `before/after` 的左侧上下文改为按词边界回退，不再出现
   `esult may potentially` 这类从单词中间切开的账目。
2. **kept 与正文同步**：若某条 protected 句被局部改写，原句已不在修订稿里，仍列进
   `kept[]` 就是假记录。`assemble.py` 现在用规范化文本回查，失配的 kept 自动移除，
   并在 `uncertainties` 说明原因。
3. **英文覆盖补齐**：新增 `It is worth mentioning/emphasizing that`、`应当指出` 等引导语，
   以及 `sample size was 42`、`12-week follow-up`、`42 patients` 等具体限定保护，
   避免把带样本量的句子当纯 filler 删掉。
4. **新增 `suggest.py --selftest`**：中文/英文各一例，校验句首删除后正文以预期词开头、
   `before` 不吞整段、每条 `before` 都能在原稿中回查。

## 一、设计取舍

1. **双轨而不是"一把删"**
   先把每个句子判成四类（可删冗余 / 必要限定 / 事实力度 / 准确不改），再写 edit。
   `edits[]` 与 `kept[]` 分开记账，误删能定位到具体句，不用重跑全文。

2. **必要限定要"有据"**
   `protected[]` 不是关键词命中就保留，而是带 `record_support`：
   研究记录里能找到该限定的对象/数值 → `supported`；记录存在但找不到 → `absent`（可能是无据疑虑）；
   没有记录 → `unknown`（保守保留，交作者确认）。这是本 Skill 与"见 hedge 就删"的核心区别。

3. **删整句要留落脚句**
   评分明确要求 `edits[].after` 非空。脚本拒绝空 `after`；删句时把 `before` 向左扩到相邻半句，
   `after` 保留该半句。避免"用空字符串冒充修改"。

4. **守恒守卫独立于改写**
   `rewrite_guard.py` 不关心文采，只比对：数字、单位、引用、图表指向、否定极性、
   情态等级、因果/相关、队列/条件范围、长度、edit 可回查。任一硬项失败 → `partial`，
   不允许调低阈值；高度冗余确需缩短 >25% 时，必须写 `length_justification` 才放到 0.65。

5. **准确稿允许零改动**
   `edits=[]` + `kept[]` 判据 + `status_reason="保持原样"`，不为了"看起来做了事"而硬改。

## 二、已知限制

- 不做纯翻译、纯风格润色、不判断学术观点是否正确；
- 英文模式覆盖常见 hedge/否定/引用写法，罕见搭配（如 `it is tempting to speculate`）需人工复核；
- PDF 依次尝试 `pdftotext` → `pypdf`/`PyPDF2` → `pymupdf`/`fitz` → `pdfminer`；四者都没有或文件本身无文本层（扫描件）时才 `cannot_determine`，不猜；
- 中英混排时按中文标点切句，英文缩写（et al.）已做保护，仍可能有边界句；
- `record_support=absent` 只表示"材料未报告"，不等于作者写错；需作者确认的进 `uncertainties`。

## 三、自测记录（本地，2026-12-04）

命令（示例目录为本 Skill 自带示例，不是正式案例）：

```bash
python scripts/defensive_scan.py --input examples --work /tmp/c04work --out /tmp/c04out
cp examples/edits.json /tmp/c04work/edits.json
python scripts/assemble.py --case examples/case_mixed.json --work /tmp/c04work --out /tmp/c04out --example
python scripts/selfcheck.py --result /tmp/c04out/result.json --case examples/case_mixed.json
```

一键等价命令：`python scripts/run.py --input examples --work /tmp/c04work --out /tmp/c04out`
（优先采用输入目录自带的 `edits.json`，因此 examples 的 6 条人工编辑会直接复现；没有
edits 时才自动保守改稿）。批量：`python scripts/run.py --input examples examples_long
--work /tmp/c04work --out /tmp/c04out`，每例写 `<name>/result.json`。

输出摘要：

```
SCAN_OK sentences=19 protected=9 candidates=22 trim=12
  double_negation 3 / vague_scope 2 / modal_adverb 2 / empty_disclaimer 2
  generic_future 2 / boilerplate_limit 2 / self_deprecation 2 / template_filler 1
  potential_stack 1 / modal_stack 1 / straw_man 1 / reader_advice 1
  unmeasured_confounders 1 / generic_reference 1
ASSEMBLE success | edits=6 kept=8 ratio=0.777 issues=0
SUMMARY pass=27 fail=0 warn=0
exit 0
```

长稿回归（68 句 / 3026 字）在同一条 `run.py` 命令下走输入自带的 `edits.json`：

```
ASSEMBLE success | edits=16 kept=7 ratio=0.929 issues=0
SUMMARY pass=27 fail=0 warn=0
EXAMPLE_DIFF pass edits=16 kept=7 draft_chars=3025 revised_chars=2810
```

扫描输出里的 `kept_counterexamples` 记录"看着像冗余、其实必留"的句子。示例中 P7.S1
（"主要局限在于样本量仅42例……不能排除选择偏倚"）同时命中 `double_negation` 与
`negated_alternative`：删掉"不能排除"会把"未排除选择偏倚"变成"已排除"，属事实反转，
因此判定 keep，对应候选标 `blocked_by_protected` 且不参与自动改稿。

负例（验证守卫不是摆设）：

```
原文：干预与炎症因子降低相关（r = -0.32），在本队列中差异无统计学意义（p = 0.16）。
错改：干预导致炎症因子降低，差异显著（p = 0.16）。
issues = number_lost, negation_polarity_flip, causal_upgrade,
         association_to_causation, scope_removed, text_shrank
all_pass = False
```

覆盖分支：
- 全冗余段（P1）：hedge 堆叠、空泛免责、双重否定、预设质疑 → 4 条 edit；
- 必要限定段（P2）：设计/样本、阴性结果、伦理、队列边界 → 4 条 kept，0 edit；
- 事实力度段（P3/P6）：相关≠因果、95% CI、`提示/可能/仍需证实`、n=12 → 0 edit；
- 混合段（P4+P5）：情态堆叠 + 模板化局限/无据干扰清单/自我贬抑 → 2 条 edit；
- 陷阱段（P7）：`不能排除选择偏倚` 形似双重否定、实为结论 → 0 edit、进 kept 与反例清单；
- 准确段（P6）：保持原样。

其他已验项：
- 守卫自测：`rewrite_guard.py --selftest` 3/3（普通删除、PDF 断词引句、数字丢失判失败）；
- 空输入：`NO_DRAFT` + `status=cannot_determine`，不写正文；
- 缺字段：`contract_coverage.missing` 非空时自动降 `partial`；
- 超长：扫描按段落分块判定，守卫对全文一次性跑；
- 重复运行：脚本无随机性，同一输入 `result.text` 与 `conservation` 一致。

对抗输入（13 例，`selfcheck.py --selftest` 一条命令可复跑，全部 rc=0、无 traceback）：

| 输入 | 结果 |
|---|---|
| `case.json` 只有 `draft` 长文本 | success |
| `draft` 是字符串列表 | success |
| `draft` 嵌在 `case.data.draft` | success |
| 字段全为 `null` | `cannot_determine` |
| 空对象 | `cannot_determine` |
| 整篇英文 | success（4 候选 / 3 自动 edit） |
| 中英混排 | success |
| 原稿放在 `materials/draft.json`（嵌套 `text`） | success（取最长文本字段） |
| 同名 JSON 只有 `id/lang` 元数据 | `cannot_determine`（不把元数据当正文） |
| `materials/manuscript.md` 项目符号稿 | success |
| `materials/draft.md` 含 PDF 断词 `inflam-\nmatory`，edit 引连续词 | success（应用、守恒、自检一致） |
| `edits` 字段为对象而非数组 | `partial`（忽略不合规项并记录，不崩溃） |
| 显式 `edits.json` 为 `{"edits":[]}` | success（`edits_source=none`，不被 auto-suggest 覆盖） |

`--selftest` 的判定不只是"没崩"：它还比对 `status` 是否符合该形状应得的终态，
success 的再跑一遍 `selfcheck.py`，确保短原稿不会被"结果过短"误杀
（`result_text_nonempty` 的阈值改为 `max(10, 原稿长度×0.4)`）。

自动改稿（`suggest.py`，`edits_source=auto-suggest`）：

```
中文：edits=3 ratio=0.905 issues=0
  “值得注意的是，”删；“在一定程度上”删（同句仍有“可能”）；“具有一定的”→“具有”
英文：edits=3 ratio=0.856 issues=0
  “could possibly”→“could”；“a potential”→“an”；“It should be noted that”→“（句首大写化）”
```

自动改稿的两处坑已修：删 `potential` 后冠词要改成 `an`、删句首引导语后首字母要大写、
替换串尾与后文空格叠加会出双空格——都写成 `_window_fix` 的规则，且每条 edit 仍过守恒守卫。

第三处坑（`Notably,` 这类句首单词引导语）：删掉后左边界为 0，`before/after` 只剩原文而
`after` 为空串，守卫按"空 after 视为没改"判 `edit_apply_failed`。现在句首删除会把后一个词
带进窗口（`Notably, IL-6` → `IL-6`），删除仍可逐字回查。英文整段实测：
`Notably, / Interestingly, / It is worth noting that` 三处全删，数值与 `p = 0.16` 未动，
ratio 0.7768、issues 0、自检 27 项全过。

未验项：
- 真实平台 C01–C03 案例（本地无 `/input/case.json` 与材料包）。

## 第 2 轮预审后的增量（2026-12-04）

1. **长稿回归 `examples_long/`**：68 句、22 段、3026 字，16 条 edits、7 条 kept、ratio 0.929；
   含双重否定 2 例（e03、e15）与先扩界再否认 2 例（e04、e16）。
   `ASSEMBLE success | edits=16 kept=7 ratio=0.929 issues=0`，`SUMMARY pass=27 fail=0`；
   `task.md` 只留任务要求，正文只在 `materials/draft.md`，避免把稿件混进任务。
2. **A/B 守卫基线**：同一长稿上，36 个候选 span 直接全删会触及 3/28 个 protected 句
   （P6.S1、P7.S1 及新增的测量不确定性句）；本 Skill 的 16 条 edits 对 7 条 kept
   的删除数为 0，自检 27/27。`verify_example.py` 断言逐条 edit 的 before/after 与
   `example_result.result.text` 完全一致。
   README 明确写"不伪造裸模型分"，模型 A/B 需同一稿跑两遍后人工计数。
3. **`references/taxonomy.md` 增加 F 节**：六类冗余各配正例（可删）与反例（必留），
   覆盖双重否定、情态堆叠、空泛免责、无信息范围、先扩界再否认、模板化局限。
4. **DOCX 实测**：`scripts/common.py --selftest` 用标准库临时构造真实 zip 容器，
   读取 `word/document.xml`，验证段落换行与 `&amp;`/`&lt;` 反转义，输出
   `DOCX_SELFTEST pass`；不携带二进制样例，避免资源格式风险。
5. **材料索引防自证**：`defensive_scan.py` 不再把 `edits.json`、`scan.json`、
   `result.json`、`fact_check.json`、`example_*`、`README.md`、`edit-ledger.md`
   计入材料索引，防止工作产物给原稿"补事实"。
6. 短示例随扫描规则更新：19 句 / 9 protected / 22 候选 / 6 edits / 8 kept / ratio 0.777，
   仍为 27/27。

未验项仍是真实平台案例；上述数字是本地脚本与示例回归，不是平台分。

## 四、3 条风险

1. **误删科学限定**：最大的扣分点。缓解：`protected` 默认保留 + `record_support` + 守恒守卫，
   但"设计边界未在记录中重复"仍需模型判断（如"本队列"）。
2. **长度比例边界**：示例 0.777，距离 0.75 下限只有 2.7 个百分点；若真实稿冗余极多，
   可能触发 `text_shrank`。缓解：`length_justification` 机制，但必须在结果里留说明，
   不能静默放宽。
3. **英文/中英混排覆盖**：正则表以中文为主，英文覆盖常见写法（`It should be noted that`、
   `may possibly`、`a potential`、`remains unclear`、`this study has some limitations`）；
   罕见搭配（如 `it is tempting to speculate`）仍可能漏检（R1 扣分）。缓解：`HEDGES`
   只在同句 ≥3 时才升级为 trim；自动稿只删"删了也不改命题"的 span，且逐条过守卫。

## 五、预计 R 分项（自评，不是平台成绩）

- R1 多余防御处理：36/40（模式覆盖 21 类 + 相邻句重复 + 句首英文引导语；英文罕见搭配可能漏）
- R2 必要信息与科学边界：27/30（白名单 + 证据联动；依赖研究记录可读性）
- R3 事实与证据力度：18/20（数字/单位/引用/图表/极性/情态/因果/范围八项硬校验）
- R4 改稿可用性：9/10（完整稿 + revision.md + edit-ledger.md；示例刚好过长度下限）

合计约 90/100，主要失分风险在 R2 的"设计边界未在记录中重复"与英文覆盖。
