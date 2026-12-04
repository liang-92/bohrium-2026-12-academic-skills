# -*- coding: utf-8 -*-
"""One-command entry for the defensive-language trimmer.

Usage:
  python3 run.py --input /input --work /app/work --out /app/output

Runs scan -> assemble -> selfcheck.  If work/edits.json is absent, assemble
falls back to the conservative span-only suggestions produced by suggest.py.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def call(name, *args):
    cmd = [sys.executable, os.path.join(HERE, name)] + list(args)
    print("RUN", name, flush=True)
    return subprocess.call(cmd)


def find_case(input_dir):
    direct = os.path.join(input_dir, "case.json")
    if os.path.isfile(direct):
        return direct
    try:
        hits = sorted(os.path.join(input_dir, f) for f in os.listdir(input_dir)
                      if f.startswith("case") and f.endswith(".json"))
    except OSError:
        hits = []
    return hits[0] if hits else os.path.join(input_dir, "case.json")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args(argv)
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)

    rc = call("defensive_scan.py", "--input", args.input, "--work", args.work,
              "--out", args.out)
    if rc != 0:
        print("STOP defensive_scan failed rc=%d" % rc)
        return rc
    rc = call("assemble.py", "--case", find_case(args.input),
              "--work", args.work, "--out", args.out)
    if rc != 0:
        print("STOP assemble failed rc=%d" % rc)
        return rc
    rc = call("selfcheck.py", "--result", os.path.join(args.out, "result.json"),
              "--case", find_case(args.input))
    if rc != 0:
        print("SELFCHECK_ISSUES result.json 已写出，按 FAIL 行逐项修后重跑")
    return 0


if __name__ == "__main__":
    sys.exit(main())
