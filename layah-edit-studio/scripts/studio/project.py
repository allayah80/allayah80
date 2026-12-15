"""Project orchestration: analyze a video into an edit plan, and render a plan into deliverables."""
import shutil
import time
from datetime import datetime
from pathlib import Path

from . import captions as cap
from . import planner as pl
from .common import (OUTPUT, PRESETS, PREVIEWS, PROJECTS, ROOT, decode_audio, energy_envelope, fps_value, log,
                     output_fps, probe, read_json, slugify, step, write_json)
from .layout import compute_zones, detect_face, face_in_output, reframe
from .presets import load_preset, recommend_preset
from .transcribe import transcribe


def project_dir(slug):
    return PROJECTS / slug


def resolve_project(name_or_path: str) -> str:
    """Accept a project slug, a project folder, or the original video path."""
    p = Path(name_or_path)
    if (PROJECTS / name_or_path / "edit_plan.json").exists():
        return name_or_path
    if p.exists() and (p / "edit_plan.json").exists():
        return p.name
    slug = slugify(p.stem)
    if (PROJECTS / slug / "edit_plan.json").exists():
        return slug
    raise SystemExit(f"No project found for '{name_or_path}'. Run: python studio.py edit <video>")


# ---------------------------------------------------------------- planning

def analyze(video: Path, preset_id="auto", intensity="balanced", platform="vertical", retranscribe=False,
            keep_cuts=False, hook_first=None) -> dict:
    video = video.resolve()
    if not video.exists():
        raise SystemExit(f"Video not found: {video}")
    slug = slugify(video.stem)
    proj = project_dir(slug)
    proj.mkdir(parents=True, exist_ok=True)
    old = read_json(proj / "edit_plan.json")

    step(f"Analyzing {video.name}")
    info = probe(video)
    log(f"{info['width']}x{info['height']} @ {info['fps']:.2f} fps, {info['duration']:.1f}s, "
        f"audio: {info['audio_codec'] or 'none'}")
    if not info["has_audio"]:
        raise SystemExit("This video has no audio track, so there is nothing to transcribe or cut by speech.")

    step("Transcribing (local Whisper)")
    tr = transcribe(video, slug, force=retranscribe)
    words = tr["words"]
    if not words:
        raise SystemExit("No speech was found in this video.")
    full_text = " ".join(w["text"] for w in words)

    rec, reason, scores = recommend_preset(full_text)
    if preset_id in (None, "", "auto"):
        preset_id = rec
        log(f"Recommended preset: {preset_id} ({reason})")
    else:
        log(f"Preset: {preset_id} (you chose it; recommendation was {rec})")
    preset = load_preset(preset_id, intensity)
    plat = read_json(PRESETS / "platforms.json")
    if platform not in plat:
        raise SystemExit(f"Unknown platform '{platform}'. Use one of: {', '.join(k for k in plat if k[0] != '_')}")
    W, H = plat[platform]["width"], plat[platform]["height"]
    fps = output_fps(info["fps"])

    step("Finding the hook, pauses, filler words and retakes")
    sents = pl.split_sentences(words)
    rm = pl.mark_removals(words, sents, preset["cuts"]["filler_level"], preset["cuts"]["remove_retakes"])
    audio = decode_audio(video)
    env = energy_envelope(audio)
    words = pl.clip_words_to_speech(words, pl.speech_regions(audio))  # for cutting only; captions use the transcript
    keep_regions = [(g["start"], g["end"]) for g in tr.get("untranscribed_audio", [])]
    if keep_cuts and old:
        segments = old["segments"]
        log("Keeping your existing cuts (--keep-cuts)")
    else:
        segments = pl.build_segments(words, rm, preset["cuts"], info["duration"], fps_value(fps), env, keep_regions)
    hook = pl.pick_hook(words, rm, sents, info["duration"])
    if hook_first is None:  # keep what the plan said last time
        hook_first = bool(((old or {}).get("hook") or {}).get("move_to_front"))
    if hook and hook_first:
        hook["move_to_front"] = True
        segments = pl.hook_first(segments, hook, fps_value(fps))
        log(f"Cold open: moved the hook to the start: \"{hook['text']}\"")
    emphasis = [(hook["source_start"], hook["source_end"])] if hook else []
    if not keep_cuts:
        segments = pl.assign_zooms(segments, preset["zoom"], emphasis)
    tl = pl.Timeline(segments)
    removed = _removed_summary(words, rm, segments, info["duration"])
    log(f"{info['duration']:.1f}s -> {tl.duration:.1f}s  ({len(segments)} segments; "
        f"{sum(1 for r in rm.values() if r == 'filler')} filler words, "
        f"{len({w for w, r in rm.items() if r == 'retake'})} retake words removed)")

    step("Planning layout and graphics")
    face = detect_face(video, info["duration"])
    log("Face detected" if face else "No face detected; using a typical talking-head position")
    rf = reframe(info["width"], info["height"], W, H, face)
    max_zoom = max([s["zoom"] + s["push"] for s in segments] + [1.0])
    face_box, vertical = face_in_output(face, rf, info["width"], info["height"], W, H, max_zoom)
    zones = compute_zones(W, H, platform, face_box, preset["captions"]["y"], preset["captions"]["size"])
    brand = read_json(PRESETS / "brand.json", {})
    graphics = pl.detect_graphics(words, rm, sents, tl, preset, brand, hook, tl.duration,
                                  top_shared=zones["top"].get("shared_with_middle", False))
    log(f"{len(graphics)} graphics planned: " + ", ".join(f"{g['type']}@{g['start']:.1f}s" for g in graphics))

    plan = {
        "_help": "Edit this file to revise the video, then run: python studio.py render <project>. "
                 "Times in 'graphics' are seconds on the EDITED timeline (what you see in the preview). "
                 "'segments' are the kept parts of the ORIGINAL video.",
        "version": 1,
        "revision": (old or {}).get("revision", 0),
        "created": datetime.now().isoformat(timespec="seconds"),
        "slug": slug,
        "source": str(video.relative_to(ROOT)) if video.is_relative_to(ROOT) else str(video),
        "source_info": info,
        "transcript": f"transcripts/{slug}.json",
        "preset": preset_id,
        "preset_recommended": rec,
        "preset_reason": reason,
        "preset_scores": scores,
        "intensity": preset["intensity"],
        "platform": platform,
        "format": {"width": W, "height": H, "fps": fps},
        "topic": ", ".join(pl.keywords([words[i] for i in range(len(words)) if i not in rm], 4)),
        "hook": hook,
        "theme": preset["theme"],
        "captions": dict(preset["captions"], enabled=True),
        "caption_fixes": (old or {}).get("caption_fixes", []),
        "highlight_words": (old or {}).get("highlight_words", []),
        "no_highlight_words": (old or {}).get("no_highlight_words", []),
        "color": dict(preset["color"], enabled=True),
        "audio": dict(preset["audio"], cleanup=True, noise_floor_db=None, music=(old or {}).get("audio", {}).get(
            "music", {"file": "", "volume_db": preset["audio"]["music_volume_db"]}), sfx=[]),
        "layout": {"face_detected": face is not None, "face_box": face_box, "reframe": rf, "zones": zones},
        "segments": segments,
        "removed": removed,
        "timeline_duration": round(tl.duration, 4),
        "graphics": graphics,
        "outline": {"steps": getattr(pl.schedule, "outline", [])},
        "social": (old or {}).get("social", {}),
    }
    from .render import noise_floor
    plan["audio"]["noise_floor_db"] = round(noise_floor(video), 1)
    write_json(proj / "edit_plan.json", plan)
    log(f"Plan saved: projects/{slug}/edit_plan.json")
    return plan


