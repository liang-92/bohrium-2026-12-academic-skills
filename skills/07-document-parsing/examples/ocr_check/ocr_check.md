# OCR 抽样核对

- OCR 页：[2]
- 样本数：10 / 10
- 裁片复现：10 / 10；agreement=1.0
- 状态：已抽样并做裁片 OCR；不是整页逐字核对，不宣称 OCR 全对。

| # | page | token | conf | block | crop | crop OCR | verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2 | `2` | 0.799 | p02-b004 | crops\p02_01.png | Table 2. A tiny table inside the scan. | match |
| 2 | 2 | `12.3` | 0.799 | p02-b008 | crops\p02_02.png | 12.3 | match |
| 3 | 2 | `421` | 0.799 | p02-b009 | crops\p02_03.png | 421 | match |
| 4 | 2 | `693` | 0.799 | p02-b010 | crops\p02_04.png | 693 | match |
| 5 | 2 | `19.2` | 0.799 | p02-b011 | crops\p02_05.png | 19.2 | match |
| 6 | 2 | `EXAMPLE` | 0.799 | p02-b001 | crops\p02_06.png | EXAMPLE - Scanned page e (no text layer) | match |
| 7 | 2 | `Scanned` | 0.799 | p02-b001 | crops\p02_07.png | EXAMPLE - Scanned page e (no text layer) | match |
| 8 | 2 | `OCR` | 0.799 | p02-b002 | crops\p02_08.png | layer, either OCR it or say clearly that it cannot read it. It must never invent | match |
| 9 | 2 | `Table` | 0.799 | p02-b004 | crops\p02_09.png | Table 2. A tiny table inside the scan. | match |
| 10 | 2 | `Step` | 0.799 | p02-b005 | crops\p02_10.png | Step | match |

抽查方法：先看裁片与 token 是否一致，再把错字/漏字写回 OCR 输入或用 `--ocr-json` 修正；不要按上下文猜。
