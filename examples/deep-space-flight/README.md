# Deep Space Flight — a slow flight past nebulae and galaxies

A 1920×1080, 30 fps music film, about 3:00 long: a drumless trance score at 138.46 beats to the
minute in G minor, and thirteen three.js scenes of a slow glide through space — a ring nebula, a
supernova remnant, a corridor of gas, a spiral galaxy seen from above, a globular cluster, gas
pillars, a pair of galaxies, a young open cluster, dark globules, a spiral arm from inside, a
swarm of galaxies, a dark cloud and an edge-on galaxy. One bar is 52 frames, so every scene cuts
on a bar line.

This folder is the film's source, made with
[schu-video-generator](https://github.com/joaopauloschuler/schu-video-generator) (`vidgen`).
Music and picture are generated from these files only: vidgen's own synthesizer plays the score
and Chromium draws the pictures, with no samples and no SoundFont. The code and the score were
written by AI agents under the owner's direction.

## Form

Every scene is 8 bars (13.87 s); 13 scenes make the score's 104 bars, about 180.3 s.

| Bars | Time | Music section | Scene | Pictures |
|---|---|---|---|---|
| 0–8 | 0:00 | intro | `01_ring` | A planetary ring nebula, oval and tipped, in the right two thirds; the title card holds still on the left |
| 8–16 | 0:14 | rise | `02_nova` | A supernova remnant: a bubble of teal and lavender filaments, copper on the blast side, two pale jets |
| 16–24 | 0:28 | rise | `03_corridor` | An S-weave down a winding valley of gas, magenta in shadow on the left, teal-lit on the right |
| 24–32 | 0:42 | breakdown | `04_above` | High over a great spiral lying below, its core rising ahead; thin lavender veils |
| 32–40 | 0:55 | build | `05_globular` | A dense ball of twenty thousand stars grows ahead in a dark void; no gas |
| 40–48 | 1:09 | drop1 | `06_pillars` | Tall columns of indigo and rose gas, their tips burning gold; a steep banked turn |
| 48–56 | 1:23 | drop2 | `07_pair` | Two galaxies passing close, joined by a bridge, a tidal tail arcing towards the camera |
| 56–64 | 1:37 | breakdown2 | `08_pleiad` | Inside a young open cluster: twelve blue-white stars with round halos at many depths |
| 64–72 | 1:51 | build2 | `09_globules` | Soft dark globules at many depths against a crimson emission wall |
| 72–80 | 2:05 | drop3a | `10_arm` | Inside a spiral's disk, along an arm: pink knots, blue clusters, brown dust lanes |
| 80–88 | 2:19 | drop3b | `11_cluster` | The fullest frame: eighteen spirals and six ellipticals; the steepest bank of the film |
| 88–96 | 2:33 | outro1 | `12_dark` | A dark nebula silhouetted against a glowing wall, dark wisps passing in front |
| 96–104 | 2:46 | outro | `13_edge` | An edge-on galaxy cut by its dust lane; the end card in the right third |

## The score

[assets/music/deep_space_flight_score.yaml](assets/music/deep_space_flight_score.yaml) has ten
tracks and no drums or percussion: a riser, a sub bass, an analog bass, a synth-bass ostinato on
a G/D pedal, gated supersaw strings, a brass-like saw pad, a pad, a pizzicato arpeggio cell, and
a riff with its analog-bass double. Form: intro 8, rise 16, breakdown 8, build 8, drop1 8, drop2
8, breakdown2 8 (a Neapolitan A♭ before the D), build2 8, drop3a 8, drop3b 8, outro1 8, outro 8
bars.

The score is written by [music/compose.py](music/compose.py), which needs only PyYAML (it comes
with vidgen):

```bash
python music/compose.py     # writes assets/music/deep_space_flight_score.yaml
```

Run it from any folder; it overwrites the score. The script is the source: edit it and run it,
rather than editing the YAML by hand. To hear or check the score alone:

```bash
vidgen music check assets/music/deep_space_flight_score.yaml
vidgen music render assets/music/deep_space_flight_score.yaml --out deep_space_flight.wav
```

vidgen plays the score and, through the film's `audio:` settings, brings it to -14 LUFS with a
-1.5 dB true-peak ceiling; `fade_out: 1.5` seals the last 1.5 s. The film was first mastered
with an external script; vidgen's own settings stand in for it here, without that script's
optional low-shelf and mid EQ and its slightly higher -1.3 dB ceiling.

If you change the form (the number of bars in a section), change the scene durations and
`data.t0` (each scene's start in the song) in `video.yaml` to match.

## What's in this folder

| File | What it is |
|---|---|
| [video.yaml](video.yaml) | the project: 1080p30 format, a 640×360 preview size, the score as `music:`, and the thirteen scenes (`web_cut`, one script; `data.mode` picks the scene, `data.t0` is its start in the song) |
| [assets/music/deep_space_flight_score.yaml](assets/music/deep_space_flight_score.yaml) | the score: 10 tracks, 104 bars, played by vidgen's synthesizer (written by `music/compose.py`) |
| [music/compose.py](music/compose.py) | writes the score |
| [extensions/flight.js](extensions/flight.js) | every scene, the flight model, the opening title and the end card (one three.js module, built from vidgen's `vidgen/three-kit`, `vidgen/three-finish`, `vidgen/space-sky`, `vidgen/music-time` and `vidgen/title-cards`) |
| [extensions/webcut.py](extensions/webcut.py) | `web_cut`: a `web` scene with no 0.5 s fade-out, so the cuts land on the bar |
| [.gitignore](.gitignore) | keeps `build/`, `output/` and rendered audio and video out of version control |

## Render

From this folder, with `vidgen` on your `PATH` and Chromium installed once
(`python -m playwright install chromium`; Windows: `py -m playwright install chromium`):

```bash
vidgen validate .
vidgen render .
```

That writes `output/deep_space_flight.mp4` at 1920×1080. The score is in `assets/music/`, so
nothing has to be made first: the first render synthesizes it, and it is cached in `build/music`
afterwards. On a machine with more cores, `vidgen render --jobs auto .` draws scenes in parallel.

Quick looks before that:

```bash
vidgen render --draft .                     # the whole film, small and fast, for timing
vidgen render --preview .                   # 640×360 at 30 fps
vidgen render --draft --scene 06_pillars .  # one scene
```

`video.yaml` sets `render: {intermediate: compact, keep_intermediates: false}`: each scene's
frames clip is kept smaller than lossless and deleted once the scene is rendered.

## Notes on the pictures

- The pictures keep their own clock from the bar grid (`data.t0` plus the scene's time); they do
  not read the score's notes (`music_data` sends no tracks). No state is carried between frames
  or scenes and all randomness is seeded, so renders repeat and scenes can be rendered in any
  order or in parallel.
- The camera is flown, not aimed: a small flight model (the block between `FLIGHT-BEGIN` and
  `FLIGHT-END` in `flight.js`) integrates ailerons and elevator only, with no commanded yaw, from
  fifth-order stick moves whose rate and acceleration start and end at zero. The heading changes
  only because a banked pull turns the nose. Each scene sets its start attitude, its stick moves
  and the gas clouds placed on its path.
- Every object exists from a scene's first frame; the gas and the stars are faded by their distance
  from the camera, so nothing pops in or out. The field of view is a fixed 50 degrees.
- Finishing is `vidgen/three-finish`: ACES tone curve, bloom on highlights only, no FXAA, fine
  grain, a vignette and a saturated, high-contrast grade. The title and end card are `titleCard` and
  `endCard` of `vidgen/title-cards`; the end card carries the credit "Made with
  schu-video-generator" and the project's link.
- The comments in `flight.js` keep short notes (drafts, v2 … v10b, "review" points) on what each
  review of the film changed.
