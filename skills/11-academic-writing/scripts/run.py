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
import re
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


def _case_path(input_dir):
    path = os.path.join(input_dir, "case.json")
    if os.path.isfile(path):
        return path
    hits = sorted([os.path.join(input_dir, f) for f in os.listdir(input_dir)
                   if f.startswith("case") and f.endswith(".json")])
    return hits[0] if hits else ""


REF_WORDS = ("参考文献", "引用格式", "文献格式", "文献表", "统一格式", "著录",
             "reference list", "reference style", "reference format",
             "citation style", "reformat", "bibliography",
             "apa", "mla", "vancouver", "gb/t 7714", "gb7714")

REF_ONLY = re.compile(
    r"(?:只|仅|单独|只需|仅需)[^。；\n]{0,12}(?:参考文献|文献|引用|著录)|"
    r"(?:统一|整理|转换|改写|重排|格式化)[^。；\n]{0,10}(?:参考文献|文献表|引用|著录)|"
    r"(?:参考文献|文献表|引用|著录)[^。；\n]{0,10}(?:格式|样式|规范|统一|整理|转换)|"
    r"(?:apa|mla|vancouver|gb/?t?\s*7714)[^。；\n]{0,10}(?:格式|style)|"
    r"only\s+(?:the\s+)?(?:references?|reference\s+list|bibliography)|"
    r"just\s+(?:the\s+)?(?:references?|reference\s+list)|"
    r"(?:reformat|format|restyle)\s+(?:the\s+)?(?:references?|reference\s+list|"
    r"bibliography)|"
    r"(?:references?|citation)\s+(?:only|style)", re.I)

SEC_WORDS = (("材料与方法", "methods"), ("引言", "introduction"),
             ("前言", "introduction"), ("背景", "introduction"),
             ("摘要", "abstract"), ("方法", "methods"), ("结果", "results"),
             ("讨论", "discussion"), ("结论", "conclusion"))

TARGET_ZH = re.compile(
    r"(?:(?<!不)只|(?<!不)仅|单独|只需|仅需|只需完成|只完成|只写|仅写)"
    r"[^。；\n]{0,10}?(材料与方法|引言|前言|背景|摘要|方法|结果|讨论|结论)")
TARGET_EN = re.compile(
    r"only\s+(?:write|draft|produce|complete)?\s*(?:the\s+)?"
    r"(abstract|introduction|methods|results|discussion|conclusion)", re.I)


def _target_sections(input_dir):
    """只写某一节的任务返回目标章节；普通整篇任务返回空列表。"""
    task = ""
    for name in ("task.md", "TASK.md", "instruction.md"):
        cand = os.path.join(input_dir, name)
        if os.path.isfile(cand):
            with open(cand, encoding="utf-8", errors="replace") as f:
                task = f.read()
            break
    if not task:
        return []
    found = []
    for m in TARGET_ZH.finditer(task):
        target = dict(SEC_WORDS).get(m.group(1))
        if target and target not in found:
            found.append(target)
    for m in TARGET_EN.finditer(task):
        target = m.group(1).lower()
        if target not in found:
            found.append(target)
    return found


def _refs_only_task(input_dir, work, ms_path):
    """True when the task asks only to reformat references and gives no body.

    Needs two of three signals: no body sections, a task that names a citation
    style, and at least one reference record. A normal paper task also mentions
    '参考文献', but it always has body sections, so it never enters this path.
    """
    try:
        import refstyle
    except Exception:
        return False
    ms = {}
    if os.path.isfile(ms_path):
        try:
            with open(ms_path, encoding="utf-8") as f:
                ms = json.load(f)
        except Exception:
            ms = {}
    if isinstance(ms, dict) and ms.get("sections"):
        return False
    refs = refstyle.collect_refs(input_dir, work)
    if not refs:
        return False
    task = ""
    for name in ("task.md", "TASK.md", "instruction.md"):
        cand = os.path.join(input_dir, name)
        if os.path.isfile(cand):
            with open(cand, encoding="utf-8", errors="replace") as f:
                task = f.read()
            break
    low = task.lower()
    if not any(w in low for w in REF_WORDS):
        return False
    # 普通论文任务也会写“参考文献”，只有明确“只做/统一/转换格式”才走纯文献分支。
    # 但“写一篇论文并把参考文献统一为 APA”仍是整篇任务：出现“写/撰写/完成 + 论文/正文”
    # 且没有“只/仅 + 文献”时，必须留在写作分支，不能拿文献表冒充成稿。
    if (re.search(r"(?:写|撰写|起草|生成|完成|组织)[^。；\n]{0,16}"
                  r"(?:论文|文章|初稿|稿件|报告|paper|manuscript|article)", task)
            or re.search(r"(?:撰写|起草|生成|完成|组织)[^。；\n]{0,10}正文", task)) \
            and not re.search(r"(?<!不)(?:只|仅)[^。；\n]{0,10}"
                              r"(?:参考文献|引用|文献)", task):
        return False
    return bool(REF_ONLY.search(task))


