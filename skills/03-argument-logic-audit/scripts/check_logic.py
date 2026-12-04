#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_logic.py - deterministic argument-integrity checks over an audit index.

Rules L1-L10 (including L4b). Conservative by design: emits `insufficient_evidence` when the text
alone cannot settle the question, never asserts a defect it cannot point to.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_core import norm, sentences  # noqa: E402

CLAIM = re.compile(
    r"\b(show|shows|showed|demonstrate|demonstrates|demonstrated|prove|proves|proved|"
    r"establish|establishes|established|confirm|confirms|confirmed|reveal|reveals|"
    r"indicate|indicates|suggest|suggests|find|finds|found|report|reports|conclude|concludes)\b", re.I)
CAUSAL = re.compile(r"\b(caus(?:e|es|ed|ing)|caused by|lead(?:s|ing)? to|led to|result(?:s|ed|ing)? in|"
                    r"driv(?:e|es|ing)|drove|driven|determin(?:e|es|ed|ing)|"
                    r"reduc(?:e|es|ed|ing)|lower(?:s|ed|ing)?|prevent(?:s|ed|ing)?)\b|"
                    r"导致|引起|造成|决定了|使得|降低|提高|预防", re.I)
ABS = re.compile(r"\b(always|never|all patients|every patient|universally|definitively)\b|"
                 r"所有患者|全部患者|无一例外", re.I)
CURE = re.compile(r"\b(cures|cured|eliminat(?:e|es|ed|ing))\b"
                  r"(?!\s+(?:rate|rates|fraction|proportion))|治愈", re.I)
OBS = re.compile(r"\b(cross[- ]sectional|observational|retrospective|prospective cohort|cohort|survey|"
                 r"case[- ]control|uncontrolled|single[- ]arm|no comparator)\b|横断面|观察性|回顾性|前瞻性队列|"
                 r"队列研究|病例对照|单臂|无对照", re.I)
HEDGE = re.compile(r"\b(may|might|could|possibly|potentially|suggest|suggests|appears?|likely)\b|"
                   r"should be interpreted with caution|preliminary|exploratory|可能|或许|提示|似乎|有待", re.I)
STRONG = re.compile(r"\b(demonstrat|prove|establish|confirm|show that|clearly|definitively)\w*\b|"
                    r"证明|证实|确定了|明确证明", re.I)
STRONG_VERB = re.compile(r"\b(prov(?:e|es|ed|ing)|establish(?:es|ed|ing)?|demonstrat(?:e|es|ed|ing)|"
                         r"confirm(?:s|ed|ing)?)\b", re.I)
CITE = re.compile(r"\[([0-9]+)(?:[,\-–]\s*[0-9]+)*\]")
TABLE_REF = re.compile(r"\b(Table|Fig\.?|Figure)\s*(\d+)\b", re.I)
PROMISE = re.compile(r"\b(we (aim|set out|investigate|examine|test|ask|hypothesi[sz]e)|"
                     r"this (study|paper|work) (aims|investigates|examines|asks|tests)|"
                     r"the (aim|goal|objective) of this)\b", re.I)
STOP = set("""the a an of and or in on for with to from by as at is are was were be been being this that these those
we our us it its their they them study paper work result results method methods data analysis analyses
aim aims aim investigate investigates examined examine test tests tested we i here also more most than such using used
can could may might not no all any some each other into within without between among across during after before
however therefore thus although while because if when where which who whom whose what how why
patients participants subjects group groups score scores outcome outcomes measure measures effect effects
change changes baseline followup follow-up significant difference differences""".split())


def find_block(index, pid):
    for b in index["blocks"]:
        if b["pid"] == pid:
            return b
    return None


def anchor(block):
    if block.get("page"):
        return "p%s / %s / %s" % (block.get("page"), block.get("section"), block["pid"])
    return "%s / %s" % (block.get("section") or "Body", block["pid"])


