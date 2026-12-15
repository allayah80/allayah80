"""Caption phrases, spelling fixes, keyword highlighting and ASS/SRT/VTT writers."""
import re
from pathlib import Path

from PIL import ImageFont

from .common import PRESETS, font_path, read_json
from .planner import EMPHASIS, FILLERS_ALWAYS, STOP, norm


def _ass_color(hex_color: str, alpha=0) -> str:
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _fmt_ass(t):
    t = max(0.0, t)
    h, m = int(t // 3600), int(t % 3600 // 60)
    return f"{h}:{m:02d}:{t % 60:05.2f}"


def _fmt_srt(t, sep=","):
    t = max(0.0, t)
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}"


def _apply_case(word, idx_in_sentence):
    if word == "i":
        return "I"
    if re.match(r"^i'(m|ll|ve|d)$", word):
        return "I" + word[1:]
    if idx_in_sentence == 0 and word[:1].islower():
        return word[:1].upper() + word[1:]
    return word


def caption_words(words, rm, sents, tl, plan):
    """Kept words on the output timeline, with spelling fixes and display punctuation."""
    dic = read_json(PRESETS / "dictionary.json", {}).get("replacements", {})
    fixes = {f["find"].lower(): f["replace"] for f in plan.get("caption_fixes", []) if f.get("find")}
    rules = sorted({**{k.lower(): v for k, v in dic.items()}, **fixes}.items(), key=lambda kv: -len(kv[0].split()))
    first_in_sentence = set()
    for idx in sents:
        k = [i for i in idx if i not in rm]
        if k:
            first_in_sentence.add(k[0])
    # Whisper sometimes capitalizes a word mid-sentence ("the Photo strip"): lowercase it when the
    # same word is written lowercase elsewhere or is a common little word. Names stay as they are.
    lower_seen = {norm(w["text"]) for w in words if w["text"].strip()[:1].islower()}
    out = []
    kept = [i for i in range(len(words)) if i not in rm]
    j = 0
    while j < len(kept):
        i = kept[j]
        matched = False
        for key, rep in rules:
            toks = key.split()
            seq = kept[j:j + len(toks)]
            if len(seq) == len(toks) and all(seq[q] == seq[0] + q for q in range(len(seq))) and \
                    [norm(words[x]["text"]).strip("'") for x in seq] == [norm(t) for t in toks]:
                trail = re.search(r"[?!]+$", words[seq[-1]]["text"])
                out.append({"text": rep + (trail.group(0) if trail else ""), "start": words[seq[0]]["start"],
                            "end": words[seq[-1]]["end"], "first": seq[0] in first_in_sentence,
                            "src": seq, "end_sentence": words[seq[-1]]["text"].endswith((".", "!", "?"))})
                j += len(toks)
                matched = True
                break
        if matched:
            continue
        w = words[i]
        text = w["text"].strip()
        prev_ends = i > 0 and words[i - 1]["text"].strip().endswith((".", "!", "?"))
        if i > 0 and not prev_ends and text[:1].isupper() and text[1:2].islower() and \
                (norm(text) in lower_seen or norm(text) in STOP) and norm(text) not in ("i", "i'm", "i'll", "i've", "i'd"):
            text = text[:1].lower() + text[1:]
        if text.startswith("-") and out and out[-1]["src"][-1] == i - 1:  # "add -on" -> "add-on"
            out[-1].update(text=out[-1]["text"] + text, end=w["end"], src=out[-1]["src"] + [i],
                           end_sentence=text.endswith((".", "!", "?")), comma=text.endswith(","))
            j += 1
            continue
        if text.endswith(",") and i + 1 < len(words) and i + 1 in rm and \
                norm(words[i + 1]["text"]) in FILLERS_ALWAYS | {"um", "uh", "like"}:
            text = text[:-1]  # "some, um, bookmarks" -> "some bookmarks"
        cap_first = i in first_in_sentence and (i == 0 or prev_ends or text[:1].isupper() and norm(text) not in lower_seen)
        out.append({"text": _apply_case(text, 0 if cap_first else 1), "start": w["start"], "end": w["end"],
                    "first": i in first_in_sentence, "src": [i],
                    "end_sentence": text.endswith((".", "!", "?")), "comma": text.endswith(",")})
        j += 1
    for c in out:
        c["display"] = re.sub(r"[.,;:]+$", "", c["text"]) if not re.search(r"\d[.,]\d*$", c["text"]) else \
            c["text"].rstrip(".,")
        c["display"] = c["display"].rstrip(".,;:") or c["text"]
        c["start_out"] = round(tl.to_out(c["start"]), 3)
        c["end_out"] = round(tl.to_out(c["end"]), 3)
        if c["end_out"] - c["start_out"] < 0.1:  # Whisper timed it inside a trimmed pause; it's still said
            c["end_out"] = round(min(c["start_out"] + 0.12, tl.duration), 3)
    out.sort(key=lambda c: c["start_out"])  # segments can be reordered (hook-first cold open)
    return [c for c in out if c["display"]]


