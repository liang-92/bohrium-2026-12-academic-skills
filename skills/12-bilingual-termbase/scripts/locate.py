"""Locate and normalise a case directory.

The platform may mount a case at /input, /app/input or under
environment/cases/<case>/; this module accepts all of them and returns one
normalised case object.
"""
from __future__ import annotations

import glob
import os

from common import first, iter_files, load_json, lower_keys, norm_space

CASE_HINTS = ("c01", "c02", "c03", "case-1", "case-2", "case-3")


def _case_json_in(path: str):
    if os.path.isfile(path):
        return path
    for name in ("input.json", "case.json"):
        candidate = os.path.join(path, name)
        if os.path.isfile(candidate):
            return candidate
    return None


def _collect_candidates(explicit=None, cwd=None):
    cwd = cwd or os.getcwd()
    found = []
    seeds = []
    if explicit:
        seeds.append(explicit)
    for env_key in ("CASE_DIR", "INPUT_DIR", "INPUT_PATH", "TASK_DIR"):
        value = os.environ.get(env_key)
        if value:
            seeds.append(value)
    if os.name != "nt":
        seeds.extend(["/input", "/app/input"])
    seeds.append(os.path.join(cwd, "input"))
    for seed in seeds:
        path = _case_json_in(seed)
        if path:
            found.append(path)
    patterns = [
        os.path.join(cwd, "environment", "cases", "*", "input.json"),
        os.path.join(cwd, "cases", "*", "input.json"),
    ]
    for seed in seeds:
        if os.path.isdir(seed):
            patterns.extend([
                os.path.join(seed, "*", "input.json"),
                os.path.join(seed, "*", "case.json"),
            ])
    if os.name != "nt":
        patterns += [
            "/app/environment/cases/*/input.json",
            "/app/cases/*/input.json",
            "/cases/*/input.json",
            "/workspace/cases/*/input.json",
        ]
    patterns.append(os.path.join(cwd, "*", "input.json"))
    for pattern in patterns:
        found.extend(sorted(glob.glob(pattern)))
    if not found:
        for path in iter_files(cwd, exts=(".json",), skip_dirs=(".git", "output", "__pycache__", ".venv", "examples")):
            if os.path.basename(path) in ("input.json", "case.json"):
                depth = path[len(cwd):].count(os.sep)
                if depth <= 4:
                    found.append(path)
    unique = []
    for path in found:
        real = os.path.abspath(path)
        if real not in unique:
            unique.append(real)
    return unique


def locate_case(explicit=None, case_hint=None, cwd=None):
    """Return (input_dir, case_path, data) for the requested case.

    Raises FileNotFoundError when nothing is found and ValueError when the
    hint does not resolve an ambiguous set.
    """
    candidates = _collect_candidates(explicit=explicit, cwd=cwd)
    if not candidates:
        raise FileNotFoundError("no input.json/case.json found")
    base_cwd = cwd or os.getcwd()
    hint = (case_hint or "").strip().lower()
    scored = []
    for path in candidates:
        data = load_json(path, {}) or {}
        text = f"{path} {data.get('case_id', '')} {data.get('id', '')} {data.get('case_type', '')}".lower()
        score = 0
        if hint:
            if hint in text:
                score += 10
            short = hint.replace("case-", "c0").replace("c0", "c0")
            if short in text:
                score += 4
        for index, token in enumerate(CASE_HINTS):
            if token in text:
                score += 1
        if os.path.basename(path) == "input.json":
            score += 1
        absolute = os.path.abspath(path)
        primary = {
            os.path.abspath("/input/input.json"),
            os.path.abspath("/input/case.json"),
            os.path.abspath(os.path.join(base_cwd, "input", "input.json")),
        }
        if absolute in primary:
            score += 8
        elif absolute.startswith(os.path.abspath("/app/input") + os.sep):
            score += 4
        scored.append((score, path, data))
    scored.sort(key=lambda row: row[0], reverse=True)
    if hint and scored[0][0] < 4:
        raise ValueError(f"case hint {case_hint!r} matched no candidate: {[row[1] for row in scored]}")
    if not hint and len(scored) > 1 and len({row[0] for row in scored}) == 1:
        raise ValueError("multiple cases found; pass --case C01/C02/C03: " + ", ".join(row[1] for row in scored))
    _, path, data = scored[0]
    return os.path.dirname(path), path, data


