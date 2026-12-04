"""Audit an existing bilingual terminology table (C01)."""
from __future__ import annotations

import re

from common import first, norm_match, norm_space
from corpus import find_quote, locator, quote_at, source_label

ZH_KEYS = ("zh", "term_zh", "chinese", "中文", "中文术语", "zh_term", "cn")
EN_KEYS = ("en", "term_en", "english", "英文", "英文术语", "en_term")
ABBR_KEYS = ("abbr", "abbreviation", "缩写")
DOMAIN_KEYS = ("domain", "subfield", "领域", "子方向")
DEF_KEYS = ("definition", "def", "meaning", "定义", "含义", "释义")
SOURCE_KEYS = ("source", "来源", "reference", "citation")
EVID_KEYS = ("evidence", "evidence_ids", "evidence_id", "证据", "证据id")
STATUS_KEYS = ("status", "review_status", "状态", "收录状态")
NOTE_KEYS = ("note", "notes", "备注", "说明")
BOUNDARY_KEYS = ("boundary", "usage", "使用边界", "适用边界")
VARIANT_KEYS = ("variants", "aliases", "别名", "变体")


def normalize_rows(library):
    if isinstance(library, dict):
        unwrapped = False
        for key in ("terms", "rows", "items", "library", "entries", "data", "旧表"):
            value = library.get(key)
            if isinstance(value, list):
                library = value
                unwrapped = True
                break
            if isinstance(value, dict):
                for sub in ("terms", "rows", "items", "entries", "data"):
                    if isinstance(value.get(sub), list):
                        library = value[sub]
                        unwrapped = True
                        break
            if unwrapped:
                break
        if not unwrapped:
            library = [library]
    if not isinstance(library, list):
        return []
    rows = []
    for index, item in enumerate(library):
        if isinstance(item, str):
            parts = [p.strip() for p in re.split(r"[|\t]", item)]
            item = {"zh": parts[0] if parts else "", "en": parts[1] if len(parts) > 1 else ""}
        if not isinstance(item, dict):
            continue
        row = {
            "row_id": str(first(item, ("id", "term_id", "no", "编号"), f"R{index + 1:02d}")),
            "zh": norm_space(str(first(item, ZH_KEYS, ""))),
            "en": norm_space(str(first(item, EN_KEYS, ""))),
            "abbr": norm_space(str(first(item, ABBR_KEYS, ""))),
            "domain": norm_space(str(first(item, DOMAIN_KEYS, ""))),
            "definition": norm_space(str(first(item, DEF_KEYS, ""))),
            "source": norm_space(str(first(item, SOURCE_KEYS, ""))),
            "evidence_ids": [str(x) for x in _as_list(first(item, EVID_KEYS, []))],
            "status": norm_space(str(first(item, STATUS_KEYS, "collected"))),
            "note": norm_space(str(first(item, NOTE_KEYS, ""))),
            "boundary": norm_space(str(first(item, BOUNDARY_KEYS, ""))),
            "variants": [str(x) for x in _as_list(first(item, VARIANT_KEYS, []))],
            "raw": item,
        }
        if row["zh"] or row["en"]:
            rows.append(row)
    return rows


def _as_list(value):
    if value in (None, ""):
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        return [p.strip() for p in re.split(r"[;；,，]", value) if p.strip()]
    return [value]


def normalize_evidence(evidence):
    index = {}
    items = evidence
    if isinstance(items, dict):
        for key in ("evidence", "items", "records", "data"):
            if isinstance(items.get(key), list):
                items = items[key]
                break
        else:
            items = [dict(v, id=k) if isinstance(v, dict) else {"id": k, "quote": str(v)} for k, v in items.items()]
    if not isinstance(items, list):
        return index
    for item in items:
        if not isinstance(item, dict):
            continue
        eid = str(first(item, ("id", "evidence_id", "证据id"), ""))
        if not eid:
            continue
        index[eid] = {
            "id": eid,
            "source_id": str(first(item, ("source_id", "source", "来源id"), "")),
            "quote": norm_space(str(first(item, ("quote", "excerpt", "text", "原文", "引文"), ""))),
            "locator": norm_space(str(first(item, ("locator", "location", "page", "位置", "页码"), ""))),
            "term_id": str(first(item, ("term_id", "term", "条目"), "")),
        }
    return index


def _norm_key(text):
    return norm_match(text)


def load_misconceptions(path):
    import csv

    from common import read_text

    items = []
    if not path:
        return items
    try:
        reader = csv.DictReader(read_text(path).splitlines())
    except OSError:
        return items
    for row in reader:
        if row.get("zh") and row.get("en"):
            items.append({k: (v or "").strip() for k, v in row.items()})
    return items


