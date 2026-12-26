#!/usr/bin/env python3
"""Text-only self-check for the Skill package (no binary outputs)."""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_FILES, MAX_BYTES, MAX_TOTAL = 50, 500 * 1024, 2 * 1024 * 1024
SECRET_RE = re.compile(r"(ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|PLAYGROUND_TOKEN\s*=\s*[A-Za-z0-9_-]{10,}|bearer\s+[A-Za-z0-9._-]{20,})", re.I)


def main() -> int:
    errors, warns = [], []
    files = [p for p in ROOT.rglob("*") if p.is_file()]
    symlinks = [p for p in ROOT.rglob("*") if p.is_symlink()]
    total = sum(p.stat().st_size for p in files)
    if symlinks:
        errors.append(f"symlinks forbidden: {symlinks}")
    if len(files) > MAX_FILES:
        errors.append(f"too many files: {len(files)} > {MAX_FILES}")
    if total > MAX_TOTAL:
        errors.append(f"total bytes too large: {total} > {MAX_TOTAL}")
    binary_exts = {".pptx", ".pdf", ".docx", ".xlsx", ".zip", ".png", ".jpg", ".jpeg", ".gif", ".bin", ".exe"}
    for p in files:
        rel = p.relative_to(ROOT).as_posix()
        sz = p.stat().st_size
        if sz > MAX_BYTES:
            errors.append(f"file too large: {rel} ({sz})")
        if p.suffix.lower() in binary_exts:
            errors.append(f"binary file not allowed: {rel}")
        try:
            text = p.read_text(encoding="utf-8")
        except Exception as exc:
            errors.append(f"not utf-8 text: {rel}: {exc}")
            continue
        if SECRET_RE.search(text):
            errors.append(f"credential-like string in {rel}")
        if p.suffix.lower() == ".py":
            try:
                ast.parse(text, filename=rel)
            except SyntaxError as exc:
                errors.append(f"syntax error in {rel}: {exc}")
        if p.suffix.lower() in (".json",):
            try:
                json.loads(text)
            except Exception as exc:
                errors.append(f"invalid json in {rel}: {exc}")

    skill = ROOT / "SKILL.md"
    if not skill.is_file():
        errors.append("SKILL.md missing")
    else:
        txt = skill.read_text(encoding="utf-8")
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n", txt, re.S)
        if not m:
            errors.append("SKILL.md missing YAML frontmatter")
        else:
            fm = m.group(1)
            if not re.search(r"^name\s*:\s*\S+", fm, re.M):
                errors.append("frontmatter missing name")
            if not re.search(r"^description\s*:\s*\S+", fm, re.M):
                errors.append("frontmatter missing description")
        for ref in re.findall(r'"\$SKILL/([^"]+)"', txt):
            if not (ROOT / ref).is_file():
                errors.append(f"SKILL.md references missing file: {ref}")

    for required in ("SUBMISSION.md", "GITHUB_URL.txt"):
        if not (ROOT / required).is_file():
            warns.append(f"submission root missing {required} (add before final submission)")
    print(json.dumps({
        "ok": not errors,
        "files": len(files),
        "total_bytes": total,
        "errors": errors,
        "warnings": warns,
    }, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
