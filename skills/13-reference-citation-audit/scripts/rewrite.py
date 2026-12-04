# -*- coding: utf-8 -*-
"""Produce editable artifacts: fixed manuscript, fixed reference list, report."""
from __future__ import annotations

import re

import common
import formatcheck
import refparse


def _compress(nums):
    nums = sorted(set(nums))
    if not nums:
        return ""
    out = []
    start = prev = nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
            continue
        out.append(str(start) if start == prev else "%d-%d" % (start, prev))
        start = prev = n
    out.append(str(start) if start == prev else "%d-%d" % (start, prev))
    return ",".join(out)


def _merge_adjacent_numeric(text):
    """Merge [1]; [2] / [1], [2] left by separate author-year pieces."""
    pat = re.compile(r"\[([0-9][0-9,\-–\s]*)\]\s*(?:[;；,，、]\s*)?\[([0-9][0-9,\-–\s]*)\]")

    def nums(expr):
        out = []
        for part in re.split(r"[,，]", expr):
            part = part.strip()
            if not part:
                continue
            m = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", part)
            if m:
                a, b = int(m.group(1)), int(m.group(2))
                if a <= b and b - a <= 300:
                    out.extend(range(a, b + 1))
                continue
            if part.isdigit():
                out.append(int(part))
        return out

    def repl(m):
        merged = nums(m.group(1)) + nums(m.group(2))
        return "[%s]" % _compress(merged) if merged else m.group(0)

    prev = None
    while prev != text:
        prev = text
        text = pat.sub(repl, text)
    return text


def _strip_numeric_parens(text):
    """Remove author-year parentheses left around a numeric citation."""
    return re.sub(r"[（(]\s*(\[[0-9][0-9,\-–\s]*\])\s*[）)]", r"\1", text)


def _para_map(cites):
    out = {}
    for c in cites:
        out.setdefault(c["paragraph"], []).append(c)
    return out


def _replace_paragraph(text, items, resolver, unresolved_note=True):
    """items: citations with start/end; resolver(cite) -> replacement or None."""
    out = text
    for c in sorted(items, key=lambda x: x["start"], reverse=True):
        rep = resolver(c)
        if rep is None:
            continue
        if unresolved_note and rep == c["raw"] and c["kind"] in ("numeric", "latex_key"):
            rep = c["raw"] + "<!-- unresolved citation: %s -->" % c["raw"]
        out = out[:c["start"]] + rep + out[c["end"]:]
    return out


def renumber_map_from_citations(cites):
    """old number -> new number, ordered by first appearance."""
    order = []
    for c in cites:
        for n in c.get("numbers", []):
            if n not in order:
                order.append(n)
    return {old: i + 1 for i, old in enumerate(order)}, order


def apply_numeric(mapping, cites_by_para, paras, merge_map=None):
    changed = 0
    out = {}
    merge_map = merge_map or {}

    def _map(n):
        n = merge_map.get(n, n)
        return mapping.get(n, n) if mapping else n

    for para in paras:
        items = cites_by_para.get(para["id"], [])
        if not items:
            out[para["id"]] = para["text"]
            continue

        def resolver(c):
            nonlocal changed
            if c["kind"] not in ("numeric", "footnote", "numeric_superscript"):
                return None
            new = [_map(n) for n in c["numbers"]]
            if new == c["numbers"] and c["raw"].strip() == "[%s]" % _compress(new):
                return None
            changed += 1
            return "[%s]" % _compress(new)

        out[para["id"]] = _strip_numeric_parens(
            _merge_adjacent_numeric(_replace_paragraph(para["text"], items, resolver))
        )
    return out, changed