def importance(c, top_kw, forced, banned):
    t = norm(c["display"])
    if t in banned or c["display"].lower() in banned:
        return 0
    if t in forced or c["display"].lower() in forced:
        return 10
    s = 0
    if re.search(r"\d|\$|%", c["display"]):
        s += 5
    if t in EMPHASIS:
        s += 3
    if c["display"][:1].isupper() and not c["first"] and t not in ("i", "i'm", "i'll", "i've"):
        s += 3
    if t in top_kw:
        s += 2
    if len(t) >= 7 and t not in STOP:
        s += 1
    return s


class Measurer:
    def __init__(self, weight, size):
        self.font = ImageFont.truetype(str(font_path(weight)), size)

    def width(self, text):
        return self.font.getlength(text)


def build_phrases(cwords, cfg, box_w, top_kw, plan):
    max_words, max_chars = cfg["max_words"], cfg["max_chars"]
    upper = cfg.get("case") == "upper"
    meas = Measurer(cfg["weight"], cfg["size"])
    forced = {w.lower() for w in plan.get("highlight_words", [])}
    banned = {w.lower() for w in plan.get("no_highlight_words", [])}
    phrases, cur = [], []

    def flush():
        if cur:
            phrases.append(list(cur))
            cur.clear()

    for k, c in enumerate(cwords):
        if cur:
            prev = cur[-1]
            chars = sum(len(x["display"]) + 1 for x in cur) + len(c["display"])
            gap = c["start_out"] - prev["end_out"]
            if len(cur) >= max_words or chars > max_chars or gap > 0.45 or prev["end_sentence"] or \
                    (prev.get("comma") and len(cur) >= 2):
                # avoid leaving a single word dangling at a sentence end
                rest_sentence = 0
                for x in cwords[k:]:
                    rest_sentence += 1
                    if x["end_sentence"]:
                        break
                if not (rest_sentence == 1 and len(cur) < max_words + 1 and not prev["end_sentence"] and gap < 0.45
                        and chars <= max_chars + 6):
                    flush()
        cur.append(c)
    flush()

    out = []
    for n, ph in enumerate(phrases):
        start = ph[0]["start_out"] - 0.04
        end = ph[-1]["end_out"] + 0.12
        if n + 1 < len(phrases):
            nxt = phrases[n + 1][0]["start_out"] - 0.04
            end = nxt if nxt - end < 0.6 else end + 0.15
        end = max(end, start + 0.45)
        if n + 1 < len(phrases):
            end = min(end, phrases[n + 1][0]["start_out"] - 0.04)
        scores = [importance(c, top_kw, forced, banned) for c in ph]
        hl = set()
        if scores and max(scores) >= 3 and cfg["highlight"] in ("keywords", "both"):
            hl.add(scores.index(max(scores)))
        tokens = [c["display"].upper() if upper else c["display"] for c in ph]
        size = cfg["size"]
        line = " ".join(tokens)
        lines = [tokens]
        if meas.width(line) * (size / cfg["size"]) > box_w:
            best = None
            for cut in range(1, len(tokens)):
                a, b = " ".join(tokens[:cut]), " ".join(tokens[cut:])
                wmax = max(meas.width(a), meas.width(b))
                if best is None or wmax < best[0]:
                    best = (wmax, cut)
            lines = [tokens[:best[1]], tokens[best[1]:]]
            if best[0] > box_w:
                size = int(cfg["size"] * box_w / best[0])
        out.append({"start": round(start, 3), "end": round(end, 3), "words": [
            {"text": t, "start": c["start_out"], "end": c["end_out"], "hl": i in hl} for i, (t, c) in
            enumerate(zip(tokens, ph))], "lines": [len(l) for l in lines], "size": size,
            "text": " ".join(tokens)})
    return out


