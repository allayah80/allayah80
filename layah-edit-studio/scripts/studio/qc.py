"""Quality control: technical validation of exports plus caption/graphics/layout checks.

Status meanings
  PASS - export exists and every automatic check passed
  WARN - export is valid; some items need your eyes (listed under Manual review)
  FAIL - do not post; something technical is wrong
"""
import json
import re
import subprocess
from pathlib import Path

import numpy as np

from .common import OUTPUT, PRESETS, ROOT, decode_audio, energy_envelope, fps_value, log, read_json, warn, \
    write_json
from .planner import FILLERS_ALWAYS, Timeline


def _ff(args):
    return subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", *map(str, args)], capture_output=True, text=True)


def check_export(path: Path, plan, kind, res):
    W, H = plan["format"]["width"], plan["format"]["height"]
    if kind == "preview":
        W, H = W // 2, H // 2
    if not path or not path.exists():
        res["fail"].append(f"{kind}: export missing")
        return None
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams",
                                      "-show_format", str(path)], capture_output=True, text=True).stdout)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), {})
    fmt = info.get("format", {})
    facts = {"file": path.name, "size_mb": round(int(fmt.get("size", 0)) / 1e6, 1),
             "video": f"{v.get('codec_name')} {v.get('profile', '')} {v.get('width')}x{v.get('height')} "
                      f"{v.get('pix_fmt')} {v.get('avg_frame_rate')}",
             "audio": f"{a.get('codec_name')} {a.get('sample_rate')} Hz {a.get('channels')} ch",
             "duration": round(float(fmt.get("duration", 0)), 3)}
    if v.get("codec_name") != "h264":
        res["fail"].append(f"{kind}: video codec is {v.get('codec_name')}, expected H.264")
    if (v.get("width"), v.get("height")) != (W, H):
        res["fail"].append(f"{kind}: resolution {v.get('width')}x{v.get('height')}, expected {W}x{H}")
    if v.get("pix_fmt") != "yuv420p":
        res["fail"].append(f"{kind}: pixel format {v.get('pix_fmt')} (needs yuv420p for social apps)")
    if a.get("codec_name") != "aac":
        res["fail"].append(f"{kind}: audio codec {a.get('codec_name')}, expected AAC")
    exp = plan["timeline_duration"]
    if abs(facts["duration"] - exp) > 0.2:
        res["fail"].append(f"{kind}: duration {facts['duration']}s, plan says {exp:.2f}s")
    vd, ad = float(v.get("duration", 0) or 0), float(a.get("duration", 0) or 0)
    if vd and ad and abs(vd - ad) > 0.1:
        res["fail"].append(f"{kind}: audio/video stream lengths differ by {abs(vd - ad):.2f}s")
    fr = v.get("avg_frame_rate", "0/1")
    if abs(fps_value(fr) - fps_value(plan["format"]["fps"])) > 0.05:
        res["warn"].append(f"{kind}: frame rate {fr}, expected {plan['format']['fps']}")
    if "watermark" in json.dumps(fmt.get("tags", {})).lower():
        res["fail"].append(f"{kind}: unexpected watermark metadata")
    return facts


def check_loudness(path: Path, plan, res):
    r = _ff(["-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"])
    tail = r.stderr[r.stderr.rfind("Summary:"):]
    m_i = re.search(r"I:\s+(-?[\d.]+) LUFS", tail)
    m_p = re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail)
    if not m_i:
        res["warn"].append("Could not measure loudness")
        return {}
    i, p = float(m_i.group(1)), float(m_p.group(1)) if m_p else None
    target = plan["audio"]["target_lufs"]
    if abs(i - target) > 1.5:
        res["warn"].append(f"Loudness {i} LUFS (target {target})")
    if p is not None and p > -0.5:
        res["warn"].append(f"True peak {p} dBFS is close to clipping")
    return {"integrated_lufs": i, "true_peak_dbfs": p}


