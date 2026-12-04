#!/usr/bin/env python3
"""ingest.py — 读入 workorder 与全部语料，产出带段落锚点的统一块。

支持：.txt/.md/.json/.csv/.html/.docx/.pdf
PDF 依次尝试 pypdf / PyPDF2 / pdfplumber / PyMuPDF(fitz) / pdftotext 命令；
全部不可用时保留空块并标 needs_ocr=true，不编造正文。

产出：
  <work>/corpus_index.json
  <work>/docs/<doc_id>/blocks.json
  <work>/case_brief.md

用法：
  python3 ingest.py --workorder /input/comparison-workorder.json --input-dir /input --work /app/work
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".html", ".htm", ".xml"}
HEAD_RX = re.compile(r"^(\d+[\.\s、]*)?(abstract|introduction|methods?|materials? and methods?|results?|discussion|conclusions?|limitations?|references|摘要|引言|方法|材料与方法|结果|讨论|结论|局限|参考文献)\s*$", re.I)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def decode(raw):
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def html_to_text(s):
    s = re.sub(r"<script.*?</script>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<style.*?</style>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</p>", "\n\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return s


def docx_to_text(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    xml = xml.replace("</w:p>", "\n\n")
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    return xml


def pdf_pages(path):
    errors = []
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        pages = [(p.extract_text() or "") for p in reader.pages]
        if any(p.strip() for p in pages):
            return pages, "pypdf", errors
    except Exception as e:
        errors.append(f"pypdf: {e}")
    try:
        import PyPDF2  # noqa: F401
        reader = PyPDF2.PdfReader(str(path))
        pages = [(p.extract_text() or "") for p in reader.pages]
        if any(p.strip() for p in pages):
            return pages, "PyPDF2", errors
    except Exception as e:
        errors.append(f"PyPDF2: {e}")
    try:
        import pdfplumber
        pages = []
        with pdfplumber.open(str(path)) as pdf:
            for p in pdf.pages:
                pages.append(p.extract_text() or "")
        if any(p.strip() for p in pages):
            return pages, "pdfplumber", errors
    except Exception as e:
        errors.append(f"pdfplumber: {e}")
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(str(path))
        pages = [page.get_text() for page in doc]
        if any(p.strip() for p in pages):
            return pages, "PyMuPDF", errors
    except Exception as e:
        errors.append(f"PyMuPDF: {e}")
    try:
        out = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, timeout=60)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.split("\f"), "pdftotext", errors
        errors.append(f"pdftotext rc={out.returncode}")
    except Exception as e:
        errors.append(f"pdftotext: {e}")
    return [], "none", errors


def read_doc(path):
    ext = path.suffix.lower()
    meta = {"format": ext.lstrip(".") or "txt", "needs_ocr": False, "extract_engine": "text", "errors": []}
    if ext == ".pdf":
        pages, engine, errors = pdf_pages(path)
        meta["extract_engine"] = engine
        meta["errors"] = errors
        meta["merge_lines"] = True
        if not pages or not any(p.strip() for p in pages):
            meta["needs_ocr"] = True
            pages = [""]
        return pages, meta
    if ext == ".docx":
        return [docx_to_text(path)], meta
    raw = path.read_bytes()
    text = decode(raw)
    if ext in (".html", ".htm", ".xml"):
        text = html_to_text(text)
    elif ext == ".json":
        try:
            obj = json.loads(text)
            text = core.text_blob(obj)
            meta["format"] = "json"
        except Exception:
            pass
    return [text], meta


def split_paragraphs(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    parts = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(parts) <= 1:
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        parts = lines if len(lines) > 3 else parts
    out = []
    for p in parts:
        if len(p) <= 1200:
            out.append(p)
            continue
        # 长段落按句号切到 ~1000 字
        buf = ""
        for sent in re.split(r"(?<=[。！？.!?])\s+", p):
            if len(buf) + len(sent) > 1000 and buf:
                out.append(buf.strip())
                buf = sent
            else:
                buf = (buf + " " + sent).strip()
        if buf.strip():
            out.append(buf.strip())
    return out


def section_of(par):
    first = par.split("\n", 1)[0].strip()
    if HEAD_RX.match(first):
        return first
    if len(first) <= 45 and not re.search(r"[。.!?；;]", first):
        return first
    return ""


def split_pdf_paragraphs(text):
    """PDF 抽取常按视觉行断行；按空行重建段落，整页无空行时按页合并。

    这样引句跨视觉行时仍能在同一个 block 内回验；page 仍是原始页码。
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    chunks = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(chunks) > 1:
        out = []
        for chunk in chunks:
            lines = [ln.strip() for ln in chunk.split("\n") if ln.strip()]
            out.append(" ".join(lines))  # 视觉行合并，避免引句被行尾切断
        return out
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    return [" ".join(lines)] if lines else []


