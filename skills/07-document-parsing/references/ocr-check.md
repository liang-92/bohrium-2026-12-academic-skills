# OCR 抽样核对

## 为什么需要

OCR 页的 `ocr_confidence` 是引擎对整页字符的平均置信度，不是“每个数字都对”的保证。解析器可以在 `gap_report` 写 `no_text_layer`，但如果不抽样，审阅方无法知道 0.799 的置信度具体影响了哪些数字或专名。

## 抽样规则

1. 只从 `document.pages[].no_text_layer=true` 的页面抽。
2. 优先抽数字（整数、小数、百分数），再抽连续大写开头的专名，最后才用普通词兜底；默认抽 10 个。
3. 每个样本记录 `page / block_id / bbox / ocr_confidence / ocr_engine`。
4. 提供 PDF 时按 bbox 裁出 `crops/pNN_XX.png`，并对裁片再做一次独立 OCR，记录 `verdict=match|mismatch|unchecked` 与 `agreement`。
5. 输出 `status=sampled` 或 `partial`；有 mismatch/unchecked 时固定写 `manual_review_required=true`。**不把“抽到样本”说成“已逐字核对”**。

## 命令

```bash
python scripts/ocr_check.py \
  --result examples/example_result.json \
  --pdf examples/demo_case/demo.pdf \
  --out examples/ocr_check
```

输出：

- `ocr_check.json`：样本、置信度、裁片路径、方法边界；
- `ocr_check.md`：给人看的抽样表；
- `crops/pNN_XX.png`：每个样本对应的原图像素块。

## 判读

- 裁片与 token 一致：该样本记为通过；
- 数字/专名有错：把错误写回 OCR 输入（或 `--ocr-json` 回填）后再跑，不按上下文猜；
- 没抽到的字符：仍属于 OCR 风险，不能因为 10 个样本通过就宣称整页无误。
