#!/usr/bin/env python3
"""End-to-end local self-test using a synthetic fixture (no formal case data)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
TESTS = ROOT / "tests"


def run(cmd: list, env: dict) -> None:
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        print("FAILED:", " ".join(cmd))
        print(proc.stdout[-3000:])
        print(proc.stderr[-3000:])
        raise SystemExit(proc.returncode)


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/p2d_selftest")
    env = os.environ.copy()
    env.update({
        "P2D_INPUT_DIR": str(root / "input"),
        "P2D_WORK_DIR": str(root / "work"),
        "P2D_OUTPUT_DIR": str(root / "output"),
        "SKILL_DIR": str(ROOT),
        "PYTHONUTF8": "1",
    })
    py = sys.executable
    run([py, str(TESTS / "make_fixture.py"), str(root)], env)
    run([py, str(SCRIPTS / "discover.py"), "--out", str(root / "work/brief.json")], env)
    run([py, str(SCRIPTS / "extract_figures.py"), "--out", str(root / "work/figure_candidates.json")], env)
    run([py, str(SCRIPTS / "inspect_template.py"), str(root / "input/target-template.pptx"),
         "-o", str(root / "work/template_report.json")], env)
    run([py, str(SCRIPTS / "draft_model.py"), "--out", str(root / "work/deck-model.draft.json")], env)
    brief = json.loads((root / "work/brief.json").read_text(encoding="utf-8"))
    assert brief["case_id"] == "SYN-SELFTEST"
    assert brief["output_contract"]
    assert len(brief["figures"]) >= 2
    assert (root / "work/deck-model.draft.json").is_file()

    # Use a small verified model built from the synthetic source text
    model = {
        "case_id": "SYN-SELFTEST", "title": "Fixture deck", "goal": "self-test", "audience": "peers",
        "duration_minutes": 3, "mode": "create", "base_slide_policy": "drop_samples",
        "narrative_arc": ["method", "result", "limitation"],
        "slides": [
            {"slide_no": 1, "role": "method", "layout_index": 1, "title": "Three-step pipeline",
             "claim": "Three-step pipeline binds claims to locators.", "evidence_strength": "moderate",
             "claim_evidence": [{"locator": "p.2 / Fig. 1", "source": "paper.md",
                                 "quote": "We propose a three-step pipeline: (1) extract verbatim claims; (2) bind each claim to a source locator; (3) render and verify the deck.",
                                 "kind": "schematic"}],
             "bullets": ["(1) extract verbatim claims", "(2) bind each claim to a source locator"],
             "notes": "Transition + schematic caveat.", "time_sec": 60, "uncertainty": []},
            {"slide_no": 2, "role": "result", "layout_index": 1, "title": "93.4% vs 81.2%",
             "claim": "Proposed method reaches 93.4% accuracy versus 81.2% baseline.", "evidence_strength": "strong",
             "claim_evidence": [{"locator": "p.3 / Table 1", "source": "paper.md",
                                 "quote": "Proposed | 93.4% | 1200", "kind": "table"}],
             "bullets": ["93.4% accuracy (n=1200, p < 0.001)", "baseline 81.2%"],
             "assets": [{"path": str(root / "input/fig2.png"), "kind": "figure",
                         "caption": "Fig. 2. Error distribution on the fixture set."}],
             "notes": "Emphasize n and p value; Q&A.", "time_sec": 120, "uncertainty": []},
            {"slide_no": 3, "role": "limitation", "layout_index": 1, "title": "Synthetic only",
             "claim": "Generalization to real papers is not evaluated.", "evidence_strength": "moderate",
             "claim_evidence": [{"locator": "p.3 / §4", "source": "paper.md",
                                 "quote": "The fixture contains only synthetic numbers; generalization to real papers is not evaluated.",
                                 "kind": "section"}],
             "bullets": ["synthetic numbers only"], "notes": "State boundary honestly.",
             "time_sec": 60, "uncertainty": []},
        ],
    }
    (root / "work/deck-model.json").write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
    run([py, str(SCRIPTS / "check_model.py"), str(root / "work/deck-model.json"),
         "--out", str(root / "work/model-check.json")], env)
    run([py, str(SCRIPTS / "run_pipeline.py"), "--model", str(root / "work/deck-model.json")], env)
    res = json.loads((root / "output/result.json").read_text(encoding="utf-8"))
    assert res["case_id"] == "SYN-SELFTEST"
    assert res["status"] in ("completed", "partial")
    assert (root / "output/presentation.pptx").is_file()
    assert len(res["content_map"]) == 3
    assert all(f in res for f in brief["output_contract"])
    assert (root / "output/evidence-map.md").is_file()
    assert (root / "output/speaker-notes.md").is_file()
    assert (root / "work/slide_diff.md").is_file()
    print(json.dumps({
        "self_test": "passed",
        "status": res["status"],
        "checks": f"{res['compliance_checks']['checks_passed']}/{res['compliance_checks']['checks_total']}",
        "contract_coverage": f"{sum(f in res for f in brief['output_contract'])}/{len(brief['output_contract'])}",
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
