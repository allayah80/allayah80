"""Load presets, apply editing intensity, and recommend a preset from a transcript."""
import copy
import re
from collections import Counter

from .common import PRESETS, read_json

INTENSITIES = ["minimal", "balanced", "high"]
ALIASES = {"high-engagement": "high", "high_engagement": "high", "engaging": "high", "low": "minimal", "default": "balanced"}


def list_presets():
    out = []
    for p in sorted(PRESETS.glob("*.json")):
        d = read_json(p)
        if isinstance(d, dict) and "captions" in d:
            out.append(d)
    return out


def normalize_intensity(name: str) -> str:
    name = (name or "balanced").lower()
    name = ALIASES.get(name, name)
    if name not in INTENSITIES:
        raise SystemExit(f"Unknown intensity '{name}'. Use one of: minimal, balanced, high")
    return name


def load_preset(preset_id: str, intensity: str = "balanced") -> dict:
    path = PRESETS / f"{preset_id}.json"
    if not path.exists():
        ids = ", ".join(p["id"] for p in list_presets())
        raise SystemExit(f"Unknown preset '{preset_id}'. Available: {ids}")
    p = copy.deepcopy(read_json(path))
    it = read_json(PRESETS / "intensity.json")[normalize_intensity(intensity)]
    c, z, g = p["cuts"], p["zoom"], p["graphics"]
    c["max_pause"] = round(c["max_pause"] * it["max_pause_mult"], 3)
    if it.get("filler_level"):
        # minimal can only soften, high can only strengthen
        order = ["light", "standard", "strong"]
        cur, new = order.index(c["filler_level"]), order.index(it["filler_level"])
        c["filler_level"] = order[min(cur, new) if it["filler_level"] == "light" else max(cur, new)]
    z["punch_in"] = round(1 + (z["punch_in"] - 1) * it["punch_in_scale"], 3)
    z["punch_every"] = max(1, z["punch_every"] + it["punch_every_add"])
    z["emphasis_push"] = round(z["emphasis_push"] * it["emphasis_mult"], 3)
    g["per_minute"] = round(g["per_minute"] * it["per_minute_mult"], 1)
    g["enabled"] = [x for x in g["enabled"] if x not in it.get("drop_graphics", [])]
    if it.get("caption_animation"):
        p["captions"]["animation"] = it["caption_animation"]
    if it.get("caption_highlight"):
        p["captions"]["highlight"] = it["caption_highlight"]
    p["intensity"] = normalize_intensity(intensity)
    brand = read_json(PRESETS / "brand.json", {})
    if brand.get("override_accent") and brand.get("accent"):
        p["theme"]["accent"] = brand["accent"]
    return p


def recommend_preset(text: str):
    """Score each preset by keyword hits; returns (preset_id, reason, scores)."""
    words = re.findall(r"[a-z0-9$%']+", text.lower())
    counts = Counter(words)
    has_price = bool(re.search(r"\$\s?\d|\b\d+\s?dollars?\b", text.lower()))
    scores = {}
    for p in list_presets():
        s = sum(counts[k] for k in p["keywords"])
        if has_price and p["id"] in ("product-review", "shopping-finds"):
            s += 2
        scores[p["id"]] = s
    best = max(scores, key=lambda k: (scores[k], k == "professional-educational"))
    if scores[best] == 0:
        best = "professional-educational"
        reason = "No strong topic signals in the transcript, so the neutral educational style was chosen."
    else:
        hits = [k for k in read_json(PRESETS / f"{best}.json")["keywords"] if counts[k]]
        reason = f"Transcript mentions {', '.join(hits[:6])}" + (" and a price" if has_price else "")
    return best, reason, scores
