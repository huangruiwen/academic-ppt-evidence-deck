#!/usr/bin/env python3
"""Export a REAL PDF and one contact-sheet PNG preview, then check rendering.

Never fabricates a PDF or preview. If no office renderer is available, writes an
honest 'export_unavailable' report so the caller can set status=partial.

Usage:
  python3 render_export.py --deck /app/output/presentation.pptx --work /app/work \
      --out /app/output/rendered
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402


def render_pdf(deck: Path, target_dir: Path) -> Dict[str, Any]:
    soffice = C.which("soffice", "libreoffice")
    if not soffice:
        return {"ok": False, "reason": "office_renderer_unavailable", "tried": ["soffice", "libreoffice"]}
    profile = C.WORK_DIR / "lo_profile"
    C.ensure_dir(profile)
    cmd = [soffice, "--headless", "--norestore", "--nodefault",
           f"-env:UserInstallation=file://{profile}",
           "--convert-to", "pdf", "--outdir", str(target_dir), str(deck)]
    r = C.run_cmd(cmd, timeout=240)
    pdf = target_dir / (deck.stem + ".pdf")
    if r.get("returncode") == 0 and pdf.is_file() and pdf.stat().st_size > 500:
        return {"ok": True, "pdf": str(pdf), "renderer": soffice, "cmd": cmd}
    return {"ok": False, "reason": "soffice_convert_failed", "detail": (r.get("stderr") or r.get("stdout") or "")[:1500]}


def pdf_pages(pdf: Path) -> Dict[str, Any]:
    info: Dict[str, Any] = {"pages": None, "text_chars": 0, "fonts": [], "extractor": None}
    try:
        import fitz
        doc = fitz.open(str(pdf))
        info["pages"] = len(doc)
        info["text_chars"] = sum(len(p.get_text("text") or "") for p in doc)
        info["fonts"] = sorted({f[3] for p in doc for f in (p.get_fonts() or [])})[:40]
        info["extractor"] = "pymupdf"
        doc.close()
        return info
    except Exception:
        pass
    try:
        from pypdf import PdfReader
        rd = PdfReader(str(pdf))
        info["pages"] = len(rd.pages)
        info["text_chars"] = sum(len(p.extract_text() or "") for p in rd.pages)
        info["extractor"] = "pypdf"
    except Exception:
        pass
    if C.which("pdftotext"):
        r = C.run_cmd(["pdftotext", str(pdf), "-"])
        if r.get("returncode") == 0:
            info["text_chars"] = len(r.get("stdout", ""))
            info["extractor"] = info["extractor"] or "pdftotext"
    if C.which("pdftoppm"):
        r = C.run_cmd(["pdfinfo", str(pdf)])
        m = re.search(r"Pages:\s*(\d+)", r.get("stdout", ""))
        if m:
            info["pages"] = int(m.group(1))
    if C.which("pdffonts"):
        r = C.run_cmd(["pdffonts", str(pdf)])
        lines = [ln.split()[0] for ln in r.get("stdout", "").splitlines()[2:] if ln.strip()]
        info["fonts"] = sorted(set(lines))[:40]
    return info


def png_previews(pdf: Path, tmp_dir: Path) -> List[Path]:
    C.ensure_dir(tmp_dir)
    outputs: List[Path] = []
    # Try PyMuPDF first
    try:
        import fitz
        doc = fitz.open(str(pdf))
        for i, page in enumerate(doc, 1):
            pix = page.get_pixmap(matrix=fitz.Matrix(1.1, 1.1), alpha=False)
            p = tmp_dir / f"slide-{i:03d}.png"
            pix.save(str(p))
            outputs.append(p)
        doc.close()
        return outputs
    except Exception:
        pass
    if C.which("pdftoppm"):
        r = C.run_cmd(["pdftoppm", "-png", "-r", "90", str(pdf), str(tmp_dir / "slide")])
        if r.get("returncode") == 0:
            outputs = sorted(tmp_dir.glob("slide-*.png"))
            return outputs
    return outputs


def make_contact_sheet(pngs: List[Path], out_png: Path, cols: int = 3) -> bool:
    if not pngs:
        return False
    try:
        from PIL import Image, ImageDraw
        imgs = [Image.open(str(p)).convert("RGB") for p in pngs]
        cell_w = max(im.width for im in imgs)
        cell_h = max(im.height for im in imgs)
        rows = math.ceil(len(imgs) / cols)
        pad, label = 14, 26
        sheet = Image.new("RGB", (cols * (cell_w + pad) + pad, rows * (cell_h + label + pad) + pad), "#eef1f5")
        draw = ImageDraw.Draw(sheet)
        for i, im in enumerate(imgs):
            r, c = divmod(i, cols)
            x = pad + c * (cell_w + pad)
            y = pad + r * (cell_h + label + pad)
            draw.rectangle([x, y, x + cell_w, y + cell_h], fill="white", outline="#b8c2cc")
            thumb = im.copy()
            thumb.thumbnail((cell_w, cell_h))
            sheet.paste(thumb, (x + (cell_w - thumb.width) // 2, y + (cell_h - thumb.height) // 2))
            draw.text((x + 4, y + cell_h + 4), f"Slide {i + 1}", fill="#333333")
            im.close()
        C.ensure_dir(out_png.parent)
        sheet.save(str(out_png), optimize=True)
        for im in imgs:
            im.close()
        return True
    except Exception:
        return False


def overflow_estimate(deck: Path) -> List[Dict[str, Any]]:
    """Conservative geometry + text-density heuristic (not a substitute for visual check)."""
    issues: List[Dict[str, Any]] = []
    try:
        from pptx import Presentation
        prs = Presentation(str(deck))
        sw, sh = prs.slide_width / 914400.0, prs.slide_height / 914400.0
        for i, slide in enumerate(prs.slides, 1):
            for shape in slide.shapes:
                if not getattr(shape, "has_text_frame", False):
                    continue
                w, h = shape.width / 914400.0, shape.height / 914400.0
                txt = shape.text_frame.text.strip()
                if not txt or w <= 0 or h <= 0:
                    continue
                sizes = [r.font.size.pt for p in shape.text_frame.paragraphs for r in p.runs if getattr(r.font, "size", None)]
                pt = sum(sizes) / len(sizes) if sizes else 16.0
                # CJK char ~ pt wide, Latin ~ 0.55pt wide
                cjk = sum(1 for ch in txt if ord(ch) > 127)
                width_pt = max(1.0, (w - 0.16) * 72)
                lines = 0
                for para in txt.splitlines():
                    pcjk = sum(1 for ch in para if ord(ch) > 127)
                    platin = len(para) - pcjk
                    est_pt = pcjk * pt + platin * pt * 0.56
                    lines += max(1, math.ceil(est_pt / width_pt))
                need_h = lines * pt * 1.24 / 72 + 0.08
                if need_h > h * 1.18:
                    issues.append({"slide": i, "shape": shape.name, "estimated_lines": lines,
                                   "box_h_in": round(h, 2), "needed_h_in": round(need_h, 2),
                                   "text": txt[:100]})
    except Exception:
        pass
    return issues


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", default=str(C.OUTPUT_DIR / "presentation.pptx"))
    ap.add_argument("--work", default=str(C.WORK_DIR))
    ap.add_argument("--out", default=str(C.OUTPUT_DIR / "rendered"))
    args = ap.parse_args()
    deck = Path(args.deck)
    work = C.ensure_dir(Path(args.work))
    out = C.ensure_dir(Path(args.out))
    tmp = work / "render_tmp"
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    C.ensure_dir(tmp)

    report: Dict[str, Any] = {"deck": str(deck), "generated_at": C.now_iso(),
                              "status": "not_attempted", "pdf": None, "previews": [],
                              "pdf_info": {}, "layout_estimate_issues": [], "warnings": []}
    if not deck.is_file():
        report["status"] = "export_failed"
        report["warnings"].append("deck_missing")
        C.dump_json(work / "render_report.json", report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2

    export = render_pdf(deck, out)
    if export["ok"]:
        pdf = Path(export["pdf"])
        final_pdf = out / "presentation.pdf"
        if pdf.resolve() != final_pdf.resolve():
            shutil.copy2(str(pdf), str(final_pdf))
        info = pdf_pages(final_pdf)
        pngs = png_previews(final_pdf, tmp)
        sheet = out / "contact-sheet.png"
        made = make_contact_sheet(pngs, sheet)
        # keep only the single contact sheet in /app/output to respect image budgets
        shutil.rmtree(tmp, ignore_errors=True)
        report.update({
            "status": "ok",
            "renderer": export["renderer"],
            "pdf": str(final_pdf),
            "pdf_sha256": C.sha256_file(final_pdf),
            "pdf_info": info,
            "previews": [str(sheet)] if made else [],
            "page_count_match": None,
        })
        try:
            from pptx import Presentation
            report["page_count_match"] = (info["pages"] == len(Presentation(str(deck)).slides))
        except Exception:
            pass
        if info["pages"] is None:
            report["warnings"].append("pdf_page_count_unverified")
        if not made:
            report["warnings"].append("png_preview_unavailable")
        fonts = [f.lower() for f in (info.get("fonts") or [])]
        bad = [f for f in fonts if "not embedded" in f or "fallback" in f or f in ("", "unknown")]
        if bad:
            report["warnings"].append("font_substitution_suspected:" + ",".join(bad[:5]))
    else:
        report["status"] = "export_unavailable"
        report["warnings"].append(export["reason"])
        if export.get("detail"):
            report["warnings"].append(export["detail"][:300])

    report["layout_estimate_issues"] = overflow_estimate(deck)
    if report["layout_estimate_issues"]:
        report["warnings"].append("possible_text_overflow")
    C.dump_json(work / "render_report.json", report)
    print(json.dumps({
        "status": report["status"],
        "pdf": report["pdf"],
        "previews": report["previews"],
        "pdf_info": report["pdf_info"],
        "page_count_match": report.get("page_count_match"),
        "layout_estimate_issues": len(report["layout_estimate_issues"]),
        "warnings": report["warnings"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
