#!/usr/bin/env python3
"""core.py — 离线可跑的通用工具（仅标准库）。

被 parse_case.py / arithmetic.py / feasibility.py / build_result.py / selfcheck.py 共用：
1) 文本归一化与原文引句回验（防止编造引句）；
2) JSON 路径解析与数值清单（所有数量都带来源路径）；
3) 案件元素探测（方案列表、参数域、合同数值、输出契约）。

设计原则：不假设 case.json 的字段名。先枚举实际字段，再按结构特征识别；
识别不到就返回空并在 status_reason 里写明，不猜内容。
"""

import difflib
import json
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path

# ---------- 读写 ----------


def read_text(path):
    p = Path(path)
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return p.read_text(encoding=enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return p.read_bytes().decode("utf-8", "ignore")


def load_json(path):
    return json.loads(read_text(path))


def save_json(path, obj, indent=2):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=indent, default=safe_json_default), encoding="utf-8")
    return str(p)


def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return str(p)


# ---------- 文本归一化与引句回验 ----------

_PUNCT = re.compile(
    r"[\s\u3000\u00a0·,，.。;；:：!！?？\"'“”‘’()（）\[\]【】{}<>《》〈〉—–\-_/\\|*#%$@^&+=~`]+"
)


def norm(s):
    """归一化用于比对：全角转半角、小写、去空白与标点。"""
    if s is None:
        return ""
    return _PUNCT.sub("", unicodedata.normalize("NFKC", str(s)).lower())


def flatten_strings(obj, path=""):
    """产出 (json_path, string)。"""
    out = []
    if isinstance(obj, str):
        out.append((path, obj))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            child = f"{path}.{k}" if path else str(k)
            out.extend(flatten_strings(v, child))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.extend(flatten_strings(v, f"{path}[{i}]"))
    return out


def text_blob(obj, sep="\n"):
    return sep.join(s for _, s in flatten_strings(obj) if s and s.strip())


def verify_quote(quote, obj, min_ratio=0.82):
    """回验引句是否真的出现在 obj 的字符串里。

    返回 status=exact | near | missing；path 是命中的 JSON 位置（能命中时）。
    near 表示去掉标点后不是逐字子串，但最长公共片段覆盖 >= min_ratio。
    """
    nq = norm(quote)
    if not nq:
        return {"status": "missing", "ratio": 0.0, "path": "", "reason": "empty quote"}
    rows = flatten_strings(obj)
    for p, s in rows:
        if nq in norm(s):
            return {"status": "exact", "ratio": 1.0, "path": p, "reason": "substring of a single field"}
    nt = norm(text_blob(obj))
    if nq in nt:
        return {"status": "exact", "ratio": 1.0, "path": "", "reason": "substring of concatenated text"}
    best_path, best_ratio = "", 0.0
    for p, s in rows:
        ns_ = norm(s)
        if not ns_:
            continue
        if abs(len(ns_) - len(nq)) > max(40, len(nq)):
            continue
        r = difflib.SequenceMatcher(None, nq, ns_).ratio()
        if r > best_ratio:
            best_path, best_ratio = p, r
    if nt:
        m = difflib.SequenceMatcher(None, nq, nt).find_longest_match(0, len(nq), 0, len(nt))
        r = m.size / len(nq)
        if r > best_ratio:
            best_ratio, best_path = r, best_path or "<spanning fields>"
    if best_ratio >= min_ratio:
        return {"status": "near", "ratio": round(best_ratio, 3), "path": best_path, "reason": "fuzzy match"}
    return {"status": "missing", "ratio": round(best_ratio, 3), "path": best_path, "reason": "not found"}


def locate_quote(quote, records):
    """在一组 {id, obj} 记录里定位引句，返回 (record_id, path, status)。"""
    best = ("", "", "missing", 0.0)
    for rec in records:
        r = verify_quote(quote, rec.get("obj"))
        if r["status"] == "exact":
            return rec.get("id", ""), r["path"], "exact", 1.0
        if r["ratio"] > best[3]:
            best = (rec.get("id", ""), r["path"], r["status"], r["ratio"])
    return best


# ---------- JSON 路径 ----------


