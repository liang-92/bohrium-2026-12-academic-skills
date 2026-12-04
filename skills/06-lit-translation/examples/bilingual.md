# 双语对照 / Bilingual alignment

- 案例：`EXAMPLE-TR-01`
- 状态：`partial`（21 of 22 segments translated; page 2 is a scanned page without a text layer and is reported as untranslated.）
- 段落：22 段，已译 21 段，未译 1 段
- 术语条目：21 条

> 本文件由 scripts/consistency.py export 生成；段号与原文一一对应，可逐段回查。

| 段号 | 类型 | 位置 | 原文 | 译文 | 译法依据 | 校验 |
| --- | --- | --- | --- | --- | --- | --- |
| S0001 | title | p.1 / S0001 | Zeolite-Supported Pd Catalyst for Acetylene Semi-Hydrogenation | 沸石负载 Pd 催化剂用于乙炔半加氢 | 标题直译；保留 Pd 与半加氢的专业表述。 | 通过 |
| S0002 | body | p.1 / S0002 | SYNTHETIC EXAMPLE - NOT A REAL PUBLICATION. All values are invented for interface testing. | 合成示例——非真实出版物。所有数值均为接口测试而虚构。 | 否定语气按原文保留（NOT -> 非）。 | 通过 |
| S0003 | heading | p.1 / S0003 | Abstract | 摘要 | 章节标题。 | 通过 |
| S0004 | body | p.1 / S0004 | Acetylene semi-hydrogenation over a Pd/zeolite catalyst was tested in this synthetic demonstration. At 200 h on stream, acetylene conversion remained at 98.2% while ethylene selectivity fell to 86.5%. A carbonaceous deposit accumulated on the Pd surface. Regeneration in air recovered 72% of the initial activity. | 本合成演示考察了 Pd/沸石催化剂上的乙炔半加氢反应。运行 200 h 后，乙炔转化率保持在 98.2%，而乙烯选择性降至 86.5%。碳质沉积物在 Pd 表面积累。空气再生恢复了初始活性的 72%。 | 保留 200 h、98.2%、86.5%、72%；conversion 统一译作转化率，selectivity 统一译作… | 通过 |
| S0005 | heading | p.1 / S0005 | 2. Methods | 2. 方法 | 章节标题。 | 通过 |
| S0006 | body | p.1 / S0006 | Temperature-programmed oxidation (TPO) quantified the carbonaceous deposit; electrochemical impedance spectroscopy (EIS) was not used in this study. The catalyst contained 2.1 wt% Pd and was reduced at 300 °C for 2 h under H2. | 程序升温氧化（TPO）定量了碳质沉积物；本研究未使用电化学阻抗谱（EIS）。催化剂含 2.1 wt% Pd，并在 H2 气氛下于 300 °C 还原 2 h。 | 保留 2.1 wt%、300 °C、2 h；否定句 was not used 译作未使用。 | 通过 |
| S0007 | heading | p.1 / S0007 | 3. Results | 3. 结果 | 章节标题。 | 通过 |
| S0008 | body | p.1 / S0008 | The rate constant for coke burn-off is k = 2.5×10-3 s-1 (1). As reported previously [12,14], the apparent activation energy is 85 kJ mol-1. The carbonaceous deposit contained 4.8 wt% carbon after 200 h. | 积碳烧除的速率常数 k = 2.5×10-3 s-1（1）。如先前报道 [12,14]，表观活化能为 85 kJ mol-1。运行 200 h 后，碳质沉积物含 4.8 wt% 碳。 | 公式与编号 (1) 原样保留（中文全角括号仅作排版），引用标记 [12,14] 原样保留；保留 2.5×10-3、85 … | 通过 |
| S0009 | equation | p.1 / S0009 | k = A exp(-Ea/(RT)) (2) | k = A exp(-Ea/(RT))（2） | 独立公式原样保留 k、A、Ea、R、T 与编号，编号改用中文括号（2）；不翻译符号。 | 通过 |
| S0010 | table_caption | p.1 / S0010 | Table 1. BET surface area and coke content | 表 1. BET 比表面积与积碳含量 | 表题直译；BET 作为标准缩写保留。 | 通过 |
| S0011 | table_header | p.1 / S0011 | \| Sample \| BET area (m2 g-1) \| Coke (wt%) \| | \| 样品 \| BET 比表面积 (m2 g-1) \| 积碳 (wt%) \| | 表头逐项对应；单位 m2 g-1、wt% 原样保留。 | 通过 |
| S0012 | table_row | p.1 / S0012 | \| Fresh \| 312 \| 0.0 \| | \| 新鲜 \| 312 \| 0.0 \| | 表格行直译；数值 312、0.0 未改动。 | 通过 |
| S0013 | table_row | p.1 / S0013 | \| Spent \| 187 \| 4.8 \| | \| 失活后 \| 187 \| 4.8 \| | 表格行直译；数值 187、4.8 未改动。 | 通过 |
| S0014 | figure_caption | p.1 / S0014 | Figure 1. Acetylene conversion and ethylene selectivity versus time on stream. | 图 1. 乙炔转化率与乙烯选择性随时间的变化。 | 图注直译；图号 1 保留。 | 通过 |
| S0015 | heading | p.1 / S0015 | 4. Discussion | 4. 讨论 | 章节标题。 | 通过 |
| S0016 | body | p.1 / S0016 | Blistering of the catalyst layer appeared after 480 h in a second run. Table 1 summarizes the BET surface area before and after regeneration. | 第二次运行 480 h 后，催化剂层出现起泡。表 1 汇总了再生前后的 BET 比表面积。 | 保留 480 h 与表号 1；blistering 统一译作起泡。 | 通过 |
| S0017 | heading | p.1 / S0017 | 5. Conclusion | 5. 结论 | 章节标题。 | 通过 |
| S0018 | body | p.1 / S0018 | The catalyst loses activity through coke accumulation. Regeneration is only partial. | 催化剂因积碳积累而失活。再生仅为部分恢复。 | only partial 译作仅为部分恢复，保留限定语气。 | 通过 |
| S0019 | heading | p.1 / S0019 | References | 参考文献 | 章节标题。 | 通过 |
| S0020 | reference | p.1 / S0020 | [1] Example Author. Synthetic reference entry. J. Synth. Catal. 2024, 1, 1-5. [SYNTHETIC TEST ENTRY] | [1] 示例作者. 合成测试条目. J. Synth. Catal. 2024, 1, 1-5. [SYNTHETIC TEST ENTRY] | 文献条目只译说明性文字，刊名、年份、卷页与标记原样保留。 | 通过 |
| S0021 | reference | p.1 / S0021 | [2] Example Author. Second synthetic reference entry. J. Synth. Catal. 2025, 2, 6-9. [SYNTHETIC TEST ENTRY] | [2] 示例作者. 第二合成测试条目. J. Synth. Catal. 2025, 2, 6-9. [SYNTHETIC TEST ENTRY] | 同上；编号 [2] 与页码 6-9 原样保留。 | 通过 |
| S0022 | body | p.2 / S0022 |  | （未译） | 扫描页无文字层，未生成译文，避免编造内容。 | 未译 |

