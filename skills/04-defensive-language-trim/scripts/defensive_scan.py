# -*- coding: utf-8 -*-
"""Step 1: locate the draft, build a sentence baseline, and inventory
(a) redundant defensive expressions and (b) necessary scientific limits.

Usage:
  python3 defensive_scan.py --input /input --work /app/work --out /app/output
  python3 defensive_scan.py --case /input/case.json --input /input --work /app/work

Writes work/draft.json, work/scan.json, and an early partial result.json.
Exit code 0 even when no draft is found (status=cannot_determine is written),
so the caller never loses the partial deliverable.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

# ------------------------------------------------------------ protected limits
PROTECT = [
    ("design", re.compile(
        r"非随机|随机(?:\u5bf9\u7167|\u53cc\u76f2|\u5316)?|单中心|多中心|回顾性|前瞻性|"
        r"横断面|队列|病例对照|盲法|安慰剂|单臂|双臂|交叉设计|"
        r"non-?randomi[sz]ed|randomi[sz]ed|single-?cent(?:re|er)|multi-?cent(?:re|er)|"
        r"retrospective|prospective|cohort|cross-?sectional|blind(?:ed)?|placebo", re.I)),
    ("sample", re.compile(
        r"\bn\s*=\s*\d+|样本量?\s*(?:为|是|共)?\s*\d+|\d+\s*(?:名|例|位|只|头|份|个)"
        r"(?:患者|受试者|样本|小鼠|大鼠|细胞|受试|病例|家庭|访谈)?|"
        r"sample\s+size[^.]{0,15}\d+|\b\d+\s*(?:patients|participants|subjects|cases|"
        r"mice|rats)\b", re.I)),
    ("condition", re.compile(
        r"在[^，。；]{2,25}条件下|仅在[^，。；]{2,25}(?:时|下)|限于[^，。；]{2,25}|"
        r"at\s+(?:pH|temperature|dose)[^,.;]{0,25}|under\s+[^,.;]{2,35}conditions", re.I)),
    ("dose_time", re.compile(
        r"\d+(?:\.\d+)?\s*(?:mg|g|μg|ug|ng|mL|ml|μL|uL|mM|μM|uM|nM|mol/L|℃|°C)"
        r"\s*(?:/kg)?[^，。；]{0,12}(?:剂量|浓度|处理|给药|孵育|注射)|"
        r"(?:随访|处理|孵育|给药|暴露|观察期)[^，。；]{0,6}\d+(?:\.\d+)?\s*"
        r"(?:天|日|周|个月|月|年|h|min|小时)|"
        r"\d+[-\s]?(?:day|week|month|year)s?\s+(?:of\s+)?(?:follow-?up|treatment|"
        r"observation)|follow-?up\s+(?:of|lasting|lasted)\s+\d+", re.I)),
    ("negative_result", re.compile(
        r"未(?:能)?(?:观察|检测|发现|出现|见|达到)|无(?:显著)?(?:差异|变化|效应|影响)|"
        r"差异(?:无|不)显著|阴性(?:结果|对照|发现)|"
        r"no\s+(?:significant\s+)?(?:difference|effect|change)|"
        r"did\s+not\s+(?:show|observe|detect|differ)|failed\s+to|not\s+significant", re.I)),
    ("stat_uncertainty", re.compile(
        r"p\s*[=<>≤≥]\s*0?\.\d+|95\s*%\s*(?:CI|置信区间)|置信区间|标准(?:差|误)|"
        r"\bSD\b|\bSEM\b|\bIQR\b|中位(?:数)?|effect\s+size|odds\s+ratio|hazard\s+ratio", re.I)),
    ("citation", re.compile(
        r"\[\d+(?:\s*[-,–]\s*\d+)*\]|[A-Z][A-Za-z\-]+\s+et\s+al\.?\s*[\[(]?\d{4}|"
        r"\(\s*[A-Z][A-Za-z\-]+[^()]{0,30}\d{4}\s*\)|等\s*\[\d+\]")),
    ("authorization", re.compile(
        r"伦理(?:委员会)?|知情同意|批准号|资助|基金|利益冲突|数据可得|作者贡献|致谢|"
        r"informed\s+consent|ethics\s+(?:approval|committee)|\bIRB\b|funding|"
        r"conflict\s+of\s+interest|data\s+availability", re.I)),
    ("translation_lock", re.compile(
        r"译文[：:]|原文[：:]|忠实翻译|锁定|不得改动|引用原文|translation\s+locked|"
        r"verbatim", re.I)),
    ("author_stated_limit", re.compile(
        r"(?:主要)?(?:局限|限制)[^。；]{0,6}(?:在于|包括|如下|之一是|主要有)"
        r"[^。；]{0,20}(?:样本|设计|随访|剂量|人群|时间|单中心|非随机|测量|统计|"
        r"病例|数量)|limits?\s+of\s+this\s+study", re.I)),
    ("negated_alternative", re.compile(
        r"不能排除[^，。；]{0,10}(?:偏倚|混杂|误差|干扰|失访|选择|测量|偶然|假阳性|假阴性)|"
        r"无法排除[^，。；]{0,10}(?:偏倚|混杂|误差|干扰|失访|选择|测量)|"
        r"cannot\s+(?:be\s+)?rule[ds]?\s*out\s+(?:bias|confounding|error|chance|"
        r"selection|measurement)", re.I)),
]

KEEP_REASON = {
    "design": "设计信息是读者判断证据强度的前提，删掉等于抬高证据等级",
    "sample": "样本量/例数是可核验事实，删掉会让结论失去规模参照",
    "condition": "适用条件是结论成立的前提，删掉会变成无限定结论",
    "dose_time": "剂量、时程、随访长度属于方法事实，删掉无法复现",
    "negative_result": "阴性结果与“无差异”是研究结论的一部分，删掉会反转事实",
    "stat_uncertainty": "统计量与不确定性是结论强度的直接依据，删掉等于夸大",
    "citation": "引注是可追溯性来源，删掉会变成无出处主张",
    "authorization": "伦理、知情同意、资助与利益声明属于合规信息，不可精简",
    "translation_lock": "任务锁定范围要求逐字保留，任何改写都越界",
    "author_stated_limit": "作者自陈的局限是科学边界，改写成套话同样越界",
    "negated_alternative": "“不能排除 X”是结论的一部分，删掉否认就变成已排除",
}

# ------------------------------------------------------------ redundant patterns
def _p(pattern, flags=re.I):
    return re.compile(pattern, flags)


REDUNDANT = [
    dict(type="double_negation", label="双重否定/三重限定", conf=0.86,
         rx=_p(r"并非(?:不可能|不无|没有|毫无)|不无(?:可能|道理|依据)|"
               r"未必(?:不能|不会|没有)|不能(?:否认|说(?:没有|不存在|毫无))|"
               r"未尝没有|不能(?:完全)?排除|不可(?:完全)?排除|无法(?:完全)?排除|"
               r"难以(?:完全)?排除|不排除(?:.{0,8})?的可能性|"
               r"not\s+(?:entirely\s+)?(?:impossible|implausible)|"
               r"cannot\s+be\s+(?:entirely\s+)?(?:excluded|ruled\s+out)|"
               r"cannot\s+rule\s+out"),
         note="双重否定等于弱肯定，可压成一次肯定；若后接具体混杂因素则降级为待复核"),
    dict(type="modal_stack", label="同义 hedge 堆叠", conf=0.9,
         rx=_p(r"(?:可能|或许|也许)(?:会)?(?:可能|或许|也许)|"
               r"(?:may|might|could)\s+(?:possibly|perhaps|potentially)|"
               r"(?:possibly|perhaps)\s+(?:may|might|could)"),
         note="同一句叠加多个同义情态词，保留一个即可"),
    dict(type="empty_disclaimer", label="空泛免责", conf=0.88,
         rx=_p(r"由于[^，。；]{0,12}(?:条件|因素|资料|数据|时间|经费|样本)[^，。；]{0,6}限制"
               r"[，,]?[^。；]{0,30}(?:可能|或许|难免|难以避免)[^。；]{0,12}"
               r"(?:偏差|误差|不足|局限|影响|失真)|"
               r"受(?:客观)?(?:条件|因素|资料|数据)[^，。；]{0,6}限制[，,]?[^。；]{0,30}"
               r"(?:偏差|误差|不足)|难免(?:存在|出现|有)[^。；]{0,8}(?:不足|偏差|疏漏|局限)|"
               r"限于篇幅|受篇幅所限|本文(?:水平|能力|学识|经验)(?:有限|不足)|"
               r"作者(?:水平|能力)(?:有限|不足)"),
         note="没有指名具体条件的免责句；有条件名词/数值时改为压缩而非删除"),
    dict(type="vague_scope", label="无信息量范围声明", conf=0.85,
         rx=_p(r"在(?:某种|一定|很大|相当|不同)(?:程度|意义|范围|层面)上|"
               r"从(?:一定|某种)意义上(?:讲|说|看)?|某种意义上|或多或少|多多少少|"
               r"to\s+some\s+extent|in\s+a\s+sense|more\s+or\s+less|arguably"),
         note="删去后不改变命题内容与强度"),
    dict(type="generic_future", label="空泛展望", conf=0.5,
         rx=_p(r"有待(?:进一步|后续|深入)?(?:的)?(?:研究|验证|探讨|证实)|"
               r"尚(?:需|待)(?:进一步)?(?:研究|验证|确认)|值得(?:进一步)?(?:研究|探讨|关注)|"
               r"future\s+(?:research|studies|work)\s+(?:is|are|will\s+be)\s+"
               r"(?:needed|required)|remains?\s+to\s+be\s+(?:determined|elucidated)"),
         note="若作者在编辑要求中明确保留后续方向则不改；否则压缩为一句"),
    dict(type="boilerplate_limit", label="模板化局限", conf=0.78,
         rx=_p(r"(?:存在|仍有|尚存)(?:一定的?|一些|某些)?(?:局限|不足|欠缺)"
               r"(?![^。；]{0,20}(?:样本|随访|设计|剂量|条件|人群|时间|单中心|"
               r"非随机|测量|统计))|"
               r"结果(?:仍)?需(?:谨慎|审慎)(?:解读|对待)"
               r"(?![^。；]{0,20}(?:因为|由于|样本|设计))|仅供(?:参考)?"),
         note="没写出具体失效场景的局限套话"),
    dict(type="straw_man", label="预设质疑", conf=0.7,
         rx=_p(r"(?:尽管|虽然)?(?:可能)?有人(?:会)?(?:质疑|认为|提出)|也许有人|"
               r"不排除有(?:读者|学者)|可能被(?:质疑|误解)"),
         note="先树靶再自辩，属冗余防御"),
    dict(type="self_deprecation", label="自我贬抑", conf=0.9,
         rx=_p(r"(?:本文|本研究|笔者|我们)(?:的)?(?:水平|能力|经验|学识|功力)"
               r"(?:有限|不足|尚浅)|难免(?:有|存在)?(?:疏漏|不当|错误|不足之处)"),
         note="与科学内容无关的自我贬抑"),
    dict(type="double_qualifier", label="限定词叠加", conf=0.72,
         rx=_p(r"(?:大致|大体|基本上|总体上)(?:可以)?(?:认为|判断|确定)|"
               r"(?:似乎|好像)(?:可以)?(?:认为|说明)|"
               r"(?:可能|大概)(?:是)?(?:因为)?(?:由于)"),
         note="一层限定足够，两层以上属堆叠"),
    dict(type="soften_after_result", label="结果后置弱化", conf=0.68,
         rx=_p(r"(?:显著|明显|大幅)[^。；]{0,12}(?:但|然而)[^。；]{0,12}"
               r"(?:仍需|尚需|有待)[^。；]{0,6}(?:谨慎|验证|确认|进一步)"),
         note="未给出理由的结果后置弱化"),
    dict(type="reader_advice", label="空泛读者提示", conf=0.62,
         rx=_p(r"(?:读者|研究者)(?:应|需|须)(?:谨慎|注意|结合)[^。；]{0,15}"
               r"(?:解读|判断|使用)"),
         note="无具体解读条件的读者提示"),
    dict(type="unmeasured_confounders", label="未测干扰因素清单", conf=0.58,
         rx=_p(r"(?:年龄|性别|BMI|饮食|吸烟|合并用药|依从性|社会经济)[^。；]{0,40}"
               r"(?:未(?:纳入|调整|记录|测量|报告)|没有(?:纳入|调整|记录|测量|报告))"),
         note="材料未报告的干扰因素逐一列出并提示存疑；若研究记录确有限制则保留"),
    dict(type="hedge_suspend", label="悬置式弱断言", conf=0.68,
         rx=_p(r"尚(?:不能|难以|无法)(?:断定|定论|确定|判断)|难以(?:断言|定论)|"
               r"尚无定论|有待商榷|值得商榷"),
         note="没有具体争议对象时的悬置，压成一次不确定即可"),
    dict(type="generic_reference", label="空泛价值声明", conf=0.58,
         rx=_p(r"提供(?:了)?一定的?(?:参考|依据|启示|借鉴)|可供参考|"
               r"具有一定的?参考价值"),
         note="“一定的参考价值”无信息量；与具体对象绑定时保留"),
    dict(type="modal_adverb", label="情态副词冗余", conf=0.65,
         rx=_p(r"(?:或许|可能|也许)(?:还|也)?(?:能|会|可以)|"
               r"在(?:一定|某种)(?:程度|意义)上(?=可能|或许|能够)"),
         note="与相邻情态词重复，保留一个"),
    dict(type="template_filler", label="引导语套话", conf=0.86,
         rx=_p(r"(?:值得|需要|应当|应该?|必须)(?:注意|指出|说明|强调)(?:的是)?[，,：:]|"
               r"不\s*难\s*(?:发现|看出)|众所周知[，,]?|"
               r"it\s+(?:should|must)\s+be\s+(?:noted|emphasi[sz]ed|pointed\s+out)\s+that|"
               r"it\s+is\s+(?:important|worth|necessary|interesting)\s+(?:to\s+note|noting)\s+that|"
               r"it\s+is\s+(?:worth|important|necessary)\s+(?:mentioning|emphasi[sz]ing|"
               r"highlighting|stressing)\s+that|"
               r"it\s+is\s+(?:generally|widely|commonly)\s+(?:believed|accepted|known|acknowledged)\s+that|"
               r"needless\s+to\s+say|as\s+is\s+well\s+known|"
               # 只认句首的 Notably, / Interestingly,：句中的插入语删掉会留下断句
               r"^\s*(?:notably|importantly|interestingly|of\s+note)\s*[,:：]"),
         note="纯引导语，删去后命题与证据强度不变；直接给结论"),
    dict(type="potential_stack", label="潜在/可能叠加", conf=0.8,
         rx=_p(r"(?:可能|或许)(?:是|具有|存在|产生|成为|属于)?(?:一种|一个|某种)?"
               r"(?:一定的?)?(?:潜在|可能)的?|"
               r"(?:may|might|could)\s+(?:\w+\s+){0,3}(?:potential|possible|probable)\b|"
               r"\b(?:potential|possible)\s+(?:\w+\s+){0,2}(?:may|might|could)\b"),
         note="“可能”已表不确定，“潜在/一定的”重复；保留一个限定"),
    dict(type="vague_scope_en", label="无信息量范围（英）", conf=0.75,
         rx=_p(r"to\s+a\s+(?:certain|large|great|significant)\s+(?:degree|extent)|"
               r"in\s+(?:most|many|some)\s+cases\b|"
               r"as\s+(?:much|far)\s+as\s+possible|"
               r"within\s+the\s+(?:limited\s+)?scope\s+of\s+this\s+(?:study|paper)"),
         note="范围词未绑定具体条件时删去；绑定条件时改为具名条件"),
    dict(type="hedge_suspend_en", label="悬置式弱断言（英）", conf=0.72,
         rx=_p(r"remains?\s+(?:unclear|unknown|uncertain|to\s+be\s+(?:determined|clarified|confirmed))|"
               r"cannot\s+be\s+(?:determined|ascertained|established)"
               r"(?:\s+(?:at\s+this\s+stage|from\s+(?:these|the\s+present)\s+data))?|"
               r"it\s+is\s+difficult\s+to\s+(?:determine|assess|judge)"),
         note="没有具体争议对象时压成一次不确定；有对象则保留并写明"),
    dict(type="limited_resource_en", label="条件性免责（英）", conf=0.78,
         rx=_p(r"(?:due|owing)\s+to\s+(?:the\s+)?(?:limited|constraints?\s+of)\s+"
               r"(?:time|resources?|funding|data|access|sample)|"
               r"because\s+of\s+(?:the\s+)?(?:limited|insufficient)\s+"
               r"(?:time|resources?|funding|data|sample)"),
         note="未指名具体条件的免责；若同句给出样本/设计细节则压缩而非删除"),
    dict(type="boilerplate_limit_en", label="模板化局限（英）", conf=0.74,
         rx=_p(r"this\s+study\s+(?:has|suffers\s+from)\s+(?:some|several|certain)\s+"
               r"(?:limitations?|shortcomings?|drawbacks?)"
               r"(?![^.]{0,60}(?:sample|design|follow-?up|dose|single-?cent|"
               r"randomi|measure|statistic))"),
         note="没写出具体失效场景的局限套话，补维度或删"),
]

HEDGES = re.compile(r"可能|或许|也许|似乎|大概|大致|恐怕|推测|倾向于|有望|或将|"
                    r"possibly|perhaps|maybe|might|could|may|likely|presumably|"
                    r"somewhat|relatively|fairly", re.I)
ABSOLUTE = re.compile(r"所有|一切|任何|完全|必然|无疑|必定|总是|从来|从不|毫无例外|"
                      r"普遍适用|适用于所有|\ball\b|\bany\b|\balways\b|\bnever\b|"
                      r"completely|universally|invariably", re.I)
DENY = re.compile(r"但|然而|不过|尚不能|并非|难以|不能|无法|并不|未必")
SPECIFIC = re.compile(r"\d|样本|随访|设计|剂量|浓度|条件|人群|时间窗|单中心|非随机|"
                      r"测量|统计|年龄|性别|纳入|排除")


def _confidence_adjust(match_text, sentence, base, ptype):
    """Lower confidence when the span is likely a real, specific limit."""
    score, notes = base, []
    start = sentence.find(match_text)
    tail = sentence[start + len(match_text):start + len(match_text) + 14] if start >= 0 else ""
    if ptype == "double_negation":
        if re.search(r"混杂|因素|误差|偏倚|影响|可能性|疾病|效应|风险|模型|机制", tail):
            score = 0.5
            notes.append("后接具体对象，可能属必要不确定性")
    if ptype == "empty_disclaimer" and SPECIFIC.search(sentence):
        score = 0.45
        notes.append("句内含具体条件/数值，优先压缩而非删除")
    if ptype == "generic_future" and re.search(r"(后续|下一步|建议|将)[^。；]{0,12}"
                                               r"(实验|验证|研究|工作)", sentence):
        score = 0.35
        notes.append("有具体后续设计，保留")
    return round(score, 2), notes


def prose_ratio(text):
    """Share of characters that are prose letters, used to skip tables/lists."""
    body = re.sub(r"\s+", "", text)
    if not body:
        return 0.0
    return len(re.findall(r"[\u4e00-\u9fffA-Za-z]", body)) / float(len(body))


def text_from_file(path):
    """Read a material as prose; a JSON file yields its longest string field."""
    txt = common.read_text(path)[0]
    if not txt.lstrip().startswith(("{", "[")):
        return txt
    try:
        obj = json.loads(txt)
    except ValueError:
        return ""
    pick = common.pick_text_from_case(obj)
    if pick:
        return pick[1]
    best = ""
    for _path, val in common.flatten(obj):
        if isinstance(val, str) and len(val) > len(best):
            best = val
    return best


def scan_text(text, record_text):
    sents = common.sentence_map(text)
    protected, candidates = [], []
    protected_spans = {}

    for s in sents:
        crit, hits, spans = [], [], []
        for name, rx in PROTECT:
            for m in rx.finditer(s["text"]):
                if not crit or name not in crit:
                    crit.append(name)
                hits.append(m.group(0)[:60])
                spans.append((m.start(), m.end()))
        sup = "unknown"
        if crit:
            if record_text:
                sup = "absent"
                for h in hits:
                    core = re.sub(r"\d+", "", h).strip()
                    if core and core[:30] in record_text:
                        sup = "supported"
                        break
                    nums = re.findall(r"\d+(?:\.\d+)?", h)
                    for num in nums:
                        if num in record_text:
                            sup = "supported"
                            break
        if crit:
            protected.append({
                "location": s["location"], "text": s["text"],
                "criteria": crit, "hits": hits, "record_support": sup,
                "keep_reason": KEEP_REASON.get(crit[0], "受保护信息，不可精简"),
            })
            protected_spans[s["location"]] = spans

    seen = set()
    for s in sents:
        sid = s["location"]
        loc_candidates = []
        for spec in REDUNDANT:
            for m in spec["rx"].finditer(s["text"]):
                key = (sid, spec["type"], m.start())
                if key in seen:
                    continue
                seen.add(key)
                conf, notes = _confidence_adjust(m.group(0), s["text"],
                                                spec["conf"], spec["type"])
                loc_candidates.append({
                    "location": sid, "type": spec["type"], "label": spec["label"],
                    "span": [m.start(), m.end()], "matched": m.group(0),
                    "confidence": conf, "note": spec["note"] + (
                        "；" + "；".join(notes) if notes else ""),
                    "recommend": "trim" if conf >= 0.7 else "review",
                })
        # hedge density: three or more hedges in one sentence
        hedges = HEDGES.findall(s["text"])
        if len(hedges) >= 3:
            loc_candidates.append({
                "location": sid, "type": "hedge_density", "label": "hedge 密度过高",
                "span": [0, len(s["text"])], "matched": " / ".join(hedges),
                "confidence": 0.8,
                "note": "同句出现 %d 个情态/模糊词，保留一个必要限定即可" % len(hedges),
                "recommend": "trim"})
        # overgeneralise then deny, either inside one sentence or across two
        abs_m = ABSOLUTE.search(s["text"])
        deny_m = DENY.search(s["text"])
        negated_abs = False
        if abs_m:
            left = s["text"][max(0, abs_m.start() - 4):abs_m.start()]
            negated_abs = bool(re.search(r"并非|不|未|非|not\b", left, re.I))
        if abs_m and deny_m and abs_m.start() < deny_m.start() and not negated_abs:
            loc_candidates.append({
                "location": sid, "type": "overgeneralize_deny",
                "label": "先扩界再否认", "span": [abs_m.start(), deny_m.end()],
                "matched": abs_m.group(0) + " … " + deny_m.group(0),
                "confidence": 0.76,
                "note": "把范围收回到材料支持的范围，不要删掉后面的否认而留下扩大化结论",
                "recommend": "review"})
        for c in loc_candidates:
            c["id"] = "c%03d" % (len(candidates) + 1)
            candidates.append(c)
            s.setdefault("candidate_ids", []).append(c["id"])

    # adjacent-sentence duplication of uncertainty
    by_para = {}
    for s in sents:
        by_para.setdefault(s["pid"], []).append(s)
    for pid, group in by_para.items():
        for a, b in zip(group, group[1:]):
            if len(HEDGES.findall(a["text"])) >= 2 and len(HEDGES.findall(b["text"])) >= 2:
                candidates.append({
                    "id": "c%03d" % (len(candidates) + 1),
                    "location": a["location"] + "+" + b["location"],
                    "type": "repeated_uncertainty", "label": "相邻句重复不确定性",
                    "span": [0, len(a["text"])], "matched": a["text"][-24:],
                    "confidence": 0.62,
                    "note": "两句对同一结论重复示弱，合并为一次限定",
                    "recommend": "review"})

    # a candidate overlapping a protected fact span may not be auto-trimmed:
    # the hedge-shaped phrase can be load-bearing ("不能排除…" carries the claim)
    for c in candidates:
        spans = protected_spans.get(c["location"])
        if not spans:
            continue
        s0, s1 = c["span"]
        if not any(s0 < e and b < s1 for b, e in spans):
            continue
        p = next(p for p in protected if p["location"] == c["location"])
        c["blocked_by_protected"] = True
        c["recommend"] = "review"
        c["note"] = c["note"] + "；该短语与必留信息（%s）重叠，只能人工判断" % "/".join(
            p["criteria"][:2])

    return sents, protected, candidates


def kept_counterexamples(protected, candidates):
    """Protected sentences that also look like a redundant pattern.

    These are the traps a naive "delete every hedge" pass would destroy: the
    sentence carries both a hedge-shaped phrase and a design/sample/statistics
    fact. Each entry records the pattern that fired and why it must be kept, so
    reviewers can see the boundary rather than take it on trust.
    """
    out = []
    for p in protected:
        hits = []
        for spec in REDUNDANT:
            m = spec["rx"].search(p["text"])
            if m:
                hits.append({"type": spec["type"], "label": spec["label"],
                             "matched": m.group(0)[:40]})
        if not hits:
            continue
        out.append({
            "location": p["location"], "text": p["text"],
            "looks_like": hits,
            "kept_because": p.get("keep_reason", "受保护信息，不可精简"),
            "criteria": p["criteria"],
            "verdict": "keep",
        })
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--case", default=None)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args(argv)

    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    case_path = args.case or common.find_case(args.input)
    case = common.read_json(case_path, {}) if case_path else {}
    case_id = str(case.get("case_id") or case.get("id") or
                  (os.path.basename(os.path.dirname(case_path)) if case_path else "unknown"))

    warnings, materials = [], []
    record_parts = []
    for path in common.list_text_files(args.input):
        rel = common.rel_of(path, args.input)
        # Work products are not source material.  Keep them out of the record
        # index so a previous edits/scan/result file cannot supply "facts" that
        # the original research record does not contain.
        base = os.path.basename(rel)
        if base in ("edits.json", "scan.json", "result.json",
                    "fact_check.json", "README.md", "revision.md",
                    "edit-ledger.md") or base.startswith("example_"):
            continue
        text, note = common.read_text(path)
        if not text.strip():
            warnings.append("%s: %s" % (rel, note))
            continue
        role = common.classify_role(rel, text)
        materials.append({"rel": rel, "role": role, "chars": len(text), "note": note})
        if role in ("record", "paper", "reference"):
            record_parts.append(text)
    record_text = "\n".join(record_parts)

    pick = common.pick_text_from_case(case)
    draft, draft_src = None, None
    if pick:
        draft, draft_src = pick[1], "case.json:%s" % pick[0]
    if not draft:
        named = [m for m in materials if m["role"] == "draft"]
        rows = [(m, text_from_file(os.path.join(args.input, m["rel"])))
                for m in named]
        rows = [r for r in rows if r[1].strip()]
        rows.sort(key=lambda r: -len(r[1]))
        if rows:
            draft, draft_src = rows[0][1], rows[0][0]["rel"]
    if not draft:
        # No file is named as a draft: pick the longest *prose-like* text.
        # A long reference list or a data table is not a draft, and trimming
        # "defensive language" out of one would be nonsense.
        rows = []
        for m in materials:
            if m["role"] in ("requirements", "reference", "data", "figure_table"):
                continue
            if m["rel"].lower().endswith(".json"):
                continue          # a case/metadata dump is never the draft
            body = common.read_text(os.path.join(args.input, m["rel"]))[0]
            if body.lstrip().startswith(("{", "[")):
                continue
            rows.append((m, body, prose_ratio(body)))
        rows = [r for r in rows if r[1].strip()]
        rows.sort(key=lambda r: -(len(r[1]) * max(r[2], 0.01)))
        if rows and rows[0][2] >= 0.45:
            draft, draft_src = rows[0][1], rows[0][0]["rel"]

    if not draft or len(draft.strip()) < 40:
        common.write_json(os.path.join(args.work, "draft.json"),
                          {"case_id": case_id, "found": False,
                           "reason": "no prose draft >= 40 chars under /input",
                           "materials": materials})
        common.write_json(os.path.join(args.out, "result.json"), {
            "case_id": case_id, "status": "cannot_determine",
            "status_reason": "未在 /input 找到可改写的完整原稿；已列出材料清单，未臆造正文",
            "result": {"text": ""}, "edits": [], "kept": [],
            "conservation": None, "uncertainties": [
                {"item": "缺少完整原稿", "why": "输入中没有长度足够的正文文本",
                 "next": "请提供原稿文件或 case.json 中的 draft 字段"}],
            "checks": {"draft_found": False}, "EXAMPLE": False,
            "provenance": {"inputs": [case_path] if case_path else [],
                           "scripts": ["scripts/defensive_scan.py"]},
        })
        print("NO_DRAFT case_id=%s" % case_id)
        return 0

    draft = common.canon(draft)
    sents, protected, candidates = scan_text(draft, record_text)

    common.write_json(os.path.join(args.work, "draft.json"), {
        "case_id": case_id, "found": True, "source": draft_src,
        "chars": len(draft), "sha256": common.sha256_text(draft),
        "paragraphs": len(common.split_paragraphs(draft)),
        "sentences": len(sents), "text": draft,
        "materials": materials, "warnings": warnings,
    })
    stats = {}
    for c in candidates:
        stats[c["type"]] = stats.get(c["type"], 0) + 1
    scan = {
        "case_id": case_id, "draft_source": draft_src, "chars": len(draft),
        "sentences": sents, "protected": protected, "candidates": candidates,
        "kept_counterexamples": kept_counterexamples(protected, candidates),
        "stats": {"n_sentences": len(sents), "n_protected": len(protected),
                  "n_candidates": len(candidates), "by_type": stats,
                  "n_trim": len([c for c in candidates
                                 if c["recommend"] == "trim"])},
        "warnings": warnings,
        "material_index": materials,
    }
    common.write_json(os.path.join(args.work, "scan.json"), scan)

    early = {
        "case_id": case_id, "status": "partial",
        "status_reason": "已完成基线扫描（%d 句，%d 处候选，%d 句必要限定）；等待逐句判定与守恒回验"
                         % (len(sents), len(candidates), len(protected)),
        "result": {"text": draft},
        "edits": [], "kept": [],
        "conservation": None,
        "uncertainties": [],
        "checks": {"draft_found": True, "baseline_saved": True,
                   "scan_complete": True, "guard_run": False},
        "EXAMPLE": False,
        "provenance": {"inputs": [case_path] if case_path else [],
                       "scripts": ["scripts/defensive_scan.py"],
                       "sha256": common.sha256_text(draft)},
    }
    common.write_json(os.path.join(args.out, "result.json"), early)

    print("SCAN_OK sentences=%d protected=%d candidates=%d trim=%d"
          % (len(sents), len(protected), len(candidates),
             scan["stats"]["n_trim"]))
    for t, n in sorted(stats.items(), key=lambda kv: -kv[1]):
        print("  %-24s %d" % (t, n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
