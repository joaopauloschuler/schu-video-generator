# Sunrise on Every World — the 3-minute film

A landscape music video (1920×1080, 30 fps, 3:01.3) grown from the 40-second vertical loop of the same name
([examples/sunrise-on-every-world](../sunrise-on-every-world/README.md), "the Short" below): a journey through
sunrises on seven worlds. It opens on Mars, goes to Saturn, Titan, Venus, Jupiter and Uranus, a whole sunrise on each
in one continuous shot, and comes home to the Earth's sea for the last sunrise and the end card. Every sky is computed
from that world's own air by the generator's scattering model, not painted.

This folder is the film's source, made with
[schu-video-generator](https://github.com/joaopauloschuler/schu-video-generator) (`vidgen`). Music and picture come
from these files only: vidgen's own synthesizer and choir play the score, Chromium draws the pictures; no samples, no
audio or image files. The code and the score were written by an AI agent under the owner's direction, grown from the
Short's.

## Form

90 beats a minute: a beat is 20 frames, a bar 80 frames (8/3 s); **68 bars = 181.33 s = 5440 frames**. Seven
shots, one per world, each a `web_cut` scene cut on a bar line: the camera's moves (yaws, cranes, tilts, zooms)
happen inside a shot, so no cut inside a world exists to make the Sun jump. Where the Sun shows on both sides of a cut
between worlds, it stands in the same place on screen (a match cut on the Sun; `node tools/sun_cuts.mjs` measures
it). Every scene runs the same page, `extensions/sunrise.js`; `data.shot` picks the world and `data.bar` is the bar
the scene starts on (from 0), checked by the page against its own `SHOTS` table.

| Bars | Time | World (shot) | Score sections | Harmony | Picture |
|---|---|---|---|---|---|
| 1–10 | 0:00 | Mars (`mars`) | `open`: hum, cellos, a swell; `mars`: the hit on bar 3, the theme (choir and cellos), the pulse | G A, D A Bm G D A G A | The title over the butterscotch sky; the blue glow, then the Sun's limb clears the far plain on bar 3 with a lens's glare and a lift of the picture; a glide over the plain and a crater |
| 11–22 | 0:27 | Saturn (`saturn`) | `build`, `lift` (the first peak), `rings` | G D Em A, D A Bm G, D A G D | The Sun where Mars's was, the rings coming up out of the haze beside it; a 112° turn to the south, a crane up from the cloud tops (92 → 115 km), a tilt up (2.5° → 27°) and a widening (48° → 76°): the rings' whole arch across the width of the picture |
| 23–30 | 0:59 | Titan (`titan`) | `titan`: horns and a low choir in unison, no kick | Bm F#m G D Em Bm C A | 10 m over a methane sea; a turn brings the small red Sun and its glitter in from the right; a crane up to 500 m |
| 31–36 | 1:20 | Venus (`venus`) | `venus`: taiko, low horns, a choir on "ooh" | Bm G Em C Bm A | An orange murk over basalt plains, brightening; no Sun disc; a crane up and a tilt to the overcast |
| 37–46 | 1:36 | Jupiter (`jupiter`) | `rise` (rolls, a riser), `peak` (the grandest: the theme on "aah" with everything) | Em A, D A Bm G D A G D | Just over the cloud tops at dawn: a cream zone beside a red-brown belt running to the horizon under the Sun, heaped cells and rifts down to the dark deck, the small Sun (0.103°) coming up; a slow rise |
| 47–54 | 2:03 | Uranus (`uranus`) | `uranus`: a bar of near silence, a far pad, the hum | C Em C Em Am Em G A | The Sun where Jupiter's was: a level blue-green deck with bright companions of methane ice rising out of it, the faintest Sun (1.7′) |
| 55–68 | 2:24 | Earth (`earth`) | `wait` (the dominant), `home` (the resolution), `coda` | A A G A, D A Bm G, D A G D G D | The sea before sunrise; the Sun's limb clears it on the downbeat of bar 59 under where Uranus's Sun stood; a crane up into the morning; the end card |

### Camera and words

One continuous shot per world: the camera's moves (yaws, cranes, tilts, zooms) happen inside the shot, never across a
cut. Constant speeds; cranes, tilts and zooms eased in and out over their window of the shot; over land a level glide
at the mean height of the ground under the whole path (never following the ground under it); in every shot the camera
yaws right and trucks right or pushes ahead, so stars, clouds, sea and ground all move left (the winds blow to the
left too). The music moves neither the camera nor the brightness; the one lift of the picture is Mars's, once, as the
Sun's limb clears the plain.

Each world's shot carries its name large (wide capitals, 119 px of the 1080), a rule in the colour of its light and
one line under it, low on the left (the right two thirds stay clear for the horizon and the Sun). They come up 1.2 s
into the shot and go at 9.5 s; on Mars they follow the title (SUNRISE ON EVERY WORLD, 1.4–8.0 s, then the name
8.8–18.5 s). The end card (the title, "made with schu-video-generator" and the repository link) stands in the upper
half of the last shot from 9 s before the end, over a soft dark veil, the Sun under it.

| World | Line |
|---|---|
| Mars | The sunrise on Mars is **blue** |
| Saturn | The **rings** arch across the sky |
| Titan | A sea of liquid **methane** under an orange haze |
| Venus | The Sun rises in the west, **unseen** behind the clouds |
| Jupiter | Clouds of **ammonia** ice under a Sun a fifth as wide |
| Uranus | Methane takes the red: a **blue-green** sky |
| Earth | The low Sun turns **gold**: air scatters the blue away |

### The Sun at the cuts

Measured by `node tools/sun_cuts.mjs` (the page's own camera and Sun, projected; x from the left, y from the top of
the 1920×1080 frame) and checked on full-size stills of those frames (the brightest point):

| Cut | Bar | Last frame before | First frame after | Jump |
|---|---|---|---|---|
| Mars → Saturn | 11 (0:26.67) | (1150, 601), the Sun +0.10°; found at (1149.1, 601.9) | (1150, 601), the Sun −0.40°: a point over the haze; the brightest pixel near it at (1150, 600) | 0.4 px |
| Saturn → Titan | 23 (0:58.67) | off screen (the camera has turned 112° to the arch) | off screen to the right (Titan's turn brings it in after ~4 s) | none seen |
| Titan → Venus | 31 (1:20.00) | (1166, 460), the Sun +11° | Venus draws no disc (the overcast is the light) | none seen |
| Venus → Jupiter | 37 (1:36.00) | no disc | (1294, 620), the Sun −0.40°; found at (1293.5, 619.5) | none seen |
| Jupiter → Uranus | 47 (2:02.67) | (1100, 469), the Sun +6.0°; the brightest pixel near it at (1100, 468) | (1100, 470), the Sun −0.60°; found at (1099.5, 469.5) | 0.8 px |
| Uranus → Earth | 55 (2:24.00) | (919, 332), the Sun +6.0°; found at (918.3, 331.3) | under the horizon (−3.6°), not seen; its azimuth at x = 914, where it rises | none seen |

No world has more than one shot, so no cut falls inside a world.

## The science

Each sky is `vidgen/space-air`: single scattering summed exactly along every ray (Rayleigh for the gas, a
Henyey-Greenstein haze), light scattered more often as an isotropic series, an absorbing layer where the world has one.
Under it the world's sea (`vidgen/space-sea`), ground (`vidgen/space-land`) or cloud decks (`vidgen/space-clouds`).
The Short's numbers are carried over unchanged; the rows marked *new* are this film's (Jupiter is new, the Moon is
not in this film).

| World | What is modelled | Real (from published values) | Approximated or a look |
|---|---|---|---|
| Earth | the module's Earth air with a 300 DU ozone layer; sea, altocumulus at 4.2–4.7 km, cirrus | gas and haze depths, scale height 8.9 km; before sunrise (the Sun 3.6° under the horizon) the band over the horizon is red and the sky above it blue: ozone's Chappuis band takes the orange from the long twilight path; the Sun's disc at its true size (0.533°: 18 pixels of 1080 through the 32° lens); its limb clears the sea at −0.44° (the dip of the horizon from 28 m, 0.17°, and the Sun's radius, 0.27°), on the downbeat of bar 59 | cloud densities (the module's); the sea's colour; the clouds drift at 220 m/s (the time-lapse's wind); the disc drawn again over the module's at 5–28 whites with a lens's glare; refraction (which lifts the low Sun ~0.5° and flattens it) left out |
| Venus | the overcast as the lamp (the model's light 70° up, no disc, no shadows, coloured [1, 0.45, 0.10]); under it a clear gas built here (Rayleigh [0.5, 0.9, 2.0], haze 0.3, g = 0.5, scale height 15.9 km) | dim, orange, diffuse light (Venera 9–14); the light comes from the whole overcast; the Sun rises in the west (Venus turns backwards); *new:* the light through the overcast grows as the sine of the Sun's height (2° to 16°: 8 times over the visit) | effective depths (the real Rayleigh depths are about 7, 13, 30; the series cannot carry them); *new:* the camera closes 2 of the 3 stops of that growth, so a quarter of the change is shown |
| Mars | the module's dusty-season Mars preset | a butterscotch sky, a blue glow round a low Sun (Viking, Pathfinder, Spirit, Opportunity, Curiosity); *new:* from 900 m the visible horizon (the far plain, lower than the ground under the camera's path) lies about 1.6° under the horizontal (the dip over a smooth sphere would be 1.3°), so the Sun's upper limb (0.175° over its centre) clears it with the centre at about −1.8° (bar 3), and the whole disc stands over it from about −1.4° | the lobes' strengths are the module's; the ground a lookalike; the Sun climbs only −2.275° → +0.1° (above about 0.8° the module draws the glow as a white blob and loses the disc: the first version's late white blob, so the film leaves Mars before that); the camera closes 0.8 stop over the visit; *look pass:* a lens's glare round the Sun (a soft bluish-white halo a few discs wide, drawn here) arrives within 0.3 s of the limb clearing, with a burst and an 8 % lift of the picture that settle in a second: a camera's answer to the first sliver of the disc, not a thing in the sky |
| Titan | an air built here: haze [1.1, 1.25, 1.4] absorbing [0.04, 0.28, 0.9], g = 0.65, scale height 40 km; a sea with index 1.27 and g = 1.352 m/s² | an orange haze that absorbs blue (Huygens DISR, 2005); liquid methane seas; slow, low waves | the haze's effective depth 1.1–1.4 (measured ~4.5 at 531 nm), so the Sun and its glitter still show |
| Jupiter (*new*) | the module's giant air (the world's thin air made 8× deeper: as much gas over level 0 as over the Earth's sea) and decks at 14° N (`giantSky("jupiter")`: the planet's own band colours, cream zones and tan belts), no storm towers, no lightning | the Sun 0.103° across (5.20 AU) with 1/27 of the Earth's light; the visible cloud tops are ammonia ice (the upper deck, near 0.5–1 bar); hydrogen over them scatters blue, so the sky over the decks is blue-grey and the low Sun's light warm | the decks' heights and spacing (the module's look: a deep deck, the main deck 63–90 km over level 0, a haze at 168–175 km), the bands drawn 50× narrower than true so that a zone and a belt both lie in the picture; the decks' shapes (heaped cells 14 km wide drawn out 6× along the jets, rifts to the deep deck: after the turbulent belts seen from Voyager to Juno, not measured sizes); the camera 4–22 km over the main deck's top; the scale height (112 km) is the module's |
| Saturn | the module's giant air and decks (bands 40× narrower than true: the module's stated look); the rings traced here | ring radii (C 1.239–1.527, B 1.527–1.951, Cassini Division 1.951–2.025, A 2.025–2.267, Encke gap 2.214, F 2.326 Saturn radii); optical depths (C 0.05–0.3, B 1–3+, Cassini 0.1, A 0.6→0.4); single scattering on the lit face; the planet's shadow on them; their light dimmed by the air and added to the sky's; from 20° N the arch meets the horizon in the east and the west and stands highest toward the equator (south) | ring albedos and phase, the fine ringlets (noise), the decks' heights and shapes (a soft, nearly closed deck in long streaks under more haze than Jupiter's: Saturn's muted look, not measured sizes); the camera's crane from 92 to 115 km over the module's level 0; the last lens is 76° tall (107° wide), which stretches the picture's edges |
| Uranus | the module's ice-giant air and decks; *look pass:* the main deck closed and level, and a fourth deck of sparse bright clouds rising out of it (38–51 km over level 0, the main deck's top at 41 km; a tenth of the sky) | methane absorbs red, hydrogen scatters blue: a blue-green sky; Uranus is the blandest of the giants, with a few discrete bright clouds of methane ice over the main deck (Voyager 2, then Hubble and Keck) | the decks' look and heights (the module's); the bright clouds' size (about 25 km: the real ones are hundreds to thousands of km across), height and number; they cast no shadow on the deck (see Known limits) |

