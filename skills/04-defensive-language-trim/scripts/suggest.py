# -*- coding: utf-8 -*-
"""Step 3b: turn scan candidates into *safe* draft edits.

The model is expected to write work/edits.json. This script is the fallback for
when it does not: it applies only deletions that provably keep numbers, units,
citations, negation and modality untouched, then verifies every edit with the
conservation guard and drops the ones that fail.

Usage:
  python3 suggest.py --work /app/work                 # writes work/edits.json
  python3 suggest.py --work /app/work --min-conf 0.85

It never rewrites a sentence wholesale — only removes the redundant span — so
the edited text stays recognisably the author's own.
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common  # noqa: E402
import rewrite_guard  # noqa: E402

SAFE_TYPES = ("template_filler", "modal_stack", "potential_stack",
              "vague_scope", "vague_scope_en")

CRITERION_MAP = {
    "design": "design_limit", "sample": "sample_limit",
    "condition": "condition_limit", "dose_time": "dose_time_limit",
    "negative_result": "negative_result", "stat_uncertainty": "stat_uncertainty",
    "citation": "attribution", "authorization": "ethics_or_authorization",
    "translation_lock": "translation_lock",
    "author_stated_limit": "author_stated_limit",
    "negated_alternative": "negated_alternative",
}


def _replacement(kind, matched):
    """Return the span that replaces `matched`, or None to skip this candidate."""
    low = matched.lower()
    if kind == "template_filler":
        return ""
    if kind == "modal_stack":
        m = re.match(r"(?i)(may|might|could)\s+(?:possibly|perhaps|potentially)\b",
                     matched)
        if m:
            return m.group(1)
        m = re.match(r"(可能|或许|也许)(?:会)?(?:可能|或许|也许)", matched)
        if m:
            return m.group(1)
        return None
    if kind == "potential_stack":
        if re.search(r"可能|或许|也许|may|might|could", matched, re.I):
            out = re.sub(r"一定的?", "", matched)
            out = out.replace("潜在的", "").replace("潜在", "")
            out = re.sub(r"\b(?:potential|possible|probable)\b\s*", "", out, flags=re.I)
            # never drop the only modal: keep the first 可能/或许/may if repeated
            mods = re.findall(r"可能|或许|也许", out)
            if len(mods) > 1:
                first = mods[0]
                out = first + out.replace(first, "", len(mods) - 1)
            out = re.sub(r"\s{2,}", " ", out).strip()
            return out or None
        return None
    if kind in ("vague_scope", "vague_scope_en"):
        return ""
    return None


def _hedges(text):
    import defensive_scan
    return defensive_scan.HEDGES.findall(text)


WORD_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*")
SENT_END = ".!?。！？\n"


def _window_fix(draft, pos, frag, repl):
    """Extend a deletion so the result stays grammatical.

    Handles the two artefacts a bare span deletion creates in English: an
    article that no longer agrees with the following noun ("a anti-..."), and a
    sentence that now starts in lower case. Returns (pos, frag, repl).
    """
    right = draft[pos + len(frag):]
    ws = re.match(r"\s*", right).group(0)
    word_m = WORD_RE.match(right[len(ws):])
    word = word_m.group(0) if word_m else ""
    left = draft[:pos]
    at_start = (not left.strip()) or (left.rstrip()[-1:] in SENT_END)

    art = re.search(r"\b(a|an)\s+$", left, re.I)
    if repl == "" and art and word:
        want = "an" if word[0].lower() in "aeiou" else "a"
        return art.start(), art.group(0) + frag, want + " "
    # the article sits at the end of the replacement ("a potential" -> "a")
    art_tail = re.search(r"\b(a|an)$", repl.strip(), re.I)
    if art_tail and word:
        want = "an" if word[0].lower() in "aeiou" else "a"
        return pos, frag, repl.strip()[:art_tail.start()] + want + " "
    if repl == "" and at_start and word and word[0].islower():
        lead = "" if (pos == 0 or (left and left[-1:].isspace())) else ws
        return pos, frag + ws + word, lead + word[0].upper() + word[1:]
    return pos, frag, repl


def _abs_span(draft, sent, cand):
    """Locate the candidate inside the sentence, then in the draft."""
    s = sent.get("text") or ""
    lo, hi = (cand.get("span") or [0, 0])[:2]
    frag = s[lo:hi] if hi <= len(s) else ""
    if not frag or frag != cand.get("matched"):
        frag = cand.get("matched") or ""
    if not frag:
        return None, ""
    base = sent.get("start") or 0
    # 句内 span 已知时直接定位，避免同一句里重复短语被 find() 命中前一处。
    if hi <= len(s) and s[lo:hi] == frag and draft[base + lo:base + hi] == frag:
        return base + lo, frag
    pos = draft.find(frag, base)
    if pos < 0:
        pos = draft.find(frag, max(0, base - 2))
    if pos < 0:
        pos = s.find(frag)
        if pos < 0:
            return None, ""
        pos += base
    return pos, frag


def build(draft, scan, min_conf=0.8):
    sents = {s["location"]: s for s in scan.get("sentences") or []}
    edits, used = [], []
    for cand in scan.get("candidates") or []:
        if cand.get("type") not in SAFE_TYPES:
            continue
        if cand.get("recommend") != "trim" or (cand.get("confidence") or 0) < min_conf:
            continue
        sent = sents.get(cand.get("location"))
        if not sent:
            continue
        pos, frag = _abs_span(draft, sent, cand)
        if pos is None:
            continue
        if any(not (pos + len(frag) <= a or pos >= b) for a, b in used):
            continue
        repl = _replacement(cand["type"], frag)
        if repl is None or repl == frag:
            continue
        # A vague-scope phrase that is the sentence's only hedge carries real
        # meaning: deleting it would strengthen the claim. Leave those to review.
        if cand["type"] in ("vague_scope", "vague_scope_en") and \
                len(_hedges(sent.get("text") or "")) < 2:
            continue
        tail = draft[pos + len(frag):pos + len(frag) + 1]
        if repl == "" and tail in ("，", ",", "；", ";"):
            frag2, repl2 = frag + tail, ""
        else:
            frag2, repl2 = frag, repl
        pos, frag2, repl2 = _window_fix(draft, pos, frag2, repl2)
        rest = draft[pos + len(frag2):]
        if repl2.endswith(" ") and rest[:1] in (" ", "\t"):
            repl2 = repl2.rstrip()          # avoid "an  anti-inflammatory"
        # 台账里的 before/after 要能被作者逐条核对，不能从单词中间切断。
        m = re.search(r"(\S+)\s*$", draft[:pos])
        if m and pos - m.start() <= 12:
            left = m.start()
        else:
            left = max(0, pos - 6)
            while left > 0 and draft[left - 1].isalnum() and draft[left].isalnum():
                left -= 1
        before = draft[left:pos] + frag2
        after = draft[left:pos] + repl2
        if not repl2 and pos == 0:
            # 句首删引导语时左侧没有上下文，after 会变成空串，守卫会判
            # edit_apply_failed。把后面的一个短锚点带进来，删除仍然可回查。
            # \S+ 在中文里会吞掉整段，必须限长。
            nxt = re.match(r"\s*([A-Za-z][A-Za-z'’\-]*|[\u4e00-\u9fff]{1,6}|.{1,6})",
                           rest)
            if nxt:
                before = frag2 + nxt.group(0)
                after = nxt.group(1)
        edits.append({
            "id": "e%02d" % (len(edits) + 1),
            "location": cand.get("location"),
            "candidate_id": cand.get("id"),
            "kind": "redundant_defensive",
            "type": cand.get("type"),
            "before": before,
            "after": after,
            "reason": "%s：%s" % (cand.get("label"), cand.get("note")),
            "confidence": cand.get("confidence"),
            "risk": "仅删除冗余span，未改动命题、数值与否定极性",
        })
        used.append((pos, pos + len(frag2)))
    return edits


def kept_from_scan(scan):
    kept = []
    for p in scan.get("protected") or []:
        crits = [CRITERION_MAP.get(c, "fact_strength_scope")
                 for c in (p.get("criteria") or [])]
        basis = p.get("record_support") or "unknown"
        kept.append({
            "location": p.get("location"),
            "text": p.get("text", "")[:200],
            "criterion": crits[0] if crits else "fact_strength_scope",
            "criteria": crits,
            "basis": ("材料支持：%s" % "、".join(p.get("hits") or [])) if basis == "supported"
                     else ("材料未提供该限定，保留但不主张证据" if basis == "absent"
                           else "材料未提及，按作者原意保留"),
        })
    return kept


def prune(draft, edits, min_ratio=0.75):
    """Keep only edits that survive the conservation guard."""
    kept, current = [], draft
    for ed in edits:
        trial = kept + [ed]
        revised, applied, problems = rewrite_guard._apply_edits(draft, trial)
        if problems:
            continue
        guard = rewrite_guard.check(draft, revised, trial, min_ratio=min_ratio)
        if guard.get("all_pass"):
            kept.append(ed)
    return kept


def selftest():
    """回归：句首删除不得把整段吞进 before，也不得从单词中间切断。"""
    import defensive_scan
    cases = [
        ("值得注意的是，样本量为42例。结果可能潜在增加。", "样本量为42例", "zh-lead"),
        ("It is important to note that the result improved.", "The result", "en-lead"),
    ]
    ok = True
    total = 0
    for draft, want_start, name in cases:
        sents, _prot, cands = defensive_scan.scan_text(draft, "")
        scan = {"sentences": sents, "candidates": cands}
        edits = build(draft, scan, 0.8)
        total += 1
        revised, _applied, problems = rewrite_guard._apply_edits(draft, edits)
        bad_before = [e for e in edits if len(e["before"]) >= len(draft)
                      and len(draft) > 20]
        good = (bool(edits) and not problems and revised.startswith(want_start)
                and not bad_before and all(e["before"] in draft for e in edits))
        if not good:
            ok = False
            print("FAIL %-9s problems=%s start=%r before=%s"
                  % (name, problems, revised[:12],
                     [len(e["before"]) for e in edits]))
        else:
            print("PASS %-9s edits=%d" % (name, len(edits)))
    print("SELFTEST pass=%d fail=%d" % (total if ok else 0, 0 if ok else total))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="")
    ap.add_argument("--min-conf", type=float, default=0.8)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()

    draft_obj = common.read_json(os.path.join(args.work, "draft.json"), {}) or {}
    scan = common.read_json(os.path.join(args.work, "scan.json"), {}) or {}
    draft = common.canon(draft_obj.get("text") or "")
    if not draft:
        print("NO_DRAFT 缺 work/draft.json.text")
        return 0
    edits = build(draft, scan, args.min_conf)
    edits = prune(draft, edits)
    payload = {"edits": edits, "kept": kept_from_scan(scan),
               "source": "auto-suggest",
               "note": "规则自动生成的保守改稿建议；模型可覆盖 work/edits.json"}
    dst = args.out or os.path.join(args.work, "edits.json")
    common.write_json(dst, payload)
    print("SUGGEST_OK edits=%d kept=%d -> %s"
          % (len(edits), len(payload["kept"]), os.path.basename(dst)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
