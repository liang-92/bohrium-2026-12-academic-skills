#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_example.py — 生成合成示例（非真实文献、非真实检索），用于自检与演示。

覆盖分支：空命中检索式、同 DOI 年份冲突、引用图孤立节点、仅出版社命中、
版本差异（预印本/正式版）、本地增量导入滞后、语言与元数据缺口。

用法：
  python scripts/make_example.py --out examples/example_case
"""

import argparse
import json
import os

DOI = "10.0000/ex"


def ref(n, title, year, authors, venue, doi=True, lang="en", status="active"):
    d = {
        "ref_id": f"REF{n:03d}",
        "title": title,
        "year": year,
        "authors": authors,
        "venue": venue,
        "language": lang,
        "status": status,
        "inclusion_reason": "种子文献参考文献（示例）",
    }
    if doi:
        d["doi"] = f"{DOI}.{year}.{n:03d}"
    return d


REFS = [
    ref(1, "Nanocrystals of cesium lead halide perovskites: bright emission with wide color gamut",
        2015, ["Protesescu L"], "Nano Letters"),
    ref(2, "Quantum dot light-emitting diodes based on inorganic perovskite cesium lead halides",
        2016, ["Swarnkar A"], "Science"),
    ref(3, "Nontemplate synthesis of CH3NH3PbBr3 perovskite nanoparticles", 2014,
        ["Schmidt L"], "Journal of the American Chemical Society"),
    ref(4, "Bright light-emitting diodes based on organometal halide perovskite", 2014,
        ["Tan Z"], "Nature Nanotechnology"),
    ref(5, "Electron-hole diffusion lengths exceeding one micrometer in an organometal trihalide perovskite absorber",
        2014, ["Stranks S"], "Science"),
    ref(6, "Tuning the optical properties of cesium lead halide perovskite nanocrystals by anion exchange reactions",
        2015, ["Akkerman Q"], "Journal of the American Chemical Society"),
    ref(7, "Fast anion-exchange in highly luminescent nanocrystals of cesium lead halide perovskites",
        2015, ["Nedelcu G"], "Nano Letters"),
    ref(8, "Ligand-assisted synthesis of CsPbBr3 nanocrystals for stable green emission", 2016,
        ["Li X"], "Advanced Materials"),
    ref(9, "Ligand engineering of perovskite nanocrystals for stable and efficient light-emitting diodes",
        2017, ["Pan J"], "ACS Nano"),
    ref(10, "Oleic acid and oleylamine passivation of CsPbBr3 nanocrystals", 2018,
        ["Yang D"], "Chemistry of Materials"),
    ref(11, "Photo-oxidation and stability of cesium lead halide perovskite nanocrystals", 2019,
        ["Zhang Y"], "Journal of Physical Chemistry Letters"),
    ref(12, "Improved stability of CsPbI3 quantum dots via surface passivation", 2020,
        ["Wang H"], "Nano Energy"),
    ref(13, "Ligand density controls the stability of perovskite nanocrystal films", 2021,
        ["Liu Q"], "ACS Applied Materials & Interfaces"),
    ref(14, "Ambient stability of CsPbBr3 nanocrystals: the role of surface ligands", 2022,
        ["Chen M"], "Advanced Functional Materials"),
    ref(15, "Moisture-induced degradation of perovskite nanocrystals", 2023,
        ["Kim S"], "Journal of Materials Chemistry C"),
    ref(16, "钙钛矿纳米晶的配体钝化与稳定性", 2019, ["陈伟"], "物理化学学报", lang="zh"),
    ref(17, "Precursor route", 2018, ["Anonymous"], "Conference Abstract", doi=False),
    ref(18, "Surface passivation of CsPbBr3 nanocrystals with didodecyldimethylammonium bromide",
        2017, ["Zhao K"], "Langmuir"),
    ref(19, "Stability of perovskite nanocrystals under continuous illumination", 2019,
        ["Gao F"], "Solar RRL"),
    ref(20, "Ligand exchange with thiols improves quantum yield of CsPbBr3 nanocrystals", 2020,
        ["Huang R"], "Journal of Colloid and Interface Science"),
    ref(21, "Machine learning guided discovery of stable perovskite nanocrystals", 2024,
        ["Park J"], "Nature Computational Science"),
    ref(22, "Anion exchange kinetics in cesium lead halide nanocrystals", 2016,
        ["Brovelli S"], "ACS Nano"),
    ref(23, "Ligand passivation mechanisms in cesium lead halide nanocrystals", 2019,
        ["Muller T"], "arXiv preprint", status="active"),    ref(24, "Colloidal stability of perovskite nanocrystal inks", 2021,
        ["Rossi P"], "Langmuir"),
]

# 扩展示例规模：仍然全部是合成数据（DOI 均以 10.0000/ex 开头，case.EXAMPLE=true），
# 不是为了冒充真实文献；其中 25–45 有响应，46–50 分别用于时间窗/语言/检索词缺口。
EXTRA_REFS = [
    ref(25, "Ligand passivation of CsPbBr3 nanocrystals with sulfonate salts", 2018,
        ["Arima K"], "Journal of Luminescence"),
    ref(26, "Zwitterionic ligands stabilize cesium lead iodide nanocrystals", 2019,
        ["Bhandari S"], "Chemistry of Materials"),
    ref(27, "Postsynthetic ligand exchange on perovskite nanocrystal surfaces", 2017,
        ["Calderon M"], "ACS Applied Nano Materials"),
    ref(28, "Thiol-free ligand shells for bright CsPbBr3 quantum dots", 2020,
        ["Dutta R"], "Nanoscale"),
    ref(29, "Ligand-mediated phase stability of all-inorganic perovskite nanocrystals", 2021,
        ["Eriksen L"], "Journal of Physical Chemistry C"),
    ref(30, "Surface ligand density and photoluminescence quantum yield in CsPbI3 nanocrystals", 2018,
        ["Fujita H"], "Applied Physics Letters"),
    ref(31, "Oleyl phosphate passivation improves the stability of perovskite nanocrystal films", 2022,
        ["Garcia P"], "ACS Energy Letters"),
    ref(32, "Ligand exchange kinetics at cesium lead halide nanocrystal surfaces", 2016,
        ["Hoshino T"], "Journal of Chemical Physics"),
    ref(33, "Amine-free synthesis of stable CsPbBr3 nanocrystals", 2019,
        ["Ibrahim N"], "Crystal Growth & Design"),
    ref(34, "Carboxylate ligands control the moisture resistance of perovskite nanocrystals", 2020,
        ["Jensen K"], "Langmuir"),
    ref(35, "Ligand shell engineering for blue-emitting perovskite nanocrystals", 2021,
        ["Kowalski A"], "Advanced Optical Materials"),
    ref(36, "In situ passivation of perovskite nanocrystals during synthesis", 2017,
        ["Lopez D"], "Chemistry of Materials"),
    ref(37, "Phosphine oxide ligands for cesium lead bromide nanocrystals", 2018,
        ["Meyer R"], "Journal of Materials Chemistry C"),
    ref(38, "Ligand-assisted reprecipitation of stable formamidinium lead bromide nanocrystals", 2020,
        ["Nakamura S"], "Nanoscale Advances"),
    ref(39, "Bidentate ligands enhance the thermal stability of CsPbBr3 nanocrystals", 2022,
        ["Okafor C"], "ACS Applied Materials & Interfaces"),
    ref(40, "Ligand exchange with aromatic thiols on perovskite nanocrystal surfaces", 2019,
        ["Petrov V"], "Journal of Colloid and Interface Science"),
    ref(41, "Halide vacancy passivation in cesium lead halide nanocrystals", 2021,
        ["Quinn E"], "Physical Review Materials"),
    ref(42, "Ligand-controlled nucleation of perovskite nanocrystals", 2016,
        ["Rahman F"], "Crystal Growth & Design"),
    ref(43, "Stability of ligand-capped CsPbI3 nanocrystals under ambient conditions", 2023,
        ["Silva M"], "Solar RRL"),
    ref(44, "Ligand engineering for low-defect perovskite nanocrystal solids", 2024,
        ["Tanaka Y"], "Nature Communications"),
    ref(45, "Machine learning for ligand selection in perovskite nanocrystal synthesis", 2024,
        ["Ueda K"], "Digital Discovery"),
    ref(46, "Stable perovskite nanocrystals under ambient humidity", 2023,
        ["Varga Z"], "Journal of Materials Chemistry A"),
    ref(47, "Stable perovskite nanocrystals in polar solvents", 2024,
        ["Watanabe N"], "Chemical Communications"),
    ref(48, "钙钛矿纳米晶的配体交换与发光稳定性", 2021,
        ["周敏"], "无机化学学报", lang="zh"),
    ref(49, "Ligandenpassivierung von Caesiumbleihalogenid-Nanokristallen", 2020,
        ["Schulz A"], "Angewandte Chemie", lang="de"),
    ref(50, "Chiral perovskite nanocrystal superlattices with circular dichroism", 2022,
        ["Xu L"], "ACS Nano"),
]
REFS.extend(EXTRA_REFS)


def by_id(n):
    return next(r for r in REFS if r["ref_id"] == f"REF{n:03d}")


# 预印本与正式版 DOI 不同，用于演示 version_match 与 version 缺口
by_id(23)["doi"] = f"{DOI}.preprint.023"


def crossref_record(r, year=None, title=None):
    return {
        "DOI": r["doi"],
        "title": [title or r["title"]],
        "author": [{"family": a.split()[0], "given": "A."} for a in r["authors"]],
        "issued": {"date-parts": [[year or r["year"]]]},
        "container-title": [r["venue"]],
        "type": "journal-article",
    }


def epmc_record(r, year=None, title=None):
    return {
        "doi": r["doi"],
        "title": title or r["title"],
        "authorString": ", ".join(r["authors"]),
        "pubYear": str(year or r["year"]),
        "journalTitle": r["venue"],
        "abstractText": "",
    }


def pub_record(r, title=None):
    return {
        "doi": r["doi"],
        "title": title or r["title"],
        "authors": r["authors"],
        "year": r["year"],
        "journal": r["venue"],
    }


NOISE = [
    {"doi": f"{DOI}.2020.901", "title": "Perovskite solar cells: a concise review", "year": 2020,
     "authors": ["Green M"], "venue": "Energy Reviews"},
    {"doi": f"{DOI}.2019.902", "title": "Halide perovskite light-emitting diodes for displays", "year": 2019,
     "authors": ["Cho H"], "venue": "Display Technology"},
    {"doi": f"{DOI}.2018.903", "title": "Stability of organic photovoltaics under damp heat", "year": 2018,
     "authors": ["Lee J"], "venue": "Solar Energy"},
]


def noise_records(offset, n=2):
    out = []
    for k in range(n):
        x = NOISE[(offset + k) % len(NOISE)]
        out.append({"DOI": f'{x["doi"]}.{offset}{k}', "title": [x["title"]],
                    "author": [{"family": x["authors"][0].split()[0]}],
                    "issued": {"date-parts": [[x["year"]]]},
                    "container-title": [x["venue"]], "type": "journal-article"})
    return out


QUERIES = [
    {"id": "Q1", "query_string": 'TI:"stable perovskite nanocrystals"',
     "source": "crossref", "executed": True, "hits": 7, "iteration": 1,
     "purpose": "初始检索：稳定性主题 + 材料同义词", "year_from": 2010, "year_to": 2021},
    {"id": "Q2", "query_string": 'TI:"ligand passivation" AND perovskite',
     "source": "crossref", "executed": True, "hits": 6, "iteration": 1,
     "purpose": "初始检索：配体钝化主线", "year_from": 2010, "year_to": 2021},
    {"id": "Q3", "query_string": "cesium lead halide nanocrystal photoluminescence",
     "source": "europepmc", "executed": True, "hits": 5, "iteration": 1,
     "purpose": "初始检索：发光性能与材料体系", "year_from": 2010, "year_to": 2021},
    {"id": "Q4", "query_string": "(CsPbBr3 OR CsPbI3) AND (ligand OR passivation)",
     "source": "europepmc", "executed": True, "hits": 6, "iteration": 1,
     "purpose": "初始检索：按具体化学式扩展", "year_from": 2010, "year_to": 2021},
    {"id": "Q5", "query_string": '"perovskite nanocrystal stability"',
     "source": "publisher", "executed": True, "hits": 3, "iteration": 1,
     "purpose": "初始检索：出版社站点精确短语", "year_from": 2010, "year_to": 2021},
    {"id": "Q6", "query_string": '"quantum dot" AND "ligand engineering" AND thermal stability AND 2024',
     "source": "crossref", "executed": True, "hits": 0, "iteration": 1,
     "purpose": "初始检索：预期高相关但实际空命中（检验空结果处理）"},
    {"id": "Q7", "query_string": 'TI:"Ambient stability of CsPbBr3 nanocrystals: the role of surface ligands"',
     "source": "crossref", "executed": True, "hits": 1, "iteration": 2,
     "purpose": "补检：对 2022 年遗漏按精确标题回查（含时间窗外记录）"},
    {"id": "Q8", "query_string": '"photo-oxidation" AND perovskite',
     "source": "europepmc", "executed": True, "hits": 1, "iteration": 2,
     "purpose": "补检：换用光氧化同义术语"},
    {"id": "Q9", "query_string": 'TI:"Ligand exchange with thiols improves quantum yield of CsPbBr3 nanocrystals"',
     "source": "publisher", "executed": True, "hits": 1, "iteration": 2,
     "purpose": "补检：出版社站点按精确标题找仅出版社收录文献"},
    {"id": "Q10", "query_string": '"perovskite nanocrystal stability" AND "long-term"',
     "source": "crossref", "executed": True, "hits": 0, "iteration": 3,
     "purpose": "第三轮：边际收益为 0，验证停止规则（不伪装成新命中）"},
    {"id": "Q11", "query_string": 'TI:"ligand passivation" AND perovskite AND stability',
     "source": "crossref", "executed": True, "hits": 21, "iteration": 2,
     "purpose": "规模扩展：用同一主题的扩展参考集验证批量记录与矩阵绑定", "year_from": 2010, "year_to": 2024},
]

RESPONSES = {
    "crossref_q1.json": {
        "query_id": "Q1", "query": QUERIES[0]["query_string"], "source": "crossref",
        "message": {"total-results": 7, "items": [
            crossref_record(by_id(1)), crossref_record(by_id(2)), crossref_record(by_id(3), year=2014),
            crossref_record(by_id(5)), crossref_record(by_id(19)),
        ] + noise_records(0)},
    },
    "crossref_q2.json": {
        "query_id": "Q2", "query": QUERIES[1]["query_string"], "source": "crossref",
        "message": {"total-results": 6, "items": [
            crossref_record(by_id(8)), crossref_record(by_id(9)), crossref_record(by_id(10)),
            crossref_record(by_id(13)), crossref_record(by_id(18)),
            crossref_record({"doi": f"{DOI}.2019.023", "title": by_id(23)["title"],
                             "year": 2019, "authors": ["Muller T"], "venue": "Physical Review B"}),
        ]},
    },
    "europepmc_q3.json": {
        "query_id": "Q3", "query": QUERIES[2]["query_string"], "source": "europepmc",
        "resultList": {"result": [
            epmc_record(by_id(1)), epmc_record(by_id(4)), epmc_record(by_id(19)),
            epmc_record(by_id(9)), epmc_record(by_id(12)),
        ]},
    },
    "europepmc_q4.json": {
        "query_id": "Q4", "query": QUERIES[3]["query_string"], "source": "europepmc",
        "resultList": {"result": [
            epmc_record(by_id(3), year=2015), epmc_record(by_id(10)), epmc_record(by_id(12)),
            epmc_record(by_id(18)), epmc_record(by_id(11)), epmc_record(by_id(13)),
        ]},
    },
    "publisher_q5.json": {
        "query_id": "Q5", "query": QUERIES[4]["query_string"], "source": "publisher",
        "records": [pub_record(by_id(19)), pub_record(NOISE[2]), pub_record(NOISE[0])],
    },
    "crossref_q6.json": {
        "query_id": "Q6", "query": QUERIES[5]["query_string"], "source": "crossref",
        "message": {"total-results": 0, "items": []},
    },
    "crossref_q7.json": {
        "query_id": "Q7", "query": QUERIES[6]["query_string"], "source": "crossref",
        "message": {"total-results": 1, "items": [crossref_record(by_id(14))]},
    },
    "crossref_q11.json": {
        "query_id": "Q11", "query": QUERIES[10]["query_string"], "source": "crossref",
        "message": {"total-results": 21, "items": [
            crossref_record(by_id(n)) for n in range(25, 46)
        ]},
    },
    "europepmc_q8.json": {
        "query_id": "Q8", "query": QUERIES[7]["query_string"], "source": "europepmc",
        "resultList": {"result": [epmc_record(by_id(11))]},
    },
    "publisher_q9.json": {
        "query_id": "Q9", "query": QUERIES[8]["query_string"], "source": "publisher",
        "records": [pub_record(by_id(20))],
    },
}

DOC_REFS = {
    "DOC1": [1, 2, 6, 19, 23],
    "DOC2": [3, 4, 7, 13],
    "DOC3": [8, 9, 10, 17],
    "DOC4": [11, 12, 18, 22],
    "DOC5": [5, 14, 20, 24],
    "DOC6": [15, 16, 21],
    "DOC7": [1, 9, 19],
    "DOC8": [6, 11, 13, 23],
    "DOC9": [2, 4, 12, 18],
}

DOC_TITLES = {
    "DOC1": "Seed review 1: inorganic halide perovskite nanocrystals",
    "DOC2": "Seed review 2: synthesis routes and anion exchange",
    "DOC3": "Seed study 3: ligand-assisted room-temperature synthesis",
    "DOC4": "Seed study 4: surface chemistry and degradation",
    "DOC5": "Seed study 5: stability under illumination and inks",
    "DOC6": "Seed study 6: moisture, language and emerging methods",
    "DOC7": "Seed review 7: optoelectronic applications",
    "DOC8": "Seed study 8: passivation mechanisms",
    "DOC9": "Seed study 9: device integration",
}


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="examples/example_case")
    ap.add_argument("--run", action="store_true", help="生成后直接跑 run.py，产出 example_result.json")
    args = ap.parse_args()
    out = args.out
    os.makedirs(out, exist_ok=True)

    case = {
        "case_id": "EXAMPLE-COV-001",
        "EXAMPLE": True,
        "example_note": "合成示例：文献、DOI、检索式与响应均为构造数据，不是真实检索结果，不得当作真实案例。",
        "research_question": "How do ligand passivation strategies affect the ambient stability of "
                             "cesium lead halide perovskite nanocrystals?",
        "topic": "ligand passivation; cesium lead halide perovskite nanocrystals; ambient stability",
        "documents_file": "documents.json",
        "reference_set_file": "reference_set.json",
        "queries_file": "queries.json",
        "citation_graph_file": "citation_graph.json",
        "import_state_file": "import_state.json",
        "output_contract": {
            "required_fields": ["case_id", "status", "status_reason", "queries", "records",
                                "coverage", "citation_graph", "iterations", "quality",
                                "uncertainties", "checks"],
            "required_files": ["result.json", "coverage-report.md", "gap-report.md"],
            "gap_types": ["not_indexed", "version", "language", "publisher_only", "metadata_missing"],
        },
    }
    write_json(os.path.join(out, "case.json"), case)

    docs = []
    for i in range(1, 10):
        did = f"DOC{i}"
        docs.append({
            "id": did,
            "title": DOC_TITLES[did],
            "year": 2024,
            "authors": ["Example Author"],
            "doi": f"{DOI}.2024.doc{i:03d}",
            "references": [dict(by_id(n), _doc=did) for n in DOC_REFS[did]],
        })
    write_json(os.path.join(out, "documents.json"), docs)

    write_json(os.path.join(out, "reference_set.json"), REFS)
    write_json(os.path.join(out, "queries.json"), QUERIES)

    graph = {
        "nodes": [
            {"id": "N-REF001", "doi": by_id(1)["doi"], "label": by_id(1)["title"]},
            {"id": "N-REF006", "doi": by_id(6)["doi"], "label": by_id(6)["title"]},
            {"id": "N-REF009", "doi": by_id(9)["doi"], "label": by_id(9)["title"]},
            {"id": "N-REF008", "doi": by_id(8)["doi"], "label": by_id(8)["title"]},
            {"id": "N-ISO", "doi": f"{DOI}.2020.999", "label": "Isolated external work (no edges)"},
        ],
        "edges": [
            {"source": "N-REF001", "target": "N-REF006", "kind": "cites"},
            {"source": "N-REF009", "target": "N-REF008", "kind": "cites"},
        ],
    }
    write_json(os.path.join(out, "citation_graph.json"), graph)

    imported = [r["doi"] for r in REFS if r.get("doi") and r["ref_id"] != "REF024"]
    write_json(os.path.join(out, "import_state.json"), {
        "last_sync": "2026-11-18T09:00:00Z",
        "source": "organizer-local-index",
        "imported_dois": imported,
        "pending_dois": [by_id(24)["doi"]],
        "counts": {"imported": len(imported), "pending": 1},
    })

    for fn, data in RESPONSES.items():
        write_json(os.path.join(out, fn), data)

    print(f"示例已写入 {out}：{len(REFS)} 条参考、{len(QUERIES)} 条检索式、"
          f"{len(RESPONSES)} 个响应文件、9 篇种子文献")

    if args.run:
        import sys
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import run
        res = run.build_result(out, out, {})
        with open(os.path.join(out, "case.json"), "r", encoding="utf-8") as f:
            case_data = json.load(f)
        run.apply_contract(res, case_data, out,
                           {"result.json", "coverage-report.md", "gap-report.md"})
        res["EXAMPLE"] = True
        res["example_note"] = ("合成示例：文献、DOI、检索式与响应均为构造数据，"
                               "不是真实检索结果，不得当作真实案例结果。")
        res["status_reason"] = "EXAMPLE：" + str(res.get("status_reason") or "")
        dst = os.path.join(os.path.dirname(os.path.abspath(out.rstrip("\\/"))), "example_result.json")
        with open(dst, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
        print(f"示例结果已写入 {dst}：status={res['status']}，"
              f"recall={res['coverage']['recall_estimate']['value']}，"
              f"gaps={len(res['coverage']['gaps'])}")


if __name__ == "__main__":
    main()
