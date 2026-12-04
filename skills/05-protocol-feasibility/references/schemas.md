# 输入输出 Schema

字段名以实际 `case.json` 为准；本文件定义**本 Skill 自己的中间件与输出**，不假设输入字段名。

## 一、case_index.json（parse_case.py 产出）

```json
{
  "case_id": "…",
  "case_path": "/input/case.json",
  "task_path": "/input/task.md",
  "top_keys": [{"key": "plans", "type": "list", "size": 3}],
  "output_contract": ["plans", "arithmetic", "risks"],
  "plans_path": "plans",
  "plans_how": "explicit-key | explicit-map | scan | none",
  "plan_count": 3,
  "plans": [
    {"plan_id": "v1", "path": "plans[0]", "summary": "…", "raw": {…},
     "text": "…", "text_path": "/app/work/texts/v1.txt",
     "steps_count": 5, "numbers": [{"path": "plans[0].sample_size", "value": "40", "unit": "", "kind": "count"}]}
  ],
  "all_numbers": [ … ],
  "contract_numbers": [ … ],
  "domains": [{"name": "incubation_temp_c", "min": "35", "max": "39", "step": "1",
               "unit": "C", "allowed_values": [], "source": "…", "path": "parameter_domains[0]"}],
  "input_files": [{"path": "/input/x.pdf", "rel": "x.pdf", "bytes": 123}],
  "warnings": ["…"],
  "stats": {"numbers": 73, "contract_numbers": 14, "domains": 3, "text_chars": 5000}
}
```

`numbers[].kind`：`money | time | count | param | other`，由字段路径与单位推断，仅用于提示，不当作事实。

## 二、fill.json（模型写、build_result.py 读）

```json
{
  "case_id": "…",
  "input_fields_seen": ["plans", "contracts", "parameter_domains"],
  "plans": [
    {"plan_id": "v1", "verdict_hint": "conditional",
     "constraints": [{"facet": "…", "state": "met|violated|not_stated|conflict",
                      "evidence": "…", "location": "plans[0].…",
                      "judgement": "…", "fix": "…"}]}
  ],
  "arithmetic_spec": [
    {"id": "A1", "label": "…", "op": "add|sub|mul|div|ceil_div|pct|max|min",
     "args": [{"value": "…", "unit": "…", "source": "plans[0].sample_size"},
              {"ref": "A0"}],
     "unit": "CNY", "compare": {"op": "<=", "value": "6000", "source": "contracts.budget_cny"}}
  ],
  "risks": [{"risk": "…", "trigger": "…", "mitigation": "…", "residual": "…"}],
  "confirmations": [{"item": "…", "required": true, "status": "…", "action": "…"}],
  "missing_info": [{"item": "…", "why": "…", "impact": "…", "how_to_resolve": "…"}],
  "version_diff": [{"item": "…", "change": "…", "impact_facet": "…", "evidence": "…"}],
  "uncertainties": [{"item": "…", "why": "…", "next": "…"}],
  "status_reason": "…"
}
```

约束 facet 必须用固定 key：`assumptions_variables`、`control_groups`、`equipment_materials`、`time_cost`、`parameter_range`、`risk_handling`、`ethics_safety`。
缺项由脚本补 `not_stated` 并标 `auto_filled=true`；自检会 fail，必须补。

## 三、result.json（最终产物）

顶层字段：`case_id`、`status`、`status_reason`、`plans`、`arithmetic`、`resource_status`、`risks`、`confirmations`、`missing_info`、`version_diff`、`uncertainties`、`evidence`、`checks`、`constraint_matrix`、`score_rubric`、`provenance`、`change_log`、`contract_gaps`、`output_contract_coverage`。
同时提供 `result` 子对象镜像主要字段，兼容 `result` 包装式契约。

### plans[] 单元

