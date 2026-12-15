"""Face detection, reframing and on-screen zones (safe areas for captions and graphics)."""
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from .common import PRESETS, log, read_json, warn

DEFAULT_FACE_V = [0.30, 0.16, 0.70, 0.47]   # typical talking-head face box (normalized) if none detected
DEFAULT_FACE_H = [0.38, 0.14, 0.62, 0.55]


def detect_face(video: Path, duration: float, samples=14):
    """Median face box in normalized source coordinates, or None. Uses OpenCV's bundled Haar model (offline)."""
    try:
        import cv2
    except ImportError:
        warn("OpenCV not installed; assuming a typical face position (run: python studio.py setup)")
        return None
    casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    boxes = []
    with tempfile.TemporaryDirectory() as td:
        for k in range(samples):
            t = duration * (k + 0.5) / samples
            out = Path(td) / f"f{k}.jpg"
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                            "-vf", "scale=640:-2", "-y", str(out)], capture_output=True)
            img = cv2.imread(str(out))
            if img is None:
                continue
            gray = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
            h, w = gray.shape
            faces = casc.detectMultiScale(gray, 1.1, 6, minSize=(int(min(w, h) * 0.10),) * 2)
            if len(faces):
                x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
                boxes.append([x / w, y / h, (x + fw) / w, (y + fh) / h])
    if len(boxes) < max(2, samples // 5):
        return None
    b = np.median(np.array(boxes), axis=0)
    # Haar boxes are tight; pad for hair and chin.
    pw, ph = (b[2] - b[0]) * 0.18, (b[3] - b[1]) * 0.25
    return [round(float(v), 4) for v in [max(0, b[0] - pw), max(0, b[1] - ph * 1.2), min(1, b[2] + pw), min(1, b[3] + ph)]]


def reframe(src_w, src_h, out_w, out_h, face):
    """How to map the source frame into the output frame."""
    src_ar, out_ar = src_w / src_h, out_w / out_h
    if abs(src_ar - out_ar) < 0.02:
        return {"mode": "scale"}
    if src_ar > out_ar:  # e.g. horizontal footage -> vertical export: crop around the face
        crop_w = src_h * out_ar
        cx = ((face[0] + face[2]) / 2) if face else 0.5
        x0 = min(max(cx * src_w - crop_w / 2, 0), src_w - crop_w)
        return {"mode": "crop", "x": round(x0 / src_w, 4), "w": round(crop_w / src_w, 4)}
    return {"mode": "blurfill"}  # vertical footage -> horizontal export: blurred background fill


def face_in_output(face, rf, src_w, src_h, out_w, out_h, max_zoom):
    """Face box in output pixels, grown by the largest punch-in zoom."""
    vertical = out_h > out_w
    if face is None:
        face = DEFAULT_FACE_V if src_h >= src_w else DEFAULT_FACE_H
    x0, y0, x1, y1 = face
    if rf["mode"] == "crop":
        x0, x1 = (x0 - rf["x"]) / rf["w"], (x1 - rf["x"]) / rf["w"]
    elif rf["mode"] == "blurfill":
        scale_w = (src_w / src_h * out_h) / out_w
        off = (1 - scale_w) / 2
        x0, x1 = off + x0 * scale_w, off + x1 * scale_w
    box = np.array([x0 * out_w, y0 * out_h, x1 * out_w, y1 * out_h])
    cx, cy = out_w / 2, out_h / 2
    box = np.array([cx + (box[0] - cx) * max_zoom, cy + (box[1] - cy) * max_zoom,
                    cx + (box[2] - cx) * max_zoom, cy + (box[3] - cy) * max_zoom])
    box = np.clip(box, [0, 0, 0, 0], [out_w, out_h, out_w, out_h])
    return [int(v) for v in box], vertical


def compute_zones(out_w, out_h, platform, face_box, caption_y, caption_size):
    """Rectangles (x, y, w, h) for captions and graphics that respect platform safe zones and the face."""
    plat = read_json(PRESETS / "platforms.json")[platform]
    s = plat["safe"]
    safe = {"x": s["left"], "y": s["top"], "w": out_w - s["left"] - s["right"], "h": out_h - s["top"] - s["bottom"]}
    fx0, fy0, fx1, fy1 = face_box
    line_h = int(caption_size * 1.25)
    vertical = out_h > out_w
    # Captions: anchored by their bottom edge, at most two lines tall.
    cap_bottom = min(int(out_h * caption_y + line_h * 0.9), out_h - s["bottom"] - 10)
    if vertical and cap_bottom - 2 * line_h < fy1 + 10:
        # face sits low: push captions down as far as the safe zone allows, then flag
        cap_bottom = out_h - s["bottom"] - 10
    cap_top = cap_bottom - 2 * line_h
    captions = {"x": s["left"] + 10, "y": cap_top, "w": out_w - s["left"] - s["right"] - 20, "h": cap_bottom - cap_top,
                "bottom": cap_bottom}
    zones = {"safe": safe, "captions": captions, "face": {"x": fx0, "y": fy0, "w": fx1 - fx0, "h": fy1 - fy0},
             "full": {"x": 0, "y": 0, "w": out_w, "h": out_h}}
    if vertical:
        mid_top = max(fy1 + 24, s["top"])
        mid_bot = cap_top - 20
        top_h = fy0 - 20 - s["top"]
        zones["top"] = {"x": safe["x"], "y": s["top"], "w": safe["w"], "h": max(top_h, 0)}
        zones["middle"] = {"x": safe["x"], "y": mid_top, "w": safe["w"], "h": max(mid_bot - mid_top, 0)}
        if zones["middle"]["h"] < 240:
            warn("Little room between face and captions; graphics will be compact.")
        if zones["top"]["h"] < 150:
            zones["top"] = dict(zones["middle"])  # forehead area too small: headline goes in the middle zone
            zones["top"]["shared_with_middle"] = True
    else:
        face_cx = (fx0 + fx1) / 2
        if face_cx < out_w / 2:  # panel on the side away from the face, never overlapping it
            px = max(int(fx1 + 30), out_w - s["right"] - int(out_w * 0.36))
            panel_w = out_w - s["right"] - px
        else:
            px = s["left"]
            panel_w = min(int(out_w * 0.36), int(fx0 - 30 - px))
        if panel_w < out_w * 0.22:
            warn("Face is centred in a wide frame; side graphics will be narrow.")
            panel_w = max(panel_w, int(out_w * 0.22))
        zones["middle"] = {"x": px, "y": s["top"] + 40, "w": panel_w, "h": cap_top - s["top"] - 80}
        zones["top"] = {"x": px, "y": s["top"], "w": panel_w, "h": 200}
    log(f"Layout: face y {fy0}-{fy1}px, graphics zone y {zones['middle']['y']}-"
        f"{zones['middle']['y'] + zones['middle']['h']}px, captions y {cap_top}-{cap_bottom}px")
    return zones
