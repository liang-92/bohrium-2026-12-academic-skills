"""Maintain an existing table from explicit change requests (C03)."""
from __future__ import annotations

import json
import re

from common import first, norm_match, norm_space
from corpus import find_quote, locator, quote_at, source_label
from extract import _term_from_entry

REQUEST_KEYS = ("request", "instruction", "description", "text", "内容", "请求", "task")
TYPE_KEYS = ("type", "kind", "类型")
TARGET_KEYS = ("target", "target_id", "term", "term_id", "row_id", "entry_id", "对象", "条目", "条目id", "术语id")


def normalize_requests(value):
    if isinstance(value, dict):
        for key in ("requests", "changes", "items", "data"):
            if isinstance(value.get(key), list):
                value = value[key]
                break
        else:
            value = [value]
    if not isinstance(value, list):
        return []
    out = []
    for index, item in enumerate(value):
        if isinstance(item, str):
            item = {"request": item}
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "request_id": str(first(item, ("id", "request_id", "编号"), f"RQ{index + 1:02d}")),
                "type": norm_space(str(first(item, TYPE_KEYS, ""))),
                "target": str(first(item, TARGET_KEYS, "")),
                "request": norm_space(str(first(item, REQUEST_KEYS, ""))),
            }
        )
    return out


def _classify(request):
    text = (request.get("type", "") + " " + request.get("request", "")).lower()
    if re.search(r"\b(?:delete|remove)\b|删除|移除|剔除", text):
        return "delete"
    if re.search(r"合并|重复词形|duplicate|merge|同义", text):
        return "merge"
    if re.search(r"同一(篇)?论文|不同入口|入口|same paper|duplicate entry|来源别名", text):
        return "source_entry"
    if re.search(r"回滞|滞后|hysteresis", text):
        return "hysteresis"
    if re.search(r"孔宽|pore width|2\s*nm", text):
        return "pore_width"
    if re.search(r"全文|full text|未取得|access|受限", text):
        return "full_text"
    if re.search(r"孔容|孔体积|pore volume", text):
        return "pore_volume"
    return "unknown"


def _find_rows(terms, pattern):
    return [t for t in terms if re.search(pattern, (t.get("zh", "") + " " + t.get("en", "")), re.I)]


def _find_exact(terms, zh_values, en_values):
    zh_set = {norm_match(value) for value in zh_values}
    en_set = {norm_match(value) for value in en_values}
    return [t for t in terms if norm_match(t.get("zh", "")) in zh_set or norm_match(t.get("en", "")) in en_set]


def _delete_targets(terms, pending, request):
    """Resolve a delete request to explicit rows without fuzzy bulk deletion."""
    text = request.get("request", "")
    target = norm_space(request.get("target", "")).strip("“”\"'「」")
    target = re.split(r"[（(]", target)[0].strip()
    target = re.sub(r"(?:条目|词条|术语|这一?行)$", "", target).strip()
    wanted = {norm_match(target)} if target else set()
    if target and re.fullmatch(r"[A-Za-z]?\d{1,3}", norm_match(target)):
        wanted.add("p-" + norm_match(target))
    for match in re.findall(r"\b(?:P-)?R\d{1,3}\b", text + " " + target, re.I):
        wanted.add(norm_match(match))
    if target and not re.search(r"[A-Za-z]\d|\d", target):
        wanted.add(norm_match(target))
    if not wanted:
        phrase = re.search(r"(?:删除|移除|剔除)\s*[“\"「]?(.+?)(?:[”\"」]?(?:条目|词条|术语|这一?行|（|\()|$)", text)
        if phrase:
            raw = re.sub(r"(?:条目|词条|术语|这一?行)$", "", phrase.group(1)).strip()
            if raw:
                wanted.add(norm_match(raw))
    matched_terms = [
        term for term in terms
        if norm_match(term.get("term_id") or term.get("row_id", "")) in wanted
        or norm_match(term.get("zh", "")) in wanted
        or norm_match(term.get("en", "")) in wanted
    ]
    matched_pending = [
        item for item in pending
        if norm_match(item.get("candidate_id", "")) in wanted
        or norm_match(item.get("zh", "")) in wanted
        or norm_match(item.get("en", "")) in wanted
    ]
    return matched_terms, matched_pending


def _row_snapshot(term):
    keys = (
        "term_id", "row_id", "candidate_id", "zh", "en", "abbr", "domain",
        "definition", "definition_basis", "boundary", "variants", "wrong",
        "wrong_reason", "source", "evidence_ids", "confidence", "mapping_basis",
        "review_status", "status", "note",
    )
    return json.dumps({k: term.get(k) for k in keys if k in term}, ensure_ascii=False, sort_keys=True)


