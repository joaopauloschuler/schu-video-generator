# Morning Drive: The Long Dawn — a slow choir film of a star being born

A 1920×1080, 30 fps music film, about 3:00 long: a slow meditation score in G minor at 69.23
beats to the minute, where a choir breathes over a drone, and twelve three.js scenes of a flight
through star-forming clouds — a veil, a jet, proplyds, a shock front, an outflow, a cocoon, a
disk — from night toward a G-major daybreak. One bar is 3.47 s (exactly 104 frames), so every
scene cuts on a bar line. Its pictures follow the sound of the score, measured frame by frame.

It is one of three Morning Drive films, each an example of its own on the same tempo, key and
52-bar grid: [First Light](../morning-drive-first-light/README.md)
(`examples/morning-drive-first-light`), this one, and [Twin Dawn](../morning-drive-twin-dawn/README.md)
(`examples/morning-drive-twin-dawn`).

This folder is the film's source, made with
[schu-video-generator](https://github.com/joaopauloschuler/schu-video-generator) (`vidgen`).
Music and picture are generated from these files only: vidgen's own synthesizer and choir play
the score and Chromium draws the pictures, with no samples and no SoundFont. The code and the
score were written by AI agents under the owner's direction.

## Form

The first two scenes are 6 bars (20.8 s), the others 4 bars (13.87 s); 12 scenes make the
score's 52 bars, about 180.3 s. Cuts fall on the score's sections, and the G-major close is the
last scene.

| Bars | Time | Music section | Scene |
|---|---|---|---|
| 0–6 | 0:00 | dawn | `01_veil` (with the title card in the left third) |
| 6–12 | 0:21 | dawn | `02_hum` |
| 12–16 | 0:42 | chant | `03_reflection` |
| 16–20 | 0:55 | chant | `04_jet` |
| 20–24 | 1:09 | chant | `05_proplyds` |
| 24–28 | 1:23 | chant | `06_front` |
| 28–32 | 1:37 | deep | `07_abyss` |
| 32–36 | 1:51 | deep | `08_outflow` |
| 36–40 | 2:05 | deep | `09_cocoon` |
| 40–44 | 2:19 | light | `10_breakout` |
| 44–48 | 2:33 | light | `11_disk` |
| 48–52 | 2:46 | light | `12_firstlight` (G major; the end card) |

## The score

[assets/music/morning_F.yaml](assets/music/morning_F.yaml): a meditation piece — a G drone on a
flute organ, a 16-voice choir breathing "mm" to "ooh", a women's chant, cellos and very quiet
strings over a sub and a slow pad; it opens into G major at the end. Form: dawn 12, chant 16,
deep 12, light 12 bars; no beat, no drums, nothing plucked and no voice above D5. "Draft F" is
the score's working name (its internal title is *Morning Drive v2 First Light*).

The score is written by [music/compose.py](music/compose.py) with the helpers in
[music/compose_helpers.py](music/compose_helpers.py); they need only PyYAML (it comes with
vidgen):

```bash
python music/compose.py     # writes assets/music/morning_F.yaml
```

Run it from any folder; it overwrites the score (or give a path to write somewhere else:
`python music/compose.py my_score.yaml`). The script is the source: edit it and run it, rather
than editing the YAML by hand. To hear or check the score alone:

```bash
vidgen music check assets/music/morning_F.yaml
vidgen music render assets/music/morning_F.yaml --out morning_F.wav
```

vidgen plays the score and, through the film's `audio:` settings, brings it to -14 LUFS with a
-1.5 dB true-peak ceiling; `fade_out: 1.5` seals the last 1.5 s.

If you change the form (the number of bars in a section), change the scene durations and
`data.t0` (each scene's start in the song) in `video.yaml` to match.

### The music sync

The pictures follow the sound of the score, not its notes: per-frame loudness, low-end energy,
onsets and a soft beat swell, in [extensions/morningF_sync.js](extensions/morningF_sync.js). The
included file was measured from the original master of this score, so the film renders as it is.
After changing the score, measure it again (needs `numpy`, `scipy` and `soundfile`:
`pip install numpy scipy soundfile`), from this folder:

```bash
vidgen music render assets/music/morning_F.yaml --out morning_F.wav
python tools/sync_make.py morning_F.wav
```

## What's in this folder

| File | What it is |
|---|---|
| [video.yaml](video.yaml) | the project: 1080p30 format, a 640×360 preview size, the score as `music:`, and the twelve scenes (`web_cut`, one script; `data.mode` picks the scene, `data.t0` is its start in the song) |
| [assets/music/morning_F.yaml](assets/music/morning_F.yaml) | the score: 52 bars, played by vidgen's synthesizer and choir (written by `music/compose.py`) |
| [music/compose.py](music/compose.py) | writes the score |
| [music/compose_helpers.py](music/compose_helpers.py) | the composing helpers: the grid, chord symbols, bass lines, the sigh motif, writing the file (the same file in each Morning Drive example) |
| [extensions/morningF.js](extensions/morningF.js) | every scene, the opening title and the end card (one three.js module, built from vidgen's `vidgen/three-kit` and `vidgen/title-cards`) |
| [extensions/morningF_sync.js](extensions/morningF_sync.js) | the per-frame music features the pictures follow (data) |
| [tools/sync_make.py](tools/sync_make.py) | measures `morningF_sync.js` from a WAV of the score |
| [extensions/webcut.py](extensions/webcut.py) | `web_cut`: a `web` scene with no 0.5 s fade-out, so the cuts land on the bar |
| [.gitignore](.gitignore) | keeps `build/`, `output/` and rendered audio and video out of version control |

## Render

From this folder, with `vidgen` on your `PATH` and Chromium installed once
(`python -m playwright install chromium`; Windows: `py -m playwright install chromium`):

```bash
vidgen validate .
vidgen render .
```

That writes `output/morning_F_1080.mp4` at 1920×1080. The score is in `assets/music/`, so
nothing has to be made first: the first render synthesizes it, and it is cached in `build/music`
afterwards. On a machine with more cores, `vidgen render --jobs auto .` draws scenes in parallel.

Quick looks before that:

```bash
vidgen render --draft .                     # the whole film, small and fast, for timing
vidgen render --preview .                   # 640×360 at 30 fps
vidgen render --draft --scene 04_jet .      # one scene
```

`video.yaml` sets `render: {intermediate: compact, keep_intermediates: false}`: each scene's
frames clip is kept smaller than lossless and deleted once the scene is rendered.

## Notes on the pictures

- Everything is a function of the song time (`data.t0` plus the scene's clock) and the measured
  music features: no state is carried between frames or scenes and all randomness is seeded, so
  renders repeat and scenes can be rendered in any order or in parallel. Every object exists from
  a scene's first frame.
- The camera flies with roll and pitch only (no yaw input), along smooth fifth-order
  (minimum-jerk) curves, with a fixed field of view and a rigid sky, and no flash.
- The film has its own linear HDR pass with ACES and a static dither (not `vidgen/three-finish`).
  The title and end card are `titleCard` and `endCard` of `vidgen/title-cards`; the end card
  carries the credit "Made with schu-video-generator" and the project's link.
- The comments in `morningF.js` keep short notes (r2, "REVIEW_r1") on what each review of the
  film changed.
