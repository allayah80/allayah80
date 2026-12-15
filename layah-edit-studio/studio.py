#!/usr/bin/env python3
"""The Layah Edit Studio - turn raw talking videos into edited social media videos.

Quick start
    python studio.py setup                     check/install what's needed (once)
    python studio.py edit                      edit every new video in input/
    python studio.py edit input/my-video.mp4   edit one video
    python studio.py render my-video           re-render after a revision
    python studio.py presets                   list editing styles

Run `python studio.py <command> -h` for options.
"""
import argparse
import importlib
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))

from studio.common import (INPUT, OUTPUT, PROJECTS, REMOTION, ROOT, VIDEO_EXTS, ensure_dirs, read_json,  # noqa: E402
                           slugify)


def cmd_setup(a):
    print("The Layah Edit Studio - dependency check\n")
    ok = True

    def row(name, good, detail=""):
        nonlocal ok
        ok &= bool(good) or name.endswith("(optional)")
        print(f"  {'OK ' if good else '-- '} {name:34s} {detail}")

    row("Python 3.9+", sys.version_info >= (3, 9), sys.version.split()[0])
    ff = shutil.which("ffmpeg")
    libass = False
    if ff:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        libass = " ass " in out
    row("ffmpeg", ff, ff or "install: brew install ffmpeg  (Mac)  /  winget install ffmpeg  (Windows)")
    row("ffmpeg with libass (captions)", libass, "" if libass else "reinstall a full ffmpeg build")
    missing_py = []
    for mod, pkg in [("numpy", "numpy"), ("PIL", "Pillow"), ("faster_whisper", "faster-whisper"),
                     ("cv2", "opencv-python-headless"), ("spellchecker", "pyspellchecker")]:
        try:
            importlib.import_module(mod)
            row(f"python: {pkg}", True)
        except ImportError:
            row(f"python: {pkg}", False, "missing")
            missing_py.append(pkg)
    node = shutil.which("node")
    row("Node.js 18+ (for Remotion graphics)", node, node or "install from nodejs.org (optional, recommended)")
    rem = (REMOTION / "node_modules" / "@remotion" / "renderer").exists()
    row("Remotion packages", rem, "" if rem else "npm install in remotion/")
    if missing_py:
        print(f"\nMissing Python packages: {' '.join(missing_py)}")
        if a.yes or input("Install them now with pip? [y/N] ").strip().lower() == "y":
            subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")], check=False)
    if node and not rem:
        if a.yes or input("Install Remotion (graphics engine) with npm now? [y/N] ").strip().lower() == "y":
            subprocess.run(["npm", "install", "--no-audit", "--no-fund"], cwd=REMOTION, check=False)
    try:
        importlib.import_module("faster_whisper")
        if a.yes or input("Download/verify the local Whisper model now (~500 MB, once)? [y/N] ").strip().lower() == "y":
            from studio.transcribe import DEFAULT_MODEL
            from faster_whisper import WhisperModel
            WhisperModel(DEFAULT_MODEL, device="cpu", compute_type="int8")
            print(f"  Whisper model '{DEFAULT_MODEL}' is ready.")
    except ImportError:
        pass
    ensure_dirs()
    print("\nReady." if ok else "\nSome items are missing (see above). Re-run `python studio.py setup` after installing.")


def _videos(target):
    if target:
        p = Path(target)
        if p.is_dir():
            return sorted(f for f in p.iterdir() if f.suffix.lower() in VIDEO_EXTS)
        if not p.exists() and (INPUT / target).exists():
            p = INPUT / target
        return [p]
    vids = sorted(f for f in INPUT.iterdir() if f.suffix.lower() in VIDEO_EXTS and not f.name.startswith("."))
    new = [v for v in vids if not (PROJECTS / slugify(v.stem) / "edit_plan.json").exists()]
    if not new and vids:
        print("Every video in input/ already has a project. To redo one: python studio.py edit input/<file> --fresh")
    return new


def cmd_edit(a):
    from studio.project import analyze, render_project
    ensure_dirs()
    vids = _videos(a.video)
    if not vids:
        print("No new videos found. Put your raw video in the input/ folder and run this again.")
        return
    for v in vids:
        slug = slugify(v.stem)
        if (PROJECTS / slug / "edit_plan.json").exists() and not a.fresh and not a.video:
            continue
        analyze(v, a.preset, a.intensity, a.platform, retranscribe=a.retranscribe, hook_first=a.hook_first or None)
        if a.plan_only:
            print(f"\nPlan ready: projects/{slug}/edit_plan.json  ->  render with: python studio.py render {slug}")
            continue
        res = render_project(slug, "preview" if a.preview_only else "full", a.engine)
        _report(slug, res)


def cmd_plan(a):
    a.plan_only = True
    a.preview_only = False
    cmd_edit(a)


def cmd_render(a):
    from studio.project import analyze, resolve_project, render_project
    slug = resolve_project(a.project)
    plan = read_json(PROJECTS / slug / "edit_plan.json")
    if a.preset or a.intensity or a.platform or a.hook_first or a.recut:
        analyze(ROOT / plan["source"], a.preset or plan["preset"], a.intensity or plan["intensity"],
                a.platform or plan["platform"], keep_cuts=not a.recut, hook_first=a.hook_first or None)
    res = render_project(slug, "preview" if a.preview else "full", a.engine)
    _report(slug, res)


