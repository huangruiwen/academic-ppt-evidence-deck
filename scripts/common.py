#!/usr/bin/env python3
"""Shared helpers for the paper-to-academic-deck Skill.

All paths are overridable via P2D_* environment variables so the same scripts
run inside the evaluation container (/input, /app/work, /app/output) and in a
local self-test fixture.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

INPUT_DIR = Path(os.environ.get("P2D_INPUT_DIR", "/input"))
WORK_DIR = Path(os.environ.get("P2D_WORK_DIR", "/app/work"))
OUTPUT_DIR = Path(os.environ.get("P2D_OUTPUT_DIR", "/app/output"))
SKILL_DIR = Path(os.environ.get("SKILL_DIR", os.environ.get("SKILL", "/skills/weekly-skill")))

TEXT_EXTS = {".txt", ".md", ".markdown", ".json", ".yaml", ".yml", ".csv", ".tsv", ".tex", ".rst", ".xml", ".html"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".emf", ".wmf"}
SLIDE_EXTS = {".pptx", ".ppt", ".potx"}
DOC_EXTS = {".docx", ".doc", ".pdf"}
MAX_TEXT_BYTES = 2_000_000


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_json(path: Path, default: Any = None) -> Any:
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return default


def dump_json(path: Path, obj: Any) -> None:
    ensure_dir(path.parent)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, default=str)
        fh.write("\n")


def sha256_file(path: Path) -> Optional[str]:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def rel(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve())).replace("\\", "/")
    except Exception:
        return str(path).replace("\\", "/")


def file_kind(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in SLIDE_EXTS:
        return "slides"
    if ext in IMAGE_EXTS:
        return "image"
    if ext == ".pdf":
        return "pdf"
    if ext in DOC_EXTS:
        return "document"
    if ext in TEXT_EXTS:
        return "text"
    return "other"


def walk_files(root: Path, max_files: int = 800) -> List[Path]:
    if not root.exists():
        return []
    found: List[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in {".git", "__pycache__", ".venv", "node_modules"}]
        for name in sorted(filenames):
            p = Path(dirpath) / name
            try:
                if p.is_file():
                    found.append(p)
                    if len(found) >= max_files:
                        return found
            except OSError:
                continue
    return found


def inventory_files(root: Path, max_files: int = 800) -> List[Dict[str, Any]]:
    out = []
    for p in walk_files(root, max_files=max_files):
        try:
            size = p.stat().st_size
        except OSError:
            size = None
        out.append({
            "path": str(p),
            "relative": rel(p, root),
            "name": p.name,
            "ext": p.suffix.lower(),
            "kind": file_kind(p),
            "bytes": size,
            "sha256": sha256_file(p) if (size is not None and size <= 30_000_000) else None,
        })
    return out


def flatten_keys(obj: Any, prefix: str = "") -> List[str]:
    keys: List[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            full = f"{prefix}.{k}" if prefix else str(k)
            keys.append(full)
            keys.extend(flatten_keys(v, full))
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:5]):
            keys.extend(flatten_keys(v, f"{prefix}[{i}]"))
    return keys


def find_by_keys(obj: Any, wanted: Iterable[str], prefix: str = "") -> List[Tuple[str, Any]]:
    """Recursively collect values whose key matches any wanted name (case-insensitive)."""
    wanted_l = {w.lower().replace("_", "") for w in wanted}
    hits: List[Tuple[str, Any]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            norm = str(k).lower().replace("_", "")
            path = f"{prefix}.{k}" if prefix else str(k)
            if norm in wanted_l and v is not None:
                hits.append((path, v))
            hits.extend(find_by_keys(v, wanted, path))
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:80]):
            hits.extend(find_by_keys(v, wanted, f"{prefix}[{i}]"))
    return hits


def norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def run_cmd(cmd: List[str], timeout: int = 180) -> Dict[str, Any]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
        return {
            "cmd": cmd,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[:40000],
            "stderr": (proc.stderr or "")[:10000],
        }
    except Exception as exc:  # noqa: BLE001
        return {"cmd": cmd, "returncode": -1, "error": f"{type(exc).__name__}: {exc}"}


def which(*names: str) -> Optional[str]:
    for name in names:
        p = shutil.which(name)
        if p:
            return p
    return None


def extract_pdf_text(path: Path, max_chars: int = 1_500_000) -> Tuple[str, Dict[str, Any]]:
    """Return text with [[PAGE n]] markers plus diagnostics. Never fabricate."""
    meta: Dict[str, Any] = {"extractor": None, "pages": None, "encrypted": False, "warning": None}
    text = ""
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(str(path))
        meta["encrypted"] = bool(doc.is_encrypted)
        if doc.is_encrypted:
            try:
                doc.authenticate("")
            except Exception:
                pass
        meta["pages"] = len(doc)
        parts = []
        for i, page in enumerate(doc, 1):
            if len("".join(parts)) >= max_chars:
                break
            parts.append(f"[[PAGE {i}]]\n" + (page.get_text("text") or ""))
        text = "\n".join(parts)
        meta["extractor"] = "pymupdf"
        doc.close()
    except Exception as exc:  # noqa: BLE001
        meta["warning"] = f"pymupdf unavailable: {type(exc).__name__}"

    if not text.strip():
        for mod in ("pypdf", "PyPDF2", "pdfplumber"):
            try:
                m = __import__(mod)
                reader = m.PdfReader(str(path)) if mod in ("pypdf", "PyPDF2") else m.open(str(path))
                pages = getattr(reader, "pages", [])
                meta["pages"] = len(pages)
                parts = []
                for i, pg in enumerate(pages, 1):
                    if len("".join(parts)) >= max_chars:
                        break
                    parts.append(f"[[PAGE {i}]]\n" + (pg.extract_text() or ""))
                text = "\n".join(parts)
                meta["extractor"] = mod
                break
            except Exception as exc:  # noqa: BLE001
                meta["warning"] = f"{mod} unavailable: {type(exc).__name__}"

    if not text.strip() and which("pdftotext"):
        r = run_cmd(["pdftotext", "-layout", str(path), "-"])
        if r.get("returncode") == 0 and r.get("stdout", "").strip():
            text = r["stdout"][:max_chars]
            meta["extractor"] = "pdftotext"
            meta["warning"] = None

    if not text.strip():
        meta["warning"] = "empty_text_layer_or_encrypted"
    return text, meta


def extract_text_file(path: Path, max_chars: int = 1_500_000) -> Tuple[str, Dict[str, Any]]:
    meta: Dict[str, Any] = {"extractor": "plain", "warning": None}
    try:
        raw = path.read_bytes()
        if len(raw) > MAX_TEXT_BYTES:
            raw = raw[:MAX_TEXT_BYTES]
            meta["warning"] = "truncated"
        text = raw.decode("utf-8-sig", errors="replace")
        return text[:max_chars], meta
    except Exception as exc:  # noqa: BLE001
        return "", {"extractor": None, "warning": f"{type(exc).__name__}: {exc}"}


def extract_any_text(path: Path) -> Tuple[str, Dict[str, Any]]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return extract_pdf_text(path)
    if ext in TEXT_EXTS:
        return extract_text_file(path)
    if ext == ".pptx":
        try:
            from pptx import Presentation
            prs = Presentation(str(path))
            parts = []
            for i, slide in enumerate(prs.slides, 1):
                lines = []
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        t = shape.text_frame.text.strip()
                        if t:
                            lines.append(t)
                if slide.has_notes_slide:
                    nt = slide.notes_slide.notes_text_frame.text.strip()
                    if nt:
                        lines.append("[NOTES] " + nt)
                parts.append(f"[[SLIDE {i}]]\n" + "\n".join(lines))
            return "\n".join(parts), {"extractor": "python-pptx", "warning": None}
        except Exception as exc:  # noqa: BLE001
            return "", {"extractor": None, "warning": f"pptx_read_failed: {exc}"}
    return "", {"extractor": None, "warning": f"unsupported_text_format:{ext}"}


def lines_with_locator(text: str) -> List[Dict[str, Any]]:
    """Split extracted text into units tagged with the most recent [[PAGE n]] / [[SLIDE n]] marker."""
    out: List[Dict[str, Any]] = []
    locator = "p.?"
    buf: List[str] = []
    for line in (text or "").splitlines():
        m = re.match(r"^\[\[(PAGE|SLIDE)\s+(\d+)\]\]\s*$", line.strip())
        if m:
            if buf:
                joined = "\n".join(buf).strip()
                if joined:
                    out.append({"locator": locator, "text": joined})
                buf = []
            locator = f"{m.group(1).lower()}.{m.group(2)}"
            continue
        buf.append(line)
    if buf:
        joined = "\n".join(buf).strip()
        if joined:
            out.append({"locator": locator, "text": joined})
    return out


FIG_RE = re.compile(
    r"\b(?:Fig(?:ure)?s?\.?|图)\s*(\d+)\s*(?:[A-Za-z])?\b",
    re.IGNORECASE,
)
TAB_RE = re.compile(
    r"\b(?:Table|Tab\.?|表)\s*(\d+)\s*(?:[A-Za-z])?\b",
    re.IGNORECASE,
)
NUM_RE = re.compile(
    r"(?<![\w.])[-+]?\d+(?:[.,]\d+)?\s*(?:%|‰|±\s*[-+]?\d+(?:[.,]\d+)?|"
    r"(?:×|x)\s*10\^?[-+]?\d+|[a-zA-Zμ%°/·-]{0,12})?(?![\w.])"
)


def quote_in_text(quote: str, corpus: str) -> bool:
    q = norm_text(quote)
    c = norm_text(corpus)
    if not q:
        return False
    if q in c:
        return True
    # allow whitespace differences around punctuation only
    q2 = re.sub(r"\s+", "", q)
    c2 = re.sub(r"\s+", "", c)
    return len(q2) >= 8 and q2 in c2


def safe_name(name: str, max_len: int = 80) -> str:
    s = re.sub(r"[^\w.\-]+", "_", str(name or "item")).strip("._")
    return (s or "item")[:max_len]
