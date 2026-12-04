# NOTES

## 做了什么

- 从零写了一版 PDF 结构化解析：文本层 → 版面（XY-cut/页眉页脚/段落重建）→ 语义（标题作者/章节树/公式/参考文献）→ 表格（有线框网格 + 无线框列锚点 + 跨页续表）→ 校验 → 契约与必需文件。
- 加了两个可独立运行的检查器：`check.py`（任何符合契约的 result.json 都能复核）与 `selfcheck.py`（提交包目录、SKILL 六问、脚本语法、示例契约）。
- 扫描页走本机 OCR（tesseract 或 rapidocr），OCR 行复用同一套版面逻辑；OCR 不伪装成文字层，覆盖率记 null、跨引擎记 `ocr-only`。

## 关键取舍

- bbox 一律来自引擎/OCR；空单元格保留结构但 `bbox=null`，不估算坐标。
- 表格与参考文献混排时，只把“单元格尺寸”的 span 归入单元格，长行回正文；无线框表允许跳过少量不匹配行。
- 页眉页脚只在有跨页重复证据时剔除；≤2 页文档只剔页码行。
- 单页/少页文档不强行猜章节层级；OCR 页的章节树不输出，写 `section_hierarchy_not_reconstructed`。

## 本轮修复（实测发现并复测）

- 双栏串栏：`demo.pdf` 第 1 页曾出现 `not a real paper and must never be Reading order in a two-column cited as evidence.`，左右栏按行号交替拼接。原因是 XY-cut 要求“整页完整二分”，遇到通栏标题/摘要永远切不开，退回 y 排序后跨栏合并。现改为先找栏缝，再按“通栏行分带 + 带内先左后右”排序，并在 `pk_sem.build_blocks` 里加 `column-change` 强制断段；复测同一 PDF 混合块 0 条，`n_columns` 从 4 修正为 2。
- 示例生成器排版重叠：`make_demo_pdf.py` 把 `1 Introduction` 与后续段落写死在 y=190/206，和摘要段最后两行重叠，导致几何上无法区分段落。改为接上一段实际结束 y 再排版。
- `provenance.inputs` 写绝对路径：改为相对输入根的 `case.json` / `demo.pdf`，换机器复跑不暴露本机目录。
- 示例缺 `EXAMPLE` 标记：`run.py` 在 `case_id` 以 `EXAMPLE` 开头时自动写入 `"EXAMPLE": true`。

## 第二轮修复（评分反馈）

- 短行误断段：`pk_text.should_break_paragraph` 原来遇到“上一行短 + 间距 >0.32×字号”就断段，右栏首行 `The right column continues the` 被拆成独立段。现在取消“短行”单独断段，段末短行由垂直间距和句末标点判定；`demo.pdf` 第 8 块恢复为 `The right column continues the argument. ...`。
- 单栏误判双栏：单栏页里的 2 列表格被 `xy_cut` 当成左右栏，`assign_column` 造成 `column-change` 拆段。给 `_find_gutter` 和 `xy_cut` 加“两侧至少各有 2 条 ≥3 词正文行”的门槛；单栏对照件现在 `rule=y-order`、`gutters=[]`、`blocks=10`，不再被表格列切碎。
- 新增 `examples/single_column.pdf` 与 `single_column_result.json`：单栏/双栏对照示例，单栏结果为 `success`、10 块、1 表，双栏 demo 为 `partial`、25 块；两者的 `document.pages[0].rule` 分别为 `y-order` 与 `gutter-columns`，可直接对照。
- `run.py --pdf` 单独输入 PDF 时 `provenance.inputs` 含 `None` 崩溃：已改为过滤空路径；`--pdf examples/single_column.pdf` 可正常跑完。

## 第三轮修复（第 2 轮复测）

