# pdf-structure-parser

一个自包含的 PDF 论文结构化解析 Skill：把版面变成可复核的 JSON（每个块带 `block_id` 与 bbox），并在解析不出来时明确写缺口，而不是猜。

## 目录

```
SKILL.md                  Agent 读的操作说明（何时用/输入/输出/流程/命令/边界）
README.md                 本文件：设计取舍与实测记录
scripts/
  run.py                  入口：解析 → 版面 → 语义 → 表格 → 校验 → 契约 → 产物
  pk_text.py              文本/几何/XY-cut/段落重建
  pk_table.py             有线框网格、无线框列锚点、跨页续表、渲染
  pk_sem.py               标题作者、章节树、公式、参考文献、图题
  check.py                独立契约/几何校验（可单独跑）
  query.py                在 result.json 上定点查询（章节/表/公式/关键词）
  selfcheck.py            提交包自检（目录、SKILL 六问、语法、示例契约）
  make_demo_pdf.py        生成示例用合成 PDF（双栏 + 有线框表 + 编号公式 + 扫描页）
references/
  format-contract.md      输出字段与四态语义
  layout-and-tables.md    版面与表格算法细节
  backends-and-ocr.md     后端回退、探针与 OCR 安装
examples/
  demo.pdf                EXAMPLES 用合成样例（双栏 + 扫描页，不是真实论文）
  single_column.pdf       单栏对照样例（验证不会被误判成双栏）
  example_case.json       样例 case（最小契约）
  example_result.json     双栏样例输出（顶层 EXAMPLE=true，不得冒充正式案例）
  single_column_result.json 单栏对照输出（success，10 块，1 表）
  README.md               示例说明
GITHUB_URL.txt            公开仓库本题目录链接（未发布时才写 REPO_URL_PENDING）
NOTES.md                  开发记录、已知边界与实测结论
```

## 设计取舍

1. 先保真，再求全。每个 block 的 bbox 只来自引擎或 OCR；合并单元格只改 `rowspan/colspan`；没检出的单元格保留结构位置但 `bbox=null`。这样任何一条结论都能回到原页坐标。
2. 阅读顺序是一等公民。双栏先找栏缝并按“通栏行分带、带内先左后右”排序，找不到可靠栏缝才回退完整二分 XY-cut；仍切不动就保留原顺序并记 `uncertainty.reading_order`；表格块按 y 插回所在栏，不重排全页。
3. 表格分两条路径：有矢量线走网格（并查集算合并），无线框走“列锚点”（按单元格左边界聚类，允许跳过少量不匹配行，以应对表格与参考文献混排）。跨页续表要过“同表号 / 续表题注 / 几何位置”三选一，续页重复表头丢弃。
4. 扫描页不猜字。无文字层且有图 → 300dpi 渲染 + OCR（tesseract 或 rapidocr）；OCR 行转成与文字层同构的 span，共用同一套版面逻辑，OCR 原文另出 `ocr_text.md`。OCR 不可用就 `partial`/`unable` 并写明原因。
5. 校验是独立脚本。`check.py` 不依赖解析流程，可以拿任何符合契约的 result.json 复核；`run.py` 内部的 checks 只是把“这次解析的自证”写进结果。

## 怎么跑

```bash
python scripts/run.py --probe
python scripts/run.py --input /input --out /app/output
python scripts/run.py --pdf examples/single_column.pdf --out ./out_single
python scripts/check.py --result /app/output/result.json --case /input/case.json
python scripts/selfcheck.py --result examples/example_result.json
```

`run.py` 会在输出目录写 `result.json`、契约要求的 `required_files`、逐页 overlay `evidence/*.svg` 与 `run.json`。

## 实测记录（本地自测，非平台分数）

在本地真实样例上跑过三例（案例来自比赛测试集目录）：

| 样例 | 类型 | 结果 | 说明 |
| --- | --- | --- | --- |
| N01-C01 | 双栏 2 页 | `success` | 标题/3 位作者/11 个章节/表 1（4×4，表头逐字对齐）/公式 (1)(2)/6 条参考文献；两页覆盖率 1.0 与 0.90→修正后 1.0 |
| N01-C02 | 跨页续表 | `success` | 表 1 合并为 31 行×5 列（表头 + 30 行数据），续页重复表头丢弃，题注从续页带回；公式 (3) 的 `k_{obs}` 下标正确 |
| N01-C03 | 扫描件 2 页 | `partial` | OCR（rapidocr）重建正文；表 1 为 4×3，第 1 列 3 个 Step 值 OCR 未检出 → 留空并记 `table_cells_empty`，不推断补写；章节层级不重建，记 `structure_not_reconstructed` |

示例 `examples/demo.pdf` 是合成件（双栏、有线框 3×4 表、公式 (1)、第二页纯图像），解析结果为 `partial`（`no_text_layer`，OCR 成功），仅用于演示与自检，不是真实论文。

## 已知边界

- 加密 PDF 未做密码流程，直接 `refused` 并给 `encrypted_pdf_requires_password`。
- 纯 CID 字体、极端旋转页、竖排中文未做专项处理；遇到时按“缺字/阅读顺序存疑”写 uncertainty，不强行补。
- 扫描页表格依赖 OCR 检出单字；OCR 漏检的单元格留空，宁可少给也不猜。
- `pdfplumber` 与 tesseract 不是硬依赖；没装时走回退并在 `run.json` 记录实际后端。
