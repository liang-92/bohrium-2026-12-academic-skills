# 守恒规范（guard-spec）

`rewrite_guard.py` 比较**原稿 vs 改稿**，并逐条回查 edits。任一硬项失败 → `all_pass=false`
→ `assemble.py` 判 `partial`。不允许调低阈值"过关"；只能改 edit。

## 硬校验（fail）

| 项 | 规则 | 典型错误 |
|---|---|---|
| `numbers` | 数字多重集完全一致（含小数、百分数、p 值、样本量） | 删除含数字的句子、四舍五入、改写区间 |
| `units` | 数字+单位组合完全一致（mg、mL、℃、%、h…） | 换单位、丢量纲 |
| `citations` | 引用编号多重集一致：`[n]`、`[n-m]`、作者年份 | 删引用、改编号、合并条目 |
| `figure_table_refs` | `Fig./Figure/Table/图/表/式(Eq.)` 指向数量与编号一致 | 删图注指向、改编号 |
| `negation_modal` | ①否定极性不得翻转（`not significant`→`significant` 等）；②否定词删除必须逐条记账；③情态等级不得升降 | 删"未"、删"不能"、`可能`→`表明`、`表明`→`证明` |
| `causal_scope` | ①因果词不得增加；②相关→因果禁止；③`in this cohort/在本队列/in vitro/在本条件下` 不得删除 | `associated with`→`causes`、删"本队列" |
| `edits_traceable` | `before` 是原文子串（空白容错 + PDF 断词容错）、`after` 非空、kind 合法、无重叠、有 reason | 自造句、after 空、两条 edit 改同一处 |
| `length` | 0.75 ≤ 改后/原文 ≤ 1.05（有 `length_justification` 时下限 0.65） | 整段重写、删太多、加解释性文字 |
| `edit_apply_failed` | 按 edits 顺序应用必须成功 | before 找不到 |

## 记录项（不直接 fail，但写入报告）

- `numbers.before_count/after_count`、`missing/added` 列表；
- `negation_modal.removed_negations` + `justified`（哪条 edit 删了哪个否定词）；
- `negation_modal.polarity_flips`（极性翻转，硬失败）；
- `strength_upgrade/downgrade`（按句级情态等级）；
- `causal_scope.correlation_before/after`（相关措辞减少 → warning，需人工确认只删了非科学语句）；
- `revision_consistency`（改稿是否严格等于 original+edits；不一致 → warning）。

## 情态阶梯（`_grade`）

```
plain < weak(可能/或许/尚未/有待/may/might/could)
      < mid(提示/表明/暗示/suggest/indicate)
      < strong(证明/证实/确认/show/demonstrate/prove)
```

- 逐条 edit 比较 before/after 等级；升级一律 fail，降级一律 fail；
- 例外：before 是双重否定（"并非不可能"）时跳过，因为它语义上等于弱肯定。

## 否定词表

`并非 / 不无 / 未必 / 未能 / 未 / 没有 / 无显著 / 无 / 不能 / 无法 / 不得 / 尚不能 /
尚未 / 从未 / 不再 / 不含 / 不具 / 不符合 / not / no / never / none / cannot / without /
neither / nor`

**极性对**（硬失败）：
- `(不|无|未|not) + 显著|significant`
- `(不|无|not) + 差异|difference|effect`
- `(不能|无法|难以|尚未|未|not) + 排除|exclude|rule out`

## 必须保留的防御句（正例清单）

以下句子“看起来像免责”，但删掉会改变事实强度、设计边界或合规信息，必须进 `kept[]`，
不能只因为句子里有“可能/限制/谨慎”就判为冗余。判据与 `KEPT_CRITERIA` 对应：

| 类型 | 必留信号 | 正例（应保留） | 删了会怎样 |
|---|---|---|---|
| 设计边界 | 单中心/非随机/回顾/开放标签/自身对照 | “本研究为单中心、非随机对照设计。” | 读者会把证据等级抬高 |
| 样本边界 | 具体例数、失访、亚组小样本 | “该分析仅纳入12例受试者。” | 结论被误读为全队列证据 |
| 阴性结果 | 无显著差异、p 值、置信区间跨零 | “主要终点差异无统计学意义（p = 0.16）。” | 把“未证实”改写成“有效” |
| 统计不确定性 | 置信区间宽、检验效能不足、未校正 | “置信区间较宽，不能排除偶然发现。” | 把不确定性删成确定结论 |
| 因果边界 | 相关/关联、机制未验证、不能外推 | “相关不等于因果，机制尚未验证。” | 相关被读成因果 |
| 作者自陈局限 | 选择偏倚、混杂、测量误差、单次采样 | “不能排除选择偏倚的可能。” | 把“未排除”改成“已排除” |
| 合规信息 | 伦理批号、知情同意、资助、利益冲突 | “研究方案经伦理委员会批准（批号2023-018）。” | 合规信息缺失，无法复核 |
| 剂量/时间边界 | 具体疗程、随访时长、剂量上限 | “随访12周，长期疗效尚不能确定。” | 把短期结果推广到长期 |

反例（可删）则相反：删掉后命题真值、证据等级、边界对象都不变，例如
“值得注意的是”“在一定程度上”“由于各种条件限制”“可以认为”“众所周知”。
遇到同一句既有可删模板又有必留边界时，只做**句内最小 span 删除**，不要整句删；
无法在不改变边界的前提下压缩时，保留整句并写入 `kept[]`。

## 长度例外

原文高度冗余、确实需要缩短超过 25% 时：
1. 在 `edits.json` 顶层写 `"length_justification": "…删的是空泛免责/模板化局限，未删任何限定对象…"`；
2. `assemble.py` 自动把下限放到 0.65，并在结果里保留该说明；
3. 超过 0.65 仍失败 → 必须改 edit，不能继续放宽。

## 失败后的修复顺序

1. 先看 `issues[].code`：`number_lost`/`unit_lost`/`citation_lost`/`figure_ref_lost`
   → 把该 edit 的删除范围缩小到不含这些令牌；
2. `negation_polarity_flip` → 恢复否定词，或改成"尚未/未"等同极性表达；
3. `modal_strength_*` → 恢复与原句同级的情态词；
4. `scope_removed` → 把"本队列/本条件"放回 `after`；
5. `edit_untraceable` → 从原文逐字复制 `before`（含标点），不要凭记忆写；
6. `text_shrank` → 检查是否把必要限定整句删了，逐一放回 `kept[]`。

## 结果字段

```json
"conservation": {
  "numbers": {"ok": true, "before_count": 24, "after_count": 24,
              "missing": [], "added": []},
  "units": {...}, "citations": {...}, "figure_table_refs": {...},
  "negation_modal": {"ok": true, "negation_before": 8, "negation_after": 5,
                     "negation_delta": -3, "removed_negations": [...],
                     "justified": [...], "polarity_flips": [],
                     "strength_upgrade": [], "strength_downgrade": []},
  "causal_scope": {"ok": true, "causal_before": 0, "causal_after": 0,
                   "correlation_before": 4, "correlation_after": 3,
                   "causal_upgrade_edits": [], "scope_removed": []},
  "length": {"ok": true, "ratio": 0.83, "before_chars": 659,
             "after_chars": 547, "min_ratio": 0.75, "max_ratio": 1.05},
  "edits_traceable": {"ok": true, "checked": 6, "bad": [], "overlapping": []},
  "revision_consistency": {"ok": true, "apply_problems": [], "note": "…"},
  "issues": [], "warnings": [], "all_pass": true
}
```

`all_pass` 只由硬校验决定；warning 不倒扣状态，但要在 `uncertainties` 或说明里交代。
