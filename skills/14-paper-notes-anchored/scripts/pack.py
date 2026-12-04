#!/usr/bin/env python3
"""Assemble result.json, result.md and result.csv from a validated draft."""
from __future__ import annotations

import os

import audit
import common as C
import render


def is_example_path(path, forced=False):
    if forced:
        return True
    parts = [p.lower() for p in os.path.abspath(path).replace("\\", "/").split("/")]
    return "examples" in parts or os.path.basename(path).lower().startswith("example")


def _enrich_locations(notes, index):
    paragraphs = {p["pid"]: p for p in index["paragraphs"]}
    for path, claim, location, kind, obj in list(C.iter_anchor_fields(notes)):
        if not isinstance(obj, dict):
            continue
        loc = obj.get("location")
        if not isinstance(loc, dict):
            continue
        paragraph = paragraphs.get(loc.get("paragraph"))
        if not paragraph:
            continue
        if loc.get("page") in (None, ""):
            loc["page"] = paragraph["page"] if paragraph["page"] is not None else "not_reported"
        if not loc.get("section"):
            loc["section"] = paragraph["sid"]


def _checks(report):
    codes = {e["code"] for e in report["errors"]}
    return {
        "schema_complete": not any(c.startswith("E-NOTES-KEY") or c.startswith("E-FIELD") for c in codes),
        "anchors_verbatim": not any(c.startswith("E-ANCHOR") for c in codes),
        "numbers_traced": not any(c in codes for c in ("E-NUMBER-NOT-IN-QUOTE", "E-VALUE-MISMATCH")),
        "units_and_directions": not any(c in codes for c in (
            "E-UNIT-MISSING", "E-DIRECTION-MISSING", "E-DIRECTION-MISMATCH")),
        "limits_separated": not any(c in codes for c in ("E-LIMIT-ORIGIN", "E-LIMIT-BASIS")),
        "sections_covered": report["stats"]["sections_ratio"] >= 0.8,
        "answers_complete": report["stats"]["questions"] > 0 and
                            report["stats"]["answers"] >= report["stats"]["questions"],
    }


