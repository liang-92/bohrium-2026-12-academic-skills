# 跨篇合并政策（merge / keep_separate）

目标：既不产生重复节点，也不把不同对象错误合并。**默认不合并**；合并是举证责任在"合并方"的动作。

## 一、三条硬门槛（全部满足才可 merge）

| 门槛 | 要核对的内容 | 不满足时的处置 |
|---|---|---|
| 定义一致 | 两处指的是同一类对象，定义/全称/缩写展开一致；不是上下位关系 | `keep_separate`，写清"上位/下位" |
| 材料/样品一致 | 同一物理样品、同一批次、同一牌号/组成；不是"同类材料" | `keep_separate`，写清"不同样品/载荷/基底" |
| 条件一致 | 数据集、实验条件、时间尺度、测量方法一致；不是"都用了 X 方法" | `keep_separate`，写清差异条件 |

> 相同通用方法/材料术语（如 transformer、epoxy、EIS）**不代表**两篇使用了相同物理样品、模型实例、数据集或实验条件。

## 二、判定矩阵

| 情形 | 决定 | 依据写法 |
|---|---|---|
| 同一对象，缩写 vs 全称（同一篇内或两篇明确同指） | `merge` | "同一技术，缩写展开一致；两处均指向同一测量方法" |
| 同一对象，大小写/连字符/复数差异 | `merge` | "仅书写差异，规范形为 …" |
| 同名但不同样品/载荷/基底 | `keep_separate` | "同名不同物：80 wt% vs 60 wt%，不同基底" |
| 一篇本文结果 vs 另一篇转述第三方 | `keep_separate` | "后者为 cited，非其自有样品；合并会把第三方结果错归" |
| 同类方法的不同实现/不同版本 | `keep_separate` | "同族不同实例：参数/版本不同" |
| 指标名相同但测量对象不同 | `keep_separate` | "同一量纲，不同测量实例；数值不可合并" |
| 通用类别词 vs 具体牌号 | `keep_separate` | "上下位关系，不是同一对象" |

`build_graph.py align` 会输出两类候选：`cross_paper_label_pairs`（精确同名）与 `fuzzy_pairs`（包含关系、词元重叠、缩写首字母）。两者都只是候选，**仍要过上面三条硬门槛**；`fuzzy_pairs` 里的 `similarity` 不能当作合并证据。

## 三、merge 的落地方式

1. 选一个规范节点（通常取定义更完整、锚点更早的一篇）。
2. 另一篇的锚点写入该节点：

```json
"merged_from": [
  {"source_id":"secondary","paragraph_id":"SEC-Q02",
   "quote":"measured by EIS over 720 h","basis":"same technique and acronym"}
]
```

3. `merges[]` 留记录：

```json
{"a":"primary::electrochemical impedance spectroscopy (EIS)",
 "b":"secondary::EIS","decision":"merge",
 "basis":"same analytical technique; acronym expansion identical",
 "conflict":"none"}
```

4. 合并后节点的 `source_id` 取规范锚点所属论文；**不要**把两篇的 DOI/标题/作者拼在一个节点上。

## 四、keep_separate 的写法

`basis` 必须可核对，不能写"不同"两个字：

- 好："同名不同物：primary 为 80 wt% 锌粉/AA2024；secondary 为 60 wt% 锌粒/钢 Q235，载荷与基底均不同。"
- 差："两者不一样。"

`conflict` 字段写差异类型：`different_sample` / `different_condition` / `different_owner` / `different_definition` / `none`。

## 五、冲突裁定（contradicts）

1. 先判断是否**真的可比**：对象、条件、指标至少两项一致，才可能是矛盾。
2. 可比且结论相反 → 两条边都保留，`conflict: true`、同一 `conflict_group`、`condition` 分别写清；不合并节点、不改写数值。
3. 不可比（不同基底/不同时长/不同载荷）→ 不是矛盾，写 `keep_separate` 或 `condition` 差异，不标 conflict。
4. 冲突组内少于 2 条边 → 校验失败；"冲突"不能只有一方。

## 六、常见错误（出现即扣分）

- 把每个别名都合并（"别名归一"变成"全合并"）。
- 把两篇相同指标的两个数值合成一个结论（如把 1.2 与 0.8 GPa cm 平均）。
- 用第二篇的 DOI/作者补第一篇的节点。
- 合并后只留一个锚点，另一篇无法回查。
- 冲突边强行合成一条，或只在 `uncertainties` 里提一句而不进图。
