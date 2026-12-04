# 后端、探针与 OCR

## 解析后端回退

| 顺序 | 后端 | 何时用 | 代价 |
| --- | --- | --- | --- |
| 1 | PyMuPDF | 默认；有完整 span（字体、字号、flags）与 drawings | 无 |
| 2 | pdfplumber | PyMuPDF 不可用或页面对象异常 | 速度慢，需安装 |
| 3 | pdftotext `-bbox-layout` | 前两者都不可用 | 只有词框，没有字体信息；字号按行高估计，`uncertainty` 标注 |

`--backend` 可强制指定；失败会自动回退并记 `run.json` 的 `backend_attempts`。poppler 工具（pdftotext/pdftoppm/pdfinfo）只需在 PATH 中，MiKTeX 安装的副本也能用。

## 探针

```bash
python scripts/run.py --probe
```

输出：Python 版本、三个后端是否可用、`pdftotext -v` 是否可用、OCR 引擎（tesseract / rapidocr）是否可用。先跑探针，避免在缺依赖的环境上误判“解析失败”。

## OCR

- 触发条件：某页 `raw` 为空、页面有图像、且未显式 `--no-ocr`。
- 渲染：300 dpi，坐标按 `page.rect.width / pixmap.width` 换算回 PDF pt。
- 后端顺序：tesseract（`pytesseract`，需要系统二进制）→ `rapidocr_onnxruntime`（纯 Python 包，无需系统二进制）。
- 结果：OCR 行转成与文字层同构的 span（`font=OCR`、`size≈行高×0.78`、`origin=(x0,y1)`），共用同一套版面/表格逻辑；OCR 原文单独写 `ocr_text.md`，逐行带坐标与置信度。
- 事实记录：OCR 页的 `checks.no_text_layer` 仍为 true，`checks.coverage[].ratio=null`，`cross_engine.engine=ocr-only`。不把 OCR 文本当成“原文字层”来虚报覆盖率。

安装（可选，不装也能跑，只是扫描页会降级）：

```bash
python -m pip install rapidocr_onnxruntime
# 或系统安装 tesseract 并 pip install pytesseract
```

## 已知不可用场景

- 加密 PDF：无密码则不解析，`status=refused`，`detail=encrypted_pdf_requires_password`。
- 纯 CID 字体：文本可能变成 `(cid:123)`；编码检查会计数并写 `encoding_issue`，不猜字。
- 极端旋转/竖排：不做专项重排，阅读顺序存疑写 `uncertainty.reading_order`。
