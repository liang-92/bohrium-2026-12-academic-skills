# A/B 对照口径

目的：证明“加载本 Skill”相对“裸模型直译”在同一篇文献、同一术语表、同一预算下更全、更准、更可复核。只报计数与分母，不写“显著提升”。

## 1. 控制变量

| 变量 | A 组（基线） | B 组（本 Skill） |
| --- | --- | --- |
| 输入 | 同一 PDF/文本、同一 `case.json` | 同左 |
| 模型与温度 | 同一模型、同一温度、同一最大输出 | 同左 |
| 术语表 | 不提供或只给原始术语 | 同一 `glossary.json`，强制锁定 |
| 预算 | 相同请求数/时间 | 同左 |
| 运行次数 | 2 次 | 2 次 |

## 2. 四个可比指标

1. **段落完整率**
   \[
   \text{完整率}=\frac{\text{有 target\_text 的段数}}{\text{coverage.paragraphs.expected}}
   \]
   这个分母包含扫描页，反映真实交付缺口；另报“可译段完整率” = 有 target_text 的段数 /（expected - 扫描页段数），用于区分材料限制与漏译。示例是 13/14 与 13/13，两个分母都报，不把扫描页从第一个分母里扣掉。漏译数 = `expected - translated`，扫描页单独计入 `untranslated[]`。

2. **术语一致率**
   \[
   \text{一致率}=1-\frac{\text{term\_segment\_violations 条数}}{\text{被检查的段-术语对数}}
   \]
   B 组直接读 `checks.term_segment_violations` 与 `pairs_checked`；A 组用同一 glossary 对 A 的译文做同样回查。

3. **事实保持率**
   \[
   \text{保持率}=1-\frac{\text{numbers+units+equation\_numbers+citation\_markers 的 missing 总数}}
   {\text{四类 expected 总数}}
   \]
   否定与模态不并入这个比值，单独报 `negation`、`modality` 的缺失；避免用“读起来通顺”代替事实核对。

4. **复核成本**
   统计从原文到可提交结果需要的人工步骤数：分段、查术语、拼对照、逐段校对。B 组应能由 `run_all.py` + 一次 `selfcheck` 完成，A 组按实际步骤计数；不把“看起来更快”写成结论。

## 3. 记录格式

每个 case 记录一行：

```json
{
  "case_id": "...",
  "arm": "A|B",
  "run": 1,
  "segments_total": 22,
  "segments_translated": 21,
  "paragraphs_expected": 14,
  "paragraphs_translated": 13,
  "term_pairs_checked": 44,
  "term_violations": 0,
  "fact_expected": 52,
  "fact_missing": 0,
  "negation_missing": 0,
  "modality_missing": 0,
  "manual_steps": 4,
  "status": "partial",
  "status_reason": "page 2 has no text layer"
}
```

同一 case 的 A/B 各 2 次，报告均值与极差；分母不同时先说明分母，不直接比较百分比。

## 4. 解释边界

- 本 Skill 的 `conservation` 是字符串级计数，不是语义等价证明；A/B 结论只能支撑“标识与数量是否保住”，不能支撑“译文更优美”。
- 扫描页、图片公式、残缺参考文献属于材料限制；A 组和 B 组都应标 `partial`，不能把“少译”包装成“更简洁”。
- 如果 B 组只赢在格式、没有提高完整率/一致率/事实保持率，应如实写“格式与可复核性提升”，不要声称翻译质量提升。