def mk(fid, facet, typ, sev, block, quote, finding, basis, fix, conf=0.85, related=None):
    return {"id": fid, "facet": facet, "type": typ, "severity": sev,
            "location": {"pid": block["pid"], "section": block.get("section"),
                         "page": block.get("page"), "anchor": anchor(block), "quote": quote},
            "finding": finding, "basis": basis, "fix": fix, "confidence": conf,
            "related_locations": related or [], "source": "rule"}


def section_kind(name):
    s = (name or "").lower()
    if re.search(r"abstract|摘要", s):
        return "abstract"
    if re.search(r"introduction|引言|前言|background", s):
        return "intro"
    if re.search(r"method|方法", s):
        return "method"
    if re.search(r"result|结果", s):
        return "result"
    if re.search(r"discussion|讨论", s):
        return "discussion"
    if re.search(r"conclusion|结论", s):
        return "conclusion"
    if re.search(r"reference|参考文献", s):
        return "refs"
    return "other"


def rule_overreach(index):
    items = [it for it in index["items"] if section_kind(it["section"]) != "refs"]
    joined = norm(" ".join(it["sentence"] for it in items))
    # design strength is stated in the abstract/methods; an RCT cited in the introduction
    # does not turn this study into a trial.
    design = " ".join(it["sentence"] for it in items
                      if section_kind(it["section"]) in ("abstract", "method")
                      or re.search(r"title|标题", it.get("section") or "", re.I)) or joined
    if not OBS.search(joined):
        return []
    if re.search(r"(?<!non)(?<!non-)(?<!non )randomi[sz]ed|randomly assigned|\bRCT\b|随机对照|随机分组",
                 design, re.I) and not re.search(
            r"cross[- ]sectional|observational|retrospective|survey|case[- ]control|single[- ]arm|"
            r"no comparator|横断面|观察性|回顾性|病例对照|无对照|单臂", design, re.I):
        # a randomized trial supports causal claims even when it calls its sample a cohort
        return []
    out = []
    for it in index["items"]:
        if not (CAUSAL.search(it["sentence"]) or ABS.search(it["sentence"])
                or STRONG_VERB.search(it["sentence"]) or CURE.search(it["sentence"])):
            continue
        if HEDGE.search(it["sentence"]) and not ABS.search(it["sentence"]):
            # a hedged claim is not an overreach
            continue
        if re.search(r"\b(completed|were enrolled|received|underwent|were included|followed up|attended)\b|"
                     r"完成|接受|纳入|随访", it["sentence"], re.I) and not (
                CAUSAL.search(it["sentence"]) or STRONG_VERB.search(it["sentence"])
                or CURE.search(it["sentence"])):
            # "all patients completed follow-up" is a procedural fact, not an absolute claim
            continue
        if re.search(r"(et al\.|\[\d+\]|\(\d{4}\))", it["sentence"]) and not re.search(
                r"\b(we|our|this study|present study)\b", it["sentence"], re.I):
            # a cited claim is someone else's wording, not the author's overreach
            continue
        if section_kind(it["section"]) not in ("abstract", "discussion", "conclusion"):
            continue
        b = find_block(index, it["pid"])
        if not b:
            continue
        word = (CAUSAL.search(it["sentence"]) or ABS.search(it["sentence"])
                or STRONG_VERB.search(it["sentence"]) or CURE.search(it["sentence"]))
        out.append(mk("R-L1", "claim_overreach", "error", "major", b, it["sentence"],
                      "观察性/无对照设计却使用「%s」这类强断言，结论强度超出设计。" % word.group(0),
                      "规则 L1：设计类型（observation）与主张强度不匹配",
                      "把因果/绝对措辞改为关联措辞（associated with / consistent with），并把强断言降级为“preliminary evidence suggests”。",
                      0.9))
    return out[:4]