**The Sun from each world** (angular diameter 0.533° / distance in AU; light 1 / distance²). Each camera opens up by
the light it lacks (`ev = log2(1/light)` on the film exposure); the disc's size is true.

| World | Distance (AU) | Sun's diameter | Light (Earth = 1) | Camera opened |
|---|---|---|---|---|
| Earth | 1.000 | 0.533° (32′) | 1 | 0 stops, closing 1 over the sunrise |
| Venus | 0.723 | 0.737° (44′), not drawn | 1.91 above the clouds (a few % reach the ground) | a stated exposure (−0.5 stop on the model's light, then closing 2 stops of the growth) |
| Mars | 1.524 | 0.350° (21′) | 0.43 | +1.4 stops, closing 0.8 over the visit |
| Jupiter | 5.203 | 0.103° (6.1′) | 0.037 (1/27) | +4.8 stops |
| Titan, Saturn | 9.54 | 0.056° (3.4′) | 0.011 (1/91) | +6.5 stops |
| Uranus | 19.19 | 0.028° (1.7′) | 0.0027 (1/368) | +8.5 stops |

**Time-lapse.** Every sunrise is sped up: the Sun climbs 2.4–14° in a visit of 16 to 37 s (on the Earth 11° take
about 45 minutes at the equator, on Mars 2.4° about 10 minutes, on Venus 14° about four and a half Earth days).

**Sources.** As the Short's README: values from the published literature as known to the author (an AI agent),
*not* re-opened in this session: Venera 13/14 spectrophotometry (Ekonomov, Moshkin et al., 1983–84); Huygens DISR
(Tomasko et al., Nature 2005); Mars sky and blue sunset (Lemmon et al., Pathfinder 1999 and MER/MSL papers); Saturn's
rings (Voyager and Cassini occultations; Colwell et al. and Cuzzi et al. in *Saturn from Cassini-Huygens*, 2009);
Jupiter's ammonia-ice upper clouds (the Galileo probe, 1995; West et al. in *Jupiter: The Planet, Satellites and
Magnetosphere*, 2004); Uranus's methane absorption (Karkoschka; Sromovsky); ozone and the blue twilight (Hulburt, 1953); planetary radii and
distances from the NASA planetary fact sheets. A person should check the rounded numbers against these before
calling the film exact.

