# 自测记录与已知风险

## 本轮加固（解析与判定）

1. 解析层：编号标题支持 `1.` / `2.1.`；带句点的编号行（如 `1. Smith J. A study. 2020.`）不再被当成标题，参考文献因此能正常入块。中文按 `。！？` 切句，manuscript 字段下的短摘要也会接收。PDF 走 PyMuPDF 块坐标：检测左右栏 gutter 后按“通栏块 → 左栏 → 右栏”分带排序，双栏不再逐行交错。
2. 引句回查放宽到“空白无关 + 行尾连字符 + 省略号”：模型截断引句时按片段顺序匹配，不再整条丢弃。
3. 规则：新增 S14（p 值越界），S2 增判 CI 上下界颠倒/零宽；S1 识别 `t-tests`/`ANOVAs` 等复数与中文检验名；S4 只把真正的功效分析当作样本量依据（不再被 “effect size” 一词误跳过）；S3 支持方法段与组数分句出现；S8 跳过 `et al.` 转述引用；S13 在无 Results 标题时回退全文；中文 n（`120名`）、全角百分比、因果动词均已覆盖。
4. `compose.py`：零问题稿件不再被判 `partial`；契约字段里的 `findings` 映射为列表而非整个 `main_result`；pid 以引句实际所在块为准；无 agent 时用前三条问题的 fix 兜底 `next_actions`。
5. `selfcheck.py`：零 findings 只告警；新增 `severity_counts` 与实际条数、`state_summary` 引用 ID 的一致性检查；严重度单一改为告警，避免把“全是 minor”误判为失败。


## 本轮修复（按评审建议）

1. 新增规则 S13（多结局/亚组未校正）：结果段 ≥3 处结局或亚组各报一个 p 值、全篇无 Bonferroni/Holm/Tukey/FDR 等校正词、也未标探索性时，报 minor。与 S3（多组两两比较）互补：S3 抓设计层，S13 抓“同一篇里比较数堆起来但没管族错误率”。示例稿只有 3 个 p 值且分布在不同段落，未触发；单测用 4 处 p 值的结果段可稳定命中。

## 精度实测（v1.3.7）

两组互补材料，都跑同一套规则：

| 材料 | 内容 | 结果 |
|---|---|---|
| 干净稿 `.tmp/clean02` | 双盲 RCT，有功效分析（62/组）、入组 64/组共 128、ANOVA + Holm、效应量带 95% CI、精确 p、多重插补 + 完整案例敏感性分析、局限性明写不可推断因果 | **0 条误报** |
| 缺陷稿 `examples/example_case.json` | 10 处植入缺陷（CI 与 p 矛盾、三组两两 t、n 三处互斥、48.3% 分母错、横断面因果结论、无效应量、缺失值未报、切点无依据、只报阈值 p、样本量无依据） | **11 条**，植入项全部命中；critical 1 / major 7 / minor 2 / info 1 |

clean02 第一版曾报 1 条（把 128 = 2 × 64 判成"n 不一致"），改为样本量角色化判定后归零——这条是真实误报，已进 `references/severity.md` 的守卫清单。

## 本地自测（Windows, Python 3.13）

1. 真实 PDF 分块：`BUCT R01-C01 paper.pdf` → 17 blocks / 9 sections，双页跨页不串段。
2. 缺陷样例：`examples/example_case.json` → 4 blocks，规则命中 7 条：
   - CI 跨 0 与 p<0.05 矛盾（R01）
   - 三组两两 t 检验未校正（R02）
   - n 在摘要/结果不一致（R03，含 3 处 related）
   - 48.3% (n=50) 与分母 120 不符（R04）
   - 横断面因果措辞（R05）
   - 缺失值处理未报告（R06）
   - 样本量无依据（R07）
3. 合并 + 自检：11 findings（规则 7 + 模型 4，跨面合并后），`selfcheck.py` exit 0。
4. docx 输入：`python-docx` 不可用时用 stdlib（zipfile + xml）读 `word/document.xml`，已用 `.tmp/docxcase` 验证块数与段落数一致。
5. 评分类文件过滤：`rubric.md`、`task.md`、`expected*.json` 一律跳过，避免把评分标准当稿件审（BUCT 测试集上曾因此把块数从 17 抬到 26）。
6. 契约健壮性（`test_contract.py`）：把 required_fields 换成 `case_id/status/review_report/sources/notes/main_result` 后跑全流程，6 个字段全部非空，`field_status` 记录 9 条映射。**这一测当场抓到一个真实缺陷**：原实现严格只输出 required_fields，导致 `evidence`/`uncertainty`/`change_log` 被丢掉，自检直接判 `缺少顶层字段`；已改为"契约字段优先、审计三件套恒保留"。
7. 若本地保存的是旧版 `examples/example_result.json`，重跑 `compose.py` 即可刷新（现含 `state_summary`、`field_status`）。

## 待验项（上平台前）

- 正式案例的 `output_contract` 字段名未见过，`compose.py` 已按 `required_fields` 动态映射；若出现未知字段名会映射为 `main_result` 并在 `field_status` 记录。
- 大赛案例若为多篇稿件或带补充材料，`discover_documents` 会把所有长文本合并索引；`sources` 会列出全部来源，需在 `review_scope` 写清审了哪几篇。
- 扫描版 PDF 依赖 `pdf-text-tool`；无该工具时 status 会降为 `partial/unable`，不会假装审完。

## 已知风险

