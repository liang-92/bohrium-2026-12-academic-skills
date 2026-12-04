#!/usr/bin/env python3
"""arithmetic.py — 用 Decimal 做真实算术，并回验每个操作数的来源。

为什么必须用它：评分明确考察「预算/时长/样本量/浓度等计算是否有 operands 与来源」。
心算得到的数字无法复核；本脚本把每个操作数绑到 case.json 的具体路径，值对不上就报 mismatch。

用法：
  python3 arithmetic.py --case /input/case.json --spec /app/work/calc_spec.json \
      --out /app/work/arithmetic.json

calc_spec.json 结构：
{
  "entries": [
    {"id": "A1", "label": "v1 检测费用",
     "op": "mul",
     "args": [
        {"value": "48", "unit": "sample", "source": "plans[0].sample_size"},
        {"value": "35", "unit": "CNY/sample", "source": "contracts.resources[0].unit_price_cny_per_sample"}
     ],
     "unit": "CNY",
     "compare": {"op": "<=", "value": "8000", "source": "contracts.budget_cny"}}
  ]
}

op: add / sub / mul / div / ceil_div / pct / max / min / power_n
power_n 的参数依次为 delta, sd, alpha, power, k（k 可省，默认 2），按双侧 Bonferroni 校正反推每组 n。
arg 也可以写 {"ref": "A1"} 引用前一条结果。
source 写 case.json 的相对路径；确实来自设计假设时写 "assumption: 说明"。
"""

import argparse
import json
import sys
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP
from statistics import NormalDist
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

OPS = {"add", "sub", "mul", "div", "ceil_div", "pct", "max", "min", "power_n", "power_achieved"}
CMP = {"<=": lambda a, b: a <= b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b,
       ">": lambda a, b: a > b, "==": lambda a, b: a == b, "=": lambda a, b: a == b}


def dec(x):
    try:
        return Decimal(str(x).strip())
    except (InvalidOperation, ValueError):
        return None