def to_author_year(cites_by_para, paras, entries):
    by_no = {}
    for e in entries:
        if e.get("ref_no") is not None:
            by_no[e["ref_no"]] = e
    changed = 0
    out = {}
    for para in paras:
        items = cites_by_para.get(para["id"], [])
        if not items:
            out[para["id"]] = para["text"]
            continue

        def resolver(c):
            nonlocal changed
            if c["kind"] not in ("numeric", "numeric_superscript"):
                return None
            parts = []
            for n in c["numbers"]:
                e = by_no.get(n)
                if not e:
                    return None
                surname = common.first_author_surname(e["fields"].get("authors"))
                year = e["fields"].get("year")
                if not surname or not year:
                    return None
                authors = e["fields"].get("authors") or []
                if len(authors) >= 3:
                    label = surname + ("等" if common.has_cjk(surname) else " et al.")
                elif len(authors) == 2:
                    second = common.first_author_surname([authors[1]])
                    label = (surname + " & " + second) if second else surname
                else:
                    label = surname
                parts.append("%s, %s" % (label, year))
            changed += 1
            named = c.get("named")
            if named and named.get("name") and len(parts) == 1:
                return "%s (%s)" % (named["name"].strip(), parts[0].split(", ")[-1])
            return "(" + "; ".join(parts) + ")"

        out[para["id"]] = _replace_paragraph(para["text"], items, resolver)
    return out, changed


def apply_author_year_merge(cites_by_para, paras, merge_year_map):
    """Replace a removed entry's year suffix in author-year citations."""
    changed = 0
    out = {}
    for para in paras:
        items = cites_by_para.get(para["id"], [])
        if not items:
            out[para["id"]] = para["text"]
            continue

        def resolver(c):
            nonlocal changed
            if c.get("kind") != "author_year":
                return None
            old = str(c.get("year") or "")
            new = merge_year_map.get(old)
            if not new or old not in (c.get("raw") or ""):
                return None
            changed += 1
            return c["raw"].replace(old, new)

        out[para["id"]] = _replace_paragraph(para["text"], items, resolver)
    return out, changed


def to_numeric(cites_by_para, paras, entries):
    """Assign numbers by first appearance and replace author-year markers."""
    order = []
    key_to_entry = {}
    base_to_entries = {}
    acronym_to_entry = {}
    for e in entries:
        if e.get("origin", {}).get("ref_no") in ("index", "implicit"):
            e["ref_no"] = None
        surname = common.first_author_surname(e["fields"].get("authors"))
        year = e["fields"].get("year")
        if surname and year:
            key_to_entry[(surname.lower(), year)] = e
            base_to_entries.setdefault((surname.lower(), year[:4]), []).append(e)
        for ac in common.author_acronyms(e["fields"].get("authors")):
            acronym_to_entry.setdefault((ac.lower(), year), e)

    def lookup(c):
        surname = (c.get("surname") or "").lower()
        year = c.get("year") or ""
        e = key_to_entry.get((surname, year))
        if not e:
            e = acronym_to_entry.get((surname, year))
        if e:
            return e
        candidates = base_to_entries.get((surname, year[:4]), [])
        if len(candidates) == 1:
            return candidates[0]
        return None

    # Assign in reading order before rewriting: _replace_paragraph walks each
    # paragraph backwards to keep offsets stable.
    ordered_cites = []
    for para in paras:
        ordered_cites.extend(sorted(cites_by_para.get(para["id"], []), key=lambda x: x["start"]))
    for c in ordered_cites:
        if c.get("kind") != "author_year":
            continue
        e = lookup(c)
        if not e:
            cname = (c.get("surname") or "").strip().lower()
            for cand in entries:
                ename = common.norm_ws((cand["fields"].get("authors") or [""])[0]).lower()
                if ename and cname and (
                        ename == cname or ename.startswith(cname + " ") or cname.startswith(ename + " ")):
                    e = cand
                    break
        if not e:
            continue
        if e.get("ref_no") is None:
            e["ref_no"] = len(order) + 1
            order.append(e["ref_no"])

    # References not cited still need a stable number in a numeric list; put
    # them after the cited entries so citation numbers stay in reading order.
    for e in entries:
        if e.get("ref_no") is None:
            e["ref_no"] = len(order) + 1
            order.append(e["ref_no"])

    changed = 0
    out = {}
    for para in paras:
        items = cites_by_para.get(para["id"], [])
        if not items:
            out[para["id"]] = para["text"]
            continue

        def resolver(c):
            nonlocal changed
            if c["kind"] != "author_year":
                return None
            e = lookup(c)
            if not e:
                cname = (c.get("surname") or "").strip().lower()
                for cand in entries:
                    ename = common.norm_ws((cand["fields"].get("authors") or [""])[0]).lower()
                    if ename and cname and (
                            ename == cname or ename.startswith(cname + " ") or cname.startswith(ename + " ")):
                        e = cand
                        break
            if not e or e.get("ref_no") is None:
                return None
            n = e["ref_no"]
            changed += 1
            if c.get("narrative"):
                prefix = (c.get("authors_text") or c.get("surname") or "").strip()
                return "%s [%d]" % (prefix, n) if prefix else "[%d]" % n
            return "[%d]" % n

        out[para["id"]] = _strip_numeric_parens(
            _merge_adjacent_numeric(_replace_paragraph(para["text"], items, resolver))
        )

    for e in entries:
        if e.get("ref_no") is None:
            e["ref_no"] = len(order) + 1
            order.append(e["ref_no"])
    return out, changed, order

