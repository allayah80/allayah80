"""Turn a transcript into an edit plan: cuts, zooms, hook, topic and graphics cues.

Everything here is grounded in what was actually said. Prices, stats and product names
come only from the speaker's own words and are flagged for manual verification.
"""
import re
from collections import Counter
from difflib import SequenceMatcher

import numpy as np

from .common import ASSETS, IMAGE_EXTS, VIDEO_EXTS

FILLERS_ALWAYS = {"um", "uh", "ah", "er", "erm", "hmm", "mm", "uhm", "umm", "uhh", "mhm", "eh", "ahh", "hm"}
DISCOURSE_START = {"okay", "ok", "so", "alright", "right", "well", "um", "uh", "and", "yeah"}
SOFT_FILLERS = {"like", "basically", "literally", "actually", "honestly"}
STOP = set("""a an the and or but if so to of in on at for with from by as is are was were be been being it its it's this that
these those i me my we our you your he she they them their his her him not no do does did doing have has had having
just very really can could would should will shall may might must there here what which who whom whose when where why
how all any both each few more most other some such only own same than too s t don't i'm you're that's it's we're
they're i've i'll gonna wanna get got go going like um uh okay ok yeah well then also about into over under up down out
one two three thing things way lot something everything anything here's there's what's let's i'd step steps
first second third today really pretty kind sort""".split())
NUM_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10, "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
             "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10}
EMPHASIS = {"never", "always", "secret", "mistake", "mistakes", "stop", "free", "best", "worst", "nobody", "everyone",
            "half", "double", "hard", "easy", "fast", "huge", "game", "changer", "obsessed", "favorite", "hack", "only",
            "instantly", "seriously", "worth", "wrong", "right", "save", "saved", "money", "time", "results", "truth"}


def norm(t: str) -> str:
    return re.sub(r"[^a-z0-9$%']", "", t.lower())


# ---------------------------------------------------------------- sentences

def split_sentences(words):
    sents, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        nxt = words[i + 1] if i + 1 < len(words) else None
        end_punct = w["text"].rstrip().endswith((".", "!", "?"))
        long_gap = nxt is not None and nxt["start"] - w["end"] > 1.0
        if end_punct or long_gap or nxt is None:
            sents.append(cur)
            cur = []
    merged = []
    for idx in sents:
        if merged and re.match(r"^(step|number|tip|part|rule)\s+\w+[.:,]?$", sentence_text(words, merged[-1]).strip(),
                               re.I) and words[idx[0]]["start"] - words[merged[-1][-1]]["end"] < 1.5:
            merged[-1] = merged[-1] + idx
        else:
            merged.append(idx)
    return merged


# ---------------------------------------------------------------- removals

def mark_removals(words, sents, filler_level, remove_retakes):
    """Return {word_index: reason}."""
    rm = {}
    n = [norm(w["text"]) for w in words]
    for i, t in enumerate(n):
        if t in FILLERS_ALWAYS:
            rm[i] = "filler"
    if filler_level in ("standard", "strong"):
        # "you know," / "I mean," set off by commas
        for i in range(len(words) - 1):
            pair = f"{n[i]} {n[i + 1]}"
            if pair in ("you know", "i mean") and words[i + 1]["text"].endswith(","):
                if i == 0 or words[i - 1]["text"].endswith((",", ".", "?", "!")) or words[i]["prob"] < 0.6:
                    rm[i] = rm[i + 1] = "filler"
        # warm-up words before the first real content ("Okay, so, um, ...")
        for i, t in enumerate(n):
            if t in DISCOURSE_START and (words[i]["text"].endswith(",") or t in FILLERS_ALWAYS or i in rm):
                rm[i] = "dead start"
            else:
                break
    if filler_level == "strong":
        for i, t in enumerate(n):
            if t in SOFT_FILLERS and words[i]["text"].endswith(",") and (i == 0 or words[i - 1]["text"].endswith(",")):
                rm[i] = "filler"
    if remove_retakes:
        for si in range(len(sents)):
            a = [i for i in sents[si] if i not in rm]
            at = [n[i] for i in a]
            if len(at) < 2:
                continue
            for sj in range(si + 1, min(si + 3, len(sents))):
                b = [i for i in sents[sj] if i not in rm]
                bt = [n[i] for i in b]
                if not bt or words[sents[sj][0]]["start"] - words[sents[si][-1]]["end"] > 12:
                    continue
                complete = words[sents[si][-1]]["text"].endswith((".", "!", "?"))
                ratio = SequenceMatcher(None, at, bt[:len(at) + 2]).ratio()
                restart = (not complete or len(at) <= 3) and len(at) >= 2 and at[:2] == bt[:2]
                if (len(at) >= 3 and ratio >= 0.8) or restart:
                    for i in sents[si]:
                        rm[i] = "retake"
                    break
    return rm