def _tokens(path):
    toks = []
    buf = ""
    i = 0
    while i < len(path):
        c = path[i]
        if c == ".":
            if buf:
                toks.append(("key", buf))
                buf = ""
        elif c == "[":
            if buf:
                toks.append(("key", buf))
                buf = ""
            j = path.find("]", i)
            if j == -1:
                return None
            try:
                toks.append(("idx", int(path[i + 1 : j])))
            except ValueError:
                return None
            i = j
        else:
            buf += c
        i += 1
    if buf:
        toks.append(("key", buf))
    return toks


def get_path(obj, path, default=None):
    """解析形如 plans[0].steps[2].duration_days 的路径。"""
    if not path:
        return default
    toks = _tokens(path.lstrip("."))
    if toks is None:
        return default
    cur = obj
    for kind, val in toks:
        if kind == "key":
            if isinstance(cur, dict) and val in cur:
                cur = cur[val]
            else:
                return default
        else:
            if isinstance(cur, list) and -len(cur) <= val < len(cur):
                cur = cur[val]
            else:
                return default
    return cur


def join_path(base, key):
    if isinstance(key, int):
        return f"{base}[{key}]"
    return f"{base}.{key}" if base else str(key)


def iter_leaves(obj, path=""):
    """产出 (path, value)，只到标量层。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from iter_leaves(v, join_path(path, k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from iter_leaves(v, join_path(path, i))
    else:
        yield path, obj


# ---------- 数值与单位 ----------

_NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
_UNIT_HINTS = [
    ("cny", "CNY"), ("rmb", "CNY"), ("usd", "USD"), ("eur", "EUR"),
    ("元", "CNY"), ("美元", "USD"), ("欧元", "EUR"),
    ("day", "day"), ("days", "day"), ("天", "day"), ("d)", "day"),
    ("hour", "h"), ("hr", "h"), ("hours", "h"), ("小时", "h"), ("h)", "h"),
    ("min", "min"), ("分钟", "min"), ("week", "week"), ("周", "week"),
    ("ml", "mL"), ("l)", "L"), ("μl", "uL"), ("ul", "uL"), ("l/min", "L/min"),
    ("mg", "mg"), ("g)", "g"), ("kg", "kg"), ("μg", "ug"), ("ug", "ug"),
    ("mg/l", "mg/L"), ("g/l", "g/L"), ("mmol", "mmol"), ("mol", "mol"),
    ("mm", "mm"), ("cm", "cm"), ("nm", "nm"), ("μm", "um"), ("um", "um"),
    ("°c", "C"), ("c)", "C"), ("℃", "C"), ("k)", "K"),
    ("rpm", "rpm"), ("v)", "V"), ("mv", "mV"), ("ma", "mA"), ("w)", "W"),
    ("bar", "bar"), ("mpa", "MPa"), ("kpa", "kPa"), ("pa", "Pa"),
    ("ph", "pH"), ("%", "%"),
]


def unit_of(raw, key=""):
    text = f"{raw} {key}".lower()
    for hint, unit in _UNIT_HINTS:
        if hint in text:
            return unit
    return ""


_KIND_RULES = [
    ("money", re.compile(r"price|cost|rate|fee|budget|amount|charge|quote|spend|cny|usd|rmb|价格|单价|费用|预算|金额|报价|成本")),
    ("time", re.compile(r"lead|duration|days?$|hours?$|week|wait|turnaround|timeline|deadline|schedule|booking|周期|时长|等待|排期|工期|交付|提前|截止|期限")),
    ("param", re.compile(r"temp|ph\b|pressure|concentration|dose|speed|rpm|voltage|current|power|flow|ratio|factor|volume|mass|浓度|温度|压力|转速|电压|剂量|流量|体积|稀释")),
    ("count", re.compile(r"(^|[\s._])(n_samples|sample_size|sample_count|samples|replicates|repeat|count|qty|quantity|capacity|stock|available|plates|number_of)([\s._]|$)|样本量|样本数|数量|库存|产能|重复|可用")),
]


def kind_of(path, label=""):
    text = f"{path} {label}".lower()
    for kind, rx in _KIND_RULES:
        if rx.search(text):
            return kind
    return "other"


def as_decimal(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, Decimal):
        return v
    if isinstance(v, (int, float)):
        return Decimal(str(v))
    if isinstance(v, str):
        m = _NUM_RE.search(v)
        if m:
            try:
                return Decimal(m.group(0))
            except InvalidOperation:
                return None
    return None


def number_items(obj, root_path=""):
    """把所有数值叶子整理成清单：path / value / raw / unit / kind / label。

    字符串只有「以数字开头且不是编号（如 v1、S1、IRB-2026）」时才当数值，
    避免把 plan_id/版本号/批件号混进算术清单。
    """
    items = []
    for p, v in iter_leaves(obj, root_path):
        if isinstance(v, str):
            if not re.match(r"^\s*[-+]?\d", v):
                continue
            if re.match(r"^\s*[A-Za-z]{1,6}-?\d", v):  # v1 / S2 / IRB-2026 这类编号
                continue
            if len(v.strip()) > 40:
                continue
        d = as_decimal(v)
        if d is None:
            continue
        key = p.split(".")[-1] if p else ""
        key = re.sub(r"\[\d+\]$", "", key)
        items.append(
            {
                "path": p,
                "value": str(d),
                "raw": v if isinstance(v, str) else v,
                "unit": unit_of(v, key),
                "kind": kind_of(p, key),
                "label": (v.strip()[:160] if isinstance(v, str) else ""),
            }
        )
    return items


# ---------- 案件元素探测 ----------

_CASE_ID_KEYS = ["case_id", "caseId", "caseID", "id", "task_id", "sample_id"]


def case_id_of(case):
    for k in _CASE_ID_KEYS:
        v = case.get(k) if isinstance(case, dict) else None
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v).strip()
    for p, v in iter_leaves(case):
        if p.lower().endswith("case_id") and isinstance(v, (str, int)):
            return str(v).strip()
    return "unknown"


_PLAN_KEYS = [
    "plans", "candidate_plans", "candidates", "plan_versions", "versions",
    "proposals", "designs", "candidate_plans_by_version", "versioned_plans",
    "plan_options", "options", "alternatives",
    "候选方案", "方案列表", "方案版本", "候选设计", "实验方案", "备选方案", "方案",
]


def _plan_score(d):
    if not isinstance(d, dict):
        return -1
    keys = {str(k).lower() for k in d.keys()}
    id_keys = {"plan_id", "id", "version", "version_id", "name", "label", "title",
               "版本", "名称", "编号", "方案编号", "方案名", "标题", "方案"}
    body_keys = {"steps", "parameters", "procedure", "protocol", "design", "materials",
                 "resources", "budget", "duration", "sample_size", "controls", "readout",
                 "步骤", "参数", "流程", "资源", "材料", "预算", "周期", "样本量", "对照",
                 "判读", "分组", "变量", "假设", "成本", "工期", "设备"}
    score = 0
    if keys & id_keys:
        score += 2
    score += len(keys & body_keys)
    if isinstance(d.get("steps"), list):
        score += 2
    if isinstance(d.get("parameters"), (dict, list)):
        score += 1
    return score


def _text_plans(v, key):
    """把「方案以整段文字给出」的形态收成 dict 列表：list[str] / str。
    只打包，不解析内容——文本进 texts/<id>.txt，由审查者逐条对照契约。"""
    if isinstance(v, str) and v.strip():
        return [{"plan_id": f"{key}-1", "description": v.strip()}], True
    if isinstance(v, list) and v and all(isinstance(x, str) and x.strip() for x in v):
        out = []
        for i, s in enumerate(v):
            pid = f"p{i + 1}"
            head = s.strip().splitlines()[0][:40]
            out.append({"plan_id": pid, "title": head, "description": s.strip()})
        return out, True
    return None, False


def detect_plans(case):
    """返回 (plans, path, how)。plans 是原始 dict 列表。"""
    if not isinstance(case, dict):
        return [], "", "none"
    # 先看顶层显式键，再递归找包裹在 case/input/scenario 里的同名键。
    def find_wrapped(obj, prefix="", depth=0):
        if depth > 4 or not isinstance(obj, dict):
            return None
        for k, v in obj.items():
            if str(k).lower() in _PLAN_KEYS:
                path = f"{prefix}.{k}" if prefix else str(k)
                if isinstance(v, list) and v and isinstance(v[0], dict):
                    return v, path
                made, ok = _text_plans(v, str(k))
                if ok:
                    return made, path
        for k, v in obj.items():
            if isinstance(v, dict):
                got = find_wrapped(v, f"{prefix}.{k}" if prefix else str(k), depth + 1)
                if got:
                    return got
        return None

    wrapped = find_wrapped(case)
    if wrapped:
        return wrapped[0], wrapped[1], "wrapped-key"
    for k in _PLAN_KEYS:
        v = case.get(k)
        if isinstance(v, list) and v and isinstance(v[0], dict):
            return v, k, "explicit-key"
        made, ok = _text_plans(v, str(k))
        if ok:
            return made, k, "text-plans"
        if isinstance(v, dict) and v and all(isinstance(x, dict) for x in v.values()):
            out = []
            for name, item in v.items():
                item = dict(item)
                item.setdefault("plan_id", name)
                out.append(item)
            return out, k, "explicit-map"
    best = ([], "", -1)
    for p, v in iter_leaves(case):
        if not isinstance(v, list) or len(v) < 2 or not all(isinstance(x, dict) for x in v):
            continue
        scores = [_plan_score(x) for x in v]
        avg = sum(scores) / len(scores)
        if avg >= 4 and avg > best[2]:
            best = (v, p, avg)
    return best[0], best[1], "scan" if best[0] else "none"


_PLAN_ID_KEYS = ["plan_id", "id", "version", "version_id", "name", "label", "title",
                 "版本", "名称", "编号", "方案编号", "方案名", "标题"]


def plan_id_of(plan, idx):
    if isinstance(plan, dict):
        low = {str(k).lower(): k for k in plan.keys()}
        for k in _PLAN_ID_KEYS:
            real = k if k in plan else low.get(k.lower())
            if real is not None:
                v = plan.get(real)
                if isinstance(v, (str, int, float)) and not isinstance(v, bool):
                    if isinstance(v, float) and v.is_integer():
                        v = int(v)
                    s = str(v).strip()
                    if s:
                        return s if len(s) <= 40 else f"p{idx + 1}"
        for k in ("name", "title", "名称", "标题"):
            real = k if k in plan else low.get(k.lower())
            if real is not None:
                name = plan.get(real)
                if isinstance(name, str) and name.strip():
                    return name.strip()[:40]
    return f"p{idx + 1}"


_DOMAIN_MIN = ["min", "minimum", "lower", "low", "from", "start", "下限", "最小值"]
_DOMAIN_MAX = ["max", "maximum", "upper", "high", "to", "end", "上限", "最大值"]
_DOMAIN_STEP = ["step", "increment", "interval", "resolution", "步长", "间隔"]
_DOMAIN_VALUES = ["values", "allowed", "allowed_values", "levels", "options", "candidates", "取值", "可选取值"]
_DOMAIN_NAME = ["name", "parameter", "param", "key", "id", "variable", "指标", "参数", "参数名", "名称", "变量"]


def _pick(d, names):
    for n in names:
        for k, v in d.items():
            if str(k).lower() == n:
                return v
    return None


def _make_domain(d, parent_key, path):
    if not isinstance(d, dict):
        return None
    mn = _pick(d, _DOMAIN_MIN)
    mx = _pick(d, _DOMAIN_MAX)
    st = _pick(d, _DOMAIN_STEP)
    vals = _pick(d, _DOMAIN_VALUES)
    unit = ""
    for k, v in d.items():
        if str(k).lower() in ("unit", "units", "单位") and isinstance(v, str):
            unit = v
    source = ""
    for k, v in d.items():
        if str(k).lower() in ("source", "basis", "依据", "来源") and isinstance(v, str):
            source = v
    name = _pick(d, _DOMAIN_NAME)
    if not isinstance(name, (str, int)):
        name = parent_key
    name = str(name)
    if mn is None and mx is None and vals is None:
        return None
    def num(x):
        dd = as_decimal(x)
        return str(dd) if dd is not None else (str(x) if x is not None else "")
    allowed = []
    if isinstance(vals, list):
        allowed = [str(as_decimal(x) if as_decimal(x) is not None else x) for x in vals]
    return {
        "name": name,
        "min": num(mn),
        "max": num(mx),
        "step": num(st),
        "unit": unit,
        "allowed_values": allowed,
        "source": source,
        "path": path,
    }


def detect_domains(case):
    """识别参数域：dict 里同时出现 min/max/step/values 的节点，或数值列表。"""
    out, seen = [], set()

    def walk(obj, path="", parent_key=""):
        if isinstance(obj, dict):
            dom = _make_domain(obj, parent_key, path)
            if dom and dom["path"] not in seen:
                seen.add(dom["path"])
                out.append(dom)
            for k, v in obj.items():
                walk(v, join_path(path, k), str(k))
        elif isinstance(obj, list):
            if obj and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in obj):
                key = parent_key.lower()
                if re.search(r"domain|level|value|grid|range|取值|水平|梯度", key):
                    dom = {
                        "name": parent_key, "min": str(min(obj)), "max": str(max(obj)),
                        "step": "", "unit": "", "allowed_values": [str(x) for x in obj],
                        "source": "", "path": path,
                    }
                    if path not in seen:
                        seen.add(path)
                        out.append(dom)
                return
            for i, v in enumerate(obj):
                walk(v, f"{path}[{i}]", parent_key)

    walk(case)
    return out


_CONTRACT_HINTS = re.compile(
    r"contract|resource|price|cost|budget|booking|lead|capacity|stock|material|supplier|fee|approval|ethic|"
    r"合同|资源|价格|费用|预算|预约|排期|产能|库存|材料|供应商|审批|伦理",
    re.I,
)


def contract_numbers(case, plans_path=""):
    """合同/资源/预算一侧的数值清单（排除方案内部的数值）。"""
    rows = []
    for item in number_items(case):
        p = item["path"]
        if plans_path and (p == plans_path or p.startswith(plans_path + ".") or p.startswith(plans_path + "[")):
            continue
        if _CONTRACT_HINTS.search(p) or item["kind"] in ("money", "time", "count"):
            if item["kind"] == "other" and not _CONTRACT_HINTS.search(p):
                continue
            rows.append(item)
    return rows


def find_output_contract(case, max_depth=4):
    """从 case.json 里抽 output_contract 字段名（支持 dict / list / {"fields":[...]}）。"""
    found = []

    def walk(obj, depth=0):
        if depth > max_depth:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                if str(k).lower() in ("output_contract", "outputcontract", "output_fields", "required_fields",
                                      "输出契约", "输出字段", "输出要求", "结果字段"):
                    found.extend(_contract_names(v))
                walk(v, depth + 1)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, depth + 1)

    walk(case)
    # 去重保序
    out, seen = [], set()
    for x in found:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _contract_names(v):
    names = []
    if isinstance(v, list):
        for item in v:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                for k in ("field", "name", "key", "field_name", "path"):
                    if isinstance(item.get(k), str):
                        names.append(item[k])
                        break
    elif isinstance(v, dict):
        keys = list(v.keys())
        if len(keys) == 1 and keys[0].lower() in ("fields", "items", "required"):
            return _contract_names(v[keys[0]])
        names.extend([str(k) for k in keys if str(k).lower() not in ("description", "note")])
    elif isinstance(v, str):
        names.extend([x.strip() for x in re.split(r"[,，;；\s]+", v) if x.strip()])
    return names


def top_keys(case, limit=60):
    if not isinstance(case, dict):
        return []
    out = []
    for k, v in list(case.items())[:limit]:
        t = type(v).__name__
        n = len(v) if isinstance(v, (list, dict, str)) else ""
        out.append({"key": str(k), "type": t, "size": n})
    return out


def discover_paths(input_dir="/input", extra=None):
    """列目录下所有文件（相对路径 + 字节数），并优先返回 case.json。"""
    base = Path(input_dir)
    files = []
    if base.exists():
        for p in sorted(base.rglob("*")):
            if p.is_file():
                files.append({"path": str(p), "rel": str(p.relative_to(base)), "bytes": p.stat().st_size})
    case = ""
    for f in files:
        if Path(f["rel"]).name.lower() in ("case.json", "comparison-workorder.json"):
            case = f["path"]
            break
    return files, case


def safe_json_default(o):
    if isinstance(o, Decimal):
        return str(o)
    return str(o)
