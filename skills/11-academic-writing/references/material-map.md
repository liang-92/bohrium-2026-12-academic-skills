# 材料索引规范

目标：把 `/input` 下所有可读文本变成一张可回查的来源地图，后续每条数值、每条文献、每个图表引用都能落到 `file:line`。

## 1. 扫描范围

- 递归扫描 `/input`，不假设目录结构：`case.json`、`task.md`、`materials/`、`data/` 都可能出现，也可能全部平铺。
- 支持 `.txt .md .csv .tsv .json .yaml .yml .html .htm .xml .py`，以及可选 `pdftotext` / `python-docx` 降级读取 `.pdf .docx`。
- 单文件截断 120000 字符，避免异常大文件拖垮运行；截断会在 `warnings` 里记录。
- 跳过二进制、图片、压缩包；不把文件名当内容。

## 2. 角色分类

按路径与文件名给每个文件一个 `role`，只影响阅读顺序，不影响事实判定：

| role | 典型文件 | 用途 |
|---|---|---|
| `requirements` | `task.md`、`requirements*` | 章节、字数、引用制、语言、伦理要求 |
| `reference` | `references*`、`refs*`、`bibliography*` | 文献条目、DOI、题名 |
| `protocol` | `protocol*`、`methods*`、`design*` | 设计、样本、干预、统计、伦理 |
| `figure_table` | `figure*`、`table*`、`caption*` | 图注、表注、编号 |
| `data` | `*.csv`、`*.tsv`、`data*` | 数值、单位、组间比较 |
| `draft` | `draft*`、`manuscript*`、`paper*` | 已有草稿，可作为改写底稿 |
| `other` | 其余 | 背景、附录、说明 |

同一文件可能兼具角色（例如 `protocol.md` 里也有文献），以路径优先，内容仍全量进入索引。

## 3. 索引内容

- `files[]`：`rel`（相对 `/input` 的路径）、`role`、`chars`、`line_count`、`text`、`note`。
- `number_index`：数值键 → `[{rel, line, quote}]`。键用 `Decimal` 归一：`42.0 → 42`，`0.160 → 0.16`，去掉千分位逗号。
- `unit_index`：`数值+单位` 归一（去空白、小写）→ `[{rel, line}]`。单位表覆盖 `% mg g kg μg ng pg mL L mmol/L μmol/L 例 人 次 周 天 月 年 h min s` 等，长单位优先匹配（`pg/mL` 不会被拆成 `pg`）。
- `dois`：正则 `10.\d{4,9}/...`，用于 DOI 回查。
- 图注/表注：行首 `Fig/Figure/图` 或 `Table/表` + 编号，记录 `id rel line caption`。
- `headings`：Markdown `#` 或 `1.` / `1.1` 开头、长度 2–40 的短行，帮助识别章节。
- `stats`：文件数、数值数、单位数、图注数、表注数、DOI 数。

## 4. 相对路径

- `rel` 一律相对 `/input`，例如 `materials/protocol.md`。
- 人工写 `evidence.location` 时建议写完整 `rel:line`；校验器允许只写 basename，但仅当该 basename 在索引中唯一，歧义时判失败。
- 行号从 1 开始，包含空行；跨行引用写 `file:start-end`。

## 5. 输出

- `work/materials.json`：完整索引，供 `draft_check.py` 与 `assemble.py` 读取。
- `work/brief.md`：人类可读摘要：文件清单、章节候选、数值样例、图注、表注、警告。
- `work/../output/result.json` 的早期 partial：只有索引，没有正文，`status=partial`，防止运行中断后无产物。

## 6. 失败与歧义

- 没有任何文本：`files=0`，后续只能输出 `cannot_determine`，不得凭空写论文。
- 同一数值在材料中出现多次：全部保留，不合并；`quote` 取该行前 220 字符。
- 同一 basename 多文件：`evidence` 必须写完整相对路径，否则校验报“文件不存在/歧义”。
- 数值写法与材料不同（`42` vs `42.0`）：按键归一视为同一值；`0.160` 与 `0.16` 同样归一。
- 单位缺失：数值仍可通过 `number_index` 回查，但 `unit_unsourced` 会提示补单位。
