#!/usr/bin/env python3
"""Create a DRAFT deck-model skeleton from real discovered inputs.

This is NOT an answer generator: it only lays out the requested number of
slides, assigns template layouts, and attaches verbatim candidate quotes from
the real extracted material. The agent MUST review/replace every claim,
bullet, figure reference, and speaker note before running build_deck.py.

Usage:
  python3 draft_model.py --brief /app/work/brief.json --template-report /app/work/template_report.json \
      --out /app/work/deck-model.draft.json
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

DEFAULT_ROLES = [
    "title", "motivation", "question", "method", "result",
    "figure", "result", "table", "discussion", "limitation", "conclusion", "references",
]


def role_sequence(n: int) -> List[str]:
    if n <= 0:
        return []
    if n <= len(DEFAULT_ROLES):
        roles = list(DEFAULT_ROLES[:n])
        roles[-1] = "conclusion" if roles[-1] not in ("conclusion", "references") else roles[-1]
        return roles
    roles = list(DEFAULT_ROLES)
    while len(roles) < n:
        roles.insert(-1, "supporting_result")
    return roles[:n]


def pick_layout(role: str, suggestions: Dict[str, int], max_idx: int) -> int:
    key = "content"
    if role == "title":
        key = "title"
    elif role in ("figure", "supporting_result"):
        key = "figure"
    elif role == "table":
        key = "table"
    idx = suggestions.get(key, suggestions.get("content", 0))
    return min(max(int(idx), 0), max(max_idx, 0))


def candidate_sentences(units: List[Dict[str, Any]], keywords: List[str], limit: int = 3) -> List[Dict[str, Any]]:
    out = []
    for u in units:
        text = u.get("text", "")
        for line in text.splitlines():
            s = C.norm_text(line)
            if 35 <= len(s) <= 420 and any(k.lower() in s.lower() for k in keywords):
                out.append({"source": u.get("source"), "locator": u.get("locator"), "quote": s})
                if len(out) >= limit:
                    return out
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--brief", default=str(C.WORK_DIR / "brief.json"))
    ap.add_argument("--template-report", default=str(C.WORK_DIR / "template_report.json"))
    ap.add_argument("--out", default=str(C.WORK_DIR / "deck-model.draft.json"))
    args = ap.parse_args()
    brief = C.load_json(Path(args.brief), {}) or {}
    treport = C.load_json(Path(args.template_report), {}) or {}
    wo = brief.get("workorder") or {}
    units = brief.get("corpus") or []
    suggestions = treport.get("suggested_layout_index") or {}
    max_lay = max([0] + [int(l.get("index", 0)) for l in (treport.get("layouts") or [])])

    try:
        n = int(re.search(r"\d+", str(wo.get("slide_count"))).group(0))
    except Exception:
        n = 10
    n = max(1, min(n, 40))
    try:
        duration = float(re.search(r"\d+(\.\d+)?", str(wo.get("duration_minutes"))).group(0))
    except Exception:
        duration = max(5.0, n * 1.0)
    per_sec = int(round(duration * 60 / n))
    roles = role_sequence(n)
    figures = brief.get("figures") or []
    tables = brief.get("tables") or []
    numbers = brief.get("numbers") or []

    kw_by_role = {
        "motivation": ["background", "important", "challenge", "problem", "however", "limitation", "背景", "问题"],
        "question": ["we ask", "aim", "objective", "question", "hypothesis", "目标", "研究问题"],
        "method": ["method", "we propose", "approach", "framework", "dataset", "protocol", "方法"],
        "result": ["result", "achieve", "outperform", "significant", "p <", "accuracy", "结果"],
        "figure": ["Fig.", "Figure", "图"],
        "table": ["Table", "表"],
        "discussion": ["discuss", "suggest", "indicate", "interpret", "讨论"],
        "limitation": ["limitation", "future work", "caveat", "cannot", "局限"],
        "conclusion": ["conclusion", "in summary", "overall", "结论"],
    }

    slides = []
    fig_i, tab_i = 0, 0
    for i, role in enumerate(roles, 1):
        ev: List[Dict[str, Any]] = []
        if role == "figure" and figures:
            f = figures[fig_i % len(figures)]
            fig_i += 1
            ev.append({"locator": f"{f['id']}, {f['locator']}", "source": f["source"],
                       "quote": f["caption_quote"], "kind": "schematic" if f.get("type") == "schematic" else "figure"})
        elif role == "table" and tables:
            t = tables[tab_i % len(tables)]
            tab_i += 1
            ev.append({"locator": f"{t['id']}, {t['locator']}", "source": t["source"],
                       "quote": t["caption_quote"], "kind": "table"})
        else:
            for c in candidate_sentences(units, kw_by_role.get(role, ["result", "method"]), 2):
                ev.append({"locator": c["locator"], "source": c["source"], "quote": c["quote"], "kind": "section"})
        if not ev and numbers:
            num = numbers[min(i * 3, len(numbers) - 1)]
            ev.append({"locator": num["locator"], "source": num["source"], "quote": num["context"], "kind": "number"})
        slides.append({
            "slide_no": i,
            "role": role,
            "layout_index": pick_layout(role, suggestions, max_lay),
            "title": f"[待填写] {role} — 页 {i}",
            "claim": "",
            "claim_evidence": ev,
            "evidence_strength": "weak" if any(e.get("kind") == "schematic" for e in ev) else "moderate",
            "bullets": [],
            "table": None,
            "assets": [],
            "notes": "",
            "uncertainty": [],
            "time_sec": per_sec,
            "draft_review_required": True,
        })

    draft = {
        "draft": True,
        "review_required": True,
        "warning": "DRAFT SKELETON ONLY — replace every title/claim/bullet/note with verified content from the real material before building.",
        "case_id": brief.get("case_id"),
        "title": "",
        "goal": "",
        "audience": wo.get("audience"),
        "duration_minutes": wo.get("duration_minutes") or round(duration, 1),
        "mode": wo.get("mode") or "create",
        "base_slide_policy": "drop_samples",
        "narrative_arc": ["研究问题", "方法", "关键证据", "结论与局限"],
        "slides": slides,
        "uncertainty": list(brief.get("warnings") or []),
    }
    C.dump_json(Path(args.out), draft)
    print(json.dumps({
        "status": "draft_created",
        "out": str(args.out),
        "slide_count": n,
        "duration_minutes": draft["duration_minutes"],
        "roles": roles,
        "candidate_evidence_total": sum(len(s["claim_evidence"]) for s in slides),
        "warning": draft["warning"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
