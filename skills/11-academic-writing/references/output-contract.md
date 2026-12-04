# 输出契约

平台把产物从 `/app/output/result.json` 读取。契约可能写在 `case.json` 的 `output_contract`，也可能只给字段清单；本 Skill 逐字镜像，不假设固定 schema。

## 1. 必备结构

```json
{
  "case_id": "…",
  "status": "success|partial|cannot_determine|refused",
  "status_reason": "…",
  "task": "原始 task.md 文本（契约要求 task 时可直接取）",
  "result": {
    "manuscript": {},
    "argument_map": [],
    "evidence": [],
    "fact_check": {},
    "limitations": []
  },
  "uncertainties": [],
  "checks": {},
  "contract_coverage": {"declared": [], "mapped": {}, "missing": []},
  "output_contract": {"<原字段名>": "<值>"},
  "provenance": {},
  "EXAMPLE": true
}
```

`manuscript`、`argument_map`、`evidence`、`fact_check`、`limitations` 同时出现在顶层与 `result` 内，兼容两种读取方式。`checks` 只放布尔值；计数放 `counts`，避免“全 true”判断被整数干扰。

## 2. manuscript

```json
{
  "title": "…",
  "abstract": "…",
  "sections": [{"heading": "1 引言", "paragraphs": ["…"]}],
  "figures": [{"id": "Fig. 1", "caption": "…", "source": "figure.md:3"}],
  "tables": [{"id": "Table 1", "caption": "…"}],
  "references": [{"id": "1", "authors": "…", "year": "2020", "title": "…", "journal": "…"}],
  "limitations": ["…"]
}
```

- `sections` 至少 3 节，标题与正文非空。
- `figures/tables` 只放材料真实存在或任务要求自行生成的图表；`id` 与正文引用一致。
- `references` 的 `id` 不带方括号；正文写 `[1]`。没有 DOI 就不要写 DOI。

## 3. argument_map / evidence / fact_check

- `argument_map[]`：`claim_id / claim / section / status / support`，`status ∈ {supported, weak, unsupported}`。
- `evidence[]`：`claim / value / location / quote`，可选 `derived / inputs`。
- `fact_check`：`draft_check.check()` 的完整返回，含 `checks / issues / counts / all_pass`。

## 4. 四种状态

| status | 何时用 | 关键约束 |
|---|---|---|
| `success` | 结构完整、事实核验全过、契约字段全映射 | 至少 3 节、有标题摘要、`all_pass=true` |
| `partial` | 有稿件但存在 major/critical issue，或契约字段缺失 | `status_reason` 列明 issue 数与缺失字段 |
| `cannot_determine` | 没有材料、没有稿件、或关键输入不足以成稿 | 保留索引/骨架，不臆造正文 |
| `refused` | 请求本身不合规（如要求编造数据/文献、冒充真实研究） | 简短说明拒绝原因，给出合规替代；由 `work/refusal.json` 的 `reason` 触发 |

`success` 与 `partial` 不允许同时成立；`assemble.py` 在契约 missing、fact_check 未全过、结构不完整时自动降级为 `partial`。

## 5. 字段别名与点路径

契约字段可能叫 `article`、`paper`、`sections`、`title`、`references`、`claims`。`assemble.py` 的 `ALIASES` 负责映射：

| 契约字段 | 内部路径 |
|---|---|
| `manuscript/article/paper` | `manuscript` |
| `title/abstract/sections/figures/tables/references` | `manuscript.<同名>` |
| `argument_map/claims` | `argument_map` |
| `evidence/sources` | `evidence` |
| `text/final_text/manuscript_text/paper_text/article_text` | `manuscript_text`（Markdown 全文） |
| `fact_check` | `fact_check` |
| `limitations/uncertainties` | 同名 |
| `status/status_reason/case_id` | 同名 |

点路径逐段解析 dict/list；解析不到写 `null` 并记入 `contract_coverage.missing`，同时把状态降为 `partial`。

## 6. 不可协商项

- 不编造数值、文献、DOI、页码、伦理批号。
- 不把“计划做”写成“已完成”；时态守卫会抓 `将/拟/计划/预计/有望/will`。
- 不把示例产物冒充正式结果：示例必须 `EXAMPLE: true`，正文标题/文献里也标 EXAMPLE。
- 不覆盖 `case_id`：从 `manuscript`、`case`、`materials` 依次取，取不到写 `unknown` 并降级。
- 不删除 `uncertainties`：材料缺项、合成示例、未验证条目都要留痕。
