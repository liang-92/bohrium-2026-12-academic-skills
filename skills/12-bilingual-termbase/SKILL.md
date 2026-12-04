---
name: bilingual-termbase
description: 专业领域中英术语库建设与维护 Skill：从离线文献与来源卡中抽取候选术语，逐条核对中英概念对应、原文用法与位置，产出带稳定 ID、一句话定义、使用边界、别名、错译辨析和证据 ID 的术语表与待补证表；支持旧表审核（C01）与按变更请求维护（C03）。适用于“建术语库”“中英术语表”“术语核对”“旧表补证”“术语维护”“专业术语翻译统一”等请求；不适用于没有原文证据却要求补写译名、页码或引文的场景。
---

# 专业领域中英术语库建设（bilingual-termbase）

## 0. 适用范围

**适用**：有一个明确学科方向（本包以“多孔材料的气体吸附与孔结构表征”为参考领域），材料以离线文献、来源卡、旧术语表或变更请求的形式给出，需要产出可回查、可维护的中英术语表。

**不适用**：没有原文材料却要求“补全”术语、译名或引文；要求联网检索才能完成的建表；纯文学翻译；只做排版润色。

**领域替换**：换领域时替换 `resources/lexicon.csv` 与 `resources/misconceptions.csv`，保留 `input.json → terms/pending/evidence/changes` 的业务结构。不要用别的领域的词表硬套。

## 1. 输入与运行时路径

| 位置 | 内容 |
| --- | --- |
| `cases/C0X/input.json`（兼容 `environment/cases/C0X/`）或 `/input/input.json` | 案例入口：`case_id`、`case_type`、`domain`、`quantity_target`、材料清单 |
| `environment/resources.yaml` | 平台资源声明，只读；本 Skill 不依赖网络或外部模型 |
| 同目录 `sources.json` | 来源索引：`source_id` / `title` / `year` / `doi` / `file` / `access` |
| 同目录 `source-cards/*.md` | 来源卡：短引文 + 位置；frontmatter 可写 `source_id` / `title` / `year` |
| `existing-library.json`（可内嵌 `evidence`）、`existing-evidence.json` | C01/C03 的旧表与旧证据 |
| `change-requests.json` | C03 的变更请求 |
| `/app/work` | 可选中间产物；不写也能跑 |
| `/app/output` | 最终产物目录（不可写时退回 `./output`） |

找不到 `input.json` 时，`scripts/run.py` 会自动在 `/input`、`/app/input`、`./input`、`cases/*/`、`environment/cases/*/` 下查找；仍找不到就报 `cannot_determine`，不猜材料。

## 2. 输出契约

每个案例至少产出以下文件（全部 UTF-8）：

| 文件 | 内容 |
| --- | --- |
| `result.json` | 顶层 `status` / `status_reason` / `case_id` / `case_type` / `domain` / `summary` / `terms` / `candidates` / `issues` / `changes` / `style_rules` / `sources` / `evidence` / `uncertainty` / `change_log` / `requests_handled`（C03） / `run` |
| `terms.json` | 术语主表数组，字段见下 |
| `terms.csv` | 与 `terms.json` 同内容，UTF-8，逗号分隔 |
| `pending.json` | 待补证表：`candidate_id` / `zh` / `en` / `reason` / `note` / `evidence_ids` |
| `sources.json` | 来源索引与实际阅读状态 |
| `evidence.json` | 逐条证据：`evidence_id` / `source_id` / `quote` / `locator` / `term_ids` |
| `changes.json` | 修改记录：`change_id` / `term_id` / `op` / `field` / `before` / `after` / `reason` / `basis` |
| `run-log.json` | 步骤、输入文件、输出文件、限制与耗时 |
| `summary.md` | 人读摘要：状态、主题覆盖、变更请求、术语表、待补证、问题、修改记录、不确定项 |
| `style_rules.md` | 本领域译名取舍规则（随包复制） |

`terms[]` 每条：

```json
{
  "term_id": "PM016",
  "zh": "孔容",
  "en": "pore volume",
  "abbr": "",
  "domain": "孔结构",
  "definition": "单位质量固体的孔道体积。",
  "definition_basis": "lexicon_prior",
  "boundary": "与孔径（长度）区分；报告时注明测试方法。",
  "variants": ["孔体积"],
  "wrong": ["孔径"],
  "wrong_reason": "孔径是长度尺度，孔容是体积。",
  "evidence_ids": ["E0001"],
  "source": "来源标题（年） · p.1 §2 ¶1",
  "confidence": "high",
  "mapping_basis": "parallel_quote",
  "review_status": "unreviewed",
  "status": "collected",
  "note": ""
}
```

`candidates[]` 用 `candidate_id`，`status` 固定 `pending`，`reason` 必填（`no_evidence` / `not_in_lexicon_and_no_definition` / `evidence_not_verified` / `no_evidence_in_materials` / `concept_mismatch` / `access_failed` 等）。

## 3. 执行流程

```bash
python scripts/run.py --input cases/C02 --out /app/output
# 未给 --input 时自动定位；示例运行加 --example
python scripts/run.py --input examples/c02 --out out/c02 --example
```

