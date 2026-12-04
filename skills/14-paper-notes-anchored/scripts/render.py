#!/usr/bin/env python3
"""Human-readable renderings: result.md and result.csv."""
from __future__ import annotations

import csv
import io

import common as C


def _anchor(location):
    location = location or {}
    bits = []
    if location.get("section"):
        bits.append(str(location["section"]))
    if location.get("paragraph"):
        bits.append(str(location["paragraph"]))
    page = location.get("page")
    if page not in (None, ""):
        bits.append("p.%s" % page if page != "not_reported" else "p.not_reported")
    if location.get("object"):
        bits.append(str(location["object"]))
    return " · ".join(bits)


def _quote_block(location, indent=""):
    quote = (location or {}).get("quote")
    if not quote:
        return ""
    return "%s> %s\n" % (indent, quote)


def _field_block(title, obj, level=3):
    obj = obj or {}
    text = obj.get("text") or obj.get("summary") or ""
    loc = obj.get("location") or {}
    lines = []
    if title:
        lines += ["%s %s" % ("#" * level, title), ""]
    lines += [text, ""]
    anchor = _anchor(loc)
    if anchor:
        lines.append("- 锚点：`%s`" % anchor)
        lines.append("")
    quote = _quote_block(loc)
    if quote:
        lines.append(quote.rstrip())
        lines.append("")
    return "\n".join(lines)


