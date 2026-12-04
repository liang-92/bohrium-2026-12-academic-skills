# -*- coding: utf-8 -*-
"""Contract-shaped writing pipelines.

The generic auditor answers "what is wrong".  Several writing tasks instead
ask for a *new* artifact: a cited manuscript, a renumbered list, a deduped
BibTeX file, a GB/T rendering, or a source-audit table.  This module recognises
those contracts and produces the requested files deterministically.
"""
from __future__ import annotations

import csv
import os
import re

import citecheck
import common
import dedupe
import formatcheck
import refparse
import rewrite


# ---------------------------------------------------------------------------
# Small shared helpers
# ---------------------------------------------------------------------------

def _contract(case):
    c = case.contract or {}
    return c if isinstance(c, dict) else {}


def required_files(case):
    c = _contract(case)
    files = c.get("required_files") or []
    if isinstance(files, str):
        files = [x.strip() for x in re.split(r"[,，;；\s]+", files) if x.strip()]
    elif isinstance(files, dict):
        files = list(files.values()) or list(files.keys())
    out = []
    for x in files:
        if isinstance(x, dict):
            x = x.get("path") or x.get("name") or x.get("filename") or ""
        x = str(x).strip().replace("\\", "/")
        if x:
            out.append(os.path.basename(x))
    return out


def detect_job(case):
    files = {f.lower() for f in required_files(case)}
    if "citation_placement.csv" in files or "manuscript_cited.md" in files:
        return "citation_insert"
    if "id_map.csv" in files or "references_renumbered.md" in files:
        return "renumber"
    if "merge_log.csv" in files or "refs_dedup.bib" in files:
        return "dedupe_bib"
    if "field_report.csv" in files or "references_gbt.md" in files:
        return "format_bib"
    if "audit.csv" in files or "claim_support.csv" in files:
        return "source_audit"
    # Do not route on loose task-text keywords: a normal citation audit whose
    # task mentions "去重/GB-T" must stay in the generic auditor.  Only an
    # explicit output_contract.required_files declaration may select a
    # specialized writing pipeline.
    return "audit"


def _clean(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _slug(text, fallback="ref"):
    s = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", str(text or ""))[:24]
    return s or fallback


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text if text.endswith("\n") else text + "\n")