# ---------------------------------------------------------------- cuts

def speech_regions(audio, rate=16000):
    """Speech-only regions from Silero VAD (bundled with faster-whisper). Tells voice apart from
    rustling, handling noise and room tone, which plain silence detection cannot."""
    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps
    except ImportError:
        return None
    ts = get_speech_timestamps(audio, VadOptions(threshold=0.5, min_silence_duration_ms=250, speech_pad_ms=60))
    return [(t["start"] / rate, t["end"] / rate) for t in ts]


def clip_words_to_speech(words, regions, slack=0.05):
    """Whisper often stretches a word across a pause; trim word edges to where speech is heard."""
    if not regions:
        return words
    out = []
    for w in words:
        w = dict(w)
        # Only trim a stretched tail, to the end of the last speech region the word reaches into
        # (Whisper sometimes starts a word early, so its real sound can sit in a later region:
        # never cut that away). Never trim a word's beginning (soft first syllables are easy to lose).
        reach = [(a, b) for a, b in regions if a - 0.15 <= w["start"] < b or w["start"] < a < w["end"] + 0.1]
        if reach:
            home = [r for r in reach if r[0] - 0.15 <= w["start"] < r[1]]
            later = [r for r in reach if r[0] > w["start"]]
            if home and later and home[0][1] - w["start"] < 0.2:
                # the word "starts" in the last instant of the previous phrase: its sound is later
                w["start"] = round(max(w["start"], later[0][0] - 0.03), 3)
                w["end"] = round(max(w["end"], w["start"] + 0.12), 3)
            e = min(w["end"], reach[-1][1] + slack)
            if e - w["start"] >= 0.08:
                w["end"] = round(e, 3)
        out.append(w)
    return out


def _snap_min(env, t, lo, hi, hop=0.01):
    """Move a cut point to the quietest 10 ms within [lo, hi]."""
    a, b = max(int(lo / hop), 0), min(int(hi / hop), len(env) - 1)
    if b <= a:
        return t
    k = a + int(np.argmin(env[a:b + 1]))
    return k * hop


MIN_CUT = 0.35  # removing less than this makes a visible/audible stutter, so it isn't worth a cut


def build_segments(words, rm, cuts_cfg, duration, fps, env=None, keep_regions=()):
    """Kept time ranges in source seconds.

    Editing rules that keep speech natural:
    - between sentences, pauses longer than max_pause are shortened to a breath (sentence_pause)
    - inside a sentence, only clearly long pauses (> mid_pause) are shortened, to word_pause
    - the kept pause is split ~60/40 around the cut so the end of one word and the run-up to the
      next both survive
    - removed fillers/retakes are cut out with the same breathing room
    """
    pre, post = 0.06, 0.09
    kept = [i for i in range(len(words)) if i not in rm]
    if not kept:
        return [{"start": 0.0, "end": duration}]
    max_pause = cuts_cfg["max_pause"]
    mid_pause = max(cuts_cfg.get("mid_pause", 0.0), max_pause * 1.8, 0.55)
    lead = {kept[0]: pre}
    ivs = []
    for k, i in enumerate(kept):
        w = words[i]
        e = w["end"] + post
        if k + 1 < len(kept):
            j = kept[k + 1]
            nxt = words[j]
            gap = nxt["start"] - w["end"]
            contiguous = (j == i + 1)
            sentence_end = w["text"].endswith((".", "!", "?"))
            limit = max_pause if sentence_end else mid_pause
            if contiguous and gap <= limit:
                e = nxt["start"] - pre  # keep the natural pause, it will merge
                lead[j] = pre
            else:
                breath = cuts_cfg["sentence_pause"] if sentence_end else cuts_cfg["word_pause"]
                breath = min(breath, max(gap, 0))
                e = w["end"] + max(post, breath * 0.6)
                lead[j] = max(pre, breath * 0.4)
        ivs.append([max(0.0, w["start"] - lead.get(i, pre)), min(duration, e)])
    for s, e in keep_regions:  # audible audio without transcript: keep it, never cut blind
        ivs.append([max(0.0, s - 0.05), min(duration, e + 0.05)])
    ivs.sort()
    merged = [ivs[0]]
    for s, e in ivs[1:]:
        if s <= merged[-1][1] + MIN_CUT:  # tiny cuts stutter: keep the moment instead
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    frame = 1.0 / fps
    out = []
    for s, e in merged:
        if env is not None:
            s = _snap_min(env, s, s - 0.04, s + 0.01)
            e = _snap_min(env, e, e - 0.01, e + 0.05)
        s = round(round(s / frame) * frame, 4)
        e = round(round(e / frame) * frame, 4)
        if e - s >= 3 * frame:
            out.append({"start": s, "end": min(e, duration)})
    return out


