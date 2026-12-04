# 双栏 PDF 阅读顺序样例

`paper.pdf` 是一份 2 页合成 PDF，页面版式为“全宽标题 + 左右两栏”。它不是论文，文字是 `LEFT-L1` / `RIGHT-R1` 这类只用于断言的标记，不能作为真实文献引用。

这个样例专门验证 `build_graph.py` 的 `order_blocks()`：全宽标题把页面切成横向 band，band 内必须先读完左栏再读右栏，不能按 `(y,x)` 左右交错，也不能把左右栏拼成一句。

## 复现

```bash
cd submissions/product-arena-10-760d1a0b

python scripts/build_graph.py index \
  --case examples/two-column-case/case.json \
  --input-dir examples/two-column-case \
  --out examples/two-column-case/paragraph-index.json

python scripts/pdf_check.py \
  --index examples/two-column-case/paragraph-index.json --pages 2 \
  --order paper-p001,paper-p002,paper-p003,paper-p004,paper-p005,paper-p006,paper-p007,paper-p008,paper-p009,paper-p010,paper-p011,paper-p012
```

预期输出：

```text
index: 12 paragraphs from 1 source(s); 0 warning(s)
pdf_check: OK reading order (12 paragraphs, 1 source)
```

`paper-p001` 是第 1 页全宽标题；`paper-p002` 到 `paper-p004` 是左栏三段；`paper-p005` 到 `paper-p007` 是右栏三段；`paper-p008` 是第 2 页全宽标题；`paper-p009`、`paper-p010` 是左栏，`paper-p011`、`paper-p012` 是右栏。页码是合成 PDF 的文件页序，不是期刊页码。

## 换成自己的 PDF

1. 把 `case.json` 的 `input_files` 改成自己的 PDF 文件名，保持 `case_id` 唯一。
2. 先跑 `build_graph.py index`，看 `sources[].meta.pdf_engine` 和 `pages`；没有 PDF 引擎会直接报错，不会生成空索引。
3. 用 `--order` 传入你预期的 `paragraph_id` 序列；只有阅读顺序与预期完全一致才 exit 0。正式任务不需要 `--order`，用 `pdf_check.py --result` 检查图谱锚点即可。
