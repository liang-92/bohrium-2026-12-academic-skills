#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对“命中未入库”规则做最小单元断言。"""

import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import coverage  # noqa: E402
import run  # noqa: E402


def main():
    ref = {"ref_id": "R-selftest", "title": "A perovskite nanocrystal stability study",
           "doi": "10.0000/selftest.001", "year": 2021, "language": "en"}
    hit = [{"record_id": "rec-selftest", "doi": "10.0000/selftest.001",
            "title": "A perovskite nanocrystal stability study", "source_log": []}]
    typ, cause, detail, ev, _ = coverage.classify_miss(
        ref, hit, [], {"imported_dois": set(), "pending_dois": set(), "pool_dois": set()},
        {"crossref", "europepmc"}, set())
    assert (typ, cause) == ("not_indexed", "local_import_lag"), (typ, cause)
    assert ev and ev[-1].get("quote") == "10.0000/selftest.001", ev
    typ3, cause3, _, _, _ = coverage.classify_miss(
        ref, [], [], {"imported_dois": set(),
                       "pool_dois": {"10.0000/selftest.001"}},
        {"crossref", "europepmc"}, set())
    assert (typ3, cause3) == ("not_indexed", "local_import_lag"), (typ3, cause3)
    typ2, cause2, _, _, _ = coverage.classify_miss(
        ref, hit, [], {"imported_dois": {"10.0000/selftest.001"}}, {"crossref", "europepmc"}, set())
    assert cause2 != "local_import_lag", (typ2, cause2)
    doi_only = {"ref_id": "R-no-title", "title": "", "doi": "10.0000/selftest.002",
                "year": 2022, "status": "active", "match": {"status": "not_found"}}
    plans = run.plan_supplement([doi_only], [], [])
    assert plans and plans[0].get("planned_query") == "10.0000/selftest.002", plans
    assert plans[0].get("purpose") and plans[0].get("note"), plans[0]
    assert not os.path.isabs(run.display_path(os.path.join(ROOT, "examples", "example_case")))
    print("PASS 命中未入库与 DOI-only 补检：规则、planned_query、可移植 provenance")
    return 0


if __name__ == "__main__":
    sys.exit(main())