def assign_zooms(segments, zoom_cfg, emphasis_ranges):
    """Alternate punch-ins on jump cuts so they look intentional; slow push on emphasis moments."""
    p, every = zoom_cfg["punch_in"], max(1, zoom_cfg["punch_every"])
    level, cut_no = 1.0, 0
    for k, seg in enumerate(segments):
        if k > 0:
            cut_no += 1
            if cut_no % every == 0 and p > 1.001:
                level = p if level == 1.0 else 1.0
        seg["zoom"] = round(level, 3)
        seg["push"] = 0.0
        dur = seg["end"] - seg["start"]
        if zoom_cfg["emphasis_push"] > 0 and dur > 1.2:
            for s, e in emphasis_ranges:
                if s < seg["end"] and e > seg["start"]:
                    seg["push"] = zoom_cfg["emphasis_push"]
                    break
    return segments


class Timeline:
    """Maps source time to edited (output) time."""

    def __init__(self, segments):
        self.segs = segments
        self.offsets = []
        acc = 0.0
        for s in segments:
            self.offsets.append(acc)
            acc += s["end"] - s["start"]
        self.duration = acc

    def to_out(self, t, clamp=True):
        for s, off in zip(self.segs, self.offsets):
            if s["start"] <= t <= s["end"]:
                return off + t - s["start"]
        if not clamp:
            return None
        # t was cut: map it to where the next kept moment (in original time) lands
        later = [(s["start"], off) for s, off in zip(self.segs, self.offsets) if s["start"] > t]
        return min(later)[1] if later else self.duration


def hook_first(segments, hook, fps):
    """Cold open: move the hook line to the very start (classic creator edit). Idempotent."""
    if not hook or (segments and segments[0].get("hook")) or hook["source_start"] < 3.0:
        return segments
    frame = 1.0 / fps
    hs, he = hook["source_start"] - 0.06, hook["source_end"] + 0.12
    snap = lambda t: round(round(t / frame) * frame, 4)
    pieces, rest = [], []
    for s in segments:
        if s["end"] <= hs or s["start"] >= he:
            rest.append(s)
            continue
        a, b = max(s["start"], hs), min(s["end"], he)
        pieces.append(dict(s, start=snap(a), end=snap(b), hook=True))
        if s["start"] < snap(a) - 3 * frame:
            rest.append(dict(s, end=snap(a)))
        if s["end"] > snap(b) + 3 * frame:
            rest.append(dict(s, start=snap(b)))
    if not pieces:
        return segments
    rest.sort(key=lambda s: s["start"])
    return pieces + rest


# ---------------------------------------------------------------- analysis

def keywords(words, top=8):
    c = Counter()
    for w in words:
        t = norm(w["text"]).strip("'")
        if len(t) > 2 and t not in STOP and not t.isdigit():
            c[t] += 1
    return [k for k, _ in c.most_common(top)]


def sentence_text(words, idx):
    return " ".join(words[i]["text"] for i in idx).strip()


def clean_line(text: str) -> str:
    t = re.sub(r"\b(um|uh|ah|er|erm|hmm)\b,?\s*", "", text, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" ,")
    return t[:1].upper() + t[1:] if t else t


def score_hook(text, position_frac):
    t = text.lower()
    words = t.split()
    s = 0.0
    s += 2.0 if "?" in text else 0
    s += 1.5 if re.search(r"\d|\$|%|half|double", t) else 0
    s += 1.0 * sum(1 for w in words if norm(w) in EMPHASIS)
    s += 1.0 if re.search(r"\byou\b|\byour\b", t) else 0
    s += 1.5 if re.search(r"here's|most people|nobody|stop|secret|i found|this is why|the reason", t) else 0
    s += 1.0 if 5 <= len(words) <= 16 else -1.0
    s -= 1.5 if re.search(r"follow|subscribe|link in bio|comment", t) else 0
    s += 1.0 * (1 - position_frac)  # earlier lines make better openers
    return s


