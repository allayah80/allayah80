"""Simple graphics engine (no Node needed): Pillow-drawn cards with fades, composited by ffmpeg.

Used automatically when Remotion is unavailable. Fewer animations, same layout rules.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

from .common import ROOT, font_path, run

SS = 2  # supersampling for smooth edges


def _font(weight, size):
    return ImageFont.truetype(str(font_path(weight)), int(size * SS))


def _hex(c, a=255):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + (a,)


def _card(lines, theme, u, accent_bar=False, pad=28):
    """lines: list of (text, weight, size, color)."""
    fonts = [(_font(w, s), t, col) for t, w, s, col in lines]
    widths = [f.getlength(t) for f, t, _ in fonts]
    heights = [f.size * 1.2 for f, _, _ in fonts]
    p = pad * u * SS
    bar = (14 * u * SS + 18 * u * SS) if accent_bar else 0
    w, h = int(max(widths) + 2 * p + bar), int(sum(heights) + 2 * p)
    shadow = 30 * u * SS
    img = Image.new("RGBA", (int(w + 2 * shadow), int(h + 2 * shadow)), (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([shadow, shadow + 10 * u * SS, shadow + w, shadow + h + 10 * u * SS],
                                         radius=theme["radius"] * u * SS, fill=(0, 0, 0, 90))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(16 * u * SS)))
    d = ImageDraw.Draw(img)
    bg = (11, 17, 27, 235) if theme["style"] == "glass" else _hex(theme["card_bg"])
    d.rounded_rectangle([shadow, shadow, shadow + w, shadow + h], radius=theme["radius"] * u * SS, fill=bg)
    x = shadow + p
    if accent_bar:
        d.rounded_rectangle([x, shadow + p, x + 12 * u * SS, shadow + h - p], radius=6 * u * SS,
                            fill=_hex(theme["accent"]))
        x += bar
    y = shadow + p
    for (f, t, col), hh in zip(fonts, heights):
        d.text((x, y), t, font=f, fill=col)
        y += hh
    return img


def _pill(text, theme, u, size, bg, fg):
    f = _font("Black", size)
    w = f.getlength(text) + 2 * size * 0.4 * SS
    h = f.size * 1.35
    img = Image.new("RGBA", (int(w), int(h)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=int(h * 0.25), fill=bg)
    d.text((size * 0.4 * SS, f.size * 0.12), text, font=f, fill=fg)
    return img


def draw_graphic(g, theme, W, H, zones):
    u = min(W, H) / 1080 * 1.25
    t, p = g["type"], g["props"]
    dark = "#FFFFFF" if theme["style"] == "glass" else theme["card_text"]
    mut = "#AEB8C6" if theme["style"] == "glass" else theme["card_muted"]
    if t == "hook_title":
        words, lines, cur = p["text"].split(), [], ""
        for w_ in words:
            if cur and len(cur) + len(w_) > 18:
                lines.append(cur)
                cur = w_
            else:
                cur = (cur + " " + w_).strip()
        lines.append(cur)
        pills = [_pill(l, theme, u, 62 * u, (255, 255, 255, 255), (17, 17, 17, 255)) for l in lines[:3]]
        img = Image.new("RGBA", (max(x.width for x in pills), sum(x.height + 8 * SS for x in pills)), (0, 0, 0, 0))
        y = 0
        for x in pills:
            img.alpha_composite(x, ((img.width - x.width) // 2, y))
            y += x.height + 8 * SS
        return img
    if t == "callout":
        return _pill(p["text"], theme, u, 62 * u, _hex(theme["accent"]), _hex(theme["accent_text"]))
    if t == "cta":
        return _pill(p["text"] + "  →", theme, u, 40 * u, _hex(theme["accent"]), _hex(theme["accent_text"]))
    if t == "price":
        lines = ([(p["label"], "Bold", 30 * u, mut)] if p.get("label") else []) + \
                [(p["amount"] + (" " + p["per"] if p.get("per") else ""), "Black", 88 * u, dark)]
        return _card(lines, theme, u, accent_bar=True)
    if t == "steps":
        return _card([(f"STEP {p['number']}" + (f" OF {p['total']}" if p.get("total") else ""), "Bold", 26 * u,
                       theme["accent"] if theme["style"] == "glass" else mut),
                      (p["text"], "ExtraBold", 46 * u, dark)], theme, u, accent_bar=True)
    if t == "stat":
        return _card([(p["value"], "Black", 104 * u, dark)] + ([(p["label"], "Bold", 32 * u, mut)] if p.get("label")
                                                                else []), theme, u, accent_bar=True)
    if t == "lower_third":
        return _card([(p["name"], "ExtraBold", 46 * u, dark)] + ([(p["subtitle"], "SemiBold", 28 * u, mut)]
                                                                 if p.get("subtitle") else []), theme, u, True, 20)
    if t == "comparison":
        return _card([(f"{p['left']}  vs  {p['right']}", "Black", 50 * u, dark)], theme, u)
    if t == "checklist":
        return _card([(("✓ " if it.get("ok", True) else "✗ ") + it["text"], "ExtraBold", 40 * u, dark)
                      for it in p["items"]], theme, u)
    if t == "product":
        lines = [(p["name"], "Black", 50 * u, dark)] if p.get("name") else []
        if p.get("price"):
            lines.append((p["price"] + (" " + p["per"] if p.get("per") else ""), "Black", 60 * u, dark))
        card = _card(lines, theme, u, accent_bar=True) if lines else None
        if p.get("image") and (ROOT / p["image"]).exists():
            im = Image.open(ROOT / p["image"]).convert("RGBA")
            im.thumbnail((int(zones["middle"]["w"] * 0.7 * SS), int(max(zones["middle"]["h"] - 140 * u, 150) * SS)))
            if card is None:
                return im
            out = Image.new("RGBA", (max(im.width, card.width), im.height + card.height), (0, 0, 0, 0))
            out.alpha_composite(im, ((out.width - im.width) // 2, 0))
            out.alpha_composite(card, ((out.width - card.width) // 2, im.height))
            return out
        return card
    if t in ("screenshot", "broll") and not p.get("is_video") and (ROOT / p["src"]).exists():
        im = Image.open(ROOT / p["src"]).convert("RGBA")
        if t == "broll":
            im = im.resize((W * SS, H * SS)) if abs(im.width / im.height - W / H) < 0.05 else \
                _cover(im, W * SS, H * SS)
            return im
        im.thumbnail((int(zones["safe"]["w"] * SS), int((zones["captions"]["y"] - zones["safe"]["y"] - 40) * SS)))
        return im
    return None


def _cover(im, w, h):
    s = max(w / im.width, h / im.height)
    im = im.resize((int(im.width * s), int(im.height * s)))
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def _place(g, img, zones, W, H):
    if g["type"] == "broll":
        return 0, 0
    if g["type"] == "screenshot":
        s, c = zones["safe"], zones["captions"]
        return s["x"] + (s["w"] - img.width) // 2, s["y"] + (c["y"] - s["y"] - img.height) // 2
    box = g["props"].get("box") if g["zone"] == "custom" else zones.get(g["zone"], zones["middle"])
    if g["type"] == "lower_third":
        return box["x"], box["y"] + box["h"] - img.height
    if g["type"] == "cta":
        return box["x"] + (box["w"] - img.width) // 2, box["y"] + box["h"] - img.height
    y = box["y"] if g["type"] == "hook_title" else box["y"] + (box["h"] - img.height) // 2
    return box["x"] + (box["w"] - img.width) // 2, y


def render_fallback(plan, proj: Path, out: Path, scale=1.0):
    W, H = plan["format"]["width"], plan["format"]["height"]
    fps = plan["format"]["fps"]
    zones = plan["layout"]["zones"]
    gdir = proj / "work" / "fallback"
    gdir.mkdir(parents=True, exist_ok=True)
    inputs, chain, cur, n = [], [], "[0:v]", 1
    for g in plan["graphics"]:
        if not g.get("enabled", True):
            continue
        img = draw_graphic(g, plan["theme"], W, H, zones)
        if img is None:
            continue
        img = img.resize((max(1, img.width // SS), max(1, img.height // SS)), Image.LANCZOS)
        x, y = _place(g, img, zones, W, H)
        path = gdir / f"{g['id']}.png"
        img.save(path)
        d = g["end"] - g["start"]
        inputs += ["-loop", "1", "-framerate", fps, "-t", f"{d:.3f}", "-i", str(path)]
        fd = min(0.25, d / 4)
        chain.append(f"[{n}:v]format=rgba,fade=t=in:st=0:d={fd}:alpha=1,fade=t=out:st={d - fd:.3f}:d={fd}:alpha=1,"
                     f"setpts=PTS-STARTPTS+{g['start']:.3f}/TB[g{n}]")
        chain.append(f"{cur}[g{n}]overlay={x}:{y}:eof_action=pass:format=auto[o{n}]")
        cur = f"[o{n}]"
        n += 1
    if n == 1:
        return None
    dur = plan["timeline_duration"]
    chain.append(f"{cur}scale=iw*{scale}:ih*{scale},format=yuva444p10le[vout]")
    run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=black@0:s={W}x{H}:r={fps}:d={dur:.3f},format=rgba", *inputs,
         "-filter_complex", ";".join(chain), "-map", "[vout]", "-c:v", "prores_ks", "-profile:v", "4444",
         "-pix_fmt", "yuva444p10le", "-r", fps, out])
    return out
