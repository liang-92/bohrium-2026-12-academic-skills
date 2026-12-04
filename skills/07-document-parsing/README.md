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
  ocr_check.py            对 OCR 页抽 10 个数字/专名，输出 conf、裁片与裁片 OCR 的 verdict/agreement
  selfcheck.py            提交包自检（目录、SKILL 六问、语法、示例契约）
  selftest.py             示例结构断言（合并表头、单栏/双栏对照）
  make_demo_pdf.py        生成示例用合成 PDF（双栏 + 有线框表 + 编号公式 + 扫描页）
references/
  format-contract.md      输出字段与四态语义
  layout-and-tables.md    版面与表格算法细节
  table-reconstruction.md 合并表头、跨页续表与空单元格验收
  backends-and-ocr.md     后端回退、探针与 OCR 安装
  ocr-check.md            OCR 抽样核对的口径、命令与判读
examples/
  demo.pdf                EXAMPLES 用合成样例（双栏 + 扫描页，不是真实论文）
  single_column.pdf       单栏对照样例（验证不会被误判成双栏）
  example_case.json       样例 case（最小契约）
  example_result.json     双栏样例输出（顶层 EXAMPLE=true，不得冒充正式案例）
  single_column_result.json 单栏对照输出（success，10 块，1 表）
  ocr_check/              demo 扫描页的 OCR 抽样结果与裁片（仅示例）
  README.md               示例说明
GITHUB_URL.txt            公开仓库本题目录链接（未发布时才写 REPO_URL_PENDING）
NOTES.md                  开发记录、已知边界与实测结论
```

## 设计取舍

1. 先保真，再求全。每个 block 的 bbox 只来自引擎或 OCR；合并单元格只改 `rowspan/colspan`；没检出的单元格保留结构位置但 `bbox=null`。这样任何一条结论都能回到原页坐标。
2. 阅读顺序是一等公民。双栏先找栏缝并按“通栏行分带、带内先左后右”排序，找不到可靠栏缝才回退完整二分 XY-cut；仍切不动就保留原顺序并记 `uncertainty.reading_order`；表格块按 y 插回所在栏，不重排全页。
3. 表格分两条路径：有矢量线走网格（并查集算合并），无线框走“列锚点”（按单元格左边界聚类，允许跳过少量不匹配行，以应对表格与参考文献混排）。跨页续表要过“同表号 / 续表题注 / 几何位置”三选一，续页重复表头丢弃；表题只保留独立 caption 块并把 `table_id`/`caption_block` 互链，表格块只写 `[TABLE n]`，不重复拼表题。
4. 扫描页不猜字。无文字层且有图 → 300dpi 渲染 + OCR（tesseract 或 rapidocr）；OCR 行转成与文字层同构的 span，共用同一套版面逻辑，OCR 原文另出 `ocr_text.md`。OCR 不可用就 `partial`/`unable` 并写明原因。
5. 校验是独立脚本。`check.py` 不依赖解析流程，可以拿任何符合契约的 result.json 复核；`run.py` 内部的 checks 只是把“这次解析的自证”写进结果。

## 怎么跑

```bash
python scripts/run.py --probe
python scripts/run.py --input /input --out /app/output
python scripts/run.py --pdf examples/single_column.pdf --out ./out_single
python scripts/check.py --result /app/output/result.json --case /input/case.json
python scripts/selfcheck.py --result examples/example_result.json
python scripts/selftest.py
```

`run.py` 会在输出目录写 `result.json`、契约要求的 `required_files`、逐页 overlay `evidence/*.svg` 与 `run.json`。

## 实测记录（本地自测，非平台分数）

在本地真实样例上跑过三例（案例来自比赛测试集目录）：

| 样例 | 类型 | 结果 | 说明 |
| --- | --- | --- | --- |
| N01-C01 | 双栏 2 页 | `success` | 标题/3 位作者/11 个章节/表 1（4×4，表头逐字对齐）/公式 (1)(2)/6 条参考文献；两页覆盖率 1.0 与 0.90→修正后 1.0 |
| N01-C02 | 跨页续表 | `success` | 表 1 合并为 31 行×5 列（表头 + 30 行数据），续页重复表头丢弃，题注从续页带回；公式 (3) 的 `k_{obs}` 下标正确 |
| N01-C03 | 扫描件 2 页 | `partial` | OCR（rapidocr）重建正文；表 1 为 4×3，第 1 列 3 个 Step 值 OCR 未检出 → 留空并记 `table_cells_empty`，不推断补写；OCR 页按“编号+已知标题词”恢复 3 个 level-1 章节（1 Introduction / 2 Method / 4 Conclusion），子章节仍缺，记 `section_hierarchy_not_reconstructed` |

示例 `examples/demo.pdf` 是合成件（双栏、有线框 4×3 表且表头首格 `colspan=2`、公式 (1)、第二页纯图像），解析结果为 `partial`（`no_text_layer`，OCR 成功），仅用于演示与自检，不是真实论文。

## OCR 依赖与降级

扫描页 OCR 是可选依赖，按以下顺序尝试：

1. `tesseract`：系统装二进制后，Python 侧还需 `pytesseract`；适合已有 Tesseract 的机器。
2. `rapidocr_onnxruntime`：纯 Python，推荐在评测/无系统二进制的环境使用：

```bash
pip install rapidocr_onnxruntime
python scripts/run.py --probe
```

3. 两者都没有时，不安装额外模型，直接按缺口降级：
   - 混合文档（有文字层页 + 扫描页）：`status=partial`，扫描页写 `no_text_layer`，正文/表格只用已解析部分；
   - 全部页面都没有文字层：`status=cannot_determine`，`status_reason` 说明 OCR 不可用或未产出文本；
   - 显式 `--no-ocr`：按同一规则降级，不把空白页写成成功。
4. OCR 成功时仍写 `no_text_layer` 中等级缺口，`coverage` 记 `ocr_reconstructed`，不把 OCR 文本伪装成原生文字层；单字漏检的表格单元格留空并记 `table_cells_empty`，不猜测补写。

`run.json` 的 `ocr` 字段记录实际引擎、置信度和错误；没有 OCR 依赖时也能完整跑完，只是扫描页内容为空并明确写缺口。

OCR 成功后还要抽样，否则只有整页平均置信度，审阅方无法判断数字/专名是否可靠：

```bash
python scripts/ocr_check.py --result examples/example_result.json --pdf examples/demo_case/demo.pdf --out examples/ocr_check
```

脚本优先抽数字，再抽大写开头的专名，默认 10 个；每个样本带 `page / block_id / bbox / ocr_confidence / ocr_engine`，提供 PDF 时裁出 `crops/pNN_XX.png`，并对裁片再做一次独立 OCR，记录 `verdict` 与 `agreement`。输出 `status=sampled`；出现 mismatch/unchecked 时 `manual_review_required=true`，不把“抽到样本”冒充逐字核对。demo 的扫描页置信度 0.799，抽样表见 `examples/ocr_check/ocr_check.md`。

## 已知边界

- 加密 PDF 未做密码流程，直接 `refused` 并给 `encrypted_pdf_requires_password`。
- 纯 CID 字体、极端旋转页、竖排中文未做专项处理；遇到时按“缺字/阅读顺序存疑”写 uncertainty，不强行补。
- 扫描页表格依赖 OCR 检出单字；OCR 漏检的单元格留空，宁可少给也不猜。
- `pdfplumber` 与 tesseract 不是硬依赖；没装时走回退并在 `run.json` 记录实际后端。
