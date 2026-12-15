"""Cover image, alternative hooks, social caption, hashtags and the editing summary."""
import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .common import PRESETS, font_path, log, read_json, write_json
from .planner import STOP

TYPE_NAMES = {"hook_title": "opening headline", "lower_third": "name lower-third", "callout": "keyword callout",
              "price": "price pop-up", "steps": "step card", "stat": "statistic callout", "product": "product card",
              "comparison": "comparison graphic", "checklist": "checklist", "cta": "call-to-action",
              "screenshot": "screenshot/screen recording", "broll": "B-roll cutaway", "progress": "progress bar",
              "arrow": "arrow", "circle": "circle highlight", "chart": "chart"}


def _sharpness(path):
    try:
        import cv2
        img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        sharp = cv2.Laplacian(img, cv2.CV_64F).var()
        casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        faces = casc.detectMultiScale(img, 1.1, 6, minSize=(60, 60))
        return sharp * (2.0 if len(faces) else 1.0)
    except Exception:
        return Path(path).stat().st_size


def make_cover(plan, clean: Path, out_dir: Path, slug: str):
    """Pick a sharp frame (face visible) near the hook and add the headline.

    Frames come from the graded base footage (no graphics or captions), so text never doubles up.
    """
    W, H = plan["format"]["width"], plan["format"]["height"]
    dur = plan["timeline_duration"]
    hook_end = min(dur * 0.4, 8.0)
    best = None
    fixed = plan.get("social", {}).get("cover_time")  # seconds in the edited video, if chosen by hand
    times = [fixed] if fixed is not None else [0.4 + (hook_end - 0.4) * k / 9 for k in range(10)]
    with tempfile.TemporaryDirectory() as td:
        for k, t in enumerate(times):
            p = Path(td) / f"c{k}.png"
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{t:.2f}", "-i", str(clean), "-frames:v", "1",
                            "-y", str(p)], capture_output=True)
            if p.exists():
                s = _sharpness(p)
                if best is None or s > best[0]:
                    best = (s, Image.open(p).convert("RGB"))
    if not best:
        return None
    frame = best[1]
    frame.save(out_dir / f"{slug}_cover_clean.jpg", quality=92)
    title = (plan.get("social", {}).get("cover_text") or (plan.get("hook") or {}).get("title") or "").strip()
    img = frame.convert("RGBA")
    if title:
        zones = plan["layout"]["zones"]
        box = zones["middle"] if zones["middle"]["h"] >= 200 else zones["top"]
        words, lines, cur = title.split(), [], ""
        n_lines = max(1, -(-len(title) // 16))
        per = len(title) / n_lines
        for w in words:  # balanced lines: no single orphan word at the end
            if cur and len(cur) + 1 + len(w) > per + 3 and len(lines) < n_lines - 1:
                lines.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        lines.append(cur)
        lines = lines[:4]
        size = int(min(92 * W / 1080, box["w"] * 0.9 / (max(len(l) for l in lines) * 0.58),
                       box["h"] / (len(lines) * 1.3)))
        f = ImageFont.truetype(str(font_path("Black")), size)
        d = ImageDraw.Draw(img)
        y = box["y"] + (box["h"] - len(lines) * size * 1.3) / 2
        accent = plan["theme"]["accent"]
        for i, l in enumerate(lines):
            tw = f.getlength(l)
            x = (W - tw) / 2
            pad = size * 0.28
            d.rounded_rectangle([x - pad, y - size * 0.08, x + tw + pad, y + size * 1.18], radius=int(size * 0.22),
                                fill=accent if i == len(lines) - 1 else "#FFFFFF")
            d.text((x, y), l, font=f, fill=plan["theme"]["accent_text"] if i == len(lines) - 1 else "#111111")
            y += size * 1.3
    cover = out_dir / f"{slug}_cover.jpg"
    img.convert("RGB").save(cover, quality=92)
    return cover


def hashtags(plan, words_text):
    preset = read_json(PRESETS / f"{plan['preset']}.json")
    said = set(re.findall(r"[a-z0-9]+", words_text.lower()))
    tags = []
    for t in preset.get("hashtags", []):  # "tag|word" = only when that word was said (no misleading tags)
        tag, _, cond = t.partition("|")
        if not cond or cond in said:
            tags.append(tag)
    for kw in plan.get("topic", "").split(", ")[:2]:
        k = re.sub(r"[^a-z0-9]", "", kw.lower())
        if len(k) > 3 and k not in tags and k not in STOP:
            tags.append(k)
    return ["#" + t for t in tags[:8]]


def write_deliverables(plan, proj: Path, out_dir: Path, clean: Path, phrases):
    slug = plan["slug"]
    social = plan.get("social", {})
    hook = plan.get("hook") or {}
    words_text = " ".join(p["text"] for p in phrases)
    hooks = social.get("hooks") or [h for h in [hook.get("text")] + hook.get("alternatives", []) if h][:3]
    tags = social.get("hashtags") or hashtags(plan, words_text)
    steps = plan.get("outline", {}).get("steps") or [g["props"] for g in plan["graphics"]
                                                     if g["type"] == "steps" and g.get("enabled", True)]
    caption = social.get("caption")
    if not caption:
        lines = [re.sub(r"[.!]+$", "", hook.get("title") or hook.get("text", "")).strip() + "."]
        if steps:
            lines.append("\n".join(f"{s['number']}. {s['text']}" for s in steps))
        lines.append("Save this for later and follow for more.")
        caption = "\n\n".join(l for l in lines if l.strip(". "))
    base = proj / "work" / "base.mkv"
    cover = make_cover(plan, base if base.exists() else clean, out_dir, slug)
    drafted = not social.get("hooks")
    md = [f"# Social copy: {slug}", ""]
    if drafted:
        md += ["> Draft built from lines you actually said. Ask the `video-editor` agent to polish it "
               "(it rewrites hooks and captions without adding claims you didn't make).", ""]
    md += ["## Three alternative opening hooks", ""] + [f"{i}. {h}" for i, h in enumerate(hooks, 1)]
    md += ["", "## Social media caption", "", caption, "", "## Hashtags", "", " ".join(tags), ""]
    (out_dir / f"{slug}_social.md").write_text("\n".join(md), encoding="utf-8")

    rem = plan["removed"]
    counts = {}
    for it in rem["items"]:
        counts[it["reason"]] = counts.get(it["reason"], 0) + 1
    src_d = plan["source_info"]["duration"]
    g_list = [g for g in plan["graphics"] if g.get("enabled", True)]
    verify = [g for g in g_list if g.get("needs_verification")]
    summary = [f"# Editing summary: {slug}", "",
               f"- **Preset:** {plan['preset']} (recommended: {plan['preset_recommended']}; {plan['preset_reason']})",
               f"- **Intensity:** {plan['intensity']}   **Platform:** {plan['platform']} "
               f"({plan['format']['width']}x{plan['format']['height']} @ {plan['format']['fps']} fps)",
               f"- **Length:** {src_d:.1f}s -> {plan['timeline_duration']:.1f}s "
               f"({src_d - plan['timeline_duration']:.1f}s of pauses, fillers and retakes removed, "
               f"{len(plan['segments'])} segments)",
               f"- **Removed:** " + (", ".join(f"{v} {k}{'s' if v > 1 else ''}" for k, v in counts.items()) or "pauses only"),
               f"- **Hook:** \"{hook.get('text', '')}\"" + (" (moved to the front)" if hook.get("move_to_front") else ""),
               f"- **Zoom:** punch-ins on {sum(1 for s in plan['segments'] if s['zoom'] > 1)} jump cuts, "
               f"{sum(1 for s in plan['segments'] if s['push'] > 0)} slow push-in(s) on emphasis",
               f"- **Graphics ({len(g_list)}):** " + "; ".join(
                   f"{TYPE_NAMES.get(g['type'], g['type'])} at {g['start']:.1f}s" for g in g_list),
               f"- **Color:** gentle exposure/contrast correction ({'on' if plan['color'].get('enabled', True) else 'off'}); "
               "no skin smoothing or face changes",
               f"- **Audio:** your original voice, cleaned (rumble filter, "
               f"{'light noise reduction, ' if (plan['audio'].get('noise_floor_db') or -99) > -60 else ''}"
               f"gentle compression) and normalized to {plan['audio']['target_lufs']} LUFS"
               + (f"; music bed: {plan['audio']['music']['file']}" if plan['audio'].get('music', {}).get('file') else ""),
               ""]
    if rem["items"]:
        summary += ["## What was cut", ""] + [f"- {it['start']:.1f}s ({it['reason']}): \"{it['text']}\""
                                              for it in rem["items"][:40]] + [""]
    if verify:
        summary += ["## Please verify (taken from what you said)", ""] + [
            f"- {TYPE_NAMES[g['type']]} at {g['start']:.1f}s: {g['props']} (you said: \"{g['said']}\")" for g in verify] + [""]
    (out_dir / f"{slug}_edit_summary.md").write_text("\n".join(summary), encoding="utf-8")
    write_json(out_dir / f"{slug}_deliverables.json", {"hooks": hooks, "caption": caption, "hashtags": tags,
                                                        "cover": cover.name if cover else None})
    log(f"Cover, social copy and summary written to output/{slug}/")
