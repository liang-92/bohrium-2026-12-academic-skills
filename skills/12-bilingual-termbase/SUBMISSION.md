# 提交说明

## 好任务

本作品面向科研写作中的“专业领域中英术语库建设”：适用对象是需要统一论文、综述、实验报告和项目书中英文术语的研究生、课题组与科研编辑；参考领域为多孔材料的气体吸附与孔结构表征。

典型输入是一组离线材料：`input.json`、`sources.json`、来源卡、旧表、旧证据、变更请求。典型输出是 `terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json`、`summary.md` 以及统一的 `result.json`。可直接用于 C01 旧表审核、C02 从材料建表和 C03 维护。

不处理的情况：领域外问题；没有原文依据的术语猜测；PDF 的 OCR 与版式还原；联网检索、在线模型调用和平台检索。不能确认的条目进入待补证表并写明原因，不为了凑数量编造术语。

这个任务值得做的原因是：术语错误会直接进入论文和报告（例如把孔容误写成 pore diameter），而只给译名、不给原文位置的表无法复核；把来源、位置、逐字引文、收录状态和修改依据一起落盘，才能让术语库被审阅、复跑和持续维护。

## 好作品

入口 `SKILL.md` 说明适用范围、输入定位、输出契约、判断规则和四态判定；`README.md` 给出 Linux 与 Windows 的调用方式；`NOTES.md` 记录设计取舍、实测与风险；`SUBMISSION.md` 是本说明；`GITHUB_URL.txt` 指向本作品在公开仓库中的目录。

脚本分工：

- `locate.py`：从 `--input`、环境变量、`/input`、`/app/input`、当前目录和 `cases/*` 定位案例，兼容嵌套目录与常见字段别名。
- `corpus.py`：把 `.md/.txt/.json/.csv` 切成带 `file/page/section/para` 的块，保留 frontmatter、页码标记和标题层级。
- `lexicon.py` / `extract.py`：载入 68 条领域词表，按同段中英并现、同来源双语、标准依据和学科惯例抽取术语，并发现词表外的括注对。
- `audit.py`：审核旧表的错译、英文偏差、重复、缺证据、悬空 ID、引文不可回查、定义与边界缺失；缩写按 `abbr` 与全称合并，词表外条目用来源原文的中英括注核对。
- `maintain.py`：处理孔容、合并、删除、来源入口、孔宽、回滞环、未取得全文七类维护请求，写版本链；删除写整行快照与 `after=null`。
- `pipeline.py`：组包、判定 `success/partial/cannot_determine`、生成 10 个产物；`run.py` 是命令行入口；`selfcheck.py` 独立复核契约、引文、CSV、路径和体量，并带 10 个自检夹具。

主要判断规则：同一段中英并现记 `parallel_quote`；同来源双语记 `same_source_bilingual`；单语但有标准依据记 `standard_prior`；只有学科惯例记 `one_side_lexicon`。每条术语必须有中文、英文、含义、使用边界、来源和可回查证据；证据引文按空白与全半角归一后逐字核验。`partial` 必须带 `uncertainty`，无法判断时输出 `cannot_determine`，不伪造结果。

资源包括 `resources/lexicon.csv`、`misconceptions.csv`、`style_rules.md`、`output_schema.md` 和 `evidence_policy.md`；`examples/` 提供 C01、C02、C03 三套合成输入和一份带 `EXAMPLE=true` 的示例结果。换领域时替换词表与错译表，流程和输出契约不变。

## 好效果

2026-12-04 在 Linux 云主机（Python 3.12.11）和 Windows（PowerShell 7.6.4 + Python 3.13.7）实际运行过：

- C01：7 行旧表，保留 5 条术语、1 条待补证、4 个问题、7 处修改、4 个来源；孔容英文改为 `pore volume`，孔宽改为 `pore width`，孔体积合并到孔容，回滞环进入待补证。
- C02：19 条有证据术语、0 条待补证、12 条证据、4 个来源，6 个主题全部覆盖，`core_terms` 给出每个主题 1 条代表词。
- C03：6 条术语、0 条待补证、6 条证据、9 处修改、4 个来源；6 项变更请求全部有处置记录，`S06→S01` 来源别名归并，回滞环据原文补证后转入主表，未取得全文写入 `uncertainty`。
- `examples/example_result.json` 自检返回 `ok: True`；三份案例结果自检退出 0；`--selftest` 10/10；正式模式 C02 通过 `--formal`；无输入和坏输入均降级为 `cannot_determine`，自检退出 0。
- 对抗回归（2026-12-04）：T3 的 4 条跨领域错译（表达向量、敲除、特异性、体内）均按来源原文的中英并现改正；T4 的 MOF 与全称合并、旧译写入 `wrong`；T5 删除 R06 后主表为 5 条，`changes.json` 保留整行 `before` 与 `after=null`，T1/T2/T6 仍通过。

仍会失败或有限制的情况：

- 真实 C01/C02/C03 的输入结构没有取得，当前按题面与领域先验做 schema 容错；真实材料若使用不同字段名，可能需要在 `locate.py` 增补别名。
- C02 实际产出 19 条，多于“目标 6 条”；每条都有来源与证据，`core_terms` 可供严格按 6 条筛选。没有为了贴合目标而截断有证据的下位术语，也没有为凑数补词。
- C03 因孔体积与孔容合并，最终为 6 条，未强行补第 7 条；这是有依据的合并，不是漏项。
- PDF 不默认解析、不 OCR；只有可解码的 `.md/.txt/.json/.csv` 能直接进入语料。
- 没有做相同输入、相同模型和预算下的基础 Agent 对照，因此不主张量化百分比增益；只报告可复核的步骤、产物和测试结果。
- GitHub 公开链接：`https://github.com/liang-92/bohrium-2026-12-academic-skills/tree/main/skills/12-bilingual-termbase`；仓库根目录的 `GITHUB_URL.txt` 第一行已填写该链接，第二行指向 `SKILL.md`。
