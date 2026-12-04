# 多文档比较报告 EX-10-MB-001

**状态**：success — 8 篇文档、8 维、64 格；reported 41 / not_reported 23；证据 exact 41；共识 2 条、冲突 3 条

## 文档
| doc_id | 标题 | 年份 | venue |
|---|---|---|---|
| D1 | Rice-husk biochar for methylene blue adsorption | 2021 | Example Environmental Journal |
| D2 | Re-evaluation of rice-husk biochar for methylene blue adsorption | 2022 | Example Water Journal |
| D3 | Photocatalytic degradation of methylene blue by TiO2 P25 | 2023 | Example Catalysis Journal |
| D4 | Adsorption of methylene blue by spent coffee grounds | 2020 | Example Biomass Journal |
| D5 | A mini-review of low-cost adsorbents for methylene blue | 2024 | Example Review Journal |
| D6 | Pilot adsorption of methylene blue by almond-shell biochar | 2023 | Example Pilot Notes |
| D7 | A scoping review of adsorbent regeneration for methylene blue removal | 2024 | Example Review Letters |
| D8 | A shared protocol for batch adsorption interlaboratory comparison | 2022 | Example Protocol Exchange |

## 维度与可比性
| 维度 | 定义 | 可比性 | 依据 |
|---|---|---|---|
| 研究问题 | 论文要回答的主问题/目标 | partially_comparable | D1/D2 同为吸附，D3 为光催化降解；任务不同，不能合并效应量 |
| 材料/对象 | 吸附剂、催化剂、样品或研究对象 | partially_comparable | D1/D2 为同一稻壳生物炭，D3 为 TiO2 P25；材料不同，只能定性比较 |
| 方法与体系 | 实验方法、反应体系、模型 | partially_comparable | D1/D2 批式吸附同协议，D3 为紫外光催化；体系不同 |
| 关键条件 | pH、温度、时间、剂量、光照等 | partially_comparable | D1/D2 pH 5-7、25 °C；D3 pH 7、25 °C、UV 365 nm；仅部分重叠 |
| 评价指标 | 主指标、单位与口径 | incomparable | D1/D2 为 qmax（mg/g），D3 为降解率（%）；指标和单位不同，不能换算或合并 |
| 主要结论 | 结论方向与强度 | partially_comparable | D1/D2 可比较 pH 方向；D3 只能作为不同任务的旁证 |
| 局限 | 作者明确写的局限/未做项 | partially_comparable | D1/D2 写了再生未测；D3 未写局限 |
| 成本/预算 | 材料、能耗或实验成本 | partially_comparable | D1/D2 给材料成本 USD/kg；D3 未报告，不能比较 |

