"""Orchestrate one case run and write the full output contract."""
from __future__ import annotations

import os
import re
import shutil
import time

import audit as audit_mod
import maintain as maintain_mod
from common import dump_json, load_json, norm_match, norm_space, now_iso, sha256_file, write_csv
from corpus import build_corpus, locator, source_label
from extract import build_terms, discover_pairs, verify_term_quotes
from lexicon import default_lexicon_path, load_lexicon
from locate import load_case
from audit import load_misconceptions

TERM_FIELDS = [
    "term_id", "zh", "en", "abbr", "domain", "definition", "definition_basis",
    "boundary", "variants", "wrong", "wrong_reason", "evidence_ids", "source",
    "confidence", "mapping_basis", "review_status", "status", "note",
]


def _term_id(item):
    return str(item.get("term_id") or item.get("candidate_id") or item.get("row_id") or "")


def _evidence_records(terms, pending):
    index = {}
    order = []
    for collection, is_term in ((terms, True), (pending, False)):
        for item in collection:
            cleaned = []
            for ev in item.get("evidence", []) or []:
                if ev.get("quote_verified") is False:
                    continue
                block = ev.get("block")
                quote = norm_space(ev.get("quote", ""))
                if block is not None:
                    key = (block.get("source_id", ""), norm_match(quote))
                else:
                    key = (ev.get("source_id", ""), norm_match(quote))
                record = index.get(key)
                if record is None:
                    record = {
                        "evidence_id": f"E{len(order) + 1:04d}",
                        "term_ids": [],
                        "source_id": block.get("source_id", "") if block else ev.get("source_id", ""),
                        "source_title": block.get("title", "") if block else ev.get("source_title", ""),
                        "file": block.get("file", "") if block else ev.get("file", ""),
                        "page": block.get("page", "") if block else ev.get("page", ""),
                        "section": block.get("section", "") if block else ev.get("section", ""),
                        "para": block.get("para", "") if block else ev.get("para", ""),
                        "locator": ev.get("locator") or (locator(block) if block else ""),
                        "quote": quote,
                        "kind": "usage",
                        "read_scope": "source-card 摘录" if "source-card" in str(block.get("file", "")) else "材料正文",
                    }
                    index[key] = record
                    order.append(record)
                if is_term:
                    tid = _term_id(item)
                    if tid and tid not in record["term_ids"]:
                        record["term_ids"].append(tid)
                else:
                    cid = item.get("candidate_id", "")
                    if cid:
                        record.setdefault("candidate_ids", [])
                        if cid not in record["candidate_ids"]:
                            record["candidate_ids"].append(cid)
                cleaned.append(
                    {
                        "evidence_id": record["evidence_id"],
                        "quote": quote,
                        "locator": record["locator"],
                        "source_label": source_label(block) if block else ev.get("source_label", ""),
                    }
                )
            item["evidence"] = cleaned
            item["evidence_ids"] = [e["evidence_id"] for e in cleaned]
            if not item.get("source") and cleaned:
                item["source"] = cleaned[0]["source_label"]
    return order


def _normalize_terms(terms):
    out = []
    for item in terms:
        term = {
            "term_id": _term_id(item),
            "zh": norm_space(item.get("zh", "")),
            "en": norm_space(item.get("en", "")),
            "abbr": norm_space(item.get("abbr", "")),
            "domain": norm_space(item.get("domain", "")),
            "definition": norm_space(item.get("definition", "")),
            "definition_basis": item.get("definition_basis", "lexicon_prior"),
            "boundary": norm_space(item.get("boundary", "")),
            "variants": item.get("variants", []),
            "wrong": item.get("wrong", []),
            "wrong_reason": norm_space(item.get("wrong_reason", "")),
            "evidence": item.get("evidence", []),
            "evidence_ids": item.get("evidence_ids", []),
            "source": item.get("source", ""),
            "confidence": item.get("confidence", "medium"),
            "mapping_basis": item.get("mapping_basis", ""),
            "review_status": item.get("review_status", "unreviewed"),
            "status": item.get("status", "collected"),
            "note": norm_space(item.get("note", "")),
        }
        if not term["zh"] or not term["en"]:
            continue
        out.append(term)
    return out


