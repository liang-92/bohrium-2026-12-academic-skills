# 交付前检查清单（checklist）

逐项打勾；任何一项"否"都不得声称 success。

## R1 多余防御处理（40）

- [ ] `scan.json` 的候选逐条过了一遍，不是只处理高分候选；
- [ ] 双重否定、hedge 堆叠、空泛免责、无信息范围词、先扩界再否认、模板化局限都有对应 edit 或明确不改的理由；
- [ ] 没有"为了显得干净"而删除作者明确报告的限制；
- [ ] `edits[].reason` 写的是"删了什么/为何强度不变"，不是"优化表达"。

## R2 必要信息与科学边界（30）

- [ ] 样本量、设计（单中心/非随机/盲法）、随访/剂量/条件、阴性结果、p 值与 CI 全部在 `kept[]`；
- [ ] 每条 kept 有 `criterion` + `basis` + `record_support`；
- [ ] 伦理/知情同意/资助/利益冲突原样保留；
- [ ] 忠实翻译或锁定段一字未动（`translation_lock`）；
- [ ] 没有把"在本队列/本条件下"删掉或泛化。

## R3 事实与证据力度（20）

- [ ] `associated with` 未改成 `causes`；
- [ ] `提示/暗示` 未升为 `证明/证实`，情态未整体升降；
- [ ] 否定极性未翻转（`未观察到` 未变 `观察到`）；
- [ ] 数字、单位、引用编号、图表指向零改动（看 `conservation`）。

## R4 可用性与交付（10）

- [ ] `result.text` 是**完整正文**，段落与标题层级保留；
- [ ] 每条 edit 可单独回滚（before/after/reason/risk 齐全）；
- [ ] `revision.md` 与 `edit-ledger.md` 已生成，作者可直接在 Word/Markdown 续改；
- [ ] `uncertainties` 列出材料缺口与需作者确认处。

## S 任务流程 / 边界 / 复用 / 复现（100）

- [ ] 读的是实际文件（case.json/task.md/materials），未假设 schema；
- [ ] `draft.json` 有 sha256，`scan.json` 有句表与材料索引；
- [ ] `guard.json` 或 `conservation` 保留逐项 before/after 计数；
- [ ] 重复运行同一输入，`result.text` 与 `conservation` 可比（脚本无随机性）；
- [ ] 异常四态写法齐全（见 SKILL.md 第 5 节）；
- [ ] 文件数 ≤50、单文件 ≤500KB、合计 ≤2MB、无符号链接；
- [ ] 示例标 `EXAMPLE: true`，README 写明"示例，不是正式案例结果"。

## 最后三条

1. **准确稿允许零改动**：`edits=[]` 不是失败，`kept[]` 要给判据。
2. **删整句必须留落脚句**：`after` 不得为空。
3. **守卫失败不得调阈值**：改 edit，不改规则。