## The score

[assets/music/sunrise_long.yaml](assets/music/sunrise_long.yaml): 90 BPM, D major, 68 bars, thirteen sections,
shaped for the new order. The Short's motif (a long note, a step up, a fall: on Mars A3 … B3 | C#4 … A3) and its
sound (a low men's choir on a dark "oh", doubled an octave down by legato cellos, over a hummed men's choir pad) are
developed: a striking opening on Mars (two bars of hum, rising cellos, a timpani roll and a swell under the title,
then tam-tam, taiko and crash as the Sun's limb clears the plain, and the theme with the pulse); the first peak at
Saturn (the lift, on "oh", as the camera turns to the arch); a breath on Titan (the horns and a low choir in unison,
no kick); Venus dark and gathering; two bars of rolls and a riser over Jupiter's dark decks, then the grandest moment
(the peak: the theme on "aah", a second choir on the horns' line, horns, taiko, timpani, two tam-tam strokes); a bar
of almost nothing at Uranus; the dominant waiting over the Earth's sea, the resolution on the Sun's limb, and the
Mars opening again, softer, in the coda; the last chord dies before the end. Choir E3–D4 for the motif, F#2–D4 for
the pads, B2–G3 for the second choir: nothing sung above D4. The music moves neither the camera nor the picture's
brightness (no pulse on the kick: a sunrise holds still).

The score is written by hand (there is no composing script): edit the YAML and render again. vidgen synthesizes
it on the first render and caches it in `build/`; `video.yaml` plays it once with no fades and brings the mix to
−14 LUFS with a −1.5 dB true-peak ceiling.

Measured when the film was made (`vidgen music check` on the score; the film's mix from a draft render):

| Measure | Value |
|---|---|
| Film mix | −14.0 LUFS integrated, true peak −1.9 dBTP (the render's report; −1.8 dBTP measured again on the draft's AAC audio decoded), loudness range 9.0 LU |
| Bands (film mix) | 15.8 % of the power under 150 Hz, 20.8 % 150–250 Hz, **63.1 % 250 Hz–2 kHz** (the mid-range carries on phones), 0.3 % 2–5 kHz, ~0 above; section levels in the mix (RMS): open −23.1, mars −16.4, lift −15.1, titan −19.1, venus −21.3, rise −21.7, **peak −13.9**, uranus −24.7, home −16.0, coda −20.7 dBFS |
| Sections (score, LUFS before normalising) | open −32.9, mars −27.1, build −26.9, **lift −25.8** (the first peak), rings −27.1, titan −29.4, venus −31.7, rise −32.3, **peak −24.5** (the grandest), uranus −33.4, wait −32.1, home −26.7, coda −31.3 |
| Builds and peaks | the build's second half +0.4 dB and +6.0 dB brighter; the lift +1.1 dB over the build; the rise's second half +4.9 dB, +11.8 dB brighter; the peak +7.8 dB over the rise and 1.3 dB over Saturn's lift |
| Key | 95 % of the pitched sound on D major's notes; every part fits every chord |
| Score peaks | true peak −11.1 dBTP before normalising; highs (above 5 kHz) −37 dB under the whole: smooth |
| What the check flags | steadiness (the 3 s loudness swings 9.1 dB; limit 8) and the voice range in the peak (−25.0 dB, limit −26): both are for a bed under narration; this film has none, and the quiet opening and Uranus are meant |

## Render

From this folder, with `vidgen` on your `PATH` and Chromium installed once (`python -m playwright install chromium`;
Windows: `py -m playwright install chromium`):

```bash
vidgen validate .
vidgen render .                 # output/sunrise_on_every_world.mp4, 1920x1080, 30 fps
```

The score is in `assets/music/`, so nothing has to be made first. Quick looks before the full render:

```bash
vidgen render --draft .         # 480x270 at 15 fps
vidgen render --preview .       # 640x360 at 30 fps
vidgen still . --scene earth --at 12
vidgen render --variant clean . # the pictures without the words (stills for a cover picture)
```

To check or hear the score alone:

```bash
vidgen music check assets/music/sunrise_long.yaml
vidgen music render assets/music/sunrise_long.yaml --out sunrise_long.wav
vidgen render --audio-only .
```

**Times on 2 cores with software GL.** The 480×270 draft at 15 fps took about 18 minutes with the score already
made (about 5 more minutes the first time, to synthesize it): 1.55 s a frame over Mars's ground (at the draft's size
the `fine` quality has four times the height-map cells), 0.24 s over the Earth's sea, 0.09–0.19 s elsewhere.
Full-size frames cost about 3.4 s over Mars's ground, 3.6 s over the Earth's sea and 1.5–2 s on Titan, Saturn and
Uranus, so the whole film (5440 frames) is estimated at about **4 to 4.5 hours** there. On a machine with more cores,
`vidgen render --jobs auto .` draws scenes in parallel. `video.yaml` sets
`render: {intermediate: compact, keep_intermediates: false}`: each scene's frames clip is kept smaller than lossless
and deleted once the scene is rendered.

If you change the form (a shot's bars), change `SHOTS` (and `VISITS`, whose bars must still cover their shots) in
`extensions/sunrise.js`, then the scene's `duration` (bars × 8/3) and `data.bar` in `video.yaml`, and the score's
sections to match; the page refuses to start when `data.bar` does not match its table. If you change a shot's look,
run `node tools/sun_cuts.mjs` (Node 18 or later; no browser) to see where the Sun stands on both sides of every cut.

## What's in this folder

| File | What it is |
|---|---|
| [video.yaml](video.yaml) | seven `web_cut` scenes (one per world), the music cue (played once, no fades), −14 LUFS, the `clean` variant |
| [extensions/sunrise.js](extensions/sunrise.js) | the whole picture (one three.js module on vidgen's `vidgen/space-air`, `space-sea`, `space-land`, `space-clouds`, `space-sky`, `three-finish` and `music-time`): the visits and shots, the airs, Saturn's rings, the Sun's disc over the Earth's sea, the glare round Mars's Sun, the giants' cloud looks (`GIANT_LOOK`), the words. Its tables and camera sit between the `pure: begin` and `pure: end` markers, which `tools/sun_cuts.mjs` reads |
| [extensions/webcut.py](extensions/webcut.py) | `web_cut`: a `web` scene without the 0.5 s fade-out, so the cuts land on the bar |
| [assets/music/sunrise_long.yaml](assets/music/sunrise_long.yaml) | the score: 90 BPM, D major, 68 bars, played by vidgen's synthesizer and choir |
| [tools/sun_cuts.mjs](tools/sun_cuts.mjs) | the Sun's place on screen on both sides of every cut (`node tools/sun_cuts.mjs`, `--every 2` for a track through every shot) |
| [.gitignore](.gitignore) | keeps `build/`, `output/`, `exports/` and rendered audio and video out of version control |

The page uses only the modules' documented options and returns (`sky.uniforms` and `sky.model.H` of `vidgen/space-air`,
`heightAt` of `vidgen/space-land`, the deck options `giantSky()` returns, which it changes per world before passing
them to `clouds()`); it overrides no internal field of a generator module.

## Known limits (generator)

- `vidgen/space-air` / `space-land` on Mars: above about 0.8° the module draws the Sun's blue glow as a large white
  blob and the disc is lost in it (the first version's late white blob); the film keeps Mars's Sun under +0.1° and
  leaves before. Before the limb clears, the brightest place on the horizon is the glow (centred on the Sun's
  azimuth), so the Sun arrives where the eye already looks.
- `vidgen/space-clouds`: storm towers on a giant are drawn as smooth round cylinders, and a lightning flash lights
  the whole deck white: the first version left Jupiter out for that. This one shows Jupiter with neither (dawn over
  the cloud tops); the three giants' decks are the same module's, each given its own field, shapes and wind's heading in
  `GIANT_LOOK` (and Uranus a fourth deck): looks after what is seen of each world, not measured cloud sizes.
- `vidgen/space-land`: below ~300 m over relief distant terrain turns to blocky streaks (the land shots fly at
  700 m and more). At grazing light the `standard` quality drew the far plain's own shadows on Mars as blocky patches;
  Mars's ground is drawn at `fine`, which costs more per frame.
- `vidgen/space-sea` at the `fast` quality drew Titan's glitter as a regular dotted grid; Titan's sea is drawn at
  `standard`.
- `vidgen/space-clouds` draws an upper deck's shadow on a lower deck as one copy of the cloud's outline, moved to
  where the Sun's ray through the middle of the upper deck lands. With Uranus's bright clouds floating 1–18 km over
  the main deck and the Sun 2.6° up (2:13), that was a dark oval 207 km nearer the camera than its cloud (the cloud
  384 km away, the oval 180 km), where a true shadow is a streak from 22 to 391 km joined to the cloud: it read as a
  shadow without a cloud. The clouds now rise out of the main deck, for which the module draws no such copy: no
  shadow of them lies on the deck at all (a real one would be a long streak toward the camera at this low Sun).
- `vidgen/space-air`: deep airs (Venus, Titan) cannot be given their measured depths (the series); the film exposure
  lifts twilight up to 16 stops (Saturn's rings before sunrise burn white, so the Saturn visit starts at −0.4°).
- The Sun at the cuts is measured from the page's camera and checked on stills; a frame of the rendered film may
  differ by a pixel (antialiasing, the glare).
