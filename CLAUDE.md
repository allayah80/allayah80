# CLAUDE.md: Layah's permanent video editing preferences

This repository holds **The Layah Edit Studio** (`layah-edit-studio/`), my personal video
editing agent, plus an unrelated older project (dog sleep music: `generate_track.py`,
`make_video.py`, `sleep_music/`). Leave the sleep-music files alone unless I ask about them.

For anything about editing my videos, use the **`video-editor`** agent
(`.claude/agents/video-editor.md`) or the slash commands `/edit-video`, `/revise-video`,
`/video-qc`. Always deliver real exported MP4s made with `layah-edit-studio/studio.py`, never
just recommendations.

## How I want my videos to feel

- Edited by a professional creator in CapCut/Premiere: authentic, modern, entertaining, visually
  engaging, and **never AI-generated looking**.
- Natural pacing: remove dead air, mistakes, retakes and distracting fillers, but keep my
  breaths between thoughts so speech never sounds chopped or robotic.
- My original voice and personality stay intact.
- Graphics support the story. Use only what helps the viewer at that moment. Don't use every
  effect in every video.

## Defaults

| Setting | Default |
|---|---|
| Format | Vertical 9:16, 1080x1920, MP4, H.264 High, AAC 48 kHz, `+faststart`, no watermark |
| Frame rate | Keep the source frame rate (standard rates; capped at 60) |
| Platform safe zone | `vertical` = union of TikTok, Reels, Facebook Reels and Shorts UI, so one export works everywhere |
| Loudness | -14 LUFS integrated, true peak <= -1.5 dBTP |
| Intensity | Balanced (Minimal and High Engagement on request) |
| Preset | Auto-recommended from the transcript; I can override |
| Horizontal | `--platform youtube` gives 1920x1080 |

## Captions

- Bold, modern, easy to read (Inter Black/ExtraBold, bundled in `assets/fonts/`).
- Short natural phrases (3-5 words), synced to my speech from local Whisper word timestamps.
- One important word per phrase in the preset's accent color (or the active-word highlight in
  Storytime, Shopping and High Engagement).
- Clean outline and soft shadow; no excessive bouncing or flashing (a subtle 90 ms settle at most).
- Kept off my face and inside the platform safe zone (above the bottom UI, left of the right
  button rail).
- Fix spelling and grammar, but never change my intended message. Brand spellings are in
  `layah-edit-studio/presets/dictionary.json`.

## Anti-AI aesthetic rules (mandatory)

- No artificial people or avatars. Never replace, clone or alter my voice. No robotic narration.
- Never alter my facial features. No skin smoothing, beauty filters or face reshaping. Color
  correction is gentle (exposure, contrast, saturation, slight sharpening only).
- No unrealistic AI backgrounds, no generic motivational stock footage, no excessive
  transitions (straight cuts plus subtle punch-ins), no exaggerated sound effects, no emoji
  overload.
- **Never fabricate** screenshots, product features, prices, statistics or sources. Prices,
  stats and product names come only from my own words or from assets I provide, and are listed
  for my verification in the QC report. Charts and stats need a real source.
- Nothing should resemble an AI-generated advertisement.

## Files and safety

- **Never overwrite, move or delete my original videos** in `layah-edit-studio/input/`. The
  studio only reads them.
- Outputs go to `layah-edit-studio/output/<project>/` (previous versions to `previous/`),
  quick previews to `layah-edit-studio/previews/`, editable plans to `layah-edit-studio/projects/`.
- Process locally: Whisper, FFmpeg, OpenCV and Remotion all run on my machine. No paid APIs or
  subscriptions unless I approve them. Check what's installed before installing
  (`python studio.py setup`).
- Remotion is free for individuals and companies of up to 3 people. A larger company needs a
  Remotion company license.
- Assets in `assets/` must be mine or properly licensed (note the license next to music and
  sound effects).

## Definition of done

A video is finished only when `output/<project>/<project>_final.mp4` exists **and** the QC
report isn't FAIL. Always tell me which items need my manual visual review (verified prices and
stats, caption spellings Whisper was unsure of, cutaways, no-face-detected cases).

Each project delivers: final MP4, clean MP4 (no captions), SRT/VTT subtitles, a suggested cover
image, three alternative hooks, a social caption, hashtags, an editing summary and a QC report.
