#!/usr/bin/env python3
"""test_examples.py — 三套示例的自动回归。

一次跑 full / negative / baseline，分别对照：
- full：status=success、selfcheck 162/0/0、power 与 example_power.json 一致；
- negative：status=partial、selfcheck 128/7、9 个 consistency 失败键；
- baseline：status=partial、baseline_auto、missing_info 4 项、2 硬失败 + 4 WARN、selfcheck 95/0/5。
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def run(name, extra, tmp, case="example_case.json"):
    work = Path(tmp) / name / "w"
    out = Path(tmp) / name / "o"
    cmd = [PY, str(ROOT / "scripts" / "run_all.py"),
           "--case", str(ROOT / "examples" / case),
           "--task", str(ROOT / "examples" / "task.md"),
           "--work", str(work), "--out", str(out),
           "--power-spec", str(ROOT / "examples" / "example_power_spec.json"),
           "--example"] + extra
    proc = subprocess.run(cmd, capture_output=True, text=True)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    check = json.loads((out / "selfcheck.json").read_text(encoding="utf-8"))
    return {"exit": proc.returncode, "result": result, "selfcheck": check,
            "stderr": proc.stderr[-800:]}


def selfcheck_tuple(check):
    return (check.get("passed"), check.get("failed"), check.get("warned"))


def main():
    checks = []
    with tempfile.TemporaryDirectory(prefix="ex08_") as tmp:
        full = run("full", ["--fill", str(ROOT / "examples" / "example_fill.json")], tmp)
        checks.append(("full_status", full["result"].get("status") == "success", full["result"].get("status")))
        checks.append(("full_selfcheck", selfcheck_tuple(full["selfcheck"]) == (162, 0, 0), selfcheck_tuple(full["selfcheck"])))
        exp_power = json.loads((ROOT / "examples" / "example_power.json").read_text(encoding="utf-8"))
        act_power = full["result"].get("power_analysis") or {}
        power_keys = ("design", "k", "n_per_group", "n_total", "achieved_power", "power_target")
        checks.append(("full_power", all(act_power.get(k) == exp_power.get(k) for k in power_keys),
                       {k: act_power.get(k) for k in power_keys}))

        neg = run("negative", ["--fill", str(ROOT / "examples" / "example_negative_fill.json")], tmp,
                  case="example_negative_case.json")
        neg_fail = neg["result"].get("checks", {}).get("consistency_failures", [])
        checks.append(("negative_status", neg["result"].get("status") == "partial", neg["result"].get("status")))
        checks.append(("negative_selfcheck", selfcheck_tuple(neg["selfcheck"]) == (128, 7, 0), selfcheck_tuple(neg["selfcheck"])))
        checks.append(("negative_failures", len(neg_fail) == 9, len(neg_fail)))
        exp_neg = json.loads((ROOT / "examples" / "example_negative_expected.json").read_text(encoding="utf-8"))
        for key in exp_neg.get("expected", {}).get("checks.consistency_failures_include", []):
            checks.append((f"negative_{key}", any(str(f).startswith(key + ":") for f in neg_fail), ""))

        base = run("baseline", [], tmp)
        bchecks = base["result"].get("checks", {})
        checks.append(("baseline_status", base["result"].get("status") == "partial", base["result"].get("status")))
        checks.append(("baseline_auto", base["result"].get("baseline_auto") is True, base["result"].get("baseline_auto")))
        checks.append(("baseline_missing_info", len(base["result"].get("missing_info", [])) == 4, len(base["result"].get("missing_info", []))))
        checks.append(("baseline_failures", len(bchecks.get("consistency_failures", [])) == 2, len(bchecks.get("consistency_failures", []))))
        checks.append(("baseline_warnings", len(bchecks.get("consistency_warnings", [])) == 4, len(bchecks.get("consistency_warnings", []))))
        exp_base = json.loads((ROOT / "examples" / "example_baseline_expected.json").read_text(encoding="utf-8")).get("expected", {})
        checks.append(("baseline_expected_status", base["result"].get("status") == exp_base.get("status"), base["result"].get("status")))
        checks.append(("baseline_expected_missing", len(base["result"].get("missing_info", [])) == exp_base.get("missing_info_items"), len(base["result"].get("missing_info", []))))
        checks.append(("baseline_expected_failures", len(bchecks.get("consistency_failures", [])) == exp_base.get("checks.consistency_failures_count"), len(bchecks.get("consistency_failures", []))))
        checks.append(("baseline_expected_warnings", len(bchecks.get("consistency_warnings", [])) == exp_base.get("checks.consistency_warnings_count"), len(bchecks.get("consistency_warnings", []))))
        exp_sc = exp_base.get("selfcheck", {})
        checks.append(("baseline_expected_selfcheck", selfcheck_tuple(base["selfcheck"]) == (exp_sc.get("passed"), exp_sc.get("failed"), exp_sc.get("warned")), selfcheck_tuple(base["selfcheck"])))

    bad = [{"name": n, "got": got} for n, ok, got in checks if not ok]
    print(json.dumps({"passed": not bad, "total": len(checks), "failed": bad}, ensure_ascii=False))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())


