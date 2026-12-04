#!/usr/bin/env python3
"""One-command pipeline: prepare -> segment -> terms -> plan -> assemble.

Examples
--------
python scripts/run_all.py \
  --input examples/example-case/source.txt \
  --case examples/example-case/case.json \
  --fill examples/example-case/fill.json \
  --out examples/example_result.json \
  --work work

If --glossary is omitted the script extracts a candidate glossary first; pass a
locked glossary to keep terminology stable across reruns.

When the model writes translations in several files, pass --fill-dir instead of
--fill: every *.json batch is merged in sorted order, duplicate seg_ids must
agree, and conflicting targets/case_ids are rejected before assembly.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _translation_map(payload):
    items = payload.get("translations", {}) if isinstance(payload, dict) else {}
    if isinstance(items, dict):
        return {str(k): v for k, v in items.items() if isinstance(v, dict)}
    if isinstance(items, list):
        return {str(v.get("seg_id")): v for v in items
                if isinstance(v, dict) and v.get("seg_id")}
    raise SystemExit("fill translations must be an object or a list")


def merge_fills(paths):
    """Merge per-batch fill files without inventing or overwriting entries."""
    merged = {
        "translations": {},
        "glossary_targets": {},
        "untranslated": [],
        "status": "success",
        "status_reason": "",
        "batch_files": [],
    }
    case_ids = set()
    reasons = []
    seen_untranslated = {}
    status_rank = {"success": 0, "partial": 1, "cannot_determine": 2, "refused": 3}
    for path in paths:
        payload = load_json(path)
        if not isinstance(payload, dict):
            raise SystemExit("fill batch must be a JSON object: %s" % path)
        merged["batch_files"].append(path)
        if payload.get("case_id"):
            case_ids.add(str(payload["case_id"]))
        batch_status = str(payload.get("status") or "success").strip()
        if batch_status not in status_rank:
            batch_status = "partial"
        if status_rank[batch_status] > status_rank[merged["status"]]:
            merged["status"] = batch_status
        if batch_status != "success" and not str(payload.get("status_reason") or "").strip():
            reasons.append("%s reported %s" % (os.path.basename(path), batch_status))
        reason = str(payload.get("status_reason") or "").strip()
        if reason and reason not in reasons:
            reasons.append(reason)
        for seg_id, item in _translation_map(payload).items():
            old = merged["translations"].get(seg_id)
            if old is not None:
                old_text = str(old.get("target_text") or "").strip()
                new_text = str(item.get("target_text") or "").strip()
                if old_text != new_text:
                    raise SystemExit("conflicting translations for %s in %s" % (seg_id, path))
                continue
            merged["translations"][seg_id] = item
        targets = payload.get("glossary_targets") or {}
        if isinstance(targets, dict):
            for source, target in targets.items():
                if not isinstance(source, str) or not isinstance(target, str):
                    continue
                old = merged["glossary_targets"].get(source)
                if old is not None and old != target:
                    raise SystemExit("conflicting glossary target for %r: %r vs %r" % (source, old, target))
                merged["glossary_targets"][source] = target
        for item in payload.get("untranslated") or []:
            if not isinstance(item, dict) or not item.get("seg_id"):
                continue
            seg_id = str(item["seg_id"])
            reason_text = str(item.get("reason") or "")
            if seg_id in seen_untranslated and seen_untranslated[seg_id] != reason_text:
                reason_text = (seen_untranslated[seg_id] + "; " + reason_text).strip("; ")
            seen_untranslated[seg_id] = reason_text
    if len(case_ids) > 1:
        raise SystemExit("fill batches disagree on case_id: %s" % sorted(case_ids))
    if case_ids:
        merged["case_id"] = sorted(case_ids)[0]
    overlap = sorted({seg for seg, item in merged["translations"].items()
                      if str(item.get("target_text") or "").strip()} & set(seen_untranslated))
    if overlap:
        raise SystemExit("fill batches both translate and skip: %s" % overlap)
    merged["untranslated"] = [{"seg_id": k, "reason": v or "not translated"}
                              for k, v in sorted(seen_untranslated.items())]
    merged["status_reason"] = "; ".join(reasons)
    if not merged["translations"]:
        raise SystemExit("no translations found in --fill-dir")
    return merged


def prepare_fill(args):
    if args.fill:
        return args.fill, []
    pattern = os.path.join(args.fill_dir, "*.json")
    paths = sorted(glob.glob(pattern))
    paths = [p for p in paths if not os.path.basename(p).startswith("fill.merged")]
    if not paths:
        raise SystemExit("no *.json fill batches under %s" % args.fill_dir)
    merged = merge_fills(paths)
    path = os.path.join(args.work, "fill.merged.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(merged, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print("fill-dir: merged %d batch file(s) -> %s" % (len(paths), path))
    return path, paths


def run(script, args):
    cmd = [sys.executable, os.path.join(HERE, script)] + args
    print("+ " + " ".join(cmd))
    code = subprocess.call(cmd)
    if code != 0:
        print("FAIL %s exit=%d" % (script, code))
        raise SystemExit(code)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", required=True)
    parser.add_argument("--case", required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--fill", default="")
    group.add_argument("--fill-dir", default="")
    parser.add_argument("--out", required=True)
    parser.add_argument("--work", default="work")
    parser.add_argument("--glossary", default="")
    parser.add_argument("--existing", default="")
    args = parser.parse_args()

    os.makedirs(args.work, exist_ok=True)
    fill, batch_files = prepare_fill(args)
    source = os.path.join(args.work, "source.txt")
    segments = os.path.join(args.work, "segments.json")
    batches = os.path.join(args.work, "batches.json")

    run("prepare.py", ["--input", args.input, "--out", source])
    run("segment.py", ["--text", source, "--out", segments])
    if args.glossary:
        glossary = args.glossary
    else:
        glossary = os.path.join(args.work, "glossary.json")
        terms = ["--segments", segments, "--out", glossary]
        if args.existing:
            terms += ["--existing", args.existing]
        run("extract_terms.py", terms)
    run("plan_batches.py", ["--segments", segments, "--glossary", glossary,
                            "--out", batches])
    run("consistency.py", ["assemble", "--segments", segments, "--glossary", glossary,
                           "--fill", fill, "--case", args.case, "--out", args.out])

    print("run_all: done -> %s" % args.out)
    if batch_files:
        print("run_all: merged batches: %s" % ", ".join(os.path.basename(p) for p in batch_files))
    return 0


if __name__ == "__main__":
    sys.exit(main())
