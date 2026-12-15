# The Layah Edit Studio

Your personal video editor. Drop in a raw talking video and get back a finished,
professionally edited MP4 for TikTok, Reels, Facebook Reels and YouTube Shorts:
cut tight, captioned, with tasteful motion graphics, clean audio and a natural look.

Everything runs **on your own computer**: local Whisper for transcription, FFmpeg for
editing, OpenCV to keep graphics off your face, and Remotion for motion graphics.
No paid APIs and no subscriptions.

---

## 1. One-time setup (about 10 minutes)

You need three free tools. Skip any you already have; the setup check tells you.

| Tool | Mac | Windows |
|---|---|---|
| Python 3.9+ | `brew install python` | [python.org](https://www.python.org/downloads/) (tick "Add to PATH") |
| FFmpeg | `brew install ffmpeg` | `winget install ffmpeg` |
| Node.js 18+ (for animated graphics) | `brew install node` | [nodejs.org](https://nodejs.org) |

(No Homebrew on your Mac? Install it from [brew.sh](https://brew.sh).)

Then open a terminal **in this folder** and run:

```bash
python studio.py setup
```

It lists what's installed and what's missing, and offers to install the rest (the Python
packages, the Remotion graphics engine, and the Whisper speech model, about 500 MB once).
Answer `y`, or run `python studio.py setup --yes` to accept everything.

> On a Mac, if `python` isn't found, use `python3` everywhere in this guide.

---

## 2. Edit a video

1. Copy your raw video into the **`input/`** folder (MP4 or MOV straight from your phone is perfect).
2. Run:

```bash
python studio.py edit
```

That's it. It edits every new video in `input/`. A 60-second video takes about 5-8 minutes.
When it finishes you get:

| File | What it is |
|---|---|
| `output/<name>/<name>_final.mp4` | **The finished video**: captions + graphics, ready to post |
| `output/<name>/<name>_clean.mp4` | Same edit **without captions** (use the app's own captions, or add text yourself) |
| `output/<name>/<name>.srt` / `.vtt` | Subtitle files for uploading |
| `output/<name>/<name>_cover.jpg` | Suggested cover image with your headline (`_cover_clean.jpg` without text) |
| `output/<name>/<name>_social.md` | **Three alternative opening hooks**, a social caption and hashtags |
| `output/<name>/<name>_edit_summary.md` | What was cut, which graphics were added, and what to double-check |
| `output/<name>/qc_report.md` | Quality check: PASS / WARN / FAIL, plus what to check by eye |
| `previews/<name>_preview.mp4` | Small preview copy that's quick to send to your phone |

Your original video is **never changed, moved or deleted**.

### Using Claude Code (the easiest way)

Open Claude Code in this repository and type:

```
/edit-video my-video.mp4
```

The `video-editor` agent runs the studio, reviews the transcript and graphics like a human
editor (fixes misheard words, improves graphic text, writes better hooks and captions), renders,
checks the frames itself, and tells you exactly what to review. You can also just say things like
*"edit the new video in input, storytime style, high engagement"*.

---

## 3. Choose a style (preset)

The studio reads your transcript and **picks a preset automatically**. To choose one yourself:

```bash
python studio.py edit input/my-video.mp4 --preset product-review
```

| Preset | Best for |
|---|---|
| `tech-talk` | Apps, gadgets, tutorials: clean tech graphics, screen recordings, educational callouts |
| `product-review` | Reviews: product cards, feature highlights, price displays, pros and cons |
| `storytime` | Stories: natural jump cuts, emotional emphasis, subtle zooms, conversational captions |
| `business-tips` | Tips and advice: checklists, steps, statistics, actionable takeaways |
| `shopping-finds` | Hauls and finds: product overlays, price tags, comparisons, upbeat pacing |
| `professional-educational` | Teaching: minimalist graphics, polished type, understated motion |

### Editing intensity

```bash
python studio.py edit input/my-video.mp4 --intensity minimal
```

- `minimal`: clean captions, basic cuts, subtle graphics
- `balanced` **(default)**: captions, B-roll, motion graphics, natural zoom-ins
- `high`: faster pacing, more visual changes, dynamic graphics (still authentic)

### Platform

`--platform vertical` (default) uses the safe zone shared by TikTok, Reels, Facebook Reels and
Shorts, so one export works everywhere. Use `tiktok`, `reels`, `facebook` or `shorts` to fit one
app exactly, or `youtube` for a horizontal 1920x1080 video.

Run `python studio.py presets` to see all the options.

---

## 4. Previews and revisions

**Quick preview first** (half resolution, much faster):

```bash
python studio.py edit input/my-video.mp4 --preview-only
```

**Make changes.** Every edit decision lives in one file: `projects/<name>/edit_plan.json`.
Ask Claude (`/revise-video my-video make the captions bigger and remove the comparison
graphic`), or edit it yourself:

| You want to... | Change this |
|---|---|
| Fix a misheard caption word | `transcripts/<name>.json`: change the word's `"text"` |
| Fix a word everywhere, every time | add it to `presets/dictionary.json` |
| Change a graphic's text or timing | `graphics` → its `props` / `start` / `end` (seconds in the **edited** video) |
| Remove a graphic | set its `"enabled": false` |
| Bigger/smaller captions | `captions` → `size` |
| Captions higher/lower | `captions` → `y` (0.70 = 70% down the frame) |
| Less zoom on cuts | `segments` → set `zoom` to `1.0` |
| Keep a part that was cut | `segments`: widen a range (seconds in the **original** video) |
| Open with your best line | `hook` → `move_to_front: true` (or `--hook-first`) |
| Add background music | put a track you have rights to in `assets/music/`, set `audio` → `music` → `file` |

Then re-render:

```bash
python studio.py render my-video            # final + everything
python studio.py render my-video --preview  # quick check only
```

The previous final is kept in `output/<name>/previous/`.

**Switch style without redoing your edits:** `python studio.py render my-video --preset storytime`
(add `--recut` to redo the cuts too).

---

## 5. Add your own visuals (optional)

The studio only shows real things you provide. It never makes up screenshots, prices or stats.
Name files after what you say, and they appear at that moment:

| Folder | Example file | Shows when you say... |
|---|---|---|
| `assets/screenshots/` | `capcut-export-settings.png` or a screen recording `.mp4` | "export settings" |
| `assets/product-images/` | `clip-studio.png` | "Clip Studio" (added to the product card) |
| `assets/b-roll/` | `coffee-shop.mp4` | "coffee shop" (full-screen cutaway) |
| `assets/music/` | `calm-beat.mp3` | Set it in the plan's `audio.music.file` (ducked under your voice) |
| `assets/logos/`, `assets/fonts/` | | Brand files; Inter fonts are included |

Your name for the lower-third title is in `presets/brand.json` (`name`, `handle`, `tagline`).

---

## 6. Quality control

After every render the studio checks the export and writes `output/<name>/qc_report.md`:

- **Technical:** H.264/AAC, 1080x1920, frame rate, duration, audio/video sync (measured at
  several cuts), loudness (-14 LUFS), black frames, watermark
- **Captions:** spelling, words Whisper was unsure about, reading speed
- **Layout:** captions and graphics inside the platform safe zone and off your face
- **Facts:** every price, statistic and product name is listed for you to verify
- **Frames to look at:** `projects/<name>/qc/contact_sheet.jpg` and `graphics_sheet.jpg`

`PASS` = all good · `WARN` = valid video, check the listed items · `FAIL` = don't post yet.
A video is only "finished" when the final MP4 exists and QC isn't FAIL.

Other commands: `python studio.py status` (all projects) and `python studio.py qc <name>`.

---

## Folder guide

```
input/        your raw videos (never modified)
assets/       b-roll, product-images, screenshots, music, sound-effects, fonts, logos
presets/      the 6 styles, intensity levels, platform safe zones, brand, spelling dictionary
templates/    notes for making your own presets/graphics
scripts/      the editing engine (Python)
remotion/     the motion graphics engine (React/Remotion)
previews/     quick preview videos
output/       finished deliverables, one folder per video
transcripts/  editable transcripts with word timings
projects/     edit plans, captions, QC frames, working files
tests/        a synthetic test clip generator for checking the pipeline
```

## Troubleshooting

- **"No local Whisper found" / missing packages:** run `python studio.py setup`.
- **Graphics engine errors:** the studio falls back to a simpler built-in graphics engine
  automatically. To force it: `--engine simple`. To repair Remotion: `cd remotion && npm install`.
  On first use Remotion downloads its own headless browser (once).
- **Slow transcription:** set a smaller model, e.g. `STUDIO_WHISPER_MODEL=base.en python studio.py edit`.
  For non-English videos use `STUDIO_WHISPER_MODEL=small`.
- **Captions too close to app buttons:** use the exact `--platform`, or lower `captions.y`.
- **Free up disk space:** delete `projects/<name>/work/` (intermediate files; re-created on render).

## Licenses

- Inter font: SIL Open Font License (`assets/fonts/LICENSE-Inter-OFL.txt`).
- Remotion: free for individuals and companies of up to 3 people; larger companies need a
  [company license](https://www.remotion.dev/license).
- Whisper models: MIT. FFmpeg: LGPL/GPL (installed separately).
- Only use music, sound effects, B-roll and images you own or have a license for.
