# Wormhole Drive — a techno flight through space

A 3840×2160, 30 fps music film, about 3:00 long: an original driving techno score at 138.46
beats to the minute in B minor, and thirteen three.js scenes of a flight through space — a hero
of light lines, a ring tunnel, a lattice, a close spiral galaxy, a ray-traced wormhole, a nebula,
a pulsar, a ring nebula and a galaxy reveal. One bar is 52 frames, so every scene cuts on a bar
line. It is made in the spirit of [Parallel Space](../parallel-space/README.md): the same method
(one script, one song time, the score read through `music_data`), a new track and new pictures.

This folder is the film's source, made with
[schu-video-generator](https://github.com/joaopauloschuler/schu-video-generator) (`vidgen`).
Music and picture are generated from these files only: vidgen's own synthesizer plays the score
and Chromium draws the pictures, with no samples and no SoundFont. The code and the score were
written by AI agents under the owner's direction.

## Form

Every scene is 8 bars (13.87 s); 13 scenes make the score's 104 bars, about 180.3 s.

| Bars | Time | Music section | Scene | Pictures |
|---|---|---|---|---|
| 0–8 | 0:00 | intro | `01_intro` | The title card in the left third; the light-line hero; a close spiral galaxy the camera flies toward |
| 8–16 | 0:14 | groove | `02_tunnel` | Rings of neon on every half beat rush past; snare rings far ahead |
| 16–24 | 0:28 | groove | `03_lattice` | The acid line runs light down a twisting corridor; great rings turn far ahead |
| 24–32 | 0:42 | breakdown | `04_tesseract` | A slow flight through still clouds toward a galaxy that grows as it comes near |
| 32–40 | 0:55 | build | `05_build` | Down a hot corridor, faster and faster, toward a white star |
| 40–48 | 1:09 | drop | `06_drop1` | A ray-traced wormhole ringed by crystals; the camera passes through it to a richer sky |
| 48–56 | 1:23 | drop | `07_nebula` | A dive into a nebula |
| 56–64 | 1:37 | drive | `08_pulsar` | A distant pulsar sweeping two thin beams through the haze |
| 64–72 | 1:51 | drive | `09_pulsar_sweep` | The pulsar's sweep continues under a second sky |
| 72–80 | 2:05 | breakdown2 | `10_aurora` | Green and violet haze, stars through the cloud, far glow spots |
| 80–88 | 2:19 | build2 | `11_aurora_rise` | A ring nebula built of gas at many depths; the camera flies into its outer threads |
| 88–96 | 2:33 | drop2 | `12_galaxy` | The haze thins to reveal a huge spiral galaxy |
| 96–104 | 2:46 | outro | `13_outro` | The same galaxy; the end card in the right third |

The scene ids `04_tesseract`, `10_aurora` and `11_aurora_rise` are historical: those scenes once
showed a tesseract and aurora curtains, and now show the calm cloud flight, the haze and the
ring nebula.

## The score

[assets/music/summer_drive.yaml](assets/music/summer_drive.yaml) has 19 tracks (the file's
internal title is still *Summer Drive*, the working name of the piece). Form: intro 8, groove 16,
breakdown 8, build 8, drop 16, drive 16, breakdown2 8, build2 8, drop2 8, outro 8 bars. Synth
drums (kick, toms, hats, clap, snare, crash, booms, a roll and a riser), a sub and an analog
bass, an acid line, gated low supersaw stabs, a pad, and a low lead and riff (nothing above B4).

To hear the score alone, or to check it after an edit:

```bash
vidgen music render assets/music/summer_drive.yaml --out summer_drive.wav
```

The score file is the source: edit it and the next render of the film plays and follows the
new version. If you change the form (the number of bars in a section), change the scene
durations in `video.yaml` and the bar numbers in `drive.js` to match.

## What's in this folder

| File | What it is |
|---|---|
| [video.yaml](video.yaml) | the project: 4K format, a 640×360 preview size, music, and the thirteen scenes (`web_cut`, one script; `data.mode` picks the scene; `music_data` names the score's tracks the page reads) |
| [assets/music/summer_drive.yaml](assets/music/summer_drive.yaml) | the score: 19 tracks, 104 bars, played by vidgen's synthesizer |
| [extensions/drive.js](extensions/drive.js) | every scene, the opening title and the end card (one three.js module, built from vidgen's `vidgen/three-kit`, `vidgen/three-finish`, `vidgen/space-sky`, `vidgen/space-phenomena`, `vidgen/music-time` and `vidgen/title-cards`) |
| [extensions/webcut.py](extensions/webcut.py) | `web_cut`: a `web` scene with no 0.5 s fade-out, so the cuts land on the bar |
| [.gitignore](.gitignore) | keeps `build/`, `output/` and rendered audio and video out of version control |

## Render

From this folder, with `vidgen` on your `PATH` and Chromium installed once
(`python -m playwright install chromium`; Windows: `py -m playwright install chromium`):

```bash
vidgen validate .
vidgen render .
```

That writes `output/wormhole_drive.mp4` at 3840×2160. The first render also synthesizes the
score; it is cached in `build/music` afterwards. On a machine with more cores,
`vidgen render --jobs auto .` draws scenes in parallel.

Quick looks before that:

```bash
vidgen render --draft .                     # the whole film, small and fast, for timing
vidgen render --preview .                   # 640×360 at 30 fps
vidgen render --draft --scene 06_drop1 .    # one scene
```

**Disk.** `video.yaml` sets `render: {intermediate: compact, keep_intermediates: false}`: each
scene's frames clip is kept smaller than lossless and deleted once the scene is rendered, so
the 4K build stays small.

**Slow pages at 4K.** The dense particle galaxies can take longer to build than vidgen's page
timeout (`READY_TIMEOUT_MS` in `vidgen.web.page`, 30 s). If a scene stops with a message that
the page did not become ready, render at the preview size first, or raise that value for the
render on a slow machine.

## How the pictures hear the music

The pictures never hear the track. Every scene has `music_data` in its params, so vidgen gives
the page `ctx.music`: the score's hits and notes in song time (kick, clap, snare, crash, boom,
acid, stabs, lead, riff, pad, riser) and the scene's place in the song (`ctx.music.t0`, worked
out by vidgen from the scene durations). `drive.js` turns them into arrays with `trackArrays`
and envelopes with `hitEnvelope` of `vidgen/music-time`, and keeps its own bar clock of exactly
52 frames (`barClock(52 / 30)`).

## Notes on the pictures

- Everything is a function of the song time (`ctx.music.t0` plus the scene's clock): no state is
  carried between frames or scenes and all randomness is seeded, so renders repeat and scenes
  can be rendered in any order or in parallel.
- The kick pulses the brightness of chosen objects only (rings, the wormhole's rim, far glow
  spots, the pulsar's core), never the frame, the zoom or a turn; the one white flash is on the
  cut into the wormhole.
- Every sky turns slowly with the flight (the photographic sky slowest, the haze faster, the near
  clouds stream past with the stars), so the distances read as parallax. Nothing comes nearer
  than about 11 units to the camera; there is no ground and no horizon.
- Finishing is `vidgen/three-finish`: ACES tone curve, bloom on highlights only, no FXAA (it
  breaks the stars), fine grain, a vignette and a warm grade. The title and end card are
  `titleCard` and `endCard` of `vidgen/title-cards`; the end card carries the credit "Made with
  schu-video-generator" and the project's link.
- The comments in `drive.js` keep short notes (v5 … v13) on what each review of the film changed.
