#!/usr/bin/env python3
"""Independent read-back verification of the generated PPTX + evidence artifacts.

Usage:
  python3 verify_deck.py --model /app/work/deck-model.json --brief /app/work/brief.json \
      --deck /app/output/presentation.pptx --out /app/work/verification.json --work /app/work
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
    ap.add_argument("--model", default=str(C.WORK_DIR / "deck-model.json"))
    ap.add_argument("--brief", default=str(C.WORK_DIR / "brief.json"))
    ap.add_argument("--deck", default=str(C.OUTPUT_DIR / "presentation.pptx"))
    ap.add_argument("--out", default=str(C.WORK_DIR / "verification.json"))
    ap.add_argument("--work", default=str(C.WORK_DIR))
    args = ap.parse_args()

    work = C.ensure_dir(Path(args.work))
    out_dir = C.OUTPUT_DIR
    C.ensure_dir(out_dir)
    model = C.load_json(Path(args.model), {}) or {}
    brief = C.load_json(Path(args.brief), {}) or {}
    changes = C.load_json(work / "change_records.json", {}) or {}
    deck = Path(args.deck)
    checks: List[Dict[str, Any]] = []
    issues: List[Dict[str, Any]] = []

    def add_check(name: str, passed: bool, detail: Any = None) -> None:
        checks.append({"check": name, "pass": bool(passed), "detail": detail})
        if not passed:
            issues.append({"code": name, "severity": "warning", "detail": detail})

    corpus = "\n".join(u.get("text", "") for u in (brief.get("corpus") or []))
    fig_ids = {str(x.get("id", "")).lower().replace("fig.", "").replace("figure ", "").strip()
               for x in (brief.get("figures") or [])}
    tab_ids = {str(x.get("id", "")).lower().replace("table ", "").strip()
               for x in (brief.get("tables") or [])}
    all_slide_text = ""
    page_records: List[Dict[str, Any]] = []
    notes_lines: List[str] = []
    evidence_lines: List[str] = ["# 页级证据映射 / Evidence Map", ""]

    if not deck.is_file():
        add_check("editable_pptx_exists", False, str(deck))
        C.dump_json(Path(args.out), {"status": "failed", "checks": checks, "issues": issues})
        return 2
    add_check("editable_pptx_exists", True, {"bytes": deck.stat().st_size, "sha256": C.sha256_file(deck)})

    try:
        from pptx import Presentation
        prs = Presentation(str(deck))
    except Exception as exc:  # noqa: BLE001
        add_check("editable_pptx_openable", False, f"{type(exc).__name__}: {exc}")
        C.dump_json(Path(args.out), {"status": "failed", "checks": checks, "issues": issues})
        return 2
    add_check("editable_pptx_openable", True, {"slides": len(prs.slides)})

    sw, sh = prs.slide_width, prs.slide_height
    specs = model.get("slides") or []
    requested = (brief.get("workorder") or {}).get("slide_count")
    if requested is not None:
        try:
            req = int(re.search(r"\d+", str(requested)).group(0))
            add_check("slide_count_exact", len(prs.slides) == req, {"requested": req, "actual": len(prs.slides)})
        except Exception:
            pass
    elif specs:
        add_check("slide_count_matches_model", len(prs.slides) == len(specs),
                  {"model": len(specs), "actual": len(prs.slides)})

    geom_issues, crop_issues, small_fonts, notes_ok = [], [], [], 0
    for idx, slide in enumerate(prs.slides, 1):
        texts, imgs = [], []
        for shape in slide.shapes:
            try:
                if shape.left < -10000 or shape.top < -10000 or (shape.left + shape.width) > sw + 10000 or (shape.top + shape.height) > sh + 10000:
                    geom_issues.append({"slide": idx, "shape": shape.name, "bounds": [shape.left, shape.top, shape.width, shape.height]})
            except Exception:
                pass
            if getattr(shape, "has_text_frame", False):
                t = shape.text_frame.text.strip()
                if t:
                    texts.append(t)
                    for p in shape.text_frame.paragraphs:
                        for r in p.runs:
                            try:
                                if r.font.size is not None and r.font.size.pt < 13.5:
                                    small_fonts.append({"slide": idx, "text": r.text[:60], "pt": r.font.size.pt})
                            except Exception:
                                pass
            if shape.shape_type == 13:  # PICTURE
                try:
                    if any(abs(getattr(shape, f"crop_{s}", 0.0)) > 0.001 for s in ("left", "right", "top", "bottom")):
                        crop_issues.append({"slide": idx, "shape": shape.name})
                except Exception:
                    pass
                imgs.append(shape.name)
        notes = ""
        if slide.has_notes_slide:
            try:
                notes = slide.notes_slide.notes_text_frame.text.strip()
            except Exception:
                pass
        if notes:
            notes_ok += 1
        joined = "\n".join(texts)
        all_slide_text += "\n" + joined
        spec = specs[idx - 1] if idx <= len(specs) else {}
        ev = spec.get("claim_evidence") or []
        hit = 0
        for e in ev:
            q = str(e.get("quote") or "")
            if q and C.quote_in_text(q, corpus):
                hit += 1
        evidence_lines.append(f"## Slide {idx} — {spec.get('role', '-')} | {spec.get('title', '')}")
        if spec.get("claim"):
            evidence_lines.append(f"- 主张: {spec['claim']}")
        if ev:
            for e in ev:
                evidence_lines.append(f"- [{e.get('kind','section')}] {e.get('source','')} {e.get('locator','')} :: {str(e.get('quote',''))[:300]}")
        else:
            evidence_lines.append("- (无逐字证据绑定)")
        evidence_lines.append("")
        notes_lines.append(f"## Slide {idx} — {spec.get('title','')}\n\n{notes or '(无备注)'}\n")
        page_records.append({
            "slide_no": idx,
            "role": spec.get("role"),
            "title": spec.get("title"),
            "claim": spec.get("claim", ""),
            "evidence_strength": spec.get("evidence_strength"),
            "claim_evidence": ev,
            "evidence_quote_hits": f"{hit}/{len(ev)}" if ev else "n/a",
            "bullets": spec.get("bullets", []),
            "assets": spec.get("assets", []),
            "notes": notes,
            "notes_len": len(notes),
            "uncertainty": spec.get("uncertainty", []),
            "time_sec": spec.get("time_sec"),
            "actual_text": texts,
            "actual_images": imgs,
        })

    add_check("notes_coverage", notes_ok == len(prs.slides), {"with_notes": notes_ok, "total": len(prs.slides)})
    add_check("shapes_within_slide_bounds", len(geom_issues) == 0, geom_issues[:10])
    add_check("images_not_cropped", len(crop_issues) == 0, crop_issues[:10])
    add_check("font_size_legible", len(small_fonts) == 0, small_fonts[:10])

    # Evidence quote fidelity
    total_ev, total_hit = 0, 0
    for p in page_records:
        ev = p["claim_evidence"]
        total_ev += len(ev)
        for e in ev:
            if e.get("quote") and C.quote_in_text(str(e["quote"]), corpus):
                total_hit += 1
    add_check("evidence_quotes_verbatim", total_ev == 0 or total_hit == total_ev,
              {"hits": total_hit, "total": total_ev})
    add_check("evidence_per_slide", all(len(p["claim_evidence"]) > 0 for p in page_records),
              {"pages_without_evidence": [p["slide_no"] for p in page_records if not p["claim_evidence"]]})

    # Fig / Table reference existence
    bad_refs = []
    for m in C.FIG_RE.finditer(all_slide_text):
        n = m.group(1).lstrip("0") or "0"
        if fig_ids and n not in fig_ids:
            bad_refs.append(f"Fig. {m.group(1)}")
    for m in C.TAB_RE.finditer(all_slide_text):
        n = m.group(1).lstrip("0") or "0"
        if tab_ids and n not in tab_ids:
            bad_refs.append(f"Table {m.group(1)}")
    add_check("figure_table_refs_exist", len(bad_refs) == 0, bad_refs[:10])

    # Numeric fidelity: every number token on slides must appear verbatim in corpus
    missing_nums = []
    for m in C.NUM_RE.finditer(all_slide_text):
        tok = m.group(0).strip()
        if re.fullmatch(r"\d{1,2}", tok):  # slide numbers / ordinals
            continue
        if not C.quote_in_text(tok, corpus):
            missing_nums.append(tok)
    add_check("numbers_verbatim_in_source", len(missing_nums) == 0, sorted(set(missing_nums))[:15])

    # Template inheritance check
    base_sha = changes.get("base_sha256")
    tmpl = (brief.get("paths") or {}).get("template") or (brief.get("paths") or {}).get("starting_deck")
    add_check("template_inherited", bool(tmpl and C.sha256_file(Path(str(tmpl))) == base_sha),
              {"template": tmpl, "base_sha256": base_sha, "final_sha256": C.sha256_file(deck)})

    (out_dir / "slide_manifest.json").write_text(json.dumps({
        "case_id": model.get("case_id") or brief.get("case_id"),
        "slide_count": len(prs.slides),
        "pages": page_records,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "evidence-map.json").write_text(json.dumps({
        "case_id": model.get("case_id") or brief.get("case_id"),
        "evidence_quote_hits": f"{total_hit}/{total_ev}",
        "pages": [{"slide_no": p["slide_no"], "role": p["role"], "claim": p["claim"],
                   "evidence": p["claim_evidence"], "strength": p["evidence_strength"],
                   "quote_hits": p["evidence_quote_hits"]} for p in page_records],
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "evidence-map.md").write_text("\n".join(evidence_lines), encoding="utf-8")
    (out_dir / "speaker-notes.md").write_text("# 讲稿 / Speaker Notes\n\n" + "\n".join(notes_lines), encoding="utf-8")

    passed = sum(1 for c in checks if c["pass"])
    report = {
        "status": "ok" if passed == len(checks) else "partial",
        "checks_passed": passed,
        "checks_total": len(checks),
        "checks": checks,
        "issues": issues,
        "slide_count": len(prs.slides),
        "evidence_quote_hits": f"{total_hit}/{total_ev}",
        "generated_at": C.now_iso(),
    }
    C.dump_json(Path(args.out), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
