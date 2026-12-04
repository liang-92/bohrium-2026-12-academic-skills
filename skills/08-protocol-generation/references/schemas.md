# 数据结构与字段

## 1. `case.json` 常见形态

```json
{
  "case_id": "EX-08-...",
  "goal": "研究目标",
  "materials": {"strain": "...", "reader": "...", "incubator": "..."},
  "constraints": {"budget_cny": 5000, "deadline_days": 30, "flasks": 36},
  "parameter_domains": [
    {"name": "light_intensity", "min": 50, "max": 200, "step": 25, "unit": "µmol m^-2 s^-1"}
  ],
  "output_contract": ["case_id", "status", "plan", "rationale", "..."],
  "sources": [{"source_id": "S1", "citation": "...", "note": "..."}],
  "plans": [
    {"plan_id": "v1", "hypothesis": "...", "variables": {}, "groups": [], "steps": [],
     "parameters": [], "resources": [], "readout": {}}
  ]
}
```

别名：

| 语义 | 可用键 |
|---|---|
| 案例 id | `case_id` / `id` / `challenge_id` |
| 目标 | `goal` / `objective` / `aim` / `research_question` |
| 候选版本 | `plans` / `candidate_plans` / `candidates` / `versions` / `arms` |
| 参数域 | `parameter_domains` / `domains` / `parameter_ranges` |
| 输出契约 | `output_contract` / `required_fields` / `result_contract` |
| 来源 | `sources` / `references` / `literature` |

识别不到时 `parse_case.py` 输出 WARN，不静默猜测。

## 2. `case_index.json`

由 `parse_case.py` 产出，模型主要读 `case_brief.md`，脚本读 index。

```json
{
  "case_id": "...", "case_path": "...", "goal": "...",
  "output_contract": ["..."],
  "plans_path": "plans", "plans_how": "top-level candidate list",
  "plans": [{"plan_id": "...", "path": "plans[0]", "summary": "...", "raw": {},
             "text_path": "texts/v1.txt", "elements": {"hypothesis": true},
             "numbers": [{"path": "plans[0].groups[0].n", "value": 6, "unit": ""}]}],
  "domains": [{"name": "...", "min": 50, "max": 200, "step": 25, "unit": "...", "path": "parameter_domains[0]"}],
  "contract_numbers": [{"path": "constraints.budget_cny", "value": 5000, "kind": "constraint"}],
  "warnings": ["..."]
}
```

## 3. `plan_skeleton.json`

```json
{
  "case_id": "...",
  "goal": "...",
  "base_plan_id": "v3",
  "base_reason": "六要素覆盖最全（7/7）；同分取版本号最大者。不代表科学最优。",
  "plan": {"hypothesis": "...", "variables": {...}, "groups": [], "steps": [],
           "parameters": [], "resources": [], "readout": {}},
  "domain_candidates": [{"name": "light_intensity", "min": 50, "max": 200}],
  "missing": ["steps"],
  "detail_gaps": ["variables.controls: 未列该角色变量", "parameters.light_intensity: 缺取值依据"],
  "candidates": [{"plan_id": "v1", "completeness": "4/7", "missing_elements": ["..."], "gaps": ["..."]}]
}
```

`missing` 是整项缺失，`detail_gaps` 是细缺口。两者都要处理：能补则补，不能补进 `missing_info`。

## 4. `power_spec.json`

```json
{
  "design": "k_group",
  "k": 4,
  "delta": 0.35,
  "sd": 0.12,
  "alpha": 0.05,
  "power": 0.8,
  "seed": 20261204,
  "min_n": 3,
  "n_per_group": null
}
```

字段：

| design | 必填 | 含义 |
|---|---|---|
| `two_sample` | `delta`,`sd` | 两组独立，Δ=均值差，σ=组内 SD |
| `paired` | `delta`,`sd_diff` | 配对，Δ=差值均值，σ_diff=差值 SD |
| `proportion` | `p1`,`p2` | 两组比例 |
| `k_group` | `k`,`delta`,`sd` | 多组，Δ=预期最大组间差；Bonferroni 校正 |

可选：`alpha`（默认 0.05）、`power`（0.8）、`seed`（固定）、`min_n`（默认 2）、`n_per_group`（给定 n 只算功效）。

## 5. `fill.json` 模板

