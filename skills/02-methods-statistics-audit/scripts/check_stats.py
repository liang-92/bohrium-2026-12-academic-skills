#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_stats.py - deterministic statistics-reporting checks over an audit index.

Reads /app/work/index.json (from build_index.py) and writes rule_findings.json.
Every finding carries a pid + verbatim quote so it can be re-checked.
Rules are deliberately conservative: when in doubt, emit `insufficient_evidence`
instead of asserting a defect.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_core import norm, sentences  # noqa: E402

PVAL = re.compile(r"\b[pP]\s*(=|>|<|≤|≥)\s*([0-9]*\.?[0-9]+(?:e-?\d+)?)")
CI = re.compile(r"95%\s*(?:CI|confidence interval)[^;]{0,60}|CI\s*[:=]\s*\[[^\]]{0,60}\]", re.I)
NVAL = re.compile(r"\b[nN]\s*=\s*(\d+)\b")
NTOTAL = re.compile(r"\b(?:a total of|total of|included|enrolled|recruited)?\s*(\d{2,6})\s+"
                    r"(patients|participants|subjects|individuals|records|cases|samples)\b", re.I)
PCT_N = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*\(\s*[nN]\s*=\s*(\d+)\s*\)")
TESTS = re.compile(
    r"\b(t[- ]test|ANOVA|chi[- ]?square|χ2|Mann[- ]Whitney|Wilcoxon|Kruskal[- ]Wallis|"
    r"linear regression|logistic regression|mixed[- ]effects|ANCOVA|Fisher)\b", re.I)
MULT = re.compile(r"\b(Bonferroni|Holm|Tukey|Dunnett|Scheff[eé]|FDR|Benjamini[- ]Hochberg)\b", re.I)
POWER = re.compile(r"\b(power analysis|a priori|G\*Power|Cohen'?s d|eta[- ]squared|effect size|"
                   r"odds ratio|hazard ratio)\b", re.I)
DESIGN_OBS = re.compile(r"\b(cross[- ]sectional|observational|retrospective|survey|case[- ]control)\b", re.I)
CAUSAL = re.compile(r"\b(causes?|caused by|leads? to|results? in|drives?|determines?)\b", re.I)
NORMAL = re.compile(r"\b(non[- ]normal|not normally distributed|skewed|ordinal)\b", re.I)
GROUPS = re.compile(r"\b(three|four|five|\d+)\s+(groups?|arms?|conditions?|cohorts?)\b", re.I)


def blocks(index):
    return index["blocks"]


def find_block(index, pid):
    for b in blocks(index):
        if b["pid"] == pid:
            return b
    return None


def anchor_of(block, pid):
    section = block.get("section") or "Body"
    page = block.get("page")
    return ("p%s / %s / %s" % (page, section, pid)) if page else ("%s / %s" % (section, pid))


def mk(fid, facet, typ, sev, block, quote, finding, basis, fix, conf=0.9, related=None):
    return {
        "id": fid,
        "facet": facet,
        "type": typ,
        "severity": sev,
        "location": {
            "pid": block["pid"],
            "section": block.get("section"),
            "page": block.get("page"),
            "anchor": anchor_of(block, block["pid"]),
            "quote": quote,
        },
        "finding": finding,
        "basis": basis,
        "fix": fix,
        "confidence": conf,
        "related_locations": related or [],
        "source": "rule",
    }


DESIGN_INT = re.compile(r"\b(randomi[sz]ed|RCT|trial|intervention|treated|treatment group|"
                        r"allocated|assigned to|placebo|controlled study)\b", re.I)
LIMITATION = re.compile(r"(limitation|局限|cannot (be )?(infer|establish) causal|"
                        r"no causal inference|association only|仅为关联|不能推断因果)", re.I)
SUBGROUP = re.compile(r"\b(among|of those|subgroup|stratum|in the .{0,20} group)\b", re.I)


def doc_text(index):
    return norm(" ".join(it["sentence"] for it in index["items"]))


def rule_p_without_test(index):
    # guard: if the manuscript names a test anywhere (usually Methods), a missing name in one
    # result sentence is a reporting nit, not a defect; report only when the test is nowhere.
    if TESTS.search(doc_text(index)):
        return []
    out = []
    for it in index["items"]:
        if not it.get("p_value") or it.get("test"):
            continue
        s = it["sentence"]
        if TESTS.search(s):
            continue
        b = find_block(index, it["pid"])
        if not b:
            continue
        out.append(mk("R-P1", "statistics", "norm_violation", "minor", b, s,
                      "报告了 p 值，但全篇没有给出任何检验方法或检验统计量，读者无法复核。",
                      "规则 S1：p 值必须能对应到具体检验（全篇检索无检验名）",
                      "在该句后补检验名与统计量（如 t(%d)=…, p=…）并注明单/双侧；表注中给出检验方法。",
                      0.85))
    return out[:2]


