"""Rendering: cut/zoom/grade the base video, clean the audio, add graphics and captions, export."""
import json
import os
import wave
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .common import (FONTS, REMOTION, ROOT, decode_audio, energy_envelope, fps_value, log, run, warn,
                     write_json)


def fg_escape(p) -> str:
    """Escape a path for use inside an ffmpeg filtergraph option."""
    s = str(p).replace("\\", "/")
    return s.replace(":", "\\:").replace("'", "\\'").replace(",", "\\,").replace("[", "\\[").replace("]", "\\]")


# ---------------------------------------------------------------- look analysis

def measure_look(src: Path, duration: float) -> dict:
    """Average brightness and saturation from a handful of frames (0..1)."""
    vals = []
    for k in range(6):
        t = duration * (k + 0.5) / 6
        r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1",
                            "-vf", "scale=320:-2,signalstats,metadata=print:file=-", "-f", "null", "-"],
                           capture_output=True, text=True)
        d = {}
        for line in r.stdout.splitlines():
            if "lavfi.signalstats." in line:
                k_, v = line.split("lavfi.signalstats.")[1].split("=")
                d[k_] = float(v)
        if "YAVG" in d:
            vals.append((d["YAVG"], d.get("SATAVG", 40), d.get("YLOW", 16), d.get("YHIGH", 235)))
    if not vals:
        return {"luma": 0.45, "sat": 0.3, "low": 0.06, "high": 0.92}
    a = np.mean(np.array(vals), axis=0)
    return {"luma": round(a[0] / 255, 3), "sat": round(a[1] / 128, 3), "low": round(a[2] / 255, 3),
            "high": round(a[3] / 255, 3)}


def grade_filter(color_cfg: dict, look: dict) -> str:
    """Gentle, natural correction: fix exposure via gamma, a little contrast/saturation. No skin smoothing."""
    gamma, bright = 1.0, 0.0
    luma = look["luma"]
    if luma < 0.38:
        gamma = min(1.30, 1 + (0.44 - luma) * 1.6)
    elif luma > 0.62:
        gamma = max(0.88, 1 - (luma - 0.58) * 0.8)
    contrast = color_cfg.get("contrast", 1.05)
    if look["high"] - look["low"] < 0.65:  # flat footage gets a touch more contrast
        contrast += 0.04
    sat = color_cfg.get("saturation", 1.05)
    if look["sat"] > 0.45:
        sat = min(sat, 1.0)
    f = [f"eq=contrast={contrast:.3f}:saturation={sat:.3f}:gamma={gamma:.3f}:brightness={bright:.3f}"]
    w = color_cfg.get("warmth", 0)
    if abs(w) > 0.001:
        f.append(f"colorbalance=rm={w:.3f}:bm={-w:.3f}:rh={w / 2:.3f}:bh={-w / 2:.3f}")
    if color_cfg.get("sharpen", 0) > 0:
        f.append(f"unsharp=5:5:{color_cfg['sharpen']:.2f}:5:5:0")
    return ",".join(f)


# ---------------------------------------------------------------- base video

def _reframe_chain(rf, W, H):
    if rf["mode"] == "crop":
        return f"crop=trunc(iw*{rf['w']}/2)*2:ih:iw*{rf['x']}:0,scale={W}:{H}:flags=lanczos"
    if rf["mode"] == "blurfill":
        return (f"split[rfa][rfb];[rfa]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                f"boxblur=40:2,eq=brightness=-0.06[rfbg];[rfb]scale=-2:{H}:flags=lanczos[rffg];"
                f"[rfbg][rffg]overlay=(W-w)/2:0")
    return f"scale={W}:{H}:flags=lanczos"


def _zoom_chain(seg, W, H, anchor, fps, n_frames):
    z, push = seg.get("zoom", 1.0), seg.get("push", 0.0)
    ax, ay = anchor
    if push > 0.001:
        # zoompan on a 2x upscale keeps the slow push-in smooth (no pixel stepping)
        return (f"scale={W * 2}:{H * 2}:flags=lanczos,zoompan=z='{z}+{push}*on/{max(n_frames - 1, 1)}':"
                f"x='iw*{ax}*(1-1/zoom)':y='ih*{ay}*(1-1/zoom)':d=1:s={W}x{H}:fps={fps}")
    if z > 1.001:
        return (f"scale=trunc(iw*{z}/2)*2:trunc(ih*{z}/2)*2:flags=lanczos,"
                f"crop={W}:{H}:(iw-{W})*{ax}:(ih-{H})*{ay}")
    return ""


