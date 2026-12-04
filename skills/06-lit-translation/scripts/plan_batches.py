#!/usr/bin/env python3
"""Plan translation batches that fit a request budget.

Long papers exceed one model response, so the workflow must cut them into
batches without splitting a segment, carry context across the cut, and hand each
batch the terms that are already locked.  This script only plans; the translating
agent fills `fill.json` batch by batch.

Output: batches.json
  {
    "case_id": ..., "batch_size": 6, "char_budget": 3000,
    "batches": [{"batch_id": "B01", "seg_ids": [...], "chars": 1234,
                 "prev_context": "...", "locked_terms": [...],
                 "pending_terms": [...], "instruction": "..."}],
    "untranslatable": [{"seg_id": ..., "reason": ...}]
  }
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

def term_hits(text, term):
    return bool(term) and term.lower() in text.lower()


def build_batches(segments, glossary, batch_size, char_budget, context_chars):
    payload = segments.get("segments", []) if isinstance(segments, dict) else segments
    if not isinstance(payload, list):
        payload = []
    entries = glossary if isinstance(glossary, list) else glossary.get("entries", [])
    if not isinstance(entries, list):
        entries = []
    locked = [e for e in entries if isinstance(e, dict) and e.get("target_term")]
    pending = [e for e in entries if isinstance(e, dict) and not e.get("target_term")]

    batches, untranslatable = [], []
    current = {"seg_ids": [], "chars": 0, "texts": []}
    previous_text = ""

    def flush():
        if not current["seg_ids"]:
            return
        joined = "\n".join(current["texts"])
        batches.append({
            "batch_id": "B%02d" % (len(batches) + 1),
            "seg_ids": list(current["seg_ids"]),
            "chars": current["chars"],
            "prev_context": previous_text[-context_chars:] if previous_text else "",
            "locked_terms": [{"source_term": e.get("source_term"),
                              "target_term": e.get("target_term")}
                             for e in locked if term_hits(joined, e.get("source_term"))],
            "pending_terms": [{"source_term": e.get("source_term")}
                              for e in pending if term_hits(joined, e.get("source_term"))],
            "instruction": ("Translate only these seg_ids, keep every number/unit/formula/"
                            "citation marker, and use the locked terms verbatim. "
                            "Write one entry per seg_id into fill.json."),
        })

    for seg in payload:
        seg_id = seg.get("seg_id")
        text = seg.get("text", "") or ""
        flags = seg.get("flags") or []
        if "no_text_layer" in flags or not text.strip():
            untranslatable.append({"seg_id": seg_id,
                                   "reason": ",".join(flags) or "empty text"})
            continue
        size = len(text)
        if current["seg_ids"] and (len(current["seg_ids"]) >= batch_size
                                   or current["chars"] + size > char_budget):
            flush()
            previous_text = current["texts"][-1] if current["texts"] else previous_text
            current = {"seg_ids": [], "chars": 0, "texts": []}
        current["seg_ids"].append(seg_id)
        current["chars"] += size
        current["texts"].append(text)
    flush()

    return {
        "case_id": segments.get("case_id") if isinstance(segments, dict) else None,
        "batch_size": batch_size,
        "char_budget": char_budget,
        "segments_total": len(payload),
        "segments_planned": sum(len(b["seg_ids"]) for b in batches),
        "batches": batches,
        "untranslatable": untranslatable,
        "note": ("One batch per model request. Never re-translate a seg_id across batches; "
                 "reuse prev_context to keep cross-page sentences coherent."),
    }


def main():
    common.setup_stdout()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--segments", required=True)
    parser.add_argument("--glossary", required=True)
    parser.add_argument("--batch-size", type=int, default=6)
    parser.add_argument("--char-budget", type=int, default=3000)
    parser.add_argument("--context-chars", type=int, default=200)
    parser.add_argument("--out", default="/app/work/batches.json")
    args = parser.parse_args()

    segments = common.load_json(args.segments)
    glossary = common.load_json(args.glossary)
    plan = build_batches(segments, glossary, max(1, args.batch_size),
                         max(200, args.char_budget), max(0, args.context_chars))
    common.dump_json(plan, args.out)
    print("plan: %d segment(s) -> %d batch(es), %d untranslatable -> %s" % (
        plan["segments_planned"], len(plan["batches"]),
        len(plan["untranslatable"]), args.out))
    for batch in plan["batches"]:
        print("  %s: %d seg(s), %d chars, %d locked term(s)" % (
            batch["batch_id"], len(batch["seg_ids"]), batch["chars"],
            len(batch["locked_terms"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
