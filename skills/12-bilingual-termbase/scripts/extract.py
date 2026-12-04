"""Turn corpus matches into terminology entries with traceable evidence."""
from __future__ import annotations

import re

from common import norm_match, norm_space
from corpus import find_quote, locator, quote_at, source_label

PAIR_ZH_EN = re.compile(r"([\u4e00-\u9fff]{2,12})\s*[（(]\s*([A-Za-z][A-Za-z0-9\-\s/]{1,40})\s*[)）]")
PAIR_EN_ZH = re.compile(r"([A-Za-z][A-Za-z0-9\-\s/]{1,40})\s*[（(]\s*([\u4e00-\u9fff]{2,12})\s*[)）]")
STOP_EN = {"fig", "figs", "table", "eq", "ref", "refs", "et al", "min", "max", "nm", "ml", "mg", "g", "h", "s", "no"}


def _evidence_from_occurrences(occurrences, limit=3):
    """Pick up to ``limit`` blocks, preferring blocks that contain both languages."""
    by_block = {}
    for occ in occurrences:
        key = occ["block"]["block_id"]
        slot = by_block.setdefault(key, {"block": occ["block"], "langs": set(), "start": occ["start"], "end": occ["end"]})
        slot["langs"].add(occ["lang"])
        slot["start"] = min(slot["start"], occ["start"])
        slot["end"] = max(slot["end"], occ["end"])
    both = [v for v in by_block.values() if len(v["langs"]) >= 2]
    single = [v for v in by_block.values() if len(v["langs"]) < 2]
    ordered = both + single
    return ordered[:limit]


def _term_from_entry(entry, occurrences, domain):
    picks = _evidence_from_occurrences(occurrences)
    if not picks:
        return None
    langs = set()
    for occ in occurrences:
        langs.add(occ["lang"])
    parallel = any(len(p["langs"]) >= 2 for p in picks)
    evidence = []
    for pick in picks:
        block = pick["block"]
        evidence.append(
            {
                "block": block,
                "langs": sorted(pick["langs"]),
                "quote": quote_at(block, pick["start"], pick["end"]),
                "locator": locator(block),
                "source_label": source_label(block),
            }
        )
    if parallel:
        mapping_basis = "parallel_quote"
        confidence = "high"
    elif "zh" in langs and "en" in langs:
        mapping_basis = "same_source_bilingual"
        confidence = "high" if entry["prior"] in ("IUPAC 2015", "GB/T 19587-2017") else "medium"
    elif entry["prior"] in ("IUPAC 2015", "GB/T 19587-2017"):
        mapping_basis = "standard_prior"
        confidence = "high"
    else:
        mapping_basis = "one_side_lexicon"
        confidence = "medium"
    term = {
        "term_id": entry["id"] or f"T{abs(hash(entry['zh'])) % 10000:04d}",
        "zh": entry["zh"],
        "en": entry["en"],
        "abbr": entry["abbr"],
        "domain": domain or entry["domain"],
        "definition": entry["definition"],
        "definition_basis": "lexicon_prior",
        "boundary": entry["boundary"],
        "variants": entry["variants"],
        "wrong": entry["wrong"],
        "wrong_reason": entry["wrong_reason"],
        "evidence": evidence,
        "confidence": confidence,
        "mapping_basis": mapping_basis,
        "review_status": "unreviewed",
        "status": "collected",
        "note": "",
        "prior": entry["prior"],
    }
    return term


def build_terms(corpus, lex, domain, max_terms=40):
    occurrences = {}
    for block in corpus:
        for match in lex.find(block["text"]):
            occurrences.setdefault(match["entry_id"], []).append(
                {
                    "block": block,
                    "lang": match["lang"],
                    "start": match["start"],
                    "end": match["end"],
                    "surface": match["surface"],
                }
            )
    terms = []
    for entry in lex.entries:
        occ = occurrences.get(entry["id"])
        if not occ:
            continue
        term = _term_from_entry(entry, occ, domain)
        if term:
            term["occurrence_count"] = len(occ)
            terms.append(term)
    terms.sort(key=lambda t: (0 if t["confidence"] == "high" else 1, -t["occurrence_count"], t["term_id"]))
    if len(terms) > max_terms:
        for extra in terms[max_terms:]:
            extra["status"] = "deferred"
        terms = terms[:max_terms]
    return terms


def discover_pairs(corpus, lex, domain, limit=40):
    """Find zh/en pairs written in parentheses that the lexicon does not know."""
    found = []
    seen = set()
    for block in corpus:
        text = block["text"]
        if len(re.findall(r"[\u4e00-\u9fff]", text)) < 10:
            continue
        for regex, zh_group, en_group in ((PAIR_ZH_EN, 1, 2), (PAIR_EN_ZH, 2, 1)):
            for match in regex.finditer(text):
                zh = norm_space(match.group(zh_group))
                en = norm_space(match.group(en_group))
                if not zh or not en:
                    continue
                if zh.startswith(("如图", "见表", "参见", "例如")):
                    continue
                if en.lower().strip(".") in STOP_EN or len(en) < 3:
                    continue
                key = (zh, en.lower())
                if key in seen:
                    continue
                if lex.lookup_zh(zh) or lex.lookup_en(en):
                    continue
                quote = quote_at(block, match.start(), match.end())
                if not quote:
                    continue
                seen.add(key)
                found.append(
                    {
                        "candidate_id": f"C{len(found) + 1:03d}",
                        "zh": zh,
                        "en": en,
                        "abbr": "",
                        "domain": domain,
                        "definition": "材料只给出中英对照，未给出可核验定义",
                        "definition_basis": "not_reported",
                        "boundary": "",
                        "variants": [],
                        "wrong": [],
                        "wrong_reason": "",
                        "evidence": [
                            {
                                "block": block,
                                "langs": ["zh", "en"],
                                "quote": quote,
                                "locator": locator(block),
                                "source_label": source_label(block),
                            }
                        ],
                        "confidence": "low",
                        "mapping_basis": "parenthetical_pair",
                        "review_status": "pending",
                        "status": "pending",
                        "reason": "not_in_lexicon_and_no_definition",
                        "note": "材料只见括注对照，定义与使用边界需另找来源补证",
                    }
                )
                if len(found) >= limit:
                    return found
    return found


def verify_term_quotes(terms, corpus):
    """Attach verification flags; a quote that cannot be found is marked."""
    for term in terms:
        for item in term.get("evidence", []):
            item["quote_verified"] = find_quote(corpus, item["quote"]) is not None
    return terms