- 合并表头重建：`pk_table.ruled_grids` 原来只接受贯穿整张表的竖线，导致合并表头的内部分隔线被丢掉，表被读成 2 列、`alpha 12.3` 粘成一格。现在候选 `xs` 接受与表高重叠 ≥20% 的竖线，逐行再用 `_has_v` 判断是否合并；demo 表 1 输出 `n_rows=4,n_cols=3`，首格 `(row=0,col=0,colspan=2,text=Group)`，数据行 `alpha/12.3/low` 三列，`html` 带 `colspan="2"`。
- demo PDF 真正画出合并表头：表头行不画 x1 竖线，数据行保留；`examples/demo_case/demo.pdf` 与 `examples/demo.pdf` 同步，`example_result.json` 重建为 25 blocks / 4×3 表。
- 文档扩写：`SKILL.md` 从 93 行增至 165 行，补触发场景表、输入契约、双栏/表格/OCR 照抄命令、单栏/双栏验收基线；新增 `references/table-reconstruction.md`；`README.md` 补 OCR 依赖安装与无 OCR 的降级路径。
- 复测：demo 与 single 示例 selfcheck 均通过；`scripts/selftest.py` 断言 demo `4×3`、首格 `colspan=2`、单栏 `3×2`/`y-order`；N01-C01/C02/C03 严格检查通过，表结构分别为 4×4、31×5、4×3。

## 本地实测（非平台分数）

- N01-C01（双栏 2 页）：`success`。标题、3 位作者、11 个章节、表 1（4×4）、公式 (1)(2)、6 条参考文献均正确；此前版本曾出现“表头缺列、标题被当章节、参考文献第 6 条被表吞掉”，已修。
- N01-C02（跨页续表）：`success`。表 1 合并为 31 行×5 列（表头 + 30 行数据），续页重复表头丢弃，题注从续页带回。
- N01-C03（扫描件 2 页）：`partial`。OCR 重建正文成功；表 1 按几何重建为 4×3，第 1 列 3 个 Step 值 OCR 未检出 → 留空并记 `table_cells_empty`；不推断补写。`section_hierarchy_not_reconstructed` 仅指 OCR 页章节层级不重建，不代表表格骨架缺失。
- `examples/demo.pdf`（合成）：`partial`，验证双栏、有线框 4×3 表（表头首格 colspan=2、数据 3 行）、公式 (1)、第二页无文字层 + OCR。

## 第四轮自审（不依赖平台重测）

- `main_result.tables` 现在直接带 `cells`（row/col/rowspan/colspan/bbox/text）、`cell_count`、`merged_cell_count`、`data_rows`；不再让审阅方只能从顶层 `tables` 或 `status_reason` 猜测表结构。demo 首格 `Group` 为 `colspan=2`，`cells=11`（4×3 网格占满 12 个位置）。
- `check.py` 同步校验表网格：合并单元格跨度必须为正且不越界，合并占格不能重叠，`n_rows × n_cols` 不能缺格；demo/C01/C02/C03 均通过。
- 修复扫描页 `document.pages[].no_text_layer` 被 OCR 文本覆盖的问题：现在优先取 OCR 元信息里的原始标记，demo 第 2 页保持 `true`，正文页为 `false`，不再与 `gap_report.no_text_layer` 自相矛盾。
- `pk_table.ruled_grids` 的横向线段分组加入纵向邻接上限与“贯穿竖线”判据：同宽但中间隔正文的上下两张表不再合并；单表大行距仍有外框竖线支撑。用合成线段测了两张同宽表（2 个网格）和单表大行距（1 个网格）。
- 口径修正：`csv` 保留表头行；示例表统一写 `4×3`（4 行 ×3 逻辑列）；OCR 页章节缺口改名为 `section_hierarchy_not_reconstructed`，避免把“章节层级不重建”误读成“表格骨架未重建”。
- `scripts/selftest.py` 增加 `main_result` 单元格级断言；`check.py --strict`、两套示例 `selfcheck` 和真实 N01-C01/C02/C03 严格检查均通过。

## 已知边界

- 加密 PDF 无密码流程，直接 `refused`。
- 纯 CID 字体、旋转页、竖排中文未专项处理；遇到写 uncertainty。
- OCR 单字漏检无法自动恢复；宁可空格也不猜。
- `pdfplumber` 与 tesseract 非硬依赖，缺省时按回退链降级。

## 待办（如有更多时间）

- 表格单元格级 OCR 复核（对疑似空单元格裁剪重识别，仍不推断）。
- `pdftotext` 后端补齐字号估计的置信度标注。
- 增加跨页段落接续的自动合并选项（当前只提示，不改正文）。

