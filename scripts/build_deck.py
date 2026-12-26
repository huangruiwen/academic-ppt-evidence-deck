#!/usr/bin/env python3
"""Build or edit a REAL native editable PPTX from a validated deck model.

Rules enforced here:
  - Always open the supplied template / starting deck so masters, layouts,
    theme, colors and footers are inherited (never build from scratch when a
    template exists).
  - Edit mode modifies the starting deck in place: untouched slides stay
    untouched.
  - Only real image files listed in the model are inserted; no placeholders,
    no invented curves, no fabricated numbers.
  - Per-slide before/after diffs and version history are written for audit.

Usage:
  python3 build_deck.py --model /app/work/deck-model.json --brief /app/work/brief.json \
      [--template <pptx>] [--out /app/output/presentation.pptx] [--work /app/work]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

MIN_FONT_PT = 14.0
PLACEHOLDER_HINTS = {
    "title": ("title", "center_title", "标题"),
    "subtitle": ("subtitle", "副标题"),
    "body": ("body", "object", "content", "正文", "内容"),
    "picture": ("picture", "image", "图片", "图表"),
    "table": ("table", "表格"),
    "footer": ("footer", "页脚"),
}


def ph_role(shape: Any) -> str:
    try:
        raw = str(shape.placeholder_format.type).split(" ")[0].lower()
    except Exception:
        return ""
    for role, hints in PLACEHOLDER_HINTS.items():
        if raw == role or any(h == raw for h in hints):
            return role
    name = (getattr(shape, "name", "") or "").lower()
    for role, hints in PLACEHOLDER_HINTS.items():
        if any(h in name for h in hints):
            return role
    return "other"


def slide_snapshot(slide: Any, slide_no: int) -> Dict[str, Any]:
    texts = []
    for sh in slide.shapes:
        if getattr(sh, "has_text_frame", False):
            t = sh.text_frame.text.strip()
            if t:
                texts.append(t[:1000])
    notes = ""
    if slide.has_notes_slide:
        try:
            notes = slide.notes_slide.notes_text_frame.text[:3000]
        except Exception:
            pass
    return {
        "slide_no": slide_no,
        "layout": getattr(getattr(slide, "slide_layout", None), "name", None),
        "shapes": len(slide.shapes),
        "texts": texts,
        "notes": notes,
    }


def find_placeholder(slide: Any, roles: Tuple[str, ...]) -> Optional[Any]:
    for role in roles:
        for sh in slide.placeholders:
            if ph_role(sh) == role:
                return sh
    return None


def set_text_frame(shape: Any, lines: List[str], title: bool = False) -> None:
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    if not lines:
        return
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if title:
            p.level = 0
        else:
            p.level = 0
        run = p.add_run()
        run.text = str(line)
        # Inherit font from placeholder; enforce minimum legibility only.
        try:
            if run.font.size is not None and run.font.size.pt < MIN_FONT_PT:
                from pptx.util import Pt
                run.font.size = Pt(MIN_FONT_PT)
        except Exception:
            pass


def add_textbox(slide: Any, left: float, top: float, width: float, height: float,
                lines: List[str], title: bool = False) -> Any:
    from pptx.util import Inches, Pt
    shape = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = shape.text_frame
    tf.word_wrap = True
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        run = p.add_run()
        run.text = str(line)
        try:
            run.font.size = Pt(28 if title else 16)
        except Exception:
            pass
    return shape


def add_picture_fit(slide: Any, img_path: Path, left: float, top: float, width: float, height: float) -> Dict[str, Any]:
    from PIL import Image
    from pptx.util import Inches
    with Image.open(str(img_path)) as im:
        iw, ih = im.size
    ratio = iw / max(ih, 1)
    box_ratio = width / max(height, 0.01)
    if ratio >= box_ratio:
        w = width
        h = width / ratio
    else:
        h = height
        w = height * ratio
    x = left + (width - w) / 2
    y = top + (height - h) / 2
    pic = slide.shapes.add_picture(str(img_path), Inches(x), Inches(y), width=Inches(w), height=Inches(h))
    try:
        pic.crop_left = pic.crop_right = pic.crop_top = pic.crop_bottom = 0.0
    except Exception:
        pass
    return {"path": str(img_path), "left_in": round(x, 3), "top_in": round(y, 3),
            "width_in": round(w, 3), "height_in": round(h, 3), "cropped": False}


def content_box(slide: Any, sw: float, sh: float) -> Tuple[float, float, float, float]:
    """Find the largest non-title placeholder box, else a safe default box."""
    best = None
    for p in slide.placeholders:
        role = ph_role(p)
        if role in ("title", "footer", "slide_number", "date"):
            continue
        try:
            box = (p.left / 914400.0, p.top / 914400.0, p.width / 914400.0, p.height / 914400.0)
        except Exception:
            continue
        if box[2] > 1 and box[3] > 1 and (best is None or box[2] * box[3] > best[2] * best[3]):
            best = box
    if best:
        return best
    return (0.6, 1.5, sw - 1.2, sh - 2.2)


def title_box(slide: Any, sw: float) -> Tuple[float, float, float, float]:
    p = find_placeholder(slide, ("title", "subtitle"))
    if p is not None:
        try:
            return (p.left / 914400.0, p.top / 914400.0, p.width / 914400.0, p.height / 914400.0)
        except Exception:
            pass
    return (0.6, 0.35, sw - 1.2, 0.9)


def remove_slide(prs: Any, index: int) -> None:
    """Remove a slide from a python-pptx Presentation (0-based index)."""
    xml_slides = prs.slides._sldIdLst
    slides = list(xml_slides)
    if 0 <= index < len(slides):
        rId = slides[index].rId
        prs.part.drop_rel(rId)
        xml_slides.remove(slides[index])


def apply_edits(prs: Any, edits: List[Dict[str, Any]], sw: float, sh: float,
                exceptions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """In-place editing operations on an existing deck."""
    applied = []
    for op in edits:
        action = str(op.get("action", "")).lower()
        no = op.get("slide_no")
        try:
            idx = int(no) - 1
        except Exception:
            idx = None
        if action in ("add_slide", "append_slide"):
            lay_idx = int(op.get("layout_index", 0) or 0)
            try:
                slide = prs.slides.add_slide(prs.slide_layouts[lay_idx])
            except Exception:
                slide = prs.slides.add_slide(prs.slide_layouts[0])
            applied.append({"action": action, "slide_no": len(prs.slides), "reason": op.get("reason", "")})
            continue
        if action == "remove_slide" and idx is not None and 0 <= idx < len(prs.slides):
            remove_slide(prs, idx)
            applied.append({"action": action, "slide_no": no, "reason": op.get("reason", "")})
            continue
        if action == "reorder" and isinstance(op.get("new_order"), list):
            xml_slides = prs.slides._sldIdLst
            cur = list(xml_slides)
            order = [int(x) - 1 for x in op["new_order"]]
            if sorted(order) == list(range(len(cur))):
                for el in cur:
                    xml_slides.remove(el)
                for i in order:
                    xml_slides.append(cur[i])
                applied.append({"action": action, "new_order": op["new_order"]})
            continue
        if idx is None or not (0 <= idx < len(prs.slides)):
            exceptions.append({"code": "edit_target_invalid", "severity": "warning",
                               "detail": f"op={op}", "handling": "skipped"})
            continue
        slide = prs.slides[idx]
        if action in ("set_title", "replace_text"):
            title = op.get("title")
            if title:
                ph = find_placeholder(slide, ("title",))
                if ph is not None:
                    set_text_frame(ph, [str(title)], title=True)
                else:
                    x, y, w, h = title_box(slide, sw)
                    add_textbox(slide, x, y, w, h, [str(title)], title=True)
            if "bullets" in op:
                bullets = [str(x) for x in (op.get("bullets") or [])]
                ph = find_placeholder(slide, ("body", "picture", "table"))
                if ph is not None:
                    set_text_frame(ph, bullets)
                else:
                    x, y, w, h = content_box(slide, sw, sh)
                    add_textbox(slide, x, y, w, h, bullets)
            if op.get("find") and op.get("replace") is not None:
                replaced = 0
                for shape in slide.shapes:
                    if getattr(shape, "has_text_frame", False):
                        for p in shape.text_frame.paragraphs:
                            for run in p.runs:
                                if str(op["find"]) in run.text:
                                    run.text = run.text.replace(str(op["find"]), str(op["replace"]))
                                    replaced += 1
                if replaced == 0:
                    exceptions.append({"code": "find_replace_no_match", "severity": "warning",
                                       "detail": f"slide {no}: {op['find']}", "handling": "no change"})
        elif action == "set_notes":
            if slide.has_notes_slide:
                slide.notes_slide.notes_text_frame.text = str(op.get("notes", ""))
        elif action == "insert_figure":
            img = op.get("path") or op.get("image")
            if img and Path(str(img)).is_file():
                x, y, w, h = content_box(slide, sw, sh)
                add_picture_fit(slide, Path(str(img)), x, y, w, h)
            else:
                exceptions.append({"code": "figure_missing", "severity": "warning",
                                   "detail": f"slide {no}: {img}", "handling": "not fabricated"})
        else:
            exceptions.append({"code": "unknown_edit_action", "severity": "warning",
                               "detail": f"slide {no}: {action}", "handling": "skipped"})
        applied.append({"action": action, "slide_no": no, "reason": op.get("reason", "")})
    return applied


def fill_slide(slide: Any, spec: Dict[str, Any], sw: float, sh: float,
               exceptions: List[Dict[str, Any]]) -> Dict[str, Any]:
    from pptx.util import Inches
    title = str(spec.get("title") or "").strip()
    if title:
        ph = find_placeholder(slide, ("title",))
        if ph is not None:
            set_text_frame(ph, [title], title=True)
        else:
            x, y, w, h = title_box(slide, sw)
            add_textbox(slide, x, y, w, h, [title], title=True)

    bullets = [str(x) for x in (spec.get("bullets") or []) if str(x).strip()]
    bullets = bullets[:6]
    table = spec.get("table")
    assets = [a for a in (spec.get("assets") or []) if isinstance(a, dict)]
    role = str(spec.get("role", "")).lower()
    used_figure = False

    if assets:
        x, y, w, h = content_box(slide, sw, sh)
        valid = [a for a in assets if Path(str(a.get("path") or "")).is_file()]
        for a in assets:
            p = Path(str(a.get("path") or ""))
            if not p.is_file():
                exceptions.append({
                    "code": "figure_unavailable", "severity": "warning",
                    "detail": f"slide {spec.get('slide_no')}: {a.get('path')} ({a.get('locator', '')})",
                    "handling": "recorded evidence locator; no fabricated figure inserted",
                })
        if valid:
            cap_h = 0.45 * len(valid)
            bullets_h = 0.35 * min(len(bullets), 2) if bullets else 0.0
            img_h = max(1.0, h - cap_h - bullets_h)
            add_picture_fit(slide, Path(str(valid[0].get("path"))), x, y, w, img_h)
            used_figure = True
            caps = [str(a.get("caption") or "").strip() for a in valid if str(a.get("caption") or "").strip()]
            if caps:
                add_textbox(slide, x, y + img_h, w, cap_h, caps)
            if bullets:
                add_textbox(slide, x, y + img_h + cap_h, w, bullets_h, bullets[:2])
        elif bullets:
            ph = find_placeholder(slide, ("body", "picture", "table"))
            if ph is not None:
                set_text_frame(ph, bullets)
            else:
                add_textbox(slide, x, y, w, h, bullets)
    elif isinstance(table, dict) and table.get("rows"):
        headers = [str(h) for h in (table.get("headers") or [])]
        rows = [[str(c) for c in row] for row in (table.get("rows") or [])]
        nrows, ncols = len(rows) + (1 if headers else 0), max(len(headers), max((len(r) for r in rows), default=1))
        if nrows > 0 and ncols > 0:
            x, y, w, h = content_box(slide, sw, sh)
            tbl_shape = slide.shapes.add_table(nrows, ncols, Inches(x), Inches(y), Inches(w), Inches(h))
            tbl = tbl_shape.table
            ridx = 0
            if headers:
                for c, val in enumerate(headers[:ncols]):
                    tbl.cell(0, c).text = val
                ridx = 1
            for r, row in enumerate(rows):
                for c, val in enumerate(row[:ncols]):
                    tbl.cell(r + ridx, c).text = val
    elif bullets:
        ph = find_placeholder(slide, ("body", "picture", "table"))
        if ph is not None:
            set_text_frame(ph, bullets)
        else:
            x, y, w, h = content_box(slide, sw, sh)
            add_textbox(slide, x, y, w, h, bullets)

    notes = str(spec.get("notes") or "").strip()
    if notes:
        try:
            slide.notes_slide.notes_text_frame.text = notes
        except Exception as exc:  # noqa: BLE001
            exceptions.append({"code": "notes_write_failed", "severity": "warning",
                               "detail": f"slide {spec.get('slide_no')}: {exc}", "handling": "recorded in content_map only"})
    elif not used_figure and not bullets:
        exceptions.append({"code": "empty_slide", "severity": "warning",
                           "detail": f"slide {spec.get('slide_no')}: no title/bullets/table/figure", "handling": "check deck model"})

    return {
        "slide_no": spec.get("slide_no"),
        "role": spec.get("role"),
        "title": title,
        "claim": spec.get("claim", ""),
        "bullets": bullets,
        "assets": [a.get("path") for a in assets],
        "notes": notes,
        "used_figure": used_figure,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=str(C.WORK_DIR / "deck-model.json"))
    ap.add_argument("--brief", default=str(C.WORK_DIR / "brief.json"))
    ap.add_argument("--template", default=None)
    ap.add_argument("--out", default=str(C.OUTPUT_DIR / "presentation.pptx"))
    ap.add_argument("--work", default=str(C.WORK_DIR))
    args = ap.parse_args()

    from pptx import Presentation
    from pptx.util import Inches

    work = C.ensure_dir(Path(args.work))
    out = Path(args.out)
    C.ensure_dir(out.parent)
    model = C.load_json(Path(args.model), {}) or {}
    brief = C.load_json(Path(args.brief), {}) or {}
    exceptions: List[Dict[str, Any]] = []

    mode = str(model.get("mode") or (brief.get("workorder") or {}).get("mode") or "create").lower()
    is_edit = any(k in mode for k in ("edit", "adapt", "revise", "modify"))
    base = Path(args.template) if args.template else None
    if base is None:
        paths = brief.get("paths") or {}
        base = Path(paths.get("starting_deck") or paths.get("template") or "") if (paths.get("starting_deck") or paths.get("template")) else None
    if is_edit and base and not Path(str(base)).is_file():
        exceptions.append({"code": "starting_deck_missing", "severity": "error",
                           "detail": str(base), "handling": "fallback to template if available"})

    if base is not None and Path(str(base)).is_file():
        shutil.copy2(str(base), str(out))
        prs = Presentation(str(out))
        base_source = str(base)
    else:
        prs = Presentation()
        base_source = "blank_fallback_no_template"
        exceptions.append({"code": "template_missing", "severity": "error",
                           "detail": "no real PPTX template or starting deck supplied",
                           "handling": "blank deck generated; template compliance cannot be claimed"})

    sw, sh = prs.slide_width / 914400.0, prs.slide_height / 914400.0
    before = [slide_snapshot(s, i) for i, s in enumerate(prs.slides, 1)]
    before_sha = C.sha256_file(out) if base is None else C.sha256_file(Path(str(base)))

    slides_spec = model.get("slides") or []
    edits = model.get("edits") or []
    applied: List[Dict[str, Any]] = []

    if is_edit and edits:
        applied = apply_edits(prs, edits, sw, sh, exceptions)
    elif is_edit and slides_spec:
        # edit mode with full slide specs: preserve slide count/layouts where possible
        policy = str(model.get("base_slide_policy") or "reuse").lower()
        if policy == "reuse":
            while len(prs.slides) < len(slides_spec):
                prs.slides.add_slide(prs.slide_layouts[min(1, len(prs.slide_layouts) - 1)])
            while len(prs.slides) > len(slides_spec):
                remove_slide(prs, len(prs.slides) - 1)
            for i, spec in enumerate(slides_spec):
                fill_slide(prs.slides[i], spec, sw, sh, exceptions)
                applied.append({"action": "edit_slide_in_place", "slide_no": i + 1, "reason": "edit mode"})
        else:
            for spec in slides_spec:
                lay_idx = int(spec.get("layout_index", 0) or 0)
                slide = prs.slides.add_slide(prs.slide_layouts[min(lay_idx, len(prs.slide_layouts) - 1)])
                fill_slide(slide, spec, sw, sh, exceptions)
                applied.append({"action": "add_slide", "slide_no": len(prs.slides)})
    else:
        policy = str(model.get("base_slide_policy") or "drop_samples").lower()
        if policy == "drop_samples":
            to_drop = []
            for i, s in enumerate(prs.slides):
                snap = slide_snapshot(s, i + 1)
                txt = " ".join(snap["texts"])
                empty = not txt.strip()
                sample = bool(__import__("re").search(r"click to edit|点击此处|lorem ipsum|sample|示例|placeholder|单击此处|title text", txt, __import__("re").I))
                if empty or sample:
                    to_drop.append(i)
            for i in reversed(to_drop):
                remove_slide(prs, i)
                applied.append({"action": "remove_template_sample_slide", "slide_no": i + 1,
                                "reason": "empty or placeholder sample slide"})
        elif policy == "reuse" and slides_spec:
            while len(prs.slides) < len(slides_spec):
                prs.slides.add_slide(prs.slide_layouts[min(1, len(prs.slide_layouts) - 1)])
            while len(prs.slides) > len(slides_spec):
                remove_slide(prs, len(prs.slides) - 1)
            for i, spec in enumerate(slides_spec):
                fill_slide(prs.slides[i], spec, sw, sh, exceptions)
                applied.append({"action": "fill_template_slide", "slide_no": i + 1})
        if policy != "reuse" or not slides_spec:
            for spec in slides_spec:
                lay_idx = int(spec.get("layout_index", 0) or 0)
                lay_idx = min(max(lay_idx, 0), len(prs.slide_layouts) - 1)
                slide = prs.slides.add_slide(prs.slide_layouts[lay_idx])
                fill_slide(slide, spec, sw, sh, exceptions)
                applied.append({"action": "add_slide", "slide_no": len(prs.slides),
                                "layout_index": lay_idx, "role": spec.get("role")})

    prs.save(str(out))
    after = [slide_snapshot(s, i) for i, s in enumerate(Presentation(str(out)).slides, 1)]
    after_sha = C.sha256_file(out)

    # Per-slide diff and page-level gold standard
    diffs = []
    max_no = max([len(before), len(after)])
    for n in range(1, max_no + 1):
        b = before[n - 1] if n <= len(before) else None
        a = after[n - 1] if n <= len(after) else None
        spec = slides_spec[n - 1] if n <= len(slides_spec) else {}
        changed = b != a
        diffs.append({
            "slide_no": n,
            "changed": changed,
            "before": b,
            "after": a,
            "claim": spec.get("claim", ""),
            "evidence": spec.get("claim_evidence", []),
            "role": spec.get("role"),
            "time_sec": spec.get("time_sec"),
            "uncertainty": spec.get("uncertainty", []),
        })
    C.dump_json(work / "change_records.json", {
        "base_source": base_source,
        "base_sha256": before_sha,
        "final_sha256": after_sha,
        "mode": mode,
        "base_slide_policy": model.get("base_slide_policy"),
        "operations": applied,
        "exceptions": exceptions,
        "generated_at": C.now_iso(),
    })
    C.dump_json(work / "slide_diff.json", diffs)
    md = ["# 逐页修改记录 / Slide diff", "", f"- 基准文件: `{base_source}`", f"- 基准 SHA256: `{before_sha}`",
          f"- 交付 SHA256: `{after_sha}`", f"- 模式: `{mode}`", ""]
    for d in diffs:
        md.append(f"## Slide {d['slide_no']} ({d.get('role') or '-'}) — {'CHANGED' if d['changed'] else 'UNCHANGED'}")
        if d["before"]:
            md.append("BEFORE: " + " | ".join(d["before"]["texts"])[:600])
        else:
            md.append("BEFORE: (none)")
        if d["after"]:
            md.append("AFTER:  " + " | ".join(d["after"]["texts"])[:600])
            if d["after"].get("notes"):
                md.append("NOTES:  " + d["after"]["notes"][:600])
        else:
            md.append("AFTER:  (removed)")
        if d.get("claim"):
            md.append("CLAIM:  " + str(d["claim"])[:600])
        if d.get("evidence"):
            md.append("EVIDENCE: " + "; ".join(
                f"{e.get('source','')} {e.get('locator','')} :: {str(e.get('quote',''))[:120]}" for e in d["evidence"]))
        md.append("")
    (work / "slide_diff.md").write_text("\n".join(md), encoding="utf-8")

    C.dump_json(work / "version_history.json", {
        "versions": [
            {"version": "v0-base", "path": base_source, "sha256": before_sha,
             "slides": len(before), "note": "original template / starting deck (untouched)"},
            {"version": "v1-deliverable", "path": str(out), "sha256": after_sha,
             "slides": len(after), "note": "generated by build_deck.py; rollback = copy v0-base"},
        ],
        "operations": applied,
        "generated_at": C.now_iso(),
    })
    C.dump_json(work / "content_map.json", {
        "case_id": model.get("case_id") or brief.get("case_id"),
        "slide_count": len(after),
        "pages": [d for d in diffs if d["after"] is not None],
        "exceptions": exceptions,
    })
    print(json.dumps({
        "status": "ok",
        "presentation": str(out),
        "slides": len(after),
        "base_source": base_source,
        "base_sha256": before_sha,
        "final_sha256": after_sha,
        "operations": len(applied),
        "exceptions": exceptions[:10],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
