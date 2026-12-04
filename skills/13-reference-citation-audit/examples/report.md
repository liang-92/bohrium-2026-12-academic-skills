# 参考文献审查报告

- 案例：`EXAMPLE-C01`
- 状态：`success`
- 引用体例：顺序编码制
- 正文段落：13；引用标记：14；文献条目：12
- 问题：critical 2 / major 6 / minor 5 / info 0

## 1. 问题清单

| ID | 严重度 | 类型 | 位置 | 问题 | 修正建议 |
|---|---|---|---|---|---|
| I001 | critical | duplicate_number | 条目 5 | 文献表中编号 5 出现 2 次，正文无法确定指向哪一条。 | 合并同号条目，保留信息更全的一条；若确为两篇文献，重新编号并在正文同步。 |
| I002 | critical | dangling_citation | P009 | 正文引用 [12] 在文献表中没有对应条目。 | 在文献表补入编号 12 的条目；若为笔误，改为已有编号并核对语义。 |
| I003 | major | numbering_gap | 条目 6 | 文献表缺编号 6，编号不连续。 | 补入编号 6 的条目；若该号已删除，按首次引用顺序整体重排。 |
| I004 | major | duplicate_entry | 条目 7 | 条目 2 与 条目 7 的 DOI 相同（10.1000/example.2020.02），是同一文献的重复著录。 | 合并为一条，保留字段更全的条目 2，删除另一条并重排编号。 |
| I005 | major | uncited_reference | 条目 8 | 文献表条目 8 在正文中从未被引用。 | 若该文献确用于支撑正文，在对应论断句补引；否则从文献表删除并重排序号。 |
| I006 | major | missing_field | 条目 10 | 条目 10（学位论文）缺少学位授予单位/机构（institution）。 | 在条目中补学位授予单位/机构；无法从材料确认时写 not_reported，不要编造。 |
| I007 | major | numbering_gap | 条目 12 | 文献表缺编号 12，编号不连续。 | 补入编号 12 的条目；若该号已删除，按首次引用顺序整体重排。 |
| I008 | major | numbering_order | P005 | 正文首次引用顺序与文献表编号不一致：3、1、2、9、4、5、7、10、11、13。 | 按正文首次出现顺序重排；同号/缺号先处理后，完整建议映射以 renumber_map.json 为准。 |
| I009 | minor | missing_doi | 条目 4 | 条目 4 未给出 DOI（七要素之一）。 | 查到 DOI 后补为 https://doi.org/…；确实没有 DOI 时写 not_reported。 |
| I010 | minor | missing_doi | 条目 5 | 条目 5 未给出 DOI（七要素之一）。 | 查到 DOI 后补为 https://doi.org/…；确实没有 DOI 时写 not_reported。 |
| I011 | minor | missing_doi | 条目 8 | 条目 8 未给出 DOI（七要素之一）。 | 查到 DOI 后补为 https://doi.org/…；确实没有 DOI 时写 not_reported。 |
| I012 | minor | missing_doi | 条目 11 | 条目 11 未给出 DOI（七要素之一）。 | 查到 DOI 后补为 https://doi.org/…；确实没有 DOI 时写 not_reported。 |
| I013 | minor | missing_field | 条目 13 | 条目 13（网页/在线资源）缺少访问日期（accessed）。 | 在条目中补访问日期；无法从材料确认时写 not_reported，不要编造。 |

## 2. 文献条目概览

| 编号 | 类型 | 首作者 | 年份 | 题名 | 解析置信度 |
|---|---|---|---|---|---|
| 1 | 期刊论文 | 陈晓 | 2021 | 生物反应器放大中的剪切力评估 | high |
| 2 | 期刊论文 | 王磊 | 2020 | 连续流培养过程的稳态建模 | high |
| 3 | 学位论文 | 刘洋 | 2022 | 生物过程数据的可复现性研究 | high |
| 4 | 会议论文 | 孙倩 | 2023 | 在线传感器漂移校正方法 | high |
| 5 | 期刊论文 | 李强 | 2019 | 高通量筛选中的批次效应 | high |
| 5 | 期刊论文 | 张伟 | 2020 | 细胞培养过程的代谢通量分析 | high |
| 8 | 期刊论文 | 周敏 | 2018 | 未引用文献示例 | high |
| 9 | 专著 | 吴刚 | 2020 | 生物工程导论 | high |
| 10 | 学位论文 | 郑华 | 2021 | 生物反应器流场仿真 | high |
| 11 | 会议论文 | 冯丽 | 2022 | 在线拉曼光谱在生物过程中的应用 | high |
| 13 | 网页/在线资源 | 国家示例数据中心 | 2023 | 生物过程公开数据集 | high |

## 3. 不确定性与限制

- **source_verification**：离线环境不能访问 DOI/数据库，未验证文献是否真实存在；只做条目内部与正文-文献表一致性检查（下一步：联网后按 DOI 抽查；本工具不把“未验证”写成“已核实”）

## 4. 改动记录

- `ingest` input：manuscript=manuscript.md; bibliography=references.txt
- `check` manuscript + references：alignment.numeric；format.fields；dedupe
- `replace_citations` manuscript_fixed.md：改写 1 处引用标记；重复条目编号映射 7→2
- `format_references` references_fixed.txt：按 gb7714 输出 11 条；字段缺失的条目保留原文
- `merge_duplicates` references_fixed.txt：合并 1 条重复著录
