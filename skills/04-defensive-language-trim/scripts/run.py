# -*- coding: utf-8 -*-
"""One-command entry for the defensive-language trimmer.

Usage:
  python3 run.py --input /input --work /app/work --out /app/output
  python3 run.py --input caseA caseB --work /app/work --out /app/output

Runs scan -> assemble -> selfcheck.  If work/edits.json is absent, assemble
falls back to the conservative span-only suggestions produced by suggest.py.
With more than one --input, each case gets work/<name>/ and out/<name>/ so a
batch does not overwrite its own result.json.
"""
import argparse
import os
import shutil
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


def run_one(input_dir, work, out, label=""):
    prefix = ("[%s] " % label) if label else ""
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    # A packaged example may ship its hand-authored edits.json next to
    # case.json; seed the work dir so run.py reproduces the documented example
    # instead of silently falling back to the 6-edit auto suggestion.
    src_edits = os.path.join(input_dir, "edits.json")
    dst_edits = os.path.join(work, "edits.json")
    if os.path.isfile(src_edits) and not os.path.isfile(dst_edits):
        shutil.copyfile(src_edits, dst_edits)
    rc = call("defensive_scan.py", "--input", input_dir, "--work", work,
              "--out", out)
    if rc != 0:
        print("%sSTOP defensive_scan failed rc=%d" % (prefix, rc))
        return rc
    rc = call("assemble.py", "--case", find_case(input_dir),
              "--work", work, "--out", out)
    if rc != 0:
        print("%sSTOP assemble failed rc=%d" % (prefix, rc))
        return rc
    rc = call("selfcheck.py", "--result", os.path.join(out, "result.json"),
              "--case", find_case(input_dir))
    if rc != 0:
        print("%sSELFCHECK_ISSUES result.json 已写出，按 FAIL 行逐项修后重跑" % prefix)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", nargs="+", default=["/input"],
                    help="one input dir, or several dirs for a batch")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args(argv)
    inputs = args.input
    if len(inputs) == 1:
        return run_one(inputs[0], args.work, args.out)

    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    used, failed = set(), 0
    for idx, input_dir in enumerate(inputs, 1):
        base = os.path.basename(os.path.normpath(input_dir)) or ("case%d" % idx)
        name = base
        while name in used:
            name = "%s_%d" % (base, idx)
        used.add(name)
        rc = run_one(input_dir, os.path.join(args.work, name),
                     os.path.join(args.out, name), name)
        if rc != 0:
            failed += 1
    print("BATCH cases=%d failed=%d" % (len(inputs), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