def rule_citation_range(index):
    refs = 0
    numbered = []
    in_refs = False
    for b in index["blocks"]:
        if section_kind(b["section"]) == "refs":
            in_refs = True
        if not in_refs:
            continue
        for m in re.finditer(r"(?:^|\s)\[(\d+)\]", b["text"]):
            refs = max(refs, int(m.group(1)))
        for m in re.finditer(r"(?:^|\s)(\d{1,3})\.\s+(?:[A-Z][A-Za-z\-]{1,}|"
                             r"(?:van|de|der|von|del|di|da)\s+[A-Z])", b["text"]):
            # numbered reference list ("1. Smith J. ...") without square brackets
            numbered.append(int(m.group(1)))
    if numbered:
        limit = max(10, 3 * len(numbered))
        refs = max([refs] + [n for n in numbered if n <= limit])
    if refs == 0:
        return []
    max_cited = 0
    where = None
    for it in index["items"]:
        if section_kind(it["section"]) == "refs":
            continue
        for m in CITE.finditer(it["sentence"]):
            v = max(int(x) for x in re.findall(r"\d+", m.group(0)) or [0])
            if v > max_cited:
                max_cited, where = v, it
    if max_cited <= refs or not where:
        return []
    b = find_block(index, where["pid"])
    if not b:
        return []
    return [mk("R-L2", "citation_unsupported", "error", "major", b, where["sentence"],
               "正文引用编号 [%d] 超出参考文献列表（列表最大 [%d]），存在悬空引用。" % (max_cited, refs),
               "规则 L2：引用编号必须落在参考文献条目范围内",
               "补齐缺失条目或修正编号；同时核对被引文献是否真的支持该句主张。",
               0.9)]


def _keywords(text):
    words = re.findall(r"[A-Za-z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff\-]{3,}", text)
    return {w.lower() for w in words if w.lower() not in STOP}


def rule_promise_delivery(index):
    promises = []
    for it in index["items"]:
        if section_kind(it["section"]) == "intro" and PROMISE.search(it["sentence"]):
            promises.append(it)
    if not promises:
        return []
    result_kw = set()
    for it in index["items"]:
        if section_kind(it["section"]) in ("result", "discussion", "conclusion"):
            result_kw |= _keywords(it["sentence"])
    out = []
    for it in promises[:3]:
        kw = _keywords(it["sentence"]) - {"study", "paper", "aim", "investigate", "examine", "test"}
        if len(kw) < 2:
            continue
        hit = len(kw & result_kw) / float(len(kw))
        if hit >= 0.34:
            continue
        b = find_block(index, it["pid"])
        if not b:
            continue
        out.append(mk("R-L3", "section_mismatch", "error", "major", b, it["sentence"],
                      "引言承诺的研究问题在结果/讨论中没有对应交付（关键词命中 %.0f%%）。" % (hit * 100),
                      "规则 L3：引言承诺项需在结果或讨论中出现对应内容",
                      "二选一：在结果补对应分析，或改写引言把承诺收窄到实际交付的问题。",
                      0.75))
    return out


