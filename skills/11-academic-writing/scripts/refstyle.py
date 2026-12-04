# -*- coding: utf-8 -*-
"""Step 3.5: reformat the reference list into one citation style, loss-checked.

Usage:
  python3 refstyle.py --input /input --work /app/work --style auto
  python3 refstyle.py --work /app/work --style gb7714 --selftest

The formatter only rearranges fields that exist in the source entry. Missing
volume/page/DOI stay missing and are listed per entry: a style change must never
invent bibliographic data. Every entry is re-checked token by token afterwards.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

STYLES = ("gb7714", "apa", "vancouver", "mla")
STYLE_HINTS = (
    ("gb7714", r"gb\s*/?\s*t\s*7714|顺序编码|顺序编码制"),
    ("apa", r"\bapa\b|author[- ]year|作者-?年份"),
    ("vancouver", r"vancouver|温哥华"),
    ("mla", r"\bmla\b"),
)
TAIL = re.compile(r"^(?P<journal>.*?)(?:,\s*(?P<vol>\d+)\s*"
                  r"(?:\((?P<issue>[^)]+)\))?\s*(?::\s*(?P<pages>[\w\-–]+))?)?\.?$")


def split_tail(tail):
    """'J Ethnopharmacol, 12(3):45.' -> journal/volume/issue/pages (any may be '')."""
    tail = (tail or "").strip().rstrip(".")
    m = TAIL.match(tail)
    if not m:
        return {"journal": tail, "volume": "", "issue": "", "pages": ""}
    return {"journal": (m.group("journal") or "").strip(" ,"),
            "volume": m.group("vol") or "",
            "issue": m.group("issue") or "",
            "pages": (m.group("pages") or "").strip()}


def split_authors(raw):
    """'Zhang L, Wang H.' -> ['Zhang L', 'Wang H']; keeps the source order."""
    raw = re.sub(r"\s+", " ", (raw or "").strip(" ."))
    if not raw:
        return []
    parts = re.split(r"\s*(?:[,;，；]|\band\b|&)\s*", raw)
    return [p.strip(" .") for p in parts if p.strip(" .")]


def family(name):
    """'Zhang L' -> 'Zhang'; 'Zhang, L.' -> 'Zhang'."""
    name = name.strip(" .")
    if not name:
        return ""
    if "," in name:
        return name.split(",")[0].strip()
    return name.split(" ")[0]


def initials(name):
    """'Zhang L' -> 'L'; 'Zhang, L. M.' -> 'L. M.'"""
    if "," in name:
        return name.split(",", 1)[1].strip(" .")
    bits = name.split(" ")[1:]
    return " ".join(b.strip(" .") for b in bits)


def doc_type(rec, tail):
    """GB/T 7714 文献类型标识：J 期刊 / M 专著 / C 会议 / D 学位论文 / EB 电子资源。"""
    raw = (rec.get("raw") or "") + " " + (rec.get("journal") or "")
    if re.search(r"http[s]?://|www\.|Accessed|检索日期", raw, re.I):
        return "EB/OL"
    if re.search(r"学位论文|dissertation|thesis", raw, re.I):
        return "D"
    if re.search(r"proceedings|conference|会议论文集|会议录", raw, re.I):
        return "C"
    if re.search(r"出版社|press|publishing|university press", raw, re.I):
        return "M"
    if tail.get("journal"):
        # "Geneva: WHO" 这种“出版地: 出版者”不是期刊名。
        if not tail.get("volume") and not tail.get("pages") and ":" in tail["journal"]:
            return "M"
        return "J"
    return "M"


def fmt_gb7714(rec, tail, idx, kind="J"):
    authors = ", ".join(a.upper() for a in split_authors(rec.get("authors")))
    bits = []
    if authors:
        bits.append(authors + ".")
    if rec.get("title"):
        bits.append("%s[%s]." % (rec["title"].rstrip("."), kind))
    journal = tail["journal"]
    if journal:
        seg = "%s," % journal
        if rec.get("year"):
            seg += " %s" % rec["year"]
        if tail["volume"]:
            seg += ", %s" % tail["volume"]
        if tail["issue"]:
            seg += "(%s)" % tail["issue"]
        if tail["pages"]:
            seg += ": %s" % tail["pages"]
        bits.append(seg + ".")
    elif rec.get("year"):
        bits.append("%s." % rec["year"])
    if rec.get("doi"):
        bits.append("DOI: %s." % rec["doi"])
    return ("[%s] %s" % (idx, " ".join(bits))).strip()


def fmt_apa(rec, tail, idx, kind=None):
    names = []
    for a in split_authors(rec.get("authors")):
        fam, ini = family(a), initials(a)
        names.append("%s, %s." % (fam, ini) if ini else fam)
    bits = []
    if names:
        if len(names) == 1:
            bits.append(names[0])
        elif len(names) <= 20:
            bits.append(", ".join(names[:-1]) + ", & " + names[-1])
        else:
            bits.append(", ".join(names[:19]) + ", ... " + names[-1])
    year = "(%s)." % rec["year"] if rec.get("year") else "(n.d.)."
    bits.append(year)
    if rec.get("title"):
        bits.append("%s." % rec["title"].rstrip("."))
    journal = tail["journal"]
    if journal:
        seg = journal
        if tail["volume"]:
            seg += ", %s" % tail["volume"]
        if tail["issue"]:
            seg += "(%s)" % tail["issue"]
        if tail["pages"]:
            seg += ", %s" % tail["pages"]
        bits.append(seg + ".")
    if rec.get("doi"):
        bits.append("https://doi.org/%s" % rec["doi"])
    return " ".join(bits).strip()


def fmt_vancouver(rec, tail, idx, kind=None):
    names = []
    for a in split_authors(rec.get("authors")):
        fam, ini = family(a), initials(a).replace(".", "").replace(" ", "")
        names.append("%s %s" % (fam, ini) if ini else fam)
    bits = []
    if names:
        bits.append(", ".join(names) + ".")
    if rec.get("title"):
        bits.append("%s." % rec["title"].rstrip("."))
    journal = tail["journal"]
    if journal:
        seg = journal + "."
        if rec.get("year"):
            seg += " %s" % rec["year"]
        if tail["volume"]:
            seg += ";%s" % tail["volume"]
        if tail["issue"]:
            seg += "(%s)" % tail["issue"]
        if tail["pages"]:
            seg += ":%s" % tail["pages"]
        bits.append(seg.rstrip(".") + ".")
    elif rec.get("year"):
        bits.append("%s." % rec["year"])
    if rec.get("doi"):
        bits.append("doi:%s." % rec["doi"])
    return ("%s. %s" % (idx, " ".join(bits))).strip()


def fmt_mla(rec, tail, idx, kind=None):
    names = []
    for a in split_authors(rec.get("authors")):
        fam, ini = family(a), initials(a).strip(" .")
        names.append("%s, %s." % (fam, ini) if ini else fam)
    if len(names) > 2:
        names = [names[0], "et al."]
    bits = []
    if names:
        bits.append(", ".join(names) + ".")
    if rec.get("title"):
        bits.append('"%s."' % rec["title"].rstrip("."))
    journal = tail["journal"]
    if journal:
        seg = journal
        if tail["volume"]:
            seg += ", vol. %s" % tail["volume"]
        if tail["issue"]:
            seg += ", no. %s" % tail["issue"]
        if rec.get("year"):
            seg += ", %s" % rec["year"]
        if tail["pages"]:
            seg += ", pp. %s" % tail["pages"]
        bits.append(seg + ".")
    elif rec.get("year"):
        bits.append("%s." % rec["year"])
    if rec.get("doi"):
        bits.append("doi:%s." % rec["doi"])
    return " ".join(bits).strip()


FORMATTERS = {"gb7714": fmt_gb7714, "apa": fmt_apa,
              "vancouver": fmt_vancouver, "mla": fmt_mla}


def tokens(rec, tail):
    """Fields that must survive reformatting, as literal strings."""
    out = []
    for a in split_authors(rec.get("authors")):
        fam = family(a)
        if fam:
            out.append(fam)
    for key in ("year", "doi"):
        if rec.get(key):
            out.append(rec[key])
    for key in ("title",):
        if rec.get(key):
            out.append(rec[key].rstrip("."))
    for key in ("volume", "pages"):
        if tail.get(key):
            out.append(tail[key])
    return out


def strip_doi(text, doi):
    """Remove the DOI from title/journal so it is not printed twice."""
    text = text or ""
    if doi:
        text = text.replace(doi, " ")
    text = re.sub(r"(?i)\bdoi\s*[:：]?\s*\S*\s*$", "", text.strip())
    return re.sub(r"\s+", " ", text).strip(" .,;:")


def format_refs(refs, style):
    rows, issues = [], []
    for i, raw in enumerate(refs, 1):
        rec = raw if isinstance(raw, dict) else common.parse_reference_line(raw, i)
        rec = dict(rec)
        rec.setdefault("raw", common.as_text(raw))
        rec["title"] = strip_doi(rec.get("title"), rec.get("doi"))
        rec["journal"] = strip_doi(rec.get("journal"), rec.get("doi"))
        tail = split_tail(rec.get("journal") or "")
        if tail["volume"] and tail["volume"] == str(rec.get("year") or ""):
            tail["volume"] = ""      # 'Proceedings ..., 2018, 2018:12' 的重复年份
        num = str(rec.get("id") or i)
        num = num if num.isdigit() else i
        missing = [k for k in ("authors", "year", "title", "journal")
                   if not str(rec.get(k) or "").strip()]
        if not tail["volume"]:
            missing.append("volume")
        if not tail["pages"]:
            missing.append("pages")
        if not rec.get("doi"):
            missing.append("doi")
        text = FORMATTERS[style](rec, tail, num, doc_type(rec, tail))
        text = re.sub(r"(?<!\.)\.\.(?!\.)", ".", text)   # 'Wang, H..' -> 'Wang, H.'
        lost = [t for t in tokens(rec, tail)
                if t and t.lower() not in text.lower()]
        if lost:
            issues.append({"id": str(rec.get("id") or i), "code": "reference_field_lost",
                           "lost": lost,
                           "why": "换格式时字段丢失，按原文重排或补齐样式"})
        rows.append({"id": str(rec.get("id") or i), "style": style,
                     "formatted": text, "missing_fields": missing,
                     "fields": {"authors": rec.get("authors") or "",
                                "year": rec.get("year") or "",
                                "title": rec.get("title") or "",
                                "journal": tail["journal"], "volume": tail["volume"],
                                "issue": tail["issue"], "pages": tail["pages"],
                                "doi": rec.get("doi") or ""},
                     "raw": rec.get("raw") or ""})
    return rows, issues


def pick_style(task_text, explicit="auto"):
    if explicit and explicit != "auto":
        return explicit if explicit in STYLES else "gb7714"
    low = (task_text or "").lower()
    for style, pat in STYLE_HINTS:
        if re.search(pat, low):
            return style
    return "gb7714"


def collect_refs(input_dir, work):
    """References from the manuscript first, then from a materials file."""
    ms_path = os.path.join(work, "manuscript.json")
    ms = common.read_json(ms_path, {}) or {}
    refs = ms.get("references") if isinstance(ms, dict) else None
    if refs:
        clean = []
        for r in refs:
            if isinstance(r, dict):
                if any(str(r.get(k) or "").strip()
                       for k in ("title", "authors", "raw", "journal")):
                    clean.append(r)
            elif str(common.as_text(r)).strip():
                clean.append(r)
        if clean:
            return clean
    for root, _dirs, files in os.walk(input_dir):
        for name in sorted(files):
            if re.search(r"(refer|参考|refs|bibli)", name, re.I):
                text, _note = common.read_text(os.path.join(root, name))
                lines = [ln.strip() for ln in text.splitlines()
                         if re.match(r"^\s*(?:\[?\d{1,3}[\].、)]|\d{1,3}\.)", ln)]
                if lines:
                    return lines
    return []


def read_task(input_dir):
    for name in ("task.md", "TASK.md", "instruction.md"):
        path = os.path.join(input_dir, name)
        if os.path.isfile(path):
            return common.read_text(path)[0]
    return ""


def selftest():
    refs = [
        "1 Zhang L, Wang H. 2020. Compound granule and inflammation. "
        "J Ethnopharmacol, 12(3):45. doi:10.1016/j.jep.2020.112345",
        "Li M (2021). Cytokine profiles in type 2 diabetes. Diabetes Res, 8(2):101.",
        "Wang Q. 2019. A note without volume. Chinese Journal of Testing.",
    ]
    ok = True
    for style in STYLES:
        rows, issues = format_refs(refs, style)
        if len(rows) != 3 or issues:
            ok = False
            print("FAIL %-9s rows=%d issues=%s" % (style, len(rows), issues[:2]))
            continue
        blob = "\n".join(r["formatted"] for r in rows)
        checks = [("2020" in blob and "2021" in blob),
                  ("10.1016/j.jep.2020.112345" in blob),
                  ("Compound granule" in blob),
                  ("None" not in blob and "[]" not in blob and "()" not in blob),
                  all(r["formatted"].strip() for r in rows)]
        if not all(checks):
            ok = False
            print("FAIL %-9s checks=%s" % (style, checks))
        else:
            print("PASS %-9s entries=%d" % (style, len(rows)))
    if ok:
        print("SELFTEST pass=4 fail=0")
    else:
        print("SELFTEST fail")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--style", default="auto")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()

    refs = collect_refs(args.input, args.work)
    if not refs:
        common.write_json(os.path.join(args.work, "references.json"),
                          {"style": None, "entries": [], "issues": [],
                           "note": "未找到参考文献表；如任务要求引用格式，请在 "
                                   "work/manuscript.json 的 references 里补条目"})
        print("REFSTYLE_SKIP no references found")
        return 0
    style = pick_style(read_task(args.input), args.style)
    rows, issues = format_refs(refs, style)
    payload = {"style": style, "entries": rows, "issues": issues,
               "counts": {"entries": len(rows), "issues": len(issues),
                          "incomplete": sum(1 for r in rows if r["missing_fields"])}}
    common.write_json(os.path.join(args.work, "references.json"), payload)
    print("REFSTYLE_OK style=%s entries=%d issues=%d"
          % (style, len(rows), len(issues)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
