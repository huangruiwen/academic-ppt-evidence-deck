#!/usr/bin/env python3
"""Inspect an actual PPTX template / starting deck without modifying it.

Usage:
  python3 inspect_template.py <deck.pptx> [-o /app/work/template_report.json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

PLACEHOLDER_ROLE = {
    "TITLE": "title", "CENTER_TITLE": "title", "SUBTITLE": "subtitle",
    "BODY": "body", "OBJECT": "content", "PICTURE": "figure",
    "CHART": "chart", "TABLE": "table", "FOOTER": "footer",
    "SLIDE_NUMBER": "slide_number", "DATE": "date",
}


def emu_in(v: Any) -> float:
    try:
        return round(float(v) / 914400.0, 3)
    except Exception:
        return 0.0


def theme_info(path: Path) -> Dict[str, Any]:
    out: Dict[str, Any] = {"fonts": {}, "colors": []}
    try:
        with zipfile.ZipFile(str(path)) as zf:
            names = [n for n in zf.namelist() if re.match(r"ppt/theme/theme\d+\.xml$", n)]
            for name in names[:3]:
                xml = zf.read(name).decode("utf-8", errors="replace")
                fonts = re.findall(r'<a:(?:latin|ea|cs)\s+typeface="([^"]+)"', xml)
                colors = re.findall(r'<a:srgbClr\s+val="([0-9A-Fa-f]{6})"', xml)
                out["fonts"][name] = sorted(set(fonts))[:20]
                out["colors"] = sorted(set(out["colors"] + colors))[:20]
    except Exception as exc:  # noqa: BLE001
        out["warning"] = str(exc)
    return out


def shape_info(shape: Any) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "name": getattr(shape, "name", ""),
        "shape_type": str(getattr(shape, "shape_type", "")),
        "left_in": emu_in(getattr(shape, "left", 0)),
        "top_in": emu_in(getattr(shape, "top", 0)),
        "width_in": emu_in(getattr(shape, "width", 0)),
        "height_in": emu_in(getattr(shape, "height", 0)),
    }
    try:
        ph = shape.placeholder_format
        info["placeholder"] = {
            "idx": int(ph.idx),
            "type": str(ph.type),
            "role": PLACEHOLDER_ROLE.get(str(ph.type).split(" ")[0], "other"),
        }
    except Exception:
        info["placeholder"] = None
    if getattr(shape, "has_text_frame", False):
        tf = shape.text_frame
        paras = []
        for p in tf.paragraphs[:12]:
            runs = []
            for r in p.runs[:6]:
                runs.append({
                    "text": r.text[:200],
                    "font": getattr(r.font, "name", None),
                    "size_pt": round(r.font.size.pt, 1) if getattr(r.font, "size", None) else None,
                    "bold": bool(r.font.bold),
                })
            paras.append({"level": p.level, "text": p.text[:400], "runs": runs})
        info["text_paragraphs"] = paras
        info["text"] = tf.text[:1000]
        try:
            info["word_wrap"] = tf.word_wrap
            info["auto_size"] = str(tf.auto_size)
        except Exception:
            pass
    if getattr(shape, "has_table", False):
        tbl = shape.table
        info["table"] = {"rows": len(tbl.rows), "cols": len(tbl.columns)}
    if info["shape_type"].startswith("PICTURE"):
        info["image"] = True
    return info


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("deck")
    ap.add_argument("-o", "--out", default=str(C.WORK_DIR / "template_report.json"))
    args = ap.parse_args()
    path = Path(args.deck)
    report: Dict[str, Any] = {
        "path": str(path),
        "exists": path.is_file(),
        "sha256": C.sha256_file(path) if path.is_file() else None,
        "bytes": path.stat().st_size if path.is_file() else None,
        "theme": theme_info(path) if path.is_file() else {},
        "status": "ok",
    }
    if not path.is_file():
        report["status"] = "missing"
        C.dump_json(Path(args.out), report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1
    try:
        from pptx import Presentation
        prs = Presentation(str(path))
        report["slide_width_in"] = emu_in(prs.slide_width)
        report["slide_height_in"] = emu_in(prs.slide_height)
        report["slide_count"] = len(prs.slides)
        report["layouts"] = []
        for mi, master in enumerate(prs.slide_masters):
            for li, layout in enumerate(master.slide_layouts):
                ph = []
                for sh in layout.placeholders:
                    try:
                        ph.append({
                            "idx": int(sh.placeholder_format.idx),
                            "type": str(sh.placeholder_format.type),
                            "role": PLACEHOLDER_ROLE.get(str(sh.placeholder_format.type).split(" ")[0], "other"),
                            "left_in": emu_in(sh.left), "top_in": emu_in(sh.top),
                            "width_in": emu_in(sh.width), "height_in": emu_in(sh.height),
                            "name": sh.name,
                        })
                    except Exception:
                        continue
                report["layouts"].append({
                    "master": mi, "index": li, "name": layout.name,
                    "placeholders": ph,
                    "shapes": [shape_info(s) for s in layout.shapes][:20],
                })
        report["slides"] = []
        for si, slide in enumerate(prs.slides, 1):
            try:
                layout_name = slide.slide_layout.name
            except Exception:
                layout_name = None
            notes = ""
            if slide.has_notes_slide:
                try:
                    notes = slide.notes_slide.notes_text_frame.text[:2000]
                except Exception:
                    pass
            report["slides"].append({
                "slide_no": si,
                "layout": layout_name,
                "shapes": [shape_info(s) for s in slide.shapes],
                "notes": notes,
                "is_sample": bool(re.search(r"click to edit|点击此处|lorem ipsum|sample|示例|placeholder|单击此处", " ".join(
                    str(s.get("text", "")) for s in [shape_info(x) for x in slide.shapes]), re.I)),
            })
        # role suggestions based on placeholder structure
        suggestions = {}
        for lay in report["layouts"]:
            roles = {p["role"] for p in lay["placeholders"]}
            name = (lay["name"] or "").lower()
            bad_name = any(k in name for k in ("section", "blank", "title only", "vertical", "节标题", "空白"))
            if "title" in roles and "body" not in roles and ("subtitle" in roles or "title" in name) and "title" not in suggestions:
                suggestions["title"] = lay["index"]
            if ("picture" in roles or "figure" in name or "图" in name) and not bad_name:
                suggestions.setdefault("figure", lay["index"])
            if ("table" in roles or "table" in name or "表" in name) and not bad_name:
                suggestions.setdefault("table", lay["index"])
            if ("body" in roles or "content" in roles) and not bad_name and "content" not in suggestions:
                suggestions["content"] = lay["index"]
        if "content" not in suggestions:
            for lay in report["layouts"]:
                roles = {p["role"] for p in lay["placeholders"]}
                if "body" in roles or "content" in roles:
                    suggestions["content"] = lay["index"]
                    break
        report["suggested_layout_index"] = suggestions
    except Exception as exc:  # noqa: BLE001
        report["status"] = "error"
        report["error"] = f"{type(exc).__name__}: {exc}"
    C.dump_json(Path(args.out), report)
    print(json.dumps({
        "status": report["status"],
        "path": report["path"],
        "slide_count": report.get("slide_count"),
        "slide_width_in": report.get("slide_width_in"),
        "slide_height_in": report.get("slide_height_in"),
        "layouts": [f"{l['index']}:{l['name']}" for l in report.get("layouts", [])],
        "suggested_layout_index": report.get("suggested_layout_index"),
        "error": report.get("error"),
        "out": str(args.out),
    }, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