def _report(slug, res):
    qc = res["qc"]
    print("\n" + "-" * 64)
    if "final" in res:
        print(f"  Final video : output/{slug}/{slug}_final.mp4")
        print(f"  Clean video : output/{slug}/{slug}_clean.mp4  (no captions)")
        print(f"  Subtitles   : output/{slug}/{slug}.srt")
        print(f"  Cover       : output/{slug}/{slug}_cover.jpg")
        print(f"  Hooks, caption, hashtags : output/{slug}/{slug}_social.md")
        print(f"  Edit summary: output/{slug}/{slug}_edit_summary.md")
        print(f"  QC report   : output/{slug}/qc_report.md")
    print(f"  Preview     : previews/{slug}_preview.mp4")
    print(f"  QC status   : {qc['status']}" + ("  <- do not post until fixed" if qc["status"] == "FAIL" else ""))
    if qc["manual_review"]:
        print("  Please check by eye:")
        for m in qc["manual_review"][:8]:
            print(f"    - {m}")
    print(f"  Revise: edit projects/{slug}/edit_plan.json (or ask Claude), then: python studio.py render {slug}")
    print("-" * 64)


def cmd_presets(a):
    from studio.presets import list_presets
    print("Editing presets (use --preset <id>, default: auto-recommended)\n")
    for p in list_presets():
        print(f"  {p['id']:26s} {p['name']}: {p['description']}")
    it = read_json(ROOT / "presets" / "intensity.json")
    print("\nIntensity (use --intensity <level>, default: balanced)\n")
    for k in ("minimal", "balanced", "high"):
        print(f"  {k:26s} {it[k]['description']}")
    plats = read_json(ROOT / "presets" / "platforms.json")
    print("\nPlatforms (use --platform <id>, default: vertical)\n")
    for k, v in plats.items():
        if not k.startswith("_"):
            print(f"  {k:26s} {v['label']} - {v['width']}x{v['height']}")


def cmd_status(a):
    projects = sorted(p for p in PROJECTS.glob("*/edit_plan.json"))
    if not projects:
        print("No projects yet. Put a video in input/ and run: python studio.py edit")
        return
    for pp in projects:
        plan = read_json(pp)
        qc = read_json(pp.parent / "qc" / "qc.json", {})
        final = OUTPUT / plan["slug"] / f"{plan['slug']}_final.mp4"
        print(f"  {plan['slug']:30s} {plan['preset']:24s} {plan['intensity']:9s} "
              f"{plan['timeline_duration']:6.1f}s  final:{'yes' if final.exists() else 'no '}  "
              f"QC:{qc.get('status', '-')}")


def cmd_qc(a):
    from studio.project import build_captions, resolve_project
    from studio.qc import run_qc
    slug = resolve_project(a.project)
    proj = PROJECTS / slug
    plan = read_json(proj / "edit_plan.json")
    _, phrases, _ = build_captions(plan, proj)
    out = OUTPUT / slug
    rep = run_qc(plan, proj, out / f"{slug}_final.mp4", out / f"{slug}_clean.mp4",
                 ROOT / "previews" / f"{slug}_preview.mp4", phrases)
    print(f"QC {rep['status']} - see output/{slug}/qc_report.md")


def main():
    ap = argparse.ArgumentParser(description="The Layah Edit Studio", formatter_class=argparse.RawTextHelpFormatter,
                                 epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("setup", help="check and install dependencies")
    s.add_argument("--yes", action="store_true", help="install without asking")
    s.set_defaults(fn=cmd_setup)

    def edit_opts(p):
        p.add_argument("video", nargs="?", help="video file or folder (default: all new videos in input/)")
        p.add_argument("--preset", default="auto", help="auto (default) or a preset id, see: python studio.py presets")
        p.add_argument("--intensity", default="balanced", help="minimal | balanced (default) | high")
        p.add_argument("--platform", default="vertical",
                       help="vertical (default, works everywhere) | tiktok | reels | facebook | shorts | youtube")
        p.add_argument("--engine", default="auto", help="graphics engine: auto | remotion | simple")
        p.add_argument("--retranscribe", action="store_true", help="ignore the saved transcript")
        p.add_argument("--fresh", action="store_true", help="re-plan a video that already has a project")
        p.add_argument("--hook-first", action="store_true", help="cold open: move the strongest hook line to the start")

    e = sub.add_parser("edit", help="analyze + edit + export (the one command you need)")
    edit_opts(e)
    e.add_argument("--preview-only", action="store_true", help="fast half-resolution preview, no final export")
    e.add_argument("--plan-only", action="store_true", help="only write the edit plan")
    e.set_defaults(fn=cmd_edit)

    p = sub.add_parser("plan", help="analyze a video and write its edit plan without rendering")
    edit_opts(p)
    p.set_defaults(fn=cmd_plan)

    r = sub.add_parser("render", help="render a project from its (edited) plan")
    r.add_argument("project", help="project name (e.g. my-video) or the original video path")
    r.add_argument("--preview", action="store_true", help="fast half-resolution preview only")
    r.add_argument("--preset", help="switch preset (re-plans graphics, keeps your cuts)")
    r.add_argument("--intensity", help="switch intensity (re-plans graphics, keeps your cuts)")
    r.add_argument("--platform", help="switch platform/format")
    r.add_argument("--recut", action="store_true", help="redo the cuts from the transcript (re-plans graphics)")
    r.add_argument("--hook-first", action="store_true", help="cold open: move the strongest hook line to the start")
    r.add_argument("--engine", default="auto", help="graphics engine: auto | remotion | simple")
    r.set_defaults(fn=cmd_render)

    sub.add_parser("presets", help="list presets, intensities and platforms").set_defaults(fn=cmd_presets)
    sub.add_parser("status", help="list projects and their QC status").set_defaults(fn=cmd_status)
    q = sub.add_parser("qc", help="re-run quality control on a project's exports")
    q.add_argument("project")
    q.set_defaults(fn=cmd_qc)

    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
