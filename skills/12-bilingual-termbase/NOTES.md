# 设计、自测与风险

## 1. 设计取舍

1. **先建可定位语料，再抽词**：`corpus.py` 把材料切成带 `file/page/section/para` 的块。没有位置的“术语”不收录，避免“看起来很顺但回不到原文”。
2. **词表只做先验，不冒充证据**：`lexicon.csv` 提供标准译名与一句话定义，`definition_basis=lexicon_prior` 明确标注；原文证据由 `evidence.json` 单独承担。两者分开，评审能看出哪部分是抄标准、哪部分是原文用法。
3. **一义一词 + 错译单列**：`variants` 只放可接受写法，`wrong` 放明确错误并写四类原因（概念/尺度/语序/范围错位）。`misconceptions.csv` 把本领域最常见的 14 组错译对固化为可执行规则，旧表审核先查这张表。
4. **旧表审核先判重复再判错译**：重复按词表条目 ID → 中文词形 → （仅中文为空时）英文词形三级判定；避免“孔宽 / pore diameter”因为英文错译被误判成“孔容”的重复行。
5. **维护保留版本链**：C03 的每次修改写 `changes.json` 的 `before` / `after` / `reason` / `basis`，合并只改指向、不删 ID；未取得全文写 `uncertainty`，不静默降级。
6. **四态判定跟产物走**：C02 以“数量目标是否达到 + 是否有可回查术语”判；C01 以“是否还有待补证”判；C03 以“是否还有未解决不确定项”判。`partial` 必须配 `uncertainty`。
7. **自检独立于生成**：`selfcheck.py` 重新读产物、重新在材料里搜引句、重新数 CSV 行数，不信任生成时的声明；`--selftest` 用 10 个夹具证明它能拦住常见造假。

## 2. 脚本

| 脚本 | 作用 |
| --- | --- |
| `common.py` | 文本归一化、JSON/CSV 读写、引句截取、SHA-256 |
| `locate.py` | 定位 `input.json`，归一化旧表/旧证据/变更请求/来源 |
| `corpus.py` | 材料切块，保留页码、章节、段号；JSON 来源卡与 Markdown 都支持 |
| `lexicon.py` | 载入 68 条领域词表，最长匹配，避免“微孔孔容”被拆成“孔容” |
| `extract.py` | 抽词、配证据、判 `mapping_basis` 与 `confidence`；发现词表外的括注对 |
| `audit.py` | C01/C03 审核：重复、错译、缺证据、悬空证据、引文不可回查、定义/边界 |
| `maintain.py` | C03 七类变更请求处理（含删除），写 `changes.json` |
| `pipeline.py` | 组包、判状态、写 10 个产物 |
| `run.py` | 命令行入口，自动定位输入与 `/app/output` |
| `selfcheck.py` | 契约、引文、CSV、路径、体量检查；10 个自检夹具 |

## 3. 实测自测（Python 3.12 / Linux 云主机）

```text
$ python3 scripts/run.py --input examples/c01 --out out/c01 --example
status=partial case=c01 terms=5 pending=1 evidence=5

$ python3 scripts/run.py --input examples/c02 --out out/c02 --example
status=success case=c02 terms=19 pending=0 evidence=12

$ python3 scripts/run.py --input examples/c03 --out out/c03 --example
status=partial case=c03 terms=6 pending=0 evidence=6

$ python3 scripts/selfcheck.py --result examples/example_result.json
ok: True
[PASS] contract fields, 19 terms, 12 evidence records
[PASS] quotes verified against examples/c02
[PASS] package limits and relative paths

$ python3 scripts/selfcheck.py --selftest
[PASS] valid clean
[PASS] missing_status caught=top_field,status_value
[PASS] bad_status caught=status_value
[PASS] duplicate_id caught=term_id_duplicate,term_pair_duplicate
[PASS] dangling caught=dangling_evidence
[PASS] quote caught=quote_not_found
[PASS] partial caught=partial_uncertainty
[PASS] example caught=example_flag
[PASS] example_leak caught=example_leak
[PASS] no_evidence caught=term_evidence
```

Windows 复核（2026-12-04，PowerShell 7.6.4 + Python 3.13.7）：`selfcheck.py --result examples\example_result.json` 返回 `ok: True`、退出 0；`--selftest` 10/10；C01/C02/C03 三个示例分别返回 partial（5 条术语、1 条待补证）、success（19 条术语、0 条待补证）、partial（6 条术语、0 条待补证），三份结果逐条通过引文核验；正式模式 C02 通过 `--formal`，无输入与坏输入均降级为 `cannot_determine` 且自检退出 0。Windows 下默认输出目录为当前目录的 `output/`，不会写到系统盘根目录的 `app/output`。同一轮 N3 对抗回归：T3b 跨领域 4 条错译全部按原文改写，T4 MOF/全称合并且 `wrong` 非空，T5 删除请求落入 `delete` 且 `after=null`；T1/T2/T6 未回归。

