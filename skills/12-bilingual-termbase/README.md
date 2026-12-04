# 专业领域中英术语库建设 Skill

一个离线可跑的中英术语库建设与维护工具：读案例材料，抽候选术语，核对中英对应与原文用法，产出**每条都能回到原文**的术语表、待补证表、证据表与修改记录。

运行环境：Python 3.9+（实测 3.12 / 3.13），仅标准库。参考领域：**多孔材料的气体吸附与孔结构表征**。换领域时替换 `resources/lexicon.csv` 与 `resources/misconceptions.csv`，流程不变。

## 1. 快速开始

Windows（PowerShell）：

```powershell
$env:PYTHONIOENCODING = 'utf-8'
py -3 scripts\run.py --input examples\c02 --out out\c02 --example
py -3 scripts\selfcheck.py --result examples\example_result.json
```

Linux / macOS：

```bash
# 建表（C02 示例，输出带 EXAMPLE=true）
python scripts/run.py --input examples/c02 --out out/c02 --example

# 旧表审核（C01 示例）
python scripts/run.py --input examples/c01 --out out/c01 --example

# 按变更请求维护（C03 示例）
python scripts/run.py --input examples/c03 --out out/c03 --example

# 平台默认路径：自动找 /input、cases/* 或 environment/cases/*，输出到 /app/output（Windows 为 ./output）
python scripts/run.py
```

自检：

```bash
python scripts/selfcheck.py --result examples/example_result.json   # 必须 ok: True，退出 0
python scripts/selfcheck.py --selftest                              # 10 个夹具
python scripts/selfcheck.py --result /app/output/result.json --formal  # 正式产出不得带 EXAMPLE
```

## 2. 输入长什么样

最小输入是一个目录，含 `input.json`：

```json
{
  "case_id": "C02",
  "case_type": "c02_build",
  "domain": "多孔材料的气体吸附与孔结构表征",
  "quantity_target": 6,
  "sources": "sources.json",
  "materials": ["source-cards/S01.md", "source-cards/S02.md"]
}
```

可选文件：

- `sources.json`：`source_id` / `title` / `year` / `doi` / `file` / `access`
- `source-cards/*.md`：短引文 + 位置，frontmatter 可写 `source_id`、`title`、`year`
- `existing-library.json`：旧表（C01/C03）
- `existing-evidence.json`：旧证据（C01/C03，也可内嵌在 `existing-library.json` 的 `evidence` 中）
- `change-requests.json`：变更请求（C03）
- `brief.json`：领域、主题清单、数量目标（C02）

`input.json` 里的 `case_type` 可省略，脚本按“有变更请求 → C03；有旧表 → C01；否则 C02”判断。

## 3. 输出

运行后在输出目录得到：

```
result.json      全量结果（status / terms / candidates / issues / changes / evidence / uncertainty / change_log / requests_handled）
terms.json       术语主表
terms.csv        与 terms.json 同内容，UTF-8
pending.json     待补证表
sources.json     来源与实际阅读状态
evidence.json    逐条证据（引句 + 位置 + 关联条目）
changes.json     修改记录（before / after / reason / basis）
run-log.json     步骤、输入、输出、限制
summary.md       人读摘要
style_rules.md   译名取舍规则
```

术语条目示例：

```json
{
  "term_id": "PM016",
  "zh": "孔容",
  "en": "pore volume",
  "abbr": "",
  "domain": "孔结构",
  "definition": "单位质量固体的孔道体积。",
  "boundary": "与孔径（长度）区分；报告时注明测试方法。",
  "variants": ["孔体积"],
  "wrong": ["孔径"],
  "wrong_reason": "孔径是长度尺度，孔容是体积。",
  "evidence_ids": ["E0001"],
  "source": "合成示例来源卡一：氮吸附等温线与比表面积（2024） · §2 孔结构参数 ¶1",
  "confidence": "high",
  "mapping_basis": "parallel_quote",
  "review_status": "unreviewed",
  "status": "collected"
}
```

## 4. 三种案例

