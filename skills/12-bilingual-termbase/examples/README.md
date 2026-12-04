# 示例说明

三个示例目录对应 C01 / C02 / C03 的业务结构，**全部为合成材料**（来源卡标题均含“合成示例”，`note` 也标明非真实文献），只用于演示流程与自检，不得当作正式案例结果或真实文献引用。

## 目录

| 目录 | 对应案例 | 内容 | 预期 |
| --- | --- | --- | --- |
| `c01/` | 旧表审核 | 7 行旧表 + 6 条证据 + 4 张来源卡 + provenance | 5 条保留、1 条待补证、4 个问题（2 critical / 2 major）、7 处修改 |
| `c02/` | 公开建表 | 6 个主题 + 4 张来源卡，无答案表 | 19 条术语、0 条待补证、12 条证据、6 个主题全部覆盖 |
| `c03/` | 维护 | 旧表 + 6 项变更请求 + 同一论文双入口 | 6 条术语、0 条待补证、9 处修改、6 项请求全部有处置记录 |

## 跑法

```bash
python scripts/run.py --input examples/c01 --out out/c01 --example
python scripts/run.py --input examples/c02 --out out/c02 --example
python scripts/run.py --input examples/c03 --out out/c03 --example

python scripts/selfcheck.py --result examples/example_result.json
python scripts/selfcheck.py --selftest
```

`example_result.json` 是 C02 的示例结果，带 `"EXAMPLE": true`；`example_terms.csv` 是其对应的术语表。正式产出不得带 `EXAMPLE` 标记。

## 示例里刻意埋的坑

- **C01 R02**：孔容被写成 `pore diameter`（尺度错位），应改为 `pore volume`。
- **C01 R03**：孔体积与孔容是同一概念的两种写法，合并到 R02，R03 记为别名。
- **C01 R04**：孔宽被写成 `pore diameter`，应改为 `pore width`，并补 2 nm 边界。
- **C01 R05**：回滞环只有“实验记录本（无文献）”，没有证据 ID，进待补证。
- **C03 RQ03**：S01 与 S06 是同一论文的两个入口，只保留 S01，S06 记别名。
- **C03 RQ05**：来源卡 S03 有回滞环原文，补证后从待补证转入主表 R05。
- **C03 RQ06**：未取得全文，写入 `uncertainty`，不假装全文核对。

## 换真实材料时

保留目录结构，把 `input.json`、`sources.json`、`source-cards/` 换成真实案例即可；`selfcheck` 会逐条核对引句是否真的在材料里。示例中的数字（852 m2/g、0.62 cm3/g 等）只属于合成材料，不要带进正式结果。