def _normalize_pending(items):
    out = []
    for item in items:
        out.append(
            {
                "candidate_id": item.get("candidate_id") or item.get("row_id") or f"P{len(out) + 1:03d}",
                "zh": norm_space(item.get("zh", "")),
                "en": norm_space(item.get("en", "")),
                "abbr": norm_space(item.get("abbr", "")),
                "domain": norm_space(item.get("domain", "")),
                "definition": norm_space(item.get("definition", "")),
                "boundary": norm_space(item.get("boundary", "")),
                "variants": item.get("variants", []),
                "wrong": item.get("wrong", []),
                "wrong_reason": norm_space(item.get("wrong_reason", "")),
                "evidence": item.get("evidence", []),
                "evidence_ids": item.get("evidence_ids", []),
                "source": item.get("source", ""),
                "confidence": item.get("confidence", "low"),
                "status": "pending",
                "reason": item.get("reason", "not_reported"),
                "note": norm_space(item.get("note", "")),
            }
        )
    return out


def _apply_source_aliases(sources, changes, evidence=None):
    """同一论文的多个入口只保留规范来源；别名记在规范来源的 aliases 字段。"""
    alias_map = {}
    for change in changes:
        if change.get("op") == "source_alias" and change.get("before") and change.get("after"):
            alias_map[str(change["before"])] = str(change["after"])
    if not alias_map:
        return sources
    by_id = {item["source_id"]: item for item in sources}
    kept = []
    for item in sources:
        sid = item["source_id"]
        canonical = alias_map.get(sid)
        seen_ids = {sid}
        while canonical in alias_map and canonical not in seen_ids:
            seen_ids.add(canonical)
            canonical = alias_map[canonical]
        if not canonical or canonical == sid:
            kept.append(item)
            continue
        target = by_id.get(canonical)
        if target is None:
            kept.append(item)
            continue
        aliases = target.setdefault("aliases", [])
        if sid not in aliases:
            aliases.append(sid)
        note = target.get("note", "")
        extra = f"同一论文的另一入口 {sid} 已归并到 {canonical}"
        target["note"] = f"{note}；{extra}" if note else extra
        if evidence:
            for record in evidence:
                if str(record.get("source_id")) == sid:
                    record["source_id"] = canonical
                    record["source_title"] = target.get("title", record.get("source_title", ""))
                    enote = record.get("note", "")
                    eextra = f"来源入口 {sid} 已归并到 {canonical}"
                    record["note"] = f"{enote}；{eextra}" if enote else eextra
    return kept


