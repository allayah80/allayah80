"""Shared paths, logging, and ffmpeg/ffprobe helpers."""
import json
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "input"
ASSETS = ROOT / "assets"
FONTS = ASSETS / "fonts"
PRESETS = ROOT / "presets"
TEMPLATES = ROOT / "templates"
PREVIEWS = ROOT / "previews"
OUTPUT = ROOT / "output"
TRANSCRIPTS = ROOT / "transcripts"
PROJECTS = ROOT / "projects"
REMOTION = ROOT / "remotion"

VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def log(msg: str):
    print(f"  {msg}", flush=True)


def step(msg: str):
    print(f"\n==> {msg}", flush=True)


def warn(msg: str):
    print(f"  ! {msg}", flush=True)


def run(cmd, quiet=True, check=True, **kw):
    """Run a command; on failure print its stderr tail and raise."""
    cmd = [str(c) for c in cmd]
    if cmd[0] == "ffmpeg" and quiet:
        cmd[1:1] = ["-hide_banner", "-loglevel", "error", "-nostdin"]
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if check and r.returncode != 0:
        tail = (r.stderr or r.stdout or "")[-3000:]
        raise RuntimeError(f"Command failed ({r.returncode}): {' '.join(cmd[:6])} ...\n{tail}")
    return r


def have(tool: str) -> bool:
    return shutil.which(tool) is not None


def read_json(p: Path, default=None):
    p = Path(p)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def write_json(p: Path, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def probe(path: Path) -> dict:
    """Return the facts about a video the pipeline needs."""
    r = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path])
    info = json.loads(r.stdout)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    if v is None:
        raise RuntimeError(f"{path} has no video stream")
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    if "rotate" in v.get("tags", {}):
        rot = int(v["tags"]["rotate"])
    w, h = int(v["width"]), int(v["height"])
    if abs(rot) % 180 == 90:
        w, h = h, w
    fps = Fraction(v.get("avg_frame_rate") or v.get("r_frame_rate") or "30/1")
    if fps <= 0 or fps > 240:
        fps = Fraction(v.get("r_frame_rate", "30/1"))
    return {
        "path": str(path),
        "width": w,
        "height": h,
        "rotation": rot,
        "fps": float(fps),
        "fps_fraction": f"{fps.numerator}/{fps.denominator}",
        "duration": float(info["format"].get("duration") or v.get("duration") or 0),
        "video_codec": v.get("codec_name"),
        "pix_fmt": v.get("pix_fmt"),
        "has_audio": a is not None,
        "audio_codec": a.get("codec_name") if a else None,
        "audio_rate": int(a.get("sample_rate", 48000)) if a else None,
        "color_transfer": v.get("color_transfer"),
        "bitrate": int(info["format"].get("bit_rate") or 0),
    }


def output_fps(src_fps: float) -> str:
    """Keep the source frame rate where practical (snap near-standard rates, cap at 60)."""
    stds = [(23.976, "24000/1001"), (24, "24"), (25, "25"), (29.97, "30000/1001"), (30, "30"),
            (50, "50"), (59.94, "60000/1001"), (60, "60")]
    std, frac = min(stds, key=lambda s: abs(src_fps - s[0]))
    if abs(src_fps - std) < 0.05:
        return frac
    if src_fps > 60:
        return "60"
    return str(max(1, round(src_fps)))  # unusual rate: keep it (rounded)


def fps_value(fps: str) -> float:
    return float(Fraction(fps))


def decode_audio(path: Path, rate=16000) -> np.ndarray:
    """Mono float32 audio via ffmpeg (avoids PyAV version issues)."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", "1", "-ar", str(rate),
                        "-f", "f32le", "-"], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode()[-2000:])
    return np.frombuffer(r.stdout, np.float32).copy()


def energy_envelope(audio: np.ndarray, rate=16000, hop=0.01):
    """RMS envelope in dBFS every `hop` seconds."""
    n = int(rate * hop)
    usable = len(audio) // n * n
    frames = audio[:usable].reshape(-1, n)
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    return 20 * np.log10(rms + 1e-9)


def slugify(name: str) -> str:
    keep = "".join(c.lower() if c.isalnum() else "-" for c in name)
    while "--" in keep:
        keep = keep.replace("--", "-")
    return keep.strip("-")[:60] or "video"


def font_path(weight="Black") -> Path:
    p = FONTS / f"Inter-{weight}.otf"
    return p if p.exists() else FONTS / "Inter-Bold.otf"


def ensure_dirs():
    for d in [INPUT, PREVIEWS, OUTPUT, TRANSCRIPTS, PROJECTS] + [ASSETS / s for s in
              ["b-roll", "product-images", "screenshots", "music", "sound-effects", "fonts", "logos"]]:
        d.mkdir(parents=True, exist_ok=True)


if sys.version_info < (3, 9):
    raise SystemExit("Python 3.9 or newer is required.")
