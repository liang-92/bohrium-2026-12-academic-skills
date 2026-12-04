# NOTES

## 做了什么

- 从零写了一版 PDF 结构化解析：文本层 → 版面（XY-cut/页眉页脚/段落重建）→ 语义（标题作者/章节树/公式/参考文献）→ 表格（有线框网格 + 无线框列锚点 + 跨页续表）→ 校验 → 契约与必需文件。
- 加了两个可独立运行的检查器：`check.py`（任何符合契约的 result.json 都能复核）与 `selfcheck.py`（提交包目录、SKILL 六问、脚本语法、示例契约）。
- 扫描页走本机 OCR（tesseract 或 rapidocr），OCR 行复用同一套版面逻辑；OCR 不伪装成文字层，覆盖率记 null、跨引擎记 `ocr-only`。

## 关键取舍

- bbox 一律来自引擎/OCR；空单元格保留结构但 `bbox=null`，不估算坐标。
- 表格与参考文献混排时，只把“单元格尺寸”的 span 归入单元格，长行回正文；无线框表允许跳过少量不匹配行。
- 页眉页脚只在有跨页重复证据时剔除；≤2 页文档只剔页码行。
- 单页/少页文档不强行猜章节层级；OCR 页的章节树不输出，写 `structure_not_reconstructed`。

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

## 本地实测（非平台分数）

- N01-C01（双栏 2 页）：`success`。标题、3 位作者、11 个章节、表 1（4×4）、公式 (1)(2)、6 条参考文献均正确；此前版本曾出现“表头缺列、标题被当章节、参考文献第 6 条被表吞掉”，已修。
- N01-C02（跨页续表）：`success`。表 1 合并为 31 行×5 列（表头 + 30 行数据），续页重复表头丢弃，题注从续页带回。
- N01-C03（扫描件 2 页）：`partial`。OCR 重建正文成功；表 1 为 4×3，第 1 列 3 个 Step 值 OCR 未检出 → 留空并记 `table_cells_empty`；不推断补写。章节层级不重建，记 `structure_not_reconstructed`。
- `examples/demo.pdf`（合成）：`partial`，验证双栏、有线框表（4×3）、公式 (1)、第二页无文字层 + OCR。

## 已知边界

- 加密 PDF 无密码流程，直接 `refused`。
- 纯 CID 字体、旋转页、竖排中文未专项处理；遇到写 uncertainty。
- OCR 单字漏检无法自动恢复；宁可空格也不猜。
- `pdfplumber` 与 tesseract 非硬依赖，缺省时按回退链降级。

## 待办（如有更多时间）

- 表格单元格级 OCR 复核（对疑似空单元格裁剪重识别，仍不推断）。
- `pdftotext` 后端补齐字号估计的置信度标注。
- 增加跨页段落接续的自动合并选项（当前只提示，不改正文）。