def make_blocks(doc_id, pages, merge_lines=False):
    blocks = []
    cursor = 0
    section = ""
    for page_no, page_text in enumerate(pages, start=1):
        parts = split_pdf_paragraphs(page_text) if merge_lines else split_paragraphs(page_text)
        for par in parts:
            sec = section_of(par)
            if sec:
                section = sec
            start = page_text.find(par)
            if start < 0:
                start = 0
            pid = f"p{len(blocks) + 1:04d}"
            blocks.append({
                "paragraph_id": pid,
                "page": page_no,
                "section": section,
                "text": par,
                "char_start": cursor + start,
                "char_end": cursor + start + len(par),
                "chars": len(par),
            })
        cursor += len(page_text) + 1
    return blocks


def first_list(obj, keys):
    if not isinstance(obj, dict):
        return []
    for k in keys:
        v = obj.get(k)
        if isinstance(v, list) and v:
            return v
    return []


def nested_value(obj, keys, depth=4):
    """顶层没有时，在 case/input/workorder 等包裹层里找同名键。"""
    if not isinstance(obj, dict) or depth < 0:
        return None
    for k in keys:
        if k in obj:
            v = obj[k]
            if isinstance(v, (list, dict)) and v:
                return v
    for v in obj.values():
        if isinstance(v, dict):
            got = nested_value(v, keys, depth - 1)
            if got is not None:
                return got
    return None


def doc_id_of(d, i):
    for k in ("doc_id", "source_document_id", "document_id", "id", "paper_id", "name", "file_id",
              "文档编号", "文档id", "文档ID", "编号", "文献编号", "标题"):
        v = d.get(k) if isinstance(d, dict) else None
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v).strip()
    return f"D{i + 1}"


def doc_path_of(d):
    for k in ("path", "source_path", "file", "filename", "pdf", "file_path", "url", "filepath",
              "路径", "文件", "文件名", "文件路径"):
        v = d.get(k) if isinstance(d, dict) else None
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def resolve(path_str, bases):
    p = Path(path_str)
    if p.is_absolute() and p.exists():
        return p
    for base in bases:
        cand = Path(base) / path_str
        if cand.exists():
            return cand
        cand2 = Path(base) / p.name
        if cand2.exists():
            return cand2
    return p


def find_docs(workorder, input_dir, wo_path=""):
    keys = ["documents", "corpus", "papers", "files", "inputs", "sources",
            "文档", "文献", "语料", "论文", "资料"]
    docs = first_list(workorder, keys)
    declared_empty = False
    if not docs:
        for k in keys:
            if isinstance(workorder, dict) and k in workorder and isinstance(workorder.get(k), list) and not workorder[k]:
                declared_empty = True
    if not docs:
        v = nested_value(workorder, ["documents", "corpus", "papers", "sources",
                                     "文档", "文献", "语料", "论文"])
        if isinstance(v, list):
            docs = v
        elif isinstance(v, dict):
            docs = [{"doc_id": k, **(x if isinstance(x, dict) else {"path": str(x)})} for k, x in v.items()]
    if docs:
        # 允许 documents 直接给文件名/路径字符串列表
        docs = [{"path": x} if isinstance(x, str) else x for x in docs if isinstance(x, (str, dict))]
        return docs, "workorder"
    if declared_empty:
        return [], "workorder-empty"
    skip = {Path(wo_path).resolve()} if wo_path else set()
    files = sorted([p for p in Path(input_dir).rglob("*") if p.is_file()
                    and p.suffix.lower() in TEXT_EXT | {".pdf", ".docx"}
                    and p.name not in ("task.md", "comparison-workorder.json")
                    and p.resolve() not in skip])
    return [{"doc_id": f"D{i + 1}", "path": str(p)} for i, p in enumerate(files)], "input_scan"


