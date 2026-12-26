#!/usr/bin/env python3
"""Discover the real runtime inputs, output contract, and workorder facts.

Usage:
  python3 discover.py [--case /input/case.json] [--task /input/task.md]
                      [--scan /input] [--out /app/work/brief.json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CONTRACT_KEYS = ("output_contract", "outputContract", "output", "output_schema", "outputSchema", "contract", "result_fields")
MODE_KEYS = ("mode", "task_mode", "operation", "action", "workorder_mode", "requested_mode")
COUNT_KEYS = ("slide_count", "slides", "total_slides", "num_slides", "page_count", "max_slides", "slide_limit", "pages")
AUDIENCE_KEYS = ("audience", "target_audience", "listeners")
DURATION_KEYS = ("duration_minutes", "duration", "time_limit_minutes", "time_budget", "talk_minutes")
TEMPLATE_KEYS = ("template", "template_path", "target_template", "target_template_path", "master_template")
START_KEYS = ("starting_deck", "start_deck", "input_deck", "source_deck", "editing_deck", "adaptation_deck")
PRESERVE_KEYS = ("source_preservation", "preserve_source", "preserve_sources", "source_fidelity", "no_fabrication")
INHERIT_KEYS = ("template_inheritance", "inherit_template", "master_inheritance", "preserve_template")


def first_value(objs: List[Any], keys: List[str]) -> Optional[Any]:
    for obj in objs:
        if not isinstance(obj, dict):
            continue
        for k in keys:
            if k in obj and obj[k] not in (None, ""):
                return obj[k]
    # recursive fallback
    for obj in objs:
        hits = C.find_by_keys(obj, keys)
        if hits:
            return hits[0][1]
    return None


def parse_contract(obj: Any) -> List[str]:
    if isinstance(obj, list):
        return [str(x) for x in obj if isinstance(x, (str, int))]
    if isinstance(obj, dict):
        for k in ("fields", "required", "keys", "root_fields", "properties"):
            if k in obj:
                return parse_contract(obj[k])
        return list(obj.keys())
    return []


def extract_contract(objs: List[Any]) -> List[str]:
    found: List[str] = []
    for obj in objs:
        if isinstance(obj, dict):
            for k in CONTRACT_KEYS:
                if k in obj:
                    c = parse_contract(obj[k])
                    if c:
                        return c
    for obj in objs:
        hits = C.find_by_keys(obj, CONTRACT_KEYS)
        for _, v in hits:
            c = parse_contract(v)
            if c:
                return c
    return []


def extract_case_id(objs: List[Any], scan_root: Path) -> str:
    for obj in objs:
        v = first_value([obj], ["case_id", "caseId", "id", "case"])
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, dict):
            sub = first_value([v], ["case_id", "caseId", "id"])
            if isinstance(sub, str):
                return sub.strip()
    return scan_root.name or "unknown-case"


def path_from_value(v: Any, scan_root: Path) -> Optional[str]:
    """Resolve a path-like value mentioned inside JSON to an actual file."""
    if not isinstance(v, str):
        return None
    candidates = [v]
    for m in re.finditer(r"[A-Za-z0-9_./\\-]+\.(?:pptx|potx|pdf|docx|png|jpg|jpeg|json|md|txt|csv|xlsx)", v, re.I):
        candidates.append(m.group(0))
    for cand in candidates:
        p = Path(cand)
        if p.is_file():
            return str(p.resolve())
        for base in (scan_root, scan_root / "artifacts", scan_root / "materials", Path("/app/work"), C.WORK_DIR):
            q = base / cand.lstrip("/")
            if q.is_file():
                return str(q.resolve())
        # basename match among discovered files
        base_name = Path(cand).name
        for f in C.walk_files(scan_root, 800):
            if f.name.lower() == base_name.lower():
                return str(f.resolve())
    return None


def find_slide_files(files: List[Dict[str, Any]], keywords: List[str], exclude: Optional[set] = None) -> Optional[str]:
    exclude = exclude or set()
    cands = [f for f in files if f["kind"] == "slides" and f["path"] not in exclude]
    for kw in keywords:
        for f in cands:
            if kw in f["name"].lower():
                return f["path"]
    return cands[0]["path"] if cands else None


def parse_task_text(text: str) -> Dict[str, Any]:
    facts: Dict[str, Any] = {}
    patterns = {
        "audience": r"(?:audience|听众|面向)\s*[:：]?\s*([^\n。;；]{2,80})",
        "duration_minutes": r"(?:duration|时长|时间)\s*[:：]?\s*(\d{1,3})\s*(?:min|minutes|分钟)",
        "slide_limit": r"(?:slide count|slides|页数|页)\s*[:：]?\s*(\d{1,3})\s*(?:pages?|slides?|页)",
        "mode": r"\b(create|generate|edit|adapt|revise)\b\s*(?:a\s*)?(?:new\s*)?(?:deck|presentation|slides)",
        "output_contract_file": r"(/[\w./-]*result\.json|/app/output/result\.json)",
    }
    for key, pat in patterns.items():
        m = re.search(pat, text, re.I)
        if m:
            facts[key] = m.group(1).strip() if m.lastindex else m.group(0).strip()
    return facts


def extract_evidence_candidates(units: List[Dict[str, Any]], source: str) -> Dict[str, List[Dict[str, Any]]]:
    figures: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    numbers: List[Dict[str, Any]] = []
    seen_fig, seen_tab = set(), set()
    for u in units:
        text = u["text"]
        loc = u["locator"]
        for m in C.FIG_RE.finditer(text):
            num = m.group(1)
            key = (num, loc)
            if key in seen_fig:
                continue
            seen_fig.add(key)
            snippet = C.norm_text(text[max(0, m.start() - 40): min(len(text), m.end() + 260)])
            figures.append({"id": f"Fig. {num}", "locator": loc, "source": source, "caption_quote": snippet,
                            "type": "schematic" if re.search(r"schematic|conceptual|illustration|示意图|流程图", snippet, re.I) else "data"})
        for m in C.TAB_RE.finditer(text):
            num = m.group(1)
            key = (num, loc)
            if key in seen_tab:
                continue
            seen_tab.add(key)
            snippet = C.norm_text(text[max(0, m.start() - 40): min(len(text), m.end() + 260)])
            tables.append({"id": f"Table {num}", "locator": loc, "source": source, "caption_quote": snippet})
        for m in C.NUM_RE.finditer(text):
            disp = m.group(0).strip()
            if not re.search(r"\d", disp) or len(disp) > 40:
                continue
            snippet = C.norm_text(text[max(0, m.start() - 90): min(len(text), m.end() + 90)])
            numbers.append({"display": disp, "locator": loc, "source": source, "context": snippet})
    return {"figures": figures, "tables": tables, "numbers": numbers}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default=str(C.INPUT_DIR / "case.json"))
    ap.add_argument("--task", default=str(C.INPUT_DIR / "task.md"))
    ap.add_argument("--scan", default=str(C.INPUT_DIR))
    ap.add_argument("--work", default=str(C.WORK_DIR))
    ap.add_argument("--out", default=str(C.WORK_DIR / "brief.json"))
    args = ap.parse_args()

    scan_root = Path(args.scan)
    work_dir = C.ensure_dir(Path(args.work))
    files = C.inventory_files(scan_root)
    json_objs: List[Any] = []
    json_paths: Dict[str, str] = {}
    for rel_name in ("case.json", "material.json", "artifacts/slide-workorder.json", "slide-workorder.json", "workorder.json"):
        p = scan_root / rel_name
        if p.is_file():
            obj = C.load_json(p)
            if obj is not None:
                json_objs.append(obj)
                json_paths[rel_name] = str(p)
    # also pick up any other top-level / artifacts json
    for f in files:
        if f["ext"] == ".json" and f["path"] not in json_paths.values() and f["relative"].count("/") <= 1:
            obj = C.load_json(Path(f["path"]))
            if isinstance(obj, dict):
                json_objs.append(obj)
                json_paths[f["relative"]] = f["path"]

    case_obj = C.load_json(Path(args.case)) if Path(args.case).is_file() else {}
    task_text = ""
    for tp in (Path(args.task), scan_root / "task.md", work_dir / "task.md"):
        if tp.is_file():
            _, meta = C.extract_text_file(tp)
            task_text, _ = C.extract_text_file(tp)
            break

    contract = extract_contract([case_obj] + json_objs)
    if not contract:
        # public interface example fallback, clearly marked
        example = C.SKILL_DIR / "assets" / "example-input.json"
        if example.is_file():
            contract = extract_contract([C.load_json(example)])

    case_id = extract_case_id([case_obj] + json_objs, scan_root)
    mode = first_value([case_obj] + json_objs, MODE_KEYS) or parse_task_text(task_text).get("mode")
    slide_count = first_value([case_obj] + json_objs, COUNT_KEYS) or parse_task_text(task_text).get("slide_limit")
    audience = first_value([case_obj] + json_objs, AUDIENCE_KEYS) or parse_task_text(task_text).get("audience")
    duration = first_value([case_obj] + json_objs, DURATION_KEYS) or parse_task_text(task_text).get("duration_minutes")
    preservation = first_value([case_obj] + json_objs, PRESERVE_KEYS)
    inheritance = first_value([case_obj] + json_objs, INHERIT_KEYS)

    template_path = None
    for v in ([first_value([case_obj] + json_objs, TEMPLATE_KEYS)] if True else []):
        template_path = path_from_value(v, scan_root)
    start_path = path_from_value(first_value([case_obj] + json_objs, START_KEYS), scan_root)
    all_slides = {f["path"] for f in files if f["kind"] == "slides"}
    template_path = template_path or find_slide_files(files, ["target-template", "template"], exclude={start_path} if start_path else None)
    start_path = start_path or find_slide_files(files, ["starting-deck", "start", "input", "source"], exclude={template_path} if template_path else None)
    if template_path and start_path == template_path:
        start_path = None

    # Extract text from all readable material files (bounded)
    materials_dir = C.ensure_dir(work_dir / "materials")
    materials: List[Dict[str, Any]] = []
    all_units: List[Dict[str, Any]] = []
    for f in files:
        if f["kind"] not in ("pdf", "text", "document", "slides") or f["ext"] == ".json":
            continue
        p = Path(f["path"])
        text, meta = C.extract_any_text(p)
        units = C.lines_with_locator(text)
        out_txt = materials_dir / (C.safe_name(f["relative"].replace("/", "__")) + ".txt")
        out_txt.write_text(text, encoding="utf-8")
        ev = extract_evidence_candidates(units, f["relative"])
        materials.append({
            "source": f["relative"],
            "path": f["path"],
            "extracted_text": str(out_txt),
            "chars": len(text),
            "meta": meta,
            "units": len(units),
            "figures": ev["figures"],
            "tables": ev["tables"],
            "numbers": ev["numbers"][:400],
        })
        all_units.extend({"source": f["relative"], "locator": u["locator"], "text": u["text"]} for u in units)

    figures = [dict(x, source=m["source"]) for m in materials for x in m["figures"]]
    tables = [dict(x, source=m["source"]) for m in materials for x in m["tables"]]
    numbers = [dict(x, source=m["source"]) for m in materials for x in m["numbers"]]

    brief = {
        "generated_at": C.now_iso(),
        "case_id": case_id,
        "scan_root": str(scan_root),
        "json_inputs": json_paths,
        "output_contract": contract,
        "contract_source": "runtime_case" if contract else "public_example_unconfirmed",
        "workorder": {
            "mode": mode,
            "slide_count": slide_count,
            "audience": audience,
            "duration_minutes": duration,
            "source_preservation": preservation,
            "template_inheritance": inheritance,
            "task_text_extracted": parse_task_text(task_text),
            "all_json_keys": sorted(set(k for obj in json_objs for k in C.flatten_keys(obj))),
        },
        "paths": {
            "template": template_path,
            "starting_deck": start_path,
            "work_dir": str(work_dir),
            "output_dir": str(C.OUTPUT_DIR),
        },
        "task_text": task_text[:20000],
        "files": files,
        "materials": materials,
        "figures": figures,
        "tables": tables,
        "numbers": numbers[:1500],
        "corpus": all_units,
        "warnings": [],
    }
    if not materials:
        brief["warnings"].append("no_extractable_material_found")
    if not template_path and not start_path:
        brief["warnings"].append("no_pptx_template_or_starting_deck_found")
    if not contract:
        brief["warnings"].append("output_contract_not_found_in_runtime_inputs")
    C.dump_json(Path(args.out), brief)
    # compact stdout summary
    summary = {
        "case_id": case_id,
        "output_contract": contract,
        "mode": mode,
        "slide_count": slide_count,
        "audience": audience,
        "duration_minutes": duration,
        "template": template_path,
        "starting_deck": start_path,
        "materials": [m["source"] for m in materials],
        "figures": [x["id"] for x in figures],
        "tables": [x["id"] for x in tables],
        "warnings": brief["warnings"],
        "brief": str(args.out),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
