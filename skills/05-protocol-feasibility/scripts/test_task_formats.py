#!/usr/bin/env python3
"""test_task_formats.py — 任务书 DOCX / PDF 文本层回归。

不依赖外部样例文件：临时生成最小 DOCX；若环境有 PyMuPDF，再生成带文本层 PDF。
断言 parse_case.read_material 能取到任务书文字，取不到时明确失败，不静默当空。
"""

import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_case import read_material  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

DOCX_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body><w:p><w:r><w:t>实验任务书</w:t></w:r></w:p>
<w:p><w:r><w:t>温度上限 39 ℃，样本 n=6。</w:t></w:r></w:p></w:body></w:document>"""


def check_docx(tmp):
    p = Path(tmp) / "task.docx"
    with zipfile.ZipFile(str(p), "w") as z:
        z.writestr("word/document.xml", DOCX_XML)
    text = read_material(p)
    ok = "39" in text and "n=6" in text
    return {"format": "docx", "ok": ok, "chars": len(text), "text": text, "path": str(p)}


def check_pdf(tmp):
    try:
        import warnings
        warnings.filterwarnings("ignore", category=FutureWarning)
        import fitz  # PyMuPDF
    except Exception:
        return {"format": "pdf", "ok": None, "skipped": "PyMuPDF 不可用"}
    p = Path(tmp) / "task.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Temperature limit 39 C; sample n=6.")
    doc.save(str(p))
    doc.close()
    text = read_material(p)
    ok = "39" in text and "n=6" in text
    return {"format": "pdf", "ok": ok, "chars": len(text), "text": text, "path": str(p)}


def check_parse(row, tmp):
    if not row.get("path"):
        return {"format": row["format"], "ok": None, "skipped": "材料未生成"}
    work = Path(tmp) / ("parse_" + row["format"])
    cmd = [sys.executable, str(ROOT / "scripts" / "parse_case.py"),
           "--case", str(ROOT / "examples" / "example_case.json"),
           "--task", row["path"], "--work", str(work)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    try:
        idx = json.loads((work / "case_index.json").read_text(encoding="utf-8"))
    except Exception as exc:
        return {"format": row["format"], "ok": False, "error": f"case_index 读取失败：{exc}"}
    ok = proc.returncode == 0 and idx.get("task_chars", 0) > 0 and idx.get("plan_count", 0) >= 3
    return {"format": row["format"], "ok": ok, "task_chars": idx.get("task_chars"),
            "plan_count": idx.get("plan_count"), "exit": proc.returncode}


def main():
    with tempfile.TemporaryDirectory(prefix="taskfmt_") as tmp:
        rows = [check_docx(tmp), check_pdf(tmp)]
        parses = [check_parse(r, tmp) for r in rows]
    hard = [r for r in rows if r.get("ok") is False] + [r for r in parses if r.get("ok") is False]
    print(json.dumps({"rows": rows, "parse": parses, "passed": not hard}, ensure_ascii=False))
    return 0 if not hard else 1


if __name__ == "__main__":
    sys.exit(main())