def render_base(plan, proj: Path, src: Path, look: dict, jobs=2) -> Path:
    """Cut, reframe, zoom and grade every kept segment, then join them losslessly."""
    W, H = plan["format"]["width"], plan["format"]["height"]
    fps = plan["format"]["fps"]
    fpsv = fps_value(fps)
    segs = plan["segments"]
    seg_dir = proj / "work" / "segments"
    if seg_dir.exists():
        shutil.rmtree(seg_dir)
    seg_dir.mkdir(parents=True)
    rf = plan["layout"]["reframe"]
    face = plan["layout"]["face_box"]
    anchor = (min(max((face[0] + face[2]) / 2 / W, 0.25), 0.75), min(max((face[1] + face[3]) / 2 / H, 0.2), 0.6))
    grade = grade_filter(plan["color"], look) if plan["color"].get("enabled", True) else ""
    has_audio = plan["source_info"]["has_audio"]
    handles = [None] * len(segs)

    def one(k):
        seg = segs[k]
        dur = seg["end"] - seg["start"]
        n = max(1, int(round(dur * fpsv)))
        exact = n / fpsv
        samples = int(round(exact * 48000))
        # Coarse seek a little early, then trim precisely on timestamps (sample-accurate audio, frame-accurate video).
        coarse = max(0.0, seg["start"] - 1.0)
        off = seg["start"] - coarse
        parts = [f"trim=start={off:.5f},setpts=PTS-STARTPTS", _reframe_chain(rf, W, H),
                 _zoom_chain(seg, W, H, anchor, fps, n), grade, f"fps={fps},format=yuv420p,setsar=1",
                 "setpts=N/FRAME_RATE/TB"]
        vchain = ",".join(p for p in parts if p)
        # Audio carries a short handle of extra source sound on both sides so joins can crossfade.
        hpre = min(XFADE, off)
        hpost = min(XFADE, max(0.0, plan["source_info"]["duration"] - seg["end"]))
        lead = int(round(hpre * 48000))
        tail = int(round(hpost * 48000))
        handles[k] = (lead, tail)
        total_s = lead + samples + tail
        if has_audio:
            achain = (f"atrim=start={off - lead / 48000:.6f},asetpts=PTS-STARTPTS,aresample=48000,"
                      f"aformat=channel_layouts=stereo,apad,atrim=end_sample={total_s},asetpts=N/SR/TB")
            fc = f"[0:v]{vchain}[v];[0:a]{achain}[a]"
        else:
            fc = f"[0:v]{vchain}[v];anullsrc=r=48000:cl=stereo,atrim=end_sample={total_s}[a]"
        out = seg_dir / f"seg_{k:04d}.mkv"
        wav = seg_dir / f"seg_{k:04d}.wav"
        run(["ffmpeg", "-y", "-ss", f"{coarse:.4f}", "-t", f"{off + exact + 0.5:.4f}", "-i", src,
             "-filter_complex", fc, "-map", "[v]", "-frames:v", str(n), "-c:v", "libx264", "-crf", "14",
             "-preset", "veryfast", "-g", "30", out,
             "-map", "[a]", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", wav])
        _fit_wav(wav, total_s)
        return out, samples

    log(f"Cutting and grading {len(segs)} segments ...")
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        results = list(ex.map(one, range(len(segs))))
    files = [r[0] for r in results]
    lst = seg_dir / "list.txt"
    lst.write_text("".join(f"file '{f.name}'\n" for f in files))
    base = proj / "work" / "base.mkv"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", base])
    _join_audio([f.with_suffix(".wav") for f in files], [r[1] for r in results], handles,
                proj / "work" / "base_audio.wav")
    return base


XFADE = 0.03  # half-length of the crossfade at each cut (60 ms total): seamless, sync unchanged


def _join_audio(wavs, nominal, handles, out_path: Path):
    """Join segment audio sample-exactly with an equal-power crossfade centred on every cut.

    Each segment WAV is [lead handle][nominal samples][tail handle]. The output length is exactly
    the sum of the nominal lengths, so sound stays locked to the picture; the handles only supply
    the overlapping sound for the crossfade, so no join clicks or sounds clipped.
    """
    import numpy as np
    total = int(sum(nominal))
    mix = np.zeros((total, 2), dtype=np.float64)
    starts = np.concatenate([[0], np.cumsum(nominal)[:-1]]).astype(int)
    n = len(wavs)
    # half-width of each cut's crossfade, limited by the handles available on both sides
    half = [min(handles[c][1], handles[c + 1][0], nominal[c] // 2, nominal[c + 1] // 2) for c in range(n - 1)]
    edge = int(0.008 * 48000)
    for k, path in enumerate(wavs):
        with wave.open(str(path)) as w:
            x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, 2).astype(np.float64)
        lead, tail = handles[k]
        a = lead - (half[k - 1] if k > 0 else 0)
        b = lead + nominal[k] + (half[k] if k < n - 1 else 0)
        piece = x[a:b].copy()
        env = np.ones(len(piece))
        if k > 0 and half[k - 1] > 0:
            m = 2 * half[k - 1]
            env[:m] = np.sin(np.linspace(0, np.pi / 2, m))
        elif k == 0:
            env[:edge] = np.linspace(0, 1, edge)
        if k < n - 1 and half[k] > 0:
            m = 2 * half[k]
            env[-m:] *= np.cos(np.linspace(0, np.pi / 2, m))
        elif k == n - 1:
            env[-edge:] *= np.linspace(1, 0, edge)
        pos = starts[k] - (half[k - 1] if k > 0 else 0)
        mix[pos:pos + len(piece)] += piece * env[:, None]
    data = np.clip(np.round(mix), -32768, 32767).astype("<i2").tobytes()
    with wave.open(str(out_path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(48000)
        out.writeframes(data)


def _fit_wav(path: Path, samples: int):
    """Force a segment's audio to exactly `samples` frames (pad with silence or trim)."""
    with wave.open(str(path)) as w:
        params, data = w.getparams(), w.readframes(w.getnframes())
    need = samples * params.nchannels * params.sampwidth
    data = data[:need] + b"\x00" * max(0, need - len(data))
    with wave.open(str(path), "wb") as w:
        w.setparams(params)
        w.writeframes(data)


# ---------------------------------------------------------------- audio

def process_audio(plan, proj: Path, base: Path) -> Path:
    """Voice cleanup + loudness normalization; optional ducked music bed and subtle sound effects."""
    a = plan["audio"]
    out = proj / "work" / "audio.wav"
    total = plan["timeline_duration"]
    voice = []
    if a.get("cleanup", True):
        voice.append("highpass=f=80")
        floor = a.get("noise_floor_db", -70)
        if floor > -60:
            voice.append(f"afftdn=nr=10:nf={max(-80, min(-25, floor + 3)):.0f}:tn=1")
        voice += ["equalizer=f=250:t=q:w=1.2:g=-1.5", "equalizer=f=3200:t=q:w=1:g=1.5", "deesser=i=0.25",
                  "acompressor=threshold=-21dB:ratio=2.4:attack=12:release=160:makeup=2"]
    inputs = ["-i", str(base.parent / "base_audio.wav")]
    graph = [f"[0:a]{','.join(voice) or 'anull'}[voice]"]
    mix = ["[voice]"]
    n_in = 1
    music = a.get("music") or {}
    if music.get("file"):
        mpath = ROOT / music["file"]
        if mpath.exists():
            inputs += ["-stream_loop", "-1", "-i", str(mpath)]
            vol = music.get("volume_db", -24)
            graph[0] = graph[0].replace("[voice]", "[voicepre]")
            graph.append("[voicepre]asplit=2[voice][sc]")
            graph.append(f"[{n_in}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{total:.3f},"
                         f"volume={vol}dB,afade=t=in:d=1,afade=t=out:st={max(total - 2, 0):.2f}:d=2[mus]")
            graph.append("[mus][sc]sidechaincompress=threshold=0.02:ratio=6:attack=30:release=500[duck]")
            mix.append("[duck]")
            n_in += 1
        else:
            warn(f"Music file not found: {music['file']}")
    for fx in a.get("sfx", []):
        p = ROOT / fx["file"]
        if not p.exists():
            warn(f"Sound effect not found: {fx['file']}")
            continue
        inputs += ["-i", str(p)]
        ms = int(fx["at"] * 1000)
        graph.append(f"[{n_in}:a]aresample=48000,aformat=channel_layouts=stereo,volume={fx.get('volume_db', -18)}dB,"
                     f"adelay={ms}|{ms}[fx{n_in}]")
        mix.append(f"[fx{n_in}]")
        n_in += 1
    if len(mix) > 1:
        graph.append(f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0:duration=first[mixed]")
        last = "[mixed]"
    else:
        last = "[voice]"
    lufs, tp = a.get("target_lufs", -14), a.get("true_peak", -1.5)
    fc1 = ";".join(graph) + f";{last}loudnorm=I={lufs}:TP={tp}:LRA=11:print_format=json[out]"
    r = run(["ffmpeg", "-y", "-hide_banner", "-nostdin", *inputs, "-filter_complex", fc1, "-map", "[out]", "-f", "null",
             "-"], quiet=False)
    txt = r.stderr
    m = json.loads(txt[txt.rindex("{"):txt.rindex("}") + 1])
    ln = (f"loudnorm=I={lufs}:TP={tp}:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    samples = int(round(total * 48000))
    fc2 = ";".join(graph) + f";{last}{ln},aresample=48000,apad,atrim=end_sample={samples}[out]"
    run(["ffmpeg", "-y", *inputs, "-filter_complex", fc2, "-map", "[out]", "-c:a", "pcm_s16le", "-ar", "48000", out])
    lag = _realign(base.parent / "base_audio.wav", out)
    log(f"Audio cleaned and normalized to {lufs} LUFS (input measured {m['input_i']} LUFS)"
        + (f"; filter delay of {lag / 48:.1f} ms corrected" if lag else ""))
    return out


def _realign(ref: Path, processed: Path) -> int:
    """Some filters (e.g. FFT noise reduction) delay the sound slightly. Measure the delay against
    the unprocessed audio and shift it back, sample-exactly, so lips and voice stay in sync."""
    def load(p):
        with wave.open(str(p)) as w:
            params = w.getparams()
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, params.nchannels)
        return params, x

    _, a = load(ref)
    params, b = load(processed)
    am, bm = a.mean(axis=1).astype(np.float32), b.mean(axis=1).astype(np.float32)
    n = min(len(am), len(bm), 48000 * 20)
    if n < 48000:
        return 0
    start = int(np.argmax(np.convolve(np.abs(am), np.ones(4800), "valid")[: max(1, len(am) - n)])) if len(am) > n else 0
    x, y = am[start:start + n], bm[start:start + n]
    size = 1 << int(np.ceil(np.log2(2 * n)))
    corr = np.fft.irfft(np.fft.rfft(y, size) * np.conj(np.fft.rfft(x, size)), size)
    max_lag = 4800  # look up to 100 ms either way
    window = np.concatenate([corr[-max_lag:], corr[:max_lag + 1]])
    lag = int(np.argmax(window)) - max_lag
    if abs(lag) < 24:  # under half a millisecond: nothing to fix
        return 0
    if lag > 0:   # processed audio is late: drop the first samples, pad the end
        b = np.concatenate([b[lag:], np.zeros((lag, b.shape[1]), np.int16)])
    else:
        b = np.concatenate([np.zeros((-lag, b.shape[1]), np.int16), b[:lag]])
    with wave.open(str(processed), "wb") as w:
        w.setparams(params)
        w.writeframes(b.astype(np.int16).tobytes())
    return lag


def noise_floor(src: Path) -> float:
    env = energy_envelope(decode_audio(src))
    return float(np.percentile(env, 8)) if len(env) else -90.0


# ---------------------------------------------------------------- graphics overlay

def overlay_props(plan) -> dict:
    f = plan["format"]
    return {"width": f["width"], "height": f["height"], "fps": fps_value(f["fps"]),
            "duration": plan["timeline_duration"], "theme": plan["theme"], "zones": plan["layout"]["zones"],
            "graphics": [g for g in plan["graphics"] if g.get("enabled", True)]}


def _public_dir(plan, proj: Path) -> Path:
    pub = proj / "work" / "public"
    if pub.exists():
        shutil.rmtree(pub)
    (pub / "fonts").mkdir(parents=True)
    for f in FONTS.glob("*.otf"):
        shutil.copy2(f, pub / "fonts" / f.name)
    for g in plan["graphics"]:
        for key in ("src", "image"):
            rel = g["props"].get(key)
            if rel:
                s = ROOT / rel
                if s.exists():
                    d = pub / rel
                    d.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        os.link(s, d)
                    except OSError:
                        shutil.copy2(s, d)
    return pub


def node_ready() -> bool:
    return shutil.which("node") is not None and (REMOTION / "node_modules" / "@remotion" / "renderer").exists()


def render_overlay(plan, proj: Path, scale=1.0, engine="auto") -> Path:
    graphics = [g for g in plan["graphics"] if g.get("enabled", True)]
    if not graphics:
        return None
    out = proj / "work" / ("overlay.mov" if scale == 1 else "overlay_preview.mov")
    props_path = proj / "work" / "overlay_props.json"
    write_json(props_path, overlay_props(plan))
    if engine in ("auto", "remotion") and node_ready():
        log(f"Rendering {len(graphics)} motion graphics with Remotion ...")
        pub = _public_dir(plan, proj)
        r = subprocess.run(["node", str(REMOTION / "render.mjs"), "--props", str(props_path), "--public", str(pub),
                            "--out", str(out), "--scale", str(scale)], cwd=REMOTION, capture_output=True, text=True)
        if r.returncode == 0 and out.exists():
            return out
        warn("Remotion render failed; using the simple graphics engine instead.\n" + (r.stderr or r.stdout)[-1500:])
    elif engine == "remotion":
        warn("Remotion is not installed (run: python studio.py setup). Using the simple graphics engine.")
    from .overlay_fallback import render_fallback
    log(f"Rendering {len(graphics)} graphics with the simple (Pillow) engine ...")
    return render_fallback(plan, proj, out, scale)


# ---------------------------------------------------------------- final compose

def compose(plan, proj: Path, base: Path, audio: Path, overlay: Path, ass: Path, out: Path, captions=True,
            preview=False):
    W, H = plan["format"]["width"], plan["format"]["height"]
    fps = plan["format"]["fps"]
    inputs = ["-i", str(base), "-i", str(audio)]
    chain = []
    cur = "[0:v]"
    if preview:
        chain.append(f"{cur}scale={W // 2}:{H // 2}:flags=bicubic[bs]")
        cur = "[bs]"
    if overlay:
        inputs += ["-i", str(overlay)]
        ov = "[2:v]"
        if preview and "preview" not in overlay.name:
            chain.append(f"[2:v]scale={W // 2}:{H // 2}[ovs]")
            ov = "[ovs]"
        chain.append(f"{cur}{ov}overlay=0:0:format=auto:eof_action=pass:shortest=0[ov]")
        cur = "[ov]"
    if captions and ass:
        chain.append(f"{cur}ass={fg_escape(ass)}:fontsdir={fg_escape(FONTS)}[cap]")
        cur = "[cap]"
    chain.append(f"{cur}fps={fps},format=yuv420p[vout]")
    if preview:
        venc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "26"]
        aenc = ["-c:a", "aac", "-b:a", "128k"]
    else:
        venc = ["-c:v", "libx264", "-preset", "slow", "-crf", "18", "-profile:v", "high", "-level:v", "4.2",
                "-maxrate", "16M", "-bufsize", "32M"]
        aenc = ["-c:a", "aac", "-b:a", "192k"]
    out.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(chain), "-map", "[vout]", "-map", "1:a", *venc,
         "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-r", fps, *aenc, "-ar", "48000", "-movflags", "+faststart", "-t", f"{plan['timeline_duration']:.4f}",
         "-metadata", f"title={plan.get('topic', '')}", out])
    return out
