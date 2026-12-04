#!/usr/bin/env python3
"""selfcheck.py — 多文档比较结果的独立验收。

断言：
  1) 顶层字段与状态；
  2) documents 元数据齐全，每篇至少一行矩阵；
  3) dimensions 有定义与可比性枚举，incomparable 有依据；
  4) matrix 覆盖 doc×dim 全网格，无重复；reported 格有 value/location{source_document_id,paragraph_id}/quote；
     not_reported 格有 note 且 quote 为空；
  5) agreements 每条 ≥2 篇，support 有位置与 quote；
  6) conflicts 每条 type 枚举、≥2 个立场、resolution、can_merge，position 有 claim/evidence；
  7) synthesis 三层非空；certainty ≥2 篇且 evidence_refs 指向矩阵内已有格/段；
  8) coverage 覆盖每篇，blocks_read ≤ blocks_total；
  9) status=success 时 checks.failures 必须为空且无 auto_filled。

用法：
  python3 selfcheck.py --result /app/work/result.json
  python3 selfcheck.py --result examples/example_result.json --example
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


class Checker:
    def __init__(self):
        self.items = []

    def check(self, name, cond, detail="", warn=False):
        self.items.append({"name": name, "ok": bool(cond), "detail": "" if cond else detail, "warn": bool(warn)})

    def report(self):
        passed = sum(1 for i in self.items if i["ok"])
        failed = [i for i in self.items if not i["ok"] and not i["warn"]]
        warned = [i for i in self.items if not i["ok"] and i["warn"]]
        return {"passed": passed, "failed": len(failed), "warned": len(warned),
                "items": self.items, "failures": failed, "warnings": warned}


def q(x):
    return str(x or "").strip()


def norm_id(s):
    return re.sub(r"[^\w]+", "_", str(s).strip().lower(), flags=re.UNICODE).strip("_")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/work/result.json")
    ap.add_argument("--example", action="store_true")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    path = Path(args.result)
    c = Checker()
    if not path.exists():
        print(json.dumps({"passed": 0, "failed": 1, "failures": [{"name": "result_exists", "detail": str(path)}]}))
        return 2
    r = core.load_json(path)
    c.check("result_object", isinstance(r, dict), "result 不是对象")
    if not isinstance(r, dict):
        return 2
    for k in ("case_id", "status", "status_reason", "documents", "dimensions", "matrix",
              "agreements", "conflicts", "synthesis", "coverage", "uncertainties", "checks"):
        c.check(f"field_{k}", k in r, f"缺 {k}")
    c.check("status_enum", r.get("status") in ("success", "partial", "cannot_determine", "refused"), f"非法状态 {r.get('status')}")

    docs = r.get("documents") if isinstance(r.get("documents"), list) else []
    c.check("documents_nonempty", len(docs) > 0, "documents 为空")
    doc_ids = set()
    for i, d in enumerate(docs):
        c.check(f"doc_{i}_object", isinstance(d, dict), "不是对象")
        if not isinstance(d, dict):
            continue
        did = q(d.get("doc_id"))
        doc_ids.add(did)
        for k in ("doc_id", "title", "year", "venue", "source_path"):
            c.check(f"doc_{i}_{k}", q(d.get(k)), f"缺 {k}")

    dims = r.get("dimensions") if isinstance(r.get("dimensions"), list) else []
    c.check("dimensions_nonempty", len(dims) > 0, "dimensions 为空")
    dim_ids = set()
    for i, d in enumerate(dims):
        c.check(f"dim_{i}_object", isinstance(d, dict), "不是对象")
        if not isinstance(d, dict):
            continue
        did = norm_id(d.get("dimension_id"))
        dim_ids.add(did)
        c.check(f"dim_{i}_id", did, "缺 dimension_id")
        c.check(f"dim_{i}_name", q(d.get("name")), "缺 name")
        c.check(f"dim_{i}_definition", q(d.get("definition")), "缺 definition")
        comp = q(d.get("comparability"))
        c.check(f"dim_{i}_comparability", comp in COMPARABILITY, f"非法可比性 {comp}")
        c.check(f"dim_{i}_comparability_basis", comp != "incomparable" or q(d.get("comparability_basis")),
                "incomparable 缺依据", warn=True)

    matrix = r.get("matrix") if isinstance(r.get("matrix"), list) else []
    c.check("matrix_nonempty", len(matrix) > 0, "matrix 为空")
    cells = {}
    for i, m in enumerate(matrix):
        if not isinstance(m, dict):
            c.check(f"cell_{i}_object", False, "不是对象")
            continue
        did = q(m.get("doc_id") or (m.get("location") or {}).get("source_document_id"))
        dim = norm_id(m.get("dimension_id"))
        cells[(did, dim)] = m
        c.check(f"cell_{i}_doc", did in doc_ids, f"doc_id 不存在 {did}")
        c.check(f"cell_{i}_dim", dim in dim_ids, f"dimension_id 不存在 {dim}")
        st = q(m.get("status"))
        c.check(f"cell_{i}_status", st in ("reported", "not_reported", "unclear"), f"非法状态 {st}")
        loc = m.get("location") if isinstance(m.get("location"), dict) else {}
        if st == "reported":
            c.check(f"cell_{i}_value", m.get("value") not in (None, "", []), "reported 但无 value")
            c.check(f"cell_{i}_loc_doc", q(loc.get("source_document_id")) == did, "location.source_document_id 与行不一致")
            c.check(f"cell_{i}_loc_pid", q(loc.get("paragraph_id")), "缺 paragraph_id")
            c.check(f"cell_{i}_quote", q(m.get("quote")), "reported 但无 quote")
            c.check(f"cell_{i}_evidence", q(m.get("evidence_status")) == "exact", f"evidence={m.get('evidence_status')}", warn=True)
        elif st == "not_reported":
            c.check(f"cell_{i}_note", q(m.get("note")), "not_reported 但无 note")
            c.check(f"cell_{i}_quote_empty", not q(m.get("quote")), "not_reported 却带 quote", warn=True)
        else:
            c.check(f"cell_{i}_unclear_note", q(m.get("note")), "unclear 缺 note")
    for did in doc_ids:
        c.check(f"doc_{did}_row", any(k[0] == did for k in cells), f"{did} 没有任何矩阵行")
    for dim in dim_ids:
        c.check(f"dim_{dim}_col", any(k[1] == dim for k in cells), f"{dim} 没有任何矩阵列")
    c.check("matrix_full_grid", len(cells) == len(doc_ids) * len(dim_ids),
            f"矩阵格 {len(cells)} != {len(doc_ids)}×{len(dim_ids)}")
    c.check("matrix_no_duplicates", len(matrix) == len(cells), "矩阵有重复 doc×dim 行")

    ags = r.get("agreements") if isinstance(r.get("agreements"), list) else []
    baseline = bool(r.get("baseline_auto") or (isinstance(r.get("checks"), dict) and r["checks"].get("baseline_auto")))
    c.check("agreements_nonempty", len(ags) >= 1, "agreements 为空（基线模式：单篇抽句不做跨文档共识）", warn=baseline)
    for i, a in enumerate(ags):
        if not isinstance(a, dict):
            c.check(f"agreement_{i}_object", False, "不是对象")
            continue
        c.check(f"agreement_{i}_statement", q(a.get("statement")), "缺 statement")
        sup = a.get("support") if isinstance(a.get("support"), list) else []
        adocs = {q(s.get("doc_id")) for s in sup if isinstance(s, dict) and q(s.get("doc_id"))}
        c.check(f"agreement_{i}_docs", len(adocs) >= 2, f"支撑文档 {len(adocs)} < 2")
        for j, s in enumerate(sup):
            if isinstance(s, dict):
                c.check(f"agreement_{i}_support_{j}_quote", q(s.get("quote")), "缺 quote")
                c.check(f"agreement_{i}_support_{j}_pid", q(s.get("paragraph_id") or (s.get("location") or {}).get("paragraph_id")),
                        "缺 paragraph_id")

    cfs = r.get("conflicts") if isinstance(r.get("conflicts"), list) else []
    for i, cf in enumerate(cfs):
        if not isinstance(cf, dict):
            c.check(f"conflict_{i}_object", False, "不是对象")
            continue
        c.check(f"conflict_{i}_type", q(cf.get("type")) in CONFLICT_TYPES, f"非法 type {cf.get('type')}")
        pos = cf.get("positions") if isinstance(cf.get("positions"), list) else []
        c.check(f"conflict_{i}_positions", len(pos) >= 2, "少于 2 个立场")
        pdocs = {q(p.get("doc_id")) for p in pos if isinstance(p, dict) and q(p.get("doc_id"))}
        c.check(f"conflict_{i}_docs", len(pdocs) >= 2, f"立场文档 {len(pdocs)} < 2")
        c.check(f"conflict_{i}_resolution", q(cf.get("resolution")), "缺 resolution")
        c.check(f"conflict_{i}_can_merge", isinstance(cf.get("can_merge"), bool), "can_merge 不是布尔")
        for j, p in enumerate(pos):
            if isinstance(p, dict):
                c.check(f"conflict_{i}_pos_{j}_claim", q(p.get("claim")), "缺 claim")
                ev = p.get("evidence") if isinstance(p.get("evidence"), dict) else {}
                c.check(f"conflict_{i}_pos_{j}_quote", q(ev.get("quote")), "缺 evidence.quote")
                c.check(f"conflict_{i}_pos_{j}_pid", q(ev.get("paragraph_id")), "缺 evidence.paragraph_id")

    syn = r.get("synthesis") if isinstance(r.get("synthesis"), dict) else {}
    for layer in ("certainty", "conditional", "unresolved"):
        items = syn.get(layer) if isinstance(syn.get(layer), list) else []
        c.check(f"synthesis_{layer}_nonempty", len(items) >= 1, f"{layer} 为空（基线模式：关系层未生成）", warn=baseline)
    matrix_keys = {(k[0], k[1]) for k in cells}
    para_keys = {(k[0], q(m.get("location", {}).get("paragraph_id"))) for k, m in cells.items()
                 if q(m.get("location", {}).get("paragraph_id"))}

    def ref_ok(ref):
        if isinstance(ref, dict):
            did = q(ref.get("doc_id") or ref.get("source_document_id"))
            dim = norm_id(ref.get("dimension_id"))
            pid = q(ref.get("paragraph_id"))
        else:
            s = q(ref)
            if ":" in s:
                did, rest = s.split(":", 1)
            elif "|" in s:
                did, rest = s.split("|", 1)
            else:
                return False
            dim = "" if rest.startswith("p") else norm_id(rest)
            pid = rest if rest.startswith("p") else ""
        if not did:
            return False
        if pid:
            return (did, pid) in para_keys
        return (did, dim) in matrix_keys

    for i, x in enumerate(syn.get("certainty") or []):
        if not isinstance(x, dict):
            c.check(f"certainty_{i}_object", False, "不是对象")
            continue
        c.check(f"certainty_{i}_statement", q(x.get("statement")), "缺 statement")
        sup = x.get("support") if isinstance(x.get("support"), list) else []
        sdocs = {q(s.get("doc_id")) if isinstance(s, dict) else q(s).split(":")[0] for s in sup}
        c.check(f"certainty_{i}_docs", len({d for d in sdocs if d}) >= 2, "支撑少于 2 篇")
        refs = x.get("evidence_refs") if isinstance(x.get("evidence_refs"), list) else []
        c.check(f"certainty_{i}_refs", len(refs) > 0 and all(ref_ok(ref) for ref in refs), "evidence_refs 缺/越界")
    for i, x in enumerate(syn.get("conditional") or []):
        if isinstance(x, dict):
            c.check(f"conditional_{i}_statement", q(x.get("statement")), "缺 statement")
            c.check(f"conditional_{i}_condition", q(x.get("condition")), "缺 condition")
            refs = x.get("evidence_refs") if isinstance(x.get("evidence_refs"), list) else []
            c.check(f"conditional_{i}_refs", len(refs) > 0 and all(ref_ok(ref) for ref in refs), "evidence_refs 缺/越界")
    for i, x in enumerate(syn.get("unresolved") or []):
        if isinstance(x, dict):
            c.check(f"unresolved_{i}_question", q(x.get("question")), "缺 question")
            c.check(f"unresolved_{i}_why", q(x.get("why")), "缺 why")
            c.check(f"unresolved_{i}_need", q(x.get("what_needed")), "缺 what_needed")

    cov = r.get("coverage") if isinstance(r.get("coverage"), list) else []
    c.check("coverage_docs", {q(x.get("doc_id")) for x in cov if isinstance(x, dict)} >= doc_ids, "有文档不在 coverage")
    for i, x in enumerate(cov):
        if not isinstance(x, dict):
            continue
        c.check(f"coverage_{i}_doc", q(x.get("doc_id")), "缺 doc_id")
        try:
            c.check(f"coverage_{i}_read", int(x.get("blocks_read") or 0) <= int(x.get("blocks_total") or 0),
                    "blocks_read > blocks_total")
        except (TypeError, ValueError):
            c.check(f"coverage_{i}_read", False, "blocks_read 非数值")

    checks = r.get("checks") if isinstance(r.get("checks"), dict) else {}
    failures = checks.get("failures") if isinstance(checks.get("failures"), list) else []
    auto = (checks.get("matrix_counts") or {}).get("auto_filled", 0)
    c.check("status_honest", not (r.get("status") == "success" and (failures or auto)),
            f"success 但有 {len(failures)} 项失败、{auto} 格 auto_filled")

    if args.example or r.get("example_mode"):
        c.check("example_notice", "EXAMPLE" in core.text_blob(r).upper(), "缺 EXAMPLE 标记")
        notice = q(r.get("example_notice"))
        c.check("example_notice_text", "示例" in notice or "EXAMPLE" in notice.upper(), "缺 example_notice")

    c.check("limits_present", isinstance(r.get("limits"), list) and len(r.get("limits") or []) > 0,
            "缺 limits：非成功结果必须写明限制")
    c.check("sources_present", isinstance(r.get("sources"), dict) and bool(r["sources"].get("documents")),
            "缺 sources：需记录文档来源与哈希")

    # cannot_determine 表示没有可比较的文档/维度：内容类断言降级为提醒，结构与诚实性仍硬判
    if r.get("status") == "cannot_determine":
        keep = {"result_object", "field_case_id", "field_status", "field_status_reason", "field_checks",
                "status_enum", "status_honest", "limits_present"}
        for it in c.items:
            if not it["ok"] and it["name"] not in keep:
                it["warn"] = True

    rep = c.report()
    out = args.out or str(path.with_name("selfcheck.json"))
    core.save_json(out, rep)
    print(json.dumps({"passed": rep["passed"], "failed": rep["failed"], "warned": rep["warned"]}, ensure_ascii=False))
    for f in rep["failures"][:20]:
        print(f"FAIL {f['name']}: {f['detail']}")
    for w in rep["warnings"][:10]:
        print(f"WARN {w['name']}: {w['detail']}")
    return 0 if rep["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
