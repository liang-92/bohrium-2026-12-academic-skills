#!/usr/bin/env python3
"""CLI for the structured paper-notes skill.

Commands
  index     build /app/work/paragraph-index.json from /input/case.json
  scan      candidate numbers, limitation cues, conflicts, objects
  read      read one section with [pid page section] anchors
  template  write a notes draft pre-filled with sections and questions
  check     validate a draft against the index (exit 1 on blocking errors)
  pack      validate + assemble /app/output/result.json (+ result.md / result.csv)
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import audit  # noqa: E402
import common as C  # noqa: E402
import ingest  # noqa: E402
import pack as packer  # noqa: E402
import scan as scanner  # noqa: E402


def _default_work(name):
    # The platform contract uses /app/work on POSIX; local Windows runs use work/.
    # Do not probe a drive-root work directory: it is not the platform contract.
    base = "/app/work" if os.name != "nt" else "work"
    return os.path.join(base, name)


def _default_output():
    return "/app/output/result.json" if os.name != "nt" else os.path.join("output", "result.json")


def _default_case():
    return "/input/case.json" if os.name != "nt" and os.path.exists("/input/case.json") else ""


def _load_index(args, build_if_missing=True):
    if getattr(args, "index", "") and os.path.exists(args.index):
        index = C.load_json(args.index)
        case_path = getattr(args, "case", "") or _default_case()
        if case_path and os.path.exists(case_path):
            case = C.load_json(case_path)
            # case.json is the input contract: a stale index must not keep
            # questions that the current case no longer declares.
            index["questions"] = C.extract_questions(case)
        else:
            case = {"output_contract": index.get("contract") or []}
        return index, case
    case_path = getattr(args, "case", "") or _default_case()
    if not case_path:
        raise SystemExit("找不到 case.json：请用 --case 指定，或把输入放在 /input/case.json")
    if not build_if_missing:
        raise SystemExit("找不到 index：请先跑 notes.py index --case %s" % case_path)
    index, case = ingest.build_index(case_path, getattr(args, "input_dir", ""),
                                     getattr(args, "task", ""))
    index["questions"] = C.extract_questions(case)
    return index, case


def cmd_index(args):
    case_path = args.case or _default_case()
    if not case_path:
        raise SystemExit("找不到 case.json：请用 --case 指定，或把输入放在 /input/case.json")
    index, _ = ingest.build_index(case_path, args.input_dir, args.task)
    out = args.out or _default_work("paragraph-index.json")
    C.write_json(out, index)
    print(ingest.format_index_summary(index))
    print("index -> %s" % out)
    return 0


def cmd_scan(args):
    index, _ = _load_index(args)
    scan = scanner.build_scan(index)
    out = args.out or _default_work("candidates.json")
    C.write_json(out, scan)
    print(scanner.format_scan_summary(scan))
    print("candidates -> %s" % out)
    return 0


def _paragraph_label(paragraph):
    page = paragraph["page"] if paragraph["page"] is not None else "not_reported"
    return "[%s p.%s %s]" % (paragraph["pid"], page, paragraph["sid"])


def cmd_read(args):
    index, _ = _load_index(args)
    if args.outline:
        for section in index["sections"]:
            print("%s  L%d  %-46s %5d chars  p.%s-%s  %s" % (
                section["sid"], section["level"], section["title"][:46], section["chars"],
                section["page_start"] if section["page_start"] else "-",
                section["page_end"] if section["page_end"] else "-",
                ",".join(section["paragraphs"][:2])))
        return 0

    paragraphs = index["paragraphs"]
    if args.pids:
        wanted = [p.strip() for p in args.pids.split(",") if p.strip()]
        paragraphs = [p for p in paragraphs if p["pid"] in wanted]
    elif args.section:
        section = audit._section_ref(index, args.section)
        if section is None:
            raise SystemExit("找不到章节：%s（先跑 --outline）" % args.section)
        paragraphs = [p for p in paragraphs if p["sid"] == section["sid"]]
    if args.kind:
        kinds = {k.strip() for k in args.kind.split(",")}
        paragraphs = [p for p in paragraphs if p["kind"] in kinds]
    if args.grep:
        needle = C.norm_key(args.grep)
        paragraphs = [p for p in paragraphs if needle in C.norm_key(p["text"])]
    if not paragraphs:
        print("(no paragraph matched)")
        return 0
    used = 0
    for paragraph in paragraphs:
        text = paragraph["text"]
        if args.max_chars and used + len(text) > args.max_chars:
            remaining = max(0, args.max_chars - used)
            if remaining < 80:
                break
            text = text[:remaining] + " …"
        print("%s %s" % (_paragraph_label(paragraph), text))
        used += len(text)
        if args.max_chars and used >= args.max_chars:
            break
    return 0


def build_template(index, case_path=""):
    title = index.get("paper_title") or C.paper_title(index["sections"])
    structure = []
    for section in index["sections"]:
        if not C.is_substantive(section):
            continue
        first = next((p for p in index["paragraphs"] if p["sid"] == section["sid"]), None)
        structure.append({
            "section": section["sid"],
            "heading": section["heading"],
            "purpose": "",
            "gist": "",
            "location": {
                "paragraph": first["pid"] if first else "",
                "page": first["page"] if first and first["page"] is not None else "not_reported",
                "section": section["sid"],
                "quote": "",
            },
        })
    tables = []
    for obj in scanner.scan_objects(index):
        referenced_only = obj.get("referenced_only", False)
        if referenced_only:
            readable, reason, impact = "unable_to_read", "正文引用了该表，但材料未提供表体或题注", "minor"
        elif obj.get("readable"):
            readable, reason, impact = "readable", "", "none"
        else:
            readable, reason, impact = "unable_to_read", "未能从材料中读取该图表内容", "none"
        entry = {
            "id": obj["id"],
            "readable": readable,
            "reason": reason,
            "impact": impact,
            "location": {
                "paragraph": obj.get("caption_pid") or "",
                "page": obj.get("page") if obj.get("page") is not None else "not_reported",
                "section": obj.get("sid", ""),
                "object": obj["id"],
                "quote": "",
            },
        }
        if referenced_only:
            entry["referenced_at"] = {"location": dict(entry["location"])}
        tables.append(entry)
    draft = {
        "case_id": index.get("case_id", ""),
        "case_path": case_path,
        "paper": {"title": title, "source_id": index["sources"][0]["source_id"] if index.get("sources") else "",
                  "doi": "not_reported", "year": "not_reported", "venue": "not_reported"},
        "notes": {
            "question": {"text": "", "location": {}},
            "design": {"type": "", "text": "", "location": {}},
            "sample": {"n": "", "population": "", "setting": "", "source": "", "location": {}},
            "methods": {"summary": "", "conditions": [], "measurements": [],
                        "statistics": {"text": "", "location": {}}, "location": {}},
            "results": [],
            "conclusion": {"text": "", "strength": "", "strength_scope": "", "location": {}},
            "limits": [],
            "reuse": [],
            "uncertainty": [],
            "structure": structure,
            "conflicts": [],
            "tables_figures": tables,
            "answers": [
                {"qid": q.get("qid", ""), "question": q.get("text", ""), "answer": "",
                 "status": "answered", "location": {}}
                for q in index.get("questions", [])
            ],
            "unread_sections": [],
        },
        "summary": "",
        "change_log": [],
    }
    return draft


def cmd_template(args):
    index, _ = _load_index(args)
    draft = build_template(index, args.case)
    out = args.out or _default_work("notes-draft.json")
    C.write_json(out, draft)
    print("template -> %s" % out)
    print("sections to fill: %d | questions: %d | objects: %d" % (
        len(draft["notes"]["structure"]), len(index.get("questions", [])),
        len(draft["notes"]["tables_figures"])))
    return 0


def cmd_prepare(args):
    case_path = args.case or _default_case()
    if not case_path:
        raise SystemExit("找不到 case.json：请用 --case 指定，或把输入放在 /input/case.json")
    index, _ = ingest.build_index(case_path, args.input_dir, args.task)
    index_path = _default_work("paragraph-index.json")
    C.write_json(index_path, index)
    scan = scanner.build_scan(index)
    candidates_path = _default_work("candidates.json")
    C.write_json(candidates_path, scan)
    draft = build_template(index, case_path)
    draft_path = _default_work("notes-draft.json")
    C.write_json(draft_path, draft)
    print(ingest.format_index_summary(index))
    print(scanner.format_scan_summary(scan))
    print("draft -> %s (%d sections, %d questions, %d objects)" % (draft_path, 
        len(draft["notes"]["structure"]), len(index.get("questions", [])),
        len(draft["notes"]["tables_figures"])))
    return 0


def cmd_check(args):
    index, case = _load_index(args)
    draft = C.load_json(args.draft)
    draft = audit.normalize_notes(draft)
    report = audit.validate_draft(draft, index, case)
    packer.print_report(report)
    if args.report:
        C.write_json(args.report, report)
        print("report -> %s" % args.report)
    if report["errors"] and not args.no_fail:
        return 1
    return 0


def cmd_pack(args):
    index, case = _load_index(args)
    draft = C.load_json(args.draft)
    draft.setdefault("case_path", args.case or "")
    result, report = packer.build_result(
        draft, index, case, args.out, status=args.status, summary=args.summary,
        force=args.force, write_preview=not args.no_preview)
    if result is None:
        print("pack refused: %d blocking error(s)" % len(report["errors"]))
        packer.print_report(report)
        return 2
    print("packed -> %s" % args.out)
    print("status: %s (%s)" % (result["status"], result["status_reason"]))
    print("notes: %s" % ("; ".join(sorted(result["notes"].keys()))))
    print("evidence: %d | contract fields: %d" % (len(result["evidence"]), len(result["field_status"])))
    if report["warnings"]:
        print("warnings: %d (see validation.warnings in result.json)" % len(report["warnings"]))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="Structured paper notes skill")
    parser.add_argument("--version", action="version", version="1.0.0")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p):
        p.add_argument("--case", default="", help="path to /input/case.json")
        p.add_argument("--input-dir", default="", help="directory containing the materials")
        p.add_argument("--task", default="", help="path to /input/task.md")
        p.add_argument("--index", default="", help="path to an existing paragraph index")

    p = sub.add_parser("index", help="build the paragraph index")
    add_common(p)
    p.add_argument("--out", default=_default_work("paragraph-index.json"))
    p.set_defaults(func=cmd_index)

    p = sub.add_parser("scan", help="extract candidates")
    add_common(p)
    p.add_argument("--out", default=_default_work("candidates.json"))
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("read", help="read sections/paragraphs with anchors")
    add_common(p)
    p.add_argument("--section", default="")
    p.add_argument("--pids", default="")
    p.add_argument("--kind", default="")
    p.add_argument("--grep", default="")
    p.add_argument("--max-chars", type=int, default=6000)
    p.add_argument("--outline", action="store_true")
    p.set_defaults(func=cmd_read)

    p = sub.add_parser("template", help="write a notes draft")
    add_common(p)
    p.add_argument("--out", default=_default_work("notes-draft.json"))
    p.set_defaults(func=cmd_template)

    p = sub.add_parser("prepare", help="index + scan + template in one step")
    add_common(p)
    p.set_defaults(func=cmd_prepare)

    p = sub.add_parser("check", help="validate a notes draft")
    add_common(p)
    p.add_argument("--draft", required=True)
    p.add_argument("--report", default=_default_work("validation-report.json"))
    p.add_argument("--no-fail", action="store_true")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("pack", help="assemble result.json")
    add_common(p)
    p.add_argument("--draft", required=True)
    p.add_argument("--out", default=_default_output())
    p.add_argument("--status", default="auto",
                   choices=["auto", "success", "partial", "cannot_determine", "refused"])
    p.add_argument("--summary", default="")
    p.add_argument("--force", action="store_true")
    p.add_argument("--no-preview", action="store_true")
    p.set_defaults(func=cmd_pack)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    raise SystemExit(main())
