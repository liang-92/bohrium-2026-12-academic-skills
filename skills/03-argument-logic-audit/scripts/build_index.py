#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_index.py - entry point: turn /input/case.json into a block-level index.

Usage:
  python3 scripts/build_index.py --case /input/case.json --work /app/work
  python3 scripts/build_index.py --text /app/work/doc.txt --work /app/work   # after pdf-text-tool
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_core  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--text", default=None, help="already-extracted plain text (skips PDF parsing)")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    os.makedirs(args.work, exist_ok=True)

    if args.text:
        if not os.path.exists(args.text):
            print(json.dumps({"error": "text file not found: " + args.text}, ensure_ascii=False))
            return 2
        text = audit_core.read_text(args.text)
        case = {}
        case_path = args.case
        if os.path.exists(case_path):
            case = json.loads(audit_core.read_text(case_path))
        blocks = audit_core.segment([{"source": args.text, "text": text}])
        items = audit_core.index_blocks(blocks)
        index = {"case": case, "case_id": case.get("case_id") or "unknown-case",
                 "output_contract": case.get("output_contract"), "sources": [args.text],
                 "blocks": blocks, "items": items, "sections": [], "stats": {}}
        for b in blocks:
            if not index["sections"] or index["sections"][-1]["name"] != b["section"]:
                index["sections"].append({"name": b["section"], "start": b["pid"], "end": b["pid"]})
            else:
                index["sections"][-1]["end"] = b["pid"]
        index["stats"] = {k: sum(1 for it in items if it.get(k)) for k in audit_core.STAT_PATTERNS}
    else:
        if not os.path.exists(args.case):
            print(json.dumps({"error": "case.json not found: " + args.case}, ensure_ascii=False))
            return 2
        if not args.case.lower().endswith(".json"):
            # 单文档直投（pdf/txt/md/docx）：包成最小 case.json 再走同一条管线，不让 JSONDecodeError 直接崩
            doc = os.path.abspath(args.case)
            tmp_case = os.path.join(args.work, "case.from-document.json")
            case = {"case_id": os.path.splitext(os.path.basename(doc))[0],
                    "materials": [doc],
                    "generated_by": "build_index.py single-document fallback"}
            with open(tmp_case, "w", encoding="utf-8") as fh:
                json.dump(case, fh, ensure_ascii=False)
            index = audit_core.build_index(tmp_case, args.work)
            index["case"] = {k: v for k, v in case.items() if k != "materials"}
        else:
            index = audit_core.build_index(args.case, args.work)

    out = args.out or os.path.join(args.work, "index.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, indent=1)
    print(json.dumps({"blocks": len(index["blocks"]), "sections": len(index["sections"]),
                      "stats": index["stats"], "sources": index["sources"], "out": out}, ensure_ascii=False))
    return 0 if index["blocks"] else 3


if __name__ == "__main__":
    sys.exit(main())