```json
{
  "case_id": "...",
  "design_type": "two_group_parallel",
  "base_plan_id": "v3",
  "changes_from_base": ["改了什么，为什么"],
  "plan": {
    "hypothesis": "X 升高 Y，组间差异≥阈值",
    "variables": {
      "independent": [{"name": "X", "definition": "操作定义", "measurement": "怎么测", "unit": "单位"}],
      "dependent": [{"name": "Y", "definition": "操作定义", "measurement": "怎么测", "unit": "单位"}],
      "controls": [{"name": "对照", "definition": "操作定义", "measurement": "怎么测", "unit": "类别"}],
      "confounders": [{"name": "批次", "definition": "操作定义", "measurement": "怎么记", "unit": "批次"}]
    },
    "groups": [
      {"group_id": "G1", "name": "对照", "treatment": "空白/溶剂", "control_type": "阴性对照",
       "controls_for": "批次", "purpose": "排除批次差异", "n": 6},
      {"group_id": "G2", "name": "处理", "treatment": "X=...", "control_type": "处理", "purpose": "...", "n": 6}
    ],
    "steps": [
      {"step_id": "S1", "action": "做什么", "duration": "2 h",
       "parameters": {"temperature": 25}, "output": "产出"}
    ],
    "parameters": [
      {"name": "temperature", "value": 25, "unit": "°C", "basis": "device_manual", "source": "设备手册 P12"}
    ],
    "resources": [
      {"item": "摇瓶", "spec": "250 mL 硼硅玻璃", "quantity": 30, "unit": "个", "source": "库存"}
    ],
    "readout": {
      "primary_metric": "Y", "unit": "单位",
      "stat_method": "单因素 ANOVA + Tukey HSD，α=0.05",
      "success_criterion": "处理组比对照高≥Δ，p<0.05，CV≤15%",
      "failure_criterion": "污染或 CV>20% 整批作废",
      "sample_size_basis": "power.py: design=..., Δ=..., σ=..., α=..., power=... → n=..."
    },
    "ethics_status": "未提交 / 审批中 / 已批准（批件号 IRB-...）/ 不适用（理由）"
  },
  "rationale": [
    {"choice": "为什么这样设计", "basis_type": "literature", "source": "source:S1",
     "evidence": "原文引句（可选，会被逐字回验）", "reason": "推理"}
  ],
  "risks": [
    {"risk": "...", "likelihood": "中", "impact": "...", "mitigation": "...", "residual": "..."}
  ],
  "optimizations": [
    {"change": "每组 n 4→6", "why": "功效不足", "expected_gain": "功效 0.62→0.88（+0.26）", "cost": "+8 瓶，+128 元"}
  ],
  "missing_info": [{"item": "...", "why": "...", "impact": "..."}],
  "confirmations": [{"item": "设备排期", "why": "...", "blocking": true, "owner": "..."}],
  "uncertainties": [{"uncertainty": "σ=0.12 来自假设", "impact": "...", "resolution": "预实验复核"}]
}
```

## 6. `result.json`

`assemble.py` 在 fill 基础上增加：

```json
{
  "status": "success|partial|cannot_determine|refused",
  "status_reason": "...",
  "candidate_versions": [{"plan_id": "v1", "completeness": "4/7", "missing_elements": ["..."]}],
  "power_analysis": {"design": "k_group", "n_per_group": 6, "n_total": 24,
                     "achieved_power": 0.88, "power_target": 0.8, "sufficient": true},
  "checks": {
    "elements": {"hypothesis": true, "variables": true, "groups": true, "steps": true,
                 "parameters": true, "resources": true, "readout": true},
    "plan_gaps": [],
    "consistency_checks": {"groups_has_control": true},
    "consistency_failures": [],
    "evidence": {"exact": 3, "near": 0, "missing": 0, "not_provided": 5},
    "resource_math": [{"item": "摇瓶", "quantity": "30", "need": "24", "status": "ok"}],
    "contract_coverage": {"ratio": 1.0, "missing": []}
  },
  "contract_coverage": {"expected": 11, "present": 11, "ratio": 1.0, "missing": []},
  "provenance": {"case": "...", "fill": "fill.json", "power": "power.json"}
}
```

失败项必须原样保留在 `checks.consistency_failures`，不得为了 `success` 删掉。

## 7. 单位约定

- 浓度：`mM`、`µM`、`mg/mL`、`%`；
- 体积：`µL`、`mL`、`L`；
- 时间：`min`、`h`、`d`；
- 光照：`µmol m^-2 s^-1`；
- 离心：`×g`（不写 rpm 当离心力）；
- OD：`OD600`、`OD680`；
- 统计：`p` 值、`α`、`power`、`CV%`。

同一参数在步骤、parameters、readout 中单位必须一致；换算要写换算依据。