def dimensions_of(workorder):
    dims = first_list(workorder, ["dimensions", "comparison_dimensions", "fields", "comparison_fields",
                                  "比较维度", "维度", "比较字段", "字段"])
    if not dims:
        v = nested_value(workorder, ["dimensions", "comparison_dimensions", "comparison_fields",
                                    "比较维度", "维度", "字段"])
        dims = v if isinstance(v, list) else []
    if not dims:
        return []
    out = []
    for i, d in enumerate(dims):
        if isinstance(d, str):
            out.append({"dimension_id": re.sub(r"[^\w]+", "_", d.strip().lower(), flags=re.UNICODE).strip("_") or f"dim{i + 1}", "name": d})
        elif isinstance(d, dict):
            did = str(d.get("dimension_id") or d.get("id") or d.get("key") or f"dim{i + 1}")
            out.append({**d, "dimension_id": did, "name": str(d.get("name") or d.get("label") or did)})
    return out


def brief(index):
    L = [f"# 语料简报 {index['case_id']}", ""]
    L.append(f"- workorder：`{index['workorder_path']}`")
    L.append(f"- 任务：{index.get('task', '')[:500]}")
    L.append(f"- 文档来源：{index['docs_source']}，共 {len(index['documents'])} 篇")
    L.append("")
    L.append("## 文档")
    L.append("| doc_id | 标题 | 年份 | 类型 | 段落 | 字符 | OCR |")
    L.append("|---|---|---|---|---|---|---|")
    for d in index["documents"]:
        L.append(f"| {d['doc_id']} | {(d.get('title') or '')[:40]} | {d.get('year') or '-'} | {d['format']} | {d['blocks_total']} | {d['chars']} | {'是' if d['needs_ocr'] else '否'} |")
    L.append("")
    L.append("## 维度")
    if index["dimensions"]:
        for d in index["dimensions"]:
            L.append(f"- `{d['dimension_id']}` {d.get('name')}：{d.get('definition') or '未给定义'}")
    else:
        L.append("workorder 未给维度；`extract_fields.py` 用默认 8 维（研究问题/材料/方法/条件/指标/结论/局限/成本）。")
    L.append("")
    L.append("## 可比性键")
    L.append("、".join(f"`{x}`" for x in index.get("comparability_keys") or ["task", "metric", "units", "material", "pollutant", "budget"]))
    L.append("")
    if index["warnings"]:
        L.append("## 警告")
        for w in index["warnings"]:
            L.append(f"- {w}")
    L.append("")
    L.append("下一步：读 `docs/<doc_id>/blocks.json`，跑 `extract_fields.py` 看候选锚点，再写 `fill.json`。")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workorder", default="/input/comparison-workorder.json")
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()

    wo_path = Path(args.workorder)
    if not wo_path.exists():
        found = list(Path(args.input_dir).rglob("comparison-workorder.json"))
        if found:
            wo_path = found[0]
    if not wo_path.exists():
        print(f"ERROR: 找不到 workorder：{args.workorder}", file=sys.stderr)
        return 2
    wo = core.load_json(wo_path)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)

    docs_raw, docs_source = find_docs(wo, args.input_dir, str(wo_path))
    bases = [wo_path.parent, Path(args.input_dir), Path.cwd()]
    documents, warnings = [], []
    used_ids = set()
    for i, d in enumerate(docs_raw):
        did = doc_id_of(d, i)
        if did in used_ids:
            base, n = did, 2
            while f"{base}-{n}" in used_ids:
                n += 1
            did = f"{base}-{n}"
            warnings.append(f"doc_id 重复，已改名为 {did}")
        used_ids.add(did)
        raw_did = did
        safe_did = re.sub(r"[/\\]+", "_", did).strip(".")
        if not safe_did or safe_did != did:
            warnings.append(f"doc_id `{did}` 含路径分隔符或为空，落盘名改为 `{safe_did or 'doc'}`；矩阵按改名后的 id 定位")
        did = safe_did or f"doc{i + 1}"
        path_str = doc_path_of(d)
        path = resolve(path_str, bases) if path_str else Path("")
        if not path_str or not path.exists():
            warnings.append(f"{did}: 找不到路径 `{path_str}`，跳过正文")
            pages, meta = [""], {"format": "missing", "needs_ocr": False, "extract_engine": "none", "errors": ["missing file"]}
        else:
            pages, meta = read_doc(path)
        blocks = make_blocks(did, pages, merge_lines=bool(meta.get("merge_lines")))
        doc_dir = work / "docs" / did
        doc_dir.mkdir(parents=True, exist_ok=True)
        core.save_json(doc_dir / "blocks.json", {"doc_id": did, "blocks": blocks})
        text_chars = sum(b["chars"] for b in blocks)
        if meta.get("needs_ocr"):
            warnings.append(f"{did}: PDF 无可抽取文本，标 needs_ocr=true，需要 OCR 后再抽字段")
        if meta.get("errors"):
            warnings.append(f"{did}: " + "; ".join(meta["errors"][:3]))
        title = d.get("title") or d.get("标题") if isinstance(d, dict) else ""
        year = (d.get("year") or d.get("publication_year") or d.get("年份") or d.get("发表年份")) if isinstance(d, dict) else ""
        venue = (d.get("venue") or d.get("journal") or d.get("期刊") or d.get("来源")) if isinstance(d, dict) else ""
        documents.append({
            "doc_id": did,
            "source_document_id": raw_did,
            "title": title or (path.stem if path_str else did),
            "year": year or "",
            "venue": venue or "",
            "source_path": str(path) if path_str else path_str,
            "format": meta.get("format", ""),
            "extract_engine": meta.get("extract_engine", ""),
            "blocks_total": len(blocks),
            "chars": text_chars,
            "needs_ocr": bool(meta.get("needs_ocr")),
            "sha256": sha256(path) if path.exists() else "",
        })

    index = {
        "case_id": wo.get("case_id") or wo.get("caseId") or wo.get("task_id") or wo.get("id") or str(nested_value(wo, ["case_id", "caseId", "task_id", "id"]) or ""),
        "workorder_path": str(wo_path),
        "task": wo.get("task") or wo.get("goal") or wo.get("question") or str(nested_value(wo, ["task", "goal", "question", "任务", "目标", "比较任务", "研究问题"]) or ""),
        "output_contract": core.find_output_contract(wo),
        "dimensions": dimensions_of(wo),
        "comparability_keys": wo.get("comparability_keys") or nested_value(wo, ["comparability_keys", "comparability", "可比性", "可比维度"]) or ["task", "metric", "units", "material", "pollutant", "budget"],
        "documents": documents,
        "docs_source": docs_source,
        "warnings": warnings,
        "stats": {"docs": len(documents), "blocks": sum(d["blocks_total"] for d in documents),
                  "chars": sum(d["chars"] for d in documents)},
    }
    core.save_json(work / "corpus_index.json", index)
    core.write_text(work / "case_brief.md", brief(index))
    print(f"docs={len(documents)} blocks={index['stats']['blocks']} chars={index['stats']['chars']} dims={len(index['dimensions'])}")
    print(f"brief={work / 'case_brief.md'}")
    for w in warnings:
        print(f"WARN: {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
