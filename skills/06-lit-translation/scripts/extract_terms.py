#!/usr/bin/env python3
"""Extract an initial glossary from segmented text.

The glossary is a *constraint*, not a suggestion: translation must use the
locked target_term everywhere.  This script proposes terms and pre-fills only
well-established academic vocabulary; domain-specific names are left null for
the translating agent to lock.

Output: glossary.json
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

ABBR_RE = re.compile(r"([A-Za-z][A-Za-z0-9\- ]{2,60}?)\s*\(([A-Z][A-Z0-9\-]{1,9})\)")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]{1,}")
HYPHEN_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z][A-Za-z0-9]*)+\b")

# Only generic academic vocabulary with a single accepted Chinese equivalent.
COMMON = {
    "abstract": "摘要", "introduction": "引言", "method": "方法", "methods": "方法",
    "materials and methods": "材料与方法", "results": "结果", "discussion": "讨论",
    "conclusion": "结论", "conclusions": "结论", "limitation": "局限",
    "limitations": "局限", "dataset": "数据集", "datasets": "数据集",
    "accuracy": "准确率", "precision": "精确率", "recall": "召回率",
    "f1 score": "F1 分数", "baseline": "基线", "benchmark": "基准",
    "training set": "训练集", "test set": "测试集", "validation set": "验证集",
    "hyperparameter": "超参数", "ablation study": "消融实验",
    "statistical significance": "统计显著性", "confidence interval": "置信区间",
    "correlation": "相关性", "regression": "回归", "classification": "分类",
    "clustering": "聚类", "neural network": "神经网络", "deep learning": "深度学习",
    "machine learning": "机器学习", "transformer": "Transformer",
    "attention mechanism": "注意力机制", "embedding": "嵌入",
    "loss function": "损失函数", "gradient descent": "梯度下降",
    "overfitting": "过拟合", "regularization": "正则化",
    "electrochemical impedance spectroscopy": "电化学阻抗谱",
    "scanning electron microscopy": "扫描电子显微镜",
    "x-ray diffraction": "X 射线衍射", "spectroscopy": "光谱学",
    "catalyst": "催化剂", "catalysis": "催化", "corrosion": "腐蚀",
    "oxidation": "氧化", "reduction": "还原", "selectivity": "选择性",
    "conversion": "转化率", "yield": "产率", "deactivation": "失活",
    "microstructure": "微观结构", "morphology": "形貌", "particle size": "粒径",
    "temperature": "温度", "pressure": "压力", "concentration": "浓度",
    "reaction rate": "反应速率", "activation energy": "活化能",
    "surface area": "比表面积", "semi-hydrogenation": "半加氢",
    "acetylene": "乙炔", "ethylene": "乙烯", "regeneration": "再生",
    "carbonaceous deposit": "碳质沉积物", "coke": "积碳", "blistering": "起泡",
    "temperature-programmed oxidation": "程序升温氧化",
    "rate constant": "速率常数",
}

NGRAM_BAD = {"wt", "vol", "at", "contained", "using", "used", "showed", "shows",
             "found", "observed", "measured", "reported", "compared", "tested",
             "study", "study.", "result", "results", "value", "values"}

CATEGORY_HINTS = (
    ("abbreviation", ("abbr",)),
    ("metric", ("accuracy", "precision", "recall", "f1", "auc", "rmse", "mae",
                "loss", "score", "rate", "selectivity", "conversion", "yield")),
    ("method", ("spectroscopy", "microscopy", "diffraction", "chromatography",
                "assay", "model", "network", "algorithm", "method", "analysis")),
    ("material", ("acid", "oxide", "alloy", "polymer", "epoxy", "catalyst",
                  "particle", "filler", "coating", "film", "membrane", "solvent")),
)


def guess_category(term):
    low = term.lower()
    if term.isupper() and len(term) <= 10:
        return "abbreviation"
    for category, tokens in CATEGORY_HINTS:
        if any(token in low for token in tokens):
            return category
    return "term"


def collect(segments):
    total = []
    for seg in segments:
        if seg.get("type") in ("reference", "heading", "title"):
            continue
        total.append((seg.get("seg_id"), seg.get("section"), seg.get("text", "")))
    return total


def find_first(term, corpus):
    pattern = re.compile(re.escape(term), re.I)
    for seg_id, section, text in corpus:
        if pattern.search(text):
            return seg_id, section
    return None, None


def add(entries, term, category, seg_id, section, abbr="", full="", occurrences=1):
    key = common.norm_key(term)
    if not key or len(term) < 2:
        return
    if key in entries:
        entries[key]["occurrences"] += occurrences
        return
    entries[key] = {
        "source_term": term,
        "target_term": COMMON.get(key),
        "category": category,
        "first_occurrence": seg_id,
        "first_section": section,
        "abbr": abbr,
        "full_form": full,
        "occurrences": occurrences,
        "basis": "built-in common academic term" if COMMON.get(key) else "",
        "status": "locked" if COMMON.get(key) else "pending",
    }


def extract(segments):
    corpus = collect(segments)
    entries = {}

    # 0) standard academic terms that actually occur in this paper
    for key, target in COMMON.items():
        pattern = re.compile(re.escape(key).replace(r"\ ", r"\s+"), re.I)
        hit = None
        count = 0
        for seg_id, section, text in corpus:
            for match in pattern.finditer(text):
                count += 1
                if hit is None:
                    hit = (match.group(0), seg_id, section)
        if hit and count >= 1:
            add(entries, hit[0], guess_category(hit[0]), hit[1], hit[2],
                occurrences=count - 1)

    # 1) explicit "full name (ABBR)" pairs
    for seg_id, section, text in corpus:
        for match in ABBR_RE.finditer(text):
            full = common.norm_space(match.group(1))
            abbr = match.group(2).strip()
            if len(full.split()) <= 8 and len(abbr) >= 2:
                add(entries, full, "term", seg_id, section, abbr=abbr, full=full)
                # the abbreviation itself is a separate searchable entry
                add(entries, abbr, "abbreviation", seg_id, section, abbr=abbr, full=full)

    # 2) n-gram candidates (2-4 words) repeated at least twice
    counts = {}
    first_at = {}
    for seg_id, section, text in corpus:
        tokens = [w for w in WORD_RE.findall(text)]
        for n in (2, 3, 4):
            for i in range(len(tokens) - n + 1):
                phrase = " ".join(tokens[i:i + n])
                low_words = [w.lower() for w in tokens[i:i + n]]
                if low_words[0] in common.TARGET_STOP or low_words[-1] in common.TARGET_STOP:
                    continue
                if any(w.lower() in NGRAM_BAD or any(ch.isdigit() for ch in w)
                       for w in low_words):
                    continue
                key = common.norm_key(phrase)
                counts[key] = counts.get(key, 0) + 1
                first_at.setdefault(key, (phrase, seg_id, section))
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], -len(kv[0])))
    for key, freq in ranked:
        if freq < 2:
            continue
        phrase, seg_id, section = first_at[key]
        add(entries, phrase, guess_category(phrase), seg_id, section, occurrences=freq - 1)

    # 3) hyphenated compounds repeated at least twice
    hyph = {}
    hyph_first = {}
    for seg_id, section, text in corpus:
        for match in HYPHEN_RE.finditer(text):
            term = match.group(0)
            key = common.norm_key(term)
            hyph[key] = hyph.get(key, 0) + 1
            hyph_first.setdefault(key, (term, seg_id, section))
    for key, freq in hyph.items():
        if freq < 2:
            continue
        term, seg_id, section = hyph_first[key]
        if key not in entries:
            add(entries, term, guess_category(term), seg_id, section, occurrences=freq - 1)

    # 4) abbreviations without an expansion, repeated at least twice
    abbrs = {}
    abbr_first = {}
    for seg_id, section, text in corpus:
        for match in re.finditer(r"\b[A-Z][A-Z0-9]{1,8}\b", text):
            token = match.group(0)
            if token in ("I", "A", "THE"):
                continue
            key = common.norm_key(token)
            abbrs[key] = abbrs.get(key, 0) + 1
            abbr_first.setdefault(key, (token, seg_id, section))
    for key, freq in abbrs.items():
        if freq < 2:
            continue
        token, seg_id, section = abbr_first[key]
        if key not in entries:
            add(entries, token, "abbreviation", seg_id, section, abbr=token, occurrences=freq - 1)

    # drop generic single words that are only fragments of a longer locked term
    long_terms = [e for e in entries.values()
                  if len(e["source_term"].split()) > 1 and e.get("target_term")]
    for key, entry in list(entries.items()):
        words = entry["source_term"].split()
        if len(words) == 1 and entry["category"] not in ("metric", "abbreviation"):
            if any(entry["source_term"].lower() in m["source_term"].lower()
                   for m in long_terms):
                del entries[key]

    # drop a multiword entry that is a strict prefix of a longer entry
    for key, entry in list(entries.items()):
        words = entry["source_term"].split()
        if len(words) > 1:
            for other in entries.values():
                if other is entry:
                    continue
                other_words = other["source_term"].split()
                if len(other_words) > len(words) and other_words[:len(words)] == words:
                    del entries[key]
                    break

    ordered = sorted(entries.values(),
                     key=lambda e: (e["first_occurrence"] or "", -e["occurrences"]))
    return ordered


def main():
    common.setup_stdout()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--segments", required=True)
    parser.add_argument("--existing", default="", help="merge a previously locked glossary")
    parser.add_argument("--out", default="/app/work/glossary.json")
    parser.add_argument("--limit", type=int, default=120)
    args = parser.parse_args()

    segments = common.load_json(args.segments)
    seg_list = segments if isinstance(segments, list) else segments.get("segments", [])
    entries = extract(seg_list if isinstance(seg_list, list) else [])[:args.limit]

    conflicts = []
    if args.existing and os.path.exists(args.existing):
        existing = common.load_json(args.existing)
        if isinstance(existing, list):
            existing_entries = existing
        elif isinstance(existing, dict):
            existing_entries = existing.get("entries", [])
        else:
            existing_entries = []
        by_source = {}
        for item in existing_entries:
            if isinstance(item, dict):
                by_source[common.norm_key(item.get("source_term", ""))] = item
        locked = 0
        for entry in entries:
            old = by_source.get(common.norm_key(entry["source_term"]))
            if old and old.get("target_term"):
                if entry.get("target_term") and entry["target_term"] != old["target_term"]:
                    conflicts.append({"source_term": entry["source_term"],
                                      "target_terms": sorted({entry["target_term"], old["target_term"]})})
                entry["target_term"] = old["target_term"]
                entry["status"] = "locked"
                entry["basis"] = old.get("basis") or "previously locked"
                locked += 1
        print("existing glossary: %d locked term(s) merged" % locked)

    counts = {}
    for entry in entries:
        counts[entry["category"]] = counts.get(entry["category"], 0) + 1
    locked_total = sum(1 for e in entries if e.get("target_term"))
    payload = {
        "note": "initial glossary; target_term must be locked before translation and reused verbatim",
        "counts": counts,
        "locked": locked_total,
        "pending": len(entries) - locked_total,
        "conflicts": conflicts,
        "entries": entries,
    }
    common.dump_json(payload, args.out)
    print("extract_terms: %d entries (%d locked, %d pending), categories=%s" % (
        len(entries), locked_total, len(entries) - locked_total, counts))
    for conflict in conflicts:
        print("  conflict:", conflict["source_term"], "->", conflict["target_terms"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