def audit_library(case, corpus, lex, misconceptions=None):
    rows = normalize_rows(case.get("library"))
    misconceptions = misconceptions or []
    evidence_index = normalize_evidence(case.get("library_evidence"))
    issues = []
    changes = []
    pending = []
    kept = []
    seen_zh = {}
    seen_en = {}
    seen_entry = {}

    def best_locator(block, record):
        block_locator = locator(block)
        record_locator = record.get("locator", "")
        if block_locator and record_locator.startswith("p.") and "p." not in block_locator:
            return record_locator.split()[0] + " " + block_locator
        return block_locator or record_locator

    def row_locator(row):
        for eid in row.get("evidence_ids", []):
            record = evidence_index.get(eid)
            if not record:
                continue
            if record["quote"]:
                block = find_quote(corpus, record["quote"])
                if block is not None:
                    return best_locator(block, record)
            if record["locator"]:
                return record["locator"]
        return ""

    def add_issue(itype, severity, row, field, problem, fix, basis, quote=""):
        issues.append(
            {
                "issue_id": f"I{len(issues) + 1:03d}",
                "type": itype,
                "severity": severity,
                "location": {
                    "row_id": row.get("row_id", ""),
                    "field": field,
                    "quote": quote,
                    "locator": row_locator(row),
                },
                "problem": problem,
                "fix": fix,
                "basis": basis,
            }
        )

    for row in rows:
        row_issues_before = len(issues)
        entry = lex.lookup_zh(row["zh"]) if row["zh"] else None
        if entry is None and row["en"]:
            entry = lex.lookup_en(row["en"])

        if not row["zh"] or not row["en"]:
            if entry and not row["zh"]:
                changes.append(
                    {
                        "change_id": f"CH{len(changes) + 1:03d}",
                        "term_id": row["row_id"],
                        "op": "fill",
                        "field": "zh",
                        "before": "",
                        "after": entry["zh"],
                        "reason": "旧表缺中文，按词表补",
                        "basis": f"lexicon {entry['id']}",
                    }
                )
                row["zh"] = entry["zh"]
                row["confidence"] = "medium"
                row["mapping_basis"] = "one_side_lexicon"
            if entry and not row["en"]:
                changes.append(
                    {
                        "change_id": f"CH{len(changes) + 1:03d}",
                        "term_id": row["row_id"],
                        "op": "fill",
                        "field": "en",
                        "before": "",
                        "after": entry["en"],
                        "reason": "旧表缺英文，按词表补",
                        "basis": f"lexicon {entry['id']}",
                    }
                )
                row["en"] = entry["en"]
                row["confidence"] = "medium"
                row["mapping_basis"] = "one_side_lexicon"
            if not row["zh"] or not row["en"]:
                add_issue(
                    "missing_term_field", "major", row, "zh/en",
                    "条目缺中文或英文，无法核对中英对应",
                    "移入待补证表，补齐中英两侧后再收录",
                    "旧表字段为空",
                )
                pending.append(_to_pending(row, "missing_term_field", "旧表条目缺中文或英文"))
                continue

        # 1. duplicate detection by Chinese or English surface form
        key_zh = _norm_key(row["zh"])
        key_en = _norm_key(row["en"])
        duplicate_of = ""
        if entry and entry["id"] in seen_entry and seen_entry[entry["id"]] != row["row_id"]:
            duplicate_of = seen_entry[entry["id"]]
        elif key_zh and key_zh in seen_zh and seen_zh[key_zh] != row["row_id"]:
            duplicate_of = seen_zh[key_zh]
        elif not key_zh and key_en and key_en in seen_en and seen_en[key_en] != row["row_id"]:
            duplicate_of = seen_en[key_en]
        if entry:
            seen_entry.setdefault(entry["id"], row["row_id"])
        if key_zh:
            seen_zh.setdefault(key_zh, row["row_id"])
        if key_en:
            seen_en.setdefault(key_en, row["row_id"])
        if duplicate_of:
            add_issue(
                "duplicate_term", "major", row, "zh/en",
                f"与 {duplicate_of} 重复表达同一概念（{row['zh']} / {row['en']}）",
                f"合并到 {duplicate_of}，本行改为别名，不单独保留",
                f"同一中文或英文词形在本表出现两次：{row['zh']} / {row['en']}",
            )
            changes.append(
                {
                    "change_id": f"CH{len(changes) + 1:03d}",
                    "term_id": row["row_id"],
                    "op": "merge",
                    "field": "row",
                    "before": f"{row['zh']} / {row['en']}",
                    "after": f"merged_into:{duplicate_of}",
                    "reason": "重复词形合并",
                    "basis": "audit:duplicate_term",
                }
            )
            continue

        # 2. known wrong pairs take precedence over the generic lexicon check
        known_error = None
        for item in misconceptions:
            if _norm_key(item["zh"]) == key_zh and _norm_key(item["en"]) == key_en:
                known_error = item
                break
        if known_error:
            add_issue(
                "concept_mismatch", "critical", row, "en",
                f"已知错译：{known_error['zh']} 被写成 “{known_error['en']}”",
                f"改为 “{known_error['correct_en']}”；原因：{known_error['why']}",
                f"misconceptions.csv: {known_error['correct_zh']} = {known_error['correct_en']}",
                quote=row["en"],
            )
            changes.append(
                {
                    "change_id": f"CH{len(changes) + 1:03d}",
                    "term_id": row["row_id"],
                    "op": "replace",
                    "field": "en",
                    "before": row["en"],
                    "after": known_error["correct_en"],
                    "reason": known_error["why"],
                    "basis": "misconceptions.csv",
                }
            )
            row["en"] = known_error["correct_en"]
            key_en = _norm_key(row["en"])
            entry = entry or lex.lookup_zh(row["zh"])
            if entry:
                row["wrong"] = sorted(set(row.get("wrong") or []) | {known_error["en"]})
                row["wrong_reason"] = known_error["why"]

        # 3. concept mapping against the curated lexicon
        if entry:
            if row["en"] and _norm_key(row["en"]) != _norm_key(entry["en"]) and not known_error:
                wrong_match = any(_norm_key(w) == _norm_key(row["en"]) for w in entry["wrong"])
                if not wrong_match:
                    add_issue(
                        "concept_mismatch", "critical", row, "en",
                        f"英文对应与标准译名不一致：表中 “{row['en']}”，标准为 “{entry['en']}”",
                        f"将 en 改为 “{entry['en']}”",
                        f"{entry['prior']} / lexicon {entry['id']}：{entry['zh']} = {entry['en']}",
                        quote=row["en"],
                    )
                else:
                    add_issue(
                        "concept_mismatch", "critical", row, "en",
                        f"英文使用了明确错译 “{row['en']}”",
                        f"将 en 改为 “{entry['en']}”；错译原因：{entry['wrong_reason']}",
                        f"lexicon {entry['id']} wrong-list",
                        quote=row["en"],
                    )
                changes.append(
                    {
                        "change_id": f"CH{len(changes) + 1:03d}",
                        "term_id": row["row_id"],
                        "op": "replace",
                        "field": "en",
                        "before": row["en"],
                        "after": entry["en"],
                        "reason": "统一为标准译名",
                        "basis": f"lexicon {entry['id']}",
                    }
                )
                row["en"] = entry["en"]
            if not row["definition"] and entry["definition"]:
                row["definition"] = entry["definition"]
                changes.append(
                    {
                        "change_id": f"CH{len(changes) + 1:03d}",
                        "term_id": row["row_id"],
                        "op": "fill",
                        "field": "definition",
                        "before": "",
                        "after": entry["definition"],
                        "reason": "补足一句话定义",
                        "basis": f"lexicon {entry['id']}",
                    }
                )
            if not row["boundary"] and entry["boundary"] and row["evidence_ids"]:
                row["boundary"] = entry["boundary"]
                changes.append(
                    {
                        "change_id": f"CH{len(changes) + 1:03d}",
                        "term_id": row["row_id"],
                        "op": "fill",
                        "field": "boundary",
                        "before": "",
                        "after": entry["boundary"],
                        "reason": "补足使用边界",
                        "basis": f"lexicon {entry['id']}",
                    }
                )
            if not row["abbr"] and entry["abbr"]:
                row["abbr"] = entry["abbr"]
                changes.append(
                    {
                        "change_id": f"CH{len(changes) + 1:03d}",
                        "term_id": row["row_id"],
                        "op": "fill",
                        "field": "abbr",
                        "before": "",
                        "after": entry["abbr"],
                        "reason": "补足常用缩写",
                        "basis": f"lexicon {entry['id']}",
                    }
                )
            if not row["domain"] and entry["domain"]:
                row["domain"] = entry["domain"]
                changes.append(
                    {
                        "change_id": f"CH{len(changes) + 1:03d}",
                        "term_id": row["row_id"],
                        "op": "fill",
                        "field": "domain",
                        "before": "",
                        "after": entry["domain"],
                        "reason": "补足子方向",
                        "basis": f"lexicon {entry['id']}",
                    }
                )
            variants = set(row["variants"])
            variants.update(entry["variants"])
            row["variants"] = sorted(v for v in variants if v and _norm_key(v) != _norm_key(row["zh"]))
        else:
            add_issue(
                "not_in_lexicon", "info", row, "zh",
                f"“{row['zh']}” 不在内置词表中，无法用标准译名核对",
                "保留原条目，confidence 记 medium，待补证后再升 high",
                "lexicon lookup: no match",
            )
            row["confidence"] = "medium"

        # 4. evidence checks
        verified = []
        if not row["evidence_ids"]:
            add_issue(
                "missing_evidence", "major", row, "evidence",
                f"条目没有证据 ID，只有来源描述 “{row['source']}”，无法回查原文",
                "移入待补证表，补齐文献与位置后再收录",
                "旧表该行 evidence_ids 为空",
            )
            pending.append(_to_pending(row, "no_evidence", "旧表条目缺证据 ID 与来源"))
            continue
        for eid in row["evidence_ids"]:
            record = evidence_index.get(eid)
            if not record:
                add_issue(
                    "dangling_evidence", "major", row, "evidence_ids",
                    f"证据 ID {eid} 在 existing-evidence 中不存在",
                    "删除该 ID 或补入对应证据记录",
                    f"evidence index 无 {eid}",
                )
                continue
            if record["quote"]:
                block = find_quote(corpus, record["quote"])
                if block is None:
                    add_issue(
                        "unverifiable_quote", "critical", row, "evidence",
                        f"证据 {eid} 的引文在来源材料中找不到逐字对应",
                        "回到原文核对引文；无法核实的条目移入待补证表",
                        f"quote not found: {record['quote'][:60]}",
                        quote=record["quote"],
                    )
                    continue
                verified.append(
                    {
                        "evidence_id": eid,
                        "block": block,
                        "quote": record["quote"],
                        "locator": best_locator(block, record),
                        "source_label": source_label(block, best_locator(block, record)),
                    }
                )
            else:
                add_issue(
                    "missing_evidence_quote", "major", row, "evidence",
                    f"证据 {eid} 只有位置没有原文引句",
                    "补录原文短引句后再作为可核验证据",
                    f"evidence {eid} quote empty",
                )
        if not verified:
            pending.append(_to_pending(row, "evidence_not_verified", "证据无法回到原文逐字核实"))
            continue
        row["source"] = verified[0]["source_label"]

        # 4. definition / boundary quality
        if not row["definition"]:
            add_issue(
                "definition_missing", "minor", row, "definition",
                "条目缺一句话定义",
                "补写不超过 40 字的概念定义",
                "旧表 definition 为空",
            )
        elif len(row["definition"]) > 80:
            add_issue(
                "definition_too_long", "minor", row, "definition",
                "定义超过 80 字，接近摘抄而非自述",
                "压缩为一句自述定义，原文长句放证据",
                f"definition length={len(row['definition'])}",
            )
        if not row["boundary"]:
            add_issue(
                "boundary_missing", "info", row, "boundary",
                "未写使用边界（何时该用、何时不该用）",
                "补一条边界，例如与近义术语的分工",
                "旧表 boundary 为空",
            )

        row["evidence"] = verified
        row["source"] = row["source"] or verified[0]["source_label"]
        if entry and verified:
            quote_text = norm_match(verified[0].get("quote", ""))
            if norm_match(entry.get("zh", "")) and norm_match(entry.get("zh", "")) in quote_text and norm_match(entry.get("en", "")) in quote_text:
                row["mapping_basis"] = "parallel_quote"
        row["confidence"] = row.get("confidence") or "high"
        row["domain"] = row.get("domain") or case.get("domain", "")
        row["definition_basis"] = row.get("definition_basis") or "lexicon_prior"
        row["mapping_basis"] = row.get("mapping_basis") or "one_side_lexicon"
        row["review_status"] = row.get("review_status") or "unreviewed"
        row["status"] = "collected"
        kept.append(row)

    # 5. cross-row variant conflicts (same Chinese, different English)
    grouped = {}
    for row in kept:
        grouped.setdefault(_norm_key(row["zh"]), []).append(row)
    for key, group in grouped.items():
        if len(group) > 1:
            ens = {_norm_key(r["en"]) for r in group}
            if len(ens) > 1:
                add_issue(
                    "variant_conflict", "major", group[0], "en",
                    f"同一中文 “{group[0]['zh']}” 对应多个英文：{', '.join(r['en'] for r in group)}",
                    "只保留一个标准英文，其余降为 variants 或错译",
                    "同表内一中对多英",
                )

    ordered_issues = sorted(issues, key=lambda i: ("critical", "major", "minor", "info").index(i["severity"]))
    for index, issue in enumerate(ordered_issues, 1):
        issue["issue_id"] = f"I{index:03d}"
    return {
        "terms": kept,
        "pending": pending,
        "issues": ordered_issues,
        "changes": changes,
        "rows_total": len(rows),
    }


def _to_pending(row, reason, detail):
    candidate = dict(row)
    candidate.update(
        {
            "candidate_id": f"P-{row.get('row_id', 'ROW')}",
            "review_status": "pending",
            "status": "pending",
            "reason": reason,
            "note": detail,
            "confidence": "low",
        }
    )
    return candidate