## 术语表 / Glossary

| 源术语 | 译名 | 类别 | 状态 |
| --- | --- | --- | --- |
| carbonaceous deposit | 碳质沉积物 | term | locked |
| catalyst | 催化剂 | material | locked |
| Acetylene | 乙炔 | term | locked |
| Regeneration | 再生 | term | locked |
| selectivity | 选择性 | metric | locked |
| conversion | 转化率 | metric | locked |
| ethylene | 乙烯 | term | locked |
| acetylene conversion | 乙炔转化率 | metric | locked |
| ethylene selectivity | 乙烯选择性 | metric | locked |
| semi-hydrogenation | 半加氢 | term | locked |
| electrochemical impedance spectroscopy | 电化学阻抗谱 | method | locked |
| Temperature-programmed oxidation | 程序升温氧化 | term | locked |
| TPO | TPO | abbreviation | locked |
| EIS | EIS | abbreviation | locked |
| coke | 积碳 | term | locked |
| activation energy | 活化能 | term | locked |
| rate constant | 速率常数 | metric | locked |
| surface area | 比表面积 | term | locked |
| BET | BET | abbreviation | locked |
| BET surface area | BET 比表面积 | term | locked |
| Blistering | 起泡 | term | locked |

## 未译段 / Untranslated

- `S0022`：page 2 is a scanned page without a text layer; OCR is unavailable in this run

## 校验摘要 / Checks

- segment_alignment: `True`
- conservation_pass: `True`
- term_segment_pass: `True`
- protected_tokens_pass: `True`
- coverage_declared: `True`