# ---------------------------------------------------------------- graphics

def _span(words, idx, tl):
    return tl.to_out(words[idx[0]]["start"]), tl.to_out(words[idx[-1]]["end"])


def _trim_words(text, n=6):
    ws = [w for w in re.sub(r"[.!?]+$", "", text).split()]
    while ws and norm(ws[0]) in STOP | {"and", "so"}:
        ws.pop(0)
    while ws and norm(ws[-1]) in STOP:
        ws.pop()
    return " ".join(ws[:n]).strip(" ,")


def _cap(s):
    return s[:1].upper() + s[1:] if s else s


def asset_index():
    """Tokenized names of user-provided assets, by folder."""
    idx = []
    for folder, kind in [("b-roll", "broll"), ("screenshots", "screenshot"), ("product-images", "product_image")]:
        for p in sorted((ASSETS / folder).glob("*")):
            ext = p.suffix.lower()
            if ext not in IMAGE_EXTS | VIDEO_EXTS:
                continue
            toks = [t for t in re.split(r"[^a-z0-9]+", p.stem.lower()) if len(t) >= 3 and t not in STOP]
            idx.append({"path": str(p.relative_to(ASSETS.parent)), "kind": kind, "tokens": toks,
                        "is_video": ext in VIDEO_EXTS})
    return idx


