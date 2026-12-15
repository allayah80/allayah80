"""Local Whisper transcription with word timestamps (faster-whisper, falling back to openai-whisper)."""
import hashlib
import os
import re
from pathlib import Path

import numpy as np

from .common import TRANSCRIPTS, decode_audio, energy_envelope, log, read_json, warn, write_json

# Nudges Whisper to keep disfluencies so the editor can find and cut them.
FILLER_PROMPT = "Umm, let me think like, hmm... Okay, uh, here's what I'm, like, thinking."
DEFAULT_MODEL = os.environ.get("STUDIO_WHISPER_MODEL", "small.en")


def file_hash(path: Path) -> str:
    h = hashlib.sha1()
    st = path.stat()
    h.update(f"{st.st_size}-{int(st.st_mtime)}".encode())
    with open(path, "rb") as f:
        h.update(f.read(1 << 20))
    return h.hexdigest()[:12]


def _merge_tokens(words):
    """Join tokens Whisper splits off ('40' '%', '$1' '.49', "'s") into the previous word."""
    out = []
    for w in words:
        t = w["text"].strip()
        if not t:
            continue
        if out and (re.match(r"^[%.,!?;:']", t) and not re.match(r"^\.\.\.", t) or re.match(r"^'(s|re|ll|ve|d|m|t)\b", t)):
            prev = out[-1]
            prev["text"] += t
            prev["end"] = max(prev["end"], w["end"])
            prev["prob"] = min(prev["prob"], w["prob"])
            continue
        w["text"] = t
        out.append(w)
    return out


def _refine_with_energy(words, env, hop=0.01):
    """Fix zero-length / overlapping word times using the audio energy envelope."""
    n = len(env)
    for i, w in enumerate(words):
        if w["end"] < w["start"]:
            w["end"] = w["start"]
        if w["end"] - w["start"] < 0.06:
            # grow into neighbouring audible audio, bounded by neighbours
            lo = words[i - 1]["end"] if i else 0
            hi = words[i + 1]["start"] if i + 1 < len(words) else n * hop
            s, e = int(w["start"] / hop), int(w["end"] / hop)
            thr = np.percentile(env, 60) - 6
            while s > int(lo / hop) + 1 and s > 0 and env[s - 1] > thr and (w["end"] - (s - 1) * hop) < 0.6:
                s -= 1
            while e < min(int(hi / hop) - 1, n - 1) and env[e] > thr and (e * hop - w["start"]) < 0.6:
                e += 1
            w["start"], w["end"] = round(s * hop, 3), round(max(e * hop, s * hop + 0.08), 3)
    for i in range(1, len(words)):
        if words[i]["start"] < words[i - 1]["end"]:
            mid = (words[i]["start"] + words[i - 1]["end"]) / 2
            words[i - 1]["end"] = round(mid, 3)
            words[i]["start"] = round(mid, 3)
    return words


def _speech_regions(env, hop=0.01, min_len=0.6):
    """Regions that clearly contain sound (used to detect words Whisper missed)."""
    floor = np.percentile(env, 15)
    thr = max(floor + 18, np.percentile(env, 50) - 4)
    on = env > thr
    regions, start = [], None
    for i, v in enumerate(on):
        if v and start is None:
            start = i
        elif not v and start is not None:
            if (i - start) * hop >= min_len:
                regions.append((start * hop, i * hop))
            start = None
    if start is not None and (len(on) - start) * hop >= min_len:
        regions.append((start * hop, len(on) * hop))
    return regions


def _run_whisper(audio: np.ndarray, model_name: str):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        WhisperModel = None
    if WhisperModel is not None:
        log(f"Transcribing locally with faster-whisper ({model_name}) ...")
        model = WhisperModel(model_name, device="auto", compute_type="int8")
        segs, info = model.transcribe(
            audio, word_timestamps=True, initial_prompt=FILLER_PROMPT, vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=700, speech_pad_ms=300),
            condition_on_previous_text=False, beam_size=5,
            language="en" if model_name.endswith(".en") else None)
        words, segments = [], []
        for s in segs:
            segments.append({"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip()})
            for w in s.words or []:
                words.append({"text": w.word, "start": round(w.start, 3), "end": round(w.end, 3),
                              "prob": round(w.probability, 3)})
        return words, segments, info.language
    try:
        import whisper
    except ImportError:
        raise SystemExit("No local Whisper found. Run: python studio.py setup")
    log(f"Transcribing locally with openai-whisper ({model_name}) ...")
    m = whisper.load_model(model_name)
    r = m.transcribe(audio, word_timestamps=True, initial_prompt=FILLER_PROMPT, condition_on_previous_text=False)
    words, segments = [], []
    for s in r["segments"]:
        segments.append({"start": s["start"], "end": s["end"], "text": s["text"].strip()})
        for w in s.get("words", []):
            words.append({"text": w["word"], "start": w["start"], "end": w["end"], "prob": w.get("probability", 1)})
    return words, segments, r.get("language", "en")


def transcribe(video: Path, slug: str, force=False, model_name=None) -> dict:
    """Return the transcript dict, reusing transcripts/<slug>.json if it matches this file.

    The saved JSON is meant to be editable: fix a word's "text" and re-render, and the
    captions follow (timings are kept).
    """
    model_name = model_name or DEFAULT_MODEL
    out = TRANSCRIPTS / f"{slug}.json"
    fh = file_hash(video)
    cached = read_json(out)
    if cached and cached.get("source_hash") == fh and not force:
        log(f"Using saved transcript {out.relative_to(out.parents[1])} (edit it to fix words)")
        return cached
    audio = decode_audio(video)
    if len(audio) == 0:
        raise SystemExit("The video has no audible audio track to transcribe.")
    words, segments, lang = _run_whisper(audio, model_name)
    env = energy_envelope(audio)
    words = _refine_with_energy(_merge_tokens(words), env)
    # Flag audible stretches with no words (possible missed speech).
    gaps = []
    for s, e in _speech_regions(env):
        covered = sum(max(0, min(e, w["end"]) - max(s, w["start"])) for w in words)
        if covered < 0.25 * (e - s) and e - s > 0.8:
            gaps.append({"start": round(s, 2), "end": round(e, 2)})
    data = {
        "source": str(video), "source_hash": fh, "model": model_name, "language": lang,
        "duration": round(len(audio) / 16000, 3),
        "_help": "Fix any misheard word by editing its 'text'. Do not change times unless you mean to.",
        "untranscribed_audio": gaps,
        "segments": segments,
        "words": [dict(i=i, **w) for i, w in enumerate(words)],
    }
    write_json(out, data)
    (TRANSCRIPTS / f"{slug}.txt").write_text(" ".join(s["text"] for s in segments) + "\n", encoding="utf-8")
    log(f"{len(words)} words transcribed -> transcripts/{slug}.json")
    if gaps:
        warn(f"{len(gaps)} audible stretch(es) have no transcript words: " +
             ", ".join(f"{g['start']}-{g['end']}s" for g in gaps[:5]) + " (kept, flagged for review)")
    return data