def rule_abstract_numbers(index):
    abs_nums, res_nums = set(), set()
    abs_items, res_items = [], []
    for it in index["items"]:
        nums = re.findall(r"\d+(?:\.\d+)?%|\d+\.\d+", it["sentence"])
        kind = section_kind(it["section"])
        if kind == "abstract":
            abs_nums |= set(nums)
            if nums:
                abs_items.append((it, nums))
        elif kind in ("result", "discussion"):
            res_nums |= set(nums)
            if nums:
                res_items.append((it, nums))
    missing = sorted(abs_nums - res_nums)
    if not missing:
        return []
    it = next((i for i in index["items"] if section_kind(i["section"]) == "abstract"
               and any(n in i["sentence"] for n in missing)), None)
    if not it:
        return []
    b = find_block(index, it["pid"])
    if not b:
        return []

    # L4b：同一指标在摘要与结果各有一个百分数、但取值不同——这是"数值打架"，不是"漏报"
    def toks(s):
        return {w for w in re.findall(r"[a-zA-Z\u4e00-\u9fff]{3,}", s.lower())
                if w not in ("the", "and", "with", "for", "was", "were", "that", "this")}

    abs_pct = [n for n in missing if n.endswith("%")]
    if abs_pct:
        a_tok = toks(it["sentence"])
        best, best_ov = None, 0
        for rit, rnums in res_items:
            if not _same_metric(it["sentence"], rit["sentence"]):
                continue
            ov = len(a_tok & toks(rit["sentence"]))
            if best is None or ov > best_ov:
                best, best_ov = (rit, rnums), ov
        if best:
            rit, rnums = best
            rpct = [n for n in rnums if n.endswith("%") and n not in abs_nums]
            if rpct and not (set(abs_pct) & set(rpct)):
                rb = find_block(index, rit["pid"])
                if rb:
                    return [mk("R-L4b", "fact_error", "error", "major", b, it["sentence"],
                               "摘要写 %s，结果段同一指标写 %s，两处数值不一致。"
                               % (", ".join(abs_pct[:3]), ", ".join(rpct[:3])),
                               "规则 L4b：同一指标在摘要与结果的取值必须一致",
                               "以结果表的原始统计量为准回改摘要；若两处口径不同（如 ITT vs PP），在方法或表注写明。",
                               0.85,
                               related=[{"pid": rit["pid"], "quote": rit["sentence"],
                                         "anchor": anchor(rb)}])]

    return [mk("R-L4", "fact_error", "insufficient_evidence", "major", b, it["sentence"],
               "摘要中的数值在结果/讨论中找不到对应：%s。" % ", ".join(missing[:5]),
               "规则 L4：摘要数值应能在结果正文或表中复现",
               "核对数值来源：若结果漏报，补进结果表；若摘要写错，按结果修正。",
               0.8)]


def rule_hedge_mismatch(index):
    abstract_strong = None
    for it in index["items"]:
        if section_kind(it["section"]) == "abstract" and STRONG.search(it["sentence"]):
            abstract_strong = it
            break
    if not abstract_strong:
        return []
    disc_hedge = None
    for it in index["items"]:
        if section_kind(it["section"]) in ("discussion", "conclusion") and HEDGE.search(it["sentence"]):
            if re.search(r"(et al\.|\[\d+\]|\(\d{4}\))", it["sentence"]) and not re.search(
                    r"\b(we|our|this study|present study)\b", it["sentence"], re.I):
                continue
            disc_hedge = it
            break
    if not disc_hedge:
        return []
    # only a real inconsistency when both sentences talk about the same content
    if not _same_metric(abstract_strong["sentence"], disc_hedge["sentence"]):
        return []
    b = find_block(index, abstract_strong["pid"])
    if not b:
        return []
    return [mk("R-L5", "claim_overreach", "insufficient_evidence", "minor", b, abstract_strong["sentence"],
               "摘要用强断言（demonstrate/prove），讨论却用 may/might/suggest，全篇结论强度不一致。",
               "规则 L5：同一结论在摘要与讨论的模态强度应一致",
               "统一强度：若证据只支持关联，摘要改成 suggest/is associated with；若确为强证据，讨论给出为何可下强结论。",
               0.75, related=[{"pid": disc_hedge["pid"], "quote": disc_hedge["sentence"]}])]