1. 中文稿的统计表达（如"差异有统计学意义（P<0.05）"）覆盖度低于英文，规则可能漏报；已在 SKILL.md 要求模型补查。
2. 表格被解析为纯文本时，行列关系丢失，百分比规则可能误判分母；`compose.py` 会把相关条目保留但 `confidence` 降为 0.75。
3. 摘要与正文冲突时规则只报"不一致"，不判断哪个对；需要作者确认，已写入 `uncertainty` 模板。

## 已修缺陷（本轮实测发现）

1. 均值/SD 识别漏检：只认 `30.5 ± 2.3`，漏 `mean of 30.5 (SD 2.3, n=40)`、`30.5 (SD 2.3)`、`M = 30.5, SD = 2.3`，会让 S9（效应量/CI 缺失）在已报离散度的段落上误报。已扩成四条替代分支并兼容尾部 `, n=40`；单段测试由 0 命中变为 1 命中，示例 `mean_sd` 统计同步为 1。
2. `--case` 直接给 `.pdf/.txt/.md/.docx` 时 `json.loads` 抛 `JSONDecodeError` 整条命令崩掉。已加单文档直投分支（内部包成最小 `case.json` 再走同一管线），PDF 与 txt 两种入口实测均能出 `blocks`。
3. 只拿 `examples/example_result.json` 单跑 `selfcheck.py` 时，因默认 `--index /app/work/index.json` 不存在直接 `FileNotFoundError`，评审按文档试跑会以为是坏包。已改为索引缺失时降级为结构自检（`warnings` 里写明"索引不可用…跳过引句回查"，`ok` 仍可为 true）；带索引时引句回查照旧生效——伪造引句实测仍判 `F001 引句无法在原文回查`、exit 1。

### 本轮再修（S2/S6/S7 + 引句）

- S2 区分无效值：比值型指标（OR/RR/HR/率比）的 95% CI 跨 1 才与 p<0.05 矛盾，均值差仍按跨 0 判断，避免把 0.70–1.05 的 OR 漏掉或把均值差误判。
- S7 的全文分母改为出现次数最多的 n（众数），不再取最大值；被引队列或子样本的大 n 不会再把百分比算错。
- S6 跳过同一句里两个 n 且含 group/arm/组/臂 的分配句，不等样本量的组间分配不再误报。
- compose/selfcheck 对中文引句放宽到 4 字（英文仍 8 字），短中文引句不再被整条丢弃。

### 第 2 轮评分建议落地

- 新增 `scripts/run_all.py`：`--case/--work/--out`（可选 `--agent`）一条命令串起索引→规则→主张兜底→合并，失败即非零退出；无模型 findings 时产出 `partial` 规则版，便于冒烟。
- 新增 docx 实测用例：`selftest.py` 用 stdlib zip 生成最小 `.docx` 的临时验证已升级为仓库内 `examples/example_docx_case.docx` fixture，经 `discover_documents` 读回并跑完整规则。
- `references/severity.md` 增加 S1–S14「缺陷类型 × 规则 × 严重度 × 不覆盖情形」覆盖表。
- 新增 `examples/example_case_declared.json` 与自测：作者已声明样本量不足/便利样本时，S4 不再重复报缺陷；同时修正 S4 把“未做功效分析”误当依据的逻辑（POWER 否定句守卫）。

### 第 3 轮自查（S2 多 CI / 参考文献 / 短中文）

- S2 改为逐条 CI 解析：同一句里多个 `95% CI` 各自与最近的 p 值配对；比值型判定只看该 CI 前面的从句，不再因为句末出现 `odds ratio` 就把前面的均值差 CI 当成比值 CI。修复干净稿把 `0.9–2.7` 判成“跨 1”的误报，同时保留 OR/HR 跨 1 的真阳性。
- 全篇守卫（S1/S3/S4/S8/S9/S13）改用 `body_text()`，参考文献条目标题不再能压掉正文缺陷；S4 的功效分析与 n、S6 的 n 也跳过 refs。
- 中文短段保留门槛从“汉字 ≥6”放宽为“汉字 ≥4 且含数字”，`疼痛下降57%` 这类结果句不再消失；英文短碎片仍过滤。
- S7 在句内只有分子 n、且全文 n 等于该分子时跳过，避免拿分子当分母重算。
- S2 支持 Unicode 负号 `−` 的 CI；S4/S6/S8 的引述/参考文献守卫均有自测锁定。
- 自测 28 项；干净稿 0 条误报，缺陷示例仍 11 条。

### 第 4 轮评分建议落地（fixture 与多文档）

- 新增 `examples/example_docx_case.docx`：仓库内 DOCX fixture，selftest 走 docx→index→findings，断言 5 段、Abstract/Methods/Results/Discussion 四节与 S2 命中。
- 新增 `examples/multidoc/`：`case.json` 的 `materials` 指向两篇 txt，`expected.json` 断言 2 个来源、至少 1 条 S2 且 related_locations 覆盖第二篇。
- `GITHUB_URL.txt` 去掉第二行裸 `SKILL.md`，只留一行可访问 URL。
- `audit_core.discover_documents` 的目录兜底改为“仅在没有任何显式文档时”执行，避免 `examples/` 里的 docx fixture 被其他案例误收。
- 自测由 23 项增至 28 项；干净稿仍 0 条误报。

### 第 5 轮自查（CI 格式与文档一致性）

- `CI_ONE` 在 `95% CI` 后允许逗号/分号，`95% CI, 0.90 to 2.70` 这类期刊写法不再漏配 p 值；原有冒号、括号、空格写法保持不变。
- README 的 DOCX/多文档实测数字与 selftest 的实际 fixture 对齐；版本升到 1.3.8。