def render_manuscript(paras, texts):
    parts = []
    for p in paras:
        text = texts.get(p["id"], p["text"])
        if p["kind"] == "heading":
            parts.append(text)
        else:
            parts.append(text)
    return "\n\n".join(parts).strip() + "\n"


def build_report(result, entries, meta):
    s = result.get("summary_detail", {})
    issues = result.get("issues", [])
    lines = ["# 参考文献审查报告", ""]
    lines.append("- 案例：`%s`" % result.get("case_id", "unknown"))
    lines.append("- 状态：`%s`" % result.get("status", ""))
    lines.append("- 引用体例：%s" % s.get("style", {}).get("label", "未确定"))
    lines.append("- 正文段落：%d；引用标记：%d；文献条目：%d" % (
        s.get("counts", {}).get("paragraphs", 0),
        s.get("counts", {}).get("citation_instances", 0),
        s.get("counts", {}).get("references", 0)))
    c = s.get("counts", {}).get("issues", {})
    lines.append("- 问题：critical %d / major %d / minor %d / info %d" % (
        c.get("critical", 0), c.get("major", 0), c.get("minor", 0), c.get("info", 0)))
    lines.append("")
    lines.append("## 1. 问题清单")
    lines.append("")
    if not issues:
        lines.append("未发现可定位的问题。")
    else:
        lines.append("| ID | 严重度 | 类型 | 位置 | 问题 | 修正建议 |")
        lines.append("|---|---|---|---|---|---|")
        for it in issues[:300]:
            loc = it.get("location", {})
            where = loc.get("paragraph") or ("条目 %s" % loc.get("ref_no") if loc.get("ref_no") is not None else "-")
            fix_text = it.get("fix", "")
            if it.get("type") == "numbering_order":
                fix_text = ("按正文首次出现顺序重排；同号/缺号先处理后，"
                            "完整建议映射以 renumber_map.json 为准。")
            lines.append("| %s | %s | %s | %s | %s | %s |" % (
                it.get("id", ""), it.get("severity", ""), it.get("type", ""), where,
                _cell(it.get("problem", "")), _cell(fix_text)))
        if len(issues) > 300:
            lines.append("")
            lines.append("仅列出前 300 条；完整清单见 `result.json`。")
    lines.append("")
    lines.append("## 2. 文献条目概览")
    lines.append("")
    lines.append("| 编号 | 类型 | 首作者 | 年份 | 题名 | 解析置信度 |")
    lines.append("|---|---|---|---|---|---|")
    for e in entries[:200]:
        f = e.get("fields", {})
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            e.get("ref_no") if e.get("ref_no") is not None else "-",
            refparse.TYPE_LABEL.get(e.get("type"), e.get("type")),
            _cell(common.first_author_surname(f.get("authors")) or "-"),
            f.get("year") or "-",
            _cell(common.short(f.get("title", ""), 60) or "-"),
            e.get("parse_confidence", ""),
        ))
    if len(entries) > 200:
        lines.append("")
        lines.append("仅列出前 200 条。")
    lines.append("")
    lines.append("## 3. 不确定性与限制")
    lines.append("")
    unc = result.get("uncertainty", [])
    if not unc:
        lines.append("无。")
    else:
        for u in unc:
            lines.append("- **%s**：%s（下一步：%s）" % (
                u.get("item", ""), u.get("why", ""), u.get("next", "")))
    lines.append("")
    lines.append("## 4. 改动记录")
    lines.append("")
    for ch in result.get("change_log", []):
        lines.append("- `%s` %s：%s" % (ch.get("action", ""), ch.get("target", ""), ch.get("detail", "")))
    lines.append("")
    return "\n".join(lines)


