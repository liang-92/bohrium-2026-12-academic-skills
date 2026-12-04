#!/usr/bin/env python3
"""可比性回归：样本量差 10 倍时，不得把维度声明为 comparable。

这是合成数据的单元测试，不依赖 examples/corpus。运行：
    python3 scripts/test_comparability.py
预期输出一行 JSON，两个断言均通过，退出码 0。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare


def run(sample_a, sample_b, declared="comparable"):
    dims = [{"dimension_id": "metric_x", "name": "指标 X", "comparability": declared}]
    grid = [
        {"doc_id": "D1", "dimension_id": "metric_x", "status": "reported",
         "context": {"metric": "qmax", "unit": "mg/g", "sample_size": sample_a}},
        {"doc_id": "D2", "dimension_id": "metric_x", "status": "reported",
         "context": {"metric": "qmax", "unit": "mg/g", "sample_size": sample_b}},
    ]
    rows, fails, notes = compare.audit_comparability(dims, grid)
    return rows[0], fails


def main():
    row, fails = run("6", "60")
    assert row["audited"] == "partially_comparable", row
    assert any("sample_size" in f for f in fails), fails
    row2, fails2 = run("6", "8")
    assert not any("sample_size" in f for f in fails2), fails2
    print(json.dumps({
        "case": "sample_size_6_vs_60",
        "audited": row["audited"],
        "failures": fails,
        "near_case": "6_vs_8",
        "near_case_failures": fails2,
        "passed": True,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