def write_ass(phrases, path: Path, cfg, theme, W, H, cap_zone):
    accent = _ass_color(theme["accent"])
    white = _ass_color("#FFFFFF")
    fontname = "Inter Display Black" if cfg["weight"] == "Black" else f"Inter {cfg['weight']}"
    outline = max(3, round(cfg["size"] * 0.085))
    shadow = max(1, round(cfg["size"] * 0.03))
    margin_v = H - cap_zone["bottom"]
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{fontname},{cfg['size']},{white},{accent},&H00101010,&H78000000,0,0,0,0,100,100,0.5,0,1,{outline},{shadow},2,{cap_zone['x']},{W - cap_zone['x'] - cap_zone['w']},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for ph in phrases:
        size_tag = f"\\fs{ph['size']}" if ph["size"] != cfg["size"] else ""

        def render(active_idx=None):
            parts, k = [], 0
            for li, count in enumerate(ph["lines"]):
                seg = []
                for i in range(k, k + count):
                    w = ph["words"][i]
                    on = w["hl"] or (active_idx is not None and i == active_idx)
                    seg.append(f"{{\\1c{accent}}}{w['text']}{{\\1c{white}}}" if on else w["text"])
                parts.append(" ".join(seg))
                k += count
            return "\\N".join(parts)

        if cfg["animation"] == "pop":
            intro = "{\\fscx93\\fscy93\\t(0,90,\\fscx100\\fscy100)}"
        else:
            intro = "{\\fad(70,0)}"
        if cfg["highlight"] == "active" and len(ph["words"]) > 1:
            for i, w in enumerate(ph["words"]):
                s = ph["start"] if i == 0 else w["start"]
                e = ph["words"][i + 1]["start"] if i + 1 < len(ph["words"]) else ph["end"]
                if e - s <= 0.01:
                    continue
                tag = intro if i == 0 else ""
                lines.append(f"Dialogue: 0,{_fmt_ass(s)},{_fmt_ass(e)},Cap,,0,0,0,,{{{size_tag}}}{tag}{render(i)}"
                             .replace("{}", ""))
        else:
            lines.append(f"Dialogue: 0,{_fmt_ass(ph['start'])},{_fmt_ass(ph['end'])},Cap,,0,0,0,,{{{size_tag}}}{intro}"
                         f"{render()}".replace("{}", ""))
    path.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")


def subtitle_blocks(cwords, max_chars=42):
    """Longer, standard subtitle lines for SRT/VTT uploads."""
    blocks, cur = [], []
    for c in cwords:
        text = " ".join(x["display"] for x in cur + [c])
        if cur and (len(text) > max_chars * 2 or c["start_out"] - cur[-1]["end_out"] > 0.8 or
                    (cur[-1]["end_sentence"] and len(text) > max_chars)):
            blocks.append(cur)
            cur = []
        cur.append(c)
    if cur:
        blocks.append(cur)
    out = []
    for b in blocks:
        text = " ".join(x["text"] for x in b).strip()
        if len(text) > max_chars:
            words = text.split()
            best = min(range(1, len(words)), key=lambda k: abs(len(" ".join(words[:k])) - len(text) / 2))
            text = " ".join(words[:best]) + "\n" + " ".join(words[best:])
        out.append((b[0]["start_out"], b[-1]["end_out"] + 0.2, text))
    for i in range(len(out) - 1):
        if out[i][1] > out[i + 1][0]:
            out[i] = (out[i][0], out[i + 1][0] - 0.02, out[i][2])
    return out


def write_srt(blocks, path: Path):
    path.write_text("\n".join(f"{n}\n{_fmt_srt(s)} --> {_fmt_srt(e)}\n{t}\n" for n, (s, e, t) in
                              enumerate(blocks, 1)), encoding="utf-8")


def write_vtt(blocks, path: Path):
    path.write_text("WEBVTT\n\n" + "\n".join(f"{_fmt_srt(s, '.')} --> {_fmt_srt(e, '.')}\n{t}\n" for s, e, t in blocks),
                    encoding="utf-8")
