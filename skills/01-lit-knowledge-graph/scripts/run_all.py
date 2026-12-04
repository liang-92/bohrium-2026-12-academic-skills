#!/usr/bin/env python3
"""One-command pipeline: index -> align -> pack -> export -> coverage audit.

Examples
--------
python scripts/run_all.py \
  --case examples/example-case/case.json \
  --input-dir examples/example-case \
  --draft examples/example-case/graph-draft.json \
  --queries examples/query-records.json \
  --out examples/example_result.json \
  --export-prefix examples/graph

The script only orchestrates the existing steps; each step still prints its
own output so a failure is traceable to the exact command.  The final audit
reports counts only and never fails because a material lacks an entity type.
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
    parser.add_argument("--case", required=True)
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--draft", required=True)
    parser.add_argument("--queries", default="")
    parser.add_argument("--out", required=True)
    parser.add_argument("--work", default="")
    parser.add_argument("--export-prefix", default="")
    parser.add_argument("--base", default="")
    args = parser.parse_args()

    work = args.work or os.path.join(os.path.dirname(os.path.abspath(args.out)), "work")
    os.makedirs(work, exist_ok=True)
    index = os.path.join(work, "paragraph-index.json")
    candidates = os.path.join(work, "merge-candidates.json")

    run("build_graph.py", ["index", "--case", args.case,
                           "--input-dir", args.input_dir, "--out", index])
    run("build_graph.py", ["align", "--index", index, "--graph", args.draft,
                           "--out", candidates])
    pack = ["pack", "--index", index, "--draft", args.draft, "--case", args.case,
            "--out", args.out]
    if args.queries:
        pack += ["--queries", args.queries]
    if args.base:
        pack += ["--base", args.base]
    run("build_graph.py", pack)

    if args.export_prefix:
        run("build_graph.py", ["export", "--result", args.out,
                               "--out", args.export_prefix, "--format", "both"])

    run("coverage_audit.py", ["--result", args.out, "--index", index])

    print("run_all: done -> %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