def _sources(case, corpus):
    declared = case.get("sources") or []
    out = []
    seen = set()
    if isinstance(declared, dict):
        declared = [
            dict(value, source_id=value.get("source_id") or key) if isinstance(value, dict) else {"source_id": key, "title": str(value)}
            for key, value in declared.items()
        ]
    if isinstance(declared, list):
        for index, item in enumerate(declared):
            if isinstance(item, str):
                item = {"title": item}
            if not isinstance(item, dict):
                continue
            sid = str(item.get("source_id") or item.get("id") or f"S{index + 1:02d}")
            if sid.lower() in seen:
                continue
            title = norm_space(str(item.get("title") or item.get("name") or ""))
            file_value = str(item.get("file", ""))
            if os.path.isabs(file_value):
                try:
                    relative_file = os.path.relpath(file_value, case.get("input_dir", ""))
                    file_value = relative_file if not relative_file.startswith("..") else os.path.basename(file_value)
                except (OSError, ValueError):
                    file_value = os.path.basename(file_value)
            access = item.get("access") or ("read" if file_value else "missing")
            out.append(
                {
                    "source_id": sid,
                    "title": title,
                    "authors": item.get("authors", ""),
                    "year": item.get("year", ""),
                    "venue": item.get("venue", ""),
                    "doi": item.get("doi", ""),
                    "url": item.get("url", ""),
                    "file": file_value,
                    "access": access,
                    "read_status": item.get("read_status") or access,
                    "read_scope": "未读取" if access in ("missing", "unread", "access_failed") else ("source-card 摘录" if "source-card" in file_value else "材料正文"),
                    "sha256": item.get("sha256") or item.get("hash") or "",
                    "license": item.get("license") or item.get("rights") or "",
                    "version": item.get("version") or "",
                    "note": item.get("note", ""),
                }
            )
            seen.add(sid.lower())
    for item in out:
        file_value = item.get("file", "")
        if item.get("access") != "read" or not file_value or str(file_value).startswith(("http://", "https://")):
            continue
        candidate = file_value if os.path.isabs(file_value) else os.path.join(case.get("input_dir", ""), file_value)
        if not os.path.isfile(candidate):
            item["access"] = "missing"
            item["read_status"] = "missing"
            item["read_scope"] = "未读取"
    by_id = {item["source_id"].lower(): item for item in out}
    for block in corpus:
        sid = block.get("source_id", "")
        if not sid:
            continue
        key = sid.lower()
        if key in by_id:
            target = by_id[key]
            if not target.get("title"):
                target["title"] = block.get("title", "")
            if not target.get("year"):
                target["year"] = block.get("year", "")
            if target.get("access") == "missing" and block.get("file"):
                target["file"] = block.get("file", "")
                target["access"] = "read"
                target["read_status"] = "read"
                target["read_scope"] = "source-card 摘录" if "source-card" in str(block.get("file", "")) else "材料正文"
            continue
        item = {
            "source_id": sid,
            "title": block.get("title", ""),
            "authors": "",
            "year": block.get("year", ""),
            "venue": "",
            "doi": "",
            "url": "",
            "file": block.get("file", ""),
            "access": "read",
            "read_status": "read",
            "read_scope": "source-card 摘录",
            "sha256": "",
            "license": "",
            "version": "",
            "note": "由来源卡推断",
        }
        out.append(item)
        by_id[key] = item
        seen.add(key)
    for item in out:
        if item.get("sha256") or not item.get("file"):
            continue
        candidate = item["file"]
        if not os.path.isabs(candidate):
            candidate = os.path.join(case.get("input_dir", ""), candidate)
        try:
            if os.path.isfile(candidate):
                item["sha256"] = sha256_file(candidate)
        except OSError:
            pass
    return out



def _canon(text):
    return "".join(ch.lower() for ch in str(text) if ch.isalnum())


def _bigrams(text):
    text = _canon(text)
    return {text[i:i + 2] for i in range(len(text) - 1)}


def _phrase_score(phrase, text):
    target = _canon(phrase)
    if len(target) < 2:
        return 0.0
    if target in text:
        return 1.0
    grams = _bigrams(target)
    if not grams:
        return 0.0
    return len(grams & _bigrams(text)) / len(grams)


def _topic_score(topic, term):
    names = _canon(str(term.get("zh", "")) + " " + str(term.get("en", "")))
    body = _canon(" ".join(str(term.get(key, "")) for key in ("definition", "domain", "boundary")))
    phrases = [p for p in re.split(r"[与和及的、/，,（）()\s]+", str(topic)) if len(_canon(p)) >= 2]
    if not phrases:
        phrases = [str(topic)]
    best = 0.0
    for phrase in phrases:
        best = max(best, _phrase_score(phrase, names), 0.6 * _phrase_score(phrase, body))
    return best


def annotate_topics(case, terms):
    brief = case.get("brief") or {}
    if not isinstance(brief, dict):
        brief = {"topics": brief} if isinstance(brief, list) else {}
    topics = (
        brief.get("topics")
        or brief.get("concepts")
        or brief.get("themes")
        or case.get("raw", {}).get("topics")
        or []
    )
    if isinstance(topics, str):
        topics = [topics]
    out = []
    for raw in topics:
        if isinstance(raw, dict):
            raw = raw.get("topic") or raw.get("title") or raw.get("name") or raw.get("主题") or ""
        topic = str(raw).strip()
        if not topic:
            continue
        scored = sorted(
            ((_topic_score(topic, term), index, term["term_id"]) for index, term in enumerate(terms)),
            key=lambda row: (-row[0], row[1]),
        )
        picked = [tid for score, _, tid in scored[:2] if score >= 0.6]
        out.append({"topic": topic, "covered": bool(picked), "term_ids": picked})
    return out