def render_markdown(result):
    notes = result.get("notes") or {}
    coverage = result.get("coverage") or {}
    out = []
    title = result.get("paper", {}).get("title") or "文献笔记"
    out.append("# 文献笔记｜%s" % title)
    out.append("")
    out.append("- case_id：`%s`" % result.get("case_id", ""))
    out.append("- status：`%s`（%s）" % (result.get("status", ""), result.get("status_reason", "")))
    if result.get("summary"):
        out.append("- 摘要：%s" % result["summary"])
    out.append("")

    out.append("## 1 研究问题")
    out.append("")
    out.append(_field_block("", notes.get("question"), 4))
    out.append("## 2 设计与样本")
    out.append("")
    out.append(_field_block("设计", notes.get("design"), 3))
    sample = notes.get("sample") or {}
    out.append("### 样本")
    out.append("")
    out.append("- n：%s；人群：%s；场景：%s；来源：%s" % (
        sample.get("n", ""), sample.get("population", ""), sample.get("setting", ""),
        sample.get("source", "")))
    out.append("- 锚点：`%s`" % _anchor(sample.get("location")))
    out.append("")
    if (sample.get("location") or {}).get("quote"):
        out.append(_quote_block(sample["location"]).rstrip())
        out.append("")

    out.append("## 3 方法（含条件）")
    out.append("")
    out.append(_field_block("方法摘要", notes.get("methods"), 3))
    methods = notes.get("methods") or {}
    for label, key in (("关键条件", "conditions"), ("测量", "measurements")):
        rows = methods.get(key) or []
        if rows:
            out.append("### %s" % label)
            out.append("")
            for item in rows:
                if isinstance(item, str):
                    item = {"text": item}
                out.append("- %s（`%s`）" % (item.get("text", ""), _anchor(item.get("location"))))
            out.append("")
    stat = methods.get("statistics") or {}
    if stat.get("text"):
        out.append("### 统计")
        out.append("")
        out.append("- %s（`%s`）" % (stat["text"], _anchor(stat.get("location"))))
        out.append("")

    out.append("## 4 关键结果")
    out.append("")
    results = [r for r in notes.get("results") or [] if isinstance(r, dict)]
    if results:
        out.append("| id | 结论 | 数值 | 单位 | 方向 | 锚点 |")
        out.append("|---|---|---|---|---|---|")
        for item in results:
            out.append("| %s | %s | %s | %s | %s | `%s` |" % (
                item.get("id", ""), item.get("claim", ""), item.get("value", ""),
                item.get("unit", ""), item.get("direction", ""), _anchor(item.get("location"))))
        out.append("")
        for item in results:
            quote = (item.get("location") or {}).get("quote")
            if quote:
                out.append("- **%s** `%s`：%s" % (item.get("id", ""), _anchor(item.get("location")), quote))
        out.append("")

    out.append("## 5 结论与强度")
    out.append("")
    conclusion = notes.get("conclusion") or {}
    out.append("- 结论：%s" % conclusion.get("text", ""))
    out.append("- 强度：`%s`%s" % (
        conclusion.get("strength", ""),
        "（范围：%s）" % conclusion["strength_scope"] if conclusion.get("strength_scope") else ""))
    out.append("- 锚点：`%s`" % _anchor(conclusion.get("location")))
    out.append("")
    if (conclusion.get("location") or {}).get("quote"):
        out.append(_quote_block(conclusion["location"]).rstrip())
        out.append("")

    out.append("## 6 问题回答")
    out.append("")
    questions = {q.get("qid"): q.get("text", "") for q in result.get("questions") or []
                 if isinstance(q, dict)}
    answers = [a for a in notes.get("answers") or [] if isinstance(a, dict)]
    if not answers:
        out.append("未提供问题回答。")
        out.append("")
    for item in answers:
        qid = item.get("qid", "")
        out.append("### %s %s" % (qid, questions.get(qid, "")))
        out.append("")
        out.append("- 状态：`%s`" % item.get("status", "answered"))
        out.append("- 回答：%s" % (item.get("answer") or item.get("text") or ""))
        loc = item.get("location") or {}
        anchor = _anchor(loc)
        if anchor:
            out.append("- 锚点：`%s`" % anchor)
        absence = item.get("absence_check")
        if isinstance(absence, dict):
            out.append("- 缺失检查：%s 个检索词在 `%s` 中 0 命中" % (
                len(absence.get("terms") or []), absence.get("scope", "full_text")))
        if loc.get("quote"):
            out.append("")
            out.append(_quote_block(loc).rstrip())
        out.append("")

    out.append("## 7 局限（作者自述 / 复核者识别）")
    out.append("")
    for origin, label in (("author_stated", "作者自述"), ("reviewer_identified", "复核者识别")):
        rows = [l for l in notes.get("limits") or []
                if isinstance(l, dict) and C.norm_key(l.get("origin")) == origin]
        if not rows:
            continue
        out.append("### %s" % label)
        out.append("")
        for item in rows:
            anchor = _anchor(item.get("location"))
            if anchor:
                suffix = "（`%s`）" % anchor
            elif item.get("absence_check"):
                suffix = "（absence_check：%d 个检索词全文均 0 命中）" % len(item["absence_check"].get("terms") or [])
            else:
                suffix = ""
            out.append("- **%s** %s%s" % (item.get("id", ""), item.get("text", ""), suffix))
            if item.get("basis"):
                out.append("  - 依据：%s" % item["basis"])
            if item.get("impact"):
                out.append("  - 影响：%s" % item["impact"])
            quote = (item.get("location") or {}).get("quote")
            if quote:
                out.append("  - 原文：%s" % quote)
        out.append("")

    out.append("## 8 可复用要点")
    out.append("")
    for item in notes.get("reuse") or []:
        if isinstance(item, str):
            out.append("- %s" % item)
            continue
        out.append("- [%s] %s（`%s`）" % (item.get("type", "other"), item.get("item", ""),
                                         _anchor(item.get("location"))))
        if item.get("note"):
            out.append("  - 复用说明：%s" % item["note"])
    out.append("")

    out.append("## 9 章节对齐")
    out.append("")
    out.append("| 章节 | 标题 | 目的 | 要点 | 锚点 |")
    out.append("|---|---|---|---|---|")
    for item in notes.get("structure") or []:
        if not isinstance(item, dict):
            continue
        out.append("| %s | %s | %s | %s | `%s` |" % (
            item.get("section", ""), item.get("heading", ""), item.get("purpose", ""),
            item.get("gist", ""), _anchor(item.get("location"))))
    out.append("")
    unread = notes.get("unread_sections") or []
    if unread:
        out.append("未读章节：")
        for item in unread:
            out.append("- %s：%s" % (item.get("section", ""), item.get("reason", "")))
        out.append("")

    out.append("## 10 冲突（摘要 vs 正文）")
    out.append("")
    conflicts = notes.get("conflicts") or []
    if not conflicts:
        out.append("未发现需要并列记录的冲突。")
        out.append("")
    for item in conflicts:
        out.append("### %s" % item.get("topic", "冲突"))
        out.append("")
        for side, label in (("abstract", "摘要"), ("body", "正文")):
            data = item.get(side) or {}
            out.append("- %s（`%s`）：%s" % (label, _anchor(data.get("location")),
                                            data.get("text") or data.get("sentence", "")))
        out.append("- 状态：`%s`" % item.get("status", "unresolved"))
        if item.get("resolution_basis"):
            out.append("- 处理依据：%s" % item["resolution_basis"])
        out.append("")

    out.append("## 11 图表可读性")
    out.append("")
    tables = notes.get("tables_figures") or []
    if not tables:
        out.append("材料中没有需要单列的图表。")
        out.append("")
    for item in tables:
        out.append("- %s：`%s`（impact=%s）%s" % (
            item.get("id", ""), item.get("readable", ""), item.get("impact", "none"),
            "；" + item["reason"] if item.get("reason") else ""))
    out.append("")

    out.append("## 12 不确定性")
    out.append("")
    for item in notes.get("uncertainty") or []:
        if isinstance(item, str):
            out.append("- %s" % item)
        else:
            why = (item.get("why") or "").rstrip("。；; ")
            out.append("- **%s**：%s。" % (item.get("item", ""), why))
            if item.get("next"):
                out.append("  - 下一步：%s" % item["next"])
    out.append("")

    out.append("## 13 覆盖统计")
    out.append("")
    out.append("- 章节：%s/%s（%.0f%%）" % (
        coverage.get("sections", {}).get("covered", 0),
        coverage.get("sections", {}).get("total", 0),
        100 * coverage.get("sections", {}).get("ratio", 0)))
    out.append("- 结果：%s 条（数值 %s，单位 %s，方向 %s）" % (
        coverage.get("results", {}).get("total", 0),
        coverage.get("results", {}).get("numeric", 0),
        coverage.get("results", {}).get("with_unit", 0),
        coverage.get("results", {}).get("with_direction", 0)))
    out.append("- 证据：%s/%s 条锚点通过逐字校验，去重 %s 条，数字缺失 %s" % (
        coverage.get("evidence", {}).get("verified", 0),
        coverage.get("evidence", {}).get("claims", 0),
        coverage.get("evidence", {}).get("unique_quotes", 0),
        coverage.get("evidence", {}).get("numbers_missing", 0)))
    ans = coverage.get("answers") or {}
    out.append("- 问题：answered %s + not_reported %s = 已处理 %s/%s" % (
        ans.get("answered", 0), ans.get("not_reported", 0),
        ans.get("resolved", 0), ans.get("questions", 0)))
    out.append("")
    return "\n".join(out).replace("\n\n\n", "\n\n")