def check_black_and_freeze(path: Path, res, plan):
    r = _ff(["-i", path, "-vf", "blackdetect=d=0.25:pix_th=0.06", "-an", "-f", "null", "-"])
    blacks = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", r.stderr)
    if blacks:
        res["fail"].append("Black frames at " + ", ".join(f"{float(s):.1f}-{float(e):.1f}s" for s, e in blacks[:5]))
    return {"black_segments": len(blacks)}


def check_sync(path: Path, plan, res):
    """Cross-correlate the exported audio with the original at several cut points (detects drift/offset)."""
    src = ROOT / plan["source"]
    try:
        a_src = energy_envelope(decode_audio(src))
        a_out = energy_envelope(decode_audio(path))
    except Exception as e:  # noqa
        res["warn"].append(f"Sync check skipped: {e}")
        return {}
    tl = Timeline(plan["segments"])
    lags = []
    segs = [s for s in plan["segments"] if s["end"] - s["start"] > 1.2]
    pick = segs[:: max(1, len(segs) // 5)][:6]
    for s in pick:
        o = tl.to_out(s["start"])
        n = int((s["end"] - s["start"] - 0.2) * 100)
        a = a_src[int(s["start"] * 100) + 10: int(s["start"] * 100) + 10 + n]
        best, best_lag = -1e9, 0
        for lag in range(-20, 21):
            k = int(o * 100) + 10 + lag
            if k < 0 or k + len(a) > len(a_out):
                continue
            b = a_out[k:k + len(a)]
            c = np.corrcoef(a, b)[0, 1] if np.std(a) > 0 and np.std(b) > 0 else 0
            if c > best:
                best, best_lag = c, lag
        lags.append(best_lag * 10)
    worst = max((abs(l) for l in lags), default=0)
    if worst > 45:
        res["fail"].append(f"Audio/video sync drift detected (up to {worst} ms)")
    return {"sync_offsets_ms": lags}


def check_captions(phrases, plan, res, manual):
    try:
        from spellchecker import SpellChecker
        sp = SpellChecker()
    except ImportError:
        sp = None
        res["warn"].append("Spell checker not installed (pip install pyspellchecker)")
    dic = read_json(PRESETS / "dictionary.json", {})
    known = {w.lower() for w in dic.get("known_words", [])} | {v.lower() for v in dic.get("replacements", {}).values()}
    suspicious, fast, short = set(), [], []
    for ph in phrases:
        for w in ph["words"]:
            t = re.sub(r"[^\w']", "", w["text"]).lower().strip("'")
            if not t or len(t) <= 3 or any(ch.isdigit() for ch in t) or t in known:
                continue
            if t in FILLERS_ALWAYS:
                suspicious.add(w["text"] + " (filler left in captions)")
            elif sp and sp.unknown([t]) and not w["text"][:1].isupper():
                suspicious.add(w["text"])
        d = ph["end"] - ph["start"]
        cps = len(ph["text"]) / max(d, 0.01)
        if cps > 24:
            fast.append(f"{ph['start']:.1f}s \"{ph['text']}\"")
        if d < 0.3:
            short.append(f"{ph['start']:.1f}s \"{ph['text']}\"")
    if suspicious:
        manual.append("Check caption spelling: " + ", ".join(sorted(suspicious)))
    if fast:
        res["warn"].append(f"{len(fast)} caption(s) flash by quickly: " + "; ".join(fast[:4]))
    if short:
        res["warn"].append(f"{len(short)} caption(s) under 0.3s: " + "; ".join(short[:4]))
    tr = read_json(ROOT / plan["transcript"])
    low = [w for w in tr["words"] if w.get("prob", 1) < 0.45 and w["text"].lower().strip(",.") not in FILLERS_ALWAYS]
    tl = Timeline(plan["segments"])
    low = [f"\"{w['text']}\" at {tl.to_out(w['start']):.1f}s" for w in low
           if any(s["start"] <= (w["start"] + w["end"]) / 2 <= s["end"] for s in plan["segments"])]
    if low:
        manual.append("Whisper was unsure about: " + ", ".join(low[:10]))
    if tr.get("untranscribed_audio"):
        manual.append("Audible sound without transcript (kept, no captions): " +
                      ", ".join(f"{g['start']}-{g['end']}s (original)" for g in tr["untranscribed_audio"]))
    return {"phrases": len(phrases), "spelling_flags": sorted(suspicious)}


def _inter(a, b):
    x0, y0 = max(a["x"], b["x"]), max(a["y"], b["y"])
    x1, y1 = min(a["x"] + a["w"], b["x"] + b["w"]), min(a["y"] + a["h"], b["y"] + b["h"])
    return max(0, x1 - x0) * max(0, y1 - y0)


def check_layout(plan, phrases, res, manual):
    z = plan["layout"]["zones"]
    safe, face, capz = z["safe"], z["face"], z["captions"]
    W = plan["format"]["width"]
    if capz["y"] < safe["y"] or capz["bottom"] > safe["y"] + safe["h"] + 12:
        res["warn"].append("Captions extend outside the platform safe zone")
    if _inter(capz, face) > 0.08 * face["w"] * face["h"]:
        res["warn"].append("Captions overlap the face area")
    if not plan["layout"]["face_detected"]:
        manual.append("No face was detected automatically; check that graphics and captions don't cover your face")
    for g in plan["graphics"]:
        if not g.get("enabled", True):
            continue
        if g["type"] in ("broll", "screenshot"):
            manual.append(f"{g['type']} at {g['start']:.1f}s is an intentional cutaway over the frame; check it fits")
            continue
        if g["type"] == "progress":
            continue
        box = g["props"].get("box") if g["zone"] == "custom" else z.get(g["zone"])
        if not box:
            res["warn"].append(f"Graphic {g['id']} has unknown zone '{g['zone']}'")
            continue
        if box["h"] <= 0:
            res["warn"].append(f"Graphic {g['id']} ({g['type']}) has no room in zone '{g['zone']}'")
        if _inter(box, face) > 0.15 * face["w"] * face["h"]:
            res["warn"].append(f"Graphic {g['id']} ({g['type']}) zone overlaps the face")
        if box["x"] < safe["x"] - 2 or box["x"] + box["w"] > safe["x"] + safe["w"] + 2 or box["y"] < safe["y"] - 2 or \
                box["y"] + box["h"] > safe["y"] + safe["h"] + 2:
            res["warn"].append(f"Graphic {g['id']} ({g['type']}) zone is outside the safe area")
        if g["end"] - g["start"] < 1.2:
            res["warn"].append(f"Graphic {g['id']} ({g['type']}) is on screen for under 1.2s")
        for key in ("src", "image"):
            if g["props"].get(key) and not (ROOT / g["props"][key]).exists():
                res["fail"].append(f"Missing asset for {g['id']}: {g['props'][key]}")
        if g.get("needs_verification"):
            manual.append(f"Verify {g['type']} at {g['start']:.1f}s shows exactly what you mean: "
                          f"{json.dumps(g['props'], ensure_ascii=False)} (you said: \"{g.get('said', '')}\")")
    for ph in phrases:
        if ph["size"] < plan["captions"]["size"] * 0.75:
            res["warn"].append(f"Caption at {ph['start']:.1f}s shrunk to fit: \"{ph['text']}\"")
    tl = Timeline(plan["segments"])
    short = [f"{tl.to_out(s['start']):.1f}s" for s in plan["segments"] if s["end"] - s["start"] < 0.4]
    if short:
        manual.append("Very short segments (check for choppy cuts) at " + ", ".join(short[:8]))
    music = plan["audio"].get("music", {}).get("file")
    if music and not (ROOT / music).exists():
        res["fail"].append(f"Music file missing: {music}")


def contact_sheets(plan, path: Path, qc_dir: Path):
    qc_dir.mkdir(parents=True, exist_ok=True)
    dur = plan["timeline_duration"]
    W, H = plan["format"]["width"], plan["format"]["height"]
    cols = 6 if H > W else 4
    tw = 270 if H > W else 400
    times = [dur * (k + 0.5) / 12 for k in range(12)]
    gtimes = [((g["start"] + g["end"]) / 2, g["id"] + " " + g["type"]) for g in plan["graphics"]
              if g.get("enabled", True) and g["type"] != "progress"]
    out = []
    for name, ts in [("contact_sheet", [(t, f"{t:.1f}s") for t in times]), ("graphics_sheet", gtimes)]:
        if not ts:
            continue
        frames = []
        for k, (t, label) in enumerate(ts):
            p = qc_dir / f"_{name}_{k:02d}.png"
            _ff(["-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf",
                 f"scale={tw}:-2,drawbox=y=ih-34:w=iw:h=34:color=black@0.6:t=fill,"
                 f"drawtext=fontfile='{ROOT / 'assets/fonts/Inter-Bold.otf'}':text='{label}':x=8:y=h-28:"
                 f"fontsize=20:fontcolor=white", "-y", p])
            if p.exists():
                frames.append(p)
        if not frames:
            continue
        rows = (len(frames) + cols - 1) // cols
        lst = []
        for f in frames:
            lst += ["-i", f]
        r = _ff(["-v", "error", *lst, "-filter_complex",
                 "".join(f"[{i}:v]" for i in range(len(frames))) +
                 f"concat=n={len(frames)}:v=1:a=0,tile={cols}x{rows}:padding=4:color=white",
                 "-frames:v", "1", "-y", qc_dir / f"{name}.jpg"])
        for f in frames:
            f.unlink(missing_ok=True)
        if (qc_dir / f"{name}.jpg").exists():
            out.append(qc_dir / f"{name}.jpg")
    return out


def run_qc(plan, proj: Path, final, clean, preview, phrases, quick=False):
    res = {"fail": [], "warn": []}
    manual = []
    facts = {}
    if quick:
        facts["preview"] = check_export(preview, plan, "preview", res)
    else:
        facts["final"] = check_export(final, plan, "final", res)
        facts["clean"] = check_export(clean, plan, "clean", res)
        facts["preview"] = check_export(preview, plan, "preview", res)
        if final and final.exists():
            facts["loudness"] = check_loudness(final, plan, res)
            facts["black"] = check_black_and_freeze(final, res, plan)
            facts["sync"] = check_sync(final, plan, res)
    facts["captions"] = check_captions(phrases, plan, res, manual)
    check_layout(plan, phrases, res, manual)
    target = final if (final and final.exists()) else preview
    sheets = contact_sheets(plan, target, proj / "qc") if target and target.exists() else []
    status = "FAIL" if res["fail"] else ("WARN" if res["warn"] or manual else "PASS")
    report = {"status": status, "quick": quick, "fail": res["fail"], "warn": res["warn"], "manual_review": manual,
              "facts": facts, "contact_sheets": [str(s.relative_to(ROOT)) for s in sheets]}
    write_json(proj / "qc" / "qc.json", report)
    md = [f"# QC report: {plan['slug']} - {status}", "",
          "PASS = all automatic checks passed · WARN = valid export, items below need your eyes · FAIL = don't post", ""]
    if res["fail"]:
        md += ["## Failures", ""] + [f"- {x}" for x in res["fail"]] + [""]
    if res["warn"]:
        md += ["## Warnings", ""] + [f"- {x}" for x in res["warn"]] + [""]
    md += ["## Manual review", ""] + ([f"- [ ] {x}" for x in manual] or ["- Nothing flagged"]) + [
        "- [ ] Watch the whole video once with sound on your phone", ""]
    md += ["## Technical facts", "", "```", json.dumps(facts, indent=2, ensure_ascii=False), "```", ""]
    if sheets:
        md += ["## Frames to look at", ""] + [f"- `{s.relative_to(ROOT)}`" for s in sheets]
    dest = (OUTPUT / plan["slug"]) if not quick else proj
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "qc_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    icon = {"PASS": "✅", "WARN": "⚠️", "FAIL": "❌"}[status]
    log(f"QC {icon} {status}: {len(res['fail'])} failure(s), {len(res['warn'])} warning(s), "
        f"{len(manual)} manual review item(s)")
    for x in res["fail"]:
        warn("FAIL " + x)
    return report
