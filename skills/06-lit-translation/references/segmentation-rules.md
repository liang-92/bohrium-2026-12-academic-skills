# 分段规则

## 1. 页标记

`prepare.py` 给每页加 `[[page:N]]`。如果输入本身已经有 `[[page:N]]` 或 `<<page:N>>`，保持原样，不再套一层。

`segment.py` 用页标记计算 `page` 与 `pages`；跨页合并后 `pages` 保留合并前的页号，`page` 取最早一页。没有页标记时 `page` 为 `null`，`source_location` 退化为 `para:Sxxxx`。

## 2. 页眉页脚

当文档 ≥3 页时，脚本把“去掉数字后完全相同、长度 ≤90 字、出现在 ≥40% 页”的行视为页眉页脚并删除，记录在 `dropped_headers`。

误删的典型情况：每页重复的章节小标题、表格表头。处理办法：先把这些行改成不同文本，或手工清理 `source.txt` 后重跑；不要直接改 `segments.json`。

## 3. 块与行

- 空行切块；块内多行合并为一段。
- 行末连字符 + 下一行小写字母：去连字符合并，`flags` 加 `hyphen_joined`。
- 上一行以 `,;` 结尾且下一行以小写/括号开头：合并。
- 表格行（以 `|` 开头、以 `|` 结尾、竖线 ≥2）单独成块，避免多行并成一段。
- 行内标题（`1 Methods`、`Abstract`、`References`、全大写短行）单独成块；PDF 一页没有空行时靠这条避免整页并成一段。

## 4. 类型判定

| 类型 | 判定 |
| --- | --- |
| `title` | Markdown `#` 一级标题 |
| `heading` | 其他 `#` 标题；`1.2 Title` 编号标题；`Abstract/Methods/Results/Discussion/Conclusion/References` 等词；≤10 词全大写 |
| `abstract` | 摘要节内正文（当前实现归入 `body`，`coverage` 仍按段落桶计） |
| `body` | 默认 |
| `figure_caption` | 以 `Fig/Figure/图` 开头 |
| `table_caption` | 以 `Table/表 + 数字` 开头 |
| `table_header` | 紧接表题且含 `|`/制表符的第一条表格行；无表题时第一条竖线行 |
| `table_row` | 表头之后的竖线数据行；`|---|` 分隔行直接丢弃，不段号化 |
| `equation` | 单行 `(1)`；或以 `= ... (1)` 结尾且 ≤90 字 |
| `reference` | 参考文献节内以 `[n]` 或 `n.` 开头 |

类型决定 `coverage` 的五个桶，不能随意改。`table_header` 与 `table_row` 都归 `coverage.table_headers`：表头单独成段、每行单独成段，导出双语对照时才能做到“表头 + 行”级别对齐，而不是把整张表塞进一段。

## 5. 跨页/跨栏合并

上一段末尾没有句末标点，且下一段以小写字母或 `,;)]` 开头时合并；连字符断行优先去连字符。

合并后：

- `merged_from` 记录被并入的 `seg_id`；
- `pages` 记录涉及的页；
- `char_count` 重算；
- `warnings` 写一条合并说明。

不要为了“一段一段对齐”而拆开完整句子；评审更看重语义完整与可回链。

## 6. 长段

超过 900 字按句切分，切分点只在 `.!?。！？` 后；不切公式、不切引用标记内部。仍超过 2500 字的段落进 `warnings`，需要人工判断是否原文本身超长。

## 7. 无文字层

`prepare.py` 对没有文字层的页写：

```
[[page:2]]
[[no_text_layer]]
```

`segment.py` 生成一个空文本段，`flags: ["no_text_layer"]`，`type: body`。该段必须：

- `translation_status: untranslated`；
- `target_text: ""`；
- 出现在 `untranslated` 并写明 `reason`；
- 整份结果 `status: partial`。

禁止用“根据上下文推测”补写该页；如果 OCR 可用，把 OCR 文本放入该页并保留 `[[page:N]]`，OCR 错字进 `uncertainties`。

## 8. 常见故障

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 段数明显偏少 | 空行太少，整节并成一块 | 在源文本节间补空行，或按标题行切 |
| 表格行变成一段 | 没有竖线/制表符 | 规范成 Markdown 表格后重跑 |
| 页眉被当正文 | 页数 <3 或重复率 <40% | 手工清理源文本 |
| 公式被切成两段 | 公式跨行且中间有空行 | 合并源文本中的公式行 |
| 扫描页没有段 | 标记写错 | 确认 `[[no_text_layer]]` 单独一行 |