def rule_ci_p(index):
    out = []
    for it in index["items"]:
        if not it.get("ci") or not it.get("p_value"):
            continue
        s = it["sentence"]
        m = CI.search(s)
        if not m:
            continue
        seg = m.group(0)
        body = re.sub(r"^95%\s*(?:CI|confidence interval)\s*[:=]?\s*", "", seg, flags=re.I)
        nums = re.findall(r"-?\d+(?:\.\d+)?", body)
        if len(nums) < 2:
            continue
        lo, hi = float(nums[0]), float(nums[1])
        pm = PVAL.search(s)
        if not pm:
            continue
        sig = (pm.group(1) in ("<", "≤") and float(pm.group(2)) <= 0.05) or (
            pm.group(1) == "=" and float(pm.group(2)) < 0.05)
        if lo <= 0 <= hi and sig:
            b = find_block(index, it["pid"])
            if b:
                out.append(mk("R-P2", "statistics", "error", "major", b, s,
                              "95% CI 跨 0（含无效值）却报告 p<0.05，区间与显著性结论矛盾。",
                              "规则 S2：CI 与 p 值必须方向一致",
                              "核对原始输出：若 CI 正确，则应改为不显著并下调结论；若 p 正确，应重算 CI 并在正文给出检验方法与自由度。",
                              0.9))
    return out


def rule_multiplicity(index):
    joined = doc_text(index)
    if MULT.search(joined):
        return []
    out = []
    # hard structural defect: pairwise t tests across >=3 groups (an exploratory label does not fix it)
    pair = None
    for it in index["items"]:
        s = it["sentence"]
        if re.search(r"\b(three|four|five)\s+(groups?|arms?|conditions?)\b", s, re.I) and re.search(
                r"\bt[- ]tests?\b", s, re.I) and not re.search(r"ANOVA", joined, re.I):
            pair = it
            break
    if pair:
        b = find_block(index, pair["pid"])
        if b:
            out.append(mk("R-P3a", "statistics", "error", "major", b, pair["sentence"],
                          "多组（≥3）比较使用两两 t 检验，未做整体检验或校正，族错误率会膨胀。",
                          "规则 S3b：≥3 组应先做 ANOVA/非参整体检验，再做校正后的两两比较",
                          "改为单因素 ANOVA（或 Kruskal–Wallis）＋事后检验（Tukey/Holm），并在方法段写清校正族。",
                          0.9))
    if out:
        return out
    if re.search(r"(exploratory|探索性|sensitivity analysis|敏感性分析)", joined, re.I):
        # pre-declared exploratory analysis does not need family-wise correction
        return []
    # >=3 groups present, no correction method, and no overall test either
    groups = [it for it in index["items"] if GROUPS.search(it["sentence"])]
    if groups and not re.search(r"\b(ANOVA|Kruskal|mixed[- ]effects|omnibus)\b", joined, re.I):
        it = groups[0]
        b = find_block(index, it["pid"])
        if b:
            out.append(mk("R-P3", "statistics", "insufficient_evidence", "major", b, it["sentence"],
                          "存在多组比较，但全篇既无整体检验也无多重比较校正方法。",
                          "规则 S3：≥3 组比较需报告整体检验与校正方法（Bonferroni/Holm/Tukey/FDR）",
                          "在统计方法段补一句校正方法与族错误率控制策略；若未校正，把相关结论标为探索性。",
                          0.8))
    return out


def rule_sample_size(index):
    joined = doc_text(index)
    if POWER.search(joined):
        return []
    # guard: a priori power analysis is expected for interventional designs; for observational
    # studies the actionable point is sample-size justification, reported as info not minor.
    interventional = bool(DESIGN_INT.search(joined))
    target = next((it for it in index["items"] if it.get("n") or NTOTAL.search(it["sentence"])), None)
    if not target:
        return []
    b = find_block(index, target["pid"])
    if not b:
        return []
    if not interventional:
        return [mk("R-P4b", "samplesize", "reporting_gap", "info", b, target["sentence"],
                   "观察性研究未说明样本量/可及样本的确定方式（非必须做功效分析，但应交代来源）。",
                   "规则 S4b：观察性研究需说明样本来源与时间窗，不强制功效分析",
                   "补一句样本来源（连续入组/便利抽样/数据库时间窗）与是否做过可行性估计。",
                   0.7)]
    return [mk("R-P4", "samplesize", "insufficient_evidence", "minor", b, target["sentence"],
               "给出样本量但未报告样本量依据（功效分析、效应量假设或预算约束）。",
               "规则 S4：干预性研究的样本量需交代功效分析参数",
               "补一句样本量确定方式：功效分析参数（效应量、α、power）或可及样本/时间窗限制；若为便利样本，明确写 limitation。",
               0.8)]