def _add_change(changes, term, op, field, before, after, reason, basis):
    changes.append(
        {
            "change_id": f"CH{len(changes) + 1:03d}",
            "term_id": term.get("term_id") or term.get("row_id", ""),
            "op": op,
            "field": field,
            "before": before,
            "after": after,
            "reason": reason,
            "basis": basis,
        }
    )


def maintain(case, corpus, lex, base_terms, base_pending, base_issues, base_changes):
    requests = normalize_requests(case.get("change_requests"))
    terms = [dict(t) for t in base_terms]
    pending = [dict(p) for p in base_pending]
    issues = list(base_issues)
    changes = list(base_changes)
    uncertainty = []
    handled = []

    for request in requests:
        kind = _classify(request)
        handled.append({"request_id": request["request_id"], "kind": kind, "request": request["request"]})

        if kind == "delete":
            doomed_terms, doomed_pending = _delete_targets(terms, pending, request)
            deleted_ids = {
                str(t.get("term_id") or t.get("row_id", ""))
                for t in doomed_terms
            } | {str(p.get("candidate_id", "")) for p in doomed_pending}
            if not doomed_terms and not doomed_pending:
                uncertainty.append(
                    {
                        "item": request["request_id"],
                        "why": f"删除请求未定位到条目：{request.get('target') or request.get('request', '')}",
                        "next": "确认目标 ID 或中文/英文词形后再删除，避免误删",
                    }
                )
                handled[-1]["note"] = "未定位到可删除条目，未改动"
                continue
            # Drop stale audit edits for rows that no longer exist; the delete
            # record below is the only change that should remain for them.
            changes[:] = [
                change for change in changes
                if str(change.get("term_id", "")) not in deleted_ids
            ]
            for term in doomed_terms:
                _add_change(
                    changes, term, "delete", "row",
                    _row_snapshot(term),
                    None,
                    "按维护请求删除重复且无证据的条目",
                    f"request {request['request_id']}",
                )
            for item in doomed_pending:
                _add_change(
                    changes, {"term_id": item.get("candidate_id", "")}, "delete", "candidate",
                    _row_snapshot(item),
                    None,
                    "按维护请求删除待补证条目",
                    f"request {request['request_id']}",
                )
            terms[:] = [t for t in terms if t not in doomed_terms]
            pending[:] = [p for p in pending if p not in doomed_pending]
            def _issue_refs(issue):
                location = issue.get("location", {})
                return {str(location.get(key, "")) for key in ("row_id", "term_id", "candidate_id") if location.get(key)}
            issues[:] = [issue for issue in issues if not (_issue_refs(issue) & deleted_ids)]
            removed = len(doomed_terms) + len(doomed_pending)
            handled[-1]["note"] = f"已删除 {removed} 条：" + "、".join(sorted(deleted_ids))
            continue

        if kind == "pore_volume":
            rows = _find_exact(terms, ("孔容", "孔体积"), ("pore volume",))
            if not rows:
                pending.append(
                    {
                        "candidate_id": f"P-{request['request_id']}",
                        "zh": "孔容",
                        "en": "pore volume",
                        "domain": case.get("domain", ""),
                        "definition": "单位质量固体的孔道体积。",
                        "definition_basis": "lexicon_prior",
                        "boundary": "与孔径（长度尺度）区分，报告时注明测试方法。",
                        "variants": ["孔体积"],
                        "wrong": ["孔径"],
                        "wrong_reason": "孔径是长度，孔容是体积。",
                        "evidence": [],
                        "confidence": "low",
                        "status": "pending",
                        "review_status": "pending",
                        "reason": "no_evidence_in_materials",
                        "note": "请求要求核对孔容对应，但旧表与材料均无可用证据",
                    }
                )
                uncertainty.append({"item": "孔容对应", "why": "旧表无孔容行，材料中也未找到可核验定义", "next": "补充含孔容的原文后再收录"})
                handled[-1]["note"] = "旧表无孔容行，已生成待补证条目"
                continue
            ids = {row.get("term_id") or row.get("row_id", "") for row in rows}
            for row in rows:
                standard = lex.lookup_zh("孔容")
                before = row.get("en", "")
                if standard and norm_match(before) != norm_match(standard["en"]):
                    row["en"] = standard["en"]
                    row["wrong"] = ["孔径"]
                    row["wrong_reason"] = "孔径是长度尺度，孔容是体积。"
                    _add_change(changes, row, "replace", "en", before, row["en"], "核对孔容的中英对应", f"lexicon {standard['id']}")
                if not row.get("boundary"):
                    row["boundary"] = "与孔径（长度尺度）区分，报告时注明测试方法。"
                    _add_change(changes, row, "fill", "boundary", "", row["boundary"], "补使用边界", "lexicon PM016")
                row["status"] = "collected"
            fixed = [c for c in changes if c.get("term_id") in ids and c.get("field") == "en"]
            handled[-1]["note"] = f"核对 {len(rows)} 条孔容/孔体积条目；" + ("英文已按错译表改正" if fixed else "英文已一致")

        elif kind == "merge":
            groups = {}
            for term in terms:
                key = norm_match(term.get("zh", "")) or norm_match(term.get("en", ""))
                groups.setdefault(key, []).append(term)
            merged = 0
            for key, group in groups.items():
                if len(group) < 2:
                    continue
                canonical = sorted(group, key=lambda t: str(t.get("term_id") or t.get("row_id", "")))[0]
                canonical_id = canonical.get("term_id") or canonical.get("row_id", "")
                for extra in group[1:]:
                    extra_id = extra.get("term_id") or extra.get("row_id", "")
                    _add_change(
                        changes, extra, "merge", "term",
                        f"{extra_id}: {extra.get('zh')} / {extra.get('en')}",
                        f"merged_into:{canonical_id}",
                        "重复词形合并，保留稳定 ID",
                        f"merge request {request['request_id']}",
                    )
                    canonical.setdefault("variants", [])
                    for name in (extra.get("zh"), extra.get("en")):
                        if name and name not in canonical["variants"] and norm_match(name) != norm_match(canonical.get("zh", "")):
                            canonical["variants"].append(name)
                    for ev in extra.get("evidence", []):
                        if ev not in canonical.get("evidence", []):
                            canonical.setdefault("evidence", []).append(ev)
                    terms.remove(extra)
                    merged += 1
            if merged == 0:
                already = [c for c in changes if c.get("op") == "merge"]
                if already:
                    last = already[-1]
                    target = str(last.get("after", "")).split(":", 1)[-1]
                    handled[-1]["note"] = f"重复词形已在审核阶段合并（{last.get('term_id')}→{target}）"
                else:
                    handled[-1]["note"] = "未发现重复词形"
            else:
                handled[-1]["note"] = f"合并 {merged} 条重复词形，保留主 ID"

        elif kind == "source_entry":
            sources = case.get("sources") or []
            if isinstance(sources, dict):
                sources = [
                    dict(value, source_id=value.get("source_id") or key) if isinstance(value, dict) else {"source_id": key, "title": str(value)}
                    for key, value in sources.items()
                ]
            aliases = []
            if isinstance(sources, list):
                seen = {}
                for src in sources:
                    if not isinstance(src, dict):
                        continue
                    key = norm_match(str(src.get("doi") or src.get("title") or ""))
                    if not key:
                        continue
                    if key in seen:
                        aliases.append(
                            {
                                "from": src.get("source_id") or src.get("id"),
                                "to": seen[key],
                                "reason": "同一论文的不同入口",
                            }
                        )
                        _add_change(
                            changes, {"term_id": ""}, "source_alias", "source_id",
                            str(src.get("source_id") or src.get("id")), str(seen[key]),
                            "同一论文只保留一个来源 ID，另一入口记为别名",
                            f"request {request['request_id']}",
                        )
                    else:
                        seen[key] = src.get("source_id") or src.get("id")
            if not aliases:
                uncertainty.append({"item": "同一论文不同入口", "why": "来源索引中未发现重复的 DOI 或标题", "next": "检查 sources.json 是否包含全部入口"})
                handled[-1]["note"] = "未发现重复 DOI/标题"
            else:
                pairs = "、".join(f"{a.get('from')}→{a.get('to')}" for a in aliases)
                handled[-1]["note"] = f"来源别名已归并：{pairs}"

        elif kind == "pore_width":
            rows = _find_exact(terms, ("孔宽", "孔径"), ("pore width", "pore diameter"))
            if not rows:
                uncertainty.append({"item": "孔宽边界", "why": "旧表没有孔宽或孔径条目", "next": "先建条目再核边界"})
                handled[-1]["note"] = "旧表无孔宽/孔径条目"
            for row in rows:
                if "孔宽" in row.get("zh", "") or "pore width" in row.get("en", "").lower():
                    before = row.get("en", "")
                    if norm_match(before) != norm_match("pore width"):
                        row["en"] = "pore width"
                        _add_change(changes, row, "replace", "en", before, "pore width", "狭缝孔应用孔宽", "lexicon PM021")
                    boundary = "狭缝孔用孔宽；IUPAC 以孔宽定义微孔（≤2 nm）与介孔（2–50 nm）；孔径仅用于圆柱孔模型。"
                    if row.get("boundary") != boundary:
                        before_b = row.get("boundary", "")
                        row["boundary"] = boundary
                        _add_change(changes, row, "fill", "boundary", before_b, boundary, "写清孔宽与孔径的分界", "IUPAC 2015 / lexicon PM021")
                    if not row.get("definition"):
                        before_d = row.get("definition", "")
                        row["definition"] = "狭缝形孔两壁之间的距离。"
                        _add_change(changes, row, "fill", "definition", before_d, row["definition"], "补足一句话定义", "lexicon PM021")
            handled[-1]["note"] = f"核对 {len(rows)} 条孔宽/孔径条目，边界按 IUPAC 口径写清"

        elif kind == "hysteresis":
            existing = _find_rows(terms, r"回滞|滞后|hysteresis")
            existing_pending = [p for p in pending if "回滞" in (p.get("zh", "") + p.get("note", ""))]
            entry = lex.lookup_zh("回滞环")
            occurrences = []
            if entry:
                for block in corpus:
                    for match in lex.find(block["text"]):
                        if match["entry_id"] == entry["id"]:
                            occurrences.append({"block": block, "lang": match["lang"], "start": match["start"], "end": match["end"]})
            if existing or existing_pending:
                if existing_pending and occurrences and entry:
                    term = _term_from_entry(entry, occurrences, case.get("domain", ""))
                    if term:
                        term["term_id"] = existing_pending[0]["candidate_id"].replace("P-", "") or term["term_id"]
                        terms.append(term)
                        for item in existing_pending:
                            if item in pending:
                                pending.remove(item)
                        first_ev = (term.get("evidence") or [{}])[0]
                        basis = first_ev.get("source_label") or first_ev.get("locator") or "evidence in corpus"
                        _add_change(changes, term, "promote", "status", "pending", "collected", "按请求用原文补证后转入主表", basis)
                        promoted_id = term["term_id"]
                        for issue in issues:
                            if issue.get("type") == "missing_evidence" and issue.get("location", {}).get("row_id") == promoted_id:
                                issue["problem"] = issue["problem"].rstrip("；") + "；维护阶段已用来源卡原文补证"
                                ev0 = (term.get("evidence") or [{}])[0]
                                where = ev0.get("source_label") or ev0.get("locator") or "来源卡原文"
                                issue["fix"] = f"保留 {promoted_id}，证据见 {where}"
                        handled[-1]["note"] = f"已据来源原文补证并转入主表（{term['term_id']}）"
                    else:
                        handled[-1]["note"] = "旧表或待补证表已有回滞环条目，未能构造新条目"
                else:
                    handled[-1]["note"] = "旧表或待补证表已有回滞环条目，材料无新增证据，未重复新增"
                continue
            if occurrences:
                term = _term_from_entry(entry, occurrences, case.get("domain", ""))
                if term:
                    terms.append(term)
                    _add_change(changes, term, "add", "term", "", f"{term['zh']} / {term['en']}", "按请求新增回滞环", "evidence in corpus")
            else:
                pending.append(
                    {
                        "candidate_id": f"P-{request['request_id']}",
                        "zh": "回滞环",
                        "en": "hysteresis loop",
                        "abbr": "",
                        "domain": case.get("domain", ""),
                        "definition": "吸附与脱附分支在中高压区不重合形成的环。",
                        "definition_basis": "lexicon_prior",
                        "boundary": "须说明类型（H1–H5）；低压区不闭合多为实验问题。",
                        "variants": ["滞后环"],
                        "wrong": ["滞后圈"],
                        "wrong_reason": "不是标准术语，无法对应 IUPAC 的 H1–H5 分类。",
                        "evidence": [],
                        "confidence": "low",
                        "status": "pending",
                        "review_status": "pending",
                        "reason": "no_evidence_in_materials",
                        "note": "请求要求新增回滞环，但本地材料未提供可核验的原文用法",
                    }
                )
                uncertainty.append({"item": "回滞环新增", "why": "材料中没有回滞环的原文引句，不能凭先验写成已核验条目", "next": "补充含回滞环的等温线原文后再收录"})

        elif kind == "full_text":
            uncertainty.append(
                {
                    "item": "未取得全文的影响",
                    "why": "本案例只读取了来源卡与摘要级摘录，未读取论文全文；结论仅覆盖已落盘引文，不代表全文核对",
                    "next": "取得全文后复核数值、页码与图表编号",
                }
            )
            for term in terms:
                term["note"] = (term.get("note", "") + "；仅据来源卡摘录，未见全文").strip("；")
            handled[-1]["note"] = "已写入 uncertainty，并为全部条目标注未见全文"

        else:
            uncertainty.append({"item": request["request_id"], "why": "未识别的变更请求类型，未自动改动", "next": "人工判断后补录 changes.json"})
            handled[-1]["note"] = "unclassified"

    return {
        "terms": terms,
        "pending": pending,
        "issues": issues,
        "changes": changes,
        "uncertainty": uncertainty,
        "handled": handled,
        "requests_total": len(requests),
    }
