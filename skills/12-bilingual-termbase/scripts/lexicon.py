"""Load the built-in bilingual lexicon and match it against the corpus."""
from __future__ import annotations

import csv
import os
import re

from common import norm_match, read_text

CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _escape_en(text):
    parts = [re.escape(p) for p in re.split(r"[\s\-–]+", text.strip()) if p]
    if not parts:
        return ""
    body = r"[\s\-–]+".join(parts)
    return rf"(?<![A-Za-z]){body}s?(?![A-Za-z])"


def _escape_zh(text):
    parts = re.findall(r"[A-Za-z0-9\-]+|[\u4e00-\u9fff]+", text.strip())
    if not parts:
        return ""
    return r"\s*".join(re.escape(part) for part in parts)


class Lexicon:
    def __init__(self, entries):
        self.entries = entries
        self.by_id = {entry["id"]: entry for entry in entries}
        self.by_zh = {}
        self.by_zh_norm = {}
        self.by_en = {}
        self.by_abbr = {}
        for entry in entries:
            self.by_zh.setdefault(entry["zh"], entry)
            self.by_zh_norm.setdefault(norm_match(entry["zh"]), entry)
            self.by_en.setdefault(entry["en"].lower(), entry)
            if entry.get("abbr"):
                self.by_abbr.setdefault(norm_match(entry["abbr"]), entry)
            for variant in entry["variants"]:
                if CJK_RE.search(variant):
                    self.by_zh.setdefault(variant, entry)
                    self.by_zh_norm.setdefault(norm_match(variant), entry)
                else:
                    self.by_en.setdefault(variant.lower(), entry)
        self.patterns = []
        for entry in entries:
            zh_terms = [entry["zh"]] + [v for v in entry["variants"] if CJK_RE.search(v)]
            en_terms = [entry["en"]] + [v for v in entry["variants"] if not CJK_RE.search(v)]
            for term in zh_terms:
                if term:
                    self.patterns.append((re.compile(_escape_zh(term)), "zh", term, entry["id"]))
            for term in en_terms:
                regex = _escape_en(term)
                if regex:
                    self.patterns.append((re.compile(regex, re.I), "en", term, entry["id"]))
            if entry.get("abbr"):
                abbr = re.escape(entry["abbr"])
                self.patterns.append((re.compile(rf"(?<![A-Za-z0-9]){abbr}(?![A-Za-z0-9])"), "abbr", entry["abbr"], entry["id"]))
        self.patterns.sort(key=lambda row: len(row[2]), reverse=True)

    def lookup_zh(self, text):
        text = (text or "").strip()
        if text in self.by_zh:
            return self.by_zh[text]
        stripped = re.sub(r"[（(].*?[)）]", "", text).strip()
        if stripped in self.by_zh:
            return self.by_zh[stripped]
        exact = self.by_zh_norm.get(norm_match(stripped))
        if exact is not None:
            return exact
        target = norm_match(stripped)
        best = None
        best_len = 0
        for entry in self.entries:
            key = norm_match(entry.get("zh", ""))
            if key and len(key) > best_len and key in target:
                best = entry
                best_len = len(key)
        return best

    def lookup_abbr(self, text):
        """Resolve an abbreviation to its curated full-form entry."""
        key = norm_match(text)
        if not key:
            return None
        return self.by_abbr.get(key)

    def lookup_en(self, text):
        text = (text or "").strip().lower().replace("–", "-")
        exact = self.by_en.get(text)
        if exact is not None:
            return exact
        target = norm_match(text)
        best = None
        best_len = 0
        for entry in self.entries:
            key = norm_match(entry.get("en", ""))
            if key and len(key) > best_len and key in target:
                best = entry
                best_len = len(key)
        return best

    def find(self, text):
        """Return non-overlapping matches, longest first, as dicts."""
        raw = []
        for regex, lang, surface, entry_id in self.patterns:
            for hit in regex.finditer(text):
                raw.append(
                    {
                        "entry_id": entry_id,
                        "lang": lang,
                        "surface": text[hit.start():hit.end()],
                        "start": hit.start(),
                        "end": hit.end(),
                    }
                )
        raw.sort(key=lambda row: (row["start"], -(row["end"] - row["start"])))
        chosen = []
        last_end = -1
        for row in raw:
            if row["start"] < last_end:
                continue
            chosen.append(row)
            last_end = row["end"]
        return chosen


def load_lexicon(path):
    entries = []
    text = read_text(path)
    reader = csv.DictReader(text.splitlines())
    for row in reader:
        if not row.get("zh") or not row.get("en"):
            continue
        entry = {
            "id": (row.get("id") or "").strip(),
            "zh": (row.get("zh") or "").strip(),
            "en": (row.get("en") or "").strip(),
            "abbr": (row.get("abbr") or "").strip(),
            "domain": (row.get("domain") or "").strip(),
            "definition": (row.get("definition") or "").strip(),
            "boundary": (row.get("boundary") or "").strip(),
            "variants": [v.strip() for v in (row.get("variants") or "").split("|") if v.strip()],
            "wrong": [v.strip() for v in (row.get("wrong") or "").split("|") if v.strip()],
            "wrong_reason": (row.get("wrong_reason") or "").strip(),
            "confidence": (row.get("confidence") or "medium").strip(),
            "prior": (row.get("prior") or "").strip(),
        }
        entries.append(entry)
    return Lexicon(entries)


def default_lexicon_path():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, "..", "resources", "lexicon.csv")