def rule_test_design(index):
    out = []
    joined = norm(" ".join(it["sentence"] for it in index["items"]))
    for it in index["items"]:
        s = it["sentence"]
        if not it.get("test"):
            continue
        low = s.lower()
        bad = None
        why = ""
        if NORMAL.search(joined) and re.search(r"\b(t[- ]test|ANOVA)\b", low):
            bad = "对非正态/有序数据使用参数检验"
            why = "规则 S5：非正态小样本应改用秩检验或说明稳健性"
        elif re.search(r"repeated[- ]measures|within[- ]subject", joined) and re.search(
                r"\b(independent[- ]samples t|two[- ]sample t)\b", low):
            bad = "重复测量设计却用独立样本检验"
            why = "规则 S5：重复测量需用配对/混合模型"
        elif re.search(r"\b(count|counts|frequency)\b", joined) and re.search(r"\bt[- ]test\b", low):
            bad = "计数数据使用 t 检验"
            why = "规则 S5：计数数据宜用泊松/负二项或卡方"
        if bad:
            b = find_block(index, it["pid"])
            if b:
                out.append(mk("R-P5", "statistics", "error", "major", b, s,
                              bad + "：" + s[:80],
                              why,
                              "改写为匹配设计的检验（配对 t/Wilcoxon、混合模型、卡方或泊松回归），并在方法段说明选择理由。",
                              0.8))
    return out


def _n_values(sentence):
    vals = [int(x) for x in NVAL.findall(sentence)]
    vals += [int(m.group(1)) for m in NTOTAL.finditer(sentence)]
    return vals


ROLE_SKIP = re.compile(r"\b(per group|per arm|each group|each arm|required|needed|assuming|"
                       r"power|planned|discontinu|withdrew|lost to follow|dropout|dropped out)\b", re.I)
ROLE_ENROLL = re.compile(r"\b(randomi[sz]ed|enrolled|recruited|assigned)\b", re.I)
ROLE_ANALYSIS = re.compile(r"\b(analy[sz]ed|in the analysis|included in the analysis|"
                           r"available for analysis|intention[- ]to[- ]treat)\b", re.I)


def _role(sentence):
    if ROLE_ANALYSIS.search(sentence):
        return "analysis"
    if ROLE_ENROLL.search(sentence):
        return "enroll"
    return "unclear"


def rule_n_inconsistent(index):
    """Report only when two n values play the same role and cannot be reconciled as group/total."""
    vals = []
    for it in index["items"]:
        s = it["sentence"]
        if ROLE_SKIP.search(s):
            continue
        for n in _n_values(s):
            vals.append((n, _role(s), it))
    if len(vals) < 2:
        return []
    by_role = {}
    for n, role, it in vals:
        by_role.setdefault(role, []).append((n, it))
    conflict = None
    for role, items in by_role.items():
        nums = sorted({n for n, _ in items})
        if len(nums) < 2:
            continue
        lo, hi = nums[0], nums[-1]
        if hi % lo <= 1 and hi >= lo * 2 - 1:      # total = k x group is consistent
            continue
        conflict = (role, nums, items)
        break
    if not conflict:
        # cross-role: enrollment vs analysis may legitimately differ, so only flag when both are unclear
        unclear = sorted({n for n, role, _ in vals if role == "unclear"})
        if len(unclear) >= 2:
            lo, hi = unclear[0], unclear[-1]
            if not (hi >= lo * 2 - 1 and hi % lo <= 1):
                conflict = ("unclear", unclear, [it for n, role, it in vals if role == "unclear"])
    if not conflict:
        return []
    role, nums, items = conflict
    it = items[0][1] if isinstance(items[0], tuple) else items[0]
    b = find_block(index, it["pid"])
    if not b:
        return []
    return [mk("R-P6", "reporting", "error", "major", b, it["sentence"],
               "同一口径下样本量互相矛盾（%s；role=%s），读者无法判断分析用的是哪个 n。" % (
                   ", ".join("n=%d" % v for v in nums), role),
               "规则 S6：同一口径（入组/分析/每组）的 n 必须一致，跨口径须显式说明",
               "统一 n 口径：分别写清入组、完成、纳入分析三个数并说明剔除与缺失；正文与表注同步修改。",
               0.85)]


