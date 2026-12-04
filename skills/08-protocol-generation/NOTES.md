# NOTES — 08 实验方案生成与优化

## 本轮修复（按评审建议）

1. 自检误判：案例没有 delta/sd/alpha/power 时，`run_all` 会如实写 `power_analysis = {available: false, reason: ...}`，但 `selfcheck.py` 仍按 n_per_group 判 power_n，把“诚实声明不可算”判成 FAIL。现改为 available=false 时只校验 reason 非空并记 WARN，不再要求 n。实测同一份产出从 159 通过 / 3 失败变为 161 通过 / 0 失败。

## 状态

- 提交目录：`submissions/challenge-cf1995b5/`
- 构建完成，示例自检 exit 0（成功示例 162/0/0；负向示例按预期 exit 1）
- 尚未提交平台；按分工由主控统一提交
- 目标 ≥90；本地没有官方评分，不能承诺分数

## 已验证

1. `parse_case.py` 能从 `plans` 与 `candidate_plans` 两种键识别候选版本；本次示例 3 个版本、5 个参数域、80 个数值。
2. `design_builder.py` 选出 v3（六要素 7/7），对 v1（缺对照/步骤/参数/判读）与 v2（缺判读统计）给出缺口。
3. `power.py`：
   - 两组 t：Δ=0.25、σ=0.12 → n=6，功效 0.8274；
   - 多组 k=4：Δ=0.35、σ=0.12 → n=6，总 24，功效 0.88；
   - 多组 k=4、Δ=0.25 → n=9，Bonferroni α'=0.0083；
   - 配对：Δ=0.2、σ_diff=0.25 → n=18，功效 0.8224。
4. `consistency.py`：成功示例 188 项检查、0 失败；能抓缺假设、缺判据、缺对照、对照组未映射混杂因素、参数越界/离格、资源不足、伦理未确认、风险不足、missing_info 空。
5. `assemble.py`：成功示例 status=success，契约覆盖 1.0，证据 3 exact；负向示例 status=partial，9 项失败原样保留。
6. `selfcheck.py`：成功示例 162 项、0 失败；负向示例 `{"passed":128,"failed":7}`，7 项（缺对照/对照分组/定量判据/依据数/风险数/缺口/变量完整性）均为负例故意削项，exit 1；能抓 `status=success` 但有失败项的不诚实情况。
7. 端到端链路：parse → design_builder → power → consistency → assemble → selfcheck 全部跑通，单次总耗时 < 3 s。
8. `run_all.py` 一键入口：full 模式（示例）`status=success`、consistency 188/0、selfcheck 162/0/0；baseline 模式（不给 fill）`status=partial`、`baseline_auto=true`，`missing_info` 明列 rationale/risks/optimizations/confirmations 四项待补；内容类一致性失败移入 `checks.consistency_warnings`，`checks.consistency_failures` 只留真实控制映射与参数越界 2 项，selfcheck 95/0/5（5 条 WARN 为基线无模型判断预期），摘要见 `examples/example_baseline_expected.json`。
9. 中文键案例（`研究目标` / `材料` / `约束` / `候选方案` / `参数域`）与纯文字方案（`plans: ["…"]`）实测：可识别为文本方案，核心缺失时 `status=cannot_determine`（不再用 `failed`，且 `limits`/`missing_info` 写明缺什么）。
10. 优化点自动量化：`assemble.py` 支持 `before/after`、`baseline/target`、`delta`；带 `parameter` 时按 `case_index.domains` 夹边界并记 `domain_cap`。实测 `light_intensity` 目标 260 被夹到 200，自动写 `Δ=-20`，不再只靠 fill 手写收益。
11. 三套示例自动回归：`scripts/test_examples.py` 一次跑 full/negative/baseline，共 25 项断言；full `162/0/0` 且 power 对齐 `example_power.json`，negative `128/7` + 9 个失败键，baseline `95/0/5` + 2 硬失败/4 WARN，全部通过。

## 未验证

- 未拿到正式案例的真实 `case.json`；字段名/嵌套深度可能与示例不同，`parse_case` 可能退化到 WARN + 手工映射。
- 未验证扫描 PDF/OCR 的引句回验路径（代码支持 near，但未用真实 OCR 文本测）。
- 未验证跨币种、跨单位（如 µL 与 mL 混用）的真实合同；当前只做同单位算术。
- 未验证平台实际评分口径：`challenge-2e2c5820` 标 `human_review_only`，08 是否自动 Harness 评分未知；本 Skill 按题面契约与自检口径构建。
- 未验证 `power.py` 极端参数（n>500、比例接近 0/1、σ=0）的实际运行时间；当前 n>500 会降 reps。

## 三条主要风险

1. **案例 schema 不匹配**：正式 `case.json` 若把候选版本放在更深层、或参数域名用中文/自定义键，`design_builder` 可能识别不到，模型需要手工在 fill 里映射；此时六要素仍可写，但基底推荐失效。
2. **功效假设被质疑**：Δ/σ 若没有文献或预实验支撑，只是 assumption，评分可能认为「样本量依据不足」。缓解：在 `uncertainties` 写清假设与复核方案，并在 `rationale` 给出来源；不要伪造文献。
3. **示例分数不等于官方分**：本地自检只能证明结构/算术/诚实性，不能证明科学质量或评审偏好；平台可能更看重领域细节、统计方法或伦理表述。

## 设计取舍

- **模型写判断、脚本算派生**：n、参数域、资源算术、引句回验、状态都不让模型手写；减少「看起来对但算错」。
- **`fill.json` 而非直接写 result**：模型只填七要素 + 依据 + 风险/优化/缺口；装配器统一格式，便于修和复跑。
- **候选版本只做结构审计**：不自动判断科学优劣（没有领域知识时容易瞎排），把「为什么选这个基底」交给 `rationale` 论证。
- **先解析后设计**：`design_builder` 先算覆盖，避免从零拍脑袋；缺口进 `missing_info`，不假装齐全。
- **硬检查 + 诚实降级**：缺对照/判读/参数越界/资源不足/伦理未确认都留失败项，`status` 降 partial；不为了好看删失败。
- **负向示例保留**：证明检查器真的会抓，而不是只跑通成功路径；负向 `selfcheck` 故意 exit 1。

## 版本

- v1：初版，成功/负向示例、7 个脚本、5 份 references。
- 后续若拿到正式案例：优先补 schema 映射与真实参数域；不改检查器的严格性。