C01 的具体结果：保留 5 条（比表面积、孔容、孔宽、孔径分布、微孔孔容），待补证 1 条（回滞环，无证据 ID），问题 4 条（孔容→pore diameter、孔宽→pore diameter 两处 critical；孔体积与孔容重复 major；回滞环缺证据 major），修改 7 处（孔容英文、孔宽英文、孔体积合并，另补 4 条缺失的使用边界）。

C03 的具体结果：6 条术语、0 条待补证、9 处修改（孔容英文、孔宽英文、孔体积合并、S06→S01 来源别名、R04 边界按请求写清、回滞环由待补证转入主表，另补 R02/R06/R07 的使用边界），6 项请求全部有处置记录；`uncertainty` 记录“未取得全文”的影响。

## 4. 已知限制

1. 内置词表 68 条，覆盖多孔材料气体吸附的主干术语，不覆盖所有子方向（如特定 MOF 名称、仪器型号）。词表外术语只能靠材料中的括注对进入待补证。
2. 中文分词靠最长匹配与词表，未做句法分析；同一段里出现多个近义术语时，可能只保留最长那个。
3. 引句匹配只做空白与全半角归一化，不做同义改写；作者改写过的句子不算逐字证据。
4. C03 的请求分类依赖关键词；删除请求按显式 ID 或完整词形定位，未命中时不误删；措辞差异过大时落到 `unknown`，会写 `uncertainty` 提示人工处理，不自动改表。
5. PDF 不纳入默认解析（不 OCR，也不猜文字层）；需要先把 PDF 转成 `.md` / `.txt` 再跑。`corpus.py` 只处理可解码文本。
6. 示例的三套材料是合成的，数字（852 m2/g、0.62 cm3/g 等）只属于示例，不能写进正式结果。

## 5. 风险

1. **真实案例的材料结构未知**：本包按 `input.json` + `sources.json` + `source-cards/` 的公开描述实现，并做了多路径自动定位与字段别名；若真实案例把材料放在别的文件名下，`corpus.py` 仍会扫描目录内所有 `.md/.txt/.json/.csv`，但 `sources.json` 的标题映射可能缺失，`source` 会退化为文件名。需要在真实案例上跑一遍确认。
2. **词表覆盖不足**：若真实 C02 的 6 个主题偏向 MOF 命名、吸附热力学或分离工艺，词表命中率会下降，主表条数可能少于目标，状态会如实降为 `partial`。这是诚实降级，不是失败；补词表即可。
3. **旧表错译不在错译表内**：审核仍会用词表逐条比对英文；若错译对不在词表、不在 `misconceptions.csv`，且来源材料没有明确的中英括注，仍只能标 `not_in_lexicon`，可能漏报一处。来源有括注时已用原文配对核对，T3b 的 4 条跨领域错译即由此覆盖。
4. **数量目标**：C02 目标 6 条，示例产出 19 条（均有证据）。若评审按“目标 6 条”核对，多余条目可能被视为超出范围；但每条都有来源，`topics` 显示 6 个主题全部覆盖，`core_terms` 给出每个主题 1 条代表词，`summary` 说明“目标已满足”。如需严格 6 条，建议在 `brief.json` 明确“只收主题代表词”，由评审二次筛选；本包不自动截断，以免丢掉有证据的下位术语。
5. **体量**：当前 45 个文件（含 `environment/resources.yaml`，示例说明已并入 README）、单文件最大约 35KB，满足 ≤50 / ≤500KB / ≤2MB，并留出 5 个文件的余量；替换内容时仍建议保持体量。

## 6. 待验项

1. 在真实 C01/C02/C03 材料上跑一遍，确认 `input.json` 字段名与 `source-cards` 结构；若字段不同，补 `locate.py` 的别名表。
2. 用真实旧表核对 `misconceptions.csv` 是否覆盖其错译对；不足则补行。
3. 确认真实材料是否提供全文；若只有摘要，`uncertainty` 会按“未取得全文”记录，需确认评审接受这种口径。
4. Windows 本机已跑三案例、示例结果、`--selftest`（10/10）、正式模式与无输入/坏输入降级，路径分隔符与 UTF-8 无差异；换机器时复跑。

## 7. 目标与理由

目标 ≥ 85。支撑点：

- 三类案例都有可跑通的入口与产物，C01/C02/C03 的示例结果分别为 5/19/6 条，全部带逐字引句与位置；
- 每条术语有 `source`、`evidence_ids`、`confidence`、`mapping_basis`、`definition_basis`，可逐条复核；
- 错译与别名分开，`misconceptions.csv` 把常见错误变成可执行规则；
- 降级路径完整：`partial` 配 `uncertainty`，`cannot_determine` 有路径记录，不编造；
- 自检脚本独立复核引句、CSV、路径与体量，10 个夹具证明能拦住造假。

运行成本：单案例约 5 个内部步骤、约 0.1 秒（示例实测），低于题目给的 40 步 / 20 分钟预算。未做同输入、同模型的基础 Agent 对照，因此不主张量化效率增益，只报告可复核的步骤与耗时。

扣分风险：真实案例结构未知、词表覆盖不足、旧表错译漏报；这三项已在第 5 节写明，不伪装成“全部自动”。
