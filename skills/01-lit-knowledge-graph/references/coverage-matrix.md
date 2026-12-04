# 实体/关系覆盖表（示例核对用）

本表用于核对 `examples/example_result.json` 的覆盖口径，不是“必须凑满 12 类”的清单。示例材料只有 8 段合成摘要，**没有出现** Dataset、Claim、Model、Task、Lab 的明确对象，因此不补造节点；覆盖表把“已覆盖”和“未出现”分开写，评审可直接核对。

## 一、实体类型（12 类 schema）

| 类型 | 示例节点数 | 示例节点（至少两个时列两个） | 判定边界 |
| --- | ---: | --- | --- |
| `Problem` | 1 | `n-s9` 钢的阳极腐蚀 | 只收有对象与范围的待解决问题；背景里的“腐蚀”不收 |
| `Method` | 3 | `n-p2` zinc-rich epoxy primer；`n-s1` chromate-free epoxy primer | 本文实际使用/提出的做法；参考文献里的他人方法不收 |
| `Material` | 4 | `n-p3` zinc dust filler (80 wt%)；`n-s2` zinc particles (60 wt%) | 有牌号/组成/载荷的具体材料；泛称“金属”不收 |
| `Dataset` | 0 | 未出现 | 只有命名的数据集/语料/基准才收；未命名的自有面板归 Experiment |
| `Experiment` | 3 | `n-p4` salt-spray exposure (720 h)；`n-s11` salt-spray exposure (480 h, Q235) | 有条件/时长/样本之一；笼统“实验表明”不收 |
| `Finding` | 7 | `n-p6` no blistering at 720 h；`n-s7` blistering after 480 h | 有条件的数值/方向/现象；作者推测不收 |
| `Claim` | 0 | 未出现 | 尚未等同数据结果的断言；被 Finding 覆盖的同句不重复建 |
| `Limitation` | 1 | `n-p7` single substrate alloy (AA2024) | 作者自述局限；审稿人式评价不收 |
| `Metric` | 3 | `n-p5` barrier resistance；`n-s5` corrosion current density | 有名称与单位/定义；单个数值本身归 Finding |
| `Model` | 0 | 未出现 | 命名的模型/网络/方程实例；泛称 transformer 归 Method |
| `Task` | 0 | 未出现 | 与数据/指标相连的任务类型；主题词不收 |
| `Lab` | 0 | 未出现 | 与实验绑定的实验室/团队；页眉作者单位不收 |

### 为什么不在示例里硬凑 12 类

- `Dataset`：原文只说 “AA2024 panels”，没有数据集名称、版本或划分；按 schema 应归 `Material`/`Experiment`，不能为了覆盖率造一个 Dataset。
- `Claim`：摘要里的结果已经是有条件的 `Finding`；再建一条同句 Claim 会把同一证据算两次。
- `Model`/`Task`/`Lab`：合成材料没有命名模型、任务类型或实验室，不补造。
- 真实案例若材料出现这些对象，按 `references/entity-relation-schema.md` 的判定条件建节点；`coverage_audit.py` 会把 `missing` 列出，提醒评审“这是材料没出现，不是脚本漏抽”。

## 二、关系类型（10 类 schema）

| 关系 | 示例边数 | 示例边 | 方向 |
| --- | ---: | --- | --- |
| `uses` | 2 | `e-p1` Method→Material；`e-s1` Method→Material | 施动者→被使用对象 |
| `evaluates` | 2 | `e-p2` Experiment→Method；`e-p13` Experiment→Material | 实验/评估→被评估对象 |
| `measures` | 2 | `e-p3` Method→Metric；`e-s2` Experiment→Metric | 方法/仪器→指标 |
| `reports_value_of` | 4 | `e-p14` Finding→Metric；`e-s6` Finding→Metric | 结果→指标 |
| `reports` | 3 | `e-p6` Experiment→Finding；`e-s4` Experiment→Finding | 实验→发现 |
| `supports` | 0 | 未出现 | 证据→主张，原文需有 thus/therefore/support |
| `contradicts` | 0 | 未出现 | 明确相反且对象可比；不同条件不算 |
| `derived_from` | 0 | 未出现 | 明确派生/复用；同名独立实现不算 |
| `limits` | 1 | `e-p5` Limitation→Method | 局限→被局限对象 |
| `inhibits` | 1 | `e-s5` Material→Problem | 抑制物→被抑制过程 |

## 三、覆盖审计命令

```bash
python3 scripts/coverage_audit.py \
  --result examples/example_result.json \
  --index examples/example-case/paragraph-index.json
```

当前示例输出：

```text
coverage_audit: 7/12 entity types, 7/10 relation types
graph: 22 nodes / 15 edges; sources: primary, secondary
paragraphs: {"total": 8, "covered": 8, "uncovered": 0}
quote binding: 37/37 (100.0%)
queries: 5 total / 5 executed / 4 with hits
merges: 4 total / 4 with basis / decisions {"merge": 1, "keep_separate": 3}
```

`7/12` 不是“缺 5 类就失败”：示例材料没有那 5 类对象；真实案例按同一 schema 判定，`missing` 只是提醒评审去材料里核对，而不是让脚本补造。真正要守住的是：已建对象 100% 有 `paragraph_id + quote`，段落覆盖 8/8，查询真执行，合并有 `basis`。