def rule_table_refs(index):
    declared = {"Table": set(), "Figure": set()}
    for b in index["blocks"]:
        if section_kind(b["section"]) == "refs":
            continue
        m = re.match(r"^[\s|#>*]*(Table|表)\s*(\d+)(?:[.:：|]|\s*$)", b["text"], re.I)
        if m:
            declared["Table"].add(int(m.group(2)))
            continue
        m = re.match(r"^[\s|#>*]*(Figure|Fig\.|图)\s*(\d+)(?:[.:：|]|\s*$)", b["text"], re.I)
        if m:
            declared["Figure"].add(int(m.group(2)))
    out = []
    for kind in ("Table", "Figure"):
        cited, where = set(), {}
        for it in index["items"]:
            if section_kind(it["section"]) == "refs":
                continue
            for m in TABLE_REF.finditer(it["sentence"]):
                k = "Table" if m.group(1).lower().startswith("tab") else "Figure"
                if k != kind:
                    continue
                cited.add(int(m.group(2)))
                where.setdefault(int(m.group(2)), it)
        missing = sorted(n for n in cited if n not in declared[kind])
        if missing and not declared[kind]:
            for n in missing[:2]:
                it = where.get(n)
                b = find_block(index, it["pid"]) if it else None
                if not b:
                    continue
                out.append(mk("R-L6", "fact_error", "error", "minor", b, it["sentence"],
                              "正文引用了 %s %d，材料中没有检出对应的%s题注或表体。" % (kind, n, kind),
                              "规则 L6：图表引用编号必须真实存在",
                              "补图/表及题注，或删去该引用；若在补充材料，正文注明 Supplementary。",
                              0.8))
            continue
        for n in missing[:2]:
            it = where.get(n)
            b = find_block(index, it["pid"]) if it else None
            if not b:
                continue
            out.append(mk("R-L6", "fact_error", "error", "minor", b, it["sentence"],
                          "正文引用了不存在的 %s %d（材料中只检出 %s）。" % (
                              kind, n, ", ".join("%s %d" % (kind, x) for x in sorted(declared[kind]))),
                          "规则 L6：图表引用编号必须真实存在",
                          "核对编号：补图/表或改正文引用；若图/表在补充材料，正文注明 Supplementary 并给出编号。",
                          0.85))
    return out


def rule_numbering_gap(index):
    """L7: tables/figures declared with gaps (Table 1, Table 3 but no Table 2)."""
    declared = {"Table": set(), "Figure": set()}
    first_block = {"Table": None, "Figure": None}
    for b in index["blocks"]:
        if section_kind(b["section"]) == "refs":
            continue
        m = re.match(r"^[\s|#>*]*(Table|表)\s*(\d+)(?:[.:：|]|\s*$)", b["text"], re.I)
        kind = "Table" if m else None
        if not m:
            m = re.match(r"^[\s|#>*]*(Figure|Fig\.|图)\s*(\d+)(?:[.:：|]|\s*$)", b["text"], re.I)
            kind = "Figure" if m else None
        if not m:
            continue
        declared[kind].add(int(m.group(2)))
        if first_block[kind] is None:
            first_block[kind] = b
    out = []
    for kind in ("Table", "Figure"):
        nums = sorted(declared[kind])
        if len(nums) < 2:
            continue
        gaps = [n for n in range(nums[0], nums[-1] + 1) if n not in declared[kind]]
        if not gaps:
            continue
        b = first_block[kind]
        out.append(mk("R-L7", "norm_gap", "norm_violation", "minor", b, b["text"][:160],
                      "%s 编号不连续：已有 %s，缺少 %s。" % (
                          kind, ", ".join("%s %d" % (kind, n) for n in nums),
                          ", ".join("%s %d" % (kind, n) for n in gaps)),
                      "规则 L7：图表编号必须连续，或在正文说明删除/合并原因",
                      "补回缺失图表、重排编号，或在方法/致谢注明该编号已合并；正文引用同步更新。",
                      0.8))
    return out[:2]


