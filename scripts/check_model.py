#!/usr/bin/env python3
"""Validate deck-model.json against the real brief BEFORE building the PPTX.

Usage:
  python3 check_model.py /app/work/deck-model.json --brief /app/work/brief.json \
      --out /app/work/model-check.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--brief", default=str(C.WORK_DIR / "brief.json"))
    ap.add_argument("--out", default=str(C.WORK_DIR / "model-check.json"))
    ap.add_argument("--allow-draft", action="store_true")
    args = ap.parse_args()
    model = C.load_json(Path(args.model), {}) or {}
    brief = C.load_json(Path(args.brief), {}) or {}
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    slides = model.get("slides") or []
    corpus = "\n".join(u.get("text", "") for u in (brief.get("corpus") or []))
    fig_ids = {str(x.get("id", "")).replace("Fig. ", "").replace("Figure ", "").strip()
               for x in (brief.get("figures") or [])}
    tab_ids = {str(x.get("id", "")).replace("Table ", "").strip()
               for x in (brief.get("tables") or [])}

    def err(code: str, detail: str) -> None:
        errors.append({"code": code, "severity": "error", "detail": detail})

    def warn(code: str, detail: str) -> None:
        warnings.append({"code": code, "severity": "warning", "detail": detail})

    if model.get("draft") and not args.allow_draft:
        err("draft_not_reviewed", "deck-model.json is still a draft; fill real claims/notes first")
    if not slides:
        err("no_slides", "model.slides is empty")
    wo = brief.get("workorder") or {}
    req = wo.get("slide_count")
    if req is not None:
        m = re.search(r"\d+", str(req))
        if m and int(m.group(0)) != len(slides):
            err("slide_count_mismatch", f"workorder requires {m.group(0)} slides, model has {len(slides)}")

    if not model.get("title"):
        warn("missing_presentation_title", "model.title is empty")
    total_sec = sum(int(s.get("time_sec") or 0) for s in slides)

    for s in slides:
        n = s.get("slide_no")
        if not s.get("title"):
            err("missing_slide_title", f"slide {n}")
        if not s.get("claim"):
            err("missing_claim", f"slide {n}: one unique claim per slide is mandatory")
        ev = s.get("claim_evidence") or []
        if not ev:
            err("missing_evidence", f"slide {n}: no claim_evidence")
        for e in ev:
            q = str(e.get("quote") or "")
            if not q:
                err("empty_quote", f"slide {n}: evidence quote empty")
            elif not C.quote_in_text(q, corpus):
                err("quote_not_verbatim", f"slide {n}: {q[:120]}")
            if not e.get("locator") or not e.get("source"):
                warn("incomplete_locator", f"slide {n}: {e}")
        if not s.get("notes"):
            warn("missing_notes", f"slide {n}: speaker notes recommended")
        text = " ".join([str(s.get("title", "")), str(s.get("claim", "")), " ".join(s.get("bullets") or [])])
        strength = str(s.get("evidence_strength") or "").lower()
        if strength == "strong" and any(e.get("kind") == "schematic" for e in ev):
            err("schematic_claimed_strong", f"slide {n}: schematic cannot support strong evidence")
        for m in C.FIG_RE.finditer(text):
            fid = m.group(1).lstrip("0") or "0"
            if fig_ids and fid not in fig_ids:
                err("figure_not_in_paper", f"slide {n}: Fig. {m.group(1)}")
        for m in C.TAB_RE.finditer(text):
            tid = m.group(1).lstrip("0") or "0"
            if tab_ids and tid not in tab_ids:
                err("table_not_in_paper", f"slide {n}: Table {m.group(1)}")
        for a in (s.get("assets") or []):
            if a.get("path") and not Path(str(a["path"])).is_file():
                warn("asset_file_missing", f"slide {n}: {a['path']}")
        bullets = s.get("bullets") or []
        if len(bullets) > 6:
            warn("too_many_bullets", f"slide {n}: {len(bullets)} bullets (recommended <= 5)")
        if sum(len(str(b)) for b in bullets) > 600:
            warn("paragraph_dump_risk", f"slide {n}: {sum(len(str(b)) for b in bullets)} chars in bullets")

    report = {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "slides": len(slides),
        "evidence_units": sum(len(s.get("claim_evidence") or []) for s in slides),
        "planned_time_sec": total_sec,
        "generated_at": C.now_iso(),
    }
    C.dump_json(Path(args.out), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