| 案例 | 入口 | 主要动作 | 关键产物 |
| --- | --- | --- | --- |
| C01 旧表审核 | `existing-library.json`（含 `evidence`，也兼容独立 `existing-evidence.json`） | 查重复、错译、缺证据、悬空证据、引文不可回查、定义/边界缺失 | `issues` + 修订后的 `terms` + `pending` + `changes` |
| C02 公开建表 | `brief.json` + `source-cards/` | 抽词、定译名、写定义与边界、挂证据 | `terms` + `pending` + `evidence` |
| C03 维护 | 旧表 + `change-requests.json` | 孔容对应、重复词形、删除条目、同一论文入口、孔宽边界、新增回滞环、未取得全文 | 新版本 `terms` + `changes` + `uncertainty` |

`examples/` 下三套输入与来源卡全部是合成材料（标题含“合成示例”，`note` 标明非真实文献），只用于流程演示和自检。C01 埋了孔容/孔宽误写 `pore diameter`、孔体积重复、回滞环无证据等坑；C03 埋了同一论文双入口、回滞环待补证和未取得全文；示例数字（852 m2/g、0.62 cm3/g）不得带进正式结果。

## 5. 判定规则（要点）

1. **引句逐字**：`evidence.quote` 必须能在来源材料中逐字找到；找不到进 `pending`，不改写成“意思相近”。
2. **位置必填**：页码 / 章节 / 段号 / 图表编号至少一个；`source` 为“文献标题 + 位置”。
3. **单语降级**：只有中文或只有英文时 `confidence` 不高于 `medium`，除非译名来自 IUPAC/GB 标准。
4. **别名与错译分开**：`variants` 放可接受写法；`wrong` 放明确错误并写原因。
5. **不编造**：找不到就 `not_reported`；未读全文就写 `uncertainty`，不冒充已核对。
6. **四态**：`success` / `partial` / `cannot_determine` / `refused`；降级必须写 `uncertainty`。

完整规则见 `resources/style_rules.md`，字段定义见 `resources/output_schema.md`，证据口径见 `resources/evidence_policy.md`。

## 6. 换一个领域

1. 复制 `resources/lexicon.csv`，按同样列名换成目标领域词条（`id,zh,en,abbr,domain,definition,boundary,variants,wrong,wrong_reason,confidence,prior`）。
2. 复制 `resources/misconceptions.csv`，列出该领域最常见的错译对。
3. 用目标领域的 `input.json` + `source-cards/` 跑一遍，按 `selfcheck` 修到通过。
4. 不要为了凑数量把没有证据的词写进主表；主表只收 `confidence` 与证据都过关的条目。

## 7. 已知限制

- 词表是领域先验，不覆盖所有子方向；词表外的术语只能靠括注对进入 `pending`，需要人工补证。
- 只做可解码文本材料（`.md/.txt/.json/.csv`）；PDF 不默认解析，不 OCR、不猜文字层，需要先转成文本。
- 引文匹配按空白与全半角归一化，不做语义改写匹配；同义改写不算“逐字”。
- C03 的请求分类依赖关键词（孔容、合并、删除、入口、孔宽、回滞、全文）；措辞差异过大时可能落到 `unknown`，会在 `uncertainty` 提示人工处理。
- 数量目标是验收基准，不是凑数配额；材料不足时输出 `partial`，不为了达标编造。

## 8. 目录

```
SKILL.md                 技能说明（YAML frontmatter）
README.md                本文件
NOTES.md                 设计取舍、自测记录、风险
SUBMISSION.md            提交说明（好任务 / 好作品 / 好效果）
scripts/                 common / locate / corpus / lexicon / extract / audit / maintain / pipeline / run / selfcheck
resources/               lexicon.csv / misconceptions.csv / style_rules.md / output_schema.md / evidence_policy.md
environment/             resources.yaml 运行时与包体声明
examples/                c01 / c02 / c03 三个合成示例与 example_result.json
GITHUB_URL.txt           本作品在公开仓库中的位置
```
