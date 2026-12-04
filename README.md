# 学术效率 Skills · 玻尔 Playground 2026 年 12 月赛

本仓库是**玻尔（Bohrium）Playground 2026 年 12 月赛**的提交物本体。共收录 14 个学术效率类 Skill，每个 Skill 对应赛题中的一道挑战，按 `skills/<题号>-<主题>/` 存放。仓库内容与提交目录逐字节一致，不含平台正式案例的答案或评分文件。

每条作品都是一个可运行的 Skill：`SKILL.md` 描述适用/不适用边界与执行步骤，`scripts/` 是确定性的处理脚本（索引、抽取、校验、组包），`references/` 是规则与输出契约，`examples/` 是带示例输入的样例。设计取向一致——**每条结论都要能回到原文**（段落 ID、bbox、逐字引句），算不出来的写进缺口报告，而不是用看起来合理的文字填满。

## 作品索引

| 题号 | challenge-id | 仓库目录 | Skill 名称 | 适用场景 | 额外依赖 |
|---|---|---|---|---|---|
| 01 | product-arena-10-760d1a0b | [`skills/01-lit-knowledge-graph`](skills/01-lit-knowledge-graph) | `lit-knowledge-graph` | 从论文材料抽取实体与带类型关系，构建节点/边均绑定 `paragraph_id` 与原文引句、可查询、可复核合并决策的文献知识图谱 | 仅标准库 |
| 02 | challenge-9e7302fd | [`skills/02-methods-statistics-audit`](skills/02-methods-statistics-audit) | `methods-statistics-audit` | 研究方法与统计审查：设计、变量、检验方法、样本量、结果报告，逐条给出原文锚点与可执行改法 | PyMuPDF（可选，PDF 输入时） |
| 03 | challenge-16d4414d | [`skills/03-argument-logic-audit`](skills/03-argument-logic-audit) | `argument-logic-audit` | 论文逻辑与论证审查：主张-证据对应、推理缺口、越界结论、引用支撑、章节间一致性 | PyMuPDF（可选） |
| 04 | challenge-44dab433 | [`skills/04-defensive-language-trim`](skills/04-defensive-language-trim) | `defensive-redundancy-trimmer` | 清理冗余防御性表达（空泛免责、hedge 堆叠、双重否定、模板化局限），同时守住必要科学限定与统计不确定性 | PyMuPDF（可选） |
| 05 | challenge-2e2c5820 | [`skills/05-protocol-feasibility`](skills/05-protocol-feasibility) | `experiment-feasibility-review` | 2–3 个版本化候选实验方案逐条对照资源、价格、预约、样本与伦理契约，输出约束矩阵、可复现可行性分与可行/有条件/不可行结论 | 仅标准库 |
| 06 | product-arena-01-5a9928c1 | [`skills/06-lit-translation`](skills/06-lit-translation) | `lit-translate` | 学术文献翻译与双语对照：段落可回链、术语锁定、逐段翻译，核对数字/单位/公式编号/引用标记/否定/模态六类守恒 | PyMuPDF（可选，PDF 输入时） |
| 07 | product-arena-08-3027d350 | [`skills/07-document-parsing`](skills/07-document-parsing) | `pdf-structure-parser` | PDF 解析为可复核结构：逐页 bbox 与 block_id、双栏阅读顺序重建、章节树、表格（合并单元格/跨页续表）、编号公式与参考文献 | PyMuPDF；OCR 可选 `rapidocr_onnxruntime` 或系统 tesseract |
| 08 | challenge-cf1995b5 | [`skills/08-protocol-generation`](skills/08-protocol-generation) | `experiment-plan-design` | 从研究目标与资源合同生成/优化可执行实验方案：假设、变量、对照矩阵、步骤参数、判读标准、风险处置，内置功效驱动样本量 | 仅标准库 |
| 09 | challenge-0467f5db | [`skills/09-retrieval-coverage`](skills/09-retrieval-coverage) | `retrieval-coverage-audit` | 文献检索覆盖率审计：参考集作分母、逐条判定命中、Wilson 区间估计查全率、遗漏五类归因、引用图审计与补检边际收益规划 | 仅标准库 |
| 10 | challenge-95061011 | [`skills/10-multi-doc-synthesis`](skills/10-multi-doc-synthesis) | `multi-doc-comparison` | 多篇论文比较与整合：统一维度表、doc×维度证据矩阵（每格带 `paragraph_id` 与引句）、先判可比性再比较、冲突分类归因 | PyMuPDF（可选） |
| 11 | challenge-308a6fdc | [`skills/11-academic-writing`](skills/11-academic-writing) | `grounded-manuscript-writer` | 把材料写成可回查的学术论文：摘要/引言/方法/结果/讨论/结论/参考文献齐全，每个数值、文献、图表引用都落到材料原文 | PyMuPDF（可选） |
| 12 | challenge-4ca18f1d | [`skills/12-bilingual-termbase`](skills/12-bilingual-termbase) | `bilingual-termbase` | 专业领域中英术语库建设与维护：候选术语抽取、中英概念对应核对、稳定 ID、定义与使用边界、错译辨析、旧表审核与变更维护 | 仅标准库 |
| 13 | product-arena-03-429cc14d | [`skills/13-reference-citation-audit`](skills/13-reference-citation-audit) | `reference-citation-audit` | 正文引用与参考文献表对账与修复：悬空引用、未被引用条目、编号缺口、重复著录、字段缺失；支持顺序编码制/著者-出版年/GB/T 7714/APA 7/BibTeX/RIS | PyMuPDF（可选） |
| 14 | product-arena-06-6d8cf72b | [`skills/14-paper-notes-anchored`](skills/14-paper-notes-anchored) | `paper-notes-anchored` | 论文读成可核验的结构化笔记：章节对齐、问题-设计-样本-方法条件-数字结果-结论强度、逐字引句与段落/页码锚点、摘要正文冲突对账 | PyMuPDF（可选） |

