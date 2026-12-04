# 检查项与严重度

## 对齐

| type | severity | 触发条件 | 修正方向 |
|---|---|---|---|
| `dangling_citation` | critical | 正文编号/作者年找不到条目 | 补条目或改引用 |
| `dangling_key` | critical | LaTeX `\cite{key}` 的 key 不在 `.bib` | 补 key 或改命令 |
| `uncited_reference` | major | 条目从未被正文引用 | 补引或删除条目 |
| `author_mismatch` | major | 正文命名作者与所引条目的首作者不一致 | 核对作者或编号 |
| `year_mismatch` | major | 正文年份与条目年份不一致 | 核对年份或编号 |
| `malformed_citation` | major | 范围倒序、空范围、非法数字 | 修正引用标记 |

## 编号

| type | severity | 触发条件 |
|---|---|---|
| `duplicate_number` | critical | 文献表同一编号出现多条不同记录 |
| `numbering_gap` | major | 1..最大编号中有缺号 |
| `numbering_order` | major | 正文首次引用顺序与编号不一致 |

存在上述任一情况时，`renumber_ok=False`，不自动整体重排；`renumber_map.json` 只给建议。

## 去重

| type | severity | 触发条件 |
|---|---|---|
| `duplicate_entry` | major | DOI 归一化后完全相同；或题名归一化完全相同 + 首作者相同 |
| `duplicate_candidate` / `possible_duplicate` | info | 题名高度相似但不满足自动合并；预印本/正式版；中英文题名 |
| `metadata_conflict` | minor | 题名相同但 DOI 不同，需核对版本或元数据 |

自动合并后，被删编号映射到保留编号，正文数字引用同步改写。

## 字段完整性

五类条目七要素：

- 期刊：作者、题名、刊名、年、卷期、页码、DOI。
- 专著：作者、题名、出版地、出版者、年、页码（可选）、ISBN/DOI（可选）。
- 学位论文：作者、题名、授予单位、年、出版地（可选）、类型标识。
- 会议：作者、题名、论文集名、出版地/出版者、年、页码、DOI（可选）。
- 网页：作者/机构、题名、发布日期、访问日期、URL、站点名（可选）。

缺字段记 `missing_field`；DOI 缺失记 `missing_doi`（minor）。`unparsed` 不报缺失，只进入 `uncertainty`。

## 格式

| type | severity | 触发条件 |
|---|---|---|
| `missing_type_marker` | major | GB/T 7714 纯文本条目题名后无 `[J]/[M]/[D]/[C]/[EB/OL]` |
| `author_etal_style` | info | GB/T 7714 条目超过 3 位作者但未用“等/et al.”截断 |
| `missing_field` | major/minor | 依字段重要性 |
| `missing_doi` | minor | 期刊/预印本条目无 DOI（会议论文不强制） |

## 论断与来源

| type | severity | 触发条件 |
|---|---|---|
| `claim_design_mismatch` | major | claim 声称随机对照试验/横断面，条目题名或摘要呈现综述、机制或动物实验 |
| `claim_number_mismatch` | major | claim 的百分比与条目中出现的百分比不一致 |
| `claim_unsupported` | major | 条目为 fabricated，或没有主题/作者年份证据支撑该 claim |
| `fabricated_reference` | critical | DOI 前缀、期刊名或明显虚构词指向不存在出版渠道 |
| `metadata_mismatch` | major | 已知记录与条目卷期页/年份冲突 |

来源核验是离线结构判断：命中 DOI 前缀与期刊名白名单时写 `verified`，仅表示未发现明显虚构信号；未命中写 `unverified`，不写成 `verified`。

## 证据

- 每条 issue 尽量带 `location.quote`；`evidence.quote` 必须能在正文或条目原文逐字找到。
- 引句优先完整句，最长约 260 字符；PDF 页码标记不进入引句。
- 无法逐字定位时，降低 `confidence` 并在 `uncertainty` 说明，不伪造引句。

## 状态

- 有 critical 仍可为 `success`（查出问题≠运行失败）。
- 有检查跳过、低置信度解析、改写不确定性 → `partial`，`uncertainty` 非空。
- `output_contract.required_files` 声明的交付物缺失 → 强制 `partial`，并在 `required_files.missing` 列出。
- 读不到正文/文献表 → `cannot_determine`。
- 要求伪造/编造 → `refused`。