def detect_graphics(words, rm, sents, tl, preset, brand, hook, total, top_shared=False):
    enabled = set(preset["graphics"]["enabled"])
    cues = []
    kept_sents = []
    for idx in sents:
        k = [i for i in idx if i not in rm]
        if k:
            kept_sents.append(k)

    def add(kind, start, end, props, priority, zone="middle", verify=False, said=""):
        if kind not in enabled and not kind.startswith("_"):
            return
        start = max(0.0, start)
        end = min(total, max(end, start + 1.6))
        cues.append({"type": kind, "start": round(start, 2), "end": round(end, 2), "zone": zone, "props": props,
                     "priority": priority, "needs_verification": verify, "said": said})

    # Headline at the start
    if hook and total > 8:
        add("hook_title", 0.0, min(2.8, total), {"text": hook["title"]}, 9, zone="top")

    # Lower third with the creator's name
    if brand.get("show_lower_third") and brand.get("name") and total > 20:
        sub = brand.get("tagline") or brand.get("handle") or ""
        add("lower_third", 3.2, 6.4, {"name": brand["name"], "subtitle": sub}, 5)

    product_names = []
    step_total = 0
    for k in kept_sents:
        text = sentence_text(words, k)
        low = text.lower()
        s0, s1 = _span(words, k, tl)
        # Product names: "it's called X" / "this is the X"
        m = re.search(r"(?:called|named|this is the|it's the|meet the)\s+((?:[A-Z][\w\-]*\s?){1,3})", text)
        if m:
            name = m.group(1).strip(" .,")
            product_names.append(name)
            add("product", s0 + 0.2, s1 + 1.0, {"name": name, "image": None}, 8, verify=True, said=text)
        # Prices
        for i in k:
            t = words[i]["text"]
            nt = norm(t)
            amount = None
            if re.match(r"^\$\d", t):
                amount = re.sub(r"[^\d$.,]", "", t).rstrip(".,")
            elif nt.isdigit() and i + 1 < len(words) and norm(words[i + 1]["text"]) in ("dollars", "dollar", "bucks"):
                amount = f"${nt}"
            elif nt == "zero" and i + 1 < len(words) and norm(words[i + 1]["text"]) in ("dollars", "dollar"):
                amount = "$0"
            elif nt == "free" and re.search(r"(for|it's|is|totally|completely) free\b", low):
                amount = "Free"
            if amount:
                tail = " ".join(norm(words[j]["text"]) for j in range(i + 1, min(i + 4, len(words))))
                per = "/year" if re.search(r"\b(a|per) year|annually", tail) else "/month" if re.search(
                    r"\b(a|per) month|monthly", tail) else ""
                label = ""
                pm = re.search(r"(?:the\s+)?([\w\s]{3,30}?)\s+(?:is|costs|was|for)\s", text, re.I)
                if pm and not re.match(r"(it|it's|this|that)$", pm.group(1).strip(), re.I):
                    label = _cap(_trim_words(pm.group(1), 4))
                elif product_names:
                    label = product_names[-1]
                t0 = tl.to_out(words[i]["start"])
                add("price", t0 - 0.1, t0 + 2.6, {"amount": amount, "per": per, "label": label}, 9, verify=True,
                    said=text)
                break
        # Steps
        sm = re.match(r"^(?:step\s+(\w+)|(first|second|third|fourth|fifth)(?:ly)?\b|number\s+(\w+))[,.:]?\s*(.*)",
                      clean_line(text), re.I)
        if sm:
            raw = (sm.group(1) or sm.group(2) or sm.group(3)).lower().strip(".,")
            num = int(raw) if raw.isdigit() else NUM_WORDS.get(raw)
            body = _cap(_trim_words(sm.group(4), 6))
            if num and body:
                step_total = max(step_total, num)
                add("steps", s0, max(s1 + 0.4, s0 + 2.2), {"number": num, "text": body, "total": None}, 8, said=text)
        # Percentages / statistics
        pm = re.search(r"(\d[\d,.]*)\s?(%|percent)", text)
        if pm:
            value = pm.group(1) + "%"
            after = text[pm.end():]
            before = text[:pm.start()]
            after_words = re.sub(r"[.!?,]+$", "", after).split()
            label = " ".join(after_words[:7]) if len(after_words) >= 2 else _trim_words(before, 6)
            add("stat", s0 + 0.2, s1 + 0.8, {"value": value, "label": label}, 7, verify=True, said=text)
        # Comparisons
        cm = re.search(r"(\w+(?:\s\w+)?)\s+(?:vs\.?|versus|compared to|instead of)\s+(\w+(?:\s\w+)?)", text, re.I)
        if cm:
            add("comparison", s0, s1 + 0.6, {"left": _cap(cm.group(1)), "right": _cap(cm.group(2))}, 6, said=text)
        # Pros / cons
        pc = re.match(r"^(pro|con|downside|upside|the good|the bad)[\w\s]*?[,:]\s*(.*)", clean_line(text), re.I)
        if pc:
            good = pc.group(1).lower() in ("pro", "upside", "the good")
            add("checklist", s0, s1 + 0.6, {"items": [{"text": _cap(_trim_words(pc.group(2), 6)), "ok": good}]}, 6,
                said=text)
        # Call to action
        if re.search(r"\b(follow|subscribe|link in (my )?bio|comment below|save this)\b", low) and s0 > total * 0.6:
            add("cta", s0, min(total, s1 + 1.2), {"text": _cap(_trim_words(clean_line(text), 5))}, 6, said=text)
    for c in cues:
        if c["type"] == "steps":
            c["props"]["total"] = step_total
    for prod in [c for c in cues if c["type"] == "product"]:
        for pr in [c for c in cues if c["type"] == "price"]:
            if abs(pr["start"] - prod["start"]) < 3.5 and "price" not in prod["props"]:
                prod["props"].update(price=pr["props"]["amount"], per=pr["props"]["per"])
                prod["end"] = max(prod["end"], pr["end"])
                prod["said"] = pr["said"]
                cues.remove(pr)
                break

    # Emphasis callouts for punchy lines (only if budget remains)
    emph = []
    for k in kept_sents:
        text = clean_line(sentence_text(words, k))
        hits = [w for w in text.lower().split() if norm(w) in EMPHASIS]
        if hits and len(text.split()) >= 4:
            s0, s1 = _span(words, k, tl)
            phrase = _trim_words(" ".join(text.split()[-4:]), 4)
            if len(phrase.split()) >= 2:
                emph.append((len(hits), s0, s1, phrase, text))
    for n, s0, s1, phrase, text in sorted(emph, reverse=True)[:4]:
        add("callout", s0 + 0.3, s1 + 0.5, {"text": phrase.upper() if len(phrase) < 22 else _cap(phrase)}, 3, said=text)

    # User-provided assets matched by file name to what is said
    for a in asset_index():
        best = None
        for k in kept_sents:
            toks = {norm(words[i]["text"]).strip("'") for i in k}
            score = sum(1 for t in a["tokens"] if t in toks)
            if score and (best is None or score > best[0]):
                best = (score, k)
        if not best:
            continue
        s0, s1 = _span(words, best[1], tl)
        if a["kind"] == "product_image":
            for c in cues:
                if c["type"] == "product" and abs(c["start"] - s0) < 6:
                    c["props"]["image"] = a["path"]
                    break
            else:
                add("product", s0, s1 + 0.8, {"name": "", "image": a["path"]}, 7, said=sentence_text(words, best[1]))
        elif a["kind"] == "screenshot":
            add("screenshot", s0, max(s1, s0 + 3.0), {"src": a["path"], "is_video": a["is_video"], "caption": ""}, 10,
                zone="full", said=sentence_text(words, best[1]))
        else:
            add("broll", s0 + 0.2, min(s0 + 3.2, s1 + 0.5), {"src": a["path"], "is_video": a["is_video"]}, 7,
                zone="full", said=sentence_text(words, best[1]))

    if "progress" in enabled and total > 25:
        add("_progress", 0.0, total, {}, 0, zone="edge")
    return schedule(cues, preset, total, top_shared)


