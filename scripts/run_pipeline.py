#!/usr/bin/env python3
"""One-command deterministic pipeline: check -> build -> verify -> render -> result.

Always attempts to write /app/output/result.json even when a stage fails,
downgrading status honestly to 'partial' or 'failed'.

Usage:
  python3 run_pipeline.py --model /app/work/deck-model.json --brief /app/work/brief.json \
      [--template path.pptx] --out /app/output --work /app/work
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import build_deck
import check_model
import finalize_result
import render_export
import verify_deck


def stage(name: str, fn, log: list) -> bool:
    try:
        ok = fn()
        log.append({"stage": name, "ok": bool(ok), "at": C.now_iso()})
        return bool(ok)
    except Exception as exc:  # noqa: BLE001
        log.append({"stage": name, "ok": False, "error": f"{type(exc).__name__}: {exc}",
                    "traceback": traceback.format_exc()[-2000:], "at": C.now_iso()})
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=str(C.WORK_DIR / "deck-model.json"))
    ap.add_argument("--brief", default=str(C.WORK_DIR / "brief.json"))
    ap.add_argument("--template", default=None)
    ap.add_argument("--out", default=str(C.OUTPUT_DIR))
    ap.add_argument("--work", default=str(C.WORK_DIR))
    args = ap.parse_args()
    out = C.ensure_dir(Path(args.out))
    work = C.ensure_dir(Path(args.work))
    C.OUTPUT_DIR = out
    log: list = []

    def do_check():
        sys.argv = ["check_model.py", args.model, "--brief", args.brief, "--out", str(work / "model-check.json")]
        return check_model.main() == 0

    def do_build():
        sys.argv = ["build_deck.py", "--model", args.model, "--brief", args.brief,
                    "--template", args.template or "", "--out", str(out / "presentation.pptx"), "--work", str(work)]
        return build_deck.main() == 0

    def do_verify():
        sys.argv = ["verify_deck.py", "--model", args.model, "--brief", args.brief,
                    "--deck", str(out / "presentation.pptx"), "--out", str(work / "verification.json"), "--work", str(work)]
        return verify_deck.main() == 0

    def do_render():
        sys.argv = ["render_export.py", "--deck", str(out / "presentation.pptx"),
                    "--work", str(work), "--out", str(out / "rendered")]
        return render_export.main() == 0

    def do_result():
        sys.argv = ["finalize_result.py", "--brief", args.brief, "--work", str(work), "--out", str(out / "result.json")]
        return finalize_result.main() == 0

    # Even if check fails, build a partial deliverable and final result.json.
    if not stage("check_model", do_check, log):
        log.append({"stage": "note", "detail": "proceeding to build despite model check errors; status will be partial"})
    stage("build_deck", do_build, log)
    if (out / "presentation.pptx").is_file():
        stage("verify_deck", do_verify, log)
        stage("render_export", do_render, log)
    else:
        log.append({"stage": "verify_deck", "ok": False, "error": "presentation.pptx missing"})
        log.append({"stage": "render_export", "ok": False, "error": "presentation.pptx missing"})
    stage("finalize_result", do_result, log)

    C.dump_json(work / "run_log.json", {
        "stages": log,
        "all_ok": all(s.get("ok") for s in log if s["stage"] != "note"),
        "generated_at": C.now_iso(),
    })
    with open(work / "run_log.jsonl", "w", encoding="utf-8") as fh:
        for s in log:
            fh.write(json.dumps(s, ensure_ascii=False) + "\n")
    res = C.load_json(out / "result.json", {}) or {}
    print(json.dumps({
        "pipeline_all_ok": all(s.get("ok") for s in log if s["stage"] != "note"),
        "status": res.get("status"),
        "stages": [{"stage": s["stage"], "ok": s.get("ok")} for s in log],
        "result": str(out / "result.json"),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
