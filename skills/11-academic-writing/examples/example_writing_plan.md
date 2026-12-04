# 写作计划（自动生成）

- case_id: `EXAMPLE-C11`
- 材料统计: {"files": 5, "chars": 1336, "numbers": 33, "units": 7, "dois": 0, "figures": 0, "tables": 0, "facts": 9}

## 任务约束

- `word_range`: {"min": 800, "max": 1200, "unit": "字"}
- `citation_style`: 顺序编码
- `language`: zh
- `needs_ethics`: true

## 章节与论证节点

字数预算（总目标 1000 字）：

| 章节 | 目标字数 | 区间 | 最少段数 |
|---|---|---|---|
| 摘要 | 90 | 54–144 | 1 |
| 引言 | 210 | 126–336 | 2 |
| 材料与方法 | 240 | 144–384 | 3 |
| 结果 | 210 | 126–336 | 2 |
| 讨论 | 200 | 120–320 | 2 |
| 结论 | 50 | 30–80 | 1 |

### 摘要
- 背景 1 句、方法 2 句、结果 2–3 句（关键数值 + p 值）、结论 1 句；数值必须正文可见。

### 引言
- **C1 problem**（证据类型 `statement`）：研究问题：该领域要解决什么实际问题
- **C2 gap**（证据类型 `citation`）：研究缺口：已有工作缺了什么、本文补什么

### 材料与方法
- **C3 method**（证据类型 `method_step`）：方法：用什么设计/材料/步骤回答该问题

### 结果
- **C4 result**（证据类型 `number`）：结果：最关键的一个可量化发现

### 讨论
- **C5 significance**（证据类型 `statement`）：意义：结果相对缺口的推进
- **C6 limitation**（证据类型 `statement`）：局限：具体失效场景与适用范围

### 结论
- 只复述正文能支持的结论；阴性结果写“未显著/未支持”，不引入新数据。

### 参考文献
- 只用材料中的条目；正文 `[n]` 与条目一一对应，编号连续。

## 可用素材（前 8 条，完整见 materials.json）

- 数值 `2` @ `materials/protocol.md:3`
- 数值 `6` @ `materials/protocol.md:7`
- 数值 `1` @ `materials/protocol.md:9`
- 数值 `40` @ `materials/protocol.md:3`
- 数值 `70` @ `materials/protocol.md:3`
- 数值 `7` @ `materials/protocol.md:3`
- 数值 `9` @ `materials/protocol.md:3`
- 数值 `3` @ `materials/protocol.md:4`

## 缺口（写正文时必须避开或标不确定）

- 材料未提供图/表：正文不得自造图表编号，除非任务要求自行作图

## 交稿顺序

1. `manuscript.json`：标题、摘要、章节、图表、文献、局限。
2. `argument.json`：claim 与 evidence，`quote` 逐字来自材料。
3. `draft_check.py` → 按 issue 修。
4. `assemble.py` → `selfcheck.py`。