def rule_reference_gap(index):
    """L8: reference list numbering has gaps or duplicates."""
    ref_blocks = [b for b in index["blocks"]
                  if re.search(r"reference|参考文献", b.get("section") or "", re.I)]
    if not ref_blocks:
        return []
    nums = []
    for b in ref_blocks:
        for m in re.finditer(r"(?:^|\s)\[?(\d{1,3})[\]\.]\s+(?:[A-Z][A-Za-z\-]{1,}|"
                             r"(?:van|de|der|von|del|di|da)\s+[A-Z])", b["text"]):
            nums.append(int(m.group(1)))
    if len(nums) < 3:
        return []
    # a lone large number is usually a volume or a page, not a reference entry
    limit = max(10, 3 * len(nums))
    nums = [n for n in nums if n <= limit]
    if len(nums) < 3:
        return []
    seen, dup, gap = set(), set(), []
    top = max(nums)
    for n in nums:
        if n in seen:
            dup.add(n)
        seen.add(n)
    gap = [n for n in range(1, top + 1) if n not in seen]
    if not (dup or gap):
        return []
    detail = []
    if gap:
        detail.append("缺号 " + ",".join(str(n) for n in gap[:8]))
    if dup:
        detail.append("重号 " + ",".join(str(n) for n in sorted(dup)[:8]))
    b = ref_blocks[0]
    return [mk("R-L8", "norm_gap", "norm_violation", "minor", b, b["text"][:160],
               "参考文献编号异常（%s），与正文引用无法一一对应。" % "；".join(detail),
               "规则 L8：参考文献编号应连续且唯一",
               "核对文献列表并重排编号，正文 [n] 同步改；若为期刊排版导致，注明并按原文编号核对。",
               0.8)]


def rule_stats_reporting(index):
    """L9: statistical reporting gap — threshold-only p, no effect size/CI anywhere."""
    items = index["items"]
    p_items = [it for it in items
               if section_kind(it["section"]) != "refs"
               and re.search(r"[pP]\s*(<|≤|=)\s*0?\.\d+", it["sentence"])]
    if not p_items:
        return []
    joined = norm(" ".join(it["sentence"] for it in items
                           if section_kind(it["section"]) != "refs"))
    has_es = bool(re.search(r"\b(?:a?OR|a?RR|a?HR)\b", joined) or
                  re.search(r"odds ratio|hazard ratio|risk ratio|beta|β|Cohen'?s d|effect size|"
                            r"mean difference|eta[- ]squared", joined, re.I))
    has_ci = bool(re.search(r"95%\s*(CI|confidence interval)[^.;]{0,40}[-−]?\d|"
                           r"(?:CI|confidence interval)\s*[:=]?\s*\[[^\]]*\d", joined, re.I))
    threshold_only = sum(1 for it in p_items
                         if not re.search(r"[pP]\s*=\s*0?\.\d+", it["sentence"]))
    if has_es and has_ci and threshold_only == 0:
        return []
    b = find_block(index, p_items[0]["pid"])
    if not b:
        return []
    what = []
    if not has_es:
        what.append("未给效应量")
    if not has_ci:
        what.append("未给置信区间")
    if threshold_only:
        what.append("%d 处只报阈值 p" % threshold_only)
    return [mk("R-L9", "stats_report", "reporting_gap", "minor", b, p_items[0]["sentence"],
               "统计报告不完整：%s。" % "、".join(what),
               "规则 L9：结果需给效应量与 95% CI，并尽量报告精确 p 值",
               "在结果首段补效应量（OR/HR/β/均值差）与 95% CI，把 p<0.05 改为精确 p 值。",
               0.8)]


DIR_UP = re.compile(r"\b(increas\w+|higher|greater|rose|risen|elevated|improved)\b|升高|增加|提高|上升|增高", re.I)
DIR_DOWN = re.compile(r"\b(decreas\w+|lower|reduced?|fell|fallen|declined?)\b|降低|下降|减少|减低", re.I)
NEGATED = re.compile(r"\b(no|not|without|neither|nor)\b|未见|无显著|未(?!来)|没有", re.I)


CJK_STOP = set("的了在与和后前中是有无未见显著差异统计学意义治疗组患者结果方法表示升高增加提高上升增高降低下降减少减低")


