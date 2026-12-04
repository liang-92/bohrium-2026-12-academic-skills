# multi-doc-comparison

玻尔 12 月赛选题 10（`challenge-95061011`）的提交 Skill：把多篇论文做成可复核的比较与整合，而不是逐篇摘要拼接。

## 安装与调用

把本目录放到平台 Skill 目录（如 `/skills/<skill-name>`），保证 `SKILL.md`、`scripts/`、`references/`、`examples/` 同层。

最小调用链（一条命令）：

```bash
python3 scripts/run_all.py --workorder /input/comparison-workorder.json \
  --input-dir /input --work /app/work --out /app/output
```

- 有 `/app/work/fill.json` → full 模式：ingest → 建字段骨架 → compare → selfcheck。
- 没有 → baseline 模式：逐格取关键词最高分句，命中写 `reported`（quote 必为原文逐字），未命中写 `unclear`（注明「不判定为未报告」）；`agreements`/`conflicts`/`synthesis` 留空并进 `limits`，`status=partial`、`provisional=true`。
- 结果一律写 `/app/output/result.json` 与 `/app/output/comparison_report.md`。

分步调用链：

```bash
python3 scripts/ingest.py --workorder /input/comparison-workorder.json --input-dir /input --work /app/work
python3 scripts/extract_fields.py --index /app/work/corpus_index.json --out /app/work/field_skeleton.json
# 读 case_brief.md / field_brief.md，写 /app/work/fill.json（模板见 references/schemas.md）
python3 scripts/compare.py --index /app/work/corpus_index.json --skeleton /app/work/field_skeleton.json \
  --fill /app/work/fill.json --out /app/output/result.json
python3 scripts/selfcheck.py --result /app/output/result.json --out /app/output/selfcheck.json
```

## 输入 / 输出

输入：

- `/input/comparison-workorder.json`：任务、documents、dimensions、comparability_keys、output_contract；
- `/input` 语料：PDF/TXT/MD/JSON/CSV/HTML/DOCX；
- `/input/task.md`（可选）。

输出：

- `/app/output/result.json`：documents、dimensions、matrix、agreements、conflicts、synthesis、coverage、uncertainties、checks、limits、sources；
- `/app/output/comparison_report.md`：人读报告；
- `/app/work/corpus_index.json`、`docs/<doc_id>/blocks.json`、`field_skeleton.json`：证据与过程。

## 五个机制

1. **先判可比性再比较**：逐维检查 task/metric/unit/material/pollutant/budget；不同口径标 `incomparable` 或 `partially_comparable`，不合并。
2. **全网格证据矩阵**：documents × dimensions 每格必须有值/位置/引句；reported 格四件套（value、doc_id+paragraph_id、quote、page），not_reported 格留 note，绝不漏「某篇未报告」。
3. **逐格回验**：`compare.py` 在 `blocks.json` 里验证 quote 是否真在标注段落，exact/near/missing 全部记录；不信任模型自报。
4. **冲突五分类**：method_diff / sample_diff / definition_diff / measurement_diff / true_contradiction；先归因前四类，再判真实矛盾；每条要 ≥2 立场、证据、resolution、can_merge。
5. **分层整合**：certainty（≥2 篇、同口径、refs 必须在矩阵内）/ conditional（写条件）/ unresolved（写 why + what_needed）；不允许「综上所述」跳过不可比。

## 目录

```
.
├── SKILL.md
├── README.md
├── NOTES.md
├── GITHUB_URL.txt
├── references/
│   ├── schemas.md
│   ├── comparison-protocol.md
│   ├── conflict-taxonomy.md
│   ├── quality-rubric.md
│   └── edge-cases.md
├── scripts/
│   ├── core.py
│   ├── ingest.py
│   ├── extract_fields.py
│   ├── compare.py
│   ├── selfcheck.py
│   └── test_comparability.py
└── examples/
    ├── example_workorder.json
    ├── example_fill.json
    ├── example_negative_fill.json
    ├── example_negative_result.json
    ├── example_result.json
    ├── example_baseline_expected.json
    ├── example_report.md
    ├── README.md
    └── corpus/
        ├── D1.txt
        ├── D2.txt
        ├── D3.txt
        ├── D4.txt
        ├── D5.txt
        ├── D6.txt
        ├── D7.txt
        └── D8.txt
```

## 示例

合成八篇文档：D1/D2 同材料同协议但 pH 结论相反（true contradiction），D1/D2 qmax 120 vs 95（measurement_diff），D3 光催化降解（task/metric 不可比），D4-D8 只报告部分维度，故意留出缺维度。

```bash
python3 scripts/selfcheck.py --result examples/example_result.json --example
```

期望：`{"passed":665,"failed":0,"warned":0}`，exit 0。

可比性回归（合成数据，不依赖 corpus）：`python3 scripts/test_comparability.py`。它断言样本量 6 对 60、维度却声明 `comparable` 时必须给出 `partially_comparable` 并写 `sample_size` 失败项；6 对 8（差 <2 倍）不报。

脚本层 A/B 对照（可复跑，不冒充模型能力分）：无 fill 基线为 `partial`、关系层 0 条、自检 601/0/4；给 fill 后为 `success`、2 条共识 + 3 条冲突、41 格 exact、自检 665/0/0。差异来自矩阵/关系层逻辑与人工判断，不能据此推断平台分数；冲突发现数按 `conflicts[]` 计，漏报可用 `matrix` 中 reported 格逐项复核。

示例覆盖：

- 八篇文档、8 维、64 格；
- 1 个不可比维度（`evaluation_metric`：qmax mg/g vs degradation %）；
- 1 个真实矛盾（pH 方向）；
- 23 个 not_reported 格（D3-D8 的缺维度，均带 note）；
- 41 个 reported 格全部 exact。

## 边界

- 不适用于单篇摘要、单篇问答、纯翻译。
- 不编造页码、段落、引句、DOI、年份。
- 不同材料/染料/指标/币种不在确定性结论中合并。
- 离线可跑；除 Python 标准库外无强制依赖；PDF 解析可选 pypdf/pdfplumber/PyMuPDF/pdftotext。

## 限制

- PDF 解析依赖可选库或 `pdftotext`；扫描件需要 OCR，未 OCR 时标 `needs_ocr` 并降 `partial`。
- `extract_fields.py` 的候选是关键词定位，不是语义抽取；模型必须回原文确认，不能直接抄候选。
- 可比性审计是规则型（task/metric/unit/material/pollutant 上下文差异），不能替代领域判断；语义归因仍需模型写 `resolution`。
- `true_contradiction` 的判定不能完全自动化；脚本只检查 context 是否一致，语义判断由模型负责。
- 未验证正式案例的 workorder 字段名；若完全自定义，需手工映射。

## 复用

`core.py` 可复用（读写、归一化、引句回验、JSON 路径、文本块）。`ingest.py` 的 PDF 回退链可复用到其他阅读类 Skill；`compare.py` 的矩阵/证据审计可复用到其他比较类任务。

