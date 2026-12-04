# 实体与关系 schema（判定条件与反例）

本表是标注口径，不是词表。判定以原文句子为准；一个对象能否成为节点，取决于它是否在该段被**明确表述为一个科研对象**，而不是它看起来像某类名词。

## 一、实体类型（12 类）

| 类型 | 判定条件（三条同时满足） | 反例（不得建节点） |
|---|---|---|
| `Problem` | 原文明确提出要解决/缓解的问题或有害过程；有对象与范围（如"AA2024 的腐蚀防护"） | "腐蚀"作为背景常识出现、无具体对象；标题里的宣传语 |
| `Method` | 原文把它作为一种做法/技术/流程使用或提出；有名称或可识别描述 | 只在参考文献标题里出现的方法；作者引用他人但本文未使用 |
| `Material` | 原文给出材料名/组成/牌号/载荷，且是本研究的对象或对照 | 通用类别词（"金属""聚合物"）无具体指向；仅出现在引言背景 |
| `Dataset` | 原文给出数据集/语料/基准名称与用途（训练、测试、评估） | "数据"泛称；未命名的自有数据（可建 Experiment，不建 Dataset） |
| `Experiment` | 原文有可识别的实验/评估单元：条件、时长、样本、设备之一可查 | "实验表明"这类无条件的笼统句；把整篇论文当一个实验 |
| `Finding` | 原文报告的具体结果（数值、方向、显著性、现象），含条件 | 作者的解释、推测、未来工作；没有条件的"效果很好" |
| `Claim` | 原文的断言/主张，尚未等同于数据结果（如"X 抑制 Y"） | 已被 Finding 覆盖的同一句；转述他人的观点（应加 `attribution: cited`） |
| `Limitation` | 原文自述的局限、未覆盖条件、未报告项 | 审稿人式的外部评价；把"未来工作"一律当局限 |
| `Metric` | 原文用于衡量结果的指标/量（名称 + 单位或定义可查） | 只出现一次且无定义的形容词；把数值本身当 Metric（数值属于 Finding） |
| `Model` | 原文命名或描述的模型/网络/方程实例（非通用方法） | 通用架构词（"transformer"）未给具体实例时，归入 Method |
| `Task` | 原文明确的任务类型（分类、翻译、回归、检测…）且与数据/指标相连 | 论文主题词；与任何数据/指标都无连接的标签 |
| `Lab` | 原文给出的实验室/机构/团队，且与实验绑定 | 作者单位仅出现在页眉；致谢里的人名 |

**通用反例**：Introduction/Conclusion/References 这类**无信息标题**不是实体；页码、章节号不是实体；DOI 不是实体。

## 二、关系类型（10 类）

每条边必须有方向（`source → target`）、类型、条件与证据句。

| 关系 | 方向 | 判定条件 | 反例 |
|---|---|---|---|
| `uses` | 施动者 → 被使用对象 | 原文有明确使用/采用动词（uses/employs/adopts/applies） | 仅共现；"基于 X 的思想"但未实际使用 |
| `evaluates` | 实验/评估 → 被评估对象 | 原文说明在什么条件下评估该对象 | "提到了该方法的性能"但未评估 |
| `measures` | 方法/仪器 → 指标 | 原文有测量动词，且指标可识别 | "报告了 X"但未说明由何测量（改 `reports_value_of`） |
| `reports_value_of` | 结果/发现 → 指标 | 原文给出该指标的具体值或方向 | 只给指标名不给结果 |
| `reports` | 实验 → 发现 | 原文把结果归属于该实验/该条件 | 把文献综述里的他人结果归给本文实验 |
| `supports` | 证据/实验 → 主张 | 原文明确以该结果支持该主张（thus/therefore/support） | 时间先后或主题相关 |
| `contradicts` | 结论/发现 → 结论/发现 | 原文明确相反（however/in contrast/conflicts with），且对象可比 | 不同条件、不同对象的差异被当作矛盾（应 `keep_separate` 或写条件） |
| `derived_from` | 派生对象 → 来源 | 原文明确派生/改编/复用关系（含数据、模型、代码） | 同名但独立实现 |
| `limits` | 局限 → 被局限对象 | 原文自述该局限作用于某方法/结论 | 外部评价 |
| `inhibits` | 抑制物/组分 → 被抑制过程 | 原文有抑制动词（inhibits/suppresses/retards）且对象是具体反应/过程 | "降低了性能"这类泛化描述（改 `reports_value_of` 或 `limits`） |

方向写进 `direction` 字段（如 `method->material`、`experiment->finding`），必须与原文语义一致；反向即错。

**与常见关系词的对应**（不新增类型，避免超过 10 类上限）：

| 常见词 | 本 schema 的落法 | 说明 |
|---|---|---|
| `extends` | `derived_from` | 扩展/改进视为派生；`condition` 写清相对哪一版、改了哪一处 |
| `measured_on` | `measures` | 方法/仪器 → 指标；若必须点明被测材料，写进 `condition`，不另建边 |
| `addresses` | `supports` | 证据/方法 → 主张；不要用它表示"提到了" |
| `part_of` | 不建边 | 整体-部分不是科研关系；需要时拆成两条 `uses`/`derived_from`，或只保留整体节点 |

## 三、证据强度（`evidence_level`，可选但推荐）

| 级别 | 含义 | 写法 |
|---|---|---|
| `direct` | 原句直接陈述该关系 | 默认 |
| `reported` | 原文转述他人结果 | 加 `attribution: cited` |
| `inferred` | 由两句合并推出，原文无单句直述 | 必须写 `inference_basis`，并在 `uncertainties` 列出 |

`inferred` 不得计入"直接证据"统计；报告中单列。

## 四、最小示例（合成材料，非真实文献）

```json
{"id":"n-p2","type":"Method","label":"zinc-rich epoxy primer",
 "source_id":"primary","paragraph_id":"PRI-P01",
 "quote":"The primer uses a zinc dust filler at 80 wt%."}
{"id":"e-p1","type":"uses","source":"n-p2","target":"n-p3",
 "source_id":"primary","paragraph_id":"PRI-P01",
 "quote":"The primer uses a zinc dust filler at 80 wt%.",
 "direction":"method->material","condition":"80 wt% zinc dust loading"}
```
