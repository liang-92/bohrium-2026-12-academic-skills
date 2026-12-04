#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_all.py - one delivery entry for the argument/logic audit.

Runs build_index -> check_logic -> claims_seed -> compose in order and writes
result.json. Agents may drop their own findings at <work>/agent_findings.json;
when the file is absent the rule-only result is still produced.

Usage:
  python3 scripts/run_all.py --case /input/case.json --work /app/work --out /app/output/result.json
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def step(name, args):
    proc = subprocess.run([sys.executable] + args, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write("[%s] failed (rc=%d)\n%s\n%s\n" % (
            name, proc.returncode, proc.stdout[-2000:], proc.stderr[-2000:]))
        return False
    return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--agent", default="")
    args = ap.parse_args(argv)

    os.makedirs(args.work, exist_ok=True)
    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    index = os.path.join(args.work, "index.json")
    rules = os.path.join(args.work, "rule_findings.json")
    seed = os.path.join(args.work, "claims_seed.json")
    agent = args.agent or os.path.join(args.work, "agent_findings.json")

    steps = [
        ("build_index", [os.path.join(HERE, "build_index.py"), "--case", args.case, "--work", args.work]),
        ("check_logic", [os.path.join(HERE, "check_logic.py"), "--index", index, "--out", rules]),
        ("claims_seed", [os.path.join(HERE, "claims_seed.py"), "--index", index, "--out", seed]),
        ("compose", [os.path.join(HERE, "compose.py"), "--index", index, "--rule", rules,
                     "--seed", seed, "--agent", agent, "--out", args.out]),
    ]
    for name, cmd in steps:
        if not step(name, cmd):
            return 1

    result = json.load(open(args.out, encoding="utf-8"))
    main_result = result.get("main_result") or {}
    print(json.dumps({"status": result.get("status"),
                      "findings": len(main_result.get("findings") or []),
                      "severity_counts": main_result.get("severity_counts"),
                      "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
