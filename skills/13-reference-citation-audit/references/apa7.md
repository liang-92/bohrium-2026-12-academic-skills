# APA 7 条目规则

本 Skill 在著者-出版年制下按 APA 7 输出；正文引用与文献表均按作者—年份对齐。

## 正文引用

- 括号引用：`(Smith, 2020)`、`(Smith & Lee, 2019)`、`(Smith et al., 2021)`。
- 叙述引用：`Smith (2020)`、`Smith and Lee (2019)`、`Smith et al. (2021)`。
- 多篇同括号：`(Smith, 2020; Lee, 2021)`。
- 中文：`（张三，2020）`、`（李四等，2019）`、`王五（2021）`。

## 文献表

### 期刊

```text
Smith, J., & Lee, K. (2019). A study of examples. Journal of Examples, 12(3), 45–67. https://doi.org/10.1000/ex.2019.03
```

顺序：作者. (年). 题名. 刊名, 卷(期), 页码. DOI/URL。

### 专著

```text
Brown, A. (2018). Book title: A subtitle. Example Press.
```

APA 7 不再要求出版地；有版次写 `(2nd ed.)`。

### 学位论文

```text
Liu, Y. (2022). Title of thesis (Doctoral dissertation). Example University. https://...
```

或 `[Doctoral dissertation, Example University].`；授予单位缺失时只写 `[Doctoral dissertation].`，不编造。

### 会议论文

```text
Sun, Q., & Hu, J. (2023). Title. In Proceedings of Example Conference (pp. 88–96). Example Press.
```

### 图书章节

```text
Smith, J. (2020). Chapter title. In B. Editor (Ed.), Book title (pp. 1–10). Example Press.
```

### 网页

```text
National Example Data Center. (2023). Public dataset. https://example.org/dataset
```

有具体日期写 `(2023, May 1)`；访问日期一般不需要，除非内容会变。

## 作者

- 1 位：`Smith, J.`
- 2 位：`Smith, J., & Lee, K.`
- 3–20 位：全部列出，最后一位前加 `&`。
- 21 位以上：前 19 位，`...`，最后一位。
- 团体作者：写全称，不缩写（除非通用缩写），不要反转成“姓, 名”形式。
- 同一作者同年多条：年份加 `2020a`、`2020b`，正文同步；本 Skill 支持后缀匹配。

## 排序

- 按第一作者姓氏字母顺序；同作者按年份升序；同年按题名排序。
- 中文条目按字符排序，不自动转拼音；如需拼音排序，人工确认。

## 常见误报规避

- 不要把 `(2020, May 1)` 只识别成 `2020` 而丢掉日期；本 Skill 支持完整日期。
- 不要把 `Smith, J., Lee, K.` 拆成 4 位作者；本 Skill 按“姓, 缩写”配对。
- 不要把 `&` 当普通标点；它是作者分隔符。
- 网页 URL 末尾不要多加句号；DOI 末尾不加句号。
