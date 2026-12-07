# Morning Drive: First Light — a slow choir film of a star being born

A 1920×1080, 30 fps music film, about 3:00 long: a slow score in G minor at 69.23 beats to the
minute where a 16-voice choir is the main voice, and thirteen three.js scenes of a flight through
star-forming clouds — a dark cloud, a collapsing core, sixteen young stars, shells, a backlit
veil, a disk — from night toward a G-major daybreak. One bar is 3.47 s (exactly 104 frames), so
every scene cuts on a bar line.

It is one of three Morning Drive films, each an example of its own on the same tempo, key and
52-bar grid: this one, [The Long Dawn](../morning-drive-the-long-dawn/README.md)
(`examples/morning-drive-the-long-dawn`) and [Twin Dawn](../morning-drive-twin-dawn/README.md)
(`examples/morning-drive-twin-dawn`).

This folder is the film's source, made with
[schu-video-generator](https://github.com/joaopauloschuler/schu-video-generator) (`vidgen`).
Music and picture are generated from these files only: vidgen's own synthesizer and choir play
the score and Chromium draws the pictures, with no samples and no SoundFont. The code and the
score were written by AI agents under the owner's direction.

## Form

Every scene is 4 bars (13.87 s); 13 scenes make the score's 52 bars, about 180.3 s. The camera
banks and pitches through the clouds, never turning its heading.

| Bars | Time | Music section | Scene | Pictures |
|---|---|---|---|---|
| 0–4 | 0:00 | night | `01_hush` | A dark cloud with one hidden ember; the title card in the left third |
| 4–8 | 0:14 | night | `02_cocoon` | A collapsing core lit rose from inside |
| 8–12 | 0:28 | theme | `03_sixteen` | Sixteen young stars in a loose ring (the sixteen voices) |
| 12–16 | 0:42 | theme | `04_breath` | A star breathing out round shells |
| 16–20 | 0:55 | theme | `05_veil` | A curtain backlit amber, shafts through the folds |
| 20–24 | 1:09 | theme | `06_shells` | An amber star in nested shells |
| 24–28 | 1:23 | middle | `07_lanterns` | Evaporating gas globes with gold rims |
| 28–32 | 1:37 | middle | `08_harp` | Long parallel striations, violet and amber strings |
| 32–36 | 1:51 | middle | `09_bloom` | A rose of gas petals round a hidden star |
| 36–40 | 2:05 | middle | `10_cradle` | A tilted disk with a dark lane |
| 40–44 | 2:19 | home | `11_dawn` | First daylight, a gold-cream wall ahead |
| 44–48 | 2:33 | home | `12_newborn` | The new star in its cleared cavity |
| 48–52 | 2:46 | home | `13_morning` | A wide calm tableau; the end card |

## The score

[assets/music/morning_E.yaml](assets/music/morning_E.yaml): an earlier, faster draft's opening
slowed to half time and sung — a 16-voice mixed choir holding the chords (mm, ooh, aah), women
singing a slow 5-3-2-1 sigh, over a sub, a warm pad and a low saw pad. Form: night 8, theme 16,
middle 16, home 12 bars; no beat, no drums, nothing plucked and no voice above D5. "Draft E" is
the score's working name (its internal title is *Morning Drive v2 First Light*).

The score is written by [music/compose.py](music/compose.py) with the helpers in
[music/compose_helpers.py](music/compose_helpers.py); they need only PyYAML (it comes with
vidgen):

```bash
python music/compose.py     # writes assets/music/morning_E.yaml
```

Run it from any folder; it overwrites the score (or give a path to write somewhere else:
`python music/compose.py my_score.yaml`). The script is the source: edit it and run it, rather
than editing the YAML by hand. To hear or check the score alone:

```bash
vidgen music check assets/music/morning_E.yaml
vidgen music render assets/music/morning_E.yaml --out morning_E.wav
```

vidgen plays the score and, through the film's `audio:` settings, brings it to -14 LUFS with a
-1.5 dB true-peak ceiling; `fade_out: 1.5` seals the last 1.5 s.

If you change the form (the number of bars in a section), change the scene durations and
`data.t0` (each scene's start in the song) in `video.yaml` to match.

## What's in this folder

| File | What it is |
|---|---|
| [video.yaml](video.yaml) | the project: 1080p30 format, a 640×360 preview size, the score as `music:`, and the thirteen scenes (`web_cut`, one script; `data.mode` picks the scene, `data.t0` is its start in the song) |
| [assets/music/morning_E.yaml](assets/music/morning_E.yaml) | the score: 52 bars, played by vidgen's synthesizer and choir (written by `music/compose.py`) |
| [music/compose.py](music/compose.py) | writes the score |
| [music/compose_helpers.py](music/compose_helpers.py) | the composing helpers: the grid, chord symbols, bass lines, the sigh motif, writing the file (the same file in each Morning Drive example) |
| [extensions/morningE.js](extensions/morningE.js) | every scene, the flight model, the opening title and the end card (one three.js module, built from vidgen's `vidgen/three-kit`, `vidgen/music-time`, `vidgen/three-finish`, `vidgen/space-sky` and `vidgen/title-cards`) |
| [extensions/webcut.py](extensions/webcut.py) | `web_cut`: a `web` scene with no 0.5 s fade-out, so the cuts land on the bar |
| [.gitignore](.gitignore) | keeps `build/`, `output/` and rendered audio and video out of version control |

## Render

From this folder, with `vidgen` on your `PATH` and Chromium installed once
(`python -m playwright install chromium`; Windows: `py -m playwright install chromium`):

```bash
vidgen validate .
vidgen render .
```

That writes `output/morning_E_1080.mp4` at 1920×1080. The score is in `assets/music/`, so
nothing has to be made first: the first render synthesizes it, and it is cached in `build/music`
afterwards. On a machine with more cores, `vidgen render --jobs auto .` draws scenes in parallel.

Quick looks before that:

```bash
vidgen render --draft .                     # the whole film, small and fast, for timing
vidgen render --preview .                   # 640×360 at 30 fps
vidgen render --draft --scene 04_breath .   # one scene
```

`video.yaml` sets `render: {intermediate: compact, keep_intermediates: false}`: each scene's
frames clip is kept smaller than lossless and deleted once the scene is rendered.

## Notes on the pictures

- The pictures keep their own clock from the bar grid (`data.t0` plus the scene's time); they do
  not read the score's notes (`music_data` sends no tracks). No state is carried between frames
  or scenes and all randomness is seeded, so renders repeat and scenes can be rendered in any
  order or in parallel. Every object exists from a scene's first frame.
- The camera flies with roll and pitch only (no yaw input), along smooth fifth-order
  (minimum-jerk) curves. The flight model, the gas sprites and the cards are adapted from
  [Deep Space Flight](../deep-space-flight/README.md)'s `extensions/flight.js`.
- Finishing is `vidgen/three-finish` (ACES tone curve, bloom, grade). The title and end card are
  `titleCard` and `endCard` of `vidgen/title-cards`; the end card carries the credit "Made with
  schu-video-generator" and the project's link.
- The comments in `morningE.js` keep short notes (v2 … v10b, "review" points) on what each review of
  the film changed.
