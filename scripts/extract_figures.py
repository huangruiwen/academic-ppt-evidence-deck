#!/usr/bin/env python3
"""Extract REAL embedded figures from input PDFs and bind them to Fig. N captions.

No synthetic figures are ever produced. Each candidate records exact source PDF,
page, caption quote, and file path for the deck builder's `assets` field.

Usage:
  python3 extract_figures.py --brief /app/work/brief.json --out /app/work/figure_candidates.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402


def page_fig_captions(page_text: str) -> List[Tuple[str, str]]:
    out = []
    for line in (page_text or "").splitlines():
        m = C.FIG_RE.search(line)
        if m:
            out.append((f"Fig. {m.group(1)}", C.norm_text(line)[:400]))
    return out


def from_pymupdf(pdf: Path, out_dir: Path, source: str) -> List[Dict[str, Any]]:
    import fitz
    from PIL import Image
    found: List[Dict[str, Any]] = []
    doc = fitz.open(str(pdf))
    if doc.is_encrypted:
        try:
            doc.authenticate("")
        except Exception:
            pass
    for pno, page in enumerate(doc, 1):
        caps = page_fig_captions(page.get_text("text") or "")
        imgs = page.get_images(full=True) or []
        for j, img in enumerate(imgs, 1):
            xref = img[0]
            try:
                data = doc.extract_image(xref)
                if not data or len(data.get("image") or b"") < 2000:
                    continue
                ext = (data.get("ext") or "png").lower()
                if ext == "jpeg":
                    ext = "jpg"
                out_p = out_dir / f"{C.safe_name(pdf.stem)}-p{pno}-img{j}.{ext}"
                out_p.write_bytes(data["image"])
                w = h = None
                try:
                    with Image.open(str(out_p)) as im:
                        w, h = im.size
                except Exception:
                    pass
                if w is not None and (w < 120 or (h or 0) < 120):
                    continue  # skip tiny icons / bullets
                caption = caps[min(j - 1, len(caps) - 1)] if caps else None
                found.append({
                    "path": str(out_p), "source": source, "pdf_page": pno,
                    "fig_id": caption[0] if caption else None,
                    "caption": caption[1] if caption else None,
                    "locator": (f"{caption[0]}, p.{pno}" if caption else f"p.{pno}, embedded image {j}"),
                    "width": w, "height": h, "bytes": out_p.stat().st_size,
                    "method": "pymupdf_extract_image",
                })
            except Exception:
                continue
    doc.close()
    return found


def from_pdfimages(pdf: Path, out_dir: Path, source: str) -> List[Dict[str, Any]]:
    if not C.which("pdfimages"):
        return []
    prefix = out_dir / C.safe_name(pdf.stem)
    r = C.run_cmd(["pdfimages", "-png", str(pdf), str(prefix)], timeout=180)
    if r.get("returncode") != 0:
        return []
    caps_by_page: Dict[int, List[Tuple[str, str]]] = {}
    if C.which("pdftotext"):
        tr = C.run_cmd(["pdftotext", "-layout", str(pdf), "-"])
        for i, chunk in enumerate((tr.get("stdout") or "").split("\f"), 1):
            caps_by_page[i] = page_fig_captions(chunk)
    found = []
    for p in sorted(out_dir.glob(C.safe_name(pdf.stem) + "-*.png")):
        try:
            if p.stat().st_size < 2000:
                continue
            from PIL import Image
            with Image.open(str(p)) as im:
                w, h = im.size
            if w < 120 or h < 120:
                continue
        except Exception:
            continue
        m = re.search(r"-(\d+)\.png$", p.name)
        caps = caps_by_page.get(1, [])
        cap = caps[0] if caps else None
        found.append({
            "path": str(p), "source": source, "pdf_page": None,
            "fig_id": cap[0] if cap else None, "caption": cap[1] if cap else None,
            "locator": (f"{cap[0]}" if cap else "embedded pdf image"),
            "width": w, "height": h, "bytes": p.stat().st_size,
            "method": "pdfimages",
        })
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--brief", default=str(C.WORK_DIR / "brief.json"))
    ap.add_argument("--out", default=str(C.WORK_DIR / "figure_candidates.json"))
    args = ap.parse_args()
    brief = C.load_json(Path(args.brief), {}) or {}
    out_dir = C.ensure_dir((Path((brief.get("paths") or {}).get("work_dir") or C.WORK_DIR) / "extracted_figures"))
    candidates: List[Dict[str, Any]] = []
    notes: List[str] = []
    for f in (brief.get("files") or []):
        if f.get("ext", "").lower() == ".pdf":
            pdf = Path(f["path"])
            extracted = []
            try:
                extracted = from_pymupdf(pdf, out_dir, f["relative"])
            except Exception as exc:  # noqa: BLE001
                notes.append(f"pymupdf image extraction failed for {f['relative']}: {type(exc).__name__}")
            if not extracted:
                extracted = from_pdfimages(pdf, out_dir, f["relative"])
            if not extracted:
                notes.append(f"no_extractable_embedded_images: {f['relative']}")
            candidates.extend(extracted)
        elif f.get("kind") == "image":
            candidates.append({
                "path": f["path"], "source": f["relative"], "pdf_page": None,
                "fig_id": None, "caption": None, "locator": f["relative"],
                "bytes": f.get("bytes"), "method": "direct_image_file",
            })
    report = {
        "candidates": candidates,
        "count": len(candidates),
        "notes": notes,
        "warning": "Verify each candidate against the paper caption before use; never insert unrelated images.",
        "generated_at": C.now_iso(),
    }
    C.dump_json(Path(args.out), report)
    print(json.dumps({
        "count": len(candidates),
        "with_fig_id": sum(1 for c in candidates if c.get("fig_id")),
        "notes": notes,
        "out": str(args.out),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
