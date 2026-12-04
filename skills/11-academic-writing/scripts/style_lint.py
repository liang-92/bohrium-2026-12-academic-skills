# -*- coding: utf-8 -*-
"""Advisory style lint for Chinese academic prose.

Usage:
  python3 style_lint.py --work /app/work --out /app/work/style.json
  python3 style_lint.py --selftest

This script never blocks delivery: it reports sentence-level suggestions
(code / severity / sentence / suggestion). draft_check.py remains the hard gate.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

CJK = re.compile(r"[\u4e00-\u9fff]")

RULES = [
    ("chinese_english", "major",
     r"进行[^。；]{0,20}的(?:研究|分析|讨论|调查|评价)|"
     r"基于[^。；]{0,12}的基础上|通过[^。；]{0,20}来(?:进行|实现|完成)|"
     r"对于[^。；]{0,15}来说|被认为是|起到了[^。；]{0,12}的作用",
     "改主动句：删“进行/基于…的基础上/通过…来”，直接写动作。"),
    ("filler", "minor",
     r"众所周知|不言而喻|值得注意的是|综上所述|毫无疑问|众所周知",
     "删除套话，直接给事实或结论。"),
    ("vague_hedge", "minor",
     r"一定程度上|相对来说|或多或少|似乎|大概|或许|可能在一定程度上",
     "能定量就写数值/条件；不能定量就说明不确定来源。"),
    ("nominalization", "minor",
     r"进行(?:了)?(?:研究|分析|评估|比较|检测)|开展(?:了)?(?:研究|调查)|"
     r"作出(?:了)?(?:贡献|评价)",
     "动词化：研究→研究，分析→分析，避免“进行+名词”。"),
    ("passive", "minor",
     r"被[^。；]{0,12}(?:认为|发现|观察|检测|证实)|受到[^。；]{0,12}的影响",
     "能明确施动者就写主语；不能明确时保留被动但补条件。"),
]

PASSIVE = re.compile(r"被|受到|由[^。；]{0,10}(?:完成|实施|检测|批准)", re.I)


def rewrite(sent):
    """Deterministic, conservative sentence-level rewrite for common patterns."""
    s = sent
    s = re.sub(r"基于(.{0,20}?)的基础上", r"基于\1", s)
    s = re.sub(r"对于(.{0,15}?)来说", r"对\1而言", s)
    s = re.sub(r"通过(.{0,20}?)来(?:进行|实现|完成)", r"通过\1", s)
    s = re.sub(r"进行(?:了)?(研究|分析|评估|比较|检测)", r"\1", s)
    s = re.sub(r"开展(?:了)?(研究|调查)", r"\1", s)
    s = re.sub(r"(众所周知|不言而喻|值得注意的是|综上所述|毫无疑问)[，,。]?", "", s)
    s = re.sub(r"一定程度上", "", s)
    return s


def sentences_of(text):
    return [s for s in common.split_sentences(text) if s.strip()]


def lint(manuscript):
    issues = []
    total_sent = 0
    passive_sent = 0
    hedge_hits = 0
    chars = 0
    sections = manuscript.get("sections") or []
    for sec in sections:
        heading = str(sec.get("heading") or "")
        body = "\n".join(sec.get("paragraphs") or [])
        chars += len(CJK.findall(body))
        sents = sentences_of(body)
        total_sent += len(sents)
        for sent in sents:
            n = len(CJK.findall(sent))
            if n > 60:
                issues.append({"code": "long_sentence", "severity": "minor",
                               "location": heading, "sentence": sent[:120],
                               "suggestion": "拆成 2–3 句，每句一个主谓；先结论后条件。"})
            if PASSIVE.search(sent):
                passive_sent += 1
            for code, sev, pattern, tip in RULES:
                if re.search(pattern, sent):
                    if code == "vague_hedge":
                        hedge_hits += 1
                    item = {"code": code, "severity": sev,
                            "location": heading, "sentence": sent[:120],
                            "suggestion": tip}
                    after = rewrite(sent)
                    if after != sent:
                        item["after"] = after[:120]
                        item["reason"] = "删冗余介词框架/套话，保留原事实与限定"
                    issues.append(item)
        # repetition: repeated 4-char chunks inside one section
        grams = {}
        clean = re.sub(r"[^\u4e00-\u9fff]", "", body)
        for i in range(len(clean) - 3):
            g = clean[i:i + 4]
            grams[g] = grams.get(g, 0) + 1
        repeated = [(g, c) for g, c in grams.items() if c >= 3]
        for g, c in sorted(repeated, key=lambda x: -x[1])[:3]:
            issues.append({"code": "repetition", "severity": "minor",
                           "location": heading, "sentence": g,
                           "suggestion": "同一四字片段出现 %d 次，换表达或合并。" % c})

    checks = {
        "long_sentence_ratio": (len([i for i in issues if i["code"] == "long_sentence"])
                                / max(1, total_sent)) < 0.25,
        "passive_ratio": (passive_sent / max(1, total_sent)) < 0.35,
        "hedge_density": (hedge_hits / max(1, chars) * 1000) < 8,
        "no_filler": not [i for i in issues if i["code"] == "filler"],
        "no_chinese_english": not [i for i in issues if i["code"] == "chinese_english"],
    }
    major = len([i for i in issues if i["severity"] == "major"])
    minor = len([i for i in issues if i["severity"] == "minor"])
    score = max(0, 100 - major * 3 - minor)
    return {"checks": checks, "issues": issues[:60],
            "stats": {"sentences": total_sent, "chars": chars,
                      "passive_sentences": passive_sent,
                      "hedge_hits": hedge_hits,
                      "major": major, "minor": minor},
            "style_score": score, "all_pass": major == 0}


def _selftest():
    cases = [
        ("chinese_english", {"sections": [{"heading": "1 引言",
         "paragraphs": ["本研究进行了关于炎症因子的分析，基于现有数据的基础上。"]}]}),
        ("filler", {"sections": [{"heading": "4 讨论",
         "paragraphs": ["众所周知，该结果具有重要意义。"]}]}),
        ("long_sentence", {"sections": [{"heading": "3 结果",
         "paragraphs": ["本研究在为期十二周的观察期内对两组患者的白细胞介素六、肿瘤坏死因子以及高敏C反应蛋白水平进行了连续检测并对基线水平、第十二周水平以及组间差异进行了比较。"]}]}),
    ]
    ok = True
    for expect, ms in cases:
        res = lint(ms)
        codes = [i["code"] for i in res["issues"]]
        hit = expect in codes
        print("%s selftest %-24s codes=%s" % ("PASS" if hit else "FAIL", expect,
                                              ",".join(codes)))
        ok = ok and hit
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default=None)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return _selftest()
    ms = common.read_json(os.path.join(args.work, "manuscript.json"), {}) or {}
    res = lint(ms)
    out = args.out or os.path.join(args.work, "style.json")
    common.write_json(out, res)
    print("STYLE score=%d major=%d minor=%d" % (res["style_score"],
                                                res["stats"]["major"],
                                                res["stats"]["minor"]))
    for i in res["issues"][:8]:
        print("  %-18s %s | %s" % (i["code"], i["severity"], i["sentence"][:60]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