def call(script, *args):
    cmd = [sys.executable, os.path.join(HERE, script)] + list(args)
    # log logical names only: an absolute interpreter/script path in stdout makes
    # the run look machine-bound in logs and reviews
    shown = " ".join(str(a) for a in args)
    print("RUN %s %s" % (script, shown))
    return subprocess.call(cmd)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--example", action="store_true",
                    help="mark provenance as example (drop local paths)")
    ap.add_argument("--draft-from-outline", action="store_true",
                    help="write a clearly-marked manuscript.md skeleton before stopping")
    args = ap.parse_args(argv)
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    had_manuscript = any(
        os.path.isfile(os.path.join(args.work, name)) and
        os.path.getsize(os.path.join(args.work, name)) > 0
        for name in ("manuscript.md", "manuscript.json"))

    rc = call("material_index.py", "--input", args.input,
              "--work", args.work, "--out", args.out)
    if rc != 0:
        print("STOP index failed rc=%d" % rc)
        return rc
    outline_args = ["--input", args.input, "--work", args.work]
    if args.draft_from_outline and not had_manuscript:
        outline_args.append("--draft-from-outline")
    rc = call("outline.py", *outline_args)
    if rc != 0:
        print("STOP outline failed rc=%d" % rc)
        return rc
    if args.draft_from_outline and not had_manuscript:
        print("SKELETON_READY 已写 work/manuscript.md 骨架；替换所有【待写】占位段后重跑本命令")
        return 0
    targets = _target_sections(args.input)
    with open(os.path.join(args.work, "task_meta.json"), "w", encoding="utf-8") as f:
        json.dump({"task_type": "section" if targets else "full",
                   "target_sections": targets}, f, ensure_ascii=False, indent=1)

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
            with open(md, encoding="utf-8", errors="replace") as fh:
                _md_text = fh.read()
            if "【待写】" in _md_text or "【待补】" in _md_text:
                print("SKELETON_UNFILLED %s 仍是 outline 骨架，先把所有【待写】/"
                      "【待补】占位替换成正文再重跑" % os.path.basename(md))
                return 0
            call("md2json.py", "--work", args.work, "--src", md, "--argument", "auto")

    if _refs_only_task(args.input, args.work, ms_path):
        # "统一参考文献格式"类任务：不要求正文，不能卡在 NEED_ARGUMENT / 缺章节上
        call("refstyle.py", "--input", args.input, "--work", args.work)
        case_path = _case_path(args.input)
        rc = call("assemble.py", "--case", case_path or "/nonexistent/case.json",
                  "--input", args.input, "--work", args.work, "--out", args.out,
                  "--refs-only")
        if rc != 0:
            print("STOP assemble failed rc=%d" % rc)
            return rc
        rc = call("selfcheck.py", "--result", os.path.join(args.out, "result.json"),
                  "--case", case_path or "/nonexistent/case.json",
                  "--materials", os.path.join(args.work, "materials.json"))
        if rc != 0:
            print("SELFCHECK_ISSUES result.json 已写出，按 FAIL 行逐项修后重跑")
        return 0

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

    # 单节任务（如只写讨论）正文里的 [n] 往往指向材料文献表，而这一节本身
    # 不会带 References 段。先把材料文献补进 manuscript.json，避免把正常引用
    # 误判成 citation_without_reference。
    if targets:
        try:
            with open(ms_path, encoding="utf-8") as f:
                _ms = json.load(f)
        except Exception:
            _ms = {}
        _need_refs = False
        if isinstance(_ms, dict) and not (_ms.get("references") or []):
            _text = " ".join(str(_ms.get(k) or "") for k in ("abstract",))
            for _sec in _ms.get("sections") or []:
                if isinstance(_sec, dict):
                    # md2json and common.split_manuscript emit paragraphs[],
                    # not a flat text field; read both so a one-section task
                    # with [n] citations still gets its reference list.
                    _body = str(_sec.get("text") or "")
                    for _p in _sec.get("paragraphs") or []:
                        _body += " " + str(_p)
                    _text += " " + _body
                else:
                    _text += " " + str(_sec)
            # 摘要通常不挂引用；没有 [n] 时不要把材料文献表硬塞进来，
            # 否则 reference_uncited 会把一份合格摘要判成缺陷。
            # 支持 [1]、[1,2]、[1-3]、[1–3,5]；单节讨论常用区间引用。
            _need_refs = bool(re.search(
                r"\[\s*\d{1,3}(?:\s*[-–,，]\s*\d{1,3})*\s*\]", _text))
            if not _need_refs:
                print("SECTION_REFS 本节没有 [n] 引用，跳过材料文献注入")
        if isinstance(_ms, dict) and not (_ms.get("references") or []) and _need_refs:
            rj = os.path.join(args.work, "references.json")
            if not os.path.isfile(rj):
                call("refstyle.py", "--input", args.input, "--work", args.work)
            try:
                with open(rj, encoding="utf-8") as f:
                    _entries = json.load(f).get("entries") or []
            except Exception:
                _entries = []
            _refs = []
            for e in _entries:
                fields = dict(e.get("fields") or {})
                if fields:
                    fields["id"] = str(e.get("id") or len(_refs) + 1)
                    _refs.append(fields)
            if _refs:
                _ms["references"] = _refs
                with open(ms_path, "w", encoding="utf-8") as f:
                    json.dump(_ms, f, ensure_ascii=False, indent=1)
                print("SECTION_REFS 单节任务已从材料补入 %d 条参考文献" % len(_refs))

    dc = ["--work", args.work, "--out", os.path.join(args.work, "fact_check.json")]
    if targets:
        dc += ["--target"] + targets
    rc = call("draft_check.py", *dc)
    call("style_lint.py", "--work", args.work,
         "--out", os.path.join(args.work, "style.json"))
    call("refstyle.py", "--input", args.input, "--work", args.work)
    case_path = os.path.join(args.input, "case.json")
    if not os.path.isfile(case_path):
        hits = sorted([os.path.join(args.input, f) for f in os.listdir(args.input)
                       if f.startswith("case") and f.endswith(".json")])
        case_path = hits[0] if hits else ""
    asm = ["--case", case_path or "/nonexistent/case.json",
           "--input", args.input, "--work", args.work, "--out", args.out]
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