def _cell(text):
    return common.norm_ws(text).replace("|", "\\|")[:300]


def build_artifacts(out_dir, paras, cites, entries, style, target_style,
                    renumber=False, renumber_ok=True, merge_removed=None,
                    merge_map=None, merge_year_map=None):
    """Write manuscript_fixed.md / references_fixed.txt / renumber_map.json.

    Returns (artifacts, change_log, uncertainty).
    """
    import os

    artifacts = []
    changes = []
    uncertainty = []
    cites_by_para = _para_map(cites)
    merge_map = merge_map or {}
    merge_year_map = merge_year_map or {}

    mapping = None
    proposed, _order = renumber_map_from_citations(cites) if style == "numeric" else ({}, [])
    known_numbers = {e.get("ref_no") for e in entries}
    proposed = {k: v for k, v in proposed.items() if k in known_numbers}
    if style == "numeric" and renumber:
        unmapped = [n for n in proposed if n not in {e.get("ref_no") for e in entries}]
        if not renumber_ok or unmapped:
            uncertainty.append({
                "item": "renumber",
                "why": "存在缺失编号或同号条目，自动重排会改变引用语义，未应用；仅输出建议映射",
                "next": "先补条目/合并同号，再运行 --renumber always",
            })
        else:
            mapping = proposed

    effective_mapping = mapping
    if style == "numeric" and merge_removed:
        refs = sorted(e.get("ref_no") for e in entries if e.get("ref_no") is not None)
        if refs:
            effective_mapping = {r: i + 1 for i, r in enumerate(refs)}
            changes_note = "合并重复条目后压缩编号"
        else:
            changes_note = ""
    else:
        changes_note = ""

    if style == "numeric" and (proposed or (merge_removed and effective_mapping)):
        applied_map = effective_mapping if merge_removed else mapping
        common.dump_json(os.path.join(out_dir, "renumber_map.json"), {
            "applied": bool(applied_map),
            "style": style,
            "by_number": {str(k): v for k, v in applied_map.items()} if applied_map else {},
            "proposed_by_number": {str(k): v for k, v in proposed.items()},
            "note": "按正文首次出现顺序重排；未引用条目排在已引用条目之后。",
        }, indent=2)
        artifacts.append({"path": "renumber_map.json", "kind": "mapping", "format": "json"})
        if applied_map:
            changes.append({
                "action": "renumber",
                "target": "citations",
                "detail": "按首次出现顺序重排 %d 个编号" % len(applied_map),
            })

    needs_citation_norm = any(
        c.get("kind") in ("numeric", "footnote", "numeric_superscript") and
        c.get("raw", "").strip() != "[%s]" % _compress(c.get("numbers") or [])
        for c in cites
    )
    needs_citation_norm = needs_citation_norm or any(
        re.search(r"\[[0-9][^\]]*\]\s*(?:[;；,，、]\s*)?\[[0-9]", p.get("text", ""))
        for p in paras
    )
    if style == "author_year" and merge_year_map and target_style in ("apa", "apa7"):
        texts, changed = apply_author_year_merge(cites_by_para, paras, merge_year_map)
        changes.append({"action": "replace_citations", "target": "manuscript_fixed.md",
                        "detail": "合并重复条目后改写 %d 处著者-年份引用" % changed})
    elif style == "numeric" and target_style in ("apa", "apa7"):
        texts, changed = to_author_year(cites_by_para, paras, entries)
        changes.append({"action": "convert_style", "target": "manuscript_fixed.md",
                        "detail": "顺序编码制 → 著者-出版年，改写 %d 处" % changed})
    elif style == "numeric" and (effective_mapping or merge_map or needs_citation_norm or
                                 any(c.get("was_latex") for c in cites)):
        texts, changed = apply_numeric(effective_mapping or {}, cites_by_para, paras, merge_map)
        detail = "改写 %d 处引用标记" % changed
        if merge_map:
            detail += "；重复条目编号映射 %s" % ", ".join(
                "%s→%s" % (k, v) for k, v in sorted(merge_map.items()))
        if changes_note:
            detail += "；" + changes_note
        changes.append({"action": "replace_citations", "target": "manuscript_fixed.md",
                        "detail": detail})
    elif style == "footnote" and target_style == "gb7714":
        texts, changed = apply_numeric({}, cites_by_para, paras, {})
        changes.append({"action": "convert_style", "target": "manuscript_fixed.md",
                        "detail": "脚注标记 → 顺序编码，改写 %d 处" % changed})
    elif style == "author_year" and target_style == "gb7714":
        texts, changed, _ = to_numeric(cites_by_para, paras, entries)
        changes.append({"action": "convert_style", "target": "manuscript_fixed.md",
                        "detail": "著者-出版年 → 顺序编码制，改写 %d 处" % changed})
    else:
        texts = {p["id"]: p["text"] for p in paras}
        changes.append({"action": "keep_citations", "target": "manuscript_fixed.md",
                        "detail": "引用体例不变，仅输出可编辑正文"})

    manuscript = render_manuscript(paras, texts)
    common.write_text(os.path.join(out_dir, "manuscript_fixed.md"), manuscript)
    artifacts.append({"path": "manuscript_fixed.md", "kind": "manuscript", "format": "md"})

    # Reference list order: preserve the manuscript's numbers unless a full
    # renumber was applied; otherwise the list and the citations would diverge.
    if style == "numeric" and effective_mapping:
        ordered = sorted(entries, key=lambda e: (effective_mapping.get(e.get("ref_no"), 10 ** 6), e.get("ref_no") or 0))
        numbers = {id(e): effective_mapping.get(e.get("ref_no")) for e in ordered}
    elif target_style == "gb7714":
        ordered = sorted(entries, key=lambda e: (e.get("ref_no") is None, e.get("ref_no") or 0))
        numbers = {id(e): e.get("ref_no") for e in ordered}
    else:
        ordered = sorted(entries, key=lambda e: (
            common.first_author_surname(e["fields"].get("authors")).lower() or "zzz",
            e["fields"].get("year") or "9999",
        ))
        numbers = None
    refs_text = formatcheck.build_reference_list(ordered, target_style, numbers)
    common.write_text(os.path.join(out_dir, "references_fixed.txt"), refs_text)
    artifacts.append({"path": "references_fixed.txt", "kind": "reference_list", "format": "txt"})
    changes.append({"action": "format_references", "target": "references_fixed.txt",
                    "detail": "按 %s 输出 %d 条；字段缺失的条目保留原文" % (target_style, len(ordered))})
    if merge_removed:
        changes.append({"action": "merge_duplicates", "target": "references_fixed.txt",
                        "detail": "合并 %d 条重复著录" % len(merge_removed)})
    return artifacts, changes, uncertainty