def rule_pct_denominator(index):
    doc_total = None
    for it in index["items"]:
        for m in NTOTAL.finditer(it["sentence"]):
            v = int(m.group(1))
            doc_total = max(doc_total or 0, v)
    out = []
    for it in index["items"]:
        m = PCT_N.search(it["sentence"])
        if not m:
            continue
        if SUBGROUP.search(it["sentence"]):
            # percentages of a subgroup legitimately use a smaller denominator
            continue
        pct, k = float(m.group(1)), int(m.group(2))
        nvals = [n for n in _n_values(it["sentence"]) if n != k]
        total = nvals[0] if nvals else doc_total
        if not total or total <= 0:
            continue
        expect = pct / 100.0 * total
        if abs(expect - k) > max(1.0, 0.05 * k):
            b = find_block(index, it["pid"])
            if b:
                out.append(mk("R-P7", "reporting", "error", "major", b, it["sentence"],
                              "百分比与分母不匹配：%g%% × n=%d 应为 %.1f，却写 n=%d。" % (pct, total, expect, k),
                              "规则 S7：百分比必须能被 (n, 分母) 复算",
                              "核对原始计数：改百分比或改分母，并在表注给出分母定义（排除缺失/失访）。",
                              0.9))
    return out


def rule_causal_language(index):
    joined = doc_text(index)
    if not DESIGN_OBS.search(joined):
        return []
    # guard: if the authors already state they cannot infer causality, wording is a style issue
    declared_no_causal = bool(LIMITATION.search(joined))
    out = []
    for it in index["items"]:
        if not CAUSAL.search(it["sentence"]):
            continue
        if LIMITATION.search(it["sentence"]):
            continue
        in_claim_section = bool(re.search(r"discussion|abstract|conclusion|讨论|摘要|结论", it["section"] or "", re.I))
        if not (it.get("claim") or it.get("p_value") or in_claim_section):
            continue
        b = find_block(index, it["pid"])
        if not b:
            continue
        out.append(mk("R-P8", "statistics", "error", "minor" if declared_no_causal else "major", b,
                      it["sentence"],
                      "横断面/观察性设计使用因果措辞，超出设计可支持的推断强度。",
                      "规则 S8：观察性设计只能报告关联"
                      + ("（作者已在局限性中声明不能推断因果，故降为措辞一致性问题）" if declared_no_causal else ""),
                      "把 causes/leads to 改为 is associated with；在讨论中列出未测量的混杂因素，并说明不能推断因果。",
                      0.75 if declared_no_causal else 0.85))
    return out[:3]


EFFECT = re.compile(r"\b(OR|HR|RR|odds ratio|hazard ratio|risk ratio|beta|β|Cohen'?s d|"
                    r"effect size|mean difference|eta[- ]squared|R2|R²)\b", re.I)
MISSING = re.compile(r"(missing|缺失|imput|插补|excluded|排除|dropout|lost to follow|失访|"
                     r"withdrawn|complete[- ]case|完整案例|per[- ]protocol)", re.I)
CUTOFF = re.compile(r"(cut[- ]?off|cutoff|截断值|切点|dichotom|classified as|grouped as|"
                    r"divided into)\b", re.I)


def _first_block(index, section_hint):
    for b in blocks(index):
        if re.search(section_hint, b.get("section") or "", re.I):
            return b
    return blocks(index)[0] if blocks(index) else None


def rule_effect_size_gap(index):
    """Report-level gap: significance tests reported without effect size or CI."""
    p_items = [it for it in index["items"] if it.get("p_value")]
    if not p_items:
        return []
    joined = norm(" ".join(it["sentence"] for it in index["items"]))
    if EFFECT.search(joined) or CI.search(joined):
        return []
    b = find_block(index, p_items[0]["pid"])
    if not b:
        return []
    sev = "major" if len(p_items) >= 3 else "minor"
    return [mk("R-P9", "reporting", "reporting_gap", sev, b, p_items[0]["sentence"],
               "正文报告了显著性检验（%d 处 p 值），但未给出任何效应量与置信区间，读者无法判断差异的实际大小。" % len(p_items),
               "规则 S9：结果报告应同时给效应量（OR/HR/β/均值差）与 95% CI，而不只给 p 值",
               "在首个结果段补效应量及其 95% CI（并说明单位与模型），表 1/表 2 增加 Effect (95% CI) 列。",
               0.85)]