Agent 调用契约：运行 `run.py` 后读输出目录的 `result.json`；**退出码 0 只表示脚本跑完，案例是否成功看 `status`**（`success` / `partial` / `cannot_determine` / `refused`）。`partial` 必须同时读 `uncertainty`，不要把降级结果当成完整成功。

内部顺序固定为：**定位输入 → 建语料索引 → 载入词表与错译表 → 抽取/审核/维护 → 写输出**；自检由 `selfcheck.py` 单独执行，不混在生成流程里。

1. `locate.py`：定位 `input.json`，归一化 `sources`、旧表、旧证据、变更请求。
2. `corpus.py`：把 `.md/.txt/.json/.csv` 材料切成带 `file/page/section/para` 的块；frontmatter、页码标记、标题层级都保留。
3. `lexicon.py`：内置 68 条领域词表，按最长匹配避免“微孔孔容”被拆成“孔容”。
4. `extract.py`：同一段中英并现记 `parallel_quote`；同来源双语记 `same_source_bilingual`；单语但有标准依据记 `standard_prior`；只有括注没有定义的进待补证。
5. `audit.py`（C01/C03）：查重复、错译、缺证据、悬空证据、引文不可回查、定义过长、边界缺失；重复行合并时把缩写（`abbr`）展开为词表全称并保留在 `variants`，词表外条目若原文有明确中英括注，用原文配对核对，而不是只报 `not_in_lexicon`。
6. `maintain.py`（C03）：按 7 类请求逐项处理（含删除），保留原始版本与稳定 ID。
7. `pipeline.py`：组装 `result.json` 等全部文件，并判定 `status`。
8. `selfcheck.py`：契约、引文、CSV、路径、体量自检。

## 4. 三种案例的差异

- **C01 旧表审核**：以旧表为主，逐行给出 `issues`（位置、原文片段、问题类型、严重度、修正文本）；无法回查的行进 `pending.json`；重复行合并到主 ID，`changes.json` 记 `before` / `after`。
- **C02 公开建表**：不提供答案表；从材料中抽词、定译名、写定义与边界；达到数量目标但材料不足时如实 `partial`，不凑数。
- **C03 维护**：在旧表上处理变更请求（孔容对应、重复词形、删除条目、同一论文入口、孔宽边界、新增回滞环、未取得全文的影响）；删除请求按显式 ID/完整词形定位，写整行 `before`、`after=null` 与理由，并同步移除主表、待补证与关联问题；保留原版本，输出新版本与 `changes.json`。

## 5. 证据与判定规则

1. **逐字引句**：`evidence.quote` 必须能在来源材料中逐字找到（允许空白与全半角差异）；找不到就进待补证，不改成“意思相近”。
2. **位置四选一**：页码、章节号、段号、图表编号至少给一个；`source` 字段必须是“文献标题 + 位置”。
3. **单语证据**：只有中文或只有英文时，`confidence` 不得为 `high`，除非译名来自 IUPAC/GB 标准；`note` 写明单语。
4. **定义自述**：`definition` 不超过 40 字，不搬原文长句；原文长句只放 `evidence.quote`。
5. **别名与错译分开**：`variants` 放可接受写法；`wrong` 放明确错误并写 `wrong_reason`（说明概念/尺度/语序/范围错位，不写“错误”两字了事）。
6. **四类阅读状态**：`missing`（未提供）、`unread`（有但未读）、`access_failed`（读取失败）、`concept_mismatch`（概念确实不对应）；不用“已核对”掩盖未读。
7. **不编造**：不写没有出处的页码、DOI、作者、数值；找不到就 `not_reported`。

## 6. 四态与降级

| 状态 | 何时使用 | 必须写什么 |
| --- | --- | --- |
| `success` | 目标条目均有可回查证据，无未解决冲突 | 术语数、证据数 |
| `partial` | 有候补条目、证据不足、数量未达标、只读到摘录 | 每处缺口的原因与下一步 |
| `cannot_determine` | 找不到 `input.json`、材料为空、全部不可读 | 已尝试的路径 |
| `refused` | 要求编造译名/引文/页码，或要求把未读材料说成已读 | 拒绝理由，不输出伪造内容 |

`partial` 与 `cannot_determine` 必须在 `uncertainty` 写出缺什么，不能只改状态。

## 7. 自检与验收

```bash
python scripts/selfcheck.py --result examples/example_result.json
python scripts/selfcheck.py --selftest
python scripts/selfcheck.py --result /app/output/result.json --formal
```

- 第一条必须 `ok: True` 且退出 0；示例结果带 `EXAMPLE=true`。
- 第二条用 10 个夹具证明检查器能拦住缺字段、非法状态、重复 ID、悬空证据、假引文、降级无说明、示例标记泄漏、缺证据等错误。
- 第三条用于正式产出：不得出现 `EXAMPLE` 标记。

## 8. 资源与限制

- Python 3.8+（实测 3.12 / 3.13），仅标准库；不联网、不调在线模型、不 pip 安装。
- 术语表规模以“条条有据”为准：宁可 6 条条条有源，不要 30 条一半无源。
- 文件总数 ≤ 50，单文件 ≤ 500KB，整包 ≤ 2MB；不含本机绝对路径。
- 内置词表是领域先验，不等于原文证据；`definition_basis` 与 `mapping_basis` 会把两者分开记录。
