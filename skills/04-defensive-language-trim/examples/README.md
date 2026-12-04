# examples（示例，不是正式案例结果）

本目录只用于说明接口与判定流程，**不是平台固定案例的答案**。
`example_result.json` 顶层 `"EXAMPLE": true`，请勿当作正式运行结果提交。

## 输入

| 文件 | 作用 |
|---|---|
| `case_mixed.json` | 最小 case：`case_id`、材料路径、`output_contract` |
| `draft.md` | 待清理的讨论稿（7 段） |
| `research_record.md` | 研究记录：设计、样本量、随访、p 值、伦理、引用 |
| `edit_requirements.md` | 编辑要求：哪些必留、哪些不得改 |

## 四个分支的覆盖位置

| 分支 | 段落 | 预期行为 |
|---|---|---|
| 全冗余段 | P1（4 句） | 4 条 edit：hedge 堆叠、空泛免责、双重否定、预设质疑 |
| 必要限定段 | P2（4 句） | 0 条 edit；4 条 kept：设计/样本、阴性结果、伦理、队列边界 |
| 事实力度段 | P3 + P6 | 0 条 edit；保留相关≠因果、CI、`提示/可能/仍需证实`、n=12 |
| 混合段 | P4 + P5 | 2 条 edit：情态堆叠、模板化局限+无据干扰清单+自我贬抑；保留 42 例/12 周 |
| 陷阱段（反例） | P7 | 0 条 edit：`不能排除选择偏倚` 形似双重否定、删掉即反转事实，进 kept 并标 `blocked_by_protected` |

## 文件

- `edits.json`：Agent 判定账（可删/必留分开记，k08 是反例）；
- `example_scan.json`：`defensive_scan.py` 的扫描输出（候选 22 处、protected 9 句、
  1 条 `kept_counterexamples`）；
- `example_result.json`：`assemble.py` 的装配结果，守恒全过（ratio 0.777）。

## 复现

```bash
python3 ../scripts/defensive_scan.py --case case_mixed.json --input . \
    --work /tmp/c04work --out /tmp/c04out
cp edits.json /tmp/c04work/edits.json
python3 ../scripts/assemble.py --case case_mixed.json \
    --work /tmp/c04work --out /tmp/c04out --example
python3 ../scripts/selfcheck.py --result /tmp/c04out/result.json --case case_mixed.json
```
