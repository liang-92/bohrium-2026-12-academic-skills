# 误报防护（每条都必须在原文找"是否已声明"）

## 五类不判缺陷

| 情形 | 识别特征 | 正确做法 |
|---|---|---|
| 作者显式假设 | "we assume", "under the assumption", "for simplicity" | 记入 `basis` 说明是显式假设，不报；若假设本身不合理，只报 info |
| 模拟/合成数据 | "simulated", "synthetic", "in silico" | 不要求真实实验的伦理/样本量；只查模拟参数与报告完整性 |
| 引用他人结论 | "X et al. reported", "previous studies show", 带引用编号 | 不当作作者自身主张；如引用与主张不符，报 `citation` 面 |
| 局限性自述 | "a limitation of this study is", "should be interpreted with caution" | 已在 limitation 声明 → 不重复报；若声明了却没在结论降级，报一条 major |
| 口径已说明 | 摘要/方法里已写"完成者 n=98，入组 120" | n 不同但有解释 → 不报 S6 |

## 三个高频误报

1. **把"相关"读成"因果"**：只有出现显式因果动词（cause/lead to/result in/reduce/lower/prevent）才报，`associated with`、`correlates` 不报。
2. **把"未报告"读成"没做"**：材料里没有 = `not_reported`，不是缺陷；只有"声称做了但没给关键参数"才报。
3. **把统计不显著读成"结论错误"**：不显著只是不能拒绝零假设；若作者写"no effect"而非"no evidence of effect"，报一条 minor 措辞问题。

## 自检用的回归样例

| 样例 | 期望 |
|---|---|
| 引用句 "Smith et al. reported a 20% reduction" | 不产生作者层面的 finding |
| 假设句 "We assume linear kinetics" | 不产生 design finding |
| 局限段 "Only one centre was included" | 不重复报 design finding |
| 结果段 "48.3% (n=50), cohort of 120" | 产生 reporting finding（S7） |
| 讨论段 "sleep duration causes hypertension" + 横断面 | 产生 critical finding（S8） |
