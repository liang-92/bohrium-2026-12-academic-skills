# 输入输出契约

## 输入

平台默认：

- `/input/case.json`
- `/input/task.md`
- `case.json` 可声明 `input_files`：

```json
{
  "case_id": "CASE-001",
  "citation_style": "顺序编码制",
  "target_style": "GB/T 7714-2015",
  "task": "核对正文引用与文献表。",
  "input_files": [
    {"path": "manuscript.docx", "role": "manuscript"},
    {"path": "references.bib", "role": "bibliography"}
  ],
  "output_contract": {
    "result_json": {"required_fields": ["status", "case_id", "summary", "issues", "evidence", "uncertainty", "change_log"]},
    "required_files": ["result.json", "manuscript_fixed.md", "references_fixed.txt", "report.md"]
  }
}
```

`citation_style` 可取：`顺序编码制`、`著者-出版年`、`脚注`、`numeric`、`author_year`、`footnote`。
`target_style` 可取：`GB/T 7714-2015`、`APA 7`、`GB/T 7714`、`APA`。

## 输出

- `result.json`：契约结果。
- `manuscript_fixed.md`：可编辑正文。
- `references_fixed.txt`：目标格式文献表。
- `report.md`：人可读报告。
- `renumber_map.json`：编号建议/实际映射（如有）。

当契约要求写作类交付物时，还会生成：

- `manuscript_cited.md` + `citation_placement.csv`
- `manuscript_renumbered.md` + `references_renumbered.md` + `id_map.csv`
- `refs_dedup.bib` + `merge_log.csv`
- `references_gbt.md` + `field_report.csv`
- `audit.csv` + `claim_support.csv`

## result.json

必需字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `status` | string | `success` / `partial` / `cannot_determine` / `refused` |
| `case_id` | string | 来自 `case.json`，缺失为 `unknown` |
| `summary` | string | 一句话结论 + 计数 |
| `issues` | array | 问题清单 |
| `evidence` | array | 与 issues 对应的原文证据 |
| `uncertainty` | array | 材料/判断的不确定性；`partial` 时非空 |
| `change_log` | array | 读取、检查、改写步骤 |

附加字段：`summary_detail`、`parsed`、`style`、`artifacts`、`case_files`、`output_contract`、`field_status`、`required_files`。

### issue

```json
{
  "id": "I001",
  "type": "dangling_citation",
  "severity": "critical",
  "location": {"paragraph": "P003", "ref_no": null, "quote": "另有一处引用[12]。"},
  "problem": "正文引用 [12] 在文献表中没有对应条目。",
  "fix": "补入编号 12 的条目，或改为已有编号。",
  "basis": "正文出现 [12]；文献表编号集合不含 12。",
  "refs": [12],
  "confidence": "high"
}
```

`location.paragraph` 与 `location.ref_no` 至少一个非空；`quote` 尽量为原文连续片段。格式类问题还会带 `fixed_entry`，给出按目标体例重排后的可编辑条目文本（缺失字段不补造，仍需人工确认）。

### evidence

```json
{
  "issue_id": "I001",
  "file": "manuscript.md",
  "location": {"paragraph": "P003", "ref_no": null, "quote": "另有一处引用[12]。"},
  "quote": "另有一处引用[12]。",
  "note": "正文出现 [12]；文献表编号集合不含 12。"
}
```

`file` 为相对路径，不得出现本机用户目录或工作目录的绝对路径。

## 状态语义

- `success`：检查完成，产物写出；问题清单可含 critical。
- `partial`：有检查跳过、材料不全、低置信度解析或改写不确定性；`uncertainty` 非空。
- `cannot_determine`：读不到正文/文献表；仍写最小 `manuscript_fixed.md`、空 `references_fixed.txt`、`report.md`。
- `refused`：任务要求伪造/编造文献、页码、DOI。

## 预算

- 模型请求：0（本 Skill 不调用模型）。
- 运行时间：常规案例 < 2 秒。
- 资源：≤50 个 UTF-8 文本文件，单文件 ≤500KB，整包 ≤2MB；无软链、无外网。
