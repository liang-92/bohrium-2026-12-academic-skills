# 示例：EXAMPLE-C11（全部内容为合成示例，不是真实研究）

本目录演示一条完整链路：材料索引 → 论证骨架 → 成稿 → 事实核验 → 装配 → 自检。所有文献条目、批号、数值均为演示用合成数据，`example_result.json` 顶部 `EXAMPLE: true`，不得当作真实研究结果引用。

## 文件

| 文件 | 说明 |
|---|---|
| `case.json` | 案例输入，声明 `output_contract.fields` |
| `task.md` | 写作任务：章节、字数、引用制、伦理要求 |
| `materials/protocol.md` | 研究方案：设计、样本、干预、统计、伦理 |
| `materials/results.csv` | 结果表：IL-6 / TNF-α 基线与 12 周、p 值 |
| `materials/references.md` | 合成文献条目，仅演示顺序编码制 |
| `manuscript.json` | 成稿：标题、摘要、5 节正文、表 1、2 条文献、4 条局限 |
| `argument.json` | 6 条 claim + 12 条 evidence（由 `md2json.py --argument auto` 逐值回查材料生成） |
| `example_result.json` | 装配后的完整结果（status=success，28 项 checks 全 true） |
| `example_materials.json` | 材料索引快照（5 文件 / 33 数值 / 7 单位） |
| `example_fact_check.json` | 事实核验快照（0 issue） |
| `example_outline.json` | 论证骨架快照（6 节点 + 1 gap） |
| `example_writing_plan.md` | 自动生成的写作计划（章节节点 + 可用素材 + 缺口） |
| `example_review.md` | 交稿复核：章节字数、论证覆盖、引用矩阵、数值出处表 |
| `example_references.md` | 参考文献按 task.md 判定为 GB/T 7714 重排后的成品（缺失卷期页留空，不编造） |
| `example_manuscript.md` | 供人阅读/继续编辑的成稿全文，也是 Markdown 快车道的输入样例 |

## 复现

两条路线等价，产物逐字一致（`example_result.json` 即由路线 B 生成）：

```bash
SKILL=/skills/weekly-skill
mkdir -p /tmp/c11/in /tmp/c11/work /tmp/c11/out
cp examples/case.json examples/task.md /tmp/c11/in/
cp -r examples/materials /tmp/c11/in/

# A) 直接给结构化稿件
cp examples/manuscript.json examples/argument.json /tmp/c11/work/
python3 "$SKILL/scripts/run.py" --input /tmp/c11/in --work /tmp/c11/work --out /tmp/c11/out

# B) 只给 Markdown，脚本自己转结构 + 建 claim/evidence
cp examples/example_manuscript.md /tmp/c11/work/manuscript.md
python3 "$SKILL/scripts/run.py" --input /tmp/c11/in --work /tmp/c11/work --out /tmp/c11/out
```

或分步：

```bash
python3 scripts/material_index.py --input /tmp/c11/in --work /tmp/c11/work --out /tmp/c11/out
python3 scripts/outline.py --input /tmp/c11/in --work /tmp/c11/work
python3 scripts/draft_check.py --work /tmp/c11/work --out /tmp/c11/work/fact_check.json
python3 scripts/assemble.py --case /tmp/c11/in/case.json --work /tmp/c11/work --out /tmp/c11/out --example
python3 scripts/selfcheck.py --result /tmp/c11/out/result.json --case /tmp/c11/in/case.json --materials /tmp/c11/work/materials.json
```

期望：`DRAFT_CHECK PASS issues=0`、`ASSEMBLE success`、`SUMMARY pass=28 fail=0`，exit 0。

## 英文对照示例

`examples_en/` 是同一条链路的英文样本：英文标题、APA 引用、893 词、8 条文献、13 条 claim、5 节。
`examples_long/` 是 3024 词中文长稿，用于验证 `word_limit` 与 `sections_balanced`
不误报；中文与长稿以 `status=success`、`SUMMARY pass=28 fail=0` 收尾，英文为
`SUMMARY pass=31 fail=0`（额外核验被动语态、冠词、术语一致）。
`python3 scripts/run.py --input examples_en --work <work> --out <out> --example`
得到 `status=success`、`SUMMARY pass=31 fail=0`、`references_style=apa`；
APA 姓名往返（`Zhang, L., & Wang, H.` 不被逗号拆散）由 `refstyle.py --selftest` 的
`apa-names` 用例守住。详见 `examples_en/README.md`。

没有成稿时（如只跑了材料索引）自检输出 `pass=6 fail=1 skip=19`：内容类断言转 `SKIP`，
只留一条 `manuscript_present` 提示补稿，不再刷一屏 FAIL。

## 覆盖的分支

- 正例：结构完整、引用双向一致、数值全部有材料出处、表 1 正文引用、局限具体。
- 反例：`draft_check.py --selftest` 覆盖 section_missing、citation_without_reference、figure_ref_dangling、number_unsourced、planned_as_done 五个方向；另含英文标题
  `Introduction` 不被当作罗马数字 `I` 的回归用例。
- 四态：`assemble.py` 缺 `manuscript.json` 时输出 `cannot_determine`；`draft_check` 有 critical 时输出 `partial`；`status_reason` 说明原因。

## 边界

示例只演示机制，不证明任何真实药物有效或无效。真实任务中：

- 文献条目必须逐字来自 `/input/materials`，不得用本示例的合成条目。
- 数值必须能在材料中逐字回查；派生值要写 `derived: true` 并列出 `inputs`。
- 材料不足时输出 `partial` 或 `cannot_determine`，不补写“看起来合理”的数据。

