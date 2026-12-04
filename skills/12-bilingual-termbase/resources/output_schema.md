# 输出字段说明

所有 JSON 为 UTF-8，字段名英文，正文中文。`terms.json` / `terms.csv` 同内容；CSV 中列表字段用 `;` 连接，列顺序如下。

## 1. result.json

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `status` | string | `success` / `partial` / `cannot_determine` / `refused` |
| `status_reason` | string | 一句话说明状态依据 |
| `case_id` | string | 原样使用输入中的 `case_id` |
| `case_type` | string | `c01_audit` / `c02_build` / `c03_maintain` |
| `domain` | string | 申报领域或子方向 |
| `scope` | string | 适用范围（可为空） |
| `summary` | string | 与 `status_reason` 同义的人读摘要 |
| `quantity_target` | int/null | 输入声明的数量目标 |
| `topics` | array | `{topic, covered, term_ids}`，C02 的主题覆盖 |
| `core_terms` | array | C02 每个主题选 1 条的代表词 ID，数量不超过目标 |
| `library_note` | string | 旧表性质说明（如“情景模拟旧表，非真实选手成果”） |
| `provenance_note` | string | 来源链说明（材料性质、证据条数、是否真实文献） |
| `terms` | array | 术语主表，见第 2 节 |
| `candidates` | array | 待补证表，见第 3 节 |
| `issues` | array | 旧表问题清单，见第 4 节 |
| `changes` | array | 修改记录，见第 5 节 |
| `style_rules` | string | 指向 `style_rules.md` |
| `sources` | array | 来源索引，见第 6 节 |
| `evidence` | array | 证据表，见第 7 节 |
| `uncertainty` | array | `{item, why, next}`，降级时必填 |
| `change_log` | array | 运行步骤 `{at, action, detail}` |
| `requests_handled` | array | 仅 C03 出现：`{request_id, kind, request, note}`，逐项说明 6 类请求处理结果 |
| `run` | object | `input_dir` / `output_dir` / `blocks` / `lexicon_entries` / `network` / `seconds` |
| `EXAMPLE` | bool | 仅示例结果出现；正式产出不得带此键 |

## 2. terms[] / terms.csv

| 列 | 含义 | 约束 |
| --- | --- | --- |
| `term_id` | 稳定 ID | 同一概念跨版本不变；合并时保留主 ID |
| `zh` | 中文术语 | 非空 |
| `en` | 英文术语 | 非空 |
| `abbr` | 缩写 | 无则空 |
| `domain` | 领域/子方向 | 非空 |
| `definition` | 一句话定义 | 自述，≤40 字为宜，≤120 字硬上限 |
| `definition_basis` | 定义来源 | `lexicon_prior` / `source_quote` / `not_reported` |
| `boundary` | 使用边界 | 与近义术语的分工 |
| `variants` | 可接受写法 | 不含错译 |
| `wrong` | 明确错译 | 与 `variants` 不重叠 |
| `wrong_reason` | 错译原因 | 用一句话说明概念/尺度/语序/范围错位，不写“错误”两字了事 |
| `evidence_ids` | 证据 ID | 至少一条 |
| `source` | 文献标题 + 位置 | 如 `标题（2024） · p.1 §2 ¶1` |
| `confidence` | `high` / `medium` / `low` | 单语证据不得为 high（标准译名除外） |
| `mapping_basis` | 中英对应依据 | `parallel_quote` / `same_source_bilingual` / `standard_prior` / `one_side_lexicon` |
| `review_status` | 学术核验状态（与收录状态分开） | `unreviewed`（默认，整理者已收录但未学术核验）/ `reviewed` / `disputed` |
| `status` | 条目状态 | `collected` / `deferred` |
| `note` | 备注 | 存疑说明 |

## 3. candidates[] / pending.json

| 字段 | 说明 |
| --- | --- |
| `candidate_id` | 待补证 ID（`P-...`） |
| `zh` / `en` / `abbr` / `domain` | 同主表 |
| `definition` / `boundary` / `variants` / `wrong` / `wrong_reason` | 已知部分，可空 |
| `evidence` / `evidence_ids` | 已有证据，可为空 |
| `confidence` | 固定 `low` |
| `status` | 固定 `pending` |
| `reason` | `no_evidence` / `missing_term_field` / `not_in_lexicon_and_no_definition` / `evidence_not_verified` / `no_evidence_in_materials` / `concept_mismatch` / `access_failed` |
| `note` | 人读说明 |

## 4. issues[]

| 字段 | 说明 |
| --- | --- |
| `issue_id` | `I001` 起 |
| `type` | `concept_mismatch` / `duplicate_term` / `missing_term_field` / `missing_evidence` / `missing_evidence_quote` / `dangling_evidence` / `unverifiable_quote` / `definition_missing` / `definition_too_long` / `boundary_missing` / `variant_conflict` / `not_in_lexicon` |
| `severity` | `critical` / `major` / `minor` / `info` |
| `location` | `{row_id, field, quote, locator}` |
| `problem` | 问题描述 |
| `fix` | 可直接执行的修正文本 |
| `basis` | 判定依据（词表 ID、错译表、旧表行号） |

## 5. changes[]

| 字段 | 说明 |
| --- | --- |
| `change_id` | `CH001` 起 |
| `term_id` | 受影响条目；来源别名类可为空 |
| `op` | `replace` / `fill` / `merge` / `add` / `promote` / `source_alias` / `delete` |
| `field` | `en` / `zh` / `definition` / `boundary` / `row` / `term` / `source_id` / `status` |
| `before` / `after` | 修改前后值；合并时 `after` 为 `merged_into:<ID>`；删除时 `before` 为整行快照、`after` 为 `null` |
| `reason` | 修改原因 |
| `basis` | 依据（请求 ID、词表 ID、原文位置） |

## 6. sources[]

`source_id` / `title` / `authors` / `year` / `venue` / `doi` / `url` / `file` / `access` / `read_status` / `read_scope` / `sha256` / `license` / `version` / `note` / `aliases`（可选，同一论文被归并的入口 ID）。`sha256` 优先取来源清单声明值，缺省时按 `file` 计算。`access` 取值 `read` / `unread` / `missing` / `access_failed`；`read_scope` 说明读到的是来源卡摘录还是材料正文。

## 7. evidence[]

`evidence_id` / `term_ids` / `candidate_ids`（可选，仅待补证证据）/ `source_id` / `source_title` / `file` / `page` / `section` / `para` / `locator` / `quote` / `kind` / `read_scope`。`quote` 必须逐字可回查，`locator` 至少含页码、章节或段号之一。
