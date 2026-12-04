# 自测记录与已知风险

## 本轮加固（解析与判定）

1. 解析层与 02 共用：编号标题支持 `1.` / `2.1.`，带句点的编号行不再误判为标题（参考文献条目恢复为正文块）；中文按 `。！？` 切句；PDF 双栏按 gutter 分带重排。
2. L1 观察性设计补 `cohort`，并跳过 hedge 句（may/might）与他人研究的转述引用，减少把“可能相关”误判为越级。
3. L2 支持无方括号的编号文献表（`1. Smith J. ...`）计算文献最大编号，正文 `[5]` 悬空引用现在能判出。
4. L6/L7 图表题注允许 `Table 2` 后无标点，避免把已存在的表判成“不存在的表”；L8 改为在整块文本内识别编号，修复归一化后换行丢失导致永不触发的问题。
5. L5 要求摘要强断言与讨论 hedge 句至少有 2 个实词重叠，否则不报“模态不一致”。
6. `anchor` 无页码时输出 `节名 / PID`，不再出现 `pNone`。
7. `compose.py`：模型给的 facet 若已是六面名（facts/citation/...）则直接透传；零问题稿件不再判 `partial`；契约子字段（findings/claims 等）映射为对应列表；无 agent 时用前三条问题的 fix 兜底 `next_actions`，并用 related_locations 兜底 `cross_section`。
8. `selfcheck.py`：零 findings 只告警；引句回查与 02 同一套容错。


## 本轮修复（按评审建议）

1. L4 拆出 L4b：原规则只判“摘要数值在结果里找不到”，对“摘要 57%、结果 47%”这种同指标数值打架会误判成漏报。现按关键词重合挑最相近的结果句，若两边都有百分数且取值不同，报 `error/major` 并给 related_locations；单测（摘要 57% vs 结果 47%）命中，文案为“摘要写 57%，结果段同一指标写 47%”。

## v1.2.0 变更

1. 主张台账兜底：`claims_seed.py` 按断言动词抽候选主张，带 pid / 章节 / 强度档 / 段落内证据，`seeded=true`；`compose.py` 在 `agent_findings.json` 没给 `claims` 时自动接管，避免交白卷。
2. 强度四档统一为 descriptive / associative / causal / absolute（原来有 speculative，与"越级"判定口径不一致）；示例台账 5 条已按四档重标。
3. 跨 facet 主题去重收紧：主题词表从"校正 / p 值 / table"这类宽词换成"多重比较 / 两两 / 精确 p / 图表编号"这类专指词。原口径把"未校正混杂"与"多组两两 t 检验"并成一条，丢掉一个独立缺陷；改后示例从 10 条回到 11 条。
4. `selfcheck.py` 增加台账校验：`strength` 必须落在四档、`support` 合法、`seeded` 却标 `direct` 会告警、台账少于 3 条会告警。

## 本地自测（Windows, Python 3.13）

1. 缺陷样例 `examples/example_case.json` → 6 blocks / 6 sections，规则直接命中 7 条：
   - 观察性设计使用 all patients / demonstrates（L1，2 条）
   - 引用 [7] 超出参考文献最大 [4]（L2）
   - 引言承诺（剂量优化、12 个月安全、复发率比较）在结果中无交付（L3，命中率 15%）
   - 摘要 0.04 / 57% 在结果中无对应（L4）
   - 正文引用 Table 2 但材料无题注（L6）
   - 只报 p 未给效应量/CI（L9）
2. 与模型 6 条合并去重后 10 findings：critical 1 / major 6 / minor 3，`selfcheck.py` exit 0（problems 0 / warnings 0）。
3. 去重策略回归：规则 major 与模型 critical 同句时，保留 critical（已验证 F001）；规则 major 与模型 major 同句时按文本信息量择优，另一处进 `related_locations`。
4. claims_seed 在示例稿上抽 3 条（该稿只有短摘要 + 讨论两段），模型版台账 5 条，两者一致的是 3 条核心断言。
5. 契约健壮性（`test_contract.py`）：required_fields 换成 `case_id/status/review_report/sources/notes/main_result` 后，6 个字段全部非空，`field_status` 记 9 条映射。这一测抓到真实缺陷：原实现只输出 required_fields，`evidence`/`uncertainty`/`change_log` 被丢掉 → 自检报"缺少顶层字段"；已改为契约字段优先、审计三件套恒保留。
6. 兜底路径：删掉 `agent_findings.json` 里的 `claims` 后重跑，`compose.py` 自动改用 `claims_seed.json`，`claims` 非空、自检不告警。

## 待验项

- 正式案例契约字段名未见过；`compose.py` 按 `required_fields` 映射，未知字段名会落到 `main_result` 并在 `field_status` 记录（待补）。
- 多篇稿件合并索引时，`claims` 需按篇标注来源，SKILL.md 已要求 `review_scope` 写清。
- 扫描版 PDF 依赖平台 `pdf-text-tool`；无文字层时降为 `partial/unable`。

## 已知风险

1. L3 承诺交付用关键词重合率判断（阈值 34%），同义改写可能漏报或误报；最终由模型复核，规则条只当提示。
2. L5 模态一致性只在"摘要强断言 + 讨论出现弱化"时触发，反向（摘要弱、讨论强）未覆盖，需模型补查。
3. 图表编号在没有任何题注时仍按正文引用报缺失；图片表格的单元格数值不抽取，表格被解析为纯文本时行列关系会丢失。

