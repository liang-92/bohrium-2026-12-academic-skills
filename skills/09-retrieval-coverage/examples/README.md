# 示例说明

本目录是**合成示例**，不是正式案例结果。

- 文献、作者、DOI、检索式、Crossref/EuropePMC/出版社响应全部为构造数据。
- DOI 以 `10.0000/` 开头，仅用于演示字段形状与匹配逻辑，不对应真实文献。
- `example_case/case.json` 带 `"EXAMPLE": true`，`example_result.json` 顶层也带 `"EXAMPLE": true` 与 `example_note`。
- 演示的是接口、覆盖率口径、五类缺口、引用图与迭代记账，不能据此推断任何真实研究的覆盖情况。

## 文件

| 文件 | 作用 |
| --- | --- |
| `example_case/case.json` | 案例元信息、研究问题、输出契约 |
| `example_case/queries.json` | 11 条检索式（含空命中、补检与规模扩展） |
| `example_case/reference_set.json` | 50 条参考记录 |
| `example_case/documents.json` | 9 篇种子文献及其参考文献 |
| `example_case/crossref_q*.json` | Crossref 形状响应（含 Q11 的 21 条批量记录） |
| `example_case/europepmc_q*.json` | EuropePMC 形状响应 |
| `example_case/publisher_q*.json` | 出版社形状响应 |
| `example_case/citation_graph.json` | 含 1 个孤立节点的引用图 |
| `example_case/import_state.json` | 本地增量导入状态（含 1 条 pending） |
| `example_result.json` | 对上述输入运行 `run.py` 的示意输出（EXAMPLE） |

## 运行

```bash
python scripts/make_example.py --out examples/example_case --run
python scripts/run.py --input examples/example_case --out /tmp/example_out
python scripts/selfcheck.py --result /tmp/example_out/result.json --dir /tmp/example_out
```

预期：`status=success`，参考集 50 条、可匹配 49 条、命中 37 条，覆盖率 0.7551，缺口 8 组。`selfcheck.py` 退出码 0。

## 覆盖的分支

空命中检索式（Q6）、同 DOI 年份冲突（REF003）、引用图孤立节点（X34）、仅出版社命中（REF020）、预印本/正式版版本差异（REF023）、本地增量导入时差（REF024）、中文文献语言缺口（REF016/REF048/REF049）、无 DOI 短标题元数据缺口（REF017）、时间窗截断（REF015/REF021/REF047）、检索词缺口（REF006/REF007/REF022/REF050）、字段范围过窄（REF046）、Q11 批量扩展记录（REF025–REF045）。