def fmt(d):
    if d is None:
        return ""
    s = format(d.normalize(), "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def resolve(case, arg, results):
    if "ref" in arg:
        ref = results.get(str(arg["ref"]))
        if not ref:
            return {"value": None, "unit": "", "source": f"ref:{arg['ref']}", "verified": "missing_ref"}
        return {"value": ref["result_dec"], "unit": ref["unit"], "source": f"ref:{arg['ref']}", "verified": "ref"}
    src = str(arg.get("source", "")).strip()
    val = dec(arg.get("value"))
    row = {"value": val, "unit": arg.get("unit", ""), "source": src, "source_value": None,
           "verified": "unverified", "note": arg.get("note", "")}
    if src.lower().startswith("assumption"):
        row["verified"] = "assumption"
        if val is None:
            row["verified"] = "bad_value"
        return row
    if not src:
        row["verified"] = "no_source"
        return row
    raw = core.get_path(case, src)
    if raw is None:
        row["verified"] = "missing_source"
        return row
    sd = core.as_decimal(raw)
    row["source_value"] = fmt(sd) if sd is not None else str(raw)
    if sd is None or val is None:
        row["verified"] = "not_numeric"
        return row
    if sd != val:
        row["verified"] = "mismatch"
    else:
        row["verified"] = "verified"
    return row


def norm_unit(u):
    s = str(u or "").strip().lower().replace(" ", "").replace("·", "*").replace("／", "/")
    alias = {"元": "cny", "人民币": "cny", "rmb": "cny", "¥": "cny",
             "天": "day", "days": "day", "d": "day", "小时": "h", "hr": "h", "hrs": "h",
             "分钟": "min", "mins": "min", "秒": "s", "sec": "s",
             "份": "sample", "个": "count", "次": "run", "板": "plate", "孔": "well",
             "微升": "ul", "毫升": "ml", "升": "l", "微克": "ug", "毫克": "mg", "克": "g",
             "摄氏度": "c", "°c": "c", "℃": "c", "转/分": "rpm", "r/min": "rpm"}
    return alias.get(s, s)


def unit_check(op, args, out_unit):
    """只做保守的单位一致性检查：加减法单位必须一致；百分比输出必须是 %。"""
    if op in ("power_n", "power_achieved"):
        return {"status": "not_applicable", "detail": "功效类计算的输入单位不同（效应量/标准差/概率）"}
    units = [norm_unit(a.get("unit")) for a in args if a.get("value") is not None]
    nonempty = [u for u in units if u]
    out = norm_unit(out_unit)
    if op in ("add", "sub", "max", "min"):
        if len(set(nonempty)) > 1:
            return {"status": "conflict", "detail": f"加减法操作数单位不一致：{sorted(set(nonempty))}"}
        if out and nonempty and set(nonempty) != {out}:
            return {"status": "conflict", "detail": f"结果单位 {out} 与操作数单位 {sorted(set(nonempty))} 不一致"}
    if op == "pct" and out and out not in ("%", "percent", "百分比"):
        return {"status": "conflict", "detail": f"百分比结果单位应为 %，实际 {out_unit}"}
    if not nonempty and not out:
        return {"status": "not_applicable", "detail": "未声明单位"}
    return {"status": "consistent" if nonempty and out else "partial", "detail": "单位未发现冲突"}


def compute(op, vals):
    if op == "add":
        return sum(vals, Decimal(0))
    if op == "sub":
        if len(vals) < 2:
            return None
        return vals[0] - sum(vals[1:], Decimal(0))
    if op == "mul":
        out = Decimal(1)
        for v in vals:
            out *= v
        return out
    if op in ("div", "ceil_div", "pct"):
        if len(vals) < 2 or vals[1] == 0:
            return None
        q = vals[0] / vals[1]
        if op == "ceil_div":
            return q.to_integral_value(rounding=ROUND_CEILING)
        if op == "pct":
            return (q * Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return q
    if op == "power_n":
        # args: delta, sd, alpha, power, k(可选，默认 2)；返回每组所需 n（双侧、Bonferroni 校正）
        if len(vals) < 4:
            return None
        delta, sd, alpha, power = (float(vals[0]), float(vals[1]), float(vals[2]), float(vals[3]))
        k = int(vals[4]) if len(vals) >= 5 and vals[4] and vals[4] > 1 else 2
        if delta <= 0 or sd <= 0 or not (0 < alpha < 1) or not (0 < power < 1) or k < 2:
            return None
        alpha_adj = alpha / (k * (k - 1) / 2)
        nd = NormalDist()
        z_a = nd.inv_cdf(1 - alpha_adj / 2)
        z_b = nd.inv_cdf(power)
        n = (2 * (z_a + z_b) ** 2 * sd ** 2 / delta ** 2)
        return Decimal(str(n)).to_integral_value(rounding=ROUND_CEILING)
    if op == "power_achieved":
        # args: delta, sd, alpha, n, k(可选，默认 2)；由每组 n 反算实际功效（与 power_n 互逆）
        if len(vals) < 4:
            return None
        delta, sd, alpha, n = (float(vals[0]), float(vals[1]), float(vals[2]), float(vals[3]))
        k = int(vals[4]) if len(vals) >= 5 and vals[4] and vals[4] > 1 else 2
        if delta <= 0 or sd <= 0 or not (0 < alpha < 1) or n < 2 or k < 2:
            return None
        alpha_adj = alpha / (k * (k - 1) / 2)
        nd = NormalDist()
        z_a = nd.inv_cdf(1 - alpha_adj / 2)
        z = delta / (sd * (2.0 / n) ** 0.5) - z_a
        return Decimal(str(round(nd.cdf(z), 4)))
    if op == "max":
        return max(vals) if vals else None
    if op == "min":
        return min(vals) if vals else None
    return None


OP_SYMBOL = {"add": "+", "sub": "-", "mul": "×", "div": "÷", "ceil_div": "÷(上取整)", "pct": "÷(%)",
             "max": "max", "min": "min", "power_n": "功效反推每组 n",
             "power_achieved": "每组 n 反算实际功效"}


def run_entries(case, entries):
    out, results = [], {}
    for idx, e in enumerate(entries):
        eid = str(e.get("id") or f"A{idx + 1}")
        op = str(e.get("op", "")).lower()
        row = {"id": eid, "label": e.get("label", ""), "op": op, "ok": True, "errors": []}
        if op not in OPS:
            row["ok"] = False
            row["errors"].append(f"unsupported op: {op}")
            out.append(row)
            continue
        args = [resolve(case, a, results) for a in e.get("args", [])]
        ucheck = unit_check(op, args, e.get("unit", ""))
        row["unit_check"] = ucheck
        if ucheck["status"] == "conflict":
            row["ok"] = False
            row["errors"].append("unit check failed: " + ucheck["detail"])
        row["operands"] = [
            {k: (fmt(v) if k == "value" else v) for k, v in a.items()} for a in args
        ]
        bad = [a for a in args if a["verified"] in ("mismatch", "missing_source", "no_source", "bad_value", "not_numeric", "missing_ref")]
        if bad:
            row["ok"] = False
            row["errors"].append("operand source check failed: " + ", ".join(sorted({a["verified"] for a in bad})))
        vals = [a["value"] for a in args if a["value"] is not None]
        if len(vals) != len(args):
            row["ok"] = False
            row["errors"].append("non-numeric operand")
        res = compute(op, vals)
        row["result_dec"] = res
        row["result"] = fmt(res)
        row["unit"] = e.get("unit", "")
        parts = [f"{fmt(a['value'])} {a['unit']}".strip() for a in args]
        row["expression"] = f" {OP_SYMBOL[op]} ".join(parts) + (f" = {fmt(res)} {row['unit']}".rstrip())
        if res is None:
            row["ok"] = False
            row["errors"].append("compute returned None")
        cmp_spec = e.get("compare")
        if isinstance(cmp_spec, dict) and res is not None:
            op_c = str(cmp_spec.get("op", "<="))
            lim = dec(cmp_spec.get("value"))
            lim_src = str(cmp_spec.get("source", ""))
            lim_row = {"source": lim_src, "value": fmt(lim) if lim is not None else cmp_spec.get("value")}
            if lim_src:
                raw = core.get_path(case, lim_src)
                sd = core.as_decimal(raw)
                if sd is None or lim is None or sd != lim:
                    row["ok"] = False
                    row["errors"].append(f"limit source mismatch: {lim_src}")
                    lim_row["verified"] = "mismatch"
                else:
                    lim_row["verified"] = "verified"
                    lim_row["source_value"] = fmt(sd)
            ok_cmp = CMP.get(op_c, lambda a, b: False)(res, lim) if lim is not None else False
            row["compare"] = {"op": op_c, "limit": fmt(lim) if lim is not None else cmp_spec.get("value"),
                              "limit_source": lim_row, "passed": bool(ok_cmp)}
            if not ok_cmp:
                # 比较不成立是「审查发现」，不是算术错误：ok 仍为 True，由调用方判定约束状态。
                row["finding"] = "comparison_failed"
        results[eid] = row
        out.append(row)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--spec", default="/app/work/calc_spec.json")
    ap.add_argument("--out", default="/app/work/arithmetic.json")
    args = ap.parse_args()

    if not Path(args.case).exists():
        print(f"ERROR: case not found: {args.case}", file=sys.stderr)
        return 2
    if not Path(args.spec).exists():
        print(f"ERROR: spec not found: {args.spec}（先按 SKILL.md 写 calc_spec.json）", file=sys.stderr)
        return 2
    spec = core.load_json(args.spec)
    entries = spec.get("entries", spec) if isinstance(spec, dict) else spec
    if not isinstance(entries, list):
        print("ERROR: spec must be a list or {entries: [...]}", file=sys.stderr)
        return 2
    rows = run_entries(core.load_json(args.case), entries)
    summary = {
        "total": len(rows),
        "ok": sum(1 for r in rows if r.get("ok")),
        "failed": sum(1 for r in rows if not r.get("ok")),
        "operands": sum(len(r.get("operands", [])) for r in rows),
        "verified_operands": sum(1 for r in rows for o in r.get("operands", []) if o.get("verified") in ("verified", "ref")),
    }
    core.save_json(args.out, {"summary": summary, "entries": rows})
    print(json.dumps(summary, ensure_ascii=False))
    if summary["failed"]:
        for r in rows:
            if not r.get("ok"):
                print(f"FAIL {r['id']}: {'; '.join(r.get('errors', []))}")
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
