# 查询模板（≥6 个，可直接运行）

所有模板都由 `scripts/query_graph.py` 实际执行，输出可直接并入 `result.json.queries[]`。命令中的图文件可以是 `result.json` 或 `graph-draft.json`。

## 模板 1｜方法 → 材料

```bash
python3 scripts/query_graph.py --graph /app/work/graph-draft.json \
  --path "Method>uses>Material" --query "哪些方法使用了哪些材料？" \
  --save /app/work/query-records.json
```

预期返回：若干条 `Method --uses--> Material` 路径；`hits` 含边与目标节点；`evidence` 每条带引句。若无命中，`answer` 写"未匹配到路径"。

## 模板 2｜实验 → 测量指标

```bash
python3 scripts/query_graph.py --graph /app/work/graph-draft.json \
  --path "Experiment>measures>Metric" --query "实验通过什么测量什么指标？"
```

预期返回：`Experiment --measures--> Metric`。若原文只写"报告了"而无测量动作，改用来源过滤 + 关键词查询，不要硬套。

## 模板 3｜发现 → 指标值

```bash
python3 scripts/query_graph.py --graph /app/work/graph-draft.json \
  --path "Finding>reports_value_of>Metric" --query "各发现报告了哪些指标值？"
```

预期返回：每个 Finding 指向的 Metric；`evidence` 引句应含具体数值或方向。

## 模板 4｜局限清单

```bash
python3 scripts/query_graph.py --graph /app/work/graph-draft.json \
  --node-type "Limitation" --query "两篇论文各自承认哪些局限？"
```

预期返回：所有 `Limitation` 节点及其 `limits` 边（端点过滤自动生效）。若为空，说明原文未自述局限，写进 `uncertainties`，不要补造。

## 模板 5｜按来源过滤（分篇核对）

```bash
python3 scripts/query_graph.py --graph /app/work/graph-draft.json \
  --source secondary --node-type "Method,Material" \
  --query "第二篇论文用了哪些方法与材料？"
```

预期返回：仅 `source_id=secondary` 的节点；用于检查是否把第一篇内容套到第二篇。

## 模板 6｜关键词证据检索

```bash
python3 scripts/query_graph.py --graph /app/work/graph-draft.json \
  --keyword "blistering" --query "哪些证据涉及起泡？"
```

预期返回：label/quote/id 命中关键词的节点与边；适合查冲突、查"未报告"。

## 模板 7｜单节点邻域（1–2 跳）

```bash
python3 scripts/query_graph.py --graph /app/work/graph-draft.json \
  --from-node n-p2 --depth 2 --query "该方法的上下游关系是什么？"
```

预期返回：该节点的入边与出边、邻居节点；用于人工复核方向是否反了。

## 模板 8｜两跳路径（实验→发现→指标）

```bash
python3 scripts/query_graph.py --graph /app/work/graph-draft.json \
  --path "Experiment>reports>Finding>reports_value_of>Metric" \
  --query "哪个实验报告了哪个发现，该发现对应哪个指标？"
```

预期返回：`Experiment --reports--> Finding --reports_value_of--> Metric` 的两跳链路；用于核对结果归属与指标值是否接上。

## 结果形态

每条查询记录固定为：

```json
{"query":"…","executed":true,"engine":"query_graph.py --path …",
 "hits":[{"kind":"edge","id":"e-p1"},{"kind":"node","id":"n-p3"}],
 "answer":"2 path(s): zinc-rich epoxy primer(Method) --uses--> zinc dust filler (Material); …",
 "evidence":[{"kind":"edge","id":"e-p1","paragraph_id":"PRI-P01","quote":"…"}]}
```

## 使用约束

- **至少 3 条**，且 `executed: true`；`hits` 必须指向图里真实存在的 id。
- 查询要有区分度：覆盖不同关系类型/不同来源，不要三条都是同一类过滤。
- 无命中的查询也要保留，`answer` 如实说明"未匹配"，并在 `uncertainties` 说明是图缺该关系还是材料未报告。
- 不得手写"预期答案"冒充执行结果；记录必须来自脚本输出。