def _summary_md(result):
    lines = [
        f"# {result['case_id']} 术语库运行摘要",
        "",
        f"- 状态：`{result['status']}`",
        f"- 示例结果：{'是（非正式）' if result.get('EXAMPLE') else '否'}",
        f"- 领域：{result.get('domain') or '未声明'}",
        f"- 术语：{len(result['terms'])} 条；待补证：{len(result['candidates'])} 条；证据：{len(result['evidence'])} 条",
        f"- 数量目标：{result.get('quantity_target') or '未声明'}",
    ]
    if result.get("library_note"):
        lines.append(f"- 旧表说明：{result['library_note']}")
    if result.get("provenance_note"):
        lines.append(f"- 来源链说明：{result['provenance_note']}")
    lines.append(f"- 说明：{result['summary']}")
    if result.get("core_terms"):
        lines.append(f"- 核心词（每主题 1 条）：{', '.join(result['core_terms'])}")
    lines.append("")
    if result.get("topics"):
        lines += ["## 主题覆盖", ""]
        for item in result["topics"]:
            mark = "已覆盖" if item["covered"] else "未覆盖"
            lines.append(f"- {item['topic']}：{mark}（{', '.join(item['term_ids']) or '无'}）")
        lines.append("")
    if result.get("requests_handled"):
        lines += ["## 变更请求", "", "| 请求 | 类型 | 处理 |", "|---|---|---|"]
        for item in result["requests_handled"]:
            lines.append(f"| {item.get('request_id', '')} | {item.get('kind', '')} | {item.get('note', '')} |")
        lines.append("")

    lines += [
        "## 术语表",
        "",
        "| ID | 中文 | 英文 | 缩写 | 置信度 | 来源 |",
        "|---|---|---|---|---|---|",
    ]
    for term in result["terms"]:
        lines.append(
            f"| {term['term_id']} | {term['zh']} | {term['en']} | {term['abbr'] or '—'} | {term['confidence']} | {term['source']} |"
        )
    if result["candidates"]:
        lines.extend(["", "## 待补证", "", "| ID | 中文 | 英文 | 原因 |", "|---|---|---|---|"])
        for item in result["candidates"]:
            lines.append(f"| {item['candidate_id']} | {item['zh']} | {item['en']} | {item['reason']} |")
    if result.get("issues"):
        lines.extend(["", "## 问题", "", "| ID | 类型 | 严重度 | 位置 | 问题 | 修正 |", "|---|---|---|---|---|---|"])
        for issue in result["issues"]:
            lines.append(
                f"| {issue['issue_id']} | {issue['type']} | {issue['severity']} | {issue['location'].get('row_id', '')} | {issue['problem']} | {issue['fix']} |"
            )
    if result.get("changes"):
        lines.extend(["", "## 修改记录", "", "| ID | 条目 | 操作 | 字段 | 前 | 后 | 依据 |", "|---|---|---|---|---|---|---|"])
        for item in result["changes"]:
            lines.append(
                f"| {item.get('change_id', '')} | {item.get('term_id', '') or '—'} | {item.get('op', '')} | {item.get('field', '')} | {item.get('before', '') or '—'} | {item.get('after', '') or '—'} | {item.get('basis', '')} |"
            )
    if result["uncertainty"]:
        lines.extend(["", "## 不确定项", ""])
        for item in result["uncertainty"]:
            lines.append(f"- {item.get('item', '')}：{item.get('why', '')}（下一步：{item.get('next', '')}）")
    lines.extend(["", "## 运行", "", f"- 输入：`{result['run']['input_dir']}`", f"- 输出：`{result['run']['output_dir']}`", f"- 步骤数：{len(result['change_log'])}"])
    return "\n".join(lines) + "\n"