## 比较矩阵
| doc_id | 研究问题 | 材料/对象 | 方法与体系 | 关键条件 | 评价指标 | 主要结论 | 局限 | 成本/预算 |
|---|---|---|---|---|---|---|---|---|
| D1 | methylene blue adsorption onto rice-husk biochar (p0003) | rice-husk biochar (RHBC) (p0003) | batch adsorption; Langmuir isotherm (p0005) | pH 5-7; 25 °C; 24 h; 120 rpm; 50 mg/L MB (p0005) | qmax = 120 mg/g (p0007) | qmax increases with pH; effective low-cost adsorbent (p0009) | spent biochar regeneration not tested; material cost 12 USD/kg (p0011) | 12 USD/kg (p0011) |
| D2 | re-evaluation of MB adsorption on same rice-husk biochar (p0003) | same rice-husk biochar (RHBC) (p0003) | batch adsorption; same protocol; Langmuir isotherm (p0005) | pH 5-7; 25 °C; 24 h; 120 rpm; 50 mg/L MB (p0005) | qmax = 95 mg/g (p0007) | qmax decreases with pH; moderate adsorbent (p0009) | regeneration not tested; material cost 14 USD/kg (p0011) | 14 USD/kg (p0011) |
| D3 | photocatalytic degradation of MB by TiO2 P25 (p0003) | TiO2 P25 (p0005) | photocatalysis under UV 365 nm; pseudo-first-order kinetics (p0005) | pH 7; 25 °C; 60 min; 0.5 g/L TiO2; 20 mg/L MB; UV365 (p0005) | degradation rate = 95% (p0007) | 95% MB degradation within 60 min under UV 365 nm (p0009) | [not_reported] | [not_reported] |
| D4 | methylene blue adsorption onto spent coffee grounds (p0003) | spent coffee grounds (SCG) (p0007) | batch adsorption; 50 mL, 0.1 g, 150 rpm, 120 min (p0005) | 25 °C, pH not adjusted, 120 min, 0.1 g/50 mL (p0005) | [not_reported] | [not_reported] | regeneration not tested; material cost not recorded (p0009) | [not_reported] |
| D5 | compare low-cost adsorbents for methylene blue removal (p0003) | [not_reported] | mini-review; 12 studies, 2010-2020 (p0005) | [not_reported] | [not_reported] | [not_reported] | [not_reported] | [not_reported] |
| D6 | methylene blue removal by almond-shell biochar (p0003) | almond-shell biochar (p0003) | batch adsorption; 0.05 g, 40 mL, 140 rpm, 90 min (p0005) | 25 °C, pH not adjusted, 90 min, 0.05 g/40 mL (p0005) | [not_reported] | [not_reported] | capacity not measured; regeneration not tested; cost not recorded (p0009) | [not_reported] |
| D7 | how often regeneration is quantified for methylene blue adsorbents (p0003) | [not_reported] | scoping review; three databases; 2015-2023 (p0005) | [not_reported] | [not_reported] | [not_reported] | [not_reported] | [not_reported] |
| D8 | common batch protocol for methylene blue adsorption (p0003) | [not_reported] | 0.1 g/100 mL, pH 7, 25 °C, 120 rpm, 24 h (p0005) | pH 7, 25 °C, 120 rpm, 24 h (p0005) | qmax and raw absorbance (p0007) | [not_reported] | no regeneration test; no certified absorbance reference (p0009) | [not_reported] |

## 共识
- D1、D2、D3 都以亚甲基蓝（MB）为目标污染物，污染物层面可对齐；但任务与材料不同，不能据此合并效应量。（D1, D2, D3，strong）
- D1 与 D2 使用同一稻壳生物炭、同一批式吸附协议和同一 Langmuir 拟合，材料与方法层面可逐格对照。（D1, D2，strong）

## 冲突
- **pH 对 qmax 的方向** [true_contradiction] docs=D1, D2 can_merge=False
  - 处置：同材料、同任务、同协议、同 pH 区间，方向相反；不能归因为材料/任务/指标差异，保留为真实矛盾。需第三方同协议重复，并核验 pH 缓冲与吸附平衡时间。
- **qmax 绝对值** [measurement_diff] docs=D1, D2 can_merge=False
  - 处置：同材料同协议但实验室/批次不同，qmax 差 25 mg/g；归因为测量与批次差异，不做平均，需原始等温线与第三方复核。
- **任务与评价指标** [method_diff] docs=D1, D3 can_merge=False
  - 处置：任务（吸附 vs 光催化）与指标（qmax mg/g vs 降解率 %）不同，单位不可换算；D3 只作旁证，不进入 qmax 的定量共识。

## 整合结论
### 确定性
- D1 与 D2 使用同一稻壳生物炭、同一批式吸附协议和同一 Langmuir 拟合，材料与方法层面可直接对照。
- 三篇论文都以亚甲基蓝为目标污染物，但 D3 的任务是光催化降解，不能与吸附容量合并。
### 条件性
- 在 pH 5-7、25 °C、同一稻壳生物炭条件下，pH 对 qmax 的方向存在真实矛盾；只有第三方同协议重复后才能判定方向。（条件：同一材料、同一批式吸附协议、pH 5-7、25 °C）
- D3 的 95% 降解率只在 UV 365 nm、60 min、pH 7 条件下成立，不能外推到吸附体系。（条件：UV 365 nm、60 min、pH 7、0.5 g/L TiO2）
### 未决
- pH 5-7 范围内 qmax 随 pH 升高还是降低？
- 稻壳生物炭与 TiO2 的成本-效果能否比较？

## 检查
- 矩阵：{'cells': 64, 'reported': 41, 'not_reported': 23, 'unclear': 0, 'exact': 41, 'near': 0, 'missing': 0, 'auto_filled': 0}
- 失败项：0