def build_result(draft, index, case, out_path, status="auto", summary="",
                 force=False, write_preview=True):
    draft = audit.normalize_notes(draft)
    report = audit.validate_draft(draft, index, case)
    if report["errors"] and not force:
        return None, report
    notes = draft["notes"]
    _enrich_locations(notes, index)
    status_value, status_reason = audit.decide_status(notes, index, report, explicit=status)
    if not index.get("questions"):
        if status_value == "success":
            status_value = "partial"
            status_reason = "case 未提供 questions，无法验证问题回答覆盖"
        notes.setdefault("uncertainty", [])
        if not any(C.norm_key(item.get("field") or item.get("item") or "") == "questions"
                   for item in notes["uncertainty"] if isinstance(item, dict)):
            notes["uncertainty"].append({
                "item": "case 未提供 questions",
                "field": "questions",
                "why": "case.json 没有提供 questions，无法核对问题回答覆盖与答案锚点。",
                "next": "补充 case.json 的 questions 后重新 prepare/check/pack。",
                "severity": "major",
            })
        report["warnings"].append(audit._warn(
            "W-CASE-NO-QUESTIONS", "questions",
            "case 未提供 questions；结果降级为 partial，并在 uncertainty 说明"))
    if status_value in ("partial", "cannot_determine") and not notes.get("uncertainty"):
        report["warnings"].append(audit._warn(
            "W-UNCERTAINTY-EMPTY", "uncertainty",
            "status=%s 但没有 uncertainty 说明缺口/边界" % status_value))
    coverage = report["coverage"]
    evidence = audit.build_evidence(notes, index)
    coverage["evidence"] = {
        "claims": report["stats"]["anchors"],
        "verified": report["stats"]["anchors_ok"],
        "unique_quotes": len(evidence),
        "numbers_checked": report["stats"]["numbers_checked"],
        "numbers_missing": report["stats"]["numbers_missing"],
    }
    summary_text = summary or draft.get("summary") or audit.auto_summary(index, notes, coverage)
    paper = dict(draft.get("paper") or {})
    if not paper.get("title"):
        paper["title"] = index.get("paper_title") or C.paper_title(index["sections"])
    if not paper.get("source_id") and index.get("sources"):
        paper["source_id"] = index["sources"][0]["source_id"]
    for key in ("doi", "year", "venue", "authors"):
        paper.setdefault(key, "not_reported")
    change_log = []
    for item in draft.get("change_log") or []:
        if isinstance(item, dict):
            change_log.append(item)
        else:
            change_log.append({"step": "draft", "action": str(item), "at": C.now_iso()})
    change_log.append({
        "step": "index", "action": "build_index",
        "detail": "%d sources, %d paragraphs, %d sections, page_mode=%s" % (
            index["stats"]["sources"], index["stats"]["paragraphs"],
            index["stats"]["sections"], index["page_mode"]),
        "at": C.now_iso(),
    })
    change_log.append({
        "step": "validate", "action": "validate_notes",
        "detail": "%d error(s), %d warning(s)" % (len(report["errors"]), len(report["warnings"])),
        "at": C.now_iso(),
    })
    change_log.append({
        "step": "pack", "action": "assemble_result",
        "detail": "status=%s; evidence=%d" % (status_value, len(evidence)),
        "at": C.now_iso(),
    })
    result = {
        "case_id": index.get("case_id", "") or draft.get("case_id", ""),
        "status": status_value,
        "status_reason": status_reason,
        "summary": summary_text,
        "paper": paper,
        "notes": notes,
        "answers": notes.get("answers") or [],
        "evidence": evidence,
        "coverage": coverage,
        "uncertainty": notes.get("uncertainty") or [],
        "change_log": change_log,
        "checks": _checks(report),
        "provenance": {
            "case": C.safe_path(os.path.basename(draft.get("case_path") or "")),
            "inputs": [C.safe_path(os.path.basename(s["path"])) for s in index.get("sources", [])],
            "scripts": ["scripts/ingest.py", "scripts/scan.py", "scripts/audit.py", "scripts/pack.py"],
            "index": {
                "sources": index["stats"]["sources"],
                "paragraphs": index["stats"]["paragraphs"],
                "sections": index["stats"]["sections"],
                "page_mode": index["page_mode"],
            },
            "generated_at": C.now_iso(),
        },
        "validation": {
            "errors": [e["code"] + ": " + e["message"] for e in report["errors"]],
            "warnings": [w["code"] + ": " + w["message"] for w in report["warnings"]],
        },
    }
    result["questions"] = index.get("questions") or []
    # Make every declared output_contract field addressable at the top level.
    # Mapped aliases are copied; unmapped fields are explicit nulls so a reviewer
    # can see the gap instead of silently losing the contract.
    field_status, contract_extra = audit.contract_status(case or {}, result)
    result["field_status"] = field_status
    result["contract_extra"] = contract_extra
    result["contract_status"] = {
        "declared": len(field_status),
        "filled": sorted(k for k, v in field_status.items() if v.get("status") == "filled"),
        "missing": sorted(k for k, v in field_status.items() if v.get("status") != "filled"),
        "extra": sorted(contract_extra.keys()),
    }
    for field, state in field_status.items():
        if field not in result:
            target = state.get("path")
            result[field] = C.get_path(result, target) if target else None
    missing_contract = [k for k, v in field_status.items() if v.get("status") != "filled"]
    if missing_contract:
        message = "契约字段未填充：%s" % ", ".join(sorted(missing_contract))
        report["warnings"].append(audit._warn("W-CONTRACT-MISSING", "output_contract", message))
        result["checks"]["schema_complete"] = False
        result["validation"]["warnings"].append("W-CONTRACT-MISSING: " + message)
    if is_example_path(out_path):
        result["EXAMPLE"] = True

    C.write_json(out_path, result)
    if write_preview:
        base = os.path.splitext(out_path)[0]
        C.write_text(base + ".md", render.render_markdown(result))
        C.write_text(base + ".csv", render.render_csv(result))
    return result, report


def print_report(report):
    print("errors: %d | warnings: %d" % (len(report["errors"]), len(report["warnings"])))
    for item in report["errors"][:40]:
        print("  [%s] %s :: %s" % (item["code"], item["path"], item["message"]))
        if item.get("hint"):
            print("        hint: %s" % item["hint"])
    for item in report["warnings"][:25]:
        print("  [%s] %s :: %s" % (item["code"], item["path"], item["message"]))
    stats = report["stats"]
    print("stats: results=%d limits=%d(%d/%d) sections=%d/%d answers=%d/%d anchors=%d/%d" % (
        stats["results"], stats["limits_author"] + stats["limits_reviewer"],
        stats["limits_author"], stats["limits_reviewer"],
        stats["sections_covered"], stats["sections_total"],
        stats["answers"], stats["questions"], stats["anchors_ok"], stats["anchors"]))
