# -*- coding: utf-8 -*-
"""Verify the long example against its expected revision, edit by edit.

This is a regression assertion, not a generator: it re-applies edits.json to
materials/draft.md and requires the result to equal example_result.json's
result.text exactly.  It also checks that every before/after fragment is
present, so a silently skipped edit cannot pass.

Usage:
  python3 scripts/verify_example.py
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common  # noqa: E402
import rewrite_guard  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--examples", default=os.path.join(
        os.path.dirname(HERE), "examples_long"))
    args = ap.parse_args(argv)
    ex = args.examples
    draft = common.read_text(os.path.join(ex, "materials", "draft.md"))[0]
    edits_obj = common.read_json(os.path.join(ex, "edits.json"), {}) or {}
    result = common.read_json(os.path.join(ex, "example_result.json"), {}) or {}
    expected = (result.get("result") or {}).get("text") or ""
    edits = edits_obj.get("edits") or []
    problems = []
    if not draft.strip():
        problems.append("draft.md 为空")
    if not edits:
        problems.append("edits.json 没有 edits")
    if not expected.strip():
        problems.append("example_result.json 没有 result.text")
    revised, applied, apply_problems = rewrite_guard._apply_edits(
        common.canon(draft), edits)
    if apply_problems:
        problems.append("edits 未全部落地: %s" % apply_problems[:3])
    if len(applied) != len(edits):
        problems.append("应用 %d/%d 条" % (len(applied), len(edits)))
    for ed in edits:
        eid = ed.get("id")
        before = (ed.get("before") or "").strip()
        after = (ed.get("after") or "").strip()
        if before and not common.find_fragment(common.canon(draft), before):
            problems.append("%s before 不在原稿" % eid)
        if after and not common.find_fragment(revised, after):
            problems.append("%s after 不在改稿" % eid)
    if expected and common.canon(revised) != common.canon(expected):
        problems.append("重放结果与 example_result.result.text 不一致")
    if problems:
        for p in problems[:8]:
            print("FAIL %s" % p)
        print("EXAMPLE_DIFF fail=%d" % len(problems))
        return 1
    print("EXAMPLE_DIFF pass edits=%d kept=%d draft_chars=%d revised_chars=%d"
          % (len(edits), len(edits_obj.get("kept") or []),
             len(common.canon(draft)), len(common.canon(revised))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