def rule_missing_data_gap(index):
    joined = norm(" ".join(it["sentence"] for it in index["items"]))
    if not (NVAL.search(joined) or NTOTAL.search(joined)):
        return []
    if MISSING.search(joined):
        return []
    b = _first_block(index, r"method|方法|材料")
    if not b:
        return []
    s = next((it["sentence"] for it in index["items"] if it["pid"] == b["pid"]), b["text"][:200])
    return [mk("R-P10", "variables", "reporting_gap", "minor", b, s,
               "方法部分给出样本量，但全篇未说明缺失值/失访/剔除的处理方式，无法判断分析样本是否完整。",
               "规则 S10：变量与分析样本必须有缺失值处理说明",
               "在方法末段补缺失机制、缺失比例、处理方法（完整案例/多重插补）与敏感性分析，并给出最终分析 n。",
               0.8)]


def rule_cutoff_unjustified(index):
    out = []
    for it in index["items"]:
        s = it["sentence"]
        if not CUTOFF.search(s) or not re.search(r"\d", s):
            continue
        if re.search(r"\[[0-9]+\]", s) or re.search(r"(defined as|定义|依据|according to|predefined|预先)", s, re.I):
            continue
        b = find_block(index, it["pid"])
        if not b:
            continue
        out.append(mk("R-P11", "variables", "reporting_gap", "minor", b, s,
                      "给出分组切点/分类阈值，但未说明来源（先验设定、文献依据或数据驱动）。",
                      "规则 S11：分类切点必须可追溯，数据驱动切点需说明并做敏感性分析",
                      "补一句切点依据并引用来源；若为数据驱动（如中位数/ROC），写明并报告替代切点的敏感性结果。",
                      0.75))
    return out[:2]


def rule_threshold_only_p(index):
    out = []
    for it in index["items"]:
        s = it["sentence"]
        m = re.search(r"[pP]\s*(<|≤)\s*0\.0[15]", s)
        if not m:
            continue
        if re.search(r"[pP]\s*=\s*0", s):
            continue
        b = find_block(index, it["pid"])
        if not b:
            continue
        out.append(mk("R-P12", "reporting", "norm_violation", "minor", b, s,
                      "只报告阈值（p%s0.0%s），未给精确 p 值，读者无法判断显著性强度。" % (m.group(1), m.group(0)[-1]),
                      "规则 S12：应报告精确 p 值（小于最小可报告值时写 p<...）",
                      "改为精确 p 值（如 p=0.032）；若软件只报阈值，注明所用检验与最小可报告精度。",
                      0.8))
    return out[:2]



def run(index):
    findings = []
    for fn in (rule_p_without_test, rule_ci_p, rule_multiplicity, rule_sample_size,
               rule_test_design, rule_n_inconsistent, rule_pct_denominator, rule_causal_language,
               rule_effect_size_gap, rule_missing_data_gap, rule_cutoff_unjustified,
               rule_threshold_only_p):
        findings.extend(fn(index))
    # collapse repeats of the same rule into one finding, keeping other locations as related
    by_key, uniq = {}, []
    for f in findings:
        key = (f["facet"], norm(f["finding"])[:24])
        if key in by_key:
            by_key[key]["related_locations"].append(
                {"pid": f["location"]["pid"], "quote": f["location"]["quote"],
                 "anchor": f["location"]["anchor"]})
            continue
        by_key[key] = f
        uniq.append(f)
    uniq.sort(key=lambda f: {"critical": 0, "major": 1, "minor": 2, "info": 3}[f["severity"]])
    for i, f in enumerate(uniq, 1):
        f["id"] = "R%02d" % i
    return uniq


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="/app/work/index.json")
    ap.add_argument("--out", default="/app/work/rule_findings.json")
    args = ap.parse_args(argv)
    index = json.load(open(args.index, encoding="utf-8"))
    findings = run(index)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump({"rule_findings": findings, "count": len(findings),
               "rules": ["S1 p无检验", "S2 CI/p矛盾", "S3 多重比较", "S4 样本量依据",
                         "S5 检验设计错配", "S6 n不一致", "S7 百分比分母", "S8 观察性因果措辞",
                         "S9 效应量/CI 缺失", "S10 缺失值处理未报告", "S11 切点无依据",
                         "S12 仅报阈值 p"]},
              open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"rule_findings": len(findings), "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