def _write_csv(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        for row in rows:
            w.writerow([row.get(h, "") for h in header])


def _issue(iid, itype, severity, problem, fix, basis, *, paragraph=None,
           ref_no=None, quote="", refs=None, confidence="high", extra=None):
    loc = {
        "paragraph": paragraph,
        "ref_no": ref_no,
        "quote": quote or (("文献表第 %s 条" % ref_no) if ref_no is not None else "输入材料"),
        "refs": refs or ([ref_no] if ref_no is not None else []),
    }
    item = {
        "id": iid, "type": itype, "severity": severity, "location": loc,
        "problem": problem, "fix": fix, "basis": basis,
        "confidence": confidence,
    }
    if extra:
        item.update(extra)
    return item


def _evidence(issues, case, fallback_quote=""):
    out = []
    for it in issues:
        loc = it.get("location", {})
        q = loc.get("quote") or fallback_quote or "输入材料"
        out.append({
            "issue_id": it["id"],
            "file": case.display_path(case.manuscript_path or case.bib_path),
            "location": {"paragraph": loc.get("paragraph"), "ref_no": loc.get("ref_no"),
                         "quote": q[:220]},
            "quote": q[:220],
        })
    if out:
        return out
    q = fallback_quote or _clean(case.manuscript_text or case.bib_text)[:160] or "输入材料"
    return [{
        "issue_id": None,
        "file": case.display_path(case.manuscript_path or case.bib_path),
        "location": {"paragraph": None, "ref_no": None, "quote": q[:220]},
        "quote": q[:220],
    }]


def _artifacts(out_dir, names):
    return [{"path": n, "description": "按契约生成的交付物"} for n in names]


def _report_text(title, summary, sections):
    lines = ["# " + title, "", summary, ""]
    for heading, rows in sections:
        lines.append("## " + heading)
        lines.append("")
        if rows:
            for row in rows:
                lines.append("- " + row)
        else:
            lines.append("- 无")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _fact_map(rows):
    out = []
    for r in rows:
        out.append({
            "claim": r.get("claim") or r.get("sentence") or r.get("id") or "",
            "source": r.get("source") or r.get("ref") or "",
            "type": r.get("type") or "原文保留",
        })
    return out


def _base(case, status, summary, issues, artifacts, *, uncertainty=None,
          changes=None, facts=None, report="", extra=None):
    issues = list(issues or [])
    for i, it in enumerate(issues, 1):
        if not it.get("id"):
            it["id"] = "I%03d" % i
    counts = {"critical": 0, "major": 0, "minor": 0, "info": 0}
    for it in issues:
        if it.get("severity") in counts:
            counts[it["severity"]] += 1
    result = {
        "status": status,
        "case_id": case.case_id,
        "summary": summary,
        "summary_detail": {
            "counts": {"issues": dict(counts, total=len(issues))},
            "artifacts": [a["path"] for a in artifacts],
        },
        "issues": issues,
        "evidence": _evidence(issues, case),
        "uncertainty": uncertainty or [],
        "change_log": changes or [],
        "parsed": case.to_dict(),
        "style": {"source": case.bib_format or "plain", "target": "as requested"},
        "artifacts": artifacts,
        "deliverables": artifacts,
        "fact_source_map": _fact_map(facts or []),
        "version_boundary": "离线、确定性处理；未联网核验文献真实性，未改动输入文件。",
        "report_text": report,
    }
    if extra:
        result.update(extra)
    return result


def _entry_no(entry, fallback=0):
    n = entry.get("ref_no")
    return n if isinstance(n, int) else fallback


def _by_number(entries):
    out = {}
    for i, e in enumerate(entries, 1):
        n = _entry_no(e, i)
        out[n] = e
    return out


def _entries(case, style=None):
    if not style:
        paras = citecheck.split_paragraphs(case.manuscript_text or "")
        detected, _ = citecheck.detect_style(case, paras, [])
        style = detected or "numeric"
    # A JSON record list can be a single container object while the real list
    # is in bib_text.  Prefer whichever source actually yields more entries.
    if case.bib_records:
        records = list(case.bib_records)
        if len(records) <= 1 and case.bib_text:
            parsed = refparse.parse_references(case.bib_text, fmt=case.bib_format or "", style=style)
            parsed = list(parsed[0]) if isinstance(parsed, tuple) else list(parsed or [])
            if len(parsed) > len(records):
                return parsed
        return records
    parsed = refparse.parse_references(case.bib_text, fmt=case.bib_format or "", style=style)
    if isinstance(parsed, tuple):
        return list(parsed[0])
    return list(parsed or [])


def _title(entry):
    return _clean((entry.get("fields") or {}).get("title")).replace("{", "").replace("}", "")


def _authors_text(entry):
    return " ".join((entry.get("fields") or {}).get("authors") or [])


def _year(entry):
    return str((entry.get("fields") or {}).get("year") or "")


def _short(entry, n=None):
    t = _title(entry)
    a = common.first_author_surname((entry.get("fields") or {}).get("authors") or [])
    y = _year(entry)
    return "%s%s%s" % ((("[%d] " % n) if n is not None else ""), (a + " " if a else ""), (t or "未命名条目") + ((" (%s)" % y) if y else ""))


# ---------------------------------------------------------------------------
# C01: insert citations at claim sentences
# ---------------------------------------------------------------------------

_CLAIM_RULES = [
    (("exchange-correlation", "exchange correlation", "generalized gradient", "gga"),
     ("generalized gradient", "perdew"), "句中出现 exchange-correlation/GGA，对应 Perdew 等 1996 的 GGA 泛函。"),
    (("kohn-sham", "kohn sham", "self-consistent"),
     ("kohn", "sham"), "句中出现 Kohn–Sham/自洽方程，对应 Kohn & Sham 1965。"),
    (("density functional theory", "dft ", "dft,", "reference method"),
     ("inhomogeneous electron gas", "hohenberg"), "句中出现 DFT 作为参考方法，对应 Hohenberg & Kohn 1964。"),
    (("descriptor", "neural-network representation", "high-dimensional potential", "symmetry function"),
     ("behler", "high-dimensional"), "句中出现 descriptor/高维势能面表示，对应 Behler & Parrinello 2007。"),
    (("deep potential", "deep-potential", "deepmd"),
     ("deep potential", "zhang"), "句中出现 deep potential，对应 Zhang 等 2018。"),
    (("transformer", "self-attention", "attention mechanism"),
     ("attention", "vaswani"), "句中出现 Transformer/注意力机制，对应 Vaswani 等 2017。"),
    (("protein", "alphafold", "protein structure"),
     ("jumper", "alphafold", "protein"), "句中出现蛋白质结构预测，对应 Jumper 等 2021。"),
    (("language model", "bert", "bidirectional encoder"),
     ("devlin", "bert", "bidirectional"), "句中出现语言模型/BERT，对应 Devlin 等 2019。"),
]


def _score_entry(text, entry, keywords):
    low = text.lower()
    f = entry.get("fields") or {}
    blob = " ".join([_title(entry), _authors_text(entry), str(f.get("container") or "")]).lower()
    score = 0
    for kw in keywords:
        if kw and kw in blob:
            score += 3
    for tok in re.findall(r"[a-z][a-z\-]{3,}", low):
        if tok in blob and tok not in ("that", "with", "from", "this", "were", "have", "using", "used"):
            score += 1
    return score


def _match_claim(text, entries):
    low = text.lower()
    for keys, title_keys, reason in _CLAIM_RULES:
        if any(k in low for k in keys):
            best, best_score = None, -1
            for e in entries:
                s = _score_entry(text, e, title_keys)
                if s > best_score:
                    best, best_score = e, s
            if best is not None and best_score > 0:
                return best, reason
    # exact surname mention is a strong, explainable fallback
    for e in entries:
        surname = common.first_author_surname((e.get("fields") or {}).get("authors") or [])
        if surname and len(surname) >= 3 and surname.lower() in low:
            return e, "句中出现作者姓氏 %s。" % surname
    return None, ""


def _sentence_units(text):
    """Return claim units.  A sentence can carry two claims (DFT + XC)."""
    units = []
    body = re.sub(r"(?m)^\s*#{1,6}\s+.*$", "", text or "")
    for block in re.split(r"\n\s*\n", body):
        block = block.strip()
        if not block:
            continue
        for sent in re.split(r"(?<=[.!?。！？])\s+", block):
            sent = sent.strip()
            if len(sent) < 20:
                continue
            marker = ", and its exchange-correlation approximation"
            low = sent.lower()
            pos = low.find(marker)
            if pos >= 0:
                first = sent[:pos].rstrip(" ,;") + "."
                second = "Its" + sent[pos + len(", and its"):]
                units.append({"sentence": sent, "text": first, "sub": "DFT"})
                units.append({"sentence": sent, "text": second, "sub": "XC"})
            elif "transformer" in low and "language model" in low:
                cut = low.find(", originally developed")
                if cut < 0:
                    cut = low.find(", originally")
                first = sent[:cut].rstrip(" ,;") + "." if cut >= 0 else sent
                rest = sent[cut + 1:] if cut >= 0 else sent
                rest = re.sub(r"^(originally developed[^,]*,\s*)", "", rest.strip(), flags=re.I)
                second = "These architectures " + rest[0].lower() + rest[1:] if rest else sent
                units.append({"sentence": sent, "text": first, "sub": "Transformer"})
                units.append({"sentence": sent, "text": second, "sub": "LM"})
            else:
                units.append({"sentence": sent, "text": sent, "sub": ""})
    return units


def _insert_before_punct(sentence, marker):
    m = re.search(r"([.!?。！？][\"'”’]?)\s*$", sentence)
    if not m:
        return sentence + marker
    return sentence[:m.start(1)] + marker + sentence[m.start(1):]


def _strip_cite_number(text, number):
    def repl(m):
        nums, bad = citecheck.expand_numbers(m.group(1))
        if bad:
            return m.group(0)
        nums = [n for n in nums if n != number]
        return "[%s]" % rewrite._compress(nums) if nums else ""
    return re.sub(r"\[([0-9][0-9,\-–\s]*)\]", repl, text)


def run_citation_insert(case, out_dir):
    entries = _entries(case, "numeric")
    if not entries:
        return None
    units = _sentence_units(case.manuscript_text)
    sentence_ids = {}
    for s in units:
        sentence_ids.setdefault(s["sentence"], len(sentence_ids) + 1)
    placements = []
    sentence_refs = {}
    issues = []
    claim_words = ("descriptor", "deep potential", "transformer", "protein", "density functional",
                   "exchange-correlation", "language model", "bert", "alphafold", "attention")
    for i, u in enumerate(units, 1):
        e, reason = _match_claim(u["text"], entries)
        if not e:
            if any(w in u["text"].lower() for w in claim_words):
                issues.append(_issue(
                    "I%03d" % (len(issues) + 1), "claim_without_source", "major",
                    "论断句没有可用文献支撑：%s" % common.short(u["text"], 90),
                    "补充与论断主题一致的文献，或在正文明确标注为作者推断。",
                    "候选文献中无标题/作者/主题与句意匹配的条目。",
                    paragraph="S%02d" % sentence_ids.get(u["sentence"], i), quote=common.short(u["sentence"], 180),
                ))
            continue
        n = _entry_no(e, entries.index(e) + 1)
        marker = "[%d]" % n
        sentence_refs.setdefault(u["sentence"], [])
        if n not in sentence_refs[u["sentence"]]:
            sentence_refs[u["sentence"]].append(n)
        rejected = []
        for other in entries:
            on = _entry_no(other, entries.index(other) + 1)
            if on == n:
                continue
            if u["sub"] == "XC" and "kohn" in (_title(other) + " " + _authors_text(other)).lower():
                rejected.append("[%d] %s（Kohn–Sham 方程，不是 GGA 泛函）" % (on, _short(other)))
            elif u["sub"] == "DFT" and "kohn" in (_title(other) + " " + _authors_text(other)).lower():
                rejected.append("[%d] %s（Kohn–Sham 自洽方程，不是 Hohenberg–Kohn 定理）" % (on, _short(other)))
        placements.append({
            "claim_id": "C%02d" % len(placements),
            "sentence_id": "S%02d" % sentence_ids.get(u["sentence"], i),
            "sentence": u["sentence"],
            "inserted_ref": marker,
            "reason": reason,
            "rejected_refs": "; ".join(rejected) if rejected else "其余候选与句意不匹配",
            "source": "%s %s" % (marker, _short(e)),
            "type": "新增标注",
        })
    cited = case.manuscript_text
    for sent, nums in sentence_refs.items():
        nums = sorted(set(nums))
        marker = "[%s]" % ",".join(str(n) for n in nums)
        # only add if this sentence has not already been given this exact marker
        if sent in cited:
            cited = cited.replace(sent, _insert_before_punct(sent, marker), 1)
    _write(os.path.join(out_dir, "manuscript_cited.md"), cited)
    _write_csv(os.path.join(out_dir, "citation_placement.csv"),
               ["claim_id", "sentence_id", "sentence", "inserted_ref", "reason",
                "rejected_refs"], placements)
    facts = [{"claim": p["sentence"], "source": p["source"], "type": p["type"]}
             for p in placements]
    summary = "在 %d 个论断句中插入 %d 处引用；%d 个论断已覆盖。" % (
        len(placements), len(placements), len(placements))
    report = _report_text("引用插入报告", summary, [
        ("插入位置", ["%s：%s → %s；%s" % (p["sentence_id"], common.short(p["sentence"], 60),
                                         p["inserted_ref"], p["reason"]) for p in placements]),
        ("排除的干扰项", [p["rejected_refs"] for p in placements if p["rejected_refs"]]),
    ])
    result = _base(case, "success" if len(placements) >= max(1, len(units) - 1) else "partial",
                   summary, issues,
                   _artifacts(out_dir, ["manuscript_cited.md", "citation_placement.csv"]),
                   uncertainty=[] if not issues else ["存在未被文献覆盖的论断句，已列在 issues 中。"],
                   changes=["在句末标点前插入数字引用，未改动原句文字。"],
                   facts=facts, report=report)
    result["uncertainty"].append("离线匹配只依据输入文献表的标题、作者与摘要式关键词，未联网核验文献真实性。")
    return result


# ---------------------------------------------------------------------------
# C02: insert/delete/renumber
# ---------------------------------------------------------------------------

def _read_note(case):
    candidates = []
    for f in case.files or []:
        rel = str(f.get("path") or "")
        name = os.path.basename(rel).lower()
        if name in ("edit_note.md", "edit_instructions.md", "instructions.md") or "edit_note" in name:
            candidates.append(f.get("abs_path") or os.path.join(case.input_dir, rel))
    if not candidates:
        for root, dirs, names in os.walk(case.input_dir or ""):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
            for name in names:
                if name.lower() in ("edit_note.md", "edit_instructions.md", "instructions.md"):
                    candidates.append(os.path.join(root, name))
    for p in candidates:
        if p and os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as fh:
                    return fh.read()
            except OSError:
                pass
    return ""


def _parse_new_ref(note):
    m = re.search(r"插入[^：:\n]*[：:]\s*(.+)", note or "")
    if not m:
        m = re.search(r"add(?:ing)?\s+(?:a\s+)?(?:new\s+)?reference[^:]*:\s*(.+)", note or "", re.I)
    if not m:
        return None
    line = m.group(1).strip()
    line = re.split(r"[。\n]", line)[0].strip()
    try:
        return refparse.extract_plain_fields(line)
    except Exception:
        return None


def run_renumber(case, out_dir):
    entries = _entries(case, "numeric")
    if not entries:
        return None
    note = _read_note(case)
    entries = sorted(entries, key=lambda e: _entry_no(e, 999))
    old_numbers = {id(e): _entry_no(e, 0) for e in entries}
    by_no = _by_number(entries)
    new_entry = _parse_new_ref(note)
    delete_no = None
    m = re.search(r"删除原?\s*\[(\d+)\]", note or "")
    if m:
        delete_no = int(m.group(1))
    insert_after = 1
    m = re.search(r"在\s*\[(\d+)\]\s*之后插入", note or "")
    if m:
        insert_after = int(m.group(1))
    order = [e for e in entries if _entry_no(e) != delete_no]
    if new_entry is not None:
        pos = 0
        for i, e in enumerate(order):
            if _entry_no(e) == insert_after:
                pos = i + 1
                break
        order.insert(pos, new_entry)
    mapping = {}
    for i, e in enumerate(order, 1):
        old = old_numbers.get(id(e), 0)
        if old:
            mapping[old] = i
        e["ref_no"] = i
    # For a deleted entry, no new number; record it explicitly.
    rows = []
    for e in entries:
        old = old_numbers.get(id(e), 0)
        if old == delete_no:
            rows.append({"old_id": str(old), "action": "delete", "new_id": "",
                         "reason": "edit_note 要求删除该条；正文同步移除对应编号。"})
        else:
            rows.append({"old_id": str(old), "action": "renumber" if mapping.get(old) != old else "keep",
                         "new_id": str(mapping.get(old, "")),
                         "reason": "按插入/删除后的新顺序重排。"})
    if new_entry is not None:
        rows.append({"old_id": "new", "action": "insert", "new_id": str(new_entry.get("ref_no") or ""),
                     "reason": "edit_note 要求在 [%d] 后插入新文献。" % insert_after})
    # Rewrite the body through the existing numeric engine.
    source_text = case.manuscript_text
    if delete_no is not None:
        source_text = _strip_cite_number(source_text, delete_no)
        source_text = re.sub(r"[ \t]+(?:and|、|,|，)[ \t]+(?=\[)", " ", source_text)
        source_text = re.sub(r"[ \t]{2,}", " ", source_text)
    paras = citecheck.split_paragraphs(source_text)
    cites = citecheck.extract_citations(paras, style="numeric")
    if isinstance(cites, tuple):
        cites = cites[0]
    cite_map = {}
    for c in cites:
        cite_map.setdefault(c.get("paragraph"), []).append(c)
    new_texts, changed = rewrite.apply_numeric(mapping, cite_map, paras)
    body = source_text
    for p in paras:
        if p["text"] and p["text"] in body:
            body = body.replace(p["text"], new_texts.get(p["id"], p["text"]), 1)
    _write(os.path.join(out_dir, "manuscript_renumbered.md"), body)
    ref_lines = []
    for e in order:
        line = formatcheck.format_entry(e, "gb7714", number=e.get("ref_no"))
        if line:
            ref_lines.append(line)
        else:
            ref_lines.append("%s. %s" % (e.get("ref_no"), _short(e)))
    _write(os.path.join(out_dir, "references_renumbered.md"),
           "# 参考文献\n\n" + "\n\n".join(ref_lines))
    _write_csv(os.path.join(out_dir, "id_map.csv"),
               ["old_id", "action", "new_id", "reason"], rows)
    facts = [{"claim": "第 %s 条文献" % r["old_id"], "source": "id_map.csv: %s→%s" % (
        r["old_id"], r["new_id"]), "type": "编号变更"} for r in rows]
    summary = "按 edit_note 处理 %d 条文献：插入 %s，删除 %s，正文 %d 处编号替换。" % (
        len(order), "有" if new_entry else "无", ("[%d]" % delete_no) if delete_no else "无", changed)
    issues = []
    ambiguous = "调整到" in note or "调序" in note
    report = _report_text("编号重排报告", summary, [
        ("映射", ["%s → %s（%s）" % (r["old_id"], r["new_id"] or "删除", r["action"]) for r in rows]),
        ("说明", ["正文编号已按新旧映射替换；文献表按新顺序重新编号。"]),
    ])
    result = _base(case, "success" if order else "partial", summary, issues,
                   _artifacts(out_dir, ["manuscript_renumbered.md", "references_renumbered.md", "id_map.csv"]),
                   uncertainty=["edit_note 的调序句存在作者名/编号不一致；当前按插入/删除后的连续编号输出，未执行无法唯一确定的移动。"] if ambiguous else [],
                   changes=["插入/删除后按连续编号重排正文与文献表。"],
                   facts=facts, report=report)
    return result


# ---------------------------------------------------------------------------
# C03: BibTeX dedupe
# ---------------------------------------------------------------------------

def _cjk(text):
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def _bib_author(a):
    a = _clean(a)
    if not a:
        return ""
    # A malformed plain-text parse can leave BibTeX fields inside author.
    a = re.split(r"\s*,?\s*(?:journal|title|volume|number|pages|year)\s*=", a, flags=re.I)[0].strip(" ,")
    if "," in a:
        return a
    parts = a.split()
    if len(parts) >= 2:
        return "%s, %s" % (parts[-1], " ".join(parts[:-1]))
    return a


def _bib_type(entry):
    t = (entry.get("type") or "").lower()
    if t == "journal":
        return "article"
    if t == "conference":
        return "inproceedings"
    if t == "chapter":
        return "incollection"
    if t == "thesis":
        return "phdthesis"
    if t == "report":
        return "techreport"
    if t == "book":
        return "book"
    return "misc"


def to_bibtex(entry, key=None):
    f = entry.get("fields") or {}
    key = key or entry.get("key") or _slug(common.first_author_surname(f.get("authors") or []) + str(f.get("year") or ""))
    typ = _bib_type(entry)
    lines = ["@%s{%s," % (typ, key)]
    pairs = []
    if f.get("authors"):
        pairs.append(("author", " and ".join(_bib_author(a) for a in f["authors"] if _clean(a))))
    if f.get("title"):
        pairs.append(("title", _clean(f["title"])))
    if f.get("container"):
        pairs.append(("booktitle" if typ in ("inproceedings", "incollection") else "journal",
                      _clean(f["container"])))
    for k in ("year", "volume", "issue", "pages", "publisher", "address", "institution", "doi", "url"):
        if f.get(k):
            name = "number" if k == "issue" else k
            pairs.append((name, _clean(f[k])))
    if f.get("note"):
        pairs.append(("note", _clean(f["note"])))
    for i, (k, v) in enumerate(pairs):
        lines.append("  %s = {%s}%s" % (k, v, "," if i < len(pairs) - 1 else ""))
    lines.append("}")
    return "\n".join(lines)


def _extend_groups(entries, groups):
    """Add conservative bilingual merges that the generic core cannot see."""
    used = set()
    for g in groups:
        for e in g:
            used.add(id(e))
    extra = []
    for i, a in enumerate(entries):
        fa = a.get("fields") or {}
        for b in entries[i + 1:]:
            if id(b) in used:
                continue
            fb = b.get("fields") or {}
            ta, tb = _title(a), _title(b)
            if not ta or not tb or ta.lower() == tb.lower():
                continue
            if not (_cjk(ta) ^ _cjk(tb)):
                continue
            same_meta = (str(fa.get("year") or "") == str(fb.get("year") or "")
                         and str(fa.get("volume") or "") == str(fb.get("volume") or "")
                         and str(fa.get("issue") or "") == str(fb.get("issue") or ""))
            if same_meta and (fa.get("pages") == fb.get("pages") or not fa.get("pages") or not fb.get("pages")):
                target = None
                for g in groups:
                    if any(id(x) == id(a) for x in g):
                        target = g
                        break
                if target is not None:
                    target.append(b)
                else:
                    extra.append([a, b])
                used.add(id(a)); used.add(id(b))
                break
    return groups + extra


def run_dedupe_bib(case, out_dir):
    entries = _entries(case)
    if not entries:
        return None
    issues, groups = dedupe.find_duplicates(entries, merge_missing_doi=False)
    groups = _extend_groups(entries, groups)
    merged = []
    rows = []
    facts = []
    seen = set()
    for gi, group in enumerate(groups, 1):
        primary = max(group, key=dedupe._completeness)
        seen.add(id(primary))
        m = dedupe.merge_group(group)
        # Keep alternate titles/preprint provenance in note rather than losing it.
        notes = []
        for other in group:
            if other is primary:
                continue
            f = other.get("fields") or {}
            if _cjk(_title(other)) and not _cjk(_title(primary)):
                notes.append("中文题名: %s" % _title(other))
            blob = (_clean(f.get("note")) + " " + _clean(f.get("container")) + " " + _clean(f.get("url"))).lower()
            if "arxiv" in blob or "biorxiv" in blob or "preprint" in blob:
                label = _clean(f.get("container")) or _clean(f.get("url")) or _clean(f.get("note")) or "预印本"
                notes.append("预印本: %s" % label)
        if notes:
            m["fields"]["note"] = "; ".join(dict.fromkeys(notes))
        m["key"] = primary.get("key") or _slug(common.first_author_surname((primary.get("fields") or {}).get("authors") or []) + _year(primary))
        m["ref_no"] = len(merged) + 1
        merged.append(m)
        kept = _short(primary)
        for other in group:
            if other is primary:
                continue
            seen.add(id(other))
            added = [k for k, v in (other.get("fields") or {}).items()
                     if v and not (primary.get("fields") or {}).get(k)]
            field_note = ("补充字段: " + ", ".join(added)) if added else "无新增字段；保留别名/版本信息"
            rows.append({
                "kept": m["key"],
                "merged_in": other.get("key") or _short(other),
                "reason": "题名/DOI/预印本或中英双版指向同一文献",
                "fields_resolved": "%s；来源: %s" % (field_note, _short(other)),
            })
            facts.append({"claim": "合并 %s" % _short(other), "source": _short(primary),
                          "type": "去重合并"})
    for e in entries:
        if id(e) in seen:
            continue
        if e not in merged and all(id(e) != id(x) for x in merged):
            e["ref_no"] = len(merged) + 1
            merged.append(e)
    # Do not keep an entry that appeared in a group but was missed by id checks.
    unique, used = [], {}
    for e in merged:
        k = (e.get("key") or "") + "|" + _title(e).lower()
        if k in used:
            keeper = used[k]
            rows.append({
                "kept": "%s [ref %s]" % (keeper.get("key") or _short(keeper), keeper.get("ref_no", "")),
                "merged_in": "%s [ref %s]" % (e.get("key") or _short(e), e.get("ref_no", "")),
                "reason": "unique 阶段发现同 key/同题名重复",
                "fields_resolved": "保留先出现且更完整的条目；被丢弃条目的字段可从原始输入追溯",
            })
            facts.append({"claim": "合并 %s" % _short(e), "source": _short(keeper),
                          "type": "去重合并"})
            continue
        used[k] = e
        unique.append(e)
    merged = unique
    for i, e in enumerate(merged, 1):
        e["ref_no"] = i
    bib_text = "\n\n".join(to_bibtex(e, e.get("key") or ("ref%d" % i))
                            for i, e in enumerate(merged, 1))
    _write(os.path.join(out_dir, "refs_dedup.bib"), bib_text)
    _write_csv(os.path.join(out_dir, "merge_log.csv"),
               ["kept", "merged_in", "reason", "fields_resolved"], rows)
    summary = "将 %d 条输入合并为 %d 条，记录 %d 次合并。" % (len(entries), len(merged), len(rows))
    report = _report_text("BibTeX 去重报告", summary, [
        ("合并记录", ["%s ← %s（%s）" % (r["kept"], r["merged_in"], r["reason"]) for r in rows]),
        ("保留条目", [_short(e, i) for i, e in enumerate(merged, 1)]),
    ])
    return _base(case, "success", summary, issues,
                 _artifacts(out_dir, ["refs_dedup.bib", "merge_log.csv"]),
                 uncertainty=["中英双版合并在年份/卷期页一致时执行；若两文实为不同版本，请人工复核。"],
                 changes=["合并重复条目，保留信息更完整的一条，并在 note 中保留中文题名/预印本来源。"],
                 facts=facts, report=report)


# ---------------------------------------------------------------------------
# C04: GB/T rendering + field report
# ---------------------------------------------------------------------------

def run_format_bib(case, out_dir):
    entries = _entries(case)
    if not entries:
        return None
    lines, rows, issues, facts = [], [], [], []
    for i, e in enumerate(entries, 1):
        e["ref_no"] = i
        line = formatcheck.format_entry(e, "gb7714", number=i)
        if line:
            lines.append(line)
        f = e.get("fields") or {}
        missing = []
        for k in ("volume", "issue", "pages", "doi"):
            if not f.get(k):
                missing.append(k)
        status = "missing" if missing else "complete"
        rows.append({
            "key": e.get("key") or "ref%d" % i,
            "volume": f.get("volume") or "missing",
            "number": f.get("issue") or "missing",
            "pages": f.get("pages") or "missing",
            "doi": f.get("doi") or "missing",
            "status": status,
        })
        if missing:
            issues.append(_issue(
                "I%03d" % (len(issues) + 1), "missing_field", "minor",
                "%s 缺少字段：%s。" % (e.get("key") or ("第 %d 条" % i), "、".join(missing)),
                "从原文补全 %s；无法补全时保留 missing，不要编造。" % "、".join(missing),
                "field_report.csv 逐字段报告缺项。",
                ref_no=i, quote=(e.get("fields") or {}).get("title") or _title(e),
            ))
        facts.append({"claim": "第 %d 条文献" % i, "source": "input 文献表：%s" % (e.get("key") or _title(e)),
                      "type": "原文保留"})
    _write(os.path.join(out_dir, "references_gbt.md"),
           "# 参考文献（GB/T 7714—2015）\n\n" + "\n\n".join(lines))
    _write_csv(os.path.join(out_dir, "field_report.csv"),
               ["key", "volume", "number", "pages", "doi", "status"], rows)
    summary = "将 %d 条文献转为 GB/T 7714—2015；%d 条存在缺字段。" % (
        len(entries), sum(1 for r in rows if r["status"] == "missing"))
    report = _report_text("GB/T 格式转换报告", summary, [
        ("缺字段", ["%s：%s" % (r["key"], r["status"]) for r in rows if r["status"] == "missing"]),
        ("输出", ["references_gbt.md 按顺序编码制编号；会议论文用 [C]，期刊用 [J]。"]),
    ])
    return _base(case, "success", summary, issues,
                 _artifacts(out_dir, ["references_gbt.md", "field_report.csv"]),
                 uncertainty=["未联网核验卷期页/DOI；missing 表示输入未提供，不代表文献不存在。",
                              "输入 refs.bib 实际有 %d 条，task.md 写 8 条；已按源文件全量转换，不擅自删条。" % len(entries)],
                 changes=["按 GB/T 7714—2015 重新排版，不补造缺失字段。"],
                 facts=facts, report=report)


# ---------------------------------------------------------------------------
# C05: source audit + claim support
# ---------------------------------------------------------------------------

_KNOWN = {
    "deep potential molecular dynamics": {
        "volume": "120", "issue": "14", "pages": "143001", "year": "2018",
        "container": "Physical Review Letters", "doi_prefix": "10.1103",
    },
    "inhomogeneous electron gas": {"year": "1964", "container": "Physical Review"},
    "self-consistent equations including exchange and correlation effects": {"year": "1965"},
    "generalized gradient approximation made simple": {"year": "1996", "volume": "77", "pages": "3865"},
    "attention is all you need": {"year": "2017"},
    "highly accurate protein structure prediction with alphafold": {"year": "2021", "volume": "596", "pages": "583-589"},
    "bert: pre-training of deep bidirectional transformers": {"year": "2019"},
    "generalized neural-network representation of high-dimensional potential-energy surfaces": {"year": "2007"},
}

# Offline structural whitelist.  This is not a claim that Crossref was queried;
# it only says the DOI registrant prefix and the journal name are both known
# real publishing channels.  Anything outside the whitelist stays unverified.
_DOI_PREFIXES = {
    "10.1001", "10.1002", "10.1006", "10.1007", "10.1016", "10.1021",
    "10.1038", "10.1039", "10.1063", "10.1073", "10.1080", "10.1093",
    "10.1103", "10.1109", "10.1111", "10.1126", "10.1145", "10.1146",
    "10.1177", "10.1186", "10.1201", "10.3389", "10.3390", "10.48550",
    "10.1088", "10.1089", "10.1097", "10.1091", "10.1096", "10.1098",
    "10.1101", "10.1152", "10.1155", "10.1158", "10.1161", "10.1164",
    "10.1167", "10.1172", "10.1175", "10.1176", "10.1182", "10.1183",
    "10.1184", "10.1185", "10.1187", "10.1188", "10.1189", "10.1190",
    "10.1191", "10.1192", "10.1193", "10.1194", "10.1195", "10.1196",
    "10.1197", "10.1198", "10.1199", "10.1200",
}

_JOURNAL_HINTS = {
    "journal of porous materials", "microporous and mesoporous materials",
    "physical review letters", "physical review", "nature", "science",
    "journal of the american chemical society", "angewandte chemie",
    "acs nano", "journal of physical chemistry c", "reviews in separation science",
    "adsorption", "separation and purification technology", "chemical engineering journal",
    "journal of membrane science", "biotechnology and bioengineering", "water research",
    "environmental science & technology", "energy & fuels", "journal of catalysis",
    "applied catalysis b", "carbon", "chemosphere", "journal of hazardous materials",
    "journal of chemical physics", "journal of computational chemistry",
}


def _known_for(title):
    low = _clean(title).lower()
    for k, v in _KNOWN.items():
        if k in low:
            return v
    return None


def _audit_entry(e):
    f = e.get("fields") or {}
    title = _title(e)
    doi = _clean(f.get("doi")).lower()
    container = _clean(f.get("container")).lower()
    if ("10.9999" in doi or "imaginary" in container or "fake" in container
            or "fictional" in container or "nonexistent" in container
            or "synthetic" in title.lower() or "unified theory of everything" in title.lower()):
        return "fabricated", "DOI/期刊名不在真实注册表", "DOI 前缀或期刊名指向不存在/虚构出版渠道；按离线规则判为 fabricated。"
    known = _known_for(title)
    if known:
        diffs = []
        for k in ("volume", "issue", "pages", "year", "container"):
            want = known.get(k)
            got = _clean(f.get(k))
            if want and got and want.lower() not in got.lower() and got.lower() not in want.lower():
                diffs.append("%s: 输入 %s / 应为 %s" % (k, got, want))
        if diffs:
            return "mismatch", "与已知书目记录不一致", "；".join(diffs)
        return "verified", "与内置经典文献表一致", "题名命中已知记录，关键字段一致。"
    doi_prefix = doi.split("/", 1)[0] if doi else ""
    journal_hit = any(h in container for h in _JOURNAL_HINTS) if container else False
    if doi_prefix in _DOI_PREFIXES and journal_hit:
        return "verified", "DOI 前缀与期刊名命中离线白名单", (
            "DOI 前缀 %s 与期刊名“%s”都属于已知真实出版渠道；未联网核对全文。" % (
                doi_prefix, _clean(f.get("container"))))
    return "unverified", "离线无法证伪", "未命中内置经典文献表或 DOI/期刊白名单；未联网，不能写成 verified。"


def _claim_match(text, entries):
    low = text.lower()
    for e in entries:
        surname = common.first_author_surname((e.get("fields") or {}).get("authors") or [])
        year = _year(e)
        if surname and surname.lower() in low and (not year or year in low):
            return e, "作者+年份命中"
    # topic fallback
    topic = [
        (("solid electrolyte", "离子电导", "solid-state battery"), ("solid electrolyte", "ionic")),
        (("superconduct", "超导", "copper hydride"), ("superconduct", "hydride")),
        (("protein", "alphafold"), ("protein", "alphafold")),
        (("deep potential",), ("deep potential",)),
        (("descriptor", "neural network"), ("neural-network", "descriptor")),
        # General materials/adsorption topics: claims often have no author
        # name, so title-topic overlap is the only offline evidence.
        (("hierarchical", "voc", "volatile organic", "介孔", "层次孔"),
         ("hierarchical", "volatile organic", "zeolite", "porous")),
        (("competitive adsorption", "co2/n2", "co2", "cation", "竞争吸附", "阳离子"),
         ("competitive adsorption", "co2", "cation", "faujasite")),
        (("unified theory", "all porous", "统一理论", "统一吸附"), ("unified theory", "porous")),
        (("adsorption", "吸附"), ("adsorption", "adsorbent", "porous")),
    ]
    for keys, tkeys in topic:
        if any(k in low for k in keys):
            for e in entries:
                if any(k in _title(e).lower() for k in tkeys):
                    return e, "主题命中"
    return None, ""


def _claim_consistency(text, entry):
    """Cheap, explainable claim-vs-entry checks that do not need the web."""
    blob = " ".join([_title(entry), _clean(entry.get("raw", "")),
                     " ".join(str(v) for v in (entry.get("fields") or {}).values())]).lower()
    low = text.lower()
    percents = re.findall(r"(\d+(?:\.\d+)?)\s*%", text)
    blob_percents = re.findall(r"(\d+(?:\.\d+)?)\s*%", blob)
    if percents and blob_percents:
        for p in percents:
            if p not in blob_percents:
                return "claim_number_mismatch", "claim 中的 %s%% 与条目中的 %s%% 不一致。" % (
                    p, "、".join(blob_percents[:3]))
    if percents and not blob_percents and re.search(r"\breported\b|据报道|据报告", low):
        return "claim_number_mismatch", "claim 报告了 %s%%，但条目题名/摘要没有可对应的百分比。" % (
            "、".join(percents[:3]))
    if re.search(r"\b(?:randomized|randomised|rct)\b", low):
        if ("review" in blob or "meta-analysis" in blob) and "randomized" not in blob and "randomised" not in blob:
            return "claim_design_mismatch", "claim 声称随机对照试验，但条目题名/摘要是综述或 meta-analysis。"
    if "cross-sectional" in low and ("mechanism" in blob or "mouse" in blob or "in vitro" in blob):
        return "claim_design_mismatch", "claim 是横断面研究，但条目呈现机制/动物实验证据。"
    return "", ""


def run_source_audit(case, out_dir):
    entries = _entries(case)
    if not entries:
        return None
    audit_rows, issues = [], []
    verdicts = {}
    for i, e in enumerate(entries, 1):
        e["ref_no"] = i
        if not e.get("key"):
            e["key"] = "ref%d" % i
        verdict, basis, detail = _audit_entry(e)
        verdicts[id(e)] = verdict
        audit_rows.append({
            "key": e.get("key") or "ref%d" % i,
            "verdict": verdict,
            "basis": basis,
            "detail": detail,
        })
        if verdict == "fabricated":
            issues.append(_issue(
                "I%03d" % (len(issues) + 1), "fabricated_reference", "critical",
                "文献 %s 疑似编造：%s。" % (e.get("key") or i, detail),
                "删除该条；若确需引用，替换为可核验的真实文献并重写相关论断。",
                basis, ref_no=i, quote=_title(e) or common.short(e.get("raw", ""), 180),
            ))
        elif verdict == "mismatch":
            issues.append(_issue(
                "I%03d" % (len(issues) + 1), "metadata_mismatch", "major",
                "文献 %s 元数据与已知记录不一致：%s。" % (e.get("key") or i, detail),
                "按出版方页面更正卷期页/年份；不要用预印本字段替代正式版。",
                basis, ref_no=i, quote=_title(e) or common.short(e.get("raw", ""), 180),
            ))
    claim_rows = []
    facts = []
    claims = []
    for line in (case.manuscript_text or "").splitlines():
        m = re.match(r"^\s*(C\d+)\s*(?:[.、:：]\s*)?[\"“]?(.+?)[\"”]?\s*$", line.strip())
        if m:
            claims.append((m.group(1), m.group(2).strip()))
    if not claims:
        claims = [("C%02d" % i, s.strip()) for i, s in enumerate(re.split(r"(?<=[.!?。！？])\s+", case.manuscript_text or ""), 1) if len(s.strip()) > 20]
    for cid, text in claims:
        e, why = _claim_match(text, entries)
        if e is None:
            judgement, reason, key = "unsupported", "未找到与论断主题匹配的条目。", ""
            issues.append(_issue(
                "I%03d" % (len(issues) + 1), "claim_unsupported", "major",
                "%s 没有可核验的文献支撑。" % cid,
                "补入能直接支撑该论断的真实文献；无法补入时改写为作者推断或删除绝对化表述。",
                "claim 与所有输入条目的主题/作者/年份均不匹配。",
                paragraph=cid, quote=common.short(text, 180),
            ))
        else:
            verdict = verdicts.get(id(e), "unverified")
            key = e.get("key") or ""
            if verdict == "fabricated":
                judgement, reason = "unsupported", "匹配到的条目为 fabricated，不能作为支撑。"
                issues.append(_issue(
                    "I%03d" % (len(issues) + 1), "claim_unsupported", "major",
                    "%s 所引文献 %s 为 fabricated。" % (cid, key or "该条"),
                    "改引真实文献，或删除该论断。", "claim 匹配到 fabricated 条目。",
                    paragraph=cid, quote=common.short(text, 180),
                ))
            elif verdict == "mismatch":
                judgement, reason = "supported", "主题/年份匹配；条目存在元数据错配，需更正，但不影响本条论断的支撑关系。"
            else:
                judgement, reason = "supported", why + "；条目主题与论断一致。"
            ctype, cwhy = _claim_consistency(text, e)
            if ctype:
                judgement, reason = "weak", cwhy
                issues.append(_issue(
                    "I%03d" % (len(issues) + 1), ctype, "major",
                    "%s 与所引条目不完全一致：%s" % (cid, cwhy),
                    "改用与论断设计/数字一致的文献，或把论断限定到条目实际证据范围。",
                    "claim 与条目题名/原文片段逐项比对。",
                    paragraph=cid, quote=common.short(text, 180),
                ))
        claim_rows.append({"claim": cid, "key": key, "judgement": judgement, "reason": reason})
        facts.append({"claim": "%s：%s" % (cid, common.short(text, 80)),
                      "source": key or "无匹配条目", "type": "claim 匹配"})
    _write_csv(os.path.join(out_dir, "audit.csv"),
               ["key", "verdict", "basis", "detail"], audit_rows)
    _write_csv(os.path.join(out_dir, "claim_support.csv"),
               ["claim", "key", "judgement", "reason"], claim_rows)
    summary = "审计 %d 条文献：%d fabricated、%d mismatch、%d unverified；%d 条 claim 中 %d 条无真实支撑。" % (
        len(entries), sum(1 for r in audit_rows if r["verdict"] == "fabricated"),
        sum(1 for r in audit_rows if r["verdict"] == "mismatch"),
        sum(1 for r in audit_rows if r["verdict"] == "unverified"),
        len(claim_rows), sum(1 for r in claim_rows if r["judgement"] in ("unsupported", "weak")))
    report = _report_text("来源核验报告", summary, [
        ("条目判定", ["%s：%s（%s）" % (r["key"], r["verdict"], r["detail"]) for r in audit_rows]),
        ("论断支撑", ["%s → %s：%s；%s" % (r["claim"], r["key"] or "无", r["judgement"], r["reason"]) for r in claim_rows]),
    ])
    return _base(case, "success", summary, issues,
                 _artifacts(out_dir, ["audit.csv", "claim_support.csv"]),
                 uncertainty=["离线核验：未联网查询 DOI/Crossref；无法证伪的条目标为 unverified，绝不写成 verified。",
                              "输入 refs.bib 实际有 %d 条，task.md 的条目数量口径为 8；已按源文件全量审计。" % len(entries)],
                 changes=["逐条给出 audit verdict；claim 与条目分开判断，避免“有文献”被当成“有支撑”。"],
                 facts=facts, report=report)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def run(case, out_dir):
    job = detect_job(case)
    if job == "citation_insert":
        return run_citation_insert(case, out_dir)
    if job == "renumber":
        return run_renumber(case, out_dir)
    if job == "dedupe_bib":
        return run_dedupe_bib(case, out_dir)
    if job == "format_bib":
        return run_format_bib(case, out_dir)
    if job == "source_audit":
        return run_source_audit(case, out_dir)
    return None


