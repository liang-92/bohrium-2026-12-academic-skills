# paper-notes-anchored

把论文读成**可核验**的结构化笔记：每个结论有原文引句，每个数字有单位与方向，作者局限与复核者局限分开，摘要与正文冲突两边都留。

这是一个离线、确定性的 Skill 包，不调用大模型、不联网。模型负责读与写；脚本负责索引、定位、数字对账、章节覆盖、答案缺口和包体自检。

## 为什么需要它

常见的论文笔记有三个问题：

1. **对不上**：笔记按“背景/方法/结果/结论”泛泛而谈，和论文实际章节对不上，找不到出处。
2. **留不住**：只写“显著改善”，丢了点估计、单位、方向、样本与条件，过两周自己也不敢用。
3. **找不回**：写了页码却是估的，引句是改写的，图表没读也照样写“如图可见”。

本 Skill 把这三件事变成可执行的约束：`paragraph + page + section + quote` 四元锚点、`value + unit + direction` 三件套、`author_stated / reviewer_identified` 双来源局限、`unresolved` 冲突双边记录、`unable_to_read` 图表降级。校验不过，`pack` 拒绝出结果。

## 快速开始

```bash
python scripts/notes.py prepare          # index + scan + template 一次完成
python scripts/notes.py read --outline   # 看章节，再按需 read --section
# 填写 /app/work/notes-draft.json
python scripts/notes.py check --draft /app/work/notes-draft.json
python scripts/notes.py pack --draft /app/work/notes-draft.json --out /app/output/result.json
python scripts/selfcheck.py --result /app/output/result.json
```

Linux 用 `python3`；Windows 用 `python`。所有命令都可加 `--help`。Linux 平台路径为 `/app/work`、`/app/output`；Windows 本地自动回退到当前目录的 `work/`、`output/`。容器内 `/input/case.json` 已就位时可省略参数；本地跑示例请显式指定：`python scripts/notes.py prepare --input-dir examples/example-case --case examples/example-case/case.json`。

## 产物

- `/app/output/result.json`：唯一最终结果，含 `status/case_id/summary/notes/evidence/coverage/uncertainty/change_log`。
- `/app/output/result.md`：人读预览（`pack` 自动生成），含问题回答、章节对齐、结果/局限/冲突/不确定性与覆盖统计。
- `/app/output/result.csv`：结果/局限/复用/章节/答案的扁平表，便于 Excel 或二次分析。
- `/app/work/paragraph-index.json`：段落索引，可复用于多轮阅读（Windows 本地为 `work/`）。
- `/app/work/candidates.json`：数字、局限、冲突、图表候选（Windows 本地为 `work/`）。

`result.json` 里的 `evidence[]` 是去重后的证据表：每条含 `id/claim/field(s)/location/quote/match/numbers`。`coverage` 给出章节、结果、局限、答案、证据的覆盖统计。

## 四态

| status | 含义 | 典型触发 |
|---|---|---|
| `success` | 章节、结果、证据、问题全部通过 | 全部校验通过 |
| `partial` | 有内容但存在明确缺口 | 章节 <80%、结果 <3、问题未答完、`case` 缺 `questions`、关键图表不可读、仍有阻断错误 |
| `cannot_determine` | 材料不足以下结论 | 没有可读段落、扫描件无文本层、核心字段无法确定 |
| `refused` | 明确拒绝 | 任务越界、材料不可用且用户要求停止 |

状态不是“态度”，是覆盖度与证据强度的函数；`pack` 会自动判定，也可用 `--status` 显式指定并写理由。

## 支持的材料

- PDF：PyMuPDF → pdfplumber → `pdftotext` 三级回退；有文本层才有页码。
- Markdown：按标题层级分节，保留表格行。
- 纯文本：按空行分段，标题启发式识别，无页码。
- JSON 段落集合：优先保留材料自带 `id`。
- JATS/XML：`sec/title/p`；DOCX：`word/document.xml`；HTML：标题与段落。

多材料会合并为一个索引，`source_id` 区分来源；`sid` 连续编号。

## 校验能拦什么

- 引句被改写、拼接、翻译，或指向了别的段落。
- 页码编造，或与段落实际页码不一致。
- 结论里的数字在引句里找不到。
- 数值结果缺单位、缺方向，或只写“显著”。
- `value` 被四舍五入/手填成引句里没有的数（如 `-28.0` 对 `-28.4`）。
- `direction` 与 95% CI 全正/全负或原文动词矛盾（如负 CI 写 `no_change`）。
- `case.json` 没有 `questions` 却想报 `success`；会降级 `partial` 并写 uncertainty。
- 把作者没说的局限写成 `author_stated`，或复核者局限没有依据。
- 漏掉实质章节，或问题没有答案。
- 声称“未报告”，但全文其实有命中（`absence_check` 对账）。
- 示例结果没有 `EXAMPLE=true`，正式结果带了 `EXAMPLE`。

## 示例

`examples/example-case/` 是一篇合成的 12 周站立桌 RCT，故意埋了：

- 摘要 31.0 min/day 与正文/Table 2 −28.4 min/day 的冲突；
- 只有题注、没有图像内容的 Fig. 1；
- 正文引用但材料没有表体的 Table 1；
- 5 条作者自述局限 + 2 条复核者识别局限；
- 一个表格行作为一等段落（R4 直接引 Table 2 行）。

`examples/example_result.json` 是完整结果：`status=success`、43 个锚点逐字通过、5 条结果、7 条局限、1 条冲突、5 个问题全部处理（4 答 + 1 未报告）。可直接当填写范本。

`examples/pdf-case/` 是页码样例（B）：2 页合成文字层 PDF，摘要结果在 `P0009/page=1`，正文 Primary outcome 在 `P0026/page=2`，`scan` 应得到 1 条 `conflicts` 候选（31.0 vs −28.4；`abstract_conflicts` 是兼容别名）。A 是 Markdown 样例（`page=not_reported`），B 是 PDF 样例（真实页对象）；两者都保留双边冲突。`examples/pdf-case/anchors.json` 记录锚点，`examples/pdf-case/README.md` 给出复跑命令。

```bash
python scripts/selfcheck.py --result examples/example_result.json
python scripts/selfcheck.py --selftest
```

## 设计原则

- **确定性优先**：能脚本判的绝不靠模型自觉；能逐字核的绝不靠“看起来像”。
- **证据最小单元是段落**：段落有稳定 `pid`，表格行也是段落；页码只是附加坐标，没有就不写。
- **作者与读者分开**：作者自述是材料事实，复核者识别是分析判断，两者的证据责任不同。
- **冲突是信息，不是错误**：摘要与正文不一致时保留双方，比强行选一个更接近真实阅读。
- **降级要写出来**：读不出图、缺 Table 1、没有样本量计算，都要在 `uncertainty` 留下下一步，而不是静默省略。

## 目录

```
SKILL.md
README.md
NOTES.md
GITHUB_URL.txt
scripts/       common / ingest / scan / audit / pack / render / notes / selfcheck
examples/      example-case / pdf-case / draft / result / md / csv
references/    schema / evidence-rules / workflow / evaluation
environment/   resources.yaml（容器运行声明；无凭据）
```

## 边界与许可

不做统计重分析、meta 分析、risk-of-bias 评级；不替代 OCR；不联网补材料。示例论文为合成文本，仅用于接口演示，不是真实文献。

内部使用可自由修改；对外发布时保留本说明与 `NOTES.md` 的设计记录。

