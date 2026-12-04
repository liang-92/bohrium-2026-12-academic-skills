# -*- coding: utf-8 -*-
"""One-command entry: index -> outline -> (if manuscript exists) check -> assemble -> selfcheck.

Usage:
  python3 run.py --input /input --work /app/work --out /app/output

First run (no manuscript) stops after writing work/writing-plan.md and an early
partial result.json; write work/manuscript.json + work/argument.json, then run
again to produce the final result.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _json_error(path):
    """Return a short message when a JSON file cannot be parsed."""
    try:
        with open(path, encoding="utf-8") as f:
            json.load(f)
    except ValueError as exc:
        return str(exc)[:120]
    except OSError as exc:
        return str(exc)[:120]
    return None


def _has_inline_argument(ms_path):
    """manuscript.json 自带 claim/evidence 时不必再要 argument.json。"""
    try:
        with open(ms_path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return False
    if not isinstance(data, dict):
        return False
    for key in ("argument_map", "claims", "evidence"):
        if data.get(key):
            return True
    return False


def call(script, *args):
    cmd = [sys.executable, os.path.join(HERE, script)] + list(args)
    print("RUN " + " ".join(cmd))
    return subprocess.call(cmd)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--example", action="store_true",
                    help="mark provenance as example (drop local paths)")
    args = ap.parse_args(argv)
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)

    rc = call("material_index.py", "--input", args.input,
              "--work", args.work, "--out", args.out)
    if rc != 0:
        print("STOP index failed rc=%d" % rc)
        return rc
    rc = call("outline.py", "--input", args.input, "--work", args.work)
    if rc != 0:
        print("STOP outline failed rc=%d" % rc)
        return rc

    ms_path = os.path.join(args.work, "manuscript.json")
    arg_path = os.path.join(args.work, "argument.json")
    md = ""
    for name in ("manuscript.md", "draft.md", "paper.md",
                 "manuscript.txt", "draft.txt"):
        cand = os.path.join(args.work, name)
        if os.path.isfile(cand):
            md = cand
            break
    if os.path.isfile(ms_path):
        err = _json_error(ms_path)
        if err:
            print("BAD_MANUSCRIPT work/manuscript.json 不是合法 JSON（%s）。"
                  "修好这个文件或删掉它改用 work/manuscript.md，再重跑本命令" % err)
            return 0
    if os.path.isfile(arg_path):
        err = _json_error(arg_path)
        if err:
            print("BAD_ARGUMENT work/argument.json 不是合法 JSON（%s）。"
                  "修好后重跑，或删掉它让脚本按 manuscript 自动生成" % err)
            return 0
    if not os.path.isfile(ms_path):
        # Markdown fast lane: writing prose beats hand-assembling nested JSON.
        if md:
            call("md2json.py", "--work", args.work, "--src", md, "--argument", "auto")
        if not os.path.isfile(ms_path):
            print("NEED_MANUSCRIPT 先读 work/writing-plan.md，把成稿写成 work/manuscript.md"
                  "（推荐，自动转 JSON）或 work/manuscript.json，再重跑本命令")
            return 0
    if not os.path.isfile(arg_path) and not _has_inline_argument(ms_path):
        # 手写 manuscript.json 时最容易漏的一步：没有 argument.json 就没有 claim/evidence，
        # 后面的事实核验必然整段报"数值无证据"。先把它补齐，不要直接产出注定自检失败的结果。
        if md:
            call("md2json.py", "--work", args.work, "--src", md, "--argument", "auto")
        if not os.path.isfile(arg_path) and not _has_inline_argument(ms_path):
            print("NEED_ARGUMENT work/manuscript.json 里没有 claim/evidence，也缺 work/argument.json。"
                  "补一份 argument.json（claims + evidence，可用 scripts/md2json.py --src "
                  "work/manuscript.md --argument auto 生成），或把成稿改写成 work/manuscript.md 后重跑")
            return 0

    rc = call("draft_check.py", "--work", args.work,
              "--out", os.path.join(args.work, "fact_check.json"))
    call("style_lint.py", "--work", args.work,
         "--out", os.path.join(args.work, "style.json"))
    call("refstyle.py", "--input", args.input, "--work", args.work)
    case_path = os.path.join(args.input, "case.json")
    if not os.path.isfile(case_path):
        hits = sorted([os.path.join(args.input, f) for f in os.listdir(args.input)
                       if f.startswith("case") and f.endswith(".json")])
        case_path = hits[0] if hits else ""
    asm = ["--case", case_path or "/nonexistent/case.json",
           "--work", args.work, "--out", args.out]
    if args.example:
        asm.append("--example")
    rc = call("assemble.py", *asm)
    if rc != 0:
        print("STOP assemble failed rc=%d" % rc)
        return rc
    # result.json is already the deliverable; a failing selfcheck is a warning,
    # not a pipeline crash — returning non-zero here invites pointless reruns.
    rc = call("selfcheck.py", "--result", os.path.join(args.out, "result.json"),
              "--case", case_path or "/nonexistent/case.json",
              "--materials", os.path.join(args.work, "materials.json"))
    if rc != 0:
        print("SELFCHECK_ISSUES result.json 已写出，按 FAIL 行逐项修后重跑；"
              "也可按 status=partial 交稿")
    return 0


if __name__ == "__main__":
    sys.exit(main())