## 已修缺陷（本轮实测发现）

1. 均值/SD 识别漏检：与 02 同源的 `audit_core.mean_sd` 只认 `30.5 ± 2.3`，漏 `mean of 30.5 (SD 2.3, n=40)`、`30.5 (SD 2.3)`、`M = 30.5, SD = 2.3`，会让"效应量/CI 缺失"类规则在已报离散度的段落上误报。已扩成四条替代分支并兼容尾部 `, n=40`。
2. `--case` 直接给 `.pdf/.txt/.md/.docx` 时 `json.loads` 抛 `JSONDecodeError`。已加单文档直投分支（内部包成最小 `case.json`），PDF 入口实测出 5 blocks / 3 sections。
3. 只拿 `examples/example_result.json` 单跑 `selfcheck.py` 时，默认 `--index /app/work/index.json` 不存在会 `FileNotFoundError`（且返回统计里再取一次 `index["blocks"]` 会二次崩）。已改为索引缺失时降级为结构自检并在 `warnings` 说明；带索引时引句回查照旧，伪造引句实测仍报 `problems` 非空。

### L10：摘要与结果方向相反

摘要写「升高/增加」，结果段对同一指标写「降低/下降」（或反之），且两处共享至少两个实词时，报 major/error，置信度 0.75。只比方向词，不做语义推断；带否定词（no/not/未见/无显著）的句子跳过，避免把「无显著升高」误判成方向冲突。

### 本轮再修（L6/L10 + 引句）

- L6：正文引用表/图但全文没有任何对应题注时也报（原先 declared 为空直接跳过，漏掉「只引不做」的缺陷）；题注存在时仍只报编号不存在。
- L10 支持中文：英文按实词重叠 ≥2，中文按去停用字后的共享汉字 ≥4，或共享一个非泛用双字词（如“疼痛”）判断同一指标；短句“疼痛下降57%”也能触发方向冲突。
- compose/selfcheck 对中文引句放宽到 4 字（英文仍 8 字）。
- L1/L5 支持中文：横断面/观察性/回顾性/队列/病例对照/单中心等设计词，导致/引起/造成/使得等因果词，证明/证实等强断言与可能/或许/提示/似乎等 hedge，使中文稿也能触发主张越级与模态不一致。

### 第 2 轮评分建议落地

- 新增 `scripts/run_all.py`：`--case/--work/--out`（可选 `--agent`）串起索引→规则→主张兜底→合并，失败即非零退出；无模型 findings 时产出 `partial` 规则版。
- 新增 docx 实测用例：`selftest.py` 的临时 `.docx` 已升级为仓库内 `examples/example_docx_case.docx` fixture，读回正文后跑完整规则。
- `references/checklist.md` 增加 L1–L10「论证缺陷 × 规则 × 严重度 × 不覆盖情形」覆盖表。
- 新增 `examples/example_case_format_clean.json` 与自测：标题、统计量、参考文献全部规范的稿子仍因“队列设计写 causes”触发 L1，证明判断不靠格式。

### 第 3 轮自查（短中文 / 引述 / 参考文献）

- `audit_core` 中文短段门槛放宽为“汉字 ≥4 且含数字”，`疼痛下降57%` 这类短结果句不再被分块层丢掉；两包共用文件保持逐字节一致。
- `_same_metric` 增加“非泛用双字词”回退：短句共享“疼痛”即可视为同一指标；同时把“评分/得分/指数/量表/症状/研究/显示”等泛词排除，避免焦虑与抑郁被当成同一结局。
- L4b/L10 现在覆盖短中文摘要与结果；L10 跳过 `et al. / prior study / in contrast / unlike` 等引述或对照句，避免把他人结果当成作者自己的方向。
- L1/L5 的引述守卫改为“含 `et al.`/编号/年份且不含 we/our”一律跳过，修复“Smith et al. found X causes Y”被当成作者越级的问题。
- L6/L7 扫描图表题注与正文引用时跳过参考文献段；L9 的 p 值与效应量/CI 守卫也排除 refs。
- 规则清单补 L4b，脚本头注释由 L1–L8 改为 L1–L10；SKILL 的 success 条件改为“六个核心检查面全 checked”。
- 自测 28 项；示例仍 10 条（critical 1 / major 6 / minor 3）。

### 第 4 轮评分建议落地（fixture 与双缺陷）

- 新增 `examples/example_docx_case.docx`：仓库内 DOCX fixture，selftest 断言 5 段、四节与 L4b「数值不一致」命中。
- 新增 `examples/example_case_missing_methods.json`：没有 Methods 章节、引用不存在的 Table 2；selftest 断言仍命中强断言与 Table 2。
- `GITHUB_URL.txt` 去掉第二行裸 `SKILL.md`，只留一行可访问 URL。
- 自测由 23 项增至 28 项；主示例仍 10 条。

### 第 5 轮自查（引用、绝对措辞与文档一致性）

- L2 统计引用编号时跳过参考文献段，避免参考文献自身的 `[n]` 把真正的悬空引用“补”成有效编号；正文越界仍会报。
- L1 的绝对措辞补上 `cures/cured`、`eliminate/eliminates/eliminated/eliminating` 与中文“治愈”，与 README 的档位表对齐；带 may/might 的 hedge 句仍不报。
- `references/checklist.md` 的 L3 阈值改为与代码一致的 34%，L7 改为“最小号到最大号之间缺中间号”。
- 版本升到 1.4.6。

