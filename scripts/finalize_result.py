#!/usr/bin/env python3
"""Assemble and validate /app/output/result.json against the real output contract.

Usage:
  python3 finalize_result.py --brief /app/work/brief.json --work /app/work \
      --out /app/output/result.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

FIELD_ALIASES = {
    "case_id": ["case_id"],
    "status": ["status"],
    "editable_source": ["editable_source", "editable_file", "presentation", "pptx", "source_file"],
    "export_artifact": ["export_artifact", "exported_file", "pdf", "rendered_pdf", "preview"],
    "content_map": ["content_map", "evidence_map", "page_map", "slides", "slide_manifest"],
    "compliance_checks": ["compliance_checks", "checks", "verification", "render_checks"],
    "exceptions": ["exceptions", "uncertainty", "limitations", "errors"],
    "sources": ["sources", "source_locations"],
    "change_records": ["change_records", "changes", "diff", "version_history"],
    "plan": ["plan", "narrative_arc", "deck_model"],
    "notes": ["notes", "speaker_notes"],
    "run_log": ["run_log", "logs"],
}


def pick(obj: Dict[str, Any], names: List[str]) -> Any:
    for n in names:
        if n in obj and obj[n] is not None:
            return obj[n]
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--brief", default=str(C.WORK_DIR / "brief.json"))
    ap.add_argument("--work", default=str(C.WORK_DIR))
    ap.add_argument("--out", default=str(C.OUTPUT_DIR / "result.json"))
    args = ap.parse_args()
    work = C.ensure_dir(Path(args.work))
    out = Path(args.out)
    C.ensure_dir(out.parent)
    brief = C.load_json(Path(args.brief), {}) or {}
    model = C.load_json(work / "deck-model.json", {}) or {}
    changes = C.load_json(work / "change_records.json", {}) or {}
    diff = C.load_json(work / "slide_diff.json", []) or []
    versions = C.load_json(work / "version_history.json", {}) or {}
    verification = C.load_json(work / "verification.json", {}) or {}
    render = C.load_json(work / "render_report.json", {}) or {}
    manifest = C.load_json(C.OUTPUT_DIR / "slide_manifest.json", {}) or {}
    emap = C.load_json(C.OUTPUT_DIR / "evidence-map.json", {}) or {}
    deck = C.OUTPUT_DIR / "presentation.pptx"
    pdf = C.OUTPUT_DIR / "rendered" / "presentation.pdf"
    sheet = C.OUTPUT_DIR / "rendered" / "contact-sheet.png"
    contract = brief.get("output_contract") or []

    exceptions: List[Dict[str, Any]] = list(changes.get("exceptions") or [])
    for iss in (verification.get("issues") or []):
        exceptions.append(dict(iss, handling="recorded in verification.json"))
    for w in (render.get("warnings") or []):
        exceptions.append({"code": "render_warning", "severity": "warning", "detail": w,
                           "handling": "recorded in render_report.json"})
    for u in (model.get("uncertainty") or []):
        exceptions.append({"code": "model_uncertainty", "severity": "info", "detail": u,
                           "handling": "preserved in content_map"})
    brief_warnings = brief.get("warnings") or []
    for w in brief_warnings:
        exceptions.append({"code": "discovery_warning", "severity": "warning", "detail": w,
                           "handling": "recorded honestly; no fabrication"})

    has_pdf = pdf.is_file() and render.get("status") == "ok"
    checks_pass = verification.get("checks_passed", 0)
    checks_total = verification.get("checks_total", 0)
    if not deck.is_file():
        status = "failed"
    elif (not has_pdf) or checks_pass < checks_total or any(e.get("severity") == "error" for e in exceptions):
        status = "partial"
    else:
        status = "completed"

    sources = []
    for m in (brief.get("materials") or []):
        sources.append({"source": m["source"], "path": m["path"], "extracted_text": m.get("extracted_text"),
                        "chars": m.get("chars"), "meta": m.get("meta")})
    sources.append({"source": "template_or_starting_deck", "path": changes.get("base_source"),
                    "sha256": changes.get("base_sha256")})

    uncertainty = {
        "material_missing": [e["detail"] for e in exceptions if e.get("code") in ("material_missing", "figure_unavailable", "starting_deck_missing", "template_missing")],
        "cannot_judge": [e["detail"] for e in exceptions if e.get("code") in ("empty_text_layer_or_encrypted", "cannot_judge", "figure_data_unavailable")],
        "run_failed": [e["detail"] for e in exceptions if e.get("severity") == "error"],
    }

    deliverables = {
        "editable_source": str(deck) if deck.is_file() else None,
        "editable_sha256": C.sha256_file(deck) if deck.is_file() else None,
        "slide_count": manifest.get("slide_count"),
        "export_artifact": str(pdf) if has_pdf else None,
        "export_pdf_sha256": C.sha256_file(pdf) if has_pdf else None,
        "preview_contact_sheet": str(sheet) if sheet.is_file() else None,
        "slide_manifest": str(C.OUTPUT_DIR / "slide_manifest.json"),
        "evidence_map_json": str(C.OUTPUT_DIR / "evidence-map.json"),
        "evidence_map_md": str(C.OUTPUT_DIR / "evidence-map.md"),
        "speaker_notes": str(C.OUTPUT_DIR / "speaker-notes.md"),
        "change_records": str(work / "slide_diff.md"),
        "version_history": str(work / "version_history.json"),
        "render_report": str(work / "render_report.json"),
    }
    compliance = {
        "status": verification.get("status"),
        "checks_passed": checks_pass,
        "checks_total": checks_total,
        "checks": verification.get("checks") or [],
        "evidence_quote_hits": verification.get("evidence_quote_hits"),
        "render_status": render.get("status"),
        "page_count_match": render.get("page_count_match"),
        "pdf_info": render.get("pdf_info") or {},
        "layout_estimate_issues": render.get("layout_estimate_issues") or [],
    }

    rich = {
        "case_id": brief.get("case_id") or model.get("case_id") or "unknown-case",
        "status": status,
        "editable_source": deliverables["editable_source"],
        "export_artifact": deliverables["export_artifact"],
        "content_map": (manifest.get("pages") or []),
        "compliance_checks": compliance,
        "exceptions": exceptions,
        "sources": sources,
        "uncertainty": uncertainty,
        "change_records": {
            "base_source": changes.get("base_source"),
            "base_sha256": changes.get("base_sha256"),
            "final_sha256": changes.get("final_sha256"),
            "operations": changes.get("operations") or [],
            "slide_diff": diff,
            "versions": versions.get("versions") or [],
        },
        "plan": {
            "title": model.get("title"),
            "goal": model.get("goal"),
            "audience": model.get("audience"),
            "duration_minutes": model.get("duration_minutes"),
            "narrative_arc": model.get("narrative_arc") or [],
            "mode": model.get("mode"),
            "slides": [{"slide_no": s.get("slide_no"), "role": s.get("role"), "title": s.get("title"),
                        "claim": s.get("claim"), "time_sec": s.get("time_sec")} for s in (model.get("slides") or [])],
        },
        "deliverables": deliverables,
        "output_contract": contract,
        "output_contract_source": brief.get("contract_source"),
        "null_reasons": {},
        "generated_at": C.now_iso(),
    }

    # Ensure EVERY field named in the real output_contract exists at root level
    for field in contract:
        if field not in rich:
            val = None
            for alias in FIELD_ALIASES.get(field, [field]):
                if alias in rich and rich[alias] is not None:
                    val = rich[alias]
                    break
            if val is None:
                # last try: actual case.json / material.json / workorder raw value
                for rel in ("case.json", "material.json", "artifacts/slide-workorder.json"):
                    obj = C.load_json(C.INPUT_DIR / rel)
                    if isinstance(obj, dict) and field in obj:
                        val = obj[field]
                        break
            rich[field] = val
            if val is None:
                rich["null_reasons"][field] = "no_matching_artifact_or_contract_value_in_runtime_inputs"

    # Validate declared artifact paths exist
    broken = []
    for key in ("editable_source", "export_artifact"):
        p = rich.get(key)
        if p and not Path(str(p)).is_file():
            broken.append(f"{key}:{p}")
    if broken:
        rich["status"] = "partial"
        rich["exceptions"].append({"code": "declared_artifact_missing", "severity": "error",
                                   "detail": broken, "handling": "status downgraded to partial"})

    C.dump_json(out, rich)
    print(json.dumps({
        "status": rich["status"],
        "contract_fields": contract,
        "contract_coverage": f"{sum(1 for f in contract if f in rich)}/{len(contract)}",
        "editable_source": rich["editable_source"],
        "export_artifact": rich["export_artifact"],
        "content_map_pages": len(rich["content_map"]),
        "compliance_checks": f"{checks_pass}/{checks_total}",
        "exceptions": len(exceptions),
        "out": str(out),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
