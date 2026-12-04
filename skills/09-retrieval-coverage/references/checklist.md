# 执行与交付检查清单

按顺序勾。任何一项不成立，先修再交。

## A. 运行前

- [ ] 已读 `/input/task.md`，知道案例要评什么。
- [ ] 已读 `/input/case.json`，记下 `case_id` 与 `output_contract.required_fields` / `required_files`。
- [ ] 输入里有参考集（没有就准备写 `cannot_determine`，不编分母）。
- [ ] 输入里有检索式或响应（没有就准备写 `refused` 或 `cannot_determine`）。
- [ ] 没有把 `task.md` / `README` 当文献节点。
- [ ] 没有把“报告命中数”当作“已核验记录数”。

## B. 运行

- [ ] `python3 scripts/run.py --input /input --out /app/output` 退出码 0。
- [ ] `/app/output/result.json` 存在且能解析。
- [ ] `result.json` 的 `case_id` 非空。
- [ ] `status` 是四态之一；`status_reason` 能看懂。
- [ ] 7 个派生文件存在：`coverage-report.md`、`gap-report.md`、`matrix.md`、`graph.md`、`records.csv`、`omissions.csv`、`run.json`。
- [ ] 运行耗时在预算内（通常数秒；大输入按记录数线性增长）。

## C. 结果自洽

- [ ] `queries` 每条有 `id` / `query_string` / `source` / `executed`；未执行有 `executed_note`。
- [ ] `records` 的 `record_id` 唯一；每条有 `source_log` 与 `reason`。
- [ ] `coverage.seed_set` 非空（`success` / `partial` 时）；`ref_id` 唯一。
- [ ] `coverage.omissions` 与 `seed_set` 的 `ref_id` 集合完全一致。
- [ ] 每条 miss 都有 `miss_type` ∈ 五类与 `miss_cause`。
- [ ] 覆盖率 `numerator ≤ denominator`；`value` 与分子/分母一致；分母 0 时 `value=null`。
- [ ] `strict` 口径同时给出；`wilson_95ci` 合法。
- [ ] `matrix.cells` 行数 = 检索式数；`reported_hits` 与 `bound_records` 分开。
- [ ] 每条 gap 有 `type` / `cause` / `detail` / `actionable` / 至少一条 `type=quote` 的 `anchor + quote`；派生统计放 `type=derived` + `evidence_note`，不带 `quote`。
- [ ] 每条 gap 有非空 `planned_query` 与 `rewrite.strategy`，`rewrite.planned_query` 与之一致，`rewrite.executed=false`；`checks.every_gap_has_planned_query=true`。
- [ ] `result.json` 不超过 500KB；示例扩到 50 条参考/40 条记录后约 150KB，仍避免把内部规范化字段重复输出。
- [ ] `citation_graph` 边端点都在节点集中；分量规模之和 = 节点数。
- [ ] `iterations` 轮次连续；`coverage_after` 不下降；`marginal_gain` 非负。
- [ ] `quality.records` 与 `records` 数量一致；`verification` ∈ `verified` / `unverified` / `conflict`。
- [ ] `checks` 中布尔断言全为 true。
- [ ] `status=success` 时没有 `unexplained`、`source_not_queried`、未执行检索式、`needs_review`。
- [ ] `status=partial` 时 `uncertainties` 非空，且至少一条说明“还需要人工确认什么”。

## D. 防伪

- [ ] 没有编造 DOI、标题、作者、年份、命中数。
- [ ] 没有把未执行的补检式写成已执行。
- [ ] 没有把 `needs_review` 算进分子。
- [ ] 没有用检索结果反推分母。
- [ ] 没有宣称“数据库全量覆盖”或“实时最新”。
- [ ] 示例结果带 `EXAMPLE: true`，没有被当作正式案例结果提交。

## E. 交付

- [ ] `python3 scripts/selfcheck.py --result examples/example_result.json` 退出码 0。
- [ ] `python3 scripts/selfcheck.py --result /app/output/result.json --dir /app/output` 退出码 0。
- [ ] `README.md` 写了安装、调用、输入输出、限制、自查、复用。
- [ ] `NOTES.md` 写了自测命令、输出、覆盖分支、已知风险。
- [ ] `GITHUB_URL.txt` 第一行是可匿名访问的仓库本题目录链接（不是 `REPO_URL_PENDING`）。
- [ ] 资源文件 ≤50 个、单文件 ≤500KB、合计 ≤2MB、无符号链接。
- [ ] 没有把本机绝对路径写进运行依赖。
- [ ] 没有复制他人 Skill 原文；方法与实现为本作品自己的。

## F. 三条红线

1. 分母必须来自参考集，不能来自检索结果。
2. 缺口必须有原文锚点，不能只写“覆盖不足”。
3. 补检必须诚实：没跑就说没跑，0 增益就写 0。

