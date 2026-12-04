# 功效与样本量指南

## 1. 为什么必须算

评分把「样本量是否有依据」当作硬点。先写 n=3 再补「预实验表明」，属于倒推，容易被识别为编造。正确顺序：

1. 从文献/预实验/案例约束取 Δ（最小可检测差异）与 σ（标准差）；
2. 定 α（默认 0.05 双侧）、power（默认 0.80）；
3. 用 `power.py` 算 n；
4. 把 n 写进组，把输入与结果写进 `readout.sample_size_basis`；
5. 若 Δ/σ 是假设，进 `uncertainties` 并给预实验复核方案。

## 2. 四种设计

### 两组独立 t

\[
n/\text{组}=\left\lceil 2\left(\frac{z_{1-\alpha/2}+z_{power}}{\Delta/\sigma}\right)^2\right\rceil
\]

`power_spec`: `{"design":"two_sample","delta":0.5,"sd":1.0}`

### 配对 t

\[
n=\left\lceil\left(\frac{(z_{1-\alpha/2}+z_{power})\sigma_{diff}}{\Delta}\right)^2\right\rceil
\]

`power_spec`: `{"design":"paired","delta":0.2,"sd_diff":0.25}`

### 两组比例

\[
n/\text{组}=\left\lceil\frac{\left(z_{1-\alpha/2}\sqrt{2\bar p(1-\bar p)}+z_{power}\sqrt{p_1(1-p_1)+p_2(1-p_2)}\right)^2}{(p_1-p_2)^2}\right\rceil
\]

`power_spec`: `{"design":"proportion","p1":0.6,"p2":0.3}`

### 多组（Bonferroni 保守）

\[
\alpha'=\frac{\alpha}{k(k-1)/2}
\]

再按两组 t 公式算 n/组。`power_spec`: `{"design":"k_group","k":4,"delta":0.35,"sd":0.12}`

## 3. `power.py` 的蒙特卡洛

解析公式假设正态、方差齐；小样本或方差不齐时可能偏乐观。脚本做三步：

1. 解析初值 \(n_0\)；
2. 在 \(n_0-2\) 到 \(n_0+8\) 逐点用固定种子模拟：零分布校准双侧临界值（95% 分位），再算备择分布超过临界值的比例；
3. 选达到目标的最小 n，用 20k 次复算最终功效与 95% CI。

输出里的 `reps`、`seed`、`critical_value`、`formula`、`assumptions` 都要保留，便于复核。

## 4. 怎么读结果

```json
{"n_per_group": 6, "n_total": 24, "achieved_power": 0.88,
 "power_target": 0.8, "sufficient": true, "analytic_n_per_group": 3}
```

- `n_per_group`：写进每组；多组时 `n_total = n × k`。
- `achieved_power`：最终复算值，不是目标值；报告写「达到 0.88」。
- `analytic_n_per_group` 只作参考；最终以蒙特卡洛为准。
- `sufficient=false`：要么加 n，要么降低 Δ 预期，重跑；不要硬写 0.8。

## 5. 参数从哪来

| 来源 | 写法 | 可信度 |
|---|---|---|
| 文献 | `{"source":"source:S1","basis":"literature"}` + 原文引句 | 高，需回验 |
| 预实验 | 写 n、均值、SD、日期 | 最高 |
| 设备/试剂手册 | 写型号、页码 | 中，只证明可测范围 |
| 案例约束 | `case:路径` | 高，但可能不是科学最优 |
| 假设 | `basis:"assumption"` | 低，必须进 uncertainties |

常见默认（仅在无更好依据时）：α=0.05 双侧、power=0.80、Δ=文献报告效应的 80%、σ=文献 SD。不要默认 σ=0.1。

## 6. 不能只用 t 的场景

- 多组比较：不能反复 t，必须 ANOVA + 校正；
- 重复测量：混合模型/GEE，n 指独立个体数；
- 比例/生存：用对应公式，不套 t；
- 非劣效/等效：单侧 α，公式不同；
- 配对：用差值 SD，不是两组 SD 的平均。

## 7. 报告模板

> 样本量：`power.py`，design=k_group，k=4，Δ=0.35 d^-1，σ=0.12 d^-1（文献假设），α=0.05，Bonferroni α'=0.0083，target power=0.80。解析 n=3，蒙特卡洛校准后每组 n=6，总 24 瓶，达到功效 0.88（95% CI 0.86–0.90）。σ 与 Δ 为假设值，已列入 uncertainties，正式实验前用 3 瓶预实验复核。

## 8. 常见错误

- n 写 3 但 power 算 6，`consistency` 会报 `power_n_matches` 失败；
- 多组仍用 α=0.05 不校正，功效虚高；
- 把 technical replicate 当 biological replicate，n 虚高；
- σ 用 SEM 而不是 SD；
- 只写「n=6（经验）」不写依据。
