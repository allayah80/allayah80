#!/usr/bin/env python3
"""Build a synthetic test clip for checking the pipeline.

This is a TEST FIXTURE only. It is never used in a real edit. It makes a video
with a plain placeholder silhouette and local text-to-speech audio that
deliberately contains the things the editor must fix:
filler words, a retake (a sentence said twice), long pauses, a spoken price,
numbered steps and a percentage.

Needs: ffmpeg, Pillow, and `pip install piper-tts` (voice downloads from
Hugging Face on first run).

    python tests/make_test_video.py                 # vertical 1080x1920
    python tests/make_test_video.py --horizontal    # 1920x1080, tests reframing
"""
import argparse
import subprocess
import tempfile
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
VOICE = "en_US-lessac-medium"

# (text, pause_after_seconds). Fillers, a retake and long pauses are deliberate.
SCRIPT = [
    ("Okay so, um, here's the thing.", 0.9),
    ("Most people are editing their videos the hard way.", 1.6),
    ("I found a free app that, uh, cuts my editing time in half.", 0.5),
    ("I found a free app that cuts my editing time in half.", 0.4),
    ("It's called Clip Studio and it costs zero dollars.", 1.2),
    ("The pro version is $49 a year.", 0.8),
    ("Here's how I use it.", 0.4),
    ("Step one, import your clip.", 0.5),
    ("Step two, um, turn on auto captions.", 0.6),
    ("Step three, export in 1080p.", 1.8),
    ("It saved me about 40% of my time last month.", 0.7),
    ("Follow for more editing tips.", 0.3),
]


def ensure_voice(cache: Path) -> Path:
    model = cache / f"{VOICE}.onnx"
    if not model.exists():
        subprocess.run(["python3", "-m", "piper.download_voices", "--download-dir", str(cache), VOICE], check=True)
    return model


def synth(text: str, model: Path, out: Path):
    subprocess.run(["python3", "-m", "piper", "-m", str(model), "-f", str(out), "--", text], check=True,
                   capture_output=True)


def build_audio(tmp: Path, cache: Path) -> Path:
    model = ensure_voice(cache)
    frames, params = [], None
    for i, (text, pause) in enumerate(SCRIPT):
        p = tmp / f"s{i}.wav"
        synth(text, model, p)
        with wave.open(str(p)) as w:
            params = w.getparams()
            frames.append(w.readframes(w.getnframes()))
            frames.append(b"\x00" * int(pause * w.getframerate()) * w.getsampwidth())
    out = tmp / "speech.wav"
    with wave.open(str(out), "wb") as w:
        w.setparams(params)
        w.writeframes(b"\x00" * int(0.6 * params.framerate) * params.sampwidth + b"".join(frames))
    return out


def build_background(w: int, h: int, out: Path):
    """Soft studio-like backdrop with a neutral placeholder silhouette."""
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=(int(58 + 30 * t), int(52 + 20 * t), int(70 + 10 * t)))
    cx = w // 2
    s = min(w, h) / 1080
    head_cy = int(h * (0.36 if h > w else 0.40))
    r = int(150 * s)
    d.ellipse([cx - r, head_cy - int(r * 1.2), cx + r, head_cy + int(r * 1.2)], fill=(196, 160, 140))
    d.rounded_rectangle([cx - int(330 * s), head_cy + int(r * 1.4), cx + int(330 * s), h + 50], radius=int(160 * s),
                        fill=(40, 44, 60))
    img = img.filter(ImageFilter.GaussianBlur(2))
    img.save(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--horizontal", action="store_true")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    w, h = (1920, 1080) if a.horizontal else (1080, 1920)
    out = Path(a.out) if a.out else ROOT / "input" / ("test_horizontal.mp4" if a.horizontal else "test_talking.mp4")
    cache = ROOT / "tests" / ".voices"
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        audio = build_audio(tmp, cache)
        bg = tmp / "bg.png"
        build_background(w, h, bg)
        # Slight slow drift + noise so it behaves like camera footage, slightly dark/flat on purpose.
        vf = (f"scale={int(w*1.04)}:-2,crop={w}:{h}:'(iw-ow)/2+8*sin(t/2)':'(ih-oh)/2+6*cos(t/3)',"
              "noise=alls=6:allf=t,eq=brightness=-0.06:contrast=0.85,format=yuv420p")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", "30", "-i", str(bg),
                        "-i", str(audio), "-vf", vf, "-c:v", "libx264", "-crf", "20", "-preset", "veryfast",
                        "-c:a", "aac", "-b:a", "160k", "-af", "volume=-6dB", "-shortest", str(out)], check=True)
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