def render_csv(result):
    notes = result.get("notes") or {}
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["kind", "id", "claim", "value", "unit", "direction",
                     "section", "page", "paragraph", "object", "quote"])
    for item in notes.get("results") or []:
        if not isinstance(item, dict):
            continue
        loc = item.get("location") or {}
        writer.writerow(["result", item.get("id", ""), item.get("claim", ""),
                         item.get("value", ""), item.get("unit", ""), item.get("direction", ""),
                         loc.get("section", ""), loc.get("page", ""), loc.get("paragraph", ""),
                         loc.get("object", ""), loc.get("quote", "")])
    for item in notes.get("limits") or []:
        if not isinstance(item, dict):
            continue
        loc = item.get("location") or {}
        writer.writerow(["limit:" + str(item.get("origin", "")), item.get("id", ""),
                         item.get("text", ""), "", "", "", loc.get("section", ""),
                         loc.get("page", ""), loc.get("paragraph", ""), "", loc.get("quote", "")])
    for item in notes.get("reuse") or []:
        if not isinstance(item, dict):
            continue
        loc = item.get("location") or {}
        writer.writerow(["reuse", item.get("type", ""), item.get("item", ""), "", "", "",
                         loc.get("section", ""), loc.get("page", ""), loc.get("paragraph", ""),
                         "", loc.get("quote", "")])
    for item in notes.get("structure") or []:
        if not isinstance(item, dict):
            continue
        loc = item.get("location") or {}
        writer.writerow(["section", item.get("section", ""), item.get("gist", ""), "", "", "",
                         loc.get("section", ""), loc.get("page", ""), loc.get("paragraph", ""),
                         "", loc.get("quote", "")])
    for item in notes.get("answers") or []:
        if not isinstance(item, dict):
            continue
        loc = item.get("location") or {}
        status = str(item.get("status") or "answered")
        writer.writerow(["answer:" + status, item.get("qid", ""),
                         item.get("answer") or item.get("text") or "", "", "", "",
                         loc.get("section", ""), loc.get("page", ""), loc.get("paragraph", ""),
                         "", loc.get("quote", "")])
    return buffer.getvalue()