## 运行方式

各 Skill 的入口脚本与完整参数见其 `SKILL.md` 的「运行」小节。典型调用：

```bash
# 07 PDF 结构化解析
python scripts/run.py --probe                                  # 先探针：打印可用后端与 OCR 引擎
python scripts/run.py --input /input --out /app/output

# 09 检索覆盖率审计
python3 scripts/run.py --input /input --out /app/output
python3 scripts/selfcheck.py --result /app/output/result.json --dir /app/output

# 05 实验方案可行性 / 08 实验方案生成 / 10 多文档比较（三选一，均为同一形态）
python3 scripts/run_all.py --case /input/case.json --task /input/task.md --work /app/work --out /app/output
```

每个 Skill 都自带 `scripts/selfcheck.py`，用 `examples/` 下的示例结果可以离线自检：

```bash
python scripts/selfcheck.py --result examples/example_result.json
```

## 目录约定

```text
skills/<题号>-<主题>/
├── SKILL.md        # 适用/不适用边界、执行步骤、输出契约（入口文档）
├── README.md       # 该题的实现说明
├── NOTES.md        # 设计取舍与已知限制
├── GITHUB_URL.txt  # 本作品在本仓库中的位置（第一行链接，第二行相对路径）
├── scripts/        # 确定性脚本：索引、抽取、校验、组包
├── references/     # 规则集、schema、查询模板
└── examples/       # 示例输入与示例产出
```

## 依赖

- Python 3.10+（多数 Skill 在 3.12 / 3.13 下验证；08 兼容 3.8+）。
- 默认只用标准库。涉及 PDF 输入的 Skill 按可用性自动回退：PyMuPDF → pdfplumber → poppler `pdftotext -bbox-layout`；OCR 后端按 tesseract 二进制 → `rapidocr_onnxruntime` 顺序探测，两者都没有时只记录缺口，不猜字。
- `pip install pymupdf` 可覆盖绝大多数 PDF 场景；需要 OCR 时再加 `pip install rapidocr_onnxruntime`。
- 不依赖外部服务、不联网、不调用大模型；模型负责读写判断，脚本负责索引、定位、对账与拦截。

## 许可

MIT，见 [LICENSE](LICENSE)。
