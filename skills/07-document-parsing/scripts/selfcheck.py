#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selfcheck.py — 提交包自检：契约、示例、脚本语法、目录清单一次过。

用法：
  python scripts/selfcheck.py --result examples/example_result.json
  python scripts/selfcheck.py --result examples/example_result.json --root .

退出码 0 表示自检通过。
"""

import argparse
import compileall
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check  # noqa: E402

REQUIRED_TOP = ["SKILL.md", "README.md", "references", "scripts", "examples",
                "GITHUB_URL.txt", "NOTES.md"]
REQUIRED_SKILL_SECTIONS = ["何时用", "输入", "输出", "流程", "命令", "边界"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default=os.path.join(HERE, "..", "examples", "example_result.json"))
    ap.add_argument("--root", default=os.path.abspath(os.path.join(HERE, "..")))
    ap.add_argument("--production", action="store_true",
                    help="result 是正式产出，不要求 EXAMPLE=true")
    args = ap.parse_args()
    errors = []
    for name in REQUIRED_TOP:
        p = os.path.join(args.root, name)
        if not os.path.exists(p):
            errors.append(f"缺少 {name}")

    skill = os.path.join(args.root, "SKILL.md")
    if os.path.exists(skill):
        with open(skill, "r", encoding="utf-8") as f:
            text = f.read()
        for sec in REQUIRED_SKILL_SECTIONS:
            if sec not in text:
                errors.append(f"SKILL.md 缺少「{sec}」小节")

    url = os.path.join(args.root, "GITHUB_URL.txt")
    if os.path.exists(url):
        with open(url, "r", encoding="utf-8") as f:
            first = (f.readline() or "").strip()
        if not first:
            errors.append("GITHUB_URL.txt 首行为空（未发布时写 REPO_URL_PENDING）")

    if not compileall.compile_dir(os.path.join(HERE), quiet=1):
        errors.append("scripts/ 存在语法错误（compileall 失败）")

    if not os.path.exists(args.result):
        errors.append(f"示例结果不存在：{args.result}")
    else:
        with open(args.result, "r", encoding="utf-8") as f:
            result = json.load(f)
        errs, warns = check.check_result(result)
        errors.extend("示例：" + e for e in errs)
        for w in warns:
            print("WARN " + w)
        looks_like_example = ("example" in os.path.basename(args.result).lower()
                              or "/examples/" in args.result.replace("\\", "/") + "/")
        if looks_like_example and not args.production and not result.get("EXAMPLE"):
            errors.append("示例结果未标 EXAMPLE=true（不得冒充正式案例结果）")

    if errors:
        for e in errors:
            print("FAIL " + e)
        print(f"FAILED {len(errors)} error(s)")
        return 1
    print("PASS selfcheck：目录、SKILL.md 六问、脚本语法、示例契约均通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