def _removed_summary(words, rm, segments, duration):
    out = []
    reasons = {}
    for i, r in rm.items():
        reasons.setdefault(r, []).append(i)
    for r, idx in reasons.items():
        idx.sort()
        groups, cur = [], [idx[0]]
        for i in idx[1:]:
            if i == cur[-1] + 1:
                cur.append(i)
            else:
                groups.append(cur)
                cur = [i]
        groups.append(cur)
        for g in groups:
            out.append({"reason": r, "start": words[g[0]]["start"], "end": words[g[-1]]["end"],
                        "text": " ".join(words[i]["text"] for i in g)})
    kept = sum(s["end"] - s["start"] for s in segments)
    out.sort(key=lambda x: x["start"])
    return {"items": out, "seconds_removed": round(duration - kept, 2)}


# ---------------------------------------------------------------- captions from plan

def caption_inputs(plan):
    """Words and sentences for captions: words that survive the cut, minus removed fillers and retakes."""
    tr = read_json(ROOT / plan["transcript"])
    words = tr["words"]
    segs = plan["segments"]

    cut_out = {round(r["start"], 2) for r in (plan.get("removed") or {}).get("items", [])}

    def kept(w):
        # Words the plan removed (fillers, retakes) stay out. Any other word that reaches into kept
        # video is shown: Whisper often stretches a word across a pause that was trimmed.
        if round(w["start"], 2) in cut_out:
            return False
        mid = (w["start"] + w["end"]) / 2
        return any(s["start"] <= mid <= s["end"] or (w["start"] < s["end"] - 0.05 and w["end"] > s["start"] + 0.05)
                   for s in segs)

    rm = {i for i, w in enumerate(words) if not kept(w) or pl.norm(w["text"]) in pl.FILLERS_ALWAYS}
    return words, rm, pl.split_sentences(words), pl.Timeline(segs)


