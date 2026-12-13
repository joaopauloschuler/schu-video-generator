# Climbing from Saturn

A music video (1920×1080, 30 fps, 3:00, no narration): one continuous flight from inside Saturn's clouds to its rings.
The camera starts between two cloud decks 83 km under the 1-bar level, skimming the lower one while lightning glows in
it, rises through the ammonia ice cloud, breaks out under a blue hydrogen sky with a low Sun and climbs to 150 km. There
it levels off and flies north under the rings, their arch rising overhead; then it climbs out of the gas toward the
rings' sunlit face, comes down over the B ring, the Cassini Division and the A ring, and skims the A ring's ice 30 m
over its middle plane, heading away from the planet. After a while it turns and looks back: Saturn rises over its
rings. The film ends there, still skimming.

Made with [schu-video-generator](https://github.com/joaopauloschuler/schu-video-generator) (`vidgen`). Music and
picture come from these files only: vidgen's own synthesizer and choir play the score, Chromium draws the pictures; no
samples, no audio or image files. The code and the score were written by an AI agent under the owner's direction.
This folder is the film's source.

## Form

72 beats a minute in 4/4: a bar is 10/3 s = 100 frames; **54 bars = 180 s = 5400 frames**. One page draws every frame
from song time alone; the eight scenes of `video.yaml` only split the render on the score's section lines. **The camera
never cuts**, so nothing jumps: the Sun moves only as the camera turns (`node tools/profile.mjs --smooth`: the largest
turn of the camera between two frames is 0.36°, in the turn back over the rings). Every scene runs the same page; `data.shot` names its
part of the route and `data.bar` the bar it starts on (from 0), checked by the page against its own `SHOTS` table.
`node tools/profile.mjs` prints the route below from the page's own tables.

| Bars | Time | Scene | Height / distance | What is seen | Music |
|---|---|---|---|---|---|
| 1–8 | 0:00 | `deep` | −83 → −59 km (3.5 → 2.6 bar), 30° S | The camera skims the ammonium hydrosulfide deck, amber light, the ammonia deck a ceiling far above; lightning glows in the deck below (bars 1–10); the title | a hummed men's choir, cellos, basses; a soft tam-tam |
| 9–14 | 0:27 | `cloud` | −59 → +4 km | Tilting up to the ceiling; into the ammonia ice cloud at 0:37.7: fog, brightening | the motif on a dark "oh" in D minor; rolls, a riser |
| 15–22 | 0:47 | `haze` | +4 → +102 km | **Out of the deck's top on the downbeat of bar 15**: a golden cloud sea, a blue hydrogen sky, the Sun a point 13° up, the rings' western arch | the hit; D major; horns |
| 23–29 | 1:13 | `under` | +102 → 150 km (27 mbar), level from 1:22; 30° S → 18° S | The tropopause; the camera levels off at 150 km and flies north (sped up: up to 950 km/s) under the rings: their arch climbs from 7–40° to 25–59° over the horizon and fills the sky | the first peak: the choir higher, taiko, horns |
| 30–37 | 1:37 | `rise` | 150 km → 66,000 km over the cloud tops; 18,500 km → 400 km under the ring plane | Out of the gas (the limb low, the arch sweeping down to the night side); up toward the rings' sunlit face, which fills the picture; the camera's up turns to the rings' south pole, so the rings become the floor; over the B ring and the Cassini Division (1:51–1:55), down to the A ring | open: "ooh", the horns take the motif; rolls and a riser |
| 38–44 | 2:03 | `over` | 20 km → **30 m over the ring plane** (2:05), 127,770 km from Saturn's middle | Down among the ring's ice: clumps from centimetres to metres in a layer ~10 m thick, crowded in streaks (self-gravity wakes); a slow drift outward; from 2:08 the turn right, the Milky Way passing | hushed, a low "oh" in B minor; a swell into bar 45 |
| 45–50 | 2:27 | `back` | 30 m over the ring plane | **Saturn rising over its rings**: its sunlit southern half, 50° across, over the ring floor; the camera still drifting outward, backward now | the grandest: "aah", everything |
| 51–54 | 2:47 | `coda` | 30 m over the ring plane | The same view, still skimming; the end card from 2:49 | the motif softly; the last chord dies before the end |

On screen: the title (bars 1–3), a readout low on the left (the height from the 1-bar level and the pressure there, and
from 1:21 the latitude; above 600 km the height over the cloud tops; from 1:52 the height over the ring plane and the
distance from Saturn's middle), the layer names and short notes as the camera passes them, and the end card with "made
with schu-video-generator" and the repository link. The notes, in order: "ammonium hydrosulfide cloud below · predicted
by models", "lightning in the depths · Cassini saw it flash in Saturn's storms", "inside the ammonia ice cloud", "over
the ammonia clouds · a sky of hydrogen and helium", "the tropopause · the coldest level · −189 °C at 0.1 bar", "flying
north under the rings · sped up: up to 1,000 km a second", "the rings · about 10 m thick, 280,000 km across", "out of
the gas · Saturn has no surface", "up to the rings · they begin 6,600 km over the equator's clouds", "over the B ring
and the Cassini Division", "down to the A ring · moving with its orbit, 17 km a second", "ice, centimetres to metres
across · in a layer about 10 m thick", "the pieces crowd into streaks · self-gravity wakes", "Saturn over its rings ·
the Sun, 27° south of them, lights this face". Nothing about the rings' age or future.

**The camera's rules.** It moves smoothly: each track a monotone curve, the aim eased, no cut. In the gas it yaws to
the right and trucks to its right, so stars and clouds both slide left on screen (the wind blows to the left as well);
the turn back over the rings is to the right; once the camera is out of the gas the rings, the planet or its limb are
in every frame. It stays on the rings' sunlit (south) face and never crosses the ring plane.

### The route in numbers (`node tools/profile.mjs`)

| Time | Bar | Height (1 bar) | Latitude | From Saturn's middle | Under the ring plane | Speed |
|---|---|---|---|---|---|---|
| 0:00 | 1 | −83 km | 30.0° S | 58,531 km | 29,265 km | 1.7 km/s |
| 1:13.3 | 23 | +102 km | 29.9° S | 58,722 km | 29,301 km | 5.4 km/s |
| 1:21.7 | 25.5 | 150 km | 29.7° S | 58,796 km | 29,099 km | 324 km/s |
| 1:28.3 | 27.5 | 150 km | 25.0° S | 59,223 km | 25,022 km | 951 km/s |
| 1:36.7 | 30 | 150 km | 18.0° S | 59,770 km | 18,470 km | 683 km/s |
| 1:41.7 | 31.5 | 1,500 km | 14.5° S | 61,338 km | 15,392 km | 1,190 km/s |
| 1:45.0 | 32.5 | 5,943 km | 9.0° S | 66,042 km | 10,375 km | 2,950 km/s |
| 1:48.3 | 33.5 | 18,295 km | 4.7° S | 78,517 km | 6,389 km | 6,900 km/s |
| 1:51.7 | 34.5 | 42,500 km | 2.0° S | 102,760 km (over the B ring) | 3,500 km | 6,580 km/s |
| 1:54.0 | 35.2 | 58,674 km | 0.8° S | 118,941 km (the Cassini Division) | 1,631 km | 5,260 km/s |
| 1:56.7 | 36 | 66,000 km | 0.2° S | 126,268 km (the A ring) | 400 km | 1,040 km/s |
| 2:00.0 | 37 | 67,373 km | — | 127,641 km | 20 km | 118 km/s |
| 2:05.0 | 38.5 | 67,500 km | — | 127,768 km | 30 m | 0 (landed) |
| 2:08.3–3:00 | 39.5–55 | — | — | 127,768 → 127,769 km | 30 m | 7 m/s outward |

## The science

Facts `F…` are numbered entries of the owner's fact-checked Saturn research notes (kept outside this example), and
`S…` their sources; the `S…` and `R…` sources are listed under Sources below. `node tools/profile.mjs --layers` prints every height and pressure
the film uses.

| Claim (screen or picture) | Value used | Status | Source |
|---|---|---|---|
| Saturn has no surface; heights are given from the 1-bar level | "0 km: the level where the pressure is 1 bar"; "Saturn has no surface" | Settled | F4.1 (S1) |
| Temperature at 1 bar and 0.1 bar | 134 K (−139 °C), 84 K (−189 °C) | Settled | F4.2 (S1) |
| The tropopause, the coldest level, at about 0.1 bar | "−189 °C at 0.1 bar", reached at +102 km | Settled (the minimum lies near 0.1 bar; its exact pressure varies) | F4.2, F4.12 (S4) |
| Heights against pressure | 1.8 bar −35 km, 1 bar 0, 0.5 bar +36 km, 0.1 bar +102 km, 1 mbar +305 km; 3.5 bar −83 km at the start | **Derived here** (hypsometric equation): T(p) as above, a dry adiabat T ∝ p^0.29 below 1 bar (a model: 214 K at 5 bar), the stratosphere warming to ~140 K at 1 mbar (R4, rounded); mean molecular weight 2.07 (F3.9); gravity 9.9 m/s² at 30° S (GM/r² with Saturn's J2, less the spin's pull: R5, derived). Good to roughly ±10 % in height | S1, R4, R5 |
| The scale height | 54 km at 1 bar here (59.5 km at the equator, where gravity is weaker) | Derived (S1's value is the equatorial one) | F4.3 (S1) |
| The ammonia ice cloud | base at 1.8 bar (−35 km); its top drawn at +5 km (0.91 bar); a closed deck | Base: SETTLED as a model prediction (5× solar); the top is chosen. Observed decks lie at 1–2 bar (JWST) and 2.5–2.8 bar (VIMS): which deck we see is debated | F4.5, F4.7, F4.8 (S4, S48) |
| The ammonium hydrosulfide cloud below | predicted from 5.7 bar; drawn from −100 km (4.3 bar) to −86 km (3.7 bar), its upper part | Model prediction: said on screen as "predicted by models" | F4.5 (S4) |
| The water cloud | not shown (around 10–20 bar, a couple of hundred km down) | Debated depth | F4.6 |
| Lightning | "lightning in the depths · Cassini saw it flash in Saturn's storms"; drawn as 29 short glows about 60 km wide inside the lowest deck drawn, each put 90–220 km ahead of the camera so it is in the picture | **Measured**: Cassini's cameras saw flashes on Saturn's night side in 2009 and in the great storm of 2010–2011, as lit spots about 200 km wide on the cloud tops, from sources judged 125–250 km below them (the water cloud's depth). **Approximated here**: the film draws the glows higher (at −93 km, in the ammonium hydrosulfide deck: the deepest level it draws) and smaller, at 30° S in a sky without a visible storm (the storms Cassini watched stood near 35° S and 35° N), and far more often than a quiet place would have; their times follow the score's grid | R7 |
| The order of the layers | ammonium hydrosulfide under ammonia ice; the tropospheric haze from the deck to the tropopause; the stratospheric haze at 1–90 mbar | Settled (as a classification) | F4.5, F4.12 (S4) |
| The sky's colour | vidgen/space-air's scattering model with Saturn's gas: Rayleigh optical depth 0.29 at 550 nm over the 1-bar level (0.15 at 650 nm, 0.64 at 450 nm); no other colouring in the gas to speak of | **Derived**: an H₂ cross-section of ~1.0×10⁻²⁷ cm² at 550 nm (from hydrogen's refractivity) times the H₂ column p/(m g) × 96 % = 2.9×10²⁶ cm⁻². One scale height; the column over 1 bar is right, 30 % too large at the start (3.4 bar) and 50 % too large at 0.1 bar (the model is isothermal) | R1, F3.9, S1 |
| A blue sky over the ammonia deck | hydrogen's Rayleigh scattering, with the hazes drawn thin | Blue air was observed on Saturn ("vibrant blue" high latitudes in winter, interpreted as Rayleigh scattering in clear gas). **Approximated**: how clear the air over the deck is at 30° S in summer is not known to this film; the real tropospheric haze is probably thicker and yellower than drawn, so the real sky there may be paler | F4.22, F4.24 (S4, S6) |
| The clouds' tan colour | the decks' colours (the same palette as the globe from space); a very weak blue absorber in the gas | The colour's cause is unknown (leading suspects: sunlight-made chemicals); the strengths here are a look | F4.17, F4.19, F4.20 |
| The Sun from Saturn | 0.056° across (0.533°/9.54 AU); 1/91 of the Earth's light (1.1 %); the camera opens 6.5 stops for it | Settled | F4.4 (S1) |
| The rings' profile | D 1.11–1.24, C 1.239–1.527 (τ 0.05–0.4), B 1.527–1.951 (1 to over 3), Cassini Division 1.951–2.025 (~0.1), A 2.025–2.267 (0.65 → 0.4), Encke gap 2.214, F 2.326 Saturn radii (60,268 km) | Settled (published radii and optical depths, rounded); fine ringlets are noise | R2, R3 |
| "About 10 m thick, 280,000 km across" | the main rings ~10 m thick in most places; the F ring 140,180 km from the middle | Settled (typical thickness; thicker at edges and waves) | R2, R6; S1 |
| The rings arch over the northern sky; flying north they climb | at 30° S from about 7° (C ring) to 40° (A ring's edge) over the horizon at the meridian; at 18° S from 25° to 59° | Derived (geometry, from 150 km) | — |
| The planet's shadow on the rings; the rings' shadow on the globe | the ring tracer tests the oblate globe toward the Sun; vidgen/space-bodies shades the globe from the ring texture. **Neither is clearly in view on this route**: the camera stays at the 18:00 meridian, so the planet's shadow lies on the rings 90° round the planet, on the night side (low in the east of the arch, and in the plane behind the planet at the end, where it shrinks to the horizon line); the rings' shadow falls on the northern (winter) hemisphere, from about 16° N at this hour, which the camera never sees (under its horizon in the gas, behind the rings at the end). Not on screen | Geometry (true for the Sun's place stated); computed, not shown | — |
| "they begin 6,600 km over the equator's clouds" | the D ring's inner edge at 1.11 Saturn radii = 66,900 km from the middle, 6,600 km over the equator's 1-bar level; the C ring from 74,700 km (14,400 km over); the B ring 92,000–117,600 km; the Cassini Division to 122,000 km; the A ring to 136,600 km | Settled (radii as in the profile above) | R2, S1 |
| The camera stays on the rings' sunlit (south) face, never crossing the ring plane | "under the rings" and "over the rings" are the camera's own: in the gas its up is the local vertical and the rings stand over it; out of the gas its up turns (one rotation, no roll) to the rings' south pole, so the same south face becomes the floor it flies over. In space there is no up; nothing passes through the rings | A chosen path (geometry true) | — |
| "down to the A ring · moving with its orbit, 17 km a second" | the camera comes down at 2.12 Saturn radii (127,770 km from the middle: the inner A ring, between the Cassini Division and the Encke gap) and moves with the ring's orbit there: √(GM/r) = 17.2 km/s; the pieces round it are nearly at rest against it (the shear across the 400 m it drifts is ~0.1 m/s, not drawn) | Derived (GM from R5) | R5 |
| "30 m over the ring plane" | the camera 30 m from the middle plane, ~25 m over the top of the layer (the pieces stand within 4.5 m of the plane: a layer ~10 m thick) | Consistent with the ~10 m thickness | R2, R6 |
| "ice, centimetres to metres across · in a layer about 10 m thick" | clumps of water ice drawn 0.26–4.5 m (meshes) and ~8 cm–0.9 m (sprites), with a size slope n(a) ∝ a⁻³; smaller ones are in the layer's bed | Settled in outline (sizes cm to several m, power-law slope near 3, water ice); the shapes, frost and lighting are an artist's guess: nobody has seen a ring particle | R3, R8 |
| "the pieces crowd into streaks · self-gravity wakes" | streaks ~62 m apart, trailing, pitched ~21° to the orbit, emptier lanes between | Observed (A ring wakes from stellar occultations and VIMS; spacing tens to ~100 m); spacing and angle here from memory, rounded | R13, R14 |
| The view back: "Saturn over its rings · the Sun, 27° south of them, lights this face" | from 127,770 km Saturn is 50° wide; from 30 m over the plane the rings (opaque at that grazing angle) hide its northern half: its southern (summer) half rises over them, the south pole at the top (the camera's up is south); lit from the right (the Sun 90° to the right, 27° up); the night side faint in the rings' light | Geometry (true for the place and the Sun stated); the globe's bands and storms are vidgen/space-bodies' (a look) | S1 |
| Saturn's flattening | 0.098 (polar radius 54,364 km): the globe from space is oblate; the 1-bar level is 58,614 km from the middle at 30° S | Settled | S1 |
| The Sun's place | 26.73° south of the ring plane (the southern midsummer: the next is in 2032), 18:00 local solar time on the camera's meridian: 13° up in the west-southwest at 30° S, 8° up at 18° S; so the rings' south face, the one the camera flies on, is the sunlit one. | A chosen moment (geometry true for it) | tilt 26.73° (S1) |
| The night side seen from space | lit faintly from the south by the rings' sunlit face | Real (ringshine on the summer hemisphere's night side); its strength here (5 % of the sunlight) is a look | — |
| The rings' age and future | not mentioned | The owner's rule: no claim that the rings will disappear or are young | — |

**What the picture shows that the eye could not, and the looks.**
- **The flight's speed is stylised.** The real distances are tens of thousands of km: the flight north at 150 km covers
  ~13,000 km in 16 s (up to 950 km/s), the climb to the rings ~70,000 km in 27 s (up to 7,700 km/s; Cassini, the
  fastest visitor, moved at ~30 km/s near Saturn). The screen says so ("sped up: up to 1,000 km a second"). The speed
  is set so the nearest thing passes at a steady few of the camera's heights a second: far out it covers thousands of
  km a second, near the rings its speed shrinks with its height over them, and it lands with none. Over the ice it
  drifts 7 m/s outward against the ring (while moving with the ring's own orbit, 17 km/s). The planet does not turn
  during the film (a 10.7-hour day: it would turn 6°).
- **Exposure**: the film convention, and a camera's eye. The camera opens 6.5 stops for Saturn's sunlight (1.1 %) and
  the film exposure lifts the dim light under the decks; on top of that the page's `eye()` opens the picture 0.9 stop
  in the depths and 1 stop inside the ammonia cloud, flares 1.3 stops as the camera breaks out (settling in two
  seconds) and closes 0.6 stop over the bright deck. The depths would be far darker to an eye. From 150 to 700 km the
  inside picture's exposure closes 1.5 stops (the rings keep theirs), so the decks seen from above meet the planet drawn
  from space. Stars are shown beside the sunlit rings and planet. **The picture's brightness never follows the music**
  (no brightness pulse on the kick).
- **The decks**: vidgen/space-clouds draws each as a shell of cloud between two heights, with gaps, streaks and puffs;
  the shapes, the cloud sizes (26–30 km) and the decks' colours are a look. The ammonia deck is closed (optical depth
  ~9: the rings are hidden under it) with a rolling top between +1 and +5 km. Real decks thin out upward rather than
  ending at a top. The hazes are drawn as two very thin decks (optical depths 0.05 and 0.02: chosen so the sky and
  the deck below stay clear; the real hazes are thicker).
- **The air model**: one scale height (isothermal), its column right over the 1-bar level (see the table); a little
  haze in the gas (0.05 at the deepest level drawn) and a very weak blue absorber are a look. The model's gas ends at 8 scale
  heights over the deepest level (+335 km); the readout's pressures come from the film's own profile, not the model.
- **Flying north on a sphere**: inside the gas the planet is drawn as a sphere (the 1-bar level at 30° S, 58,614 km)
  with the decks on it. Flying north to 18° S, where the oblate 1-bar level stands ~1,100 km farther out, the camera is
  put at its true height over the 1-bar level in its true direction, on that sphere; the rings and the globe's shadow
  are traced from its true place on the oblate planet, the cloud tops hiding the rings at the local radius. The decks'
  bands, the pressure profile and gravity are the 30° S ones throughout (at 18° S gravity is ~3 % weaker: the scale
  height ~3 % larger: not drawn).
- **The crossfade**: from space the planet is the oblate globe of vidgen/space-bodies with its own thin limb haze. The
  two pictures are crossfaded between 600 and 1,500 km over the cloud tops (1:39–1:42), where both show black sky, the
  rings (one tracer, the same profile and light) and the limb from the same camera; the globe's air is given the film's
  scale height (54 km) and four times the module's depth, and the inside picture is graded a little warmer as it fades.
- **The globe from space**: vidgen/space-bodies' Saturn (bands from its palette at a muted contrast, storms invented by
  a seed, a 2048 px cube map); its bands are not the decks'.
- **The rings from afar**: single scattering on the lit face with an albedo per ring; the D ring ~10× brighter than it
  is; in the planet's shadow they keep 3 % of the light (Saturnshine: a chosen share). Fine ringlets are noise.
- **The ring layer close up** (ported from an earlier ring film of the owner's; the code is all in `climb.js`): about 4,800 clumps drawn as meshes (balls of ice grown onto each
  other, frost and glints in the shader) along the camera's 570 m of way over the layer, ~160,000 smaller pieces as lit
  sprites out to ~600 m from it, and under them the layer's bed: the rest of the ring as one sheet, with ringlets,
  density waves at invented places, the wakes and the shadowed depths near the camera. A piece is in the sun or in
  another's shadow by its depth in the layer (a random draw against the sunlight's path through it, the Sun 26.7° over
  the plane), not a traced shadow. The bed is lit as the far rings are and fades into them 4,000–12,000 km away. Seen
  edge-on the wakes converge to the vanishing point in perspective (as parallel streaks do). Sprites under ~2 pixels
  fade out into the bed.
- **Local vertical**: the camera's "up" inside the gas is the radial direction; on the oblate planet true vertical at
  30° S differs by about 3.5°.

## Sources

From the owner's research notes (fact-checked there): S1 (NASA Saturn fact sheet), S4
(Fletcher et al. 2018, *Saturn's Seasonally Changing Atmosphere*), S6 (Ingersoll 2020), S48 (Fletcher et al. 2023,
JWST/MIRI).

Added for this film (from memory, not opened in this session):
- **R1** Rayleigh scattering by H₂: the refractive index of hydrogen ((n−1) ≈ 1.39×10⁻⁴ at STP, 546 nm), giving a
  cross-section of about 1.0×10⁻²⁷ cm² at 550 nm (e.g. Dalgarno & Williams 1962, *Proc. Phys. Soc.* 80, 404).
- **R2** Colwell, J. E. et al. (2009). "The structure of Saturn's rings." In *Saturn from Cassini-Huygens*, ch. 13.
- **R3** Cuzzi, J. N. et al. (2009). "Ring particle composition and size distribution." Same book, ch. 15.
- **R4** Fletcher, L. N. et al. (2010). "Seasonal change on Saturn from Cassini/CIRS observations, 2004–2009."
  *Icarus* 208, 337–352 (stratospheric temperatures ~140 K near 1 mbar, rounded).
- **R5** Saturn's GM 3.7931×10¹⁶ m³/s², J2 0.01629, rotation 10 h 39 min (NASA fact sheet and Jacobson et al. 2006).
- **R6** NASA Science, Saturn's rings overview (the main rings ~10 m thick).
- **R8** Zebker, H. A., Marouf, E. A., Tyler, G. L. (1985). "Saturn's rings: particle size distributions for thin layer
  models." *Icarus* 64, 531–548 (power-law size distributions, cm to metres, from Voyager radio occultations).
- **R13** Colwell, J. E., Esposito, L. W., Sremčević, M. (2006). "Self-gravity wakes in Saturn's A ring measured by
  stellar occultations from Cassini." *Geophys. Res. Lett.* 33, L07201.
- **R14** Hedman, M. M. et al. (2007). "Self-gravity wake structures in Saturn's A ring revealed by Cassini VIMS."
  *Astron. J.* 133, 2624–2629.
- **R7** Dyudina, U. A. et al. (2010). "Detection of visible lightning on Saturn." *Geophys. Res. Lett.* 37, L09205;
  Dyudina, U. A. et al. (2013). "Saturn's visible lightning, its radio emissions, and the structure of the 2009–2011
  lightning storms." *Icarus* 226, 1020–1037 (flash spots ~200 km wide, sources 125–250 km under the cloud tops).

A person should open R1–R8, R13 and R14 before calling the film checked. The numbers on screen come from S1 and S4 (opened in the
owner's research) and from the derived profile.

## The score

[assets/music/climb.yaml](assets/music/climb.yaml): 72 BPM, 54 bars, eight sections shaped to the route. A rising motif (a fourth or a fifth up, a fall back: D3 . . .
A3 . . . | A3 . . . . . E3 .), each phrase starting a step higher. Sound: a low men's choir (a hum in the deep, a dark
"oh" from the cloud on, "ooh" rising to the rings, a low "oh" over the ice, "aah" for Saturn over its rings), doubled
an octave down by legato cellos, double basses and a sub, a pad, horns (from the haze), timpani, taiko, tam-tam,
cymbals. The deep and the cloud are in D minor; the break-out turns to D major; the skim over the ice leans on B minor
(Bm G D A) before the grand return to D. Choir notes D2–D4, horns D3–D4, nothing sung above D4; no bells, plucks or
hats; no solo voice. The kick (half time: haze, under, back) is heard only: **nothing in the picture follows the music**
(no brightness pulse on the kick).

| Bars | Section | Chords | Picture |
|---|---|---|---|
| 1–8 | deep | Dm Dm Bb Bb Gm Gm A A | between the decks, lightning |
| 9–14 | cloud | Dm Bb F C Gm A | into the ammonia cloud |
| 15–22 | haze | D A Bm G D A G A | the break-out on bar 15 |
| 23–29 | under | G D Em A Bm G A | 150 km, north under the arch: the first peak |
| 30–37 | rise | D A Bm G D A Em A | out of the gas, up to the rings and down to them: open, the horns' motif under "ooh" |
| 38–44 | over | Bm G D A Bm G A | among the ice, the turn: hushed, then a swell and roll |
| 45–50 | back | D A Bm G A D | Saturn over its rings: the grandest |
| 51–54 | coda | G D A D | the end card; the last chord dies before the end |

The score is written by hand (there is no composing script): edit the YAML and render again. vidgen synthesizes it
on the first render and caches it in `build/`; `video.yaml` plays it once with no fades and brings the mix to −14
LUFS with a −1.5 dB true-peak ceiling.

Measured when the film was made (`vidgen music check` on the score; the film's mix from a draft render):

| Measure | Value |
|---|---|
| Film mix (draft) | −14.0 LUFS integrated, true peak −1.9 dBTP (the render's report); −1.8 dBTP measured again on the draft's AAC audio decoded (ffmpeg ebur128); loudness range 11.6 LU |
| Sections (score, LUFS before normalising) | deep −35.6, cloud −29.9, haze −28.0, **under −26.1** (the first peak), rise −28.8 (builds: +4.3 dB brighter in its second half), over −30.6 (a hush among the ice), **back −24.1** (the grandest), coda −29.9 |
| Score peaks | true peak −11.9 dBTP before normalising; highs (above 5 kHz) −40.4 dB under the whole: smooth; 13 % of the power under 150 Hz |
| What the check flags | steadiness (the 3 s loudness swings 11.7 dB; limit 8) and the voice range in bars 45–50 (−24.6 dB, limit −26): both judge a bed under narration, and this film has none (the quiet depths and the hush over the ice are meant). Key: 66 % of the cloud's pitched sound on D major's notes: the deep and the cloud are written in D minor on purpose |
| Motion check (draft) | `vidgen motion check . --draft`: 0 errors, 13 warnings: 12 in bars 1–10, all the lightning's own (as before), and one "strobe" for 0.7 s at 1:49.4, where the ringlets stream past fastest under the camera (at 15 fps). After the draft the camera was put 40 % higher over the rings there (1:48–1:56) and its yaw back spread over 4 bars instead of 3.5, to slow that stream; **not re-rendered**: a final render should run the motion check again there |

## Render

From this folder, with `vidgen` on your `PATH` and Chromium installed once (`python -m playwright install chromium`;
Windows: `py -m playwright install chromium`):

```bash
vidgen validate .
vidgen render .                 # output/climbing_from_saturn.mp4, 1920x1080, 30 fps
```

The score is in `assets/music/`, so nothing has to be made first. Quick looks before the full render:

```bash
vidgen render --draft .         # 480x270 at 15 fps
vidgen render --preview .       # 640x360 at 30 fps
vidgen still . --scene haze --at 0.5
vidgen render --variant clean . # the pictures without the words (stills for a cover picture)
vidgen motion check . --draft   # after a draft: strobing and jumps
```

To check or hear the score alone, and to print the route's numbers from the page's own tables (Node 18 or later; no
browser):

```bash
vidgen music check assets/music/climb.yaml
vidgen music render assets/music/climb.yaml --out climb.wav
node tools/profile.mjs            # the route table; --layers, --smooth, --sun, --every 5
```

**Times on 2 cores with software GL.** The 480×270 draft at 15 fps took about 15 minutes, of which about 9½ drawing
(0.16–0.25 s a frame; the ring layer close up costs about as much as the depths) and about 5 synthesizing the score.
Full-size frames (1920×1080) cost about 2–3 s inside the gas and 1.2–1.6 s from space and over the ring's ice, so the
whole film (5400 frames) is estimated at 3½ to 4 hours there. On a machine with more cores,
`vidgen render --jobs auto .` draws scenes in parallel. `video.yaml` sets
`render: {intermediate: compact, keep_intermediates: false}`: each scene's frames clip is kept smaller than lossless
and deleted once the scene is rendered.

If you change the route (`CLIMB`, `REACH`, `UNDER`, the camera's tracks) keep the scenes' bars: a scene's `data.bar`
must match `SHOTS` in `extensions/climb.js` (the page refuses to start otherwise), and its `duration` is bars × 10/3 s.
If you change the scenes' bars, change the score's sections to match.

## What's in this folder

| File | What it is |
|---|---|
| [video.yaml](video.yaml) | eight `web_cut` scenes (one per section of the score), the music cue (played once, no fades), −14 LUFS, the `clean` variant |
| [extensions/climb.js](extensions/climb.js) | the whole picture (one three.js module on vidgen's `vidgen/space-air`, `space-clouds`, `space-bodies`, `space-sky`, `three-finish` and `music-time`, and three.js's `FullScreenQuad`): the route and the camera (between the `pure: begin` and `pure: end` markers, which `tools/profile.mjs` reads), the profile of temperature and pressure, the air, the decks, the ring tracer inside and outside the gas, the planet from space, the crossfade, the ring layer close up, the words |
| [extensions/webcut.py](extensions/webcut.py) | `web_cut`: a `web` scene without the 0.5 s fade-out |
| [assets/music/climb.yaml](assets/music/climb.yaml) | the score: 72 BPM, 54 bars, played by vidgen's synthesizer and choir |
| [tools/profile.mjs](tools/profile.mjs) | the route's numbers from the page's own tables: heights, pressures, latitudes, distances from the planet and the ring plane, speeds, the Sun's place on screen, the camera's smoothness |
| [.gitignore](.gitignore) | keeps `build/`, `output/`, `exports/` and rendered audio and video out of version control |

The page needs nothing outside this folder: the ring code taken from the earlier film is copied into `climb.js`, and
the page loads no file at run time.

## Generator internals the page relies on

Most of what the page uses is documented (the modules' options; `sky.uniforms` and `AIR_GLSL` of `vidgen/space-air`;
`giantSky()`'s deck options, which it reads and rewrites; a body's `setSun`, `update`, `object` and `fill`). Three
things are not, and a change to the modules could break them; `vidgen validate` does not check them:

- **`vidgen/space-clouds`: `weather._flashes`**, the private list of lightning flashes `clouds()` makes
  (`{time, place: [x, height, z], strokes, power, color, radius, follows}`). The page replaces each flash's `place`
  (90–220 km ahead of the camera, within 38° of where it faces) and sets `follows: true`, so the flashes are in the
  picture; the module scatters them all round the camera. If the field is missing the page leaves the flashes as the
  module makes them (it checks `Array.isArray`).
- **`vidgen/space-bodies`: `body.rings`** (`texture`, `back`, `front`). `useRealRings` replaces the ring texture with
  the film's measured profile (4096 texels) and hides the module's ring meshes (`back.visible = false`,
  `front.visible = false`); the rings are drawn by the page's own tracer.
- **The shader uniforms `uRing` and `uRings`** on `body.uniforms` and on the ring meshes' materials: the page points
  them at its texture, so the globe's ring shadow comes from the film's profile.

## Known limits (generator)

- `vidgen/space-bodies`: its ring meshes cut the near rings off along a straight screen line when the camera is a
  few thousand km over the globe at mid-latitudes (low orbit), and the band under it turns black (the stars hidden).
  The film hides the module's ring meshes (`body.rings.back/front.visible = false`) and draws the rings with its own
  tracer; the globe's ring shadow still comes from the module's ring texture, into which the film writes its profile
  (`body.uniforms.uRing`, `body.rings.texture`: internals a module change could break).
- `vidgen/space-air` + `vidgen/space-clouds` seen from above ~1,500 km: the decks' horizon stands higher than the
  sphere puts it and rises fast with height (not traced to its cause). The inside picture is not used above 1,500 km.
- `vidgen/space-air` is one scale height (isothermal), its gas ending at 8 scale heights; the film builds its own air
  (giantAir's is 8× the limb's gas, not computed from H₂) and takes pressures from its own profile.
- `vidgen/space-clouds`' `giantSky` puts the decks at heights that are a look (GIANT); the film writes its own decks.
  A deck's base seen edge-on is a bright line along the horizon (0:29–0:31, as the camera passes the ammonia deck's base).
- `vidgen/space-bodies`' globe map (2048 px, ~185 km a texel): from the ring (127,800 km out, the globe 50° wide) it
  holds up at 1080p; nearer it would soften.
- The ring layer close up is the film's own (ported from an earlier ring film of the owner's), not a module: a second scene drawn after the far
  picture with the depth cleared.
- `vidgen still` does not show the page's console; while the film was made, test pages threw errors to report values.
