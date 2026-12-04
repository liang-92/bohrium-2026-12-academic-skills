#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对示例做结构断言：合并表头、单栏不被误判成双栏。"""

import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(args):
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "run.py")] + args,
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    tmp = tempfile.mkdtemp(prefix="pdfparse-selftest-")
    demo = os.path.join(tmp, "demo")
    single = os.path.join(tmp, "single")
    run(["--input", os.path.join(ROOT, "examples", "demo_case"), "--out", demo, "--quiet"])
    run(["--pdf", os.path.join(ROOT, "examples", "single_column.pdf"), "--out", single, "--quiet"])
    d = load(os.path.join(demo, "result.json"))
    s = load(os.path.join(single, "result.json"))
    checks = []
    checks.append(("demo status partial", d.get("status") == "partial"))
    checks.append(("demo blocks 25", len(d.get("blocks") or []) == 25))
    t = (d.get("tables") or [{}])[0]
    checks.append(("demo table 4x3", (t.get("n_rows"), t.get("n_cols")) == (4, 3)))
    cells = t.get("cells") or []
    first = next((c for c in cells if c.get("row") == 0 and c.get("col") == 0), {})
    checks.append(("merged header colspan=2", first.get("colspan") == 2 and first.get("text") == "Group"))
    checks.append(("data rows 3", t.get("data_rows") == 3))
    mt = (d.get("main_result", {}).get("tables") or [{}])[0]
    mfirst = next((c for c in (mt.get("cells") or [])
                   if c.get("row") == 0 and c.get("col") == 0), {})
    checks.append(("main_result has cell-level grid", mt.get("cell_count") == 11))
    checks.append(("main_result merged header colspan=2",
                   mfirst.get("colspan") == 2 and mfirst.get("text") == "Group"))
    checks.append(("main_result data_rows 3", mt.get("data_rows") == 3))
    checks.append(("2 header cells x 3 data rows",
                   len([c for c in (mt.get("cells") or []) if c.get("row") == 0]) == 2
                   and mt.get("data_rows") == 3))
    checks.append(("scanned page 2 no_text_layer true",
                   bool(((d.get("document") or {}).get("pages") or [{}, {}])[1].get("no_text_layer"))))
    caps = [b for b in (d.get("blocks") or [])
            if b.get("type") == "caption" and "Table 1" in (b.get("text") or "")]
    checks.append(("table 1 caption appears once", len(caps) == 1))
    table_blocks = [b for b in (d.get("blocks") or []) if b.get("type") == "table"]
    checks.append(("table block has no duplicated caption",
                   len(table_blocks) == 1 and table_blocks[0].get("text") == "[TABLE 1]"))
    checks.append(("markdown merged-cell note", "colspan=2" in (t.get("markdown") or "")))
    doc_md = open(os.path.join(demo, "doc.md"), encoding="utf-8").read()
    checks.append(("doc.md table caption once", doc_md.count("**Table 1.") == 1))
    checks.append(("single status success", s.get("status") == "success"))
    checks.append(("single blocks 10", len(s.get("blocks") or []) == 10))
    st = (s.get("tables") or [{}])[0]
    checks.append(("single table 3x2", (st.get("n_rows"), st.get("n_cols")) == (3, 2)))
    checks.append(("single y-order", (s.get("document", {}).get("pages") or [{}])[0].get("rule") == "y-order"))
    bad = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print(("PASS " if ok else "FAIL ") + name)
    if bad:
        print("FAILED", len(bad))
        return 1
    print("PASS selftest：表格合并表头与单栏对照均符合预期")
    return 0


if __name__ == "__main__":
    sys.exit(main())
