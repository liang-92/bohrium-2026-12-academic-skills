#!/usr/bin/env python3
"""compare.py — 建矩阵、判可比性、验证据、归并共识/冲突、装配 result.json。

模型写 fill.json（矩阵取值、agreements、conflicts、synthesis）；
脚本负责：补全未报告格、逐格回验 quote 与 paragraph_id、可比性审计、
冲突类型/证据检查、整合结论是否只引用矩阵内证据、覆盖统计与状态。

用法：
  python3 compare.py --index /app/work/corpus_index.json --skeleton /app/work/field_skeleton.json \
      --fill /app/work/fill.json --out /app/work/result.json
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

CONFLICT_TYPES = {"method_diff", "sample_diff", "true_contradiction", "measurement_diff", "definition_diff"}
COMPARABILITY = {"comparable", "partially_comparable", "incomparable"}
STATUS = {"reported", "not_reported", "unclear"}


def norm_id(s):
    return re.sub(r"[^\w]+", "_", str(s).strip().lower(), flags=re.UNICODE).strip("_")


def rel_path(p):
    """输出里只写相对路径：示例目录 → examples/…，语料 → corpus/…，其余取文件名。"""
    parts = Path(str(p or "")).parts
    if "corpus" in parts:
        return "corpus/" + "/".join(parts[parts.index("corpus") + 1:])
    if "examples" in parts:
        return "examples/" + "/".join(parts[parts.index("examples") + 1:])
    return Path(str(p)).name if p else ""


def load_blocks(work_dir, doc_ids):
    out = {}
    for did in doc_ids:
        p = Path(work_dir) / "docs" / did / "blocks.json"
        if p.exists():
            out[did] = {b["paragraph_id"]: b for b in core.load_json(p).get("blocks", [])}
    return out


def as_matrix(fill):
    m = (fill.get("matrix") or fill.get("cells") or fill.get("grid") or fill.get("comparison_matrix")) if isinstance(fill, dict) else []
    if isinstance(m, list):
        return m
    if isinstance(m, dict):
        rows = []
        for k, v in m.items():
            if isinstance(v, dict) and ("doc_id" in v or "dimension_id" in v):
                rows.append(v)
            elif "|" in k:
                a, b = k.split("|", 1)
                rows.append({"doc_id": a, "dimension_id": b, **(v if isinstance(v, dict) else {"value": v})})
        return rows
    return []


def norm_cell(row, doc_id, dim_id, dim):
    row = row if isinstance(row, dict) else {}
    status = str(row.get("status") or "").strip().lower()
    value = row.get("value")
    quote = str(row.get("quote") or "").strip()
    if status not in STATUS:
        status = "reported" if (value not in (None, "", []) or quote) else "not_reported"
    unit = str(row.get("unit") or row.get("units") or "")
    loc = row.get("location")
    if isinstance(loc, str):
        if ":" in loc:
            a, b = loc.split(":", 1)
            loc = {"source_document_id": a, "paragraph_id": b}
        elif "|" in loc:
            a, b = loc.split("|", 1)
            loc = {"source_document_id": a, "paragraph_id": b}
        else:
            loc = {"paragraph_id": loc}
    if not isinstance(loc, dict):
        loc = {}
    loc = {
        "source_document_id": str(loc.get("source_document_id") or loc.get("doc_id") or doc_id),
        "paragraph_id": str(loc.get("paragraph_id") or loc.get("para_id") or loc.get("paragraph") or ""),
        "page": loc.get("page") or loc.get("page_number") or "",
        "table": loc.get("table") or loc.get("figure") or "",
        "char_start": loc.get("char_start") or "",
        "char_end": loc.get("char_end") or "",
    }
    ctx = row.get("context") if isinstance(row.get("context"), dict) else {}
    for k in ("task", "metric", "unit", "material", "pollutant", "dataset", "budget"):
        if not ctx.get(k) and row.get(k):
            ctx[k] = row[k]
    if not ctx.get("metric"):
        ctx["metric"] = dim.get("name") if dim else dim_id
    if not ctx.get("unit") and unit:
        ctx["unit"] = unit
    return {
        "doc_id": doc_id, "source_document_id": doc_id, "dimension_id": dim_id,
        "value": value if value is not None else "",
        "unit": unit, "status": status,
        "location": loc, "quote": quote, "context": ctx,
        "note": str(row.get("note") or row.get("reason") or ""),
        "auto_filled": bool(row.get("auto_filled", False)),
        "evidence_status": "", "evidence_ratio": None,
    }


def verify_cell(cell, blocks):
    did, pid = cell["doc_id"], cell["location"].get("paragraph_id", "")
    if cell["status"] == "not_reported":
        cell["evidence_status"] = "not_applicable"
        if cell["quote"]:
            cell["evidence_status"] = "quote_on_not_reported"
        return
    if cell["status"] == "unclear":
        if cell["quote"]:
            b = blocks.get(did, {}).get(pid)
            if b:
                r = core.verify_quote(cell["quote"], b["text"])
                cell["evidence_status"] = r.get("status") if isinstance(r, dict) else r
                cell["evidence_ratio"] = r.get("ratio") if isinstance(r, dict) else None
                if not cell["location"].get("page"):
                    cell["location"]["page"] = b.get("page", "")
        else:
            cell["evidence_status"] = "missing_quote"
        return
    # reported
    if cell["value"] in (None, "", []):
        cell["evidence_status"] = "missing_value"
        return
    if not pid:
        cell["evidence_status"] = "missing_paragraph_id"
        return
    b = blocks.get(did, {}).get(pid)
    if not b:
        cell["evidence_status"] = "paragraph_not_found"
        return
    if not cell["location"].get("page"):
        cell["location"]["page"] = b.get("page", "")
    if not cell["quote"]:
        cell["evidence_status"] = "missing_quote"
        return
    r = core.verify_quote(cell["quote"], b["text"])
    status = r.get("status") if isinstance(r, dict) else r
    cell["evidence_status"] = status
    cell["evidence_ratio"] = r.get("ratio") if isinstance(r, dict) else None


def build_grid(fill, index, dims, blocks):
    docs = [d["doc_id"] for d in index.get("documents", [])]
    doc_alias = {}
    for d in index.get("documents", []):
        for a in (d.get("doc_id"), d.get("source_document_id")):
            if a:
                doc_alias[str(a)] = d["doc_id"]
    dim_ids = [d["dimension_id"] for d in dims]
    dim_alias = {}
    for d in dims:
        for a in (d.get("dimension_id"), d.get("name"), d.get("label")):
            if a:
                dim_alias[str(a)] = d["dimension_id"]
    incoming = {}
    for row in as_matrix(fill):
        did = str(row.get("doc_id") or row.get("source_document_id") or "")
        did = doc_alias.get(did, did)
        dim = str(row.get("dimension_id") or row.get("dimension") or "")
        if did and dim:
            incoming[(did, dim_alias.get(dim, dim))] = row
    grid, missing_rows = [], []
    for did in docs:
        for dim in dims:
            key = (did, dim["dimension_id"])
            if key in incoming:
                cell = norm_cell(incoming[key], did, dim["dimension_id"], dim)
            else:
                cell = norm_cell({}, did, dim["dimension_id"], dim)
                cell["status"] = "not_reported"
                cell["note"] = "fill.json 未提供该格，按未报告保留（auto_filled）"
                cell["auto_filled"] = True
                missing_rows.append(f"{did}:{dim['dimension_id']}")
            verify_cell(cell, blocks)
            grid.append(cell)
    return grid, missing_rows


def audit_comparability(dims, grid):
    rows, fails, notes = [], [], []
    for dim in dims:
        did = dim["dimension_id"]
        cells = [c for c in grid if c["dimension_id"] == did and c["status"] == "reported"]
        ctx = [c["context"] for c in cells]
        diffs = []
        for key in ("task", "metric", "unit", "material", "pollutant", "dataset", "budget",
                    "sample_size", "n", "样本量", "dataset_size"):
            vals = sorted({str(c.get(key) or "").strip() for c in ctx if str(c.get(key) or "").strip()})
            if len(vals) > 1:
                if key in ("sample_size", "n", "样本量", "dataset_size"):
                    nums = [core.as_decimal(v) for v in vals]
                    nums = [x for x in nums if x is not None and x > 0]
                    if len(nums) >= 2 and max(nums) / min(nums) < 2:
                        continue
                diffs.append({"key": key, "values": vals})
        # 单位/指标差异只在「指标类/成本类」维度上直接判不可比；
        # 条件、结论等维度跨任务差异属于部分可比，不能一刀切。
        unit_diff = any(d["key"] == "unit" for d in diffs)
        metric_diff = any(d["key"] == "metric" for d in diffs)
        numeric_dim = did in ("evaluation_metric", "metric", "outcome", "指标") or any(
            w in str(dim.get("name") or "") for w in ("指标", "容量", "去除率", "降解率", "浓度"))
        budget_dim = did in ("budget", "cost", "成本", "预算") or any(
            w in str(dim.get("name") or "") for w in ("成本", "预算", "费用"))
        status = "comparable"
        total_docs = len({c["doc_id"] for c in grid})
        if str(dim.get("comparability") or "") == "incomparable":
            status = "incomparable"
        elif numeric_dim and (unit_diff or metric_diff):
            status = "incomparable"
        elif budget_dim and unit_diff:
            status = "incomparable"
        elif len(cells) < total_docs:
            status = "partially_comparable"
        elif diffs:
            status = "partially_comparable"
        declared = str(dim.get("comparability") or "partially_comparable")
        if declared not in COMPARABILITY:
            fails.append(f"dimension_{did}_comparability_enum: {declared}")
        if declared == "comparable" and any(
                d["key"] in ("sample_size", "n", "样本量", "dataset_size") for d in diffs):
            fails.append(f"dimension_{did}_declared_comparable_but_sample_size_diff: " +
                         "; ".join(f"{d['key']}={d['values']}" for d in diffs
                                   if d['key'] in ("sample_size", "n", "样本量", "dataset_size")))
        if declared == "comparable" and status == "incomparable":
            fails.append(f"dimension_{did}_declared_comparable_but_context_diff: " +
                         "; ".join(f"{d['key']}={d['values']}" for d in diffs))
        if declared == "incomparable" and not str(dim.get("comparability_basis") or "").strip():
            fails.append(f"dimension_{did}_incomparable_no_basis: 标不可比但没写依据")
        if status != "comparable" and not diffs:
            notes.append(f"{did}: 标 {status} 但矩阵没记录差异上下文，需人工复核")
        rows.append({"dimension_id": did, "name": dim.get("name"), "declared": declared,
                     "audited": status, "differences": diffs, "reported_cells": len(cells)})
    return rows, fails, notes


def check_agreements(fill, blocks):
    fails, rows = [], []
    items = fill.get("agreements") if isinstance(fill.get("agreements"), list) else []
    if not items:
        reason = str(fill.get("agreements_note") or fill.get("no_agreement_reason") or "").strip()
        if not reason:
            fails.append("agreements_empty: 至少 1 条共识（或明确写无可归并共识）")
    for i, a in enumerate(items):
        if not isinstance(a, dict):
            fails.append(f"agreement_{i}: 不是对象")
            continue
        statement = str(a.get("statement") or a.get("topic") or "").strip()
        if not statement:
            fails.append(f"agreement_{i}_statement: 空")
        support = a.get("support") if isinstance(a.get("support"), list) else []
        docs = set()
        for j, s in enumerate(support):
            if not isinstance(s, dict):
                fails.append(f"agreement_{i}_support_{j}: 不是对象")
                continue
            did = str(s.get("doc_id") or s.get("source_document_id") or "")
            pid = str(s.get("paragraph_id") or (s.get("location") or {}).get("paragraph_id") if isinstance(s.get("location"), dict) else s.get("paragraph_id") or "")
            q = str(s.get("quote") or "").strip()
            if did:
                docs.add(did)
            if not did or not pid:
                fails.append(f"agreement_{i}_support_{j}: 缺 doc_id/paragraph_id")
                continue
            b = blocks.get(did, {}).get(pid)
            if not b:
                fails.append(f"agreement_{i}_support_{j}: 段落不存在 {did}:{pid}")
                continue
            if not q:
                fails.append(f"agreement_{i}_support_{j}: 缺 quote")
                continue
            r = core.verify_quote(q, b["text"])
            st = r.get("status") if isinstance(r, dict) else r
            if st != "exact":
                fails.append(f"agreement_{i}_support_{j}: quote {st}，需 exact")
        if len(docs) < 2:
            fails.append(f"agreement_{i}_support_docs: 只有 {len(docs)} 篇，共识至少 2 篇")
        strength = str(a.get("strength") or "moderate").lower()
        if strength not in ("strong", "moderate", "weak"):
            fails.append(f"agreement_{i}_strength: {strength}")
        rows.append({"statement": statement, "docs": sorted(docs), "strength": strength, "support": support})
    return rows, fails


def evidence_of(pos):
    ev = pos.get("evidence") if isinstance(pos, dict) else None
    if isinstance(ev, str):
        return {"quote": ev, "paragraph_id": pos.get("paragraph_id", ""), "doc_id": pos.get("doc_id", "")}
    if isinstance(ev, dict):
        return {
            "doc_id": str(ev.get("doc_id") or ev.get("source_document_id") or pos.get("doc_id") or ""),
            "paragraph_id": str(ev.get("paragraph_id") or (ev.get("location") or {}).get("paragraph_id") if isinstance(ev.get("location"), dict) else ev.get("paragraph_id") or ""),
            "quote": str(ev.get("quote") or ""),
            "page": ev.get("page") or (ev.get("location") or {}).get("page") if isinstance(ev.get("location"), dict) else ev.get("page"),
        }
    return {"doc_id": str(pos.get("doc_id") or ""), "paragraph_id": "", "quote": ""}


def check_conflicts(fill, blocks):
    fails, rows = [], []
    items = fill.get("conflicts") if isinstance(fill.get("conflicts"), list) else []
    for i, c in enumerate(items):
        if not isinstance(c, dict):
            fails.append(f"conflict_{i}: 不是对象")
            continue
        ctype = str(c.get("type") or "").strip()
        if ctype not in CONFLICT_TYPES:
            fails.append(f"conflict_{i}_type: 非法 {ctype}")
        positions = c.get("positions") if isinstance(c.get("positions"), list) else []
        if len(positions) < 2:
            fails.append(f"conflict_{i}_positions: 少于 2 个立场")
        docs, ctxs = set(), []
        for j, p in enumerate(positions):
            if not isinstance(p, dict):
                fails.append(f"conflict_{i}_position_{j}: 不是对象")
                continue
            did = str(p.get("doc_id") or p.get("source_document_id") or "")
            claim = str(p.get("claim") or p.get("position") or "").strip()
            if not did or not claim:
                fails.append(f"conflict_{i}_position_{j}: 缺 doc_id/claim")
                continue
            docs.add(did)
            ev = evidence_of(p)
            if not ev["doc_id"]:
                ev["doc_id"] = did
            if ev.get("paragraph_id"):
                b = blocks.get(ev["doc_id"], {}).get(ev["paragraph_id"])
                if not b:
                    fails.append(f"conflict_{i}_position_{j}: 段落不存在 {ev['doc_id']}:{ev['paragraph_id']}")
                elif not ev["quote"]:
                    fails.append(f"conflict_{i}_position_{j}: 缺 quote")
                else:
                    r = core.verify_quote(ev["quote"], b["text"])
                    st = r.get("status") if isinstance(r, dict) else r
                    if st != "exact":
                        fails.append(f"conflict_{i}_position_{j}: quote {st}，需 exact")
            else:
                fails.append(f"conflict_{i}_position_{j}: evidence 缺 paragraph_id")
            if isinstance(p.get("context"), dict):
                ctxs.append(p["context"])
        if len(docs) < 2:
            fails.append(f"conflict_{i}_docs: 只有 {len(docs)} 篇，冲突至少 2 篇")
        res = c.get("resolution") or c.get("resolution_note") or ""
        if not str(res).strip():
            fails.append(f"conflict_{i}_resolution: 空")
        can_merge = c.get("can_merge")
        if not isinstance(can_merge, bool):
            fails.append(f"conflict_{i}_can_merge: 必须是布尔")
        # true_contradiction 不应在任务/指标/单位不同时使用
        if ctype == "true_contradiction" and ctxs:
            for key in ("task", "metric", "unit", "sample_size", "n", "dataset"):
                vals = {str(x.get(key) or "").strip() for x in ctxs if str(x.get(key) or "").strip()}
                if len(vals) > 1:
                    fails.append(f"conflict_{i}_true_contradiction_context: {key} 不同 {sorted(vals)}；应先归因为 method/sample/measurement/definition")
        rows.append({"topic": c.get("topic") or "", "type": ctype, "docs": sorted(docs),
                     "can_merge": bool(can_merge), "resolution": str(res), "positions": positions})
    return rows, fails


def normalize_ref(ref):
    if isinstance(ref, dict):
        did = str(ref.get("doc_id") or ref.get("source_document_id") or "")
        dim = str(ref.get("dimension_id") or ref.get("dimension") or "")
        pid = str(ref.get("paragraph_id") or "")
        return did, dim, pid
    s = str(ref or "").strip()
    if ":" in s:
        did, rest = s.split(":", 1)
        return did, ("" if rest.startswith("p") else rest), (rest if rest.startswith("p") else "")
    if "|" in s:
        did, rest = s.split("|", 1)
        return did, ("" if rest.startswith("p") else rest), (rest if rest.startswith("p") else "")
    return s, "", ""


def check_synthesis(fill, matrix_keys, para_keys):
    fails, out = [], {"certainty": [], "conditional": [], "unresolved": []}
    syn = fill.get("synthesis") if isinstance(fill.get("synthesis"), dict) else {}
    if not syn:
        return out, ["synthesis_missing: 缺 synthesis 三层"]

    def refs_ok(refs):
        ok, bad = True, []
        for r in refs:
            did, dim, pid = normalize_ref(r)
            if not did:
                ok = False
                bad.append(f"无法解析引用 {r}")
            elif pid:
                if (did, pid) not in para_keys:
                    ok = False
                    bad.append(f"段落不在矩阵 {did}:{pid}")
            elif dim:
                if (did, dim) not in matrix_keys:
                    ok = False
                    bad.append(f"矩阵格不存在 {did}:{dim}")
            else:
                ok = False
                bad.append(f"引用缺 dimension/paragraph {r}")
        return ok, bad

    cert = syn.get("certainty") if isinstance(syn.get("certainty"), list) else []
    if not cert:
        fails.append("synthesis_certainty_empty: 至少 1 条确定性结论")
    for i, x in enumerate(cert):
        if not isinstance(x, dict):
            fails.append(f"certainty_{i}: 不是对象")
            continue
        st = str(x.get("statement") or "").strip()
        if not st:
            fails.append(f"certainty_{i}_statement: 空")
        support = x.get("support") if isinstance(x.get("support"), list) else []
        docs = {normalize_ref(s)[0] for s in support if normalize_ref(s)[0]}
        if len(docs) < 2:
            fails.append(f"certainty_{i}_support: 少于 2 篇（{sorted(docs)}）")
        refs = x.get("evidence_refs") if isinstance(x.get("evidence_refs"), list) else []
        if not refs:
            refs = [s for s in support if isinstance(s, (dict, str))]
        ok, bad = refs_ok(refs)
        if not refs:
            fails.append(f"certainty_{i}_refs: 缺 evidence_refs")
        elif not ok:
            fails.append(f"certainty_{i}_refs: " + "; ".join(bad))
        out["certainty"].append({"statement": st, "docs": sorted(docs), "support": support, "evidence_refs": refs})

    cond = syn.get("conditional") if isinstance(syn.get("conditional"), list) else []
    if not cond:
        fails.append("synthesis_conditional_empty: 至少 1 条条件性结论")
    for i, x in enumerate(cond):
        if not isinstance(x, dict):
            fails.append(f"conditional_{i}: 不是对象")
            continue
        st = str(x.get("statement") or "").strip()
        condition = str(x.get("condition") or x.get("depends_on") or "").strip()
        if not st or not condition:
            fails.append(f"conditional_{i}: 缺 statement/condition")
        refs = x.get("evidence_refs") if isinstance(x.get("evidence_refs"), list) else []
        ok, bad = refs_ok(refs) if refs else (False, ["缺 evidence_refs"])
        if not ok:
            fails.append(f"conditional_{i}_refs: " + "; ".join(bad))
        out["conditional"].append({"statement": st, "condition": condition, "evidence_refs": refs})

    unres = syn.get("unresolved") if isinstance(syn.get("unresolved"), list) else []
    if not unres:
        fails.append("synthesis_unresolved_empty: 至少 1 条未决问题")
    for i, x in enumerate(unres):
        if not isinstance(x, dict):
            fails.append(f"unresolved_{i}: 不是对象")
            continue
        q = str(x.get("question") or x.get("statement") or "").strip()
        why = str(x.get("why") or x.get("reason") or "").strip()
        need = str(x.get("what_needed") or x.get("next_step") or "").strip()
        if not q or not why:
            fails.append(f"unresolved_{i}: 缺 question/why")
        if not need:
            fails.append(f"unresolved_{i}: 缺 what_needed")
        out["unresolved"].append({"question": q, "why": why, "what_needed": need})
    return out, fails


def coverage_of(fill, index, grid):
    cov_fill = fill.get("coverage") if isinstance(fill.get("coverage"), list) else []
    by_doc = {}
    for c in cov_fill:
        if isinstance(c, dict) and c.get("doc_id"):
            by_doc[c["doc_id"]] = c
    rows, fails, notes = [], [], []
    for d in index.get("documents", []):
        did = d["doc_id"]
        cells = [c for c in grid if c["doc_id"] == did]
        reported = sum(1 for c in cells if c["status"] == "reported")
        notrep = sum(1 for c in cells if c["status"] != "reported")
        auto = did not in by_doc
        if auto:
            notes.append(f"coverage_{did}: fill 未给 coverage，已按 ingest 实际切分的段落数回填 blocks_read，并在行内标 auto")
        f = by_doc.get(did, {})
        blocks_total = int(d.get("blocks_total", 0) or 0)
        blocks_read = f.get("blocks_read")
        if blocks_read is None:
            blocks_read = blocks_total if auto else 0
            if not auto:
                fails.append(f"coverage_{did}_blocks_read: 未写 blocks_read")
        try:
            blocks_read = int(blocks_read)
        except (TypeError, ValueError):
            fails.append(f"coverage_{did}_blocks_read: 非数值")
            blocks_read = 0
        rows.append({
            "doc_id": did,
            "blocks_total": blocks_total,
            "blocks_read": blocks_read,
            "sections_read": f.get("sections_read") or [],
            "dimensions_reported": reported,
            "dimensions_not_reported": notrep,
            "needs_ocr": d.get("needs_ocr", False),
            "auto_filled": auto,
            "note": "coverage 未由 fill 提供；blocks_read 取 ingest 切分出的段落数（机器读过全部段落，非模型逐段判断数）" if auto else
                    ("基线模式：整篇按段落切块后全部纳入候选检索，未逐节精读" if fill.get("baseline_auto") else
                     "blocks_read 为模型自报；dimensions_* 已与矩阵 reported 计数逐项核对"),
        })
        if not cells:
            fails.append(f"coverage_{did}: 没有任何矩阵行")
        if blocks_read > blocks_total:
            fails.append(f"coverage_{did}_blocks_read: 超过总段落数")
        if blocks_total > 0 and blocks_read == 0:
            fails.append(f"coverage_{did}_blocks_read: 有段落但 blocks_read=0")
        for key in ("dimensions_reported", "dimensions_not_reported"):
            if f.get(key) is not None and int(f.get(key)) != (reported if key == "dimensions_reported" else notrep):
                fails.append(f"coverage_{did}_{key}: 填 {f.get(key)} 与矩阵实际 {reported if key == 'dimensions_reported' else notrep} 不一致")
    return rows, fails, notes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="/app/work/corpus_index.json")
    ap.add_argument("--skeleton", default="/app/work/field_skeleton.json")
    ap.add_argument("--fill", default="/app/work/fill.json")
    ap.add_argument("--out", default="/app/work/result.json")
    ap.add_argument("--example", action="store_true")
    args = ap.parse_args()

    index = core.load_json(args.index)
    skeleton = core.load_json(args.skeleton) if Path(args.skeleton).exists() else {}
    fill = core.load_json(args.fill) if Path(args.fill).exists() else {}
    work_dir = Path(args.index).parent
    docs = [d["doc_id"] for d in index.get("documents", [])]
    blocks = load_blocks(work_dir, docs)

    dims = skeleton.get("dimensions") if isinstance(skeleton.get("dimensions"), list) and skeleton.get("dimensions") else (fill.get("dimensions") if isinstance(fill.get("dimensions"), list) else [])
    dims = [{"dimension_id": norm_id(d.get("dimension_id") or d.get("id")),
             "name": d.get("name") or d.get("dimension_id"), "definition": d.get("definition") or "",
             "comparability": d.get("comparability") or "partially_comparable",
             "comparability_basis": d.get("comparability_basis") or d.get("basis") or ""} for d in dims]
    dim_map = {d["dimension_id"]: d for d in dims}
    grid, missing_rows = build_grid(fill, index, dims, blocks)

    hard, notes = [], []
    if missing_rows:
        hard.append(f"matrix_missing_cells: {len(missing_rows)} 格未填，已按未报告保留")
    for c in grid:
        if c["status"] == "reported":
            if c["evidence_status"] != "exact":
                hard.append(f"cell_{c['doc_id']}:{c['dimension_id']}: evidence={c['evidence_status']}")
        elif c["status"] == "not_reported":
            if not c["note"]:
                hard.append(f"cell_{c['doc_id']}:{c['dimension_id']}: 未报告缺 note")
            if c["quote"]:
                notes.append(f"cell_{c['doc_id']}:{c['dimension_id']}: not_reported 却带 quote，已保留但需复核")
        elif c["status"] == "unclear":
            if not c["note"]:
                hard.append(f"cell_{c['doc_id']}:{c['dimension_id']}: unclear 缺 note")

    comp_rows, comp_fails, comp_notes = audit_comparability(dims, grid)
    hard.extend(comp_fails)
    notes.extend(comp_notes)

    agreements, ag_fails = check_agreements(fill, blocks)
    hard.extend(ag_fails)
    conflicts, cf_fails = check_conflicts(fill, blocks)
    hard.extend(cf_fails)
    matrix_keys = {(c["doc_id"], c["dimension_id"]) for c in grid}
    para_keys = {(c["doc_id"], c["location"].get("paragraph_id")) for c in grid if c["location"].get("paragraph_id")}
    synthesis, syn_fails = check_synthesis(fill, matrix_keys, para_keys)
    hard.extend(syn_fails)
    coverage, cov_fails, cov_notes = coverage_of(fill, index, grid)
    hard.extend(cov_fails)
    notes.extend(cov_notes)

    documents = []
    for d in index.get("documents", []):
        documents.append({"doc_id": d["doc_id"], "source_document_id": d.get("source_document_id") or d["doc_id"],
                          "title": d.get("title") or "未给出题名",
                          "year": d.get("year") or "未给出年份", "venue": d.get("venue") or "未给出来源",
                          "format": d.get("format") or "",
                          "source_path": rel_path(d.get("source_path"))})
    for did in docs:
        if did not in blocks or not blocks[did]:
            notes.append(f"{did}: 没有可读段落，coverage/证据回验受限")

    counts = {
        "cells": len(grid),
        "reported": sum(1 for c in grid if c["status"] == "reported"),
        "not_reported": sum(1 for c in grid if c["status"] == "not_reported"),
        "unclear": sum(1 for c in grid if c["status"] == "unclear"),
        "exact": sum(1 for c in grid if c["evidence_status"] == "exact"),
        "near": sum(1 for c in grid if c["evidence_status"] == "near"),
        "missing": sum(1 for c in grid if c["evidence_status"] == "missing"),
        "auto_filled": len(missing_rows),
    }
    checks = {
        "matrix_counts": counts,
        "comparability": comp_rows,
        "conflicts_by_type": {t: sum(1 for c in conflicts if c["type"] == t) for t in sorted(CONFLICT_TYPES)},
        "agreements_count": len(agreements),
        "synthesis_counts": {k: len(v) for k, v in synthesis.items()},
        "coverage": coverage,
        "failures": hard,
        "notes": notes,
        "documents_with_blocks": len([d for d in docs if blocks.get(d)]),
    }

    result = {
        "case_id": index.get("case_id") or fill.get("case_id") or "",
        "status": "success",
        "status_reason": "",
        "documents": documents,
        "dimensions": dims,
        "matrix": grid,
        "agreements": agreements,
        "conflicts": conflicts,
        "synthesis": synthesis,
        "coverage": coverage,
        "uncertainties": fill.get("uncertainties") if isinstance(fill.get("uncertainties"), list) else [],
        "missing_info": fill.get("missing_info") if isinstance(fill.get("missing_info"), list) else [],
        "checks": checks,
        "limits": [],
        "sources": {},
        "evidence": [
            {"cell": "%s/%s" % (c.get("doc_id"), c.get("dimension_id")),
             "doc_id": c.get("doc_id"),
             "dimension_id": c.get("dimension_id"),
             "paragraph_id": (c.get("location") or {}).get("paragraph_id"),
             "page": (c.get("location") or {}).get("page"),
             "quote": c.get("quote", "")}
            for c in grid if c.get("quote") and c.get("status") == "reported"
        ],
        "provenance": {"workorder": Path(str(index.get("workorder_path", "") or "")).name,
                       "fill": "fill.json", "skeleton": "field_skeleton.json"},
    }
    contract = index.get("output_contract") or []
    required = ["case_id", "status", "status_reason", "documents", "dimensions", "matrix",
                "agreements", "conflicts", "synthesis", "coverage", "uncertainties", "checks"]
    expected = contract or required
    alias = {
        "comparison_matrix": "matrix", "field_matrix": "matrix", "matrix_table": "matrix", "比较矩阵": "matrix", "矩阵": "matrix",
        "papers": "documents", "papers_list": "documents", "comparison_documents": "documents", "文献": "documents", "文档": "documents",
        "fields": "dimensions", "comparison_dimensions": "dimensions", "comparison_fields": "dimensions", "比较维度": "dimensions", "维度": "dimensions",
        "consensus": "agreements", "agreement": "agreements", "共识": "agreements",
        "disagreements": "conflicts", "conflict": "conflicts", "冲突": "conflicts",
        "summary": "synthesis", "integration": "synthesis", "整合": "synthesis", "综合": "synthesis",
        "field_coverage": "coverage", "覆盖": "coverage",
        "quotes": "evidence", "证据": "evidence", "limitations": "limits", "限制": "limits",
    }
    for k in expected:
        if k not in result and alias.get(k) and alias[k] in result:
            result[k] = result[alias[k]]
    missing = [k for k in expected if k not in result]
    cov = {"expected": len(expected), "present": len(expected) - len(missing),
           "ratio": round((len(expected) - len(missing)) / max(1, len(expected)), 3), "missing": missing}
    result["contract_coverage"] = cov
    limits = []
    if not documents:
        limits.append("documents 为空：没有可比较的语料，未产出任何矩阵格")
    elif len(documents) < 2:
        limits.append(f"只有 {len(documents)} 篇文档：单篇摘要不构成多文档比较，共识/冲突无法成立，结论只覆盖单篇")
    if not dims:
        limits.append("dimensions 为空：workorder 未给比较维度，未建立矩阵")
    if missing_rows:
        limits.append(f"{len(missing_rows)} 个矩阵格未在 fill.json 中给出，已按未报告保留并标 auto_filled："
                      + "、".join(missing_rows[:8]))
    ocr_docs = [d["doc_id"] for d in documents if d.get("needs_ocr")]
    if ocr_docs:
        limits.append(f"{'、'.join(ocr_docs)} 无可抽取文本，需 OCR 后才能抽字段")
    ev_missing = [c for c in grid if c.get("status") == "reported" and c.get("evidence_status") not in ("exact", "near")]
    if ev_missing:
        limits.append(f"{len(ev_missing)} 个 reported 格的引句未逐字命中原文（evidence_status 见各格），结论只能算待核")
    pdf_docs = [d["doc_id"] for d in documents if str(d.get("format") or "").lower() == "pdf"]
    if pdf_docs and counts["not_reported"]:
        limits.append(f"{'、'.join(pdf_docs)} 为 PDF：只解析文本层，图表/扫描页未做视觉读取；not_reported 不等于文献未报告")
    if not agreements:
        limits.append("未产出共识条目：可能是文档间确实无共同结论，也可能是抽取未覆盖")
    if not conflicts:
        limits.append("未产出冲突条目：需人工确认是否真的没有可比较的分歧")
    if not synthesis.get("certainty"):
        limits.append("整合结论缺确定性层，不能作为定论使用")
    unc = [u for u in (fill.get("uncertainties") or []) if isinstance(u, dict)]
    if unc:
        limits.append(f"fill 自带 {len(unc)} 条不确定性，已原样保留在 uncertainties")
    result["limits"] = limits or ["无：全网格有证据、共识/冲突/整合三层齐全"]
    result["contract_gaps"] = [{"field": k, "why": "本 Skill 未产出该字段，按输出契约保留 null 并在 limits 说明"}
                               for k in cov.get("missing", [])]
    for k in cov.get("missing", []):
        result.setdefault(k, None)
    auto_cov = [c["doc_id"] for c in coverage if c.get("auto_filled")]
    if auto_cov:
        result["limits"].append(f"coverage 未由 fill 提供，已按管线处理段落数回填 blocks_read 并标 auto：{'、'.join(auto_cov)}")
    idx_docs = {d.get("doc_id"): d for d in index.get("documents", [])}
    result["sources"] = {
        "workorder": rel_path(index.get("workorder_path", "")),
        "documents": [{"doc_id": d["doc_id"],
                       "path": rel_path(idx_docs.get(d["doc_id"], {}).get("source_path", "")),
                       "sha256": idx_docs.get(d["doc_id"], {}).get("sha256", "")} for d in documents],
        "blocks_total": sum(int(idx_docs.get(d["doc_id"], {}).get("blocks_total") or 0) for d in documents),
        "quoted_cells": sum(1 for c in grid if c.get("status") == "reported"),
    }
    if isinstance(fill, dict) and fill.get("baseline_auto"):
        result["provisional"] = True
        result["baseline_auto"] = True
        result["status_reason"] = "基线模式（仅关键词抽句、未做关系判断）：" + result["status_reason"]
    if args.example:
        result["EXAMPLE"] = True
        result["example_mode"] = True
        result["example_notice"] = "EXAMPLE：本结果由合成示例语料生成，仅用于演示矩阵/冲突/整合格式与自检流程，不得当作真实文献结论。"

    if not documents or not dims:
        result["status"] = "cannot_determine"
        result["status_reason"] = ("输入没有可比较的文档或维度：" +
                                   ("documents 为空" if not documents else "dimensions 为空") +
                                   "；只报告缺什么，不编造文档与取值")
    elif hard:
        result["status"] = "partial"
        result["status_reason"] = f"有 {len(hard)} 项未通过：" + "; ".join(hard[:8])
    elif len(synthesis["certainty"]) == 0:
        result["status"] = "partial"
        result["status_reason"] = "整合结论缺确定性层"
    else:
        result["status"] = "success"
        result["status_reason"] = (f"{len(documents)} 篇文档、{len(dims)} 维、{counts['cells']} 格；"
                                   f"reported {counts['reported']} / not_reported {counts['not_reported']}；"
                                   f"证据 exact {counts['exact']}；共识 {len(agreements)} 条、冲突 {len(conflicts)} 条")
    if isinstance(fill, dict) and fill.get("baseline_auto") and result["status"] == "partial":
        result["status_reason"] = ("基线模式：矩阵由关键词抽句生成，关系层（共识/冲突/整合）未做判断；"
                                   "空关系层是预期限制，不是已完成的比较结论。" + result["status_reason"])
    core.save_json(args.out, result)
    core.write_text(Path(args.out).with_name("comparison_report.md"), render_report(result))
    print(json.dumps({"status": result["status"], "cells": counts["cells"], "reported": counts["reported"],
                      "not_reported": counts["not_reported"], "exact": counts["exact"], "failures": len(hard)}, ensure_ascii=False))
    for f in hard[:20]:
        print("FAIL " + f)
    print(f"result={args.out}")
    return 0


def render_report(r):
    L = [f"# 多文档比较报告 {r['case_id']}", "", f"**状态**：{r['status']} — {r['status_reason']}", ""]
    L.append("## 文档")
    L.append("| doc_id | 标题 | 年份 | venue |")
    L.append("|---|---|---|---|")
    for d in r.get("documents", []):
        L.append(f"| {d['doc_id']} | {d['title']} | {d['year']} | {d['venue']} |")
    L.append("")
    L.append("## 维度与可比性")
    L.append("| 维度 | 定义 | 可比性 | 依据 |")
    L.append("|---|---|---|---|")
    for d in r.get("dimensions", []):
        L.append(f"| {d['name']} | {d['definition']} | {d['comparability']} | {d.get('comparability_basis', '')} |")
    L.append("")
    L.append("## 比较矩阵")
    dims = r.get("dimensions", [])
    L.append("| doc_id | " + " | ".join(d["name"] for d in dims) + " |")
    L.append("|---|" + "---|" * len(dims))
    by = {}
    for c in r.get("matrix", []):
        by.setdefault(c["doc_id"], {})[c["dimension_id"]] = c
    for d in r.get("documents", []):
        row = [d["doc_id"]]
        for dim in dims:
            c = by.get(d["doc_id"], {}).get(dim["dimension_id"], {})
            v = c.get("value") if c.get("status") == "reported" else f"[{c.get('status', 'not_reported')}]"
            if c.get("location", {}).get("paragraph_id"):
                v = f"{v} ({c['location']['paragraph_id']})"
            row.append(str(v))
        L.append("| " + " | ".join(row) + " |")
    L.append("")
    L.append("## 共识")
    for a in r.get("agreements", []):
        L.append(f"- {a['statement']}（{', '.join(a['docs'])}，{a['strength']}）")
    L.append("")
    L.append("## 冲突")
    for c in r.get("conflicts", []):
        L.append(f"- **{c['topic']}** [{c['type']}] docs={', '.join(c['docs'])} can_merge={c['can_merge']}")
        L.append(f"  - 处置：{c['resolution']}")
    L.append("")
    L.append("## 整合结论")
    for k, label in (("certainty", "确定性"), ("conditional", "条件性"), ("unresolved", "未决")):
        L.append(f"### {label}")
        for x in r.get("synthesis", {}).get(k, []):
            L.append(f"- {x.get('statement') or x.get('question')}" + (f"（条件：{x.get('condition')}）" if x.get("condition") else ""))
    L.append("")
    L.append("## 检查")
    c = r.get("checks", {})
    L.append(f"- 矩阵：{c.get('matrix_counts')}")
    L.append(f"- 失败项：{len(c.get('failures', []))}")
    for f in c.get("failures", [])[:8]:
        L.append(f"  - {f}")
    return "\n".join(L)


if __name__ == "__main__":
    raise SystemExit(main())
