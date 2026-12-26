#!/usr/bin/env python3
"""Create a synthetic local fixture for end-to-end self-testing (NOT a formal case)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import common as C  # noqa: E402


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/p2d_selftest")
    inp = root / "input"
    (inp / "artifacts").mkdir(parents=True, exist_ok=True)
    (root / "work").mkdir(parents=True, exist_ok=True)
    (root / "output").mkdir(parents=True, exist_ok=True)

    paper = """[[PAGE 1]]
# Synthetic Method Paper (FIXTURE ONLY)

Abstract. We propose a synthetic pipeline for demonstration. The proposed method achieves 93.4% accuracy on the fixture set, compared with 81.2% for the baseline.

[[PAGE 2]]
## 1. Introduction
Reliable evidence mapping in academic slides is important. However, existing workflows often copy paper paragraphs into slides without preserving figure locators.

## 2. Method
We propose a three-step pipeline: (1) extract verbatim claims; (2) bind each claim to a source locator; (3) render and verify the deck. Fig. 1 shows the workflow schematic.

Fig. 1. Overview of the three-step synthetic pipeline. Schematic, not experimental data.

[[PAGE 3]]
## 3. Results
The proposed method reaches 93.4% accuracy on the fixture set (n=1200, p < 0.001), improving over the 81.2% baseline by 12.2 percentage points.

Table 1. Accuracy comparison on the fixture set.
Method | Accuracy | n
Baseline | 81.2% | 1200
Proposed | 93.4% | 1200

Fig. 2. Error distribution on the fixture set.

## 4. Limitations
The fixture contains only synthetic numbers; generalization to real papers is not evaluated.
"""
    (inp / "paper.md").write_text(paper, encoding="utf-8")

    case = {
        "case_id": "SYN-SELFTEST",
        "output_contract": ["case_id", "status", "editable_source", "export_artifact", "content_map", "compliance_checks", "exceptions"],
        "task": "Build a 3-slide academic presentation; audience: peers; duration: 3 minutes.",
    }
    C.dump_json(inp / "case.json", case)
    (inp / "task.md").write_text(
        "# Synthetic task\nMode: create. Total slides: 3. Audience: peers. Duration: 3 minutes. "
        "Template inheritance: preserve target-template.pptx master and footer.", encoding="utf-8")
    C.dump_json(inp / "material.json", {"materials": [{"path": "paper.md", "role": "paper"}]})
    C.dump_json(inp / "artifacts" / "slide-workorder.json", {
        "mode": "create", "slide_count": 3, "audience": "peers", "duration_minutes": 3,
        "source_preservation": True, "template_inheritance": True,
    })

    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = "Click to edit Master title style"
    # add one sample content slide so drop_samples is exercised
    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "Sample Slide Title"
    s2.placeholders[1].text = "Click to edit Master text styles"
    prs.save(str(inp / "target-template.pptx"))

    from PIL import Image, ImageDraw
    im = Image.new("RGB", (640, 360), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([40, 40, 600, 320], outline="#225588", width=4)
    d.text((80, 160), "SYNTHETIC FIG 2", fill="#225588")
    im.save(str(inp / "fig2.png"))
    print(json.dumps({"fixture": str(root), "files": sorted(str(p.relative_to(root)) for p in inp.rglob("*") if p.is_file())}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
