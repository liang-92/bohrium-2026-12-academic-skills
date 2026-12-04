# NOTES — 10 多文档比较与整合

## 状态

- 提交目录：`submissions/challenge-95061011/`
- 构建完成；成功示例 `selfcheck` 665/0/0，exit 0
- 未提交平台；按分工由主控统一提交
- 目标 ≥90；本地没有官方评分，不能承诺分数

## 已验证

1. `ingest.py` 读 8 篇 txt 语料，产出 72 个段落；`corpus_index.json` 记录 doc_id/title/year/venue/format/blocks/chars/sha256。
2. `extract_fields.py` 产出 8 维 × 8 篇候选 108 条（workorder 给 8 维；默认字典已扩到 10 维，补 `pollutant` 与 `dataset`），`field_brief.md` 可按 paragraph_id 定位。
3. `compare.py` 示例产出：
   - 64 格全网格，41 reported、23 not_reported（D3-D8 的缺维度均带 note）；
   - 41 条 reported 证据全部 exact；
   - 8 维可比性审计：`evaluation_metric` 判 `incomparable`（qmax mg/g vs degradation %），其余 partial/comparable；
   - 2 条 agreements（共同污染物、同材料同协议）；
   - 3 条 conflicts：true_contradiction（pH 方向）、measurement_diff（qmax 120 vs 95）、method_diff（吸附 vs 光催化）；
   - synthesis 三层各 2 条，certainty refs 全部命中矩阵格；
   - status=success，failures=0。
4. `selfcheck.py` 示例 665 项、0 失败；能抓缺格、缺 quote、缺 paragraph_id、not_reported 无 note、agreement 支撑 <2 篇、conflict 类型非法/立场不足、synthesis 引用越界、coverage 不足、status 不诚实。
5. 端到端链路：ingest → extract_fields → compare → selfcheck 全跑通，单次总耗时 < 2 s。
6. `run_all.py` 一键入口：full 模式（示例）`{"status":"success","cells":64,"reported":41,"not_reported":23,"exact":41,"failures":0}`、selfcheck 665/0/0；baseline 模式（不给 fill）按关键词抽句，`status=partial`、`provisional=true`，关系层为空并进 `limits`，未命中格写 `unclear` 而不是 `not_reported`；8 篇基线自检 601/0/4，4 条 WARN 是关系层空值（0 FAIL，exit 0），不把「没做判断」伪装成通过。
7. 输入形态实测：`documents` 为 dict、dict-of-path、字符串列表三种写法都可解析；`documents: []` 显式空 → `cannot_determine`（不再退化成扫描目录把 workorder 自己当语料）。
8. 1 份 1 页 PDF 实测：文本抽取成功（165 字符），矩阵格 quote 回验 exact；无文本层时走 `needs_ocr` 分支。

9. 可比性回归 `scripts/test_comparability.py`：合成两格同指标同单位、样本量 6 vs 60 且维度声明 `comparable`，断言审计为 `partially_comparable` 并写 `sample_size` 失败项；6 vs 8 不报，防止把差 10 倍样本量硬合并。
10. 八篇语料覆盖：D4-D8 只给部分维度，其余格写 `not_reported` + note；自检仍 64 格全网格、0 缺格、0 失败，证明扩展文档数不会破坏矩阵完整性。
11. 无 fill 基线回归已固化：`examples/example_baseline_expected.json` 记录 `status=partial`、64 格、2 条 missing_info、selfcheck 601/0/4；4 条 WARN 明确是关系层空值，不是 FAIL。

## 未验证

- 未测扫描件/加密/损坏 PDF 的 OCR 回验（`needs_ocr` 分支只做了代码级检查）。
- 未验证正式 workorder 的自定义键；已覆盖 `documents/dimensions/文档/文献/语料/比较维度` 与英中维度名映射，仍可能遇到新键。
- 未验证跨语种混合文档的段落切分质量（示例为中英混合短文）。
- 未验证平台实际评分口径与三个固定案例的领域细节；本地自检只证明结构/证据/诚实性。

## 三条主要风险

1. **PDF 解析失败**：正式案例给原始 PDF，若环境没有 pypdf/pdfplumber/PyMuPDF 且没有 `pdftotext`，只能标 `needs_ocr` 并降 `partial`；会影响任务完成度与可核验性。
2. **可比性判断偏保守/偏激进**：规则审计只能看 context 差异；如果模型把不同任务标成 `comparable`，脚本会抓；但如果模型漏填 context，审计会退化。需要在 fill 里强制写 context。
3. **真实矛盾判定主观**：脚本只能检查 task/metric/unit 一致；是否「同条件」仍靠模型。若把方法/样本差异误标 `true_contradiction`，会扣质量分。

## 设计取舍

- **模型写判断、脚本验证据**：矩阵值、冲突类型、整合结论由模型写；全网格、quote 回验、refs 越界、coverage、状态由脚本算。
- **全网格而非稀疏表**：每篇 × 每维都留格，未报告写 note，避免「只比较有数据的维度」造成幸存者偏差。
- **可比性先于比较**：`dimensions[].comparability` 与格内 `context` 双记录；脚本按 task/metric/unit/material/pollutant 差异审计。
- **冲突五分类 + 优先级**：先归因方法/样本/定义/测量，再判真实矛盾；`true_contradiction` 强制 context 一致。
- **整合三层**：certainty 必须 ≥2 篇且 refs 在矩阵内，防止「综述口吻」；conditional 写条件；unresolved 写 why/what_needed。
- **示例覆盖五类边界**：不可比维度、真实矛盾、未报告项、8 篇扩展与部分缺维度、样本量差 10 倍负例；不是只跑成功路径。

## 版本

- v1：初版，5 个脚本、5 份 references、3 篇合成语料 + 示例结果。
- v2：语料扩到 8 篇（D4-D8 故意缺维度），矩阵 64 格，成功示例自检 665/0/0；新增样本量差 10 倍的可比性回归。
- 后续若拿到正式案例：优先补 PDF 解析实测与 workorder 字段映射；不改证据严格性。
