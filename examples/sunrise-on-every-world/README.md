# Sunrise on Every World — a 40-second loop

A vertical music film (1080×1920, 30 fps, 40.0 s) that loops perfectly: the Sun rises over seven worlds in turn —
Mars, Titan, Saturn, Uranus, Earth, the Moon, Venus — and back to Mars. It opens on its most surprising picture, the
blue sunrise on Mars, with the words on the first frame.
Every sky is computed from that world's own air by the generator's scattering model, not painted. The one sentence:
*the sunset on Mars is blue.*

This folder is the film's source, made with
[schu-video-generator](https://github.com/joaopauloschuler/schu-video-generator) (`vidgen`). Music and
picture come from these files only: vidgen's own synthesizer and choir play the score, Chromium draws the pictures;
no samples, no audio or image files. The code and the score were written by an AI agent under the owner's direction.

## Form

90 beats a minute: a beat is 20 frames, a bar 80 frames (2.667 s); 15 bars = 40.0 s = 1200 frames.
Seven `web_cut` scenes, one per world, cut on the bar lines: each world two bars (160 frames), the Earth three
(240). Every scene runs the same page, `extensions/sunrise.js`; `data.world` picks the world and `data.bar` is the
bar the scene starts on (from 0).

| Bars | Time | World | Harmony | On screen |
|---|---|---|---|---|
| 1–2 | 0–5.33 s | Mars (the hook) | D A | Butterscotch sky, the blue glow round the rising Sun over red ground, craters and low hills; on frame 0 the words SUNRISE ON MARS IS BLUE, from 2.5 s the title |
| 3–4 | 5.33–10.67 s | Titan | Bm F#m | Orange haze over a calm methane sea, a small dim Sun |
| 5–6 | 10.67–16 s | Saturn | G D | Looking east over the cloud deck at dawn: the Sun a point at the horizon, the rings coming up out of the haze beside it and climbing over the frame |
| 7–8 | 16–21.33 s | Uranus | C Em | From over the haze: the relief of blue-green decks to a bright horizon, the Sun a point with a glint |
| 9–11 | 21.33–29.33 s | Earth | A, D G | One shot: before sunrise at sea (altocumulus pink from below, a red band at the horizon), then the Sun's disc comes up over the horizon and climbs (from 2.4 s into the shot), the gold glitter path under it |
| 12–13 | 29.33–34.67 s | The Moon | Bm G | From 4 km over a crater field: the light comes down the rims and across the plain, the sky stays black; the Earth a thin crescent 17° up |
| 14–15 | 34.67–40 s | Venus | Em C | Over cracked basalt plains and ridges fading into an amber murk that brightens as the hidden Sun climbs; no Sun disc |

## The science

Each sky is `vidgen/space-air`: single scattering summed exactly along every ray (Rayleigh for the gas, a
Henyey-Greenstein haze), light scattered more often as an isotropic series, an absorbing layer where the world has one.
Under it the world's sea (`vidgen/space-sea`), ground (`vidgen/space-land`) or cloud decks (`vidgen/space-clouds`).

| World | What is modelled | Real (from published values) | Approximated or a look |
|---|---|---|---|
| Earth | the module's Earth air with a 300 DU ozone layer; sea, altocumulus at 4.2–4.7 km, cirrus | gas and haze depths, scale height 8.9 km, ozone keeping the dawn blue; a low Sun reddened by the long path; a deck at 4 km is lit (pink, from below) while the sea is still in the world's shadow; the Sun's disc at its true size (0.533°, 17 pixels of the 1080×1920 frame through the shot's 52° lens), in the colour the air on its ray leaves it | cloud densities (the module's); the sea's colour; the clouds drift at 220 m/s: the time-lapse's wind (the Sun's 5° take 20 minutes); the disc is drawn again over the module's (whose film look leaves a low Sun hardly brighter than the sky) at 5–28 whites with a lens's glare round it; refraction's lift and flattening of the disc on the horizon are left out |
| Moon | the module's vacuum (optical depth ~1e-6) | no twilight: the sky is black before and after sunrise, and the light reaches the high rims first; the Earth 1.9° across, placed as seen from 20° N, 72° W on the near side (17° up, azimuth 96°), lit by the same Sun 16° away in the sky: a crescent ~2 % lit; at 20° N the Sun climbs slanting to the right (0.36° of azimuth a degree) | the ground is the module's Moon lookalike, not a real map; the camera is opened 3.2 stops for the ground against the light; the stars are drawn at a third of the module's strength (a camera exposed for sunlit ground records none) |
| Venus | two layers: the overcast as the lamp (the model's light stands 70° up, with no disc and no shadows, coloured [1, 0.45, 0.10]), under it a clear gas built here: Rayleigh [0.5, 0.9, 2.0], haze 0.3, g = 0.5, scale height 15.9 km | dim, orange, diffuse light with almost no blue (Venera 9–14: almost nothing below 0.5 µm reaches the ground): that measured colour is the lamp's; the light comes from the whole overcast, not from the Sun's place; the air under the clouds (below ~48 km) is clear gas whose Rayleigh scattering hides the ground within kilometres; the Sun rises in the west (Venus turns backwards; a solar day is ~117 Earth days); the light through the overcast grows as the sine of the Sun's height (4° to 14°: 3.5 times over the shot, shown as it is) | the real gas has Rayleigh depths of about 7, 13, 30 (red, green, blue: CO₂ at 92 bar), the model's series cannot carry that, so the depths are effective ones (the murk is thinner than the real one); the lamp's height and colour numbers; exposure −0.5 stop; rock brightness and the relief (basalt plains with ridges: a lookalike) a look |
| Mars | the module's dusty-season Mars preset (3× the world's dust, a narrow forward lobe) | a butterscotch sky and a blue glow round a low Sun: dust grains about the light's wavelength throw blue forward more than red (Viking, Pathfinder, Spirit, Opportunity, Curiosity) | the lobes' strengths are the module's choice for the look; the ground is the module's Mars lookalike |
| Titan | an air built here: haze [1.1, 1.25, 1.4] absorbing [0.04, 0.28, 0.9], g = 0.65, scale height 40 km; a sea with index 1.27 and g = 1.352 m/s² | an orange haze that absorbs blue (Huygens DISR, 2005); liquid methane seas (Ligeia Mare is mostly methane; Kraken Mare has more ethane); waves slow and low under Titan's gravity | the measured haze depth is ~4.5 at 531 nm; an effective 1.1–1.4 is used for the same reason as Venus, so the Sun disc and its glitter still show (in reality they would be faint or gone) |
| Saturn | the module's giant air (`giantAir`) and decks (`giantSky`, bands 40× narrower than true: the module's stated look); the rings traced here | ring radii in Saturn radii: C 1.239–1.527, B 1.527–1.951, Cassini Division 1.951–2.025, A 2.025–2.267 with the Encke gap at 2.214, F at 2.326; optical depths C 0.05–0.3, B 1–3+, Cassini 0.1, A 0.6→0.4; single scattering on the lit face; the planet's (oblate) shadow on the rings (not in this view); the rings' light is dimmed by the air on its way to the camera and added to the sky's own (as the Moon in a day sky), so they go out in the haze at the horizon; from 20° N they meet the horizon due east and climb to the south | ring albedos and phase, the fine ringlets (noise), the decks' heights |
| Uranus | the module's ice-giant air and decks | methane absorbs red, hydrogen scatters blue: a blue-green sky | the decks' look and heights (the module's) |

**The Sun from each world** (angular diameter 0.533° / distance; light 1 / distance²). Each camera opens up by the
light it lacks (`ev = log2(1/light)` on the film exposure), so the dimmer worlds are shown as a camera there would show
them; the disc's size is true.

| World | Distance (AU) | Sun's diameter | Light (Earth = 1) | Camera opened |
|---|---|---|---|---|
| Earth, Moon | 1.000 | 0.533° (32′) | 1 | Earth: 0 stops, closing 0.8 through the shot; Moon: +3.2 for the ground against the light |
| Venus | 0.723 | 0.737° (44′), not drawn | 1.91 above the clouds (a few % reach the ground) | a stated exposure (−0.5 stop on the model's light) |
| Mars | 1.524 | 0.350° (21′) | 0.43 | +1.2 stops, closing 1.0 stop through the shot as the Sun climbs (0.9° to 3.2°) |
| Titan, Saturn | 9.54 | 0.056° (3.4′) | 0.011 (1/91) | +6.5 stops |
| Uranus | 19.19 | 0.028° (1.7′) | 0.0027 (1/368) | +8.5 stops |

**Time-lapse.** Each sunrise is sped up: the Sun climbs 4–12° in one shot (on Earth 5° takes ~20 min at the
equator, on the Moon 3.7° ~7 hours, on Venus 10° about three Earth days).

**Sources.** Values are from the published literature as known to the author (an AI agent) and were *not* re-opened
in this session: Venera 13/14 spectrophotometry (Ekonomov, Moshkin et al., 1983–84); Huygens DISR (Tomasko et al.,
Nature 2005); Mars sky and blue sunset (Lemmon et al., Pathfinder 1999 and MER/MSL papers); Saturn's ring structure
(Voyager and Cassini occultations; Colwell et al. and Cuzzi et al. in *Saturn from Cassini-Huygens*, 2009); Uranus's
methane absorption (Karkoschka; Sromovsky); planetary radii and distances from the NASA planetary fact sheets. A person
should check the rounded numbers against these before calling the film exact.

## How the loop closes

- **Picture.** Song time T = bar × 8/3 + t, wrapped to 40 s; every shot is a function of T alone, so the frame after
  the last is frame 0. The film was built from the Earth on and then turned six bars (picture and score together) to
  open on Mars: the seam is now the cut from Venus to Mars, a cut like the six others, and the Earth's three bars are
  one shot. The hook's words stand on frame 0 (Venus's are gone 0.45 s before the cut); the grain is seeded by T.
- **Music.** `loop: true` renders the score circularly (tails past bar 15 sound at the start of bar 1); the sections
  are the same bars in the same order round the circle, starting at Mars. Venus's last bar (C) steps up into Mars's D.
  No fades.
- **Proof** (`tools/loopcheck.py`, measured when the film was made; the commands are under Render): frame 0 against the `seam` variant's frame 0 (song time 40 s): mean difference
  0.000, max 0 (identical). Audio: −14.0 LUFS, true peak −1.9 dBTP; the seam's sample step 0.0027 (median elsewhere
  0.0052): no click; the level steps 6.8 dB there (Mars's kick on the downbeat; the largest step elsewhere is 9.1 dB).
- **A level glide.** Over land (Mars, the Moon, Venus) the camera flies at one height: the shot's height over the mean
  of the ground under its whole path. (Following the ground under it made the Moon shot bob over every crater: up to
  3.8 pixels a frame of the 1080×1920 picture; now under 0.04.)
- **Parallax.** The camera trucks right and yaws right in every shot: ground, sea, clouds and stars all move left
  (the Earth's clouds drift left on the wind as well).

## The score

[assets/music/sunrise_worlds.yaml](assets/music/sunrise_worlds.yaml): 90 BPM, D major, one section per world. A men's
choir in its low-middle range sings the motif on a dark *oh* (on Mars A3 … B3 | C#4 … A3), doubled an octave down by
legato cellos, over a hummed men's choir pad; cellos' spiccato pulse, double basses, a sub, a synth pad, horns; a
half-time kick; taiko, tam-tam, crash, snare and a cymbal swell. Bar 1 (Mars) opens on a dark tam-tam and taiko hit.
The loop was written from the Earth on and turned six bars to open on Mars. The Moon's two bars have no drums (no air).
Choir range E3–D4 for the motif, C3–E4 for the pad (E4 once, hummed, on Venus); nothing melodic above D4.
Mix: 57 % of the power in 250 Hz–2 kHz, −14 LUFS, true peak −1.9 dBTP.

The score is written by hand (there is no composing script): edit the YAML and render again. vidgen synthesizes it
on the first render and caches it in `build/music`; `video.yaml` plays it once with `loop: true`, no fades, and
brings the mix to −14 LUFS with a −1.5 dB true-peak ceiling. To hear or check the score alone:

```bash
vidgen music check assets/music/sunrise_worlds.yaml
vidgen music render assets/music/sunrise_worlds.yaml --out sunrise_worlds.wav
```

If you change the form (a section's bars), change the scene durations and each scene's `data.bar` in `video.yaml`
to match, and `SHOTS` (each world's `start` and `dur`) in `extensions/sunrise.js`.

## Render

From this folder, with `vidgen` on your `PATH` and Chromium installed once (`python -m playwright install chromium`;
Windows: `py -m playwright install chromium`):

```bash
vidgen validate .
vidgen render .                 # output/sunrise_on_every_world.mp4, 1080x1920
```

The score is in `assets/music/`, so nothing has to be made first. A frame costs about 3 s at 1080×1920 on 2 cores
with software GL, so the full render takes about an hour there; on a machine with more cores,
`vidgen render --jobs auto .` draws scenes in parallel. `video.yaml` sets
`render: {intermediate: compact, keep_intermediates: false}`: each scene's frames clip is kept smaller than lossless
and deleted once the scene is rendered. Quick looks before that:

```bash
vidgen render --draft .                     # 270x480 at 15 fps
vidgen render --preview .                   # 360x640 at 30 fps
vidgen still . --scene earth --at 3.6       # one frame of the Earth shot
```

Two variants: `seam` draws the first scene with its clock fifteen bars on (the loop check below), `clean` draws the
Moon, Mars and Saturn without the words (stills for a cover picture): `vidgen render --variant clean .` or
`vidgen still . --variant clean --scene saturn --at 3.6`.

**Checking the loop** (numpy, Pillow and FFmpeg, which come with vidgen): the film's frame 0 against the `seam`
variant's frame 0 (song time 40 s, the frame after the last), then the sound across the seam.

```bash
vidgen still . --scene mars --frame 0 --out exports/a
vidgen still . --variant seam --scene mars --frame 0 --out exports/b
python tools/loopcheck.py picture exports/a/mars_0000.000s.png exports/b/mars_0000.000s.png
vidgen render --audio-only .
python tools/loopcheck.py audio output/sunrise_on_every_world.wav
```

The tool prints plain numbers (no pass or fail): identical frames give a mean difference of 0.000; for the sound,
the level, sample and spectrum steps across the seam beside those at the other bar lines (`--sections` defaults to
the score's sections, 2,2,2,2,1,2,2,2 bars). On Windows use `py` for `python`.

## What's in this folder

| File | What it is |
|---|---|
| [video.yaml](video.yaml) | seven `web_cut` scenes (one per world), the looping cue, −14 LUFS, the `seam` and `clean` variants |
| [extensions/sunrise.js](extensions/sunrise.js) | the whole picture (one three.js module on vidgen's `vidgen/space-air`, `space-sea`, `space-land`, `space-clouds`, `space-bodies`, `space-sky`, `three-finish` and `music-time`): the airs, the shots, Saturn's rings, the words (each world's name large, a rule in the colour of its light, one line) |
| [extensions/webcut.py](extensions/webcut.py) | `web_cut`: a `web` scene without the 0.5 s fade-out, so the cuts land on the bar |
| [assets/music/sunrise_worlds.yaml](assets/music/sunrise_worlds.yaml) | the score: 90 BPM, D major, 15 bars, `loop: true`, played by vidgen's synthesizer and choir |
| [tools/loopcheck.py](tools/loopcheck.py) | the seam's numbers, picture and sound |
| [.gitignore](.gitignore) | keeps `build/`, `output/`, `exports/` and rendered audio and video out of version control |

## Known limits (generator)

- `vidgen/space-land`: below ~300 m over relief, distant terrain is drawn as blocky horizontal streaks (any sun
  height, any aspect); the land shots fly at 400 m.
- `vidgen/space-air`: deep airs (Venus, Titan) cannot be given their measured depths (the multiple scattering is a
  series). With a low Sun in a strongly absorbing air the dome's sky just over the horizon is darker than the far
  ground's haze from `space-land` (a dark band); the Venus shot avoids it with the overcast as a high lamp.
- `vidgen/space-land`: the rims of small craters against the light are drawn as rows of bright specks (the Moon shot).
- The film exposure lifts the twilight up to 16 stops: with Saturn's rings in the frame before sunrise the picture
  burns white; the Saturn shot starts with the Sun at −0.4°.