def run_case(input_dir, out_dir, case_data=None, case_hint=None, example=False, lex_path=None):
    started = time.time()
    log = []

    def step(action, detail):
        log.append({"at": now_iso(), "action": action, "detail": detail})

    if case_data is None:
        input_json = os.path.join(input_dir, "input.json")
        case_data = load_json(input_json, {}) if os.path.isfile(input_json) else {}
    case = load_case(input_dir, case_data or {})
    step("locate_case", f"case_id={case['case_id']}, type={case['case_type']}")
    corpus = build_corpus(input_dir, case)
    step("index_corpus", f"{len(corpus)} blocks from {len({b['file'] for b in corpus})} files")
    lex = load_lexicon(lex_path or default_lexicon_path())
    step("load_lexicon", f"{len(lex.entries)} entries")
    misconceptions = load_misconceptions(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "resources", "misconceptions.csv"))

    terms = []
    pending = []
    issues = []
    changes = []
    uncertainty = []
    extra = {}

    if case["case_type"] == "c01_audit":
        audited = audit_mod.audit_library(case, corpus, lex, misconceptions)
        terms = audited["terms"]
        pending = audited["pending"]
        issues = audited["issues"]
        changes = audited["changes"]
        step("audit_library", f"rows={audited['rows_total']}, kept={len(terms)}, pending={len(pending)}, issues={len(issues)}")
    elif case["case_type"] == "c03_maintain":
        audited = audit_mod.audit_library(case, corpus, lex, misconceptions)
        maintained = maintain_mod.maintain(case, corpus, lex, audited["terms"], audited["pending"], audited["issues"], audited["changes"])
        terms = maintained["terms"]
        pending = maintained["pending"]
        issues = maintained["issues"]
        changes = maintained["changes"]
        uncertainty = maintained["uncertainty"]
        extra["requests_handled"] = maintained["handled"]
        step("maintain", f"requests={maintained['requests_total']}, terms={len(terms)}, changes={len(changes)}")
    else:
        terms = build_terms(corpus, lex, case.get("domain", ""))
        pending = discover_pairs(corpus, lex, case.get("domain", ""))
        step("build_terms", f"terms={len(terms)}, candidates={len(pending)}")
        if not corpus:
            uncertainty.append({"item": "输入材料", "why": "未在输入目录找到可读文本", "next": "检查 input.json 中的材料路径"})

    verify_term_quotes(terms, corpus)
    for term in terms:
        bad = [e for e in term.get("evidence", []) if not e.get("quote_verified", True)]
        if bad:
            term["status"] = "pending"
            term["confidence"] = "low"
            term["note"] = (term.get("note", "") + "；原引文未能在材料中逐字核实，未作为证据输出").strip("；")
    unverified = [t for t in terms if t.get("status") == "pending"]
    terms = [t for t in terms if t.get("status") != "pending"]
    pending = list(pending) + [
        {
            "candidate_id": f"P-{t['term_id']}",
            "zh": t["zh"],
            "en": t["en"],
            "domain": t.get("domain", ""),
            "definition": t.get("definition", ""),
            "boundary": t.get("boundary", ""),
            "variants": t.get("variants", []),
            "wrong": t.get("wrong", []),
            "wrong_reason": t.get("wrong_reason", ""),
            "evidence": [],
            "source": "",
            "confidence": "low",
            "status": "pending",
            "reason": "quote_not_verifiable",
            "note": "证据引句无法在来源材料中逐字核实",
        }
        for t in unverified
    ]

    terms = _normalize_terms(terms)
    topics = annotate_topics(case, terms)

    def _core_from_brief():
        brief = case.get("brief")
        if not isinstance(brief, dict):
            return []
        declared = brief.get("core_terms") or brief.get("core_term_ids") or []
        if isinstance(declared, str):
            declared = [declared]
        if not isinstance(declared, list):
            return []
        by_id = {str(t.get("term_id", "")): t for t in terms}
        by_zh = {norm_match(t.get("zh", "")): t for t in terms}
        by_en = {norm_match(t.get("en", "")): t for t in terms}
        picked = []
        for raw in declared:
            key = norm_match(str(raw))
            term = by_id.get(str(raw)) or by_zh.get(key) or by_en.get(key)
            if term and term["term_id"] not in picked:
                picked.append(term["term_id"])
        return picked

    core_terms = _core_from_brief()
    if not core_terms:
        for item in topics:
            for term_id in item.get("term_ids", []):
                if term_id not in core_terms:
                    core_terms.append(term_id)
                    break
    if case.get("quantity_target"):
        core_terms = core_terms[: int(case["quantity_target"])]
    pending = _normalize_pending(pending)
    evidence = _evidence_records(terms, pending)
    sources = _sources(case, corpus)
    sources = _apply_source_aliases(sources, changes, evidence)

    # Status decision
    if not corpus and not terms:
        status = "cannot_determine"
        reason = "输入材料为空或不可读"
    elif case["case_type"] == "c01_audit" and not case.get("library"):
        status = "cannot_determine"
        reason = "审核案例未提供旧表（existing-library.json）"
    elif case["case_type"] == "c03_maintain" and not case.get("change_requests"):
        status = "cannot_determine"
        reason = "维护案例未提供变更请求（change-requests.json）"
    elif case["case_type"] == "c03_maintain" and not case.get("library"):
        status = "cannot_determine"
        reason = "维护案例未提供旧表（existing-library.json）"
    elif case["case_type"] == "c02_build":
        target = case.get("quantity_target") or 0
        uncovered = [item["topic"] for item in topics if not item["covered"]]
        if uncovered:
            status = "partial"
            reason = "主题未覆盖：" + "、".join(uncovered)
        elif target and len(terms) < target:
            status = "partial"
            reason = f"目标 {target} 条，材料只支持 {len(terms)} 条"
        elif not terms:
            status = "partial"
            reason = "未能从材料中确认任何术语"
        elif pending:
            status = "partial"
            reason = f"有 {len(pending)} 条候选待补证"
        elif not case.get("brief") and not (case.get("raw") or {}).get("topics"):
            status = "partial"
            reason = "未提供 brief 主题清单，只能按来源卡建表"
        elif not topics:
            status = "partial"
            reason = "brief 未提供主题清单，无法核对主题覆盖"
        else:
            status = "success"
            reason = f"目标 {target} 条，已产出 {len(terms)} 条可回查术语（均带逐字引句）" if target else f"已产出 {len(terms)} 条可回查术语"
    elif case["case_type"] == "c01_audit" and not audited.get("rows_total"):
        status = "partial"
        reason = "旧表为空，未审核任何行"
    elif case["case_type"] == "c03_maintain" and not audited.get("rows_total"):
        status = "partial"
        reason = "旧表为空，无法维护"
    elif case["case_type"] == "c01_audit":
        status = "partial" if pending else "success"
        reason = f"核对 {audited['rows_total']} 行，保留 {len(terms)} 条，待补证 {len(pending)} 条，问题 {len(issues)} 条"
    else:
        status = "partial" if (pending or uncertainty) else "success"
        reason = f"处理 {len(extra.get('requests_handled', []))} 项变更请求，记录 {len(changes)} 处修改"
        if uncertainty:
            reason += "；未解决：" + "；".join(str(item.get("item", "")) for item in uncertainty if item.get("item"))

    if status == "success" and case.get("quantity_target") and len(terms) < int(case["quantity_target"]):
        status = "partial"
        reason = f"目标 {case['quantity_target']} 条，当前只有 {len(terms)} 条可回查术语"

    if status == "cannot_determine" and not uncertainty:
        uncertainty.append({"item": "输入", "why": reason, "next": "补齐案例材料后重跑"})

    if status == "partial" and not uncertainty:
        if pending:
            uncertainty.append({"item": "待补证条目", "why": f"{len(pending)} 条证据不足或无法回查", "next": "补齐来源后复核"})
        if case["case_type"] == "c02_build" and case.get("quantity_target") and len(terms) < case["quantity_target"]:
            uncertainty.append({"item": "数量目标", "why": f"材料只支持 {len(terms)} 条，目标 {case['quantity_target']} 条", "next": "扩充材料或降低目标"})

    if status in ("partial", "cannot_determine") and not uncertainty:
        uncertainty.append({"item": "降级原因", "why": reason, "next": "补齐材料或证据后复核"})

    library_note = ""
    if isinstance(case.get("library"), dict):
        library_note = norm_space(str(case["library"].get("note", "")))
    provenance_note = ""
    if isinstance(case.get("provenance"), dict):
        provenance_note = norm_space(str(case["provenance"].get("note", "")))
    if not provenance_note and sources:
        scopes = sorted({str(item.get("read_scope", "")).strip() for item in sources if str(item.get("read_scope", "")).strip()})
        provenance_note = f"来源 {len(sources)} 条；读取范围：{'、'.join(scopes) if scopes else '未记录'}。"

    result = {
        "status": status,
        "status_reason": reason,
        "case_id": case["case_id"],
        "case_type": case["case_type"],
        "domain": case.get("domain", ""),
        "scope": case.get("scope", ""),
        "summary": reason,
        "quantity_target": case.get("quantity_target"),
        "library_note": library_note,
        "provenance_note": provenance_note,
        "topics": topics,
        "core_terms": core_terms,
        "terms": terms,
        "candidates": pending,
        "issues": issues,
        "changes": changes,
        "style_rules": "style_rules.md",
        "sources": sources,
        "evidence": evidence,
        "uncertainty": uncertainty,
        "change_log": log,
        "run": {
            "input_dir": os.path.basename(os.path.normpath(case["input_dir"])),
            "output_dir": ".",
            "started_at": now_iso(),
            "seconds": None,
            "blocks": len(corpus),
            "lexicon_entries": len(lex.entries),
            "tool": "bilingual-termbase",
            "network": "offline",
        },
    }
    if extra:
        result.update(extra)

    if example:
        result["EXAMPLE"] = True

    os.makedirs(out_dir, exist_ok=True)
    dump_json(os.path.join(out_dir, "result.json"), result)
    dump_json(os.path.join(out_dir, "terms.json"), terms)
    dump_json(os.path.join(out_dir, "pending.json"), pending)
    dump_json(os.path.join(out_dir, "sources.json"), sources)
    dump_json(os.path.join(out_dir, "evidence.json"), evidence)
    dump_json(os.path.join(out_dir, "changes.json"), changes)
    write_csv(os.path.join(out_dir, "terms.csv"), terms, TERM_FIELDS)
    shutil.copyfile(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "resources", "style_rules.md"),
                    os.path.join(out_dir, "style_rules.md"))
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8") as fh:
        fh.write(_summary_md(result))

    result["run"]["seconds"] = round(time.time() - started, 2)
    log.append({"at": now_iso(), "action": "write_outputs", "detail": "result.json, terms.json, terms.csv, pending.json, sources.json, evidence.json, changes.json, run-log.json, summary.md, style_rules.md"})
    dump_json(os.path.join(out_dir, "run-log.json"), {
        "case_id": case["case_id"],
        "status": status,
        "steps": log,
        "inputs": {"input_dir": os.path.basename(os.path.normpath(case["input_dir"])), "files": sorted({b["file"] for b in corpus})},
        "outputs": ["result.json", "terms.json", "terms.csv", "pending.json", "sources.json", "evidence.json",
                    "changes.json", "run-log.json", "summary.md", "style_rules.md"],
        "limits": {"network": "offline", "files_read": len({b["file"] for b in corpus}), "blocks": len(corpus)},
        "finished_at": now_iso(),
        "seconds": result["run"]["seconds"],
    })
    # rewrite result.json so the timing is persisted
    dump_json(os.path.join(out_dir, "result.json"), result)
    return result