def _same_metric(a, b):
    """True when two sentences talk about the same measure (English tokens or shared CJK content)."""
    if len(_keywords(a) & _keywords(b)) >= 2:
        return True
    ca = {c for c in a if "\u4e00" <= c <= "\u9fff"} - CJK_STOP
    cb = {c for c in b if "\u4e00" <= c <= "\u9fff"} - CJK_STOP
    if len(ca & cb) >= 4:
        return True
    # Short Chinese sentences ("疼痛下降57%") share only a two-character measure name.
    # Accept a shared bigram unless it is a generic research word.
    generic = {"研究", "分析", "结果", "方法", "患者", "受试", "治疗", "组间", "两组", "三组",
               "数据", "指标", "水平", "变化", "情况", "显著", "差异", "显示", "表明", "升高",
               "下降", "增加", "减少", "提高", "降低", "分别", "高于", "低于",
               "评分", "得分", "指数", "量表", "症状", "程度"}
    ga = {a[i:i + 2] for i in range(len(a) - 1)
          if all("\u4e00" <= c <= "\u9fff" for c in a[i:i + 2])}
    gb = {b[i:i + 2] for i in range(len(b) - 1)
          if all("\u4e00" <= c <= "\u9fff" for c in b[i:i + 2])}
    return bool((ga & gb) - generic)


def rule_direction_conflict(index):
    """L10: the abstract and the results report opposite directions for the same measure."""
    abstract = [it for it in index["items"] if section_kind(it["section"]) == "abstract"]
    body = [it for it in index["items"] if section_kind(it["section"]) in ("result", "discussion")]
    if not abstract or not body:
        return []
    out = []
    for a in abstract:
        sa = a["sentence"]
        up_a, down_a = bool(DIR_UP.search(sa)), bool(DIR_DOWN.search(sa))
        if up_a == down_a or NEGATED.search(sa):
            continue
        for b in body:
            sb = b["sentence"]
            if re.search(r"(et al\.?|prior study|previous study|in contrast|unlike|contrary to)",
                         sb, re.I):
                # a cited or contrasted result is not this paper's own direction
                continue
            up_b, down_b = bool(DIR_UP.search(sb)), bool(DIR_DOWN.search(sb))
            if up_b == down_b or NEGATED.search(sb):
                continue
            if (up_a and up_b) or (down_a and down_b):
                continue
            if not _same_metric(sa, sb):
                continue
            block = find_block(index, a["pid"])
            if not block:
                continue
            out.append(mk("R-L10", "fact_error", "error", "major", block, sa,
                          "摘要写「%s」，结果段对同一指标写「%s」，方向相反。"
                          % ((DIR_UP.search(sa) or DIR_DOWN.search(sa)).group(0),
                             (DIR_UP.search(sb) or DIR_DOWN.search(sb)).group(0)),
                          "规则 L10：同一指标在摘要与结果的效应方向必须一致",
                          "以结果表为准回改摘要方向；若两处指标或口径不同，在摘要与表注写明各自定义。",
                          0.75, related=[{"pid": b["pid"], "quote": sb, "anchor": anchor(b)}]))
            return out
    return out


def run(index):
    findings = []
    for fn in (rule_overreach, rule_citation_range, rule_promise_delivery,
               rule_abstract_numbers, rule_direction_conflict, rule_hedge_mismatch, rule_table_refs,
               rule_numbering_gap, rule_reference_gap, rule_stats_reporting):
        findings.extend(fn(index))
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
    order = {"critical": 0, "major": 1, "minor": 2, "info": 3}
    uniq.sort(key=lambda f: order[f["severity"]])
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
               "rules": ["L1 主张越级", "L2 悬空引用", "L3 承诺未交付",
                         "L4 摘要数值不可复现", "L4b 摘要/结果数值打架", "L5 模态强度不一致",
                         "L6 图表编号不存在", "L7 图表编号跳号", "L8 参考文献编号异常",
                         "L9 统计报告不完整", "L10 摘要/结果方向相反"]},
              open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"rule_findings": len(findings), "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