def _pick(data, keys, default=None):
    value = first(lower_keys(data), [k.lower() for k in keys], default)
    return value


def _load_side_json(input_dir, names):
    for name in names:
        path = os.path.join(input_dir, name)
        if os.path.isfile(path):
            return load_json(path, None), path
    return None, None


def load_case(input_dir, data):
    """Normalise case metadata and side files into one dictionary."""
    data = data or {}
    if not data:
        input_json = os.path.join(input_dir, "input.json")
        if os.path.isfile(input_json):
            data = load_json(input_json, {}) or {}
    low = lower_keys(data)
    case_id = str(first(low, ["case_id", "id", "case", "name"], os.path.basename(input_dir.rstrip("/\\"))) or "case")
    domain = norm_space(str(first(low, ["domain", "field", "discipline", "领域", "学科", "scope_domain"], "")))
    scope = norm_space(str(first(low, ["scope", "范围", "applicable_scope", "subfield"], "")))
    task = norm_space(str(first(low, ["task", "task_md", "instruction", "任务", "description", "goal"], "")))
    quantity = first(low, ["quantity_target", "target", "target_terms", "数量目标", "count"], None)
    try:
        quantity = int(quantity) if quantity not in (None, "") else None
    except (TypeError, ValueError):
        quantity = None

    library, library_path = _load_side_json(input_dir, ["existing-library.json", "existing_library.json", "library.json"])
    if library is None:
        library = first(low, ["existing_library", "library", "terms_in", "旧表"], None)
    if isinstance(library, str):
        candidate = resolve_material_path(input_dir, library)
        if os.path.isfile(candidate):
            library = load_json(candidate, None)
            library_path = candidate
        else:
            library = None
    evidence, evidence_path = _load_side_json(input_dir, ["existing-evidence.json", "existing_evidence.json", "evidence.json"])
    if evidence is None:
        evidence = first(low, ["existing_evidence", "evidence", "证据"], None)
    if isinstance(evidence, str):
        candidate = resolve_material_path(input_dir, evidence)
        evidence = load_json(candidate, None) if os.path.isfile(candidate) else None
        evidence_path = candidate if evidence is not None else evidence_path
    if evidence is None and isinstance(library, dict):
        for key in ("evidence", "records", "evidence_records", "证据"):
            value = library.get(key)
            if isinstance(value, dict):
                for sub in ("evidence", "items", "records", "证据"):
                    if isinstance(value.get(sub), list):
                        value = value[sub]
                        break
            if isinstance(value, list):
                evidence = value
                break
    provenance, provenance_path = _load_side_json(input_dir, ["provenance.json", "prov.json"])
    if isinstance(provenance, str):
        candidate = resolve_material_path(input_dir, provenance)
        if os.path.isfile(candidate):
            provenance = load_json(candidate, None)
            provenance_path = candidate
        else:
            provenance = {"note": provenance}
    changes_req, changes_path = _load_side_json(input_dir, ["change-requests.json", "change_requests.json", "requests.json"])
    if changes_req is None:
        changes_req = first(low, ["change_requests", "requests", "变更请求"], None)
    if isinstance(changes_req, str):
        candidate = resolve_material_path(input_dir, changes_req)
        changes_req = load_json(candidate, None) if os.path.isfile(candidate) else None
        changes_path = candidate if changes_req is not None else changes_path
    brief, brief_path = _load_side_json(input_dir, ["brief.json", "task-brief.json"])
    if brief is None:
        embedded_brief = first(low, ["brief", "task_brief", "任务说明"], None)
        if isinstance(embedded_brief, dict):
            brief = embedded_brief
        elif isinstance(embedded_brief, str):
            candidate = resolve_material_path(input_dir, embedded_brief)
            brief = load_json(candidate, None) if os.path.isfile(candidate) else None
            brief_path = candidate if brief is not None else brief_path
    if isinstance(brief, list):
        brief = {"topics": brief}
    if isinstance(brief, dict):
        for key in ("brief", "task_brief", "task", "data", "任务说明"):
            if isinstance(brief.get(key), dict):
                brief = brief[key]
                break
    if isinstance(brief, dict):
        if quantity is None:
            fallback_quantity = first(lower_keys(brief), ["target_terms", "quantity_target", "target", "数量目标"], None)
            try:
                quantity = int(fallback_quantity) if fallback_quantity not in (None, "") else None
            except (TypeError, ValueError):
                quantity = None
        if not domain:
            domain = norm_space(str(first(lower_keys(brief), ["domain", "field", "discipline", "领域"], "")))
        if not scope:
            scope = norm_space(str(first(lower_keys(brief), ["scope", "范围"], "")))
    sources, sources_path = _load_side_json(input_dir, ["sources.json", "source-index.json"])
    if sources is None:
        sources = first(low, ["sources", "materials", "来源"], [])
    if isinstance(sources, str):
        candidate = resolve_material_path(input_dir, sources)
        if os.path.isfile(candidate):
            sources = load_json(candidate, None)
            sources_path = candidate
        else:
            sources = [{"title": sources}]
    if isinstance(sources, dict):
        for key in ("sources", "source_cards", "source-cards", "items", "records", "data", "来源"):
            if isinstance(sources.get(key), list):
                sources = sources[key]
                break

    inline_materials = first(low, ["materials", "resources", "files", "材料"], [])
    if isinstance(inline_materials, dict):
        inline_materials = [inline_materials]

    if changes_req:
        case_type = "c03_maintain"
    elif library:
        case_type = "c01_audit"
    else:
        case_type = "c02_build"
    declared = str(first(low, ["case_type", "case_stage", "stage", "环节"], "")).lower()
    if declared:
        if "c03" in declared or "maintain" in declared or "维护" in declared:
            case_type = "c03_maintain"
        elif "c01" in declared or "audit" in declared or "评审" in declared or "审核" in declared:
            case_type = "c01_audit"
        elif "c02" in declared or "build" in declared or "建表" in declared:
            case_type = "c02_build"

    return {
        "case_id": case_id,
        "case_type": case_type,
        "input_dir": os.path.abspath(input_dir),
        "case_path": os.path.abspath(os.path.join(input_dir, "input.json")) if os.path.isfile(os.path.join(input_dir, "input.json")) else "",
        "domain": domain,
        "scope": scope,
        "task": task,
        "quantity_target": quantity,
        "library": library,
        "library_path": library_path,
        "library_evidence": evidence,
        "library_evidence_path": evidence_path,
        "provenance": provenance,
        "provenance_path": provenance_path,
        "change_requests": changes_req,
        "change_requests_path": changes_path,
        "brief": brief if isinstance(brief, dict) else {},
        "brief_path": brief_path,
        "sources": sources or [],
        "sources_path": sources_path,
        "inline_materials": inline_materials or [],
        "raw": data,
    }


def resolve_material_path(input_dir, value):
    if not value or not isinstance(value, str):
        return ""
    value = value.strip()
    if os.path.isabs(value):
        return value if os.path.exists(value) else ""
    for base in (input_dir, os.path.dirname(input_dir), os.getcwd()):
        candidate = os.path.normpath(os.path.join(base, value))
        if os.path.exists(candidate):
            return candidate
    return ""
