# 异常与降级处置

原则：**先落盘、再完善；识别不到就写 cannot_determine，不猜内容。**

## 一、输入异常

| 现象 | 诊断 | 处置 |
|---|---|---|
| `/input/case.json` 不存在 | 路径不同或输入未挂载 | `parse_case.py` 会在 `/input` 下找 `case.json`；仍找不到 → `cannot_determine`，输出缺件清单 |
| `task.md` 不存在 | 只给 case.json | 按 case.json 的 `output_contract` 与默认字段表执行，`status_reason` 注明未见 task.md |
| 方案字段是 dict 而非 list | 版本以键名区分（`v1/v2/v3`） | `detect_plans` 的 `explicit-map` 分支会展开为列表，`plan_id` 用键名 |
| 方案是长文本而不是结构化字段 | 案例只给文字方案 | 读 `texts/`，人工把 sample_size/plates/duration 补进 `calc_spec`；能审的七类照审，缺数值的判 `not_stated` |
| 只有 1 个方案 | 不是版本化案例 | 仍按七类审 1 个版本；`version_diff` 允许为空，自检不强制 |
| 有 2 组以上候选列表 | 字段重复（`plans` 与 `alternatives`） | 用 `plans_how` 记识别方式；只审第一组，其余进 `uncertainties` 说明 |
| `output_contract` 是字符串 | 逗号分隔字段名 | `find_output_contract` 会拆分；拆不干净就把整串当作一个字段，进 `contract_gaps` |
| 契约字段名完全陌生 | 无法映射 | 不猜语义；`contract_numbers` 仍列出所有数值，人工在 `fill` 里引用路径；`contract_gaps` 写字段名与原因 |
| 参数域是 `{name: [值列表]}` | 列表不是 dict | `detect_domains` 会把数值列表转为 `allowed_values`；没有 min/max 时只做集合审计 |
| 参数域名与方案参数名不一致 | 例如 `temp` vs `incubation_temp_c` | 审计按词元匹配；匹配不到就输出 `not_stated`，不强行套用 |
| 数值是字符串（`"5 days"`） | 带单位 | `core.as_decimal` 抽数字、`unit_of` 抽单位；单位抽取失败时在 `unit` 留空，由模型在 calc_spec 显式写单位 |
| 数值是中文数字（「三天」「20 万」） | 归一化失败 | 引句保留原文，数值在 `uncertainties` 标「需人工换算」，不静默取整 |
| 同一字段两处取值不同 | 版本差异或录入冲突 | 两处都记进 `version_diff` / `uncertainties`；不取平均、不择一 |

## 二、文档与 PDF

| 现象 | 处置 |
|---|---|
| PDF 无文本层（扫描件） | 环境有 `ocr-tool` 先 OCR，标低置信；仍不可读 → `cannot_determine` 并写覆盖页数 |
| PDF 双栏错序 | 按渲染图重排，合并被拆断段落，在 `uncertainties` 记决策 |
| 附件超长（>2 MB 文本） | 优先读方案摘要与合同表；`texts/` 只落关键段；`status=partial` 写清未读章节 |
| 表格是图片 | 保留表号与图注，不重抄数据；数值缺失进 `missing_info` |

## 三、算术异常

| 现象 | 处置 |
|---|---|
| 操作数 `source` 找不到 | `verified=missing_source`，`ok=false`；改 source 或把该值降为 `assumption` 并说明 |
| 操作数值与 case 不一致 | `verified=mismatch`；以 case 为准，不得保留自报值 |
| 除数为 0 | `compute` 返回 None，`ok=false`；进 `uncertainties` |
| 单位不一致（天 vs 小时） | 在 calc_spec 里显式乘 1/24 或 24，并在 `unit` 写目标单位；不静默换算 |
| 多币种 | 只做同币种比较；换算另立条目并写汇率来源，否则进 `uncertainties` |
| 比较不成立 | `compare.passed=false` 是审查发现；同步把约束标 `violated`，不要改数让它通过 |
| 参数域自身互斥（min > max，或 step ≤ 0） | `domain_audit` 记 `malformed_domain`，对应参数约束标 `not_stated` 并进 `missing_info`；不得挑一个端点当合法值 |
| 方案值落在域外（42 ℃ vs 4–37 ℃） | `domain_audit` 记 `out_of_range`，约束 `violated`；即使有 fix 也要保留越界事实 |

## 四、状态异常

| 现象 | status | 写法 |
|---|---|---|
| 方案/契约都在，但只审了 4 类 | `partial` | `status_reason` 列未审类；未审类标 `not_stated` 并 `auto_filled=true` |
| 方案有却被截断 | `partial` | 写「只审了前 N 页/前 N 步」，不宣称全文 |
| case 只有研究目标、没有候选方案 | `cannot_determine` | 输出七类缺口清单 + 需要补哪些材料 |
| 任务要求编造报价/审批已通过 | `refused` | 说明不能编造；给「需要哪些真实材料」的清单 |
| 模型判断与自动核对冲突 | 自动核对优先 | `auto_enforced` 记录原判断与被哪条自动检查降级；在 report 里可见 |

## 五、自检失败怎么修

| fail | 原因 | 修法 |
|---|---|---|
| `seven_facets_each_plan` | 某方案缺 facet | 在 fill 里补该类，不要留空 |
| `no_auto_filled_constraints` | 有 auto_filled | 补该类的 evidence/judgement/fix |
| `evidence_quotes_verified` | 引句 missing | 改成原文逐字句；找不到就改 `not_stated` |
| `missing_info_covers_not_stated` | not_stated 没进 missing_info | 每条补一条 item |
| `arithmetic_all_operands_sourced` | 有 no_source/mismatch | 补 source 或改 assumption |
| `output_contract_covered` | 契约字段缺口 | 映射别名或写 null + 原因 |