def schedule(cues, preset, total, top_shared=False):
    """Keep the strongest cues, one per zone at a time, within the per-minute budget."""
    budget = max(2, int(round(preset["graphics"]["per_minute"] * max(total, 30) / 60)))
    chosen = []
    for c in sorted(cues, key=lambda c: (-c["priority"], c["start"])):
        if c["type"] == "_progress":
            chosen.append(c)
            continue
        used = len([x for x in chosen if x["type"] != "_progress"])
        # spoken facts (steps, prices, products) always fit; stats/B-roll get extra room; decoration obeys the budget
        limit = budget if c["priority"] < 7 else budget * 2 if c["priority"] < 8 else 10 ** 6
        if used >= limit:
            continue
        clash = False
        for x in chosen:
            same_zone = x["zone"] == c["zone"] or "full" in (x["zone"], c["zone"]) or \
                (top_shared and {x["zone"], c["zone"]} == {"top", "middle"})
            if x["type"] != "_progress" and same_zone and c["start"] < x["end"] + 0.5 and x["start"] < c["end"] + 0.5:
                if c["type"] == x["type"] == "steps":
                    continue
                # hand off: the earlier graphic ends as the next one starts (if it still gets >= 1.65s)
                if x["start"] < c["start"] and c["start"] - x["start"] >= 1.8 and x["type"] != "hook_title":
                    x["end"] = round(c["start"] - 0.15, 2)
                    continue
                if c["start"] < x["start"] and x["start"] - c["start"] >= 1.8 and c["type"] != "hook_title":
                    c["end"] = round(x["start"] - 0.15, 2)
                    continue
                clash = True
                break
        if not clash:
            chosen.append(c)
    chosen.sort(key=lambda c: c["start"])
    # consecutive step cards: end each when the next begins
    steps = [c for c in chosen if c["type"] == "steps"]
    for a, b in zip(steps, steps[1:]):
        a["end"] = min(a["end"], b["start"] - 0.05)
    chosen_ids = {id(c) for c in chosen}
    outline = sorted({(c["props"]["number"], c["props"]["text"]) for c in cues if c["type"] == "steps"})
    for n, c in enumerate(chosen, 1):
        c["id"] = f"g{n:02d}"
        c["start"], c["end"] = round(c["start"], 2), round(c["end"], 2)
        if c["type"] == "_progress":
            c["type"] = "progress"
        c.pop("priority", None)
        c["enabled"] = True
    schedule.outline = [{"number": n, "text": t} for n, t in outline]  # every spoken step, even without a card
    return chosen


# ---------------------------------------------------------------- hook

def pick_hook(words, rm, sents, total_src):
    best, cands = None, []
    for idx in sents:
        k = [i for i in idx if i not in rm]
        if not k:
            continue
        text = clean_line(sentence_text(words, k))
        if len(text.split()) < 3:
            continue
        sc = score_hook(text, words[k[0]]["start"] / max(total_src, 1))
        cands.append((sc, text, words[k[0]]["start"], words[k[-1]]["end"]))
    if not cands:
        return None
    cands.sort(reverse=True)
    sc, text, s, e = cands[0]
    title = re.sub(r"[.!]+$", "", text)
    if len(title.split()) > 13:
        ws = title.split()[:9]
        while ws and norm(ws[-1]) in STOP:
            ws.pop()
        title = " ".join(ws)
    best = {"text": text, "title": title, "source_start": round(s, 2), "source_end": round(e, 2),
            "score": round(sc, 2), "move_to_front": False,
            "alternatives": [c[1] for c in cands[1:4]]}
    return best
