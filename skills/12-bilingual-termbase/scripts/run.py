"""Command-line entry point for one terminology case."""
from __future__ import annotations

import argparse
import os
import shutil
import sys

from common import dump_json, load_json, now_iso, write_csv
from locate import locate_case
from pipeline import TERM_FIELDS, run_case


def default_out():
    candidates = [os.environ.get("OUTPUT_DIR"), os.environ.get("OUT_DIR")]
    if os.name != "nt":
        candidates.append("/app/output")
    candidates += [os.path.join(os.getcwd(), "output"), os.path.join(os.getcwd(), "out")]
    for candidate in [item for item in candidates if item]:
        try:
            os.makedirs(candidate, exist_ok=True)
            probe = os.path.join(candidate, ".write_probe")
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write("ok")
            os.remove(probe)
            return candidate
        except OSError:
            continue
    return os.path.join(os.getcwd(), "output")


def write_no_input(out_dir, reason, example=False):
    os.makedirs(out_dir, exist_ok=True)
    result = {
        "status": "cannot_determine",
        "status_reason": reason,
        "case_id": "unknown",
        "case_type": "unknown",
        "domain": "",
        "scope": "",
        "summary": reason,
        "quantity_target": None,
        "topics": [],
        "library_note": "",
        "provenance_note": "",
        "terms": [],
        "candidates": [],
        "issues": [],
        "changes": [],
        "style_rules": "style_rules.md",
        "sources": [],
        "evidence": [],
        "uncertainty": [{"item": "输入", "why": reason, "next": "提供含 input.json 的案例目录，或设置 CASE_DIR/INPUT_DIR"}],
        "change_log": [{"at": now_iso(), "action": "locate_case", "detail": "failed"}],
        "run": {
            "input_dir": "",
            "output_dir": ".",
            "started_at": now_iso(),
            "seconds": 0,
            "blocks": 0,
            "lexicon_entries": 0,
            "tool": "bilingual-termbase",
            "network": "offline",
        },
    }
    if example:
        result["EXAMPLE"] = True
    dump_json(os.path.join(out_dir, "result.json"), result)
    for name in ("terms.json", "pending.json", "sources.json", "evidence.json", "changes.json"):
        dump_json(os.path.join(out_dir, name), [])
    write_csv(os.path.join(out_dir, "terms.csv"), [], TERM_FIELDS)
    dump_json(
        os.path.join(out_dir, "run-log.json"),
        {
            "case_id": "unknown",
            "started_at": now_iso(),
            "seconds": 0,
            "steps": [{"at": now_iso(), "action": "locate_case", "detail": "failed"}],
            "inputs": {"input_dir": "", "files": []},
            "outputs": ["result.json", "terms.json", "terms.csv", "pending.json", "sources.json", "evidence.json", "changes.json", "run-log.json", "summary.md", "style_rules.md"],
            "limits": {"network": "offline", "files_read": 0, "blocks": 0},
            "finished_at": now_iso(),
        },
    )
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8") as handle:
        handle.write(f"# 术语库运行摘要\n\n- 状态：`cannot_determine`\n- 原因：{reason}\n- 处理：未读取到案例输入，未生成术语条目\n")
    style = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "style_rules.md")
    if os.path.isfile(style):
        shutil.copyfile(style, os.path.join(out_dir, "style_rules.md"))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build or maintain a bilingual terminology table.")
    parser.add_argument("--input", help="case directory or input.json path")
    parser.add_argument("--out", help="output directory (default: /app/output or ./output)")
    parser.add_argument("--case", help="case hint such as C01/C02/C03 when several are mounted")
    parser.add_argument("--example", action="store_true", help="mark outputs with EXAMPLE=true")
    parser.add_argument("--lexicon", help="alternative lexicon.csv")
    args = parser.parse_args(argv)

    if args.input:
        explicit = args.input
        if os.path.isfile(explicit):
            input_dir = os.path.dirname(os.path.abspath(explicit))
            data = load_json(explicit, {}) or {}
        else:
            input_dir = os.path.abspath(explicit)
            data = None
    else:
        try:
            input_dir, _, data = locate_case(case_hint=args.case)
        except (FileNotFoundError, ValueError) as exc:
            out_dir = args.out or default_out()
            if isinstance(exc, FileNotFoundError):
                reason = "未找到含 input.json 的案例目录"
            else:
                reason = "案例选择不唯一或 --case 未匹配，请用 --input 显式指定"
            result = write_no_input(out_dir, reason, example=args.example)
            print(f"status={result['status']} case=unknown out={out_dir}")
            return 0

    out_dir = args.out or default_out()
    try:
        result = run_case(input_dir, out_dir, case_data=data, case_hint=args.case, example=args.example, lex_path=args.lexicon)
    except Exception as exc:  # keep a deterministic cannot_determine artifact instead of crashing
        result = write_no_input(out_dir, f"运行失败：{type(exc).__name__}", example=args.example)
        print(f"status={result['status']} case=unknown out={out_dir}")
        return 0
    print(
        f"status={result['status']} case={result['case_id']} terms={len(result['terms'])} "
        f"pending={len(result['candidates'])} evidence={len(result['evidence'])} out={out_dir}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