```json
{
  "plan_id": "v1",
  "verdict": "feasible|conditional|infeasible",
  "verdict_reason": "…",
  "score": 18.6,
  "score_basis": {"formula": "…", "parts": [...], "weighted_score": 51.6,
                  "penalty": 33.0, "penalty_rows": [...]},
  "model_verdict_hint": "…",
  "constraints": [
    {"facet": "…", "label": "…", "state": "…", "evidence": "…", "location": "…",
     "judgement": "…", "fix": "…", "auto_filled": false,
     "evidence_check": {"status": "exact|field|near|declared_gap|missing", "ratio": 1.0,
                        "path": "plans[0].…", "detail": "…"}}
  ],
  "conditions": ["…"],
  "auto_checks": [{"id": "AUTO-BUDGET-v1", "kind": "budget", "facet": "equipment_materials",
                   "expression": "…", "result": "…", "unit": "CNY", "passed": true,
                   "operands": [{"name": "…", "value": "…", "source": "…", "verified": "verified"}]}],
  "domain_audit": [{"parameter": "…", "status": "ok|out_of_range|off_grid|not_stated",
                    "path": "plans[0].…", "value": "…", "detail": "…"}],
  "auto_enforced": [{"facet": "…", "from": "met", "by": "AUTO-BUDGET-v1"}]
}
```

### arithmetic[] 单元

```json
{
  "id": "A1",
  "label": "v1 总成本",
  "op": "mul",
  "expression": "2 plate × 2100 CNY/plate = 4200 CNY",
  "operands": [{"value": "2", "unit": "plate", "source": "plans[0].plates",
                "source_value": "2", "verified": "verified"}],
  "result": "4200",
  "unit": "CNY",
  "unit_check": {"status": "consistent", "detail": "单位未发现冲突"},
  "ok": true,
  "compare": {"op": "<=", "limit": "6000", "passed": true,
              "limit_source": {"source": "contracts.budget_cny", "value": "6000", "verified": "verified"}}
}
```

`ok=true` 只表示「算术成立且操作数来源可回验」；`compare.passed=false` 是审查发现（超预算/超期），由 `constraints` 的 `violated` 表达。

`op=power_n` 用 args `[delta, sd, alpha, power, k]` 反推每组所需 n（双侧、Bonferroni 校正）；仍要求每个操作数带 `source`。`add/sub/max/min` 会检查操作数单位一致，`pct` 要求结果单位为 `%`，冲突写入 `unit_check` 并令该条 `ok=false`。

### checks 固定键

`seven_facets_each_plan`、`no_auto_filled_constraints`、`arithmetic_nonempty`、`arithmetic_all_operands_sourced`、`arithmetic_all_ok`、`evidence_quotes_verified`、`missing_info_covers_not_stated`、`missing_info_items_sourced`、`version_diff_nonempty`、`risks_at_least_3`、`confirmations_have_required`、`every_plan_has_verdict`、`output_contract_covered`。

## 四、output_contract 字段别名

| 契约里可能写 | 本 Skill 字段 |
|---|---|
| `plans` / `candidate_plans` / `plan_versions` / `versions` | `plans` |
| `arithmetic` / `calculations` / `calc` | `arithmetic` |
| `risks` / `risk_register` | `risks` |
| `confirmations` / `confirmation` | `confirmations` |
| `missing_info` / `gaps` / `missing_information` | `missing_info` |
| `version_diff` / `version_differences` | `version_diff` |
| `uncertainties` / `uncertainty` | `uncertainties` |
| `checks` / `self_check` | `checks` |

未识别的字段写 `null` 并进 `contract_gaps`，不臆造。

## 五、单位与数值约定

- 金额统一用 `CNY` 标注；多币种不直接相加，换算必须显式给汇率来源。
- 时长统一折算为 `day`（小时→天需除以 24 并保留 2 位小数）。
- 浓度/体积保留原单位，不静默换算；换算在 `arithmetic.args` 里显式乘系数。
- Decimal 不接受科学计数法以外的隐式浮点；`value` 一律写字符串。
