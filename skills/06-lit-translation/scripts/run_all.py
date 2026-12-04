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
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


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
    parser.add_argument("--fill", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--work", default="work")
    parser.add_argument("--glossary", default="")
    parser.add_argument("--existing", default="")
    args = parser.parse_args()

    os.makedirs(args.work, exist_ok=True)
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
                           "--fill", args.fill, "--case", args.case, "--out", args.out])

    print("run_all: done -> %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
