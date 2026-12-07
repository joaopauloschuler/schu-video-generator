# Morning Drive — three slow choir films of a star being born

Three 1920×1080, 30 fps music films, about 3:00 each, on three slow scores in G minor at
69.23 beats to the minute, where a choir is the main voice: **First Light**, **The Long Dawn**
and **Twin Dawn**. The pictures are three.js flights through star-forming clouds — dark
cocoons, young stars, jets, proplyds, shock fronts, a disk — from night toward a G-major
daybreak. One bar is 3.47 s (exactly 104 frames), so every scene cuts on a bar line.

This folder is the films' source, made with
[schu-video-generator](https://github.com/joaopauloschuler/schu-video-generator) (`vidgen`).
Music and picture are generated from these files only: vidgen's own synthesizer and choir play
the scores and Chromium draws the pictures, with no samples and no SoundFont. The code and the
scores were written by AI agents under the owner's direction.

| Film | Folder | Score | Music |
|---|---|---|---|
| Morning Drive: First Light | [first-light/](first-light/) | draft E | an earlier, faster draft's opening slowed to half time and sung: a 16-voice mixed choir holding the chords (mm, ooh, aah), women singing a slow 5-3-2-1 sigh, over a sub and a warm pad |
| The Long Dawn | [the-long-dawn/](the-long-dawn/) | draft F | a meditation piece: a G drone on a flute organ, a choir breathing "mm" to "ooh", a women's chant, cellos and very quiet strings; it opens into G major at the end |
| Twin Dawn | [twin-dawn/](twin-dawn/) | draft G | the choir alone carries harmony and melody: a basses' drone on G2, the mixed choir on the chords, men call and women answer, a one-bar canon of sighs, an "aah" into G major; only a quiet sub under it |

All three scores share one grid: 52 bars = 180.27 s, four sections (12 or 8, 16, 16 or 12, 12
bars), no beat, no drums, nothing plucked and no voice above D5. "Draft E/F/G" are the scores'
working names (their internal title is *Morning Drive v2 First Light*).

## Render one

Each film is a complete project in its own folder. With `vidgen` on your `PATH` and Chromium
installed once (`python -m playwright install chromium`; Windows: `py -m playwright install
chromium`):

```bash
cd first-light            # or the-long-dawn, or twin-dawn
vidgen validate .
vidgen render .
```

That writes `output/morning_E_1080.mp4` (`morning_F_1080.mp4`, `morning_G_1080.mp4` for the
others). The score is in the film's own `assets/music/`, so nothing has to be made first: the
first render synthesizes it, and it is cached in `build/music` afterwards. On a machine with more
cores, `vidgen render --jobs auto .` draws scenes in parallel.

Quick looks before that:

```bash
vidgen render --draft .                     # the whole film, small and fast, for timing
vidgen render --preview .                   # 640×360 at 30 fps
vidgen render --draft --scene 04_breath .   # one scene (use a scene id of that film)
```

`video.yaml` sets `render: {intermediate: compact, keep_intermediates: false}`: each scene's
frames clip is kept smaller than lossless and deleted once the scene is rendered.

## The music

Each film's score is a YAML file for vidgen's synthesizer in its `assets/music/` folder:
[morning_E.yaml](first-light/assets/music/morning_E.yaml),
[morning_F.yaml](the-long-dawn/assets/music/morning_F.yaml) and
[morning_G.yaml](twin-dawn/assets/music/morning_G.yaml). vidgen plays it and, through the
film's `audio:` settings, brings it to -14 LUFS with a -1.5 dB true-peak ceiling;
`fade_out: 1.5` seals the last 1.5 s.

The scores are written by the Python scripts in [music/](music/), which need only PyYAML (it
comes with vidgen):

```bash
python music/compose_EF.py     # writes first-light/.../morning_E.yaml and the-long-dawn/.../morning_F.yaml
python music/compose_G.py      # writes twin-dawn/assets/music/morning_G.yaml
```

Run them from any folder; they write into the films' `assets/music/` folders and overwrite the
scores there. The scripts are the source: edit a script and run it, rather than editing the YAML
by hand. To hear or check a score alone:

```bash
vidgen music check first-light/assets/music/morning_E.yaml
vidgen music render first-light/assets/music/morning_E.yaml --out morning_E.wav
```

If you change the form (the number of bars in a section), change the scene durations and
`data.t0` (each scene's start in the song) in the film's `video.yaml` to match.

### The Long Dawn's music sync

The Long Dawn's pictures follow the sound of its score, not its notes: per-frame loudness,
low-end energy, onsets and a soft beat swell, in
[the-long-dawn/extensions/morningF_sync.js](the-long-dawn/extensions/morningF_sync.js). The
included file was measured from the original master of this score, so the film renders as it is.
After changing `morning_F.yaml`, measure it again (needs `numpy`, `scipy` and `soundfile`:
`pip install numpy scipy soundfile`):

```bash
cd the-long-dawn
vidgen music render assets/music/morning_F.yaml --out morning_F.wav
python tools/sync_make.py morning_F.wav
```

First Light and Twin Dawn need nothing of the kind: their pages keep their own clock from the
bar grid (`data.t0` plus the scene's time).

## The films

**First Light** — 13 scenes of 4 bars (13.87 s); the camera banks and pitches through the
clouds, never turning its heading:
`01_hush` a dark cloud with one hidden ember · `02_cocoon` a collapsing core lit rose from
inside · `03_sixteen` sixteen young stars in a loose ring (the sixteen voices) · `04_breath` a
star breathing out round shells · `05_veil` a curtain backlit amber, shafts through the folds ·
`06_shells` an amber star in nested shells · `07_lanterns` evaporating gas globes with gold rims
· `08_harp` long parallel striations, violet and amber strings · `09_bloom` a rose of gas petals
round a hidden star · `10_cradle` a tilted disk with a dark lane · `11_dawn` first daylight, a
gold-cream wall ahead · `12_newborn` the new star in its cleared cavity · `13_morning` a wide calm
tableau and the end card.

**The Long Dawn** — 12 scenes; the first two are 6 bars (20.8 s), the others 4 bars. Cuts fall on
the score's sections (dawn 0:00, chant 0:41.6, deep 1:37.1, light 2:18.7), and the G-major close
at 2:46.4 is the last scene: `01_veil`, `02_hum`, `03_reflection`, `04_jet`, `05_proplyds`,
`06_front`, `07_abyss`, `08_outflow`, `09_cocoon`, `10_breakout`, `11_disk`, `12_firstlight`.

**Twin Dawn** — 13 scenes of 4 bars on the choir's sections (hum 01–03, call 04–07, canon
08–10, light 11–13): two protostars, a "call" and an "answer", from night to a G-major daybreak:
`01_ink`, `02_embers`, `03_firstecho`, `04_twinjets`, `05_mirror`, `06_proplyds`, `07_front`,
`08_shells`, `09_braid`, `10_cocoon`, `11_breakout`, `12_disk`, `13_daybreak`.

Each film opens with a title card in the left third (`titleCard` of `vidgen/title-cards`) and
ends with an end card carrying the credit "Made with schu-video-generator" and the project's
link (`endCard`).

## Notes on the pictures

- Everything is a function of the song time (`data.t0` plus the scene's clock): no state is
  carried between frames or scenes and all randomness is seeded, so renders repeat and scenes can
  be rendered in any order or in parallel. Every object exists from a scene's first frame.
- The camera flies with roll and pitch only (no yaw input), along smooth fifth-order
  (minimum-jerk) curves. The Long Dawn and Twin Dawn keep a fixed field of view and a rigid
  sky, with no flash.
- First Light and Twin Dawn are finished with `vidgen/three-finish` (ACES tone curve, bloom,
  grade); The Long Dawn has its own linear HDR pass with ACES and a static dither.
- The comments in the scripts keep short notes (v2 … v10b, r2, "Review 1–3") on what each review
  of a film changed.

## What's in this folder

| File | What it is |
|---|---|
| `<film>/video.yaml` | the film: 1080p30 format, a 640×360 preview size, the score as `music:`, and one `web_cut` scene per shot (`data.mode` picks the scene, `data.t0` is its start in the song) |
| `<film>/assets/music/morning_?.yaml` | the film's score, played by vidgen's synthesizer (written by a script in `music/`) |
| [first-light/extensions/morningE.js](first-light/extensions/morningE.js) | First Light's scenes, title and end card (three.js, on `vidgen/three-kit`, `music-time`, `three-finish`, `space-sky`, `title-cards`) |
| [the-long-dawn/extensions/morningF.js](the-long-dawn/extensions/morningF.js) | The Long Dawn's scenes, title and end card (three.js, on `vidgen/three-kit` and `title-cards`) |
| [the-long-dawn/extensions/morningF_sync.js](the-long-dawn/extensions/morningF_sync.js) | The Long Dawn's per-frame music features (data) |
| [the-long-dawn/tools/sync_make.py](the-long-dawn/tools/sync_make.py) | measures `morningF_sync.js` from a WAV of the score |
| [twin-dawn/extensions/morningG.js](twin-dawn/extensions/morningG.js) | Twin Dawn's scenes, title and end card (three.js, on `vidgen/three-kit`, `music-time`, `three-finish`, `space-sky`, `title-cards`) |
| [shared/web_cut.py](shared/web_cut.py) | `web_cut`: a `web` scene with no 0.5 s fade-out, so the cuts land on the bar; each film loads it with `extensions: [../shared]` |
| [music/compose_EF.py](music/compose_EF.py) | writes the scores of First Light (E) and The Long Dawn (F) |
| [music/compose_G.py](music/compose_G.py) | writes the score of Twin Dawn (G) |
| [music/compose_helpers.py](music/compose_helpers.py) | the scripts' shared helpers: chord symbols, bass lines, the sigh motif |
| [.gitignore](.gitignore) | keeps `build/`, `output/` and rendered audio and video out of version control |