def build_captions(plan, proj: Path):
    words, rm, sents, tl = caption_inputs(plan)
    cwords = cap.caption_words(words, rm, sents, tl, plan)
    top_kw = set(pl.keywords([words[i] for i in range(len(words)) if i not in rm], 8))
    zones = plan["layout"]["zones"]
    phrases = cap.build_phrases(cwords, plan["captions"], zones["captions"]["w"], top_kw, plan)
    ass = proj / "captions.ass"
    cap.write_ass(phrases, ass, plan["captions"], plan["theme"], plan["format"]["width"], plan["format"]["height"],
                  zones["captions"])
    blocks = cap.subtitle_blocks(cwords)
    write_json(proj / "captions.json", phrases)
    return ass, phrases, blocks


# ---------------------------------------------------------------- rendering

def render_project(slug: str, mode="full", engine="auto"):
    """mode: 'preview' (fast half-res check) or 'full' (final + clean + preview + deliverables + QC)."""
    from . import render as rd
    from .deliverables import write_deliverables
    from .qc import run_qc
    proj = project_dir(slug)
    plan = read_json(proj / "edit_plan.json")
    if not plan:
        raise SystemExit(f"No edit plan for {slug}")
    src = ROOT / plan["source"] if not Path(plan["source"]).is_absolute() else Path(plan["source"])
    if not src.exists():
        raise SystemExit(f"Original video missing: {src}")
    hk = plan.get("hook") or {}
    if hk.get("move_to_front") and not plan["segments"][0].get("hook"):
        log("Hook set to move to the front: re-planning order and graphics (your cuts are kept)")
        analyze(src, plan["preset"], plan["intensity"], plan["platform"], keep_cuts=True, hook_first=True)
        plan = read_json(proj / "edit_plan.json")
    tl = pl.Timeline(plan["segments"])
    plan["timeline_duration"] = round(tl.duration, 4)
    t0 = time.time()

    step(f"Rendering '{slug}' ({mode}) - preset {plan['preset']}, {plan['intensity']}")
    look = rd.measure_look(src, plan["source_info"]["duration"])
    log(f"Source look: brightness {look['luma']:.2f}, saturation {look['sat']:.2f}")
    base = rd.render_base(plan, proj, src, look)
    audio = rd.process_audio(plan, proj, base)
    ass, phrases, blocks = build_captions(plan, proj)
    log(f"{len(phrases)} caption phrases")
    PREVIEWS.mkdir(exist_ok=True)
    out_dir = OUTPUT / slug
    preview_path = PREVIEWS / f"{slug}_preview.mp4"

    if mode == "preview":
        overlay = rd.render_overlay(plan, proj, scale=0.5, engine=engine)
        step("Encoding preview")
        rd.compose(plan, proj, base, audio, overlay, ass if plan["captions"].get("enabled", True) else None,
                   preview_path, preview=True)
        log(f"Preview: previews/{preview_path.name}  ({time.time() - t0:.0f}s)")
        report = run_qc(plan, proj, None, None, preview_path, phrases, quick=True)
        write_json(proj / "edit_plan.json", plan)
        return {"preview": preview_path, "qc": report}

    overlay = rd.render_overlay(plan, proj, scale=1.0, engine=engine)
    out_dir.mkdir(parents=True, exist_ok=True)
    final = out_dir / f"{slug}_final.mp4"
    clean = out_dir / f"{slug}_clean.mp4"
    if final.exists():  # keep the previous version of a revised edit
        prev = out_dir / "previous"
        prev.mkdir(exist_ok=True)
        for f in (final, clean):
            if f.exists():
                shutil.move(str(f), prev / f.name)
    step("Exporting final video (captions + graphics)")
    rd.compose(plan, proj, base, audio, overlay, ass if plan["captions"].get("enabled", True) else None, final)
    step("Exporting clean version (no captions)")
    rd.compose(plan, proj, base, audio, overlay, None, clean, captions=False)
    step("Encoding preview")
    rd.run(["ffmpeg", "-y", "-i", final, "-vf", f"scale={plan['format']['width'] // 2}:-2", "-c:v", "libx264",
            "-preset", "veryfast", "-crf", "26", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
            preview_path])
    cap.write_srt(blocks, out_dir / f"{slug}.srt")
    cap.write_vtt(blocks, out_dir / f"{slug}.vtt")
    step("Writing deliverables")
    write_deliverables(plan, proj, out_dir, clean, phrases)
    plan["revision"] = plan.get("revision", 0) + 1
    plan["last_render"] = datetime.now().isoformat(timespec="seconds")
    write_json(proj / "edit_plan.json", plan)
    step("Quality control")
    report = run_qc(plan, proj, final, clean, preview_path, phrases)
    log(f"Done in {time.time() - t0:.0f}s")
    return {"final": final, "clean": clean, "preview": preview_path, "qc": report}
