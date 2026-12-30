# schu-video-generator task list — features for AI-authored videos

This file lists **open work only**: `- [ ]` not done, `- [~]` partly done (the note says what is
left). Completed steps are not kept here; they are in the git history (`git log`, commits
`Step N: ...`). Headings name the phase or step an open item came from.

How a step is done: one agent does one step, following `CLAUDE.md` (tests for what it builds,
one commit `Step N: <summary>`). When a step is finished, its items are removed from this file;
if only part is done, the item stays as `[~]` with a note on what is left. Work that downloads
or calls a paid or remote service stays optional and is mocked in tests.

**Next step number: 762** (the last completed step is 761). Each step raises this number in its commit.

## Phase E — Outputs, extras, guidance

### Step 60 — Final review
- [~] (from Step 59) MCP server — left: trimming large documents, a real client session — see Backlog
- [~] (from Step 58) `vidgen plan` — left: truncated prose bullets, English-only icon search, more cues — see Backlog
- [ ] (from Step 57) Gallery 9:16 stills (`code_walkthrough`, `image` `contain`, wide `world`), mid-beat stills, project-type render test — see Backlog
- [ ] (from Step 55) `generate:` for `screenshot` / thumbnail backgrounds; a real image-generation run — see Backlog
- [ ] (from Step 51) Locale details translations cannot reach — see Backlog
- [~] (from Step 50) Thumbnails — left: measuring a frame thumbnail's text, MP4 cover art — see Backlog
- [~] (from Step 48) Clips and transitions — left: join re-encode, `reserve` per scene, a transitions view — see Backlog
- [ ] (from Step 37) `equation_derivation` highlight in the dimmed copy, `code` steps vs `dim`, Ken Burns / walkthrough render cost — see Backlog

## Phase Q — Isometric story worlds

### Step 169 — Mood, small characters, sounds and lint
- [ ] (optional, not done) closed doors blocking routes

## Phase T — vidgen studio: a local music workstation for humans

### Step 196 — Fast re-render
- [~] Section-only render: measured and not built (a section is cut from the remix; `git show 4f54516^:DESIGN.md` §94.14 says why)

## Phase U — Cell biology at university and research level

### Step 205 — Transport and membrane processes as actions
- [~] `set_state` in a `cell` scene not done (molecule scene only); a vesicle taken in by endocytosis is not a new object of the world

### Step 206 — Gene expression as actions
- [~] Step 205 gaps not taken up (`set_state` in a cell, the endocytosed vesicle as an object, stale labels); 9:16 close-ups leave vertical space unused

### Step 207 — Signalling pathways
- [~] 16:9 holds about nine ranks at the readable size (the pi3k_akt template fills it; bigger pathways are drawn smaller with a warning); arc labels are left out in long left-to-right pathways (`edge_labels: auto`); no `carry:` of a molecule between a `cell` and a `pathway` scene yet

### Step 208 — Cell cycle, division and energy
- [~] The cyclin curves are stylised; meiosis in an animal cell only; chains move two electrons per run (Q cycle counted, not animated); the gallery budget is nearly spent (the chain's GIF left out)

### Step 209 — Scientific accuracy lint and references
- [~] English narration only; claims across sentences or behind a comma are not read; no `vidgen refs check` (no network by design); molecule scenes have no `target_text`

### Step 210 — Example, docs and gallery
- [~] The exocytosis captions name neuronal SNAREs (turned off in the example; left for Step 211); a hepatocyte is drawn as the typical animal cell

### Step 211 — Review of Phase U
- [~] No `set_state` in a `cell`; an endocytosed vesicle is not an object; stale zoomed-view labels after a process; glyph letters below the readable size (pre-existing lint findings)

## After Phase U

### Step 212 — Regenerate the cell-biology gallery previews
- [~] Lint: the same kinds of findings as Step 211 (glyph letters in ATP synthase, the Na⁺/K⁺ pump and the respiratory chain; dense showcases over 40 words), none new

### Small open items after Phase U
- [ ] Planner chapter cards: `vidgen plan` still writes chapter cards of 2.5 s; the docs now recommend 3.5 s (`duration: 3.5`) — decide whether the planner should follow the cookbook
- [ ] Gallery polish (cosmetic, pre-existing): letters inside the ATP synthase, Na⁺/K⁺ pump and respiratory-chain drawings (α, β, Na⁺, H⁺) below the readable size; long label leaders (mitochondrion labels in the `cell` overview, Granum/Stroma in the 9:16 plant cell); "cAMP → AMP" under the dimmed PDE4 box in the 9:16 glucagon pathway
- [ ] Phase U gaps: no `set_state` in a `cell` scene; an endocytosed vesicle is not a targetable object; zoomed-view labels go stale after a process; 9:16 close-ups of long horizontal strips (a gene, a membrane) leave height unused; the eIF4G·4A blob overlaps "40S" during scanning in 16:9

## Phase V — Genetics at university level

### Step 213 — Genetics model and plan
- [~] ZW / X0 sex systems, heteroplasmy and age-dependent penetrance not modelled

### Step 214 — Crosses and Punnett squares
- [~] Phenotype names written in `loci` are not translatable (`vidgen translate-template`); percentages are left out of the phenotype table when the panel is too narrow; genotype tables stop at 12 classes (a trihybrid counts phenotypes)

### Step 215 — Pedigrees
- [~] One locus, two alleles; no new mutations, phenocopies, manifesting heterozygotes or heteroplasmy; quadrants for several conditions not drawn; a partner from another generation (uncle–niece) not laid out; a person who married into the family twice not supported

### Step 216 — Chromosomes: linkage, maps and karyotypes
- [~] Band positions are schematic (ISCN names placed by an even split of each arm, not measured ideogram positions); the inversion loop at pairing, mosaics, rings, isochromosomes and markers are not drawn; a karyogram does not animate structural edits (an ideogram does)

### Step 217 — Molecular genetics
- [~] One window of a transcript per `mutation` scene; splice prediction schematic (no cryptic sites); SpCas9 / SaCas9 only, no off-target search or base / prime editing; one PCR product, stylised Sanger peaks, a seeded NGS read model (not an aligner)

### Step 218 — Population genetics
- [~] Two alleles only (no multi-allelic HWE or exact HWE test); no age structure, selfing or assortative mating; the synthetic GWAS is a display model (a few thousand variants, LD as a decay with distance), not a genotype simulation; no conditional analysis, fine-mapping or gene track in the regional plot

### Step 219 — Accuracy lint for genetics
- [~] English only; claims across two sentences are read only for Hardy–Weinberg numbers within one beat; shares are matched to phenotypes by their names (and "affected" / "carriers"), not to genotype classes or gametes; pedigree probabilities only for people named by NSGC id or "unaffected sibling" and the proposed child; no check of GWAS thresholds or PCR / gel numbers in narration

### Step 220 — Example, docs and gallery
- [~] NGS insertions are not modelled (the two 9:16 lint warnings were fixed in Step 221)

## Phase W — Science foundation: scientific charts and worked calculations

### Step 224 — Live and animated plots
- [~] Not yet: a rescaling panel needs all its series on one progress; a filling histogram's bins are fixed by all its values

### Step 225 — Units and `calculation`
- [~] Not yet: no ± uncertainty propagation (significant figures only); Phase U / V worked-number cards unchanged

### Step 226 — Lint
- [~] Not yet: a pure number whose value the sentence does not name; `bar_chart` / `line_chart` labels against their data

### Step 227 — Adoption, example, docs, gallery
- [~] Not yet: the population / GWAS / cyclin / action-potential plots keep their own drawing (reasons in `git show 4f54516^:DESIGN.md` §97.12); a single factor wider than the frame (G's unit in 9:16) still falls back to SI numbers

### Step 228 — Review of Phase W
- [~] Kept as documented gaps (`git show 4f54516^:DESIGN.md` §97.13): SI fallback for a single factor wider than the frame, `label_size: caption` for crowded 16:9 fit figures, one progress per rescaling panel, no zoom on broken axes, the 9:16 fit box room, chart-scene value labels unchecked, the domain plots of §97.12

## Phase X — Orbital mechanics

### Step 230 — Kepler's laws and orbital speed
- [~] Not done: pausing / slowing the clock on an action; sectors and vectors with n-body

### Step 231 — Manoeuvres
- [~] Not done: n-body with burns; the flyby's probe drawn only in the planet's frame (no heliocentric before / after orbits); a plane change is seen from above only as its projection

### Step 232 — Many bodies
- [~] Not done: n-body with burns; zero-velocity regions only as their boundary; the tidal schematic's bulges do not lead (no spin, no friction)

### Step 233 — The Solar System on a date
- [~] Not done: the Moon's position on a date; Table 2a (3000 BC – 3000 AD); light-time / aberration / equinox of date; greatest elongations

### Step 234 — Accuracy lint
- [~] Not done: claims about bodies the scene does not show (no textbook table of the Solar System); eccentricities, inclinations and mass ratios said as pure numbers are not read; `orbit_scale` only flags enlarged bodies it is sure of (from the extent, before the layout)

### Step 235 — Example, docs, gallery
- [~] Not done: a gravity-assist aside in the example (the gallery's `orbit` page and the guide have the flyby); the capture at Mars; a 1080p check render (made at 720p: one 47 s orbit scene at 1080p exceeds a 10-minute command here)

### Step 236 — Review of Phase X
- [~] Kept as gaps: n-body runs with burns; a heliocentric flyby trajectory; an exaggerated-altitude view for LEO at true scale; open-orbit framing beyond 3 × the periapsis without `extent`; small 9:16 pictures with an inset or a long panel

## Phase AA — A second story cartoon: a neon city, an implant's view, other timelines

### Step 252 — Remaining features and a test cut
- [~] A closer look at a pod's rider: not needed for now (a `zoom` on the lane's end spot with `size: 1.4` reads); revisit in 253 if the city shots need it

### Step 253 — The story video
- [~] A closer look at a pod's rider: still not needed (the city shots are wides and tower zooms)

### Step 254 — Shorts and review
- [~] Lint does not check a `hook` while it shows (noted in CONFIG / the guide: look at the still at 1 s)

## Phase AD — Seven features without AI APIs

### Step 271 — Iso weather
- [~] Iso weather (puddles, fog and wind on iso places, outdoors) — partial: no flag object to sway; characters are not mirrored in puddles

## Phase AH — Generated video shots through OpenRouter

### Step 297 — The paid experiment (LATER, gated on the owner's go-ahead)
- [ ] With the owner's key, ≤ US$2.00 total, vertical 9:16 Shorts, lowest sensible resolution, 4–5 s clips

## Phase AK — A fast test suite, then `web` scenes: HTML, CSS and JavaScript written by the author (owner's request, 2026-11-11)

### Step 332 — Lint reads the page
- [~] Not done: lint or a storyboard still renders the whole scene in Manim (no still-only path); text inside pictures, WebGL or an unannounced canvas is not read; contrast over a picture or gradient is not checked

### Step 336 — Animation and chart libraries for web scenes
- [~] lottie-web ships as the package's ES build (589 kB, not minified, `lottie.version` reads `[[BM_VERSION]]`); the UMD `lottie.min.js` (306 kB) behind a wrapper would save 283 kB: the owner's choice

### Step 337 — Relative URLs in a `script:` scene; what `render --scene` renders
- [~] Bug B: `vidgen render --scene X --variant Y` renders every scene when that variant or quality was never rendered (no renders to join); behaviour kept, `render` prints which scenes it adds and why, and `--help` says it

### Step 338 — Another font with no internet: the project's `fonts/` folder; the Google Fonts warning
- [~] `.woff2`: not read (fontTools needs `brotli`, which a plain install does not bring; no dependency added); `vidgen validate` warns; a page's own `@font-face` still uses such a file
- [ ] Not tried: Windows and macOS; `.ttc`; the `imagegen` placeholders, PDF slides and contact sheets keep their bundled fonts

### Step 650 — A theme font that is not installed
- [ ] A font list (`Comic Neue, sans-serif`) with one name found gets no warning, and installing its first font on the system later does not render the scenes again (a file in `fonts/` does)

### Step 339 — `design_width`: a `web` page built in fixed pixels needs no rewrite
- [ ] Not verified: `web_clipped` / `text_overlap` on a real `design_width` page; scales outside 0.125–2.77; Windows and macOS. Found, not fixed: `examples/web`'s `cycle.html` at 160x90 gives one of two pictures for some frames from run to run (also before this step)

### Step 340 — A fast draft of a video with `web` scenes; the README names the six kinds of scene
- [ ] Not done: a draft is about 2.5 times faster than a preview, not more (a draft frame costs half a preview frame, and there are half as many); no progress line while a `web` scene's frames are drawn; no whole-length final render measured in this step

### Step 326 — A dissolve of a few frames where a clip continues the one before, on request
- [ ] Not tried: a final-size (1080x1920, 30 fps) render, `{dissolve: N, level: false}` and `hold` with a dissolve in a real render; nobody watched the previews

### Step 325 — A clip that continues the one before matches its brightness and colour
- [ ] Not tried: a final-size (1080x1920) render; nobody watched the previews

### Step 324 — Three snags found by following the short prompts
- [ ] For the owner: a dry run of `vidgen generate frames` re-cuts `layout.png` and can block a shot using `first_frame: painted` (reported in HANDOFF Step 324, `git show f5525a2^:HANDOFF.md`; code unchanged)
- [ ] For the owner: `/home/bpsa/app/video-projects/how-to-direct-your-ai/script.md` was off limits; its Cards 6 and 12 now differ from the cookbook

### Step 323 — An AI given only short prompts finds and follows the long cards
- [ ] For the owner: `/home/bpsa/app/video-projects/how-to-direct-your-ai/script.md` was off limits in this step; the intro of the cookbook now says the video uses short prompts

### Step 322 — A plain install brings every Python package
- [~] `misaki[zh]` added; `misaki[ja]` left out (pyopenjtalk has no wheels): owner to decide about Japanese Kokoro voices
- [ ] For the owner: Card 1 in `/home/bpsa/app/video-projects/how-to-direct-your-ai/script.md` not updated (that folder was off limits in this step)

### Step 321 — The tutorial's cards fixed after a fresh agent followed them (voice, refs, shots, readable overlays, disclosure)
- [~] S5 empty `.srt`: a film with no narration still gets an empty `<output>.srt` and a `subtitles:` line; left, pinned by `tests/test_render.py` (`result.srt.read_text(...) == ""`), and `RenderResult.srt` goes to `post_render` hooks and `--json`; skipping it must also remove an `.srt` left by an earlier render

### Step 320 — The tutorial script and the cookbook of instructions for directing an AI
- [ ] For the owner before publishing: the docs and commands are not on `origin/main` yet (see HANDOFF Step 320, `git show f5525a2^:HANDOFF.md`)

## Phase AL — What three music films asked of the generator (owner's request, 2026-11-14)

### Step 341 — Fix: an edited script of a `web` scene of an extension type was not rendered again
- [ ] Not covered: an extension scene type that does not subclass `Web` and calls `vidgen.api.make_web_clip` itself (its script is in no render fingerprint); the real Escapement project was not rendered (read-only; its layout was rebuilt small); Windows and macOS

### Step 342 — `vidgen still`: single frames of a `web` scene's page without rendering it
- [ ] Not done: a time on the video's clock (without `--scene`); stills of other scene types; a still with vidgen's title, overlays and captions; `--exact` on a WebGL canvas that is never cleared was not tried; Windows and macOS

### Step 343 — Synth instruments I: brass and organ
- [ ] Not done: nobody has listened (the owner's judgment of the demo files is open); (slurs and glides: done in Step 346); in `vidgen studio` the `drawbars` setting is a plain slider (0 to 888888888), not nine bars; (`registration` as a list of its names and the cookbook's table of all instruments: done in Step 351)

### Step 344 — Synth instruments II: bowed strings
- [ ] Not done: nobody has listened; (slurs, glides, per-note strokes and the bite of dynamics and accents: done in Step 346); no round-robin variation between strokes (even by design), no measured tremolo, harmonics or col legno; (`stroke` in `vidgen studio` as a list of its names: done in Step 351)

### Step 345 — Synth instruments III: timpani, toms, taiko, choir
- [ ] Not done: nobody has listened; every blow at the same settings is identical and a roll repeats one blow (no round-robin); (per-note dynamics that change the blow, a roll into a hit on one track and a drum's `pitch` per hit: done in Step 346); no rim shot, brushes, choked cymbal or flams; the choir has no words or consonants (slurs: Step 346) and nothing but breath above 5 kHz; (the named settings in `vidgen studio` as lists of names, and `vidgen music check` on a piece using these instruments, `examples/signal-fire`: done in Step 351); the choir's range warning uses the whole choir's E2–C6 whatever `voices` says

### Step 346 — Expressive notes in the score format
- [ ] Not done: nobody has listened; no glide between attacked notes and no slur through a chord; a pad note takes its dynamic at its start; the studio's step grid does not show marks or slurs (it keeps them); a long hairpin over many short drum hits is slow to render (one new blow per dB)

### Step 347 — Built-in music data for `web` scenes
- [ ] Not done: per-track audio analysis; a cue starting inside a scene gives that scene no song time; Windows and macOS not tried

### Step 348 — Smaller intermediate clips
- [ ] Not done: the estimate assumes a detailed WebGL page (a flat page is overestimated up to 40×); the scene clips' own CRF 23 is untouched (it is the delivered picture); Windows not tried

### Step 350 — Ready-made finishing for three.js `web` scenes
- [ ] Not done: a cheaper per-object motion blur (stays a page technique), SMAA, a transparent output, MSAA of the scene target; `nebulaSky` and the `geneva` / `perlage` / `sunray` finishes only drawn in one quick check (`/home/claude/work/scratch/al350/helpers/`), not in a film; Windows and macOS not tried

### Step 351 — Critical review of Steps 341–350
- [ ] Left from the review: `vidgen still` keeps every drawn frame (and the sheet's tiles) in memory at full size (`--count 100` at 1080p holds about 1.4 GB); `load_music_score` refuses a `str` path with an `AttributeError` (public in `vidgen.studio`; not changed because it is in the score loader, which this step left untouched); `ctx.music.sounding` looks at every earlier event of its track on each call, and the event functions without a track sort every track's events on each call (fine for the films' 5,000 events; slow for far more); the choir's range warning ignores `voices`; `drawbars` in the studio is a number slider; `3d` guide passes still draw without the writer thread; Windows and macOS not tried for any Phase AL step

### Step 352 — Escapement as an example (owner's request, 2026-11-16)
- [ ] Not done: the whole film was not rendered from the example (render time estimated from 8 s rendered at final quality); `--draft` checked with one still only; Windows and macOS not tried

### Step 355 — Parallel Space as an example (owner's request, 2026-11-16)
- [ ] Not done: nothing rendered from the example (no still, draft or final; the render time is the earlier measurement of the film); Windows and macOS not tried

## Phase AM — Music-video tools (owner's request, 2026-11-16)

### Step 358 — A library of three.js building blocks for music videos
- [ ] Not done: no film rendered (stills only); Windows and macOS not tried

### Step 359 — A storyboard from the music
- [ ] Not done: no draft rendered (stills of the seven looks at 480x270 from a 22 s synthetic score only); ~~no MCP tool for the plan~~ (Step 362: `music_plan`); Windows / macOS not tried

### Step 360 — A "watch it" motion check
- [ ] Not done: aliasing that looks like a slow or backwards turn (needs the scene's intended speed); scene themes (`score:`) not read for music events; no `--render` (render first); Windows / macOS not tried

### Step 361 — More choir
- [ ] Not done: nobody has listened; consonants start on the step (not before it); only the consonants l, n, m and d; the studio has no control for syllables (marks are kept in the text); Windows / macOS not tried

### Step 362 — Review of Steps 358–361
- [ ] Left: `morph` with a syllable is a documented no-op, not an error; the PS `afterglow` scene's `melody` fix is the same code as `heart`'s but no still was taken there; Windows / macOS not tried

### Step 363 — The choir's `d` without its "sht" (owner's bug report)
- [ ] Not done: nobody has listened to the new demos yet

## Phase AN — Space scenes (owner's request, 2026-11-17)

### Step 377.1 — Three more YouTube Shorts in the gallery (owner's request)
- [~] Open: the titles of Shorts 7–9 (alt text is "YouTube Short 7" … "YouTube Short 9" until the owner gives them) — left: Shorts 7 and 8 (Short 9 is "Moon of Fire")

### Phase AN leftovers (after Step 378)
- [ ] Rotation data and the light's constants were written from memory (Neptune's rotation: 16.11 h used, the 2015 report about 15.97 h): a person checks them against the IAU reports — no network in the steps
- [~] Not reached from YAML yet (Step 392 reached the kit's parts, flash cuts, a warp across a cut and match cuts inside a scene): the wormhole passage (it moves the camera itself, outside the `SpaceView`'s floating origin and the moves' join check: a move of its own in vidgen/space-camera first), match cuts across two scenes (no state between scenes), the spiral galaxy (a turn of its own and an exposure first)
- [ ] `follow` on a radial flight (after an escape burn) rolls and loses the world; no view keeps the world behind the craft — Outbound's departure shows it
- [ ] `spiralGalaxy` arms thin and sparse; the seed-4 sky's straight dark edge in one place; the Moon's hard-edged maria under planet-shine — seen in stills, not looked into
- [ ] No ground below a world map's texel (a close limb is soft at 512; 1024 costs 8 s more to open) and no local surface patch for a zoom to the ground (Steps 368, 371)
- [ ] `vidgen motion check`: crawl of stars that keep their light while stepping whole pixels, and shimmer of under half the stars, are not found; a fly-through of point stars is not judged for shimmer (Step 378 chose no false warnings)
- [ ] Ordinary meshes partly hide the glare (craft by balls; an asteroid field's instanced rocks do not); rocks cast no shadows on each other, a world's shadow does not fall on a belt or on rings; planet-shine is one unshadowed light — each a measured cost not yet paid
- [ ] A plume's depth is its cone's; shadow maps are one 2048 map over a craft's box; a craft's reflections are baked once a shot — for craft filling the frame for long
- [ ] Space-scale: a `dots` option for `log` mode; reversed float depth (needs three-finish's depth texture changed, re-keying its pages)
- [ ] FXAA in `vidgen/three-finish` breaks stars and thin rings: the `space` scene turns it off; a star-safe anti-aliasing would re-key the earlier films' pages
- [ ] `reveal`'s `air` is given by the author, not read from the world's atmosphere; a close-up of a craft on its path line wants more `path_samples`
- [ ] The flat `orbit` scene with a transfer that ends before its second burn (now accepted) was not drawn
- [ ] The orbit model: a fly-by is planar and its planet moves at a constant speed (patched conics); dated planets move on two-body orbits after the date; no rotation data for Pluto, other moons or bodies of one's own — each a stated approximation, enough for pictures
- [ ] Looks seen as approximations: the real Milky Way is the algorithm's band on the real plane; dust does not dim point stars; the desert's canyon is one trough and a giant's bands painterly close up; no rotating black hole, jets or thick disc; hole and wormhole bend only the sky; the wormhole's skies are cube pictures (soft stars); the automatic exposure meters bodies and the sun only — each a design step's worth
- [ ] Thin struts shimmer a little at middle distances (no FXAA); no ground for a lander; a moon beside a fly-by at its true distance is a point at best — choices of a shot more than faults
- [ ] The contact sheet has no tiles of space-scale's modes or the craft views (no orbit data or `SpaceView` on the sheet's shared renderer)
- [ ] `music:` track names are checked against `music_data.tracks`, not the score file
- [ ] Outbound was never rendered at full size and nobody has listened to its score; no space film has run on Windows or macOS or a real GPU

## Phase AO — Air, planes and giant ships (owner's request, 2026-11-17)

- [ ] Two gallery Shorts still have placeholder titles ("YouTube Short 7" TSMGYvusLXA, "YouTube Short 8" CrLAV33RlIU): set them in `gallery.YOUTUBE_SHORTS` and the alt text at the end of `docs/gallery/README.md` when known

### Phase AO leftovers (after Step 393)

What the review did not fix (each with what it would take):
- [ ] The two limbs from orbit: `vidgen/space-air`'s is about twice as bright and harder than `vidgen/space-bodies`' (the body sums 4 slabs, no ozone); changing the body changes Phase AN's pictures, so a cross-fade above the air or the body drawn with `air: false` under the dome is the way.
- [ ] Sea: ~~close up a steep sea's finest waves read as a woven texture~~ (gone: Step 396), the storm's foam is sparse and soft (no breaking shapes, spray, wakes, shore waves); the glitter's sides are parallel from high up; no mirror image or shadow of things on the water; a calm sea at noon is dull.
- [ ] Clouds: towers stubby from afar, anvils thin, cumulus undersides smooth; a giant's decks soft, an ice giant's bands hardly differ; ~~a faint repeat of the decks' pattern from about 60 km~~ (gone: Step 395); the decks do not read the globe's cloud map (they agree in colour and roughly in cover, not in place); things of the scene are never hidden by a cloud; no cloud in the sea's mirror; a giant's rings not in its sky; `giantAir` is not the air the body shows from orbit.
- [ ] Ground: the canyon is loops, not a drainage tree, and reads as terraces from 3 km under the dusty air; a range has no cliffs or scree and is soft under about 400 m; volcano channels evenly spaced, flows as tints; the globe's 10–30 km craters and its snow cover are not the ground's; shadows are not kept between pages (a warm start is 8 s at 720p) and a moving sun re-bakes them (2.4 s a frame).
- [ ] Planes and effects: no shadow of a plane on ground, sea or clouds; canopy night lighting not tied to the sun; the shock layer's edge steps and teeth; the diamonds flat lozenges; the vapour cone an upright puff; a flight far from its anchor lit by the anchor's sun (re-anchoring along a long flight, below).
- [ ] Giant ships: a whole hull on black from far and a fleet read as models (tone steps between big plates); the twin weakest, the lance plain, spine and lance alike broadside; the bank plume a soft beam; a close view covering every pixel costs 2.0 s a frame.
- [ ] Camera: `scaleZoom` loses the ship under a pixel before the world is whole; `hullReveal`'s traverse is over black; `climbThrough`'s fog flat grey; no reveal from behind a nearer ship; `chase` does not look for ground between the camera and the plane; a skim after a descend over rough ground may start higher than the descent ends.
- [ ] The descent: the plane version (following a plane out of a `reentry` leg) and re-anchoring the local frame along a long flight; the joined world inside a `SpaceView`; no city lights on a joined world's night side, no deck shadows on the globe.
- [ ] Flight paths: no wind; isothermal speed of sound; a re-entry glide higher than real with a steep end at low lift over drag; curves in the leg start's tangent plane.

Not reachable from `video.yaml` (`script:` or `vidgen space-page`):
- [ ] the wormhole passage; a re-entry from orbit in a surface scene; a sun that moves through a scene; the camera placed by hand in a ship's own axes; a fleet of planes; a hull in a surface scene; effects other than `exhaust` on an orbital craft; a plane's own shadows; match cuts across two scenes.

Never verified (drawn or run nowhere so far):
- [ ] any film or clip at 1280x720 and 30 fps of the Phase AO parts (stills, strips and draft clips at 320x180 to 426x240 only); lightning on a track and the lava's glow on music were drawn but their response to the music was not looked at frame by frame; a coast (ground and sea) in a joined world, a joined world at dusk or at night, with a craft in it, `globe: {size: 2048}`; three-finish over a surface scene beyond one still; `exposure: camera` / `auto` with the sea, clouds, ground or effects; worlds other than the presets' in the air; inside a `SpaceView`: the sea, the clouds, the ground; any real GPU, Windows and macOS for the cache's folder renames and the half-float targets.

### Footage, not a render (owner's request, 2026-11-23)

- [~] **Step 402 — the finished render to a video model.** Built and tested (`guide: final`, `audio: mix`, prompt wording, freshness records); left: the one paid clip — 5 s of a web scene (a plane chase over the sea) with the film's sound, the prompt and a reference picture sent to Seedance 2.0 for real footage, then judged; OpenRouter refused it with HTTP 402 at $3.57 of credits
- [~] **Step 413 — fewer and steadier colab calls** (`vidgen remote`: one tar up, one `begin` exec, a cached VM file list, retries, a per-session lock for every `colab` call). Left: a real run (session `ltx` had ended before the step began)
- [ ] LTX-2.3 on a Colab G4 (RTX PRO 6000, 96 GB): `setup_session.py NAME --gpu G4` with the unquantized model (`Lightricks/LTX-2.3` `ltx-2.3-22b-distilled-1.1.safetensors`, 46.15 GB, or the dev checkpoint + `ltx-2.3-22b-distilled-lora-384-1.1.safetensors` at 0.5 as the official graph), the full Gemma (`Comfy-Org/ltx-2` `gemma_3_12B_it.safetensors`, 24.38 GB), `LTXAVTextEncoderLoader` / `CheckpointLoaderSimple`, and a second stage with `ltx-2.3-spatial-upscaler-x2-1.1.safetensors`; ~75 GB of downloads (from the Step 404 HOWTO, `git show 0e81864:docs/HOWTO-restyle-with-ltx-on-colab.md`).
- [ ] The Colab LTX VM as a service for vidgen: a small HTTP wrapper (not ComfyUI itself) behind a Cloudflare quick tunnel, `POST /jobs` returning a job id at once and `GET /jobs/<id>` for state and result URL (a quick tunnel cuts requests at ~100 s and does not carry SSE reliably), a per-session bearer token, control videos uploaded as files, the tunnel stopped with the session; retry the new address's DNS before use (from the Step 404 HOWTO, `git show 0e81864:docs/HOWTO-restyle-with-ltx-on-colab.md`).
- [~] A failed download should not stop the setup (from Step 455): `dl()` now retries and `wait_for_parts` names the failed downloads. Left: `setup_session.py`'s `wait_for_parts` raises as soon as one script stops, so the other script's progress is no longer reported; report both before failing.
- [ ] An `upscale` option for LTX shots (not planned): the 2x spatial upscaler (`ltx-2.3-spatial-upscaler-x2-1.1.safetensors`, 1 GB; core nodes `LatentUpscaleModelLoader` + `LTXVLatentUpsampler`) as a stage 2 or a pass on a picked take. About 130 GPU s more per 4 s clip on an L4, same peak VRAM; it redraws small details and changes faces, so offer it only as an optional finishing pass for wide shots without faces.
- [ ] QA: catch a short cut-away that returns to the same view (a few frames far from both neighbours; `abrupt change` sees only single steps over the clip's median).
- [ ] Per-shot seeds in one run (`generate run --seed s8_c1=11`): today every `--seed` applies to every `--shot`.
- [ ] `generate plan`: warn on a `continue_frames: 9` shot whose source take ends nearly still (last-second camera under about 0.3 px/frame), where a 9-frame continuation tends to cut away.
- [ ] Disk: a command that deletes the rejected takes and the `assets/generated_video/` clips of picked shots (today by hand, cookbook section 7 "Disk").
- [ ] `continue_frames` on a `place: true` shot (refused today). Not planned: the no-guide method uses `place: false`.
- [ ] A no-guide film in one file (from Step 450, not built): the shots' project is never rendered, so its beats carry a label text and the picked takes are joined in a second file of `video_clip` scenes by `takes/<shot>/<n>.mp4` paths with hand-written `trim:`. Possible small steps: a `video_clip` that names a shot (`take: <shot id>`, the picked take, frame 0 dropped after a `last_of:`), touching every reader of `path:` (validate, render, `match_previous`, the mix, the credit line, the fingerprint).
- [ ] A seed per subject view (from Step 451): `seed:` is the subject's, so panels that need different seeds (the Blue Hour sheet: back 61, face 73) are separate subjects whose `look:` is written as the sheet prompt's words ("the same woman seen from behind"); a view's own `seed:` would let one subject hold them.
- [ ] LTX restyle ideas (Step 405): keep the subject's details in the photoreal first frame (edit only the background with a mask, or paste the CG subject back and blend); a photoreal last frame for long shots; a sparse canny of only the subject and horizon with the depth; a depth convention that keeps the horizon visible (a floor or gamma in `vidgen.web.depth`).
- Later, not planned yet: flare ghosts and veiling glare with the sun near the frame; lens dirt and window reflections / double panes; rolling shutter; focus breathing and hunting; compression character (blocks in flat sky, crawl in detail); frame rate and shutter angle per look.

### Shadows in the air (owner's request, 2026-11-23)

- Later, not planned yet: sharp light shafts (a haze layer with its own, lower scale height; a finer shadow picture); towers' shadows in the air; the sea's reflection and the exposure knowing about the decks; a cloud's diffuse light coloured by the cloud.

---

## Ideas for future phases (discussed with the owner, not planned yet)

Each content area below would be a phase of its own, built like the cell-biology phase: a model
with real rules (no manim), a renderer, actions timed to beats and words, validation with clear
errors, an accuracy lint, docs, a gallery section, an example and a review.

### Top picks
- [~] **Video studio (notes on whole videos).** `vidgen review` writes the page to pin notes on and
  reads them back. Left: "Ask an agent" sends the notes from the page (reuse the music studio's
  session/version design and MCP hand-off); re-rendering only the affected scenes from the notes;
  the new version beside the old one (A/B, keep/discard).
- [ ] **Paper to video.** From a PDF of a paper: an outline, chapters and plain-language narration,
  the key figures (with credit) and equations as equation scenes, references collected
  automatically; run validate, lint (incl. the science rules) and a storyboard for review.
- [ ] **A real Windows end-to-end test run** (not a feature, but the most important next step):
  studio, Kokoro, renders and exports were tested on Linux only; a guided run on the owner's
  Windows machine.

### Protein folding (suggested last, or in two parts)
- [ ] Levels of structure (primary → quaternary); amino-acid properties (hydrophobic core,
  charges); α-helix (3.6 residues per turn) and β-sheets with hydrogen bonds; disulfide bridges
- [ ] Folding: the energy-landscape funnel; chaperones (Hsp70, chaperonin, calnexin already
  exist); misfolding and amyloid aggregation
- [ ] Real structures: load a protein from a PDB file (Protein Data Bank data is free to use) and
  draw it as a rotating cartoon ribbon, with AlphaFold confidence colours
- Effort: medium for the schematic version; large for real 3D ribbons (schu-video-generator draws in 2D today;
  Manim can do 3D)

### Other content areas
- [ ] Chemistry: molecules with correct bonding and geometry, reaction mechanisms with curly
  arrows, energy diagrams
- [ ] Physics: circuits, forces and fields, waves, simple simulations driven by real equations
  (plots of simulations driven by equations and worked calculations with units moved into Phase
  W, Steps 224–225; the physics pictures stay here)
- [ ] Neuroscience: neurons and synapses, building on the action potential and SNAREs
- [ ] Computer science: data structures and algorithms stepping through (sorting, graphs, trees),
  a natural fit for coding Shorts

### Cartoons and games
- [ ] Playable levels: export the platform levels as small playable HTML5 games (the world model
  and rules were designed for this in Phase O)
- [ ] Isometric interactions: characters sitting, opening chests, small puzzles, as story tools

### Music and sound

- [ ] No clip in `docs/music/media/` plays the slide whistles, the referee's whistle or the `crowd` bed, and nobody has listened to them: once someone has, move them from `SOUNDS_WITHOUT_CLIP` / `BEDS_WITHOUT_CLIP` (`listen.py`) into the clips, run `vidgen music page` and commit the media
- [ ] Score pieces that follow the video's timings (like composed music), with builds and lifts
  landing on chosen scenes automatically
- [ ] A sound-effects designer in the studio (the same editing loop, for effects)
- [ ] Split music and sound into their own package, with schu-video-generator depending on it

### Reach and polish
- [ ] For the owner: `thumbnail.MAX_BYTES` is still 2 MB (JPEG copies aim at it, and `vidgen thumbnail` names it as YouTube's limit) while YouTube takes thumbnails up to 50 MB, which `vidgen publish` checks: raise it, or keep small files? (YouTube Movies still have 2 MB)
- [ ] A level per voice (`voices: {guest: {gain: 3}}`, in dB, applied in the mix), so that two voices are equally loud without new recordings
- [ ] The same without measuring by hand: `audio: {match_voices: true}` brings each voice to the median loudness, and a lint warning names a voice much quieter or louder than the others
- [ ] Chart `data`: an edit of a CSV file under `assets/` that only another variant reads makes every scene of this variant render again
- [ ] `subtitles: {embed: true}`: subtitle tracks inside the MP4 (`mov_text`, one per language), for films sent without their `.srt`
- [ ] Scene type `algorithm`: searching and sorting computed from `values` (linear and binary search; bubble, insertion, selection sort), one probe or pass per beat, with pointers, swaps and a count of comparisons
- [ ] Scene type `quadrant`: a 2 x 2 matrix (SWOT, urgent / important, effort / impact) with axis names, items per cell, one cell or item per beat, and a closing `highlight` (`scatter` needs invented coordinates, `table` has no axes or coloured cells)
- [ ] Audio description for blind viewers: `describe:` on a beat, voiced by `vidgen tts --descriptions`; `vidgen describe` plays it in the pauses of the finished MP4, freezes the picture when the pause is too short, and writes a `_described.mp4` and a descriptions `.vtt`
- [ ] `vidgen status [DIR]`: one row per film and variant (length, voiced and stale beats, whether the final render is current) with the next command to run
- [~] Keep the take that `--force` replaces (narration: `audio/.rejected/`, pictures: `.replaced/` beside them) — left: a free command that restores it
- [ ] Scene type `venn`: two or three overlapping sets with items in each region, one set per beat, and a region that lights up (`comparison` cannot show what both sides share)
- [ ] `vidgen validate` reports unknown keys (`voise:`) together with unknown params and scene types, instead of stopping at the keys
- [ ] `lyrics` over several music cues or a looping song; the next line shown dimmed below the current one
- [ ] `reference_lines` with `series` in `bar_chart` (a target line across grouped bars); today they are refused together
- [ ] `vidgen article`: an optional `alt:` text per scene (today a picture's alt text is the scene type and its title)
- [ ] `vidgen player`: captions (the browser's CC button, from the film's subtitle cues, and other languages with `--subtitles pt`, from `translated_cues`), and the speaker's name in the transcript of a dialogue
- [ ] `subtitles: {files: [srt, vtt, txt]}`: WebVTT and a plain transcript timed to the film in its own language, for web pages (`vidgen subtitles` writes `.vtt` only for translations; `format_vtt` and `plain_text` in `transcripts.py` exist)
- [ ] `vidgen player lesson_1 lesson_2 --course course/index.html`: the lessons of a course on one page, with previous and next links on each lesson's page
- [ ] `vidgen plan`: a list of 2 to 4 options with one ticked (`- [x]`) after a question becomes a `quiz` scene (today the tick is dropped and it becomes `bullets`)
- [ ] Scene type `bar_race`: a ranking whose bars grow and overtake each other over the years, with a date counter and the top N (`bar_chart` with `changes` moves step by step)
- [ ] `picture_in_picture`: the clip's own sound, one clip across several scenes, trim and speed, rendering only the scene whose clip changed; `lower_third` and `lyrics` making way for it
- [ ] Brand kits: a theme, fonts, intro/outro and music saved once and reused across videos. First part: `include:` also accepts the settings that name no files (`theme`, `format`, `preview`, `voice`, `narration`, `auto_direct`, `pronunciation`, `terms`, `language`; `INCLUDABLE_KEYS` in `includes.py`), so `episode_1` and `episode_2` of `examples/cartoon_series` share a `show.yaml`
- [ ] Faster renders: smarter caching and parallel scenes for long videos

---

## Backlog (after Step 60)

Not done in the roadmap; each is one line, with where it came from. Bugs first, then quality,
then nice-to-have.

Bugs / correctness
- [ ] `tests/test_cartoon_acting.py::test_say_starts_and_stops_lip_sync` fails when its file runs alone ("unknown scene type 'stage'") and passes only after other test files have registered the type
- [ ] a `cut:` that starts at a later beat of a `web` film scene (`start:`, `duration:`) counts the lines from that beat, but the page still draws from `t` = 0, so picture and lines no longer match unless the cut gives the page its own `params: {data: ...}` offset
- [ ] `clip_plan` (`browser/timing.py`) rounds the fade-out up without the 1e-9 tolerance `videoplan.py` uses, so a custom subclass with an unusual `outro` (1.1 s at 50 fps) gets one frame too many
- [ ] `connect`: with three arrows in one full code window, a label can sit on the window's edge, away from its arrow
- [ ] `narration: {pad_from: speech}`: a quiz `pause:` just above 1 s can lose its countdown when the answer's MP3 starts with silence
- [ ] `scatter`: labels of nearby points are printed over each other (13 labelled countries: "South KoreaFrance", "UK" under "Netherlands"). `_place_label` (`scenes/scatter.py`) tries only the 8 places touching the marker and prefers covering a label to leaving the plot: try places further away with a thin leader line, make covering a label cost most, place the most crowded points first
- [ ] `box_plot`: with `explain` and a very narrow first box, the lines from "median" and "outlier" nearly coincide when the two labels stand close together
- [ ] A chart whose values reach from about -1e308 to 1e308 stops with an `OverflowError` in `value_axis` (`charts.py`)
- [ ] `carry`: when the move starts later in its step, the carried target shows at its final place, vanishes, then moves in (`carry_move`; seen in `diagram` and `sequence`)
- [ ] `carry:` cannot name a `diagram` edge (`edge:a->b`) as its destination, because the entry is split at `->`
- [ ] `overlap: 0` on a line of the same voice as the beat before makes `vidgen validate` warn that both lines would sound at once (`overlap_warnings`, `overlap.py`), although `docs/CONFIG.md` describes 0 as a tight reply that starts when the speech ends
- [ ] Kokoro with `emotion: {pauses: ...}` above 1 can put the added silence inside the end of a word ("goal!" with 1.4 was heard as "goal for"): `scale_pauses` (`tts/prosody.py`) inserts it at the middle of the punctuation token's time, where the word can still be sounding. Move it to the quietest point nearby
- [ ] `translate-template`: translating an `x` name of a `line_chart` (`Q2` to `T2`) renames the action target `point:<name>@Q2`, so the variant fails with an unknown target: only the series name is recorded as a reference, not the x name. The same for a translated label in `bar:<name>@<label>` of a `bar_chart` with `series`
- [ ] `bar_chart`: after the closing `highlight` step the dimmed value labels are not equally dim (`0.6` brighter than `14.2`), and a label already dimmed gets brighter. While a label counts up from 0, `format_value` shows a power of ten for a frame (`3.46 × 10⁻² min`); `become` in `_relabel` keeps the extra glyphs as transparent copies, and `set_opacity(0.4)` shows them on top of the others
- [ ] An `image` scene shows an animated GIF as its first frame, without a warning, and `video_clip` refuses `.gif`. Accept `.gif` in `video_clip` (`ClipReader` reads it; loop by default) and warn in `image`
- [ ] The `highlight` action paints every part of an SVG picture (`image`, `end_card` logo) in one colour, so a logo on a plate becomes a solid block; `docs/CONFIG.md` says it tints the picture, as it does for a PNG
- [ ] `feynman`: after `swap_channel` to another diagram and back (`top_decay`: `leptonic`, `W`, `leptonic`) the reaction line stands lower than before and crosses the diagram (`swap` in `feynman.py`)
- [ ] `vidgen split-sheet --out FILE` (a file, not a folder) ends in a `FileExistsError` traceback instead of a clear message
- [ ] A photo with an EXIF orientation stays sideways in the subjects' stylesheet (`videogen/sheet_layout.py`, `subjects.py`), in `vidgen split-sheet` (`split_sheet.py`), and, as a PNG or WebP, wherever FFmpeg reads it (the opening picture in a guide, ComfyUI inputs; FFmpeg turns only JPEGs): open them with `vidgen.pictures.open_upright`, which also keeps 16-bit greys from turning white there
- [ ] An SVG whose `<use>` repeats itself, or nests repeats to millions of shapes, passes `vidgen validate` and then ends the render in a `RecursionError` or never finishes (`svgclean.py` counts repeats only in files with `opacity` or `visibility`)
- [ ] Manim 0.19 to 0.22.0 with Pillow 13 stops every picture and clip scene with `ValueError: Invalid mode for data type` (`Image.fromarray(..., mode=...)`); Manim 0.22.1 with Pillow 13.0 renders them. An environment that keeps an older Manim still meets it: require `manim>=0.22.1` on Python 3.11 and later
- [ ] `bar_chart`, `icon_grid`, `photos`, `pie`, `timeline`: `highlight: true` (and `now: true` in `timeline`) counts as index 1. In `bar_chart`, `icon_grid` and `photos` a repeated label makes `bar:<label>` or `item:<label>` name two things. Refuse them with a clear message, as `quiz` refuses a boolean `answer`
- [ ] `load_yaml` does not limit nested YAML aliases enough: 20 doubling levels in an included cast take about 10 s to load. Count the expanded nodes and refuse the file above a limit
- [ ] `vidgen render --scene ID` promises to join the other scenes' existing renders as they are, but after the join it draws the whole `thumbnail: {scene: X}` scene again when X is out of date (`_frame_thumbnail` in `thumbnail.py`; a three.js scene: 10 more minutes), and stopping it there leaves X without its clip. With `--scene`, take the frame from X's existing clip and say that it is out of date
- [ ] After `vidgen tts --force`, an older recording of the same line under another or unused beat id in `audio/` can come back when beats are moved
- [ ] `vidgen tts --force` together with a newly added emotion or effect whose step fails: the next run can put a needless copy in `audio/.replaced/`
- [ ] The error for an OpenRouter speech reply without audio (`as_wav`) quotes the reply without removing the API key; use `no_audio_error` of `tts/audio_reply.py`
- [ ] `vidgen readback` (and lint's `readback`) counts a spelling variant as a misheard word: the text says "gray", faster-whisper writes "grey", and the beat is flagged. Treat US and UK spellings (gray/grey, color/colour) as the same word when comparing
- [ ] `vidgen validate` prints `theme contrast: palette[0..4] ... too low` for a project with only `web` scenes, which never draw the palette: check the palette only when a scene uses it
- [ ] `tests/test_tts.py::test_changed_voice_is_voiced_and_timings_move_along` fails when `ELEVENLABS_API_KEY` is not set, although its provider is a fake: set a dummy key with `monkeypatch`
- [ ] `tests/test_schema.py::test_examples_validate_against_their_schema` (slow) fails for `outbound` and `gallery`: the `space` scene accepts one `camera` move written as a mapping, but the JSON schema allows only a list
- [ ] A bad action target gives `storyboard --json` an empty `problems` list, with the place only in the message: `plan_actions` (`actions.py`) raises without `problems=`
- [ ] A label of `function_plot` or `plane_geometry` with a grouped field (`{y:,.1f}`) stops with a `ValueError` at −1000 and below: `float(text)` in `_number` (`scenes/math_axes.py`) reads the text back
- [ ] Numbers still with English marks in every language: `calculation` (LaTeX needs `{,}`, and its term matching reads the TeX), the scenes that write English sentences (`orbit`, `gwas`, `population`, `mass_spectrum`: `local_numbers = False`; other science scenes format their own), `web` pages with their HUD. Not done either: Indian 2-digit groups, no group mark below 10 000 (es, it, pl, pt-PT), a space before `%` (de, fr)
- [ ] Axis and bin settings of the charts (`y_min`, `y_max`, `x_min`, `x_max`, `baseline`, `bin_range`, `bin_width`, `scale_min`, `scale_max`, `center`) still take an unquoted `1:45` as 105: use `UnchangedFloat` (`scenes/chart_numbers.py`)
- [ ] `comparison` draws mirrored text out of the frame when very little height is left (9:16 with captions and a `side_picture` of `width: 0.5`); it only logs "do not fit"
- [ ] 9:16 captions can leave one word alone on a line ("Wait / while the coffee swells."): the line-break costs in `cues.py`
- [ ] `vidgen imagegen --scene` cannot leave out a finished picture of a scene with several, so going on after a failed `--force` pays for it again (the message says so)
- [ ] `vidgen tts`: after a `--force` whose voice effect failed in ffmpeg, a new variant voiced before the retry can copy the old take from a third variant (from reading `find_recordings`)
- [ ] `vidgen plan`: `prose.compress` capitalises a label's leading code name (`x_y` → `X_y`) and drops its parentheses (`main()` → `Main`): it gets plain text, so it cannot tell code from words
- [ ] `vidgen plan`: a version such as `3.10` in a table column beside text (`beta`, `3.9.1`) is drawn as `3.1`; the column rule compares decimal cells only
- [ ] `vidgen plan`: a stat's label is only the time when a verb with an object stands before "to" ("The government increased spending to $40 million in 2020" → "in 2020"), when that object has over six words, and after a change verb outside English
- [ ] `vidgen plan`: in a sentence over 15 words, a negation in another beat than its number is not seen (`narration_beats` cuts the sentence before `amounts.py` reads it)
- [ ] `calculation`: a sum, difference or logarithm that rounds up to the next power of ten shows one decimal too few (`log10(9.9)` shows 1.0, not 1.00; `9.46 + 0.5` shows 1.0 × 10¹, not 10.0). A higher figure count alone is wrong (it shows 0.996 and gives later steps a finer last place): keep the last decimal place in `Quantity`
- [ ] `calculation`: whole numbers ending in zero count few figures (`100 m / 9.58 s` shows 1 × 10¹ m/s); `vidgen validate` could suggest writing `sig: 3`
- [ ] `translate-template`: a text reworded and then changed back keeps `stale: true` although its source matches again; and with the same source text twice in a scene, an item can keep a stale translation while a finished one sits in `removed` or `obsolete`
- [ ] `build/<quality>/audio/timings.json` (`vidgen render --audio-only`) is shared by the configs of a folder: `vidgen audio check` can read another config's sound (`delivery.rendered_files`)
- [ ] `vidgen audio check film.yaml` treats the config as a sound file: `cmd_audio` (`cli.py`) knows only the names in `CONFIG_NAMES`; `cmd_motion` uses `CONFIG_SUFFIXES`
- [ ] `vidgen remote` (exec route) brings an MP4 back without updating the local `build/outputs.json`, so it can replace another config's video, and a later `vidgen render` can name the wrong config (seen by reading the code)
- [ ] `vidgen remote` (`place_file` in `remote.py`) replaces a text file in `output/` that was edited before the run started, without a copy or a warning
- [ ] A bottom `lower_third` makes way for bottom captions but not for bottom `lyrics`
- [ ] `vidgen animatic` can be silent: `stills_current` (`storyboard.py`) ignores whether the scenes were rendered with sound, so it reuses those of `render --preview --no-audio --frames`
- [ ] A very short caption cue ("Hi." before a long sentence) stays on screen for about 0.3 s: `caption_cues` has no minimum duration
- [ ] `population`: with equal fitnesses (`s: 0`) the card says "AA is fittest: A rises towards fixation"; with fitnesses 0.8/1/1 it says "Aa is fittest" although aa is equal (`_with_notes`, `genetics/population.py`)
- [ ] The calculation lint reports correct narration: "50 kilowatt-hours" is read as "50 kilowatt", "half a million joules" as "a million joules", "ten to the minus nine metres" and `10^-9 metres` as "nine metres". It also misses wrong values with "trillion" and "three quarters of a second" (`said_values`, `_numbers`, `spoken_unit` in `quantities/accuracy.py`)
- [ ] Science lints report correct sentences: "The proton is made of two up quarks and one down quark, so its charge is plus one" (`charge_claims`, an error, so `vidgen lint` fails), "Meiosis has two divisions, and the first one makes two cells" (`count_claims`), "If q squared is one in ten thousand, carriers are one in fifty" (`hw_claims`). Other correct sentences that end as an error: "An atom that loses an electron is positively charged", "An atom with eleven protons and ten electrons has a charge of plus one", "The deuteron is a proton and a neutron, and its spin is one", "The up quark is lighter than the down quark, and its charge is plus two thirds": judge a charge or spin only when its subject is clear
- [ ] `narration: {pad: .inf}` or `duration: .inf` stops `vidgen validate` with an `OverflowError` traceback: refuse numbers that are not finite in `config.py`
- [ ] `vidgen export clip --width 121` stops with libx264's "width not divisible by 2": round the width to even, or refuse it clearly (`export_clip`)
- [ ] `number_line`: a very short jump that overlaps an earlier one is drawn as a huge circle across the frame (`_jump`: the stacked rise over a chord near 0, stretched by the arrow tip); the label of a point at an end of the line can run off a 9:16 frame
- [ ] `number_line`: the labels of nearby points (1.4142 and 1.5708) are drawn on top of each other (lint reports it); stagger them as `lift_clear` does for jump labels
- [ ] `mass_spectrum` with `seed: {}` stops `vidgen validate` with a raw Python error instead of a clear message
- [ ] `vidgen plan`: in a list of short nouns the prose around the list becomes the beats of the items, also when it is unrelated ("Wash them first." after the list is spoken on an item) and the nouns are never spoken
- [ ] `vidgen plan`: a sentence made from a list item capitalises a brand name ("iPhone" becomes "IPhone.")
- [ ] `vidgen plan`: footnote and link definitions inside a blockquote, or indented four or more spaces in a list, are still spoken; code fences and task lists inside a blockquote are read as text
- [ ] `vidgen plan`: Pandoc `^[inline note]` and `[@key]`, and Obsidian `[[Page]]`, stay in the voice and on screen
- [ ] `vidgen plan`: a table column of postcodes or ranks becomes a bar chart
- [ ] `vidgen plan`: the step "Heat to 90 °C for 5 minutes" becomes the stage "Heat to 90", without the unit
- [ ] `vidgen plan`: the bullet "Unlike viruses, bacteria can be killed by antibiotics" becomes the item "Unlike viruses"
- [ ] `calculation`: an unquoted YAML number loses its written figures (`2.50` counts 2, `6.0e+5` counts 7); `vidgen validate` could ask for quotes
- [ ] `calculation`: `5.00 m - 4.996 m` shows 0.004 m, finer than the inputs allow
- [ ] `vidgen plan`: a table column of years ("Founded": 1976, 1998) becomes a bar chart
- [ ] `vidgen plan`: a list item `1914 to 1918: war` gets the date `1914` and the title `To 1918`
- [ ] `vidgen plan`: "A maximum of 40%" shows a plain 40%, without its limit
- [ ] `vidgen tts`: speech kept as `audio/.takes/<hash>.wav` after a failed conversion is never removed once the beat's text changes
- [ ] `vidgen slides --separate` shows no pictures when the output name has `#` or `%`: `make_slides` does not URL-quote the picture and MP3 links
- [ ] `function_plot`: a curve with very small values (`1e-10 x`) looks flat, because `auto_y_range` has absolute limits
- [ ] A cut keeps `match_previous` and `continues: true` of a `video_clip` scene whose scene before is left out, so the variant fails validation or matches the wrong clip: `apply_cut` (`cuts.py`) drops only `transition` and `carry`
- [ ] `cut: {end_card: ""}`, and a `mutation` scene with `variant: ""`, make `vidgen validate` print a traceback
- [ ] `vidgen plan`: `> "..." — Author` on one line keeps the author inside the quote
- [ ] Translated subtitles (`vidgen subtitles`) can be too fast to read, with no warning
- [ ] `video_clip.pointer_sounds` is missing from its section of docs/CONFIG.md (the slow `test_every_builtin_scene_and_param_is_documented` fails)
- [ ] Curve labels: `pretty_expression` and the custom fit label leave a name written right after a number (`2pi`, `2tau`) as it is; `2*pi` becomes `2π`
- [ ] `histogram` with `mean` and `median` close together: the median's dashed line runs through the mean's label
- [ ] `histogram` with unequal bin widths draws raw counts, so wide bins look too large: a `density` option and a warning from `vidgen validate`
- [~] Scripts with combining marks (Hindi, Tamil, Thai, decomposed accents): whole-word matching is done; left: `textnorm` splits words at vowel signs, so readback misses wrong words; `।`, `؟`, `،` are not sentence or clause ends in `speech.py` and `cues.py`
- [ ] A variant whose scene or beat ids differ from the base's only in letter case is not reported (they share narration files on Windows and macOS)
- [ ] `output: con` (or `lpt1`), a variant `con` or beat ids `con` / `nul` pass `vidgen validate`, though they are reserved device names on Windows; so do names Windows cannot keep, ending in a dot or a space (`"film."`)
- [ ] The narration warnings in `vidgen validate` miss `__bold__`, `[INSERT NAME]`, `{{name}}` and `FIXME:`
- [ ] `vidgen validate` does not say that a designed thumbnail's font lacks a symbol of its text (⇒ in Source Serif 4); only `vidgen thumbnail` and `vidgen render` do
- [ ] A designed thumbnail draws letters its heading font lacks (Hebrew, Chinese with Inter) as empty boxes without a `glyphs` check, which covers only emoji and symbols
- [ ] `vidgen translate-template` writes YAML into a new `translations: x.json` file, which vidgen then refuses as invalid JSON
- [ ] Edits to an extension package linked into `extensions/` (a symbolic link) do not change the render fingerprint
- [ ] `scenes/video_clip.py` imports `vidgen.clip_join` (`MatchPrevious`, `match_previous_problem`, `opening_treatment`), `vidgen.clips` (`FrameTreatment`, `clip_timing`), `vidgen.clip_pace`, `vidgen.redact` (`ClipRedaction`) and `vidgen.videoplan` (`VideoPlan`) directly, so a built-in uses what an extension cannot import from `vidgen.api`. Fix: export those names from `vidgen.api` (as Step 157 did for the level layers), or move the join into a helper `vidgen.api` already exports; then remove `PRIVATE_IMPORTS` in `tests/test_builtin_scenes.py` (`test_builtins_use_only_the_public_api[video_clip.py]` is `xfail(strict=True)` until then; found in Step 327, left to the owner in Step 335 because it changes the public interface)
- [ ] Word anchors (Step 156): an offset like `@mid-20s` reads as the word `mid` minus 20 s (write `"@mid-20s+0s"`)
- [ ] MCP: large documents (a long video's `lint` / `storyboard` JSON, `schema full=true`) are not trimmed and can exceed a client's tool-output limit (Step 59) — page or summarise them
- [ ] MCP on Windows: process-tree kill on cancel is untested; no session with a real client (Claude Desktop / Code) was possible here (Step 59)
- [ ] `equation_derivation`: a `highlight` colour on a step is not carried into its dimmed copy; `code`'s own highlight steps reset opacities a `dim` action set (Step 37)
- [ ] Not run on real Windows / macOS: font registration, MiKTeX's install prompts, long paths (Step 7 onwards)
- [ ] Renders are not byte-reproducible at a width that is not a multiple of 16 (the 854x480 preview): Manim's libx264 encode (via PyAV) of identical frames varies between runs in fast-moving shots; compare frames before encoding or use mod-16 sizes (Step 88, found in Step 87)
- [ ] Kokoro `vidgen tts` needs more than the 1500 MB cap (killed after three beats twice; finished under 2500 MB, peak ~2.2 GB): find out whether memory grows per beat or per voice (Step 88)
- [ ] A shape swap resets that part's style: a dimmed or faded character's speaking mouth or blinking eyes show at full opacity (Steps 67, 78)
- [ ] A walk's run time is planned when its batch starts: two walks of one character due on the same frame both start from its position then; `enter` on a character already on screen first jumps it to the edge (Step 79)
- [ ] An SVG character or SVG prop outside `assets/` is not in the scene fingerprint; `use` elements pointing into a part are not followed when splitting an SVG character (Steps 69, 75)
- [ ] `vidgen mcp`: files found by scanning a folder (`assets/sfx/`, `assets/icons/`, `audio/`) are not confined to the root; a link there can point outside (Step 102)
- [ ] Lint `facing_away` takes the nearest character as the listener, so a speaker turned to the one it addresses farther away is reported (seen on a seated speaker in the Step 102 showcase draft) (Step 102)
- [ ] `theme.fonts.body` has no effect on text drawn without a font role, captions among them: `fit_text_sized` in `layout.py` falls back to `theme.font`, while docs/CONFIG.md ("Fonts") lists subtitles and captions under the role `body`. Seen with `fonts: {heading: Jost, body: Jost}`: the captions stay Inter; `font: Jost` works
- [ ] Changing `voice.voice_id` marks every scene out of date, also without new narration: `voices` is left out of the scene fingerprint, `voice` is not (`fingerprint_inputs`). Captions read the voice's colour, so keep what is drawn
- [ ] `redact: [0.1, 0.1, 0.2, 0.2]` (the outer list is missing) prints the same error four times; say once that `redact` is a list of areas
- [ ] The "shown elsewhere without `redact`" warning cannot be silenced when the other scene plays a harmless part of the same recording
- [ ] `ctx.music.t0` leaves out a scene theme's `start` and `section` (`score.themes`): `_cue_entry` in `web/music.py` reads them from the placed cue, which `plan_score` (`mix.py`) makes without them
- [ ] Composed music (`compose:`) rendered again from the same score sometimes differs by up to 0.009 of full scale between processes, so a cleared `build/music` can draw `music_data` scenes again (`synth.render_score`)
- [ ] `screenshot`: `dim: step<N>` on a step with typed text makes that text nearly invisible on its field
- [ ] A `type` text of a `screenshot` step, or a narration text, made only of invisible characters (zero-width space) is accepted by `vidgen validate`: the first stops the render with a traceback, the second is sent to the voice as a paid request (so are `...` alone and an emoji alone)
- [ ] `music_data`: a custom `t0` above about 89 000 s on a looping score stops with an `OverflowError`
- [ ] `pronunciation: {word: ""}` drops the word from the voice, and `vidgen validate` says nothing
- [ ] A `callout` with `kind: circle` around a wide `table` cell cuts through the text of the next cell; on a `pie` slice the mark is the slice's bounding box, so it also frames its neighbours
- [ ] A later callout avoids only the label of an unnamed kept callout, not its mark or its line
- [ ] `line_chart` in 9:16: a callout on the last point covers the legend's last entry and part of the curve
- [ ] `line_chart` with `stops`: the grid is drawn over the end labels, and lint then reports `covered_text` (also for the guide's own example): put the grid below the lines and a plate behind labels inside the plot
- [ ] `diagram`: a hub with five labelled arrows, `LR` in 9:16, stacks its labels over neighbouring arrows
- [ ] `diagram`: a plain word wider than the wrap width shrinks inside a box of its full width; `measure_text` of plain text is 4 to 16 % short, so a node can get a line more than planned
- [ ] `bullets` in 9:16: a long heading becomes three lines about half the size of the bullets, and lint says nothing
- [ ] `process` with `layout: circle` in 16:9 with captions: stage texts of 2 to 4 words fall below the readable size while much of the width stays empty; widen the cards
- [ ] Subtitle and caption lines can split a time ("at 9 / a.m.")
- [ ] `output: {path: out.mp4}` gets the misleading hint "quote text that contains ': '"; it should say `output: out.mp4`
- [ ] `tests/test_guide.py::test_scene_chooser_names_every_type_and_real_params` (slow) fails: it takes the step key `click` of `screenshot` for a param

Quality (what an agent's video looks like)
- [ ] The true peak printed by `vidgen render` is that of the mix before the AAC encode, so a delivered MP4 can stand over `audio.true_peak` without a word: a dense Short (`target_lufs: -14`, `true_peak: -1.5`, `bitrate: 256k`) printed -1.9 dBTP and its MP4 measured -0.6; docs/CONFIG.md tells of 192k only. Measure the joined MP4 as well, and warn when it is over the limit. One cause: the temporal noise shaping of ffmpeg's AAC encoder adds clicks to a mix with sharp transients. One mix at -2.9 dBTP became +2.4 at 192k and +4.7 at 256k (ffmpeg 6.1), and -2.5 / -2.4 with `-aac_tns 0`, so pass that option wherever `aac` is encoded (`render/ffmpeg.py`, `export.py`, `audio_encode.py`)
- [ ] A changed sound draws every `web` scene again: for page types (and in any project with extension code) `unused_assets` (`render/asset_use.py`) counts each file under `assets/` as a possible picture, so a new `assets/sfx/ping.wav` gives "files changed: assets/sfx/ping.wav" although the page never loads it. In a three.js Short whose sounds are tuned last, each change costs a full render (half an hour or more). The same happens with a Python helper in `assets/` that only makes or checks things (edit `assets/prove_green.py`, then `vidgen render --dry-run`: "files changed: assets/prove_green.py" for every `web` scene). The page server knows which files a page asked for: leave out `sfx/` files and `.py` files that the last render did not load
- [ ] The Manim pass of a scene with `music_data` still repeats after a music edit elsewhere in the video (its browser clip is reused), because `_web_music` (`render/fingerprint.py`) hashes the whole video's music: hash the computed gain curve per scene
- [ ] `vidgen lint --final` after an unchanged `vidgen render` draws every scene again, because `render` does not write the layout and stills that lint reads (a 34 s three.js Short: stopped after 9 minutes). Let `render` record them, or let lint draw only its stills
- [ ] Charts that change (Step 162): no caption or title per change; bars cannot enter or leave a race (labels fixed), `x` cannot change; no guide line from a line chart's cursor to the axes; `pie` / `heatmap` / `scatter` do not change; no example re-sorts bars (`examples/gradient-descent` shows a line chart's changes and cursor); a rescaled axis' ticks keep the decimals of the unlabelled ticks (`5.0`, `10.0`)
- [ ] `function_plot` (Step 160): a function of a parameter animated over beats (`a` in `a x^2`); parametric / polar curves; LaTeX labels; a dot's label plate does not avoid other curves; `trace` moves in x only
- [ ] `terminal` (Step 159): no general split with another scene type (only the `code` pane); a long session does not scroll (`clear` starts a new page); one colour per output (`code_morph`'s `reveal` uses `entrance_time` since Step 164)
- [ ] `code_morph` (Step 158): `code_walkthrough` does not morph between versions; a token moving to another line (a line split in two) fades out and in instead of gliding (a `reveal` action's morph takes 1.5 s since Step 164)
- [ ] Built-in pronunciation (Step 165): lists for ElevenLabs, OpenRouter and other Kokoro languages; no MCP tool for `list-pronunciation`; the respellings were checked as misaki phonemes, not by listening to Kokoro's audio
- [ ] Phase P review (Step 164): a term in `accent` colours like the default tangents, jump arcs, angle marks and terminal prompt (documented, not linted); a number line or function plot in 9:16 under karaoke captions leaves a tall empty band (the plot keeps its aspect); the karaoke band reserves two lines in 16:9 (`max_lines: 1` frees one); readback's single letters ("w") and short words come out "doubtful" with Kokoro
- [ ] `vidgen plan`: prose-derived bullet items are truncated sentences ("Every request that reaches database costs"); a closing sentence can be split between two scenes; icon search is English-only; no cues for `network` / `line_chart` / `pie` / `map` / `screenshot` / `video_clip`; nested list items dropped; an intro of 2+ sentences becomes its own `bullets` scene; TODO texts in English (Step 58)
- [ ] 9:16 stills: `code_walkthrough` listing small (a 5-line file wraps a line), `image` `fit: contain` leaves bands, a `world` map view spanning most longitudes is a strip (Step 57)
- [ ] `reserve` is per whole scene: several reserving overlays + captions shrink content until `min_font` fires (Step 48)
- [ ] A frame thumbnail's text is not measured (`min_font` / `contrast` at 320x180 from a `--frames` render or lint stills) (Step 50)
- [ ] `translate-template`: translating the label of a `diagram` or `iso_diagram` node written as a shorthand or without a label renames the action target (`node:Data` -> `node:Dados`) while the id stays, so the variant fails validation (`_scene_texts` in `translation.py`)
- [ ] `translate-template`: a label named in `carry:` (`carry: ["item:Speed"]`) is not renamed with its text, so the variant fails with an unknown target; `into:` of `transform` looks the same from reading (`_scene_texts` visits only an action's main target)
- [ ] `shorts suggest`: two files both written by the command (`shorts.yaml` and a second `--out`) reuse `short1`, and the variants merge
- [ ] Locale: `map` English country names, `"A -> B"` arcs naming translated pins, `lint_ignore` / `point:` targets do not follow translations; no-space languages cut cues only at punctuation (Step 51)
- [ ] A storyboard / lint view of the frames around each transition and carry (Steps 47–48)
- [ ] Cartoon lint: a speaker wholly out of view (the camera still on a flying prop, a pan not yet back) is not reported; no `depth` in the layout dump (characters at different depths overlap like same-depth ones); boxes, not pixels, decide what hides a face; keyed moves and jumps count as standing (Steps 84, 88)
- [ ] `examples/cartoon` with real Kokoro audio: three beats still read at 3.54–3.68 words/s (`narration_speed`) at `speed: 0.8` / `0.85` (Step 88)
- [ ] Characters: a portrait stage leaves a tall empty sky (Step 73; elbows and knees came with Step 92)
- [ ] Automatic directing: English word lists only (negations, gestures, manners); a speaker with several listeners and no answer looks at nobody; a look aims where the speaker stood when it starts; a close-up waits for its speaker's changes at the beat start; a written `zoom` with `until` is not followed; depth and props are not in the predicted stills (Steps 89–90)
- [ ] Screenplay grammar: no verbs for props, sitting, shots or overlaps; a walk to a character aims where it stood at the beat's start; one set per scene; ElevenLabs voices not chosen; generated voices may repeat a cast's voice (Steps 91, 93–95, 100, 101)
- [ ] Limbs: no knees in `jump`, no follow-through on forearms, no YAML `reach` / `plant`, no SVG `data-end` hand point (Step 92)
- [ ] Props in hands: a held prop is not mirrored when its holder turns; `dim` / `highlight` on a held prop pauses its following; no `on: <prop>`; `give` turns both characters at once (Step 93)
- [ ] Sitting: not on the ground or a table; a seat or lean edge at another depth than the character is not refused; no arms on the prop while leaning; no foley for sitting (Step 94)
- [ ] Shots: a shot does not follow a walk; `pan` / `follow` in a shot end it; the planner takes a seated character's head top from its standing height; the near character of `over_shoulder` is not drawn larger (Step 95)
- [ ] Reframe: x only (no zoom on the speaker in a tall frame); props and non-speaking walkers not framed; an `enter`'s side predicted from the written camera; a `follow` with `until` suspends reframing for the rest of the scene; `examples/cartoon`'s 9:16 variant needs the hill's `follow` changed to lint clean (Step 96)
- [ ] Light: particles not graded; no stars over a picture background, no twinkling; a jump or a close-up can still bring a head among the stars; shadows do not stretch with a low sun; a lamp lights nothing; no top-level `light` (Steps 97, 102)
- [ ] Rain across a scene cut: rain started by a scene's first-beat `particles` action begins after the set's 1 s fade-in, so the bed fades out and in at the cut (only a stage `particles` param carries it as one bed); a seated character on a low rock hides the rock and reads almost as standing at 16:9 (Step 106)
- [ ] Wind: not relative to a walking character; held and SVG props (except `blow_away`, Step 104), layers, pictures and SVG characters do not move; no top-level `wind`; long hair turns as one piece instead of bending; an open umbrella does not tug its holder or flip (Steps 98, 104)
- [ ] Effect symbols: always drawn in front (no depth sort), not scaled up with a close-up beyond the head's size, a cycling symbol (tear, Zs) can be between cycles in a still, none for props; an `effect` and a `surprised` face each pop a sound (Step 107)
- [ ] Motion effects: no dust where a thrown prop lands, none for `keyframes` / `move_along`, `big` does not enlarge the gesture; the screenplay's `runs to` still writes a fast `walk_to`, not `run_to`; not checked in 9:16 or at night (Step 108)
- [ ] Rooms: no rain or snow through the windows, no door sound (an entrance through a door plays the `enter` whoosh), windows not checked against the ceiling or the frame's top, one vanishing point for tiles; an open door's leaf reaches past its `at` towards the edge (a door at 0.06–0.11 was cut, Step 116) (Steps 109, 116)
- [ ] Furniture: no lying on a bed, no prop on another (a basket on a counter: `lift` by hand), no sit / lean verbs or door marks in the screenplay's directions; a round character in an armchair hides it and reads almost as standing (Steps 110, 116)
- [ ] Depth and front view: no back view; `enter` / `exit` keep the walker's depth (a door at the wall's depth needs a `walk_to` there first); a speech bubble keeps its size and offset during a walk in depth; directing and reframing plan from start depths and sizes (Step 111)
- [ ] Cards and irises: `wipe_star` (optional) not done, only a circle, no iris on a prop; the screenplay's `iris_out` closes on the centre, not on the last speaker; an `iris_in` opening on a stage shows the set's own 1 s fade-in inside the circle; a wide card wraps "Later that day…" before shrinking (Steps 112, 116)
- [ ] Clothes and animals: patterns only on the body and skirt (not sleeves or trouser legs); one seated skirt wedge for every seat height; a kid's stage size is set by hand (`scale`); a bird's wings ignore sleeves and its toes are not drawn under shoes; mouse and rabbit tails do not swing with front-facing steps; the cat's tail is cut in `animals.png`'s first cell (`write_looks_png` keeps figures in their cells since Step 123, the still was not redrawn); the screenplay plans a turtle's or penguin's walk at a person's speed; a backpack's pack is drawn over a turtle's shell, and the shell hides most of a small chair it sits on; an owl's beak is short, so its lip-sync openings are small (Steps 113, 114, 123)
- [ ] Random casts: the contrast score compares look parameters, not drawn pixels; `vidgen cast` has no `--theme`; a screenplay's random looks ignore `--seed` until the 11 built-in looks are used; `look_alike` skips SVG characters (Step 115)
- [ ] Stage fades and props: a stage whose next scene carries a target out still fades each thing on its own in its outro (`clear_all(keep=)`; otherwise the fade in and out are one picture since Step 127); `prop_overlap` sees only beat-end stills (a prop put down on another mid-beat is not checked) and compares boxes, not drawn pixels (a tall thin prop beside a wide low one may be reported) (after Step 116)
- [ ] Voice sounds: one face per beat (the first sound's); a `[gasp]`'s surprised face also plays the foley `pop`; a beat of sounds only is impossible; the face of a sound at a line's start waits for the speaker's earlier actions (a `[laugh]` while entering shows after the walk) (Steps 99, 102)
- [ ] Overlaps: no per-beat dip / fade settings; the caption on screen at an interruption keeps its words after the cut; no overlap across scenes; never tried with ElevenLabs audio (Step 100); Kokoro's stored times stretch a line's last word over its quiet tail ("normal?" 3.01–4.78 s, heard 3.0–3.62 s), so an interrupt without `overlap` starts ~0.6 s after the word is heard (Step 102 follow-up)
- [ ] Voice kinds: only Kokoro voices are chosen by kind (OpenRouter models list no gender; ElevenLabs has no list here, the `# TODO:` names the kinds); declared characters' looks are not read for a kind (Step 102 follow-up)
- [ ] Includes: unused sets are not validated on their own; no set based on another set (Step 101)
- [ ] Phase I narration was not transcribed (Whisper check skipped in Step 102); Kokoro still reaches the 2500 MB cap during `vidgen tts` (page cache counted) and reads above 3.5 words/s at `speed: 0.85` (Step 102)
- [ ] Acting: a long beat makes a large speech bubble; a bubble following its speaker is not clamped to the view; `look_at` is reset by a later `pose` / `emote` (Steps 78–79)
- [ ] Motion: no follow-through on pose changes, gestures or keyed moves; no squash on footfalls; an `enter`'s wind-up happens off stage; a facing change flips at half; no facing or rotation along a `move_along` path, no `depth` / opacity keys; a lifted character walks in the air (Steps 80–81)
- [ ] Mid-action stills only for walks, gestures, jumps and keyed moves (not `pose`, `emote`, `turn`, `look_at` or camera moves); the character sheet shows no left-facing view, blink or gesture (Step 83)
- [ ] Foley: no panning by where the character stands, no depth / speed / ground variation, no landing sound, gestures and keyed moves silent; not listened to by a person (Step 86)
- [ ] Vehicles: no doors open; a beat's `shot` does not follow a ride within the beat; a rider's feet show under a car's side for a moment while it climbs in; a prop a rider holds keeps its size during a ride in depth; no vehicle words in the screenplay grammar; ride sounds not listened to by a person (Step 118)
- [ ] Water and air: a boat's ends are not checked against the water's edges (only its middle); `get_out` of a balloon stands the riders in front of the basket; no water in depth, no splash, no ride in depth on water or in the air; the balloon does not lean with the wind and the rocket's smoke does not drift; a balloon is 2.1 characters tall (a small stage `size` needed); `burner` / `launch` not listened to by a person (Step 119)
- [ ] Living props: a lamp does not light the room or the characters in front of it (its glow lies behind it); switching is instant (no fade); a carried lamp's glow keeps its place in the draw order; a tv has no sound, a clock does not strike; screenplay has no words for them (Step 120)
- [ ] Fire, steam, nature: a fire lights no character; its crackle plays while it burns in the scene, also with the camera elsewhere; a carried kettle's steam keeps its draw-order place; a fallen fruit is not a prop (cannot be picked up) and nothing checks that a `drop_fruit` `to:` character stands under the tree; birds do not land or perch; screenplay has no words for them (Step 121)
- [ ] Small props: no pouring / splash sound and the water wets nothing; a phone is answered with `switch_off` (no `answer` action); balloons let go are gone for the scene; held props are not mirrored with their holder (a watering can is turned round as it pours since Step 130); screenplay has no words for them (Step 122)
- [ ] Lightning, rainbows, the sun's path: a bolt only strikes the horizon (never a prop or a character), clouds are not lit from inside; a rain storm's thunder that would start after the scene's end is left out; the sun and moon move only with a `light` change and keep their size; long shadows only stretch along the ground (no skew); an animation in which a flash falls is redrawn whole (Step 127)
- [ ] Snow and fog: no footprints; no snow caps on swaying props in wind, on characters or held props; the layer never melts; no `fog` action (fog lasts the whole scene) and none seen through a room's windows; still fog with a walk in depth still costs ~13 % render time; screenplay has no words for them (Step 126)
- [ ] Robots and costumes: a robot's wheels do not turn while it rolls and make no sound; no idle hum; an SVG character's `antenna` / `cape` do not trail in the wind; a hat (`party_hat`...) on a robot covers its antenna, so its frightened spring is not seen (Steps 124, 130)
- [ ] Expressions: SVG characters have no `cheeks` / `bristles` or the Step 125 eye and mouth shapes; hats stay on frightened heads and floppy ears do not lift; a mood's spring restarts after a `PoseChange`; small muzzles show `laugh` / `tongue` small at preview sizes (Step 125)
- [ ] Set sounds and music: no door shake on a `knock`; knocks and creaks are centred (not panned by the door's x); no splash getting into or out of a boat or for a fruit falling into water; birdsong ignores snow and fog; a light change counts as one instant; the fire bed's crackles peak at −8 dBFS in single samples (50 ms RMS −30); no time signature on a music bed, one loop each; nobody has listened to the Phase L sounds, beds or music (Steps 128, 129, 130)
- [ ] Riding off: `ride_to` takes an x from 0 to 1 and a vehicle has no `exit`, so riders cannot leave the view (the rainbow-ride example's bicycle stops at 0.88 while the robot rolls out) (Step 130)
- [ ] Host timing: the previous beat's `host_point` and `host_react` are undone one after the other (0.6 s each) after the new beat's reveal and before its own point, so with a short line the new point lands at the beat's end (host-explainer `grow_b3` with Kokoro audio); undoing and the new point could be one move (Steps 134, 144)
- [ ] Host: no `reveal_steps` for `diagram`, `process`, `timeline` and the other types (the host only looks at their written highlights); a pointer line is not routed around content; a `host_move` walks in front of the content for about two seconds (seen over the text card's words); a `host_enter` on a title waits for the title's entrance; a `zoom` / `pan` moves the host with the scene; its idle counts as change for `dead_air` (Steps 133, 134, 144)
- [ ] Emotions: no breathy whisper (quieter, slower, lower: about −9 dB beside the other lines, Step 144); pauses edited in English only; one emotion per beat; `tts --json` does not list the emotion; ElevenLabs v3 tags never checked against the real API, OpenRouter's ElevenLabs models get no tags, no ElevenLabs `speed`, no `tag:` override (Steps 135, 136)
- [ ] Ready-made sets: laid out and checked for 16:9 only (the kettle's and till's `lift` are frame fractions); no sea or wind bed (beach and snowy hills are silent), no shop or classroom sounds; road / path span about 1.5 frames; `vidgen screenplay` does not look up built-in sets or know the new props' other words (chalkboard, cash register) (Steps 139, 140)
- [ ] Drawing style: no texture on non-stage scenes or under a host; the host's effect symbols and pointer line keep their width; the grain does not pan with the camera; character sheets and prop galleries draw plain (Step 142)
- [ ] Composed music, the composer: no chromatic passing tones or syncopated anchors in the melody, a generic 3/4 drum bar, no bridge between two moods (a run ends on its own cadence, the next starts on its tonic), stings at the settings' nominal tempo rather than the fitted section's, no pitch bends (symusic 0.5.9 ignores them) (Steps 146-148)
- [ ] Composed music, fitting: swells only from the type's `reveal_steps`, `reveal` actions and `sting: reveal` (not from stage actions such as a prop appearing, nor `video_clip`), and under narration the ducking hides most of them; a draft's piece is composed for the draft's timings, so it differs slightly from the preview's (Steps 148, 149)
- [ ] Composed music, tooling: rendering a fitted piece costs ~19 s for rain-check's 94 s, three moods, 13 parts, most of it the per-part loudness measurement (`loudness.kweighted_power`; symusic itself 1.2 s); offline with no cached SoundFont a composed render stops with an error instead of playing the moods' beds; no progress bar for the 32 MB SoundFont download, no `--json` for `vidgen soundfont` (Steps 145, 149)
- [ ] Composed music, listening: nobody has listened to the moods, the fitted pieces or the composed stings (MP3s `composed_*.mp3`, `composed_fit_*.mp3`, `phaseN_*.mp3` in the session outputs); rain-check's music sits low (−29 LUFS in pauses, −38 under speech, under the rain bed): the owner may want the storm and night `volume: -3` back to 0 (Steps 147-149)
- [ ] Dubbing: no per-language `overlap` / `interrupt`; OpenRouter voices named after a language (Voxtral `fr_marie_*`) are not swapped; voice labels (`Fen:`) are not translatable; a dubbed Kokoro interrupt has no word timings outside English; no `tts --all-languages` over MCP (Step 143)
- [ ] Readback flags: a beat's first word often comes out doubtful; two words heard as one ("Ever wondered" → "everwandered", probability 0.68) count as an unclear 2-word difference; no per-word audio clip to listen to; the `readback` lint rule reads only the cache (Steps 141, 144)
- [ ] A narration-only video stays at its narration's level (`audio.normalize: auto`): the host-explainer with Kokoro measured −22.3 LUFS integrated; an explainer for publishing wants `audio: {normalize: true}` or music, which the guide does not say (Step 144)
- [ ] Platform levels: a gap shows the parallax hills behind it, so it can read as a valley rather than a hole; draw a gap's sides or a darker depth (Step 155)
- [ ] Platform levels: rain, snow and fog stop at the plain stage's ground line, not on the tiles (Step 150)
- [ ] Platform levels: a move's `react` effect symbol and a `react` expression `surprised` during a move play no sound (an `effect` / `react` action's do) (Step 153)
- [ ] Platform levels: `enter` / `exit` pick up no coins or stars; a blocker that stepped back off the path is not followed by the replay any more (a later walk of it fails only at render); `close` on a door with someone standing in it is not refused (Step 152)
- [ ] Platform levels: climbing uses the front walk cycle (no hands on the rungs); walking through a low cloud shows the character inside it (Step 151)
- [ ] Platform camera: a `level.follow` hero waiting off stage for its `enter` puts the camera at the level's edge until it enters; the follow does not look ahead; `vidgen direct` and the reframe replay plan the camera's x only (Step 154)
- [ ] `small_speaker` measures a `head` part: an SVG character without one is not checked (Step 154)
- [ ] `vidgen screenplay` on a level: the directions' `at` times are estimated as on a plain stage (a wide level's walks take longer), no `climbs` verb, a level only through a front-matter or `--cast` set (Step 155)
- [ ] `web` scenes (Phase AK, Steps 328–333): `vidgen storyboard` and `vidgen lint` render the whole scene at preview size (no still-only path, Steps 331–332; `vidgen still` draws single frames of the page since Step 342, but lint and the storyboard do not use it); text inside pictures, WebGL or a canvas is not read unless declared with `layout()`, nor `text-shadow` / strokes, text covered by a later page element, or contrast over a gradient or picture (Step 332); only a chosen set of three.js add-ons is served (Step 334: no 3D text, Draco / KTX2 / Meshopt, HDR loaders, other controls; a page copies others into the project), and a page with its own import map (two maps) was not tried (Step 330); a file a page stopped loading stays in the fingerprint while the other quality's record lists it (Step 330); `<audio>`, GIF / WebP animation, workers, iframes, XHR / dynamic `import()` and observers are not on vidgen's clock (Step 329); of the shipped libraries (anime.js, Motion, D3, Chart.js, lottie-web) and GSAP only the calls in a measured table were run under the clock; Motion's `controls.time = t` in `frame` shows one frame late; a Motion, lottie-web or GSAP (without `lagSmoothing(0)`) animation playing by itself depends on the frames drawn before it (Step 336); build clips with alpha are about 1.5x larger at 1080p (Step 331; since Step 348 `render.intermediate: compact` keeps them about 4.6x smaller and `keep_intermediates: false` deletes them once used); a `region: bleed` page is not told where a Short's covered parts are (Step 331); nothing tried on Windows (renderer kill by `TerminateProcess`, content types, paths)
- [ ] `web` render speed (Step 349 measured it; the quick PNG, the frames clip written in a thread and a progress line are done): what is left of a WebGL page's frame is its own GL work in SwiftShader (about 1.1 of 1.24 s for the film page at 720p); a worker imports every scene type (`vidgen.scenes`, about 2.6 s a scene: lazy imports not done); `3d` scenes have no progress line and still use Playwright's screenshot path; canvas read-back, WebP / JPEG, screencast, `beginFrame`, two pages in one browser were measured and rejected; on a machine with more cores `--jobs N` and `split: true` draw in parallel
- [ ] `split: true`: a long one-scene film is still played through Manim in one process
- [ ] `split` for `space` and `3d` scenes
- [ ] Directed Kokoro delivery: pitch in semitones without changing the timbre, range, per-word pitch, stretch and gap; breathy whisper; speaker size; phonemes in `pronunciation: {ipa:}`. To be done where Kokoro runs and someone can listen
- [ ] A final quality better than CRF 23: `render.crf` stops at 23 because the scene clips are CRF 23 themselves; the scenes' own encoder needs the setting (`encode_colors.py`)
- [ ] `SoundTrack`: set a sound by the level of its loudest moment
- [ ] symusic 0.5.9 does not play a SoundFont as its file asks, so `music: {compose: ...}` does not either (`render_score`, `synth.py`; measured with GeneralUser GS). Pitch: an instrument's root key and scale tuning are ignored and its tuning stops at 1.2 semitones. Every drum kit in `INSTRUMENTS` is wrong: snare 22 semitones low in `drums` and `jazz_drums` (15 `soft_drums`, 7 `room_drums`, 21 `orchestral_drums`), closed hi-hat 18 (14 `room_drums`), side stick 17 to 23, orchestral bass drum about 8; cabasa 10 high, claves 15, woodblocks 10 and 16; the kick at most 2, except `room_drums`' second layer (24). Of the melodic instruments only three are wrong: `ocarina` 1.2 flat, and one of two layers in `accordion` (its upper octave, 12 low) and `music_box` (11 low). Pan: 5 % or more is fully in one ear, reverb included. `piano`, `harp` and `warm_pad` split into a left-only and a right-only half with 7 to 12 keys between (`calm`'s piano melody is in the right ear alone), as do the outer keys of the strings and the top of `choir`; hi-hats, cymbals and hand percussion are in one ear, the bass drum and snare of `orchestral_drums` in the left. Level: velocity only picks the sample; layers that share a sample get the first one's level and tuning. Envelope: attack, hold, decay and release count only where the preset sets them too; they are straight lines in amplitude (−6 dB halfway, where the file asks −50), the sustain level is ignored, and a decay shorter than the note is not played. No filter. Pan alone can be mended without a new player: symusic reads it ten times too large, so a copy of the SoundFont with every pan divided by ten plays it right (raise `RENDERER_VERSION`)
- [ ] `vidgen.api.play_notes(notes, program, ...)`, a SoundFont instrument for `SoundTrack`: not with symusic, whose envelopes a rewritten SoundFont cannot mend (item above). It also crashes Python with GeneralUser GS: programs 7, 84 (or returns garbage), 97 and 123, drum kit 56 on key 78 and kit 127 on key 102; the church organ (19) sounds 10.6 semitones high. It needs a small numpy player of vidgen's own (sample, loop, pitch, envelope in dB, pan, velocity); composed music could then use it, with someone listening and `RENDERER_VERSION` raised
- [ ] Composed music: `orchestral_drums` plays a timpani where the `march` pattern means a cymbal (`_drums` in `composer.py` uses key 49; that kit's cymbals are 57 and 59)
- [ ] `web` pages that are not repeatable (found in Step 349): a page with CSS transitions or animations that run on the compositor (`examples/web`'s `cycle`) gives 4 to 9 of 92 frames that differ between two screenshots of the same page state (by up to 25 alpha levels: the compositor moves them in real time between screenshots; `tests/test_scene_web.py::test_the_page_is_given_theme_data_beats_and_three` is flaky for this reason, 8 of 15 runs failed on Step 348's code and 4 of 15 after Step 349; a second screenshot of the same state was always the settled picture, 540 of 540 frames); a page drawn at a device scale other than 1 (`design_width`) differed in a few pixels (at most 6 levels) in 1 to 3 of 92–302 frames between two renders of the same code
- [ ] `ISBN-13: 978-0-306-40615-7` is refused: `normal_isbn` (`references.py`) strips the hyphen its next test looks for
- [ ] `vidgen schema` allows only a list for a `space` scene's `camera`, which vidgen also takes as one mapping (as in `examples/gallery/video.yaml`); the slow test `test_overlays.py::test_schema_checks_overlay_types_and_options` fails for it
- [ ] A clip with transparency (VP9 WebM) is drawn opaque (`ClipReader`, `clips.py`)
- [ ] A cut may lose the `ambience` that a left-out scene started (`ambience_entries`, `sound_design.py`); a music cue that names a scene added by `credits` or `cold_open` keeps every cue of the cut from being fitted (`_cut_cues`, `cuts.py`)
- [ ] Captions: a `terms:` name typed with combining accents gets no colour (`term_spans`, `terms.py`); Thai without spaces counts as one long word and shrinks
- [ ] Captions: a beat of only an emoji shows an empty box (the font's missing-glyph sign)
- [ ] `line_chart`: an end label with a letter below the line (`Groups`) stands about 5 px (1080p) above its value; use `text_baseline` (`scenes/baselines.py`)
- [ ] `line_chart`, `scatter`: the first x label stands about 5 px (1080x1920) under the lowest y tick label and beside it, so "0" and "Jan" nearly touch (`chart_axes`, `charts.py`)
- [ ] A generated shot's voice check (`videogen/freshness.py`) suggests `vidgen tts` for a beat whose WAV waits for `vidgen narration import`; that run pays nothing and names the import
- [ ] `vidgen tts --force` that fails on the first of two beats with the same line: running the second printed command first replaces the first beat's kept speech (`audio/.takes/` holds one take per text and voice); an MP3 reply is also lost while `audio/.written.json` is locked (`tts/run.py`)
- [ ] Two slow tests fail: `test_cli_models_from_cache_and_ledger` (`tests/test_videogen.py`) expects 33 listed models and gets 34; `test_an_earlier_job_is_not_blocked_either` (`tests/test_videogen_input_freshness.py`) deletes the cached clip and expects the ledger's job, but the clip comes back from its take
- [ ] Two `pytest` runs side by side in one folder share Manim's `media/` cache; an empty SVG left there makes later tests fail until it is deleted. Give each test run its own media folder (`tests/conftest.py`)
- [ ] `icon_array`: after `hide: rest`, the next group's step brings the unlit icons back; three panels with four long labels each take about 20 s to lay out
- [ ] A crossfade longer than the scene it leads into (1 s into a 0.6 s silent scene) is shortened at the join, with the advice to render again, which cannot help (`_overlaps`, `render/pipeline.py`)
- [ ] `also_rendered_note` (`render/pipeline.py`) does not name "another WebGL backend" as a reason, although `_unusable_reason` has it
- [ ] A value format with no number field passes: `value_format: "0.0"` writes `0.0` on every label and `",.1f"` writes `,.1f` (`check_format`, `layout.py`). Refuse such patterns
- [ ] Narration with sound effects but no music and no normalisation has no limiter: `mix_audio` (`mix.py`) writes no mix and `_audio_inputs` adds the tracks with `normalize=0`, so loud effects can clip
- [ ] `{type: highlight, target: "item3"}` gets the advice to remove `target` (`config.py`), which leads to "unknown action 'type'"; suggest `{highlight: "item3"}`
- [ ] The guide's entry page says a bar appears at beat *i*, but `bar_chart` shows all its bars at once unless `reveal` is set
- [ ] `vidgen translate-template` leaves out `publish.tags`, `publish.hashtags` and link labels without saying so
- [ ] `*italic*` in on-screen text is drawn with its asterisks, and `vidgen validate` says nothing
- [ ] One long label shrinks alone beside normal ones: `icon_grid` in 1:1, category labels of a `bar_chart` (also the highlighted one of only five bars)
- [ ] `end_card`: a long web address shrinks to an unreadable size instead of breaking at a slash
- [ ] A required value emptied by a ` #` (`text: #1 in the world`, `primary: #ff0000`) stops with "the value is empty" and no word about the `#`; `[One #1, Two]` gives only PyYAML's error (`Project.load`, `read_config_file`)
- [ ] `vidgen plan`: `**Check** the output file now` is spoken as "The output file now." (`_step_sentence`); comparison and pros / cons lists drop the description of an item without a TODO (`plan.py`)
- [ ] `test_changed_voice_is_voiced_and_timings_move_along` (`tests/test_tts.py`) fails where `ELEVENLABS_API_KEY` is not set: give it a fake key
- [ ] With `cold_open: [beat ids]`, config errors name `scenes[N+1]` instead of the scene as written (`_cold_open`, `delivery.py`)
- [ ] `open_upright` (`pictures.py`) copies a whole photo before it is cropped: 96 megapixels take about 1 GB and 2.7 s per scene
- [ ] Possible: `bar_chart` values flash scientific notation for a frame while the bars grow (values below 1)
- [ ] `excerpt`: the title is off centre, or hidden in 9:16, beside a host or `side_picture`: `Excerpt.construct` calls `chart_title` without `area`
- [ ] `vidgen timings -o` may replace files in `build/`: `output_guard` does not protect that folder
- [ ] `docs/gallery/web/web.md` lacks the newer `web` params (`fade`, `flight_data`, `film_data`, `split`, `voice_data`): regenerate it with `vidgen gallery`

Nice-to-have / performance
- [ ] `film_data`: the film's times are computed again for every opted-in scene, so the fingerprints of a film with 60 such scenes take seconds: compute them once per project state
- [ ] Feature: `pause_before: {"@word": 0.35}` on a beat: silence inserted before a word of the line, made in the played copy (`narration_lines.py`)
- [ ] Placing one `connect` arrow or `callout` label in a long code listing takes 1 to 2.5 s, nearly all in `label_avoid` (`callout_action.py`)
- [ ] Short large numbers on charts and `stat`: `value_format: short` writes `1.45B`, `345M`, `$990M` with the letters the axis uses (`tick_texts`); two different values must not read alike
- [ ] `table` in 9:16: a stacked layout, one card per row, when five columns shrink the text below the readable size
- [ ] Tests left out of the default run (`@pytest.mark.slow`, Step 327): make each faster and remove its mark, keeping the default run (`python -m pytest -q`) under 5 minutes (owner's request, 2026-11-08). 1926 of 8184 tests are left out, about 10719 s of test time measured file by file on the owner's 1-CPU machine (per-file table in HANDOFF Step 327, `git show f5525a2^:HANDOFF.md`; `python -m pytest -q -m slow --collect-only` lists them). Seconds saved (tests left out) by file: `test_schema.py` 634 s (74), `test_music.py` 615 s (65), `test_builtin_scenes.py` 531 s (132), `test_studio_stems.py` 477 s (26), `test_molecular.py` 359 s (3), `test_cycle_energy.py` 355 s (6), `test_music_templates.py` 336 s (23), `test_presets.py` 291 s (9), `test_phase_l_review.py` 231 s (4), `test_chapter_export.py` 175 s (5), `test_pedigree.py` 168 s (3), `test_actions_coverage.py` 165 s (99), `test_mcp.py` 159 s (13), `test_expression.py` 137 s (6), `test_icon_scenes.py` 136 s (20), `test_cartoon_outfits.py` 134 s (55), `test_frames.py` 133 s (4), `test_music_check.py` 124 s (12), `test_population.py` 113 s (3), `test_cell_scene.py` 107 s (9), `test_cartoon_robots.py` 107 s (36), `test_cartoon_wind.py` 105 s (9), `test_comparison_table.py` 104 s (24), `test_overlays.py` 100 s (13), `test_cross.py` 96 s (4), `test_chromosomes.py` 91 s (3), `test_transport.py` 89 s (6), `test_studio_ui.py` 86 s (18), `test_phase_i_review.py` 86 s (15), `test_cell_world.py` 86 s (29), `test_phase_t_review.py` 85 s (14), `test_orbit.py` 83 s (9), `test_render.py` 81 s (10), `test_push_wipe_carry.py` 74 s (17), `test_charts.py` 71 s (25), `test_storyboard.py` 69 s (5), `test_orbit_many.py` 67 s (6), `test_custom_scene_example.py` 67 s (3), `test_phase_h_review.py` 66 s (3), `test_spectrum.py` 65 s (10), `test_cartoon_directing.py` 60 s (5), `test_callout_action.py` 59 s (9), `test_tts_kokoro.py` 53 s (4), `test_studio.py` 50 s (12), `test_cartoon_moving.py` 50 s (3), `test_json_output.py` 49 s (4), `test_sfx.py` 48 s (11), `test_stat_chapter.py` 46 s (36), `test_review4.py` 45 s (3), `test_music_pieces.py` 45 s (5), `test_cuts_shorts.py` 45 s (5), `test_cartoon_more_animals.py` 45 s (13), `test_molecules.py` 44 s (17), `test_cartoon_snail.py` 44 s (10), `test_arms_front.py` 41 s (19), `test_emotions.py` 40 s (3), `test_standard_model.py` 39 s (3), `test_plot_live.py` 39 s (3), `test_timeline.py` 38 s (16), `test_thumbnail_export.py` 38 s (7), `test_process_network.py` 38 s (23), `test_phase_f_review.py` 38 s (4), `test_world_map.py` 35 s (7), `test_staging.py` 35 s (8), `test_kphi3_example.py` 33 s (3), `test_draft.py` 33 s (4), `test_cartoon_lighting.py` 33 s (2), `test_scales.py` 32 s (2), `test_phase_s_review.py` 32 s (9), `test_orbit_sky.py` 32 s (4), `test_cartoon_animals.py` 32 s (20), `test_regions.py` 31 s (19), `test_pie_heatmap.py` 30 s (16), `test_cartoon_holding.py` 30 s (6), `test_calculation.py` 30 s (3), `test_transitions.py` 29 s (5), `test_host.py` 29 s (5), `test_studio_check.py` 28 s (9), `test_phase_k_review.py` 28 s (2), `test_introspect.py` 28 s (4), `test_host_acting.py` 27 s (2), `test_chapters_progress.py` 27 s (6), `test_equation_derivation.py` 26 s (11), `test_cartoon_shots.py` 26 s (3), `test_sound_design.py` 25 s (7), `test_cartoon_lint.py` 25 s (3), `test_cartoon_foley.py` 25 s (2), `test_cartoon_acting.py` 25 s (4), `test_slides.py` 24 s (2), `test_scene_3d.py` 24 s (4), `test_gallery.py` 24 s (11), `test_delivery.py` 24 s (3), `test_videogen_input_freshness.py` 23 s (12), `test_scene_3d_passes.py` 23 s (3), `test_cartoon_sounds.py` 23 s (10), `test_cartoon_expressions.py` 23 s (8), `test_join_batches.py` 22 s (2), `test_detector.py` 22 s (6), `test_cartoon_cards.py` 22 s (3), `test_videogen_first_frame_in.py` 21 s (13), `test_video_clip.py` 21 s (12), `test_scene_3d_actions.py` 21 s (9), `test_plot.py` 21 s (5), `test_overlap.py` 21 s (3), `test_composer.py` 21 s (3), `test_icons.py` 20 s (9); and 174 more files under 20 s each (1501 s, 597 tests). Seen while timing (not profiled): most `test_schema.py` tests run `vidgen schema` and validate against the result, 15–25 s each; `test_music.py` timed out at 900 s as one file (timed in four parts).
- [ ] Platform levels that the camera rises over render at about 2.4x real time at 854x480 (sky of the platform example: 47.9 s in 113 s): most of it is Manim's PIL transform of each tile chunk in view on every frame; draw the chunks in view into one picture per frame, or cut chunks by rows (Step 155)
- [ ] Drafts: beat starts are rounded to whole frames per beat (a draft drifts up to ~0.2 s from the final over a scene); a light change still redraws the whole draft frame; animatics have no crossfade and no `--final` (Steps 137, 138)
- [ ] `--jobs auto`: a cgroup CPU quota (`cpu.max`) is not read; one per-job figure (1.5 GB) whatever the format (a 4K render needs about 2.5 GB); the Windows and macOS memory readings are tested with mocks only (Step 117)
- [ ] Stage: `follow` tracks x only, no vertical pan, layers are not action targets, a near image layer zoomed at the bottom can show a sliver; no `on: <prop>` (a prop's `lift` worked out by hand); particles have no `place: behind`, wind or ground stop; no per-scene opt-out of `cartoon_style` (Steps 74–77)
- [ ] No YAML for springs (no tail or antenna part; generated hair and ears are drawn in the head) (Step 82)
- [ ] Cartoon render speed: cache each part's subpath split (~1.1 s of `yard` on Manim 0.21); narrow the fingerprint so editing `characters:` / `cartoon_style` re-renders only scenes that use them (Steps 67, 77, 87)
- [ ] `vidgen character` does not print `idle` / `cartoon_motion`; `vidgen schema` has no enum of character names; `vidgen gallery` does not add a project's own `characters:` to its work project (Steps 67, 72, 73, 80)
- [ ] Lip sync: the misaki and espeak-ng G2P paths were only run with mocks (Kokoro's own phonemes ran for real in Step 88); one espeak-ng process per word (Step 71)
- [ ] `vidgen clean` (or a size report): `build/` and its `_bare` caches only grow (Steps 7, 50)
- [ ] Joins with a crossfade / push / wipe re-encode the whole video (Step 48); `image` Ken Burns ~1.6x real time in preview, `code_walkthrough` ~0.1 s per line (Step 37)
- [ ] MP4 cover art from the thumbnail (Steps 49–50); `generate:` for `screenshot` and behind a designed thumbnail (Step 55)
- [ ] `vidgen gallery`: mid-beat stills, a project-type render test (Step 57)
- [ ] Step 479 follow-up — render the `terminal_compare` entry for `docs/gallery` and remove it from `GALLERY_PENDING` in `tests/test_gallery.py`.
- [ ] A real image-generation (OpenAI) and speech-to-text (faster-whisper) run (Steps 54–55: no network for them here)
- [ ] OpenRouter TTS cost: confirm live that `GET /generation` reports `total_cost` for `/audio/speech` requests and how late (`tools/live_check_openrouter.py --tts --zdr --yes`, or `--generation ID`); if it never does, read the cost another way (e.g. the key's usage before / after) (Step 63)
- [ ] OpenRouter SVG generation never run live (no SVG model has a ZDR endpoint; the owner's account requires ZDR): `--svg --yes` with an account allowing non-ZDR providers (Step 61b / 63)
- [ ] OpenRouter estimates use the highest provider's price (Kokoro live: ~6x the charge); optional `provider: {sort: price}` routing or a "from $X to $Y" range (Step 63)
- [ ] Refresh `src/vidgen/data/openrouter/tts_models.json` (dated 2026-10-08) from the public lists when validate warns wrongly; a small `tools/` script could do it (Step 62)
- [ ] Kokoro: refresh `src/vidgen/data/kokoro/voices.json` (dated 2026-10-09) when the model repo adds voices; drop the Python < 3.13 marker of the `kokoro` extra once kokoro / misaki declare 3.13; Kokoro v1.1-zh not supported; a custom `.pt` voice file is hashed by path, not content (Step 65)
- [ ] `vidgen plan` could write an `output:` name from the title (a draft from `outline.md` renders `outline.mp4`); `storyboard --json` lists every still twice (video and scene sheets) — verbose for agents
- [ ] An ordinary sentence in `text:` that YAML reads as syntax stops with the parser's own words (`text: The answer: use less water.` → `mapping values are not allowed here`; also a leading `*word*`, `[gasp]`, `@`, or a half-quoted text), and `in "<unicode string>"` instead of the file name: `read_config_file` (`project.py`) could print the line correctly quoted. `beats: ["One line."]` could mean `{text: ...}`
- [ ] `comparison` columns given `items:` get `did you mean 'title'?` although `title` is set (the key is `points`): `unknown_key_message` (`describe.py`) should skip keys already given
- [ ] `vidgen plan` shortens the label "**Just right**: ..." to `Right`, and "Water pulls flavour out of ground coffee" to "Water pulls flavour out of ground"
- [ ] "Visit example.com/coffee" in narration gets no "voice may read literally" warning: `_FRAGMENT` (`narration_text.py`) knows only `http(s)://` and `www.`
- [ ] Before there is audio, lint can report vidgen's own time estimate as too fast ("4.12 words/s") when a text has a number: the estimate counts "2020" as one word, lint as spoken words
- [ ] Feature: `highlight` (also `timeline.now`, `icon_grid.groups`, `bar_chart.difference`) accepts the scene's target names (`item2`, `bar:Italy`), as actions do. A bare number counts from 0 there and from 1 in actions, so `highlight: 2` lights the third item: `vidgen validate` should name the item it means
- [ ] Feature: `end_card` with `qr: "https://..."`: a QR code drawn dark on light in every theme (`segno`), with checks of its size on screen and of the time it can be scanned
- [ ] Feature: `countdown` overlay (thinking time during a beat's `pause:` on any scene; `Quiz._countdown` has the drawing)
- [ ] `image` `labels:` in 1:1: a column at each side leaves a 3:2 picture about 30% of the width; use rows above and below, as in 9:16 (`image_labels.py`). In 9:16 the lines of about ten labels often still cross (the render warns)
- [ ] A fully translated video still shows English texts the author never wrote, and `validate` counts all as translated: `now_label` (`timeline`), `mean_label` / `median_label` (`histogram`), the four `explain` labels (`box_plot`), `other_label` (`pie`), `count_format` (`icon_array`), country names (`map`). `_walk_model` (`translation.py`) visits written keys only; list the default texts a scene draws in the template
- [ ] `map` arc labels cover a country's label or float far from their arc, and the author cannot move them: `_build_items` (`scenes/world_map.py`) tries only the arc's middle with two gaps. Try more points along the arc and both sides; optional `label_at: 0.3`
- [ ] `quiz` in 9:16 and 1:1 with captions and four options: the option text is about half the size it could be, and `vidgen lint` says nothing. `Quiz._plan` shrinks the fonts but keeps `pad`, `card_gap` and `gap` fixed, so the empty space in the cards takes the height: step the spacing down before the font
- [ ] A fraction alone in a text (a `quiz` option, a `table` cell) has digits about half as tall as the letters beside it, small in 1:1: `Formula.scale_in` (`inline_text.py`) keeps every formula within the line pitch; let a text that is only one formula be taller
- [ ] A zero-byte narration MP3 with a valid hash is "ok" in `validate` and "up to date" in `tts`; only `render` fails
- [ ] Uncaught exceptions in validation on odd input: a non-string action target or `sfx` (`ActionConfig.resolved`), an empty `signal:` in `pathway`, an empty `variant` in `mutation`
- [ ] `pie` shows all slices at once although the guide says item i comes at beat i; lint then reports `dead_air`
- [ ] Feature: `end_card` with `end_screen: {videos: 2, subscribe: true, side: right}`: room for YouTube's clickable end-screen elements, no fade-out under them, and `vidgen publish` prints when they start (last scene, 5–20 s, not in 9:16). Lint's `dead_air` must accept the final hold such a scene needs: it flags an `end_card` with `pause: 8` today
- [ ] Two configs in one folder: a backup copy (`video_old.yaml`) counts as another film, so editing a line moves `video.yaml` to its own audio folder; `tts --force` on a line both configs share in `audio/` replaces it for both; the author's own recording of a beat id serves both configs, and importing one for a config replaces the other's (a copy stays in `audio/.replaced/`) (`audio_owner`, `tts/cache.py`)
- [ ] A heading in 9:16 can leave its last word alone ("Where buyers drop / out"): when the drawn line is wider than estimated, `fit_text` (`layout.py`) wraps again without `balance`
- [ ] `carry: ["item:Two"]` by a label fails validation in a variant that translates the label ("unknown target"), in every scene type with label targets; actions map such names, `carry` does not (`translation.py`)
- [ ] `carry` into a `timeline` event (`"event2 -> event1"`) leaves the carried copy standing beside the new event: `_reveal` ignores carried targets
- [ ] `timeline` in 1:1: when about six dated events do not fit, single texts shrink until unreadable while others stay large (the render warns); shrink them together or put the axis upright. With alternating sides, a stem can cross another event's `until` bar
- [ ] Icon search: some Lucide tags mislead (`wool`, `yarn`, `thread` find volleyball, `lead` finds guitar, `mouse` finds hand): a `drop_tags` option in `tools/icon_set.json`; and `strategy`, `family`, `window`, `airport`, `change`, `system`, `analysis`, `tax`, `population` find nothing
- [ ] `vidgen animatic` stops with FFmpeg's "No such file" when the project path contains `%d`: the concat list lets FFmpeg read the PNG path as a number pattern
- [ ] `output: ".."` passes `vidgen validate` (the file would be `...mp4`), and so does `overlap: .inf` on a beat, although `pause: .inf` is refused
- [ ] `vidgen validate` does not warn when the voice's provider needs an API key that is not set (`tts_warnings`)
- [ ] `vidgen guide workflow`: its list of MCP tools leaves out `motion_check`, `music_plan`, `parts`, `space_page`, `story_draft` and `shorts_suggest`
- [ ] Feature: `vidgen publish --all-languages`: one upload pack for one film in several languages (title, description, SRT, audio track per variant). Today `publish` does not mention the `<film>.<lang>.srt` files beside the film, and `publish --variant pt` calls a variant that has only translated subtitles unrendered (`publish.py`, `translated_video` in `translated_subtitles.py`)
- [ ] Feature: `vidgen doctor [PROJECT] [--json]`: one list of what this machine has and lacks (FFmpeg, LaTeX, Chromium, the voice's key or model), with the install hint, and what the project needs of it. Reuse the hints `validate` has
- [ ] Feature: scene type `size_compare`: things side by side at true scale (`size: "30 m"` with an icon or a picture), the view widening for each new item
- [ ] `vidgen remote --exclude DIR NAME ...`: a file the run makes or changes in `DIR` without naming it in its JSON document is not brought back, and the next command without that `--exclude` deletes it on the VM (rsync `--delete`). Let `colab_vm.results` cover the user's own excluded folders, or keep them excluded until fetched
- [ ] `vidgen remote NAME imagegen`: a kept picture reply (`.received/`) that was brought back stays on this computer after the VM stored its picture, so each later remote `--force` stores the same picture again instead of asking for a new one. Skip `.received` in the upload once its picture is here, or delete it when the picture comes back
- [ ] An MP3 of the author's put beside a valid `.hash` is not marked as the author's: after an edit of that beat's text, a plain `vidgen tts` voices the line (a copy stays in `audio/.replaced/`)
- [ ] `line_chart`: a series dimmed before a `reveal: forecast` action gets its dashed part undimmed
- [ ] `line_chart` in 9:16: the most marks allowed (four events, three periods, a forecast) with long labels take about 11 s to lay out (`scenes/chart_marks.py`)
- [ ] `line_chart` at 5 fps with four steps in a beat under 1 s: the axes stay invisible (at 30 fps they show)
- [ ] `vidgen narration import reading.m4a` finds no beat in Thai, Lao, Khmer or Burmese: the text without spaces is one word and never equals the shorter words speech to text gives (`closest_windows`, `narration_cut.py`); compare letters there
- [ ] `vidgen narration import`: a click in a pause that speech to text does not hear can end up at the start of the next beat, which is still `ok` (`narration_cut.py`)
- [ ] `vidgen narration import`: a beat of only symbols (`...`) is always `not found`, so the exit code is 1
- [ ] `vidgen tts` in a project without `audio/.written.json`: an MP3 that lost its `.hash` counts as the author's own, so an old synthetic line stays after a text edit without a changed-text warning
- [ ] `tests/test_guide.py::test_scene_chooser_names_every_type_and_real_params` (slow) fails: the `screenshot` row of the guide's chooser lists `click`, `type` and `at` as params of the scene; they are keys of a step
- [ ] `vidgen lint` prints one `min_font` warning per cell of a dense `table` (77 for 14 x 6) and per node of a `diagram`, which floods an agent's context: `_group` (`lint/run.py`) merges only objects with a parent in their path. Merge single objects of one scene, beat, rule and severity too, led by the worst one
- [ ] `vidgen tts --dry-run` counts the placeholder beats of a `vidgen plan` draft without naming its open `# TODO`s, and `vidgen validate` says `ok`
- [ ] A `lower_third` whose `at` is after its scene's end is left out without a warning (`side_notes` logs one)
- [ ] `paid_run_lock` works on one machine: a paid `vidgen remote` run and a local one can request the same picture under one job id, which counts once after `remote.py` merges the ledgers
- [ ] `callout` on a `line_chart` covers the curves although free space exists, and lint is silent: `label_avoid` (`scenes/callout_action.py`) does not know the curves. Let a scene offer thin obstacles, and prefer a place that crosses none
- [ ] `translate-template` leaves out `terms:`, so a translated variant loses its concept colours without a warning
- [ ] `vidgen validate --variant pt` answers only "unrecognized arguments" (`lint`, `storyboard` and `tts` take it): say that `validate` checks every variant
- [ ] Karaoke captions with the theme `warm_editorial` print "highlight highlight is hard to read on the plate surface; using accent" for every scene, although the author set neither
- [ ] `ranges`: a date axis ends at a tick, so in 9:16 a 13-month plan can span 2026 to 2028 and use about half the width
- [ ] A `line_chart` with captions, an event, a period, an x label and a caption keeps about a fifth of the frame's height for the plot, and lint says nothing
- [ ] `diagram` in 9:16: a long node name shrinks inside a mostly empty node instead of wrapping
- [ ] A reference line's label wraps between a number and its unit ("Best to drink 58 / °C")
- [ ] Feature: `vidgen export clip --max-mb N`: an MP4 that fits an upload limit (two-pass encoding, a smaller width when the bitrate gets too low), as `export gif` has; round an odd `--width` to even there
- [ ] With a crossfade, an edit to a picture outside `assets/` that the next scene's own `watermark` names does not make the scene before stale, although that scene's end shows it: `_clip_inputs` (`fingerprint.py`) records such files only with `picture_in_picture` and `side_picture`
- [ ] Without overlays, an extension scene type that shows other scenes (such as `video_chapters`) is not drawn again after an edit to them: `_scene_overlay_inputs` (`fingerprint.py`) covers it only in videos with overlays. In such videos a long crossfade chain can also show the next scene's citation card (`citations: {show: card}`) at an old time
- [ ] Two 2 s crossfades around a short scene: the join shortens the second and warns that the scene "ends with only that much silence", also right after `--force` (160x90 at 5 fps, no audio)
- [ ] MCP `storyboard` with `changes: true` can still answer with a `next_offset`, which the tool then refuses: leave it out and name the sheets' paths
- [ ] Lint `dead_air` finds nothing in a video with captions: `OverlayLayer.attach` (`overlay_layer.py`) draws the captions into the frame before `MotionTrack.observe` (`activity.py`) compares frames, so each caption word counts as movement. Leave the caption boxes out of the comparison (not `lyrics`), then lint the bundled examples
- [ ] `line_chart`: a colour `highlight` on a chart point changes only a tiny dot: add a larger one
- [ ] `vidgen plan` shortens the step "Fold it four times" to "Fold it four", and turns a table `Hours | Height (cm)` into a `bar_chart` without either column heading
- [ ] A WAV or M4A in `audio/` does not follow when `vidgen tts` renames the MP3 made from it: once file times are lost (git clone), `vidgen validate` keeps asking to import `talk_b2.wav`, an import only skips it, and `--beat talk_b2` puts the old line there. Rename the file with its MP3
- [ ] `highlight` on a live series (`plot`, `mass_spectrum` `series1`) paints the readout's box and its text one colour: `plot_draw.morph_into` flattens them to plain shapes, so `_plates` (`scenes/actions.py`) finds no text in the box
- [ ] `highlight` with a low-contrast custom colour (`highlight: comparison`, `color: "#101820"` on a `stat`) paints the change chip and its triangle one colour, so the triangle cannot be seen: marks that are not text or icons get no colour that reads on a painted plate (`Highlight._split_plates`, `scenes/actions.py`)
- [ ] `docs/gallery` has about 0.12 MB of its `BUDGET` (`tests/test_gallery.py`) left: the next entry needs smaller GIFs, or the owner raises the limit; the `levels`, `ranges`, `waterfall`, `box_plot` and `image_compare` entries wait for that (`GALLERY_PENDING`); `image_compare` also needs a second sample picture (`gallery.sample_asset` gives both sides `picture.png`)
- [ ] A highlight `box`, `underline` or `fill` held on a target that grows (a `line_chart` series with `stops`) moves with its centre but keeps its old size, and a `callout` box stays put: `_follow` should also follow the size
- [ ] `line_chart` in 9:16: two end labels can overlap when their lines end at different x with nearly equal values (`_place_notes`)
- [ ] `vidgen generate sheets --pay` and `frames --pay` do not check for takes that wait for `move-takes`, as `run --pay` does; one unreadable take record in a shot's folder makes `run --pay` refuse every shot, not only that one
- [ ] With `sections:` and a variant whose `cut:` reorders scenes, a config problem's `location` names the wrong section (its line is right). A value inside a `cut:` entry gets the scene's line instead of the cut's, and a variant's problem gets no line when an included file is JSON (`config_lines.py`)
- [ ] `vidgen validat` lists all commands without "did you mean validate?"
- [ ] `map`: pins and arc ends outside a named or boxed `view` are drawn over the panel's edge or out of the frame, and `values` of countries outside it stretch the legend: `vidgen validate` should name them and suggest `view: auto`; cut an arc at the panel's edge
- [ ] `map` with `view: world`: an arc whose short way crosses the date line (`Japan -> USA`) flies over Europe: draw it in two pieces, or add a Pacific view
- [ ] `map`: a step with `focus: true` can leave a slice of the title at the frame's top (`_arrive`, `world_map.py`): fade out what the focused view would cut
- [ ] `map`: a `focus` step fades the labels made for another view and keeps the pins' size, so a focused `route` leg starts at a large pin without its name: rebuild the visible pins and labels for the new view (`_arrive`, `world_map.py`)
- [ ] `cold_open: [a2]` on a beat with `interrupt: true` or `overlap:` fails, because the copy has no beat before it: `_cold_open` (`delivery.py`) should drop both keys from the copy
- [ ] `credits: {speak: true}` in a film that is not in English sends English words ("Starring", "Narrated by") to the paid voice (`credit_lines`, `delivery.py`)
- [ ] `timeline` with `spacing: proportional` asks for `at:` on `753 BC` and `AD 476`: read BC, BCE, AD and CE
- [ ] MCP: no tool for `vidgen narration import`, which `validate` and `tts` can ask for, nor for `article` and `player`
- [ ] Feature: `vidgen narration record`: a local page that shows one beat at a time, records it from the microphone, plays it back and keeps it as the author's own recording; only the beats without an up-to-date recording come up
- [ ] Feature: lint rule `reading_time`: warn when the words that appear together leave before they can be read (a long `quote` in a short scene passes lint); leave out words the beat speaks
- [ ] Feature: `map` with the author's own regions from a GeoJSON file (`regions: {file, name}`, `region_values`): states, provinces, districts
- [ ] An audio-only render (`vidgen render --audio-only`) records no `join_inputs`: `vidgen audio check` says nothing when the music, the loudness or a sound file changed since (`render/join_inputs.py`)
- [ ] `vidgen render` joins and mixes the video again when no scene, no file and no part of `join_inputs` changed: skip the join then
- [ ] `vars:`: spoken `credits` lines, `cut.hook` and `cut.end_card` lose their `${name}` before translation, so a new value makes their translations stale (`variables.py`, `cuts.py`, `delivery.py`)
- [ ] `vars:`: the JSON Schema of `vidgen schema` flags `"${price}"` in a number field in editors
- [ ] Feature: `vars:` with expressions, or a variable that uses another; `vidgen validate` lists the variables and their values
- [ ] `vars:`, small gaps: a picture's file name written in full inside `vars:` counts as used by every scene (`render/asset_use.py`), so editing that picture draws all scenes again; `vidgen shorts suggest` writes the hook with the value filled in; the check for two configs with the same `output:` does not read `vars` from the other config's `include:` files
- [ ] `process` with `layout: circle`: no `token_label`; `auto` never picks a circle for `loop: true`; `vidgen plan` never proposes one; no gallery sample (the gallery's size budget is nearly spent)
- [ ] `process` cards: the detail line sits very close under the label ("Plan" / "choose one"), in every layout
- [ ] `line_chart` with `stops` and `events` or `periods`: each mark adds its own step after the curve, so the steps outnumber the beats and beat 1 draws two stops, ahead of the voice. Let a mark appear in the step whose stop reaches it (`reveal_steps` in the same way), and let `vidgen validate` warn when a chart with `stops` still has more steps than beats
- [ ] `vars:` in a variant with a decimal comma: `${growth}` inside a sentence stays "12.5" in the narration, captions and SRT while the chart beside it shows "12,5" (`variables.py`; `${growth:g}` is right)
- [ ] `vars: {on: true}` fails with "vars.True: ... put it in quotes": say that YAML reads `on`, `off`, `yes` and `no` as true and false
- [ ] `vidgen script --apply FILE --beat ID` fails with an `IndexError` when the page has no text for that beat and the project's text has a no-break space (`_with_special_spaces`, `narration_apply.py`)
- [ ] Feature: `vidgen audition --voice A --voice B`: one or two lines of the project in several voices on one page, stored as takes, so `vidgen tts` reuses the chosen voice's lines without paying again
- [ ] Feature: lint rule `read_aloud`: a beat that says its on-screen text word for word (the guide advises against it, lint finds nothing); leave out captions, `lyrics`, `quiz` and `code`, and compare numbers too
- [ ] Sentence ends of `build: sentences` (`LanguageRules.sentence_places`): Portuguese "art. 5" splits, and German "Es kostet 3. Danach ..." stays one sentence
- [ ] `vidgen script --apply` with a translation file that two variants share: the "out of date" line prints once per variant, and writing the translation does not say that the other variant changes too
- [ ] `vidgen tts --force` that copies two takes of a beat to `audio/.rejected/` prints both, but the JSON `keeps` names only the replaced one
- [ ] `examples/gps-time-of-flight/README.md` renders its music to an `.mp3`, so repeating the command needs `--force`: use a `.wav`, or name `--force`
- [ ] In a video without `characters:`, the mouth an extension draws with `beat_visemes` does not follow an edit to `<beat>.visemes.json` alone (`fingerprint_inputs`)
- [ ] Translations: a beat or list item that moved and was reworded before `vidgen translate-template` ran again loses its translation (`_entry_places` in `translation.py`, and `merge_template`, which must file it the same way)
- [ ] Feature: `vidgen readback --store-times`: word times for voices and recordings that have none (OpenRouter, an import by beat id, an edited MP3): write `<beat>.align.json` from the transcript `readback` already makes (`narration_cut.character_times`), never over a provider's times, not for a beat heard with too many other words
- [ ] Feature: `vidgen review --since notes.json`: the page of a second round marks the beats and scenes that changed since the notes, and lists the earlier notes as solved or still open
- [ ] The narration and a clip's own sound are summed at 16 bits in the scene's WAV: loud ones clip before the limiter, and `render` still reports a safe true peak. Overlapping voices in an audio-only film and in transitions clip the same way (both `write_voice_track`)
- [ ] The default test run (`python -m pytest -q`) passed its limit of 5 minutes on a 4-core cloud machine: find the slowest test files and make them cheaper or mark them `slow`
- [ ] Feature: scene type `sankey`: where an amount goes, split and split again (`flows: ["Salary -> Tax: 900"]`)
- [ ] Shipyard replay export drops frames on slow WebGL renderers (6 frames in 2.17 seconds in Chromium with software rendering). Encode frames at fixed intervals in replay time to keep clips smooth.
- [ ] Replacing a picture that only one scene's `overlays:` shows (a `cutaways` item under `assets/`) draws every scene again: `unused_assets` (`render/asset_use.py`) counts the overlays of all scenes for each scene
- [ ] A folder at a video's output path ends the join in an `IsADirectoryError` traceback and leaves a `.partial.mp4` (`fileio.replace_file`)
- [ ] `cutaway_hides` finds nothing in `web` and `3d` scenes: they log no steps
- [ ] Three slow tests fail: `test_cartoon_acting.py::test_say_starts_and_stops_lip_sync` run alone (the built-in scene types are not loaded), `test_draft.py::test_a_draft_never_reuses_a_preview_render_nor_a_preview_a_draft` (compares a `PreviewConfig` with a `FormatConfig`), `test_mcp.py::test_server_parts_lists_and_returns_the_sheet`
- [ ] `mark_as` ignores parts of the scene not shown yet: in a `flowchart`, the mark and stamp of node 1 end up on the arrow to node 2 (`connect` keeps clear of them: `coming_boxes`)
- [ ] In a full `code_walkthrough` window, a `mark_as` stamp can cover the scrollbar
- [ ] A `highlight` box or a `mark_as` mark on a `bar_chart` bar does not fade when the bar is dimmed: `_follow`'s `_alpha` counts the bar's empty wrapper group as opaque
- [ ] Repeated recorded lines (the same text at two beats): `vidgen tts --dry-run` can bill a line that the real run copies free, and a second `tts` can bill a reworded line that the first run left alone (`own_moves`, `tts/cache.py`)
- [ ] A WAV for a new line, saved in a shared `audio/` folder, stays there after the import into the config's own folder: `vidgen validate video_old.yaml` then suggests importing it over that config's line
- [ ] `vidgen publish` says `ok` for a thumbnail made with an older title: `make_thumbnail` should record the title, theme and background it used, and `publish` and `render` warn when they changed (not for a picture the author drew or edited)
- [ ] `timeline` with even spacing accepts dates out of order, and `now:` then draws a past event as planned: `vidgen validate` should warn when known dates decrease
- [ ] Feature: lint rule `chart_numbers`: the voice says another number than the chart, `stat` or table beside it (`calc_numbers` does this for `calculation` only)
- [ ] MCP `thumbnail` with more than 8 pictures names a `next_offset`, but the tool has no `image_offset` parameter (all paths are in the document)
- [ ] `vidgen plan` with a table over 8 columns or 30 rows writes a draft that `vidgen validate` refuses: split the table or shorten it with a TODO
- [ ] `vidgen plan deck.pptx`: speaker notes go to a slide's first block only, so a picture before the list takes them all; on a first slide that also has a list they become separate scenes
- [ ] A YAML alias inside itself (e.g. in `sets:`) ends in a `RecursionError` when the project is confined to its folder (`confinement_problems`)
- [ ] The MCP server's own provider checks load the project without the folder limit (no file content is returned)
- [ ] A `callout` with a `name` and an action on that name due at the same moment pass `vidgen validate`, then the render stops with an unknown target: `_phases` (`actions.py`) resolves every target before it applies the callout
- [ ] A `stat` percent change too large for a float (1e308 against 1e-308) shows `inf%`
- [ ] Feature: `data:` (a CSV file) for `scatter`, `histogram` and `heatmap`, as `bar_chart`, `pie`, `line_chart` and `table` have (`DATA_FILE_KEYS`, `data_files.py`)
- [ ] Feature: `stat` with `changes:`: one big number that counts on to a new value and label at each beat
- [ ] Feature: `vidgen slides --format pptx`: one picture per slide with its alt text, the narration as speaker notes, chapters as sections
- [ ] `callout` and `zoom` with an `area` on a `video_clip` that `fit: cover` crops measure the part shown; the scene's own `steps` measure the whole clip
- [ ] A `zoom` made during a `shot`, with an `until` beyond the shot's end, returns the camera to the ended shot's view
- [ ] The action shorthand `{x: [1, 2], zoom: axes}` fails validation when its keys are sorted: `x` is read as the action
- [ ] Translation check of `vidgen validate`: numbers up to 20 are not compared when neither language is English or Portuguese; a text with "25 thousand", "4K" or a number above twenty in words is not checked for numbers (`translation_check.py`)
- [ ] Feature: `vidgen plan talk.m4a`: a draft from a spoken recording: transcribed on this computer, planned as prose, and the recording cut into the beats' narration (`import_narration`)
- [ ] Feature: `chapter` with `agenda: true`: the list of all chapters, finished ones ticked and the current one lit, from `chapter_marks` (`chapters.py`)
- [ ] Feature: `change_labels:` for `bar_chart` and `line_chart` with `changes:`: a large label (a year, "Before") that says which state is on screen (`chart_changes.py`)
- [ ] Feature: `vidgen watch`: a local page with every beat's still, words and lint findings, drawn again when the YAML is saved
- [ ] YAML that does not load says how to repair it, with file and line (also in `--json`): a colon or quotes inside an unquoted or quoted text, a tab, a text that starts with `@` or a backtick; `{text: Hello, my friend.}` and a top-level `description:` or `tags:` (they belong under `publish:`) get a hint too (`read_config_file`, `config._config_problems`)
- [ ] Feature: `line_chart` series with `range: {low: [...], high: [...]}`: a shaded band around the line for forecasts and uncertainty, with the target `range:<name>`
- [ ] Feature: `photos` items with `scene: <id>` and an optional `beat:`: small pictures of the video's own earlier scenes for a recap. Overlays are drawn into the scene clips, so decide first how to keep captions out of these pictures
- [ ] Feature: `thumbnail.alternatives` and `publish.alternative_titles` for YouTube's "Test & compare": up to three thumbnails, and one sheet that shows them side by side at the small size
- [ ] Number params of type `UnchangedFloat` (`scenes/chart_numbers.py`) accept `true` as 1 (`{label: Tax, change: true}` in a `waterfall`): refuse it
- [ ] `transform` with `into: "node:Cache"` breaks in a translated variant: `extract_texts` (`translation.py`) maps labels only in an action's main target, not in its `target_options`
- [ ] In a translated variant, the source line that a word anchor is timed on is estimated with the variant's language, so the action's moment shifts by about 0.1 s
- [ ] CONFIG.md says of the `vidgen review` page to move page and video together, but the page links to `../output/`: say to keep the two folders, as the `vidgen player` section does
- [ ] `vidgen player`: the transcript search finds the "No narration" row of a silent scene
- [ ] A diverging colour scale (`map`, `heatmap`) whose values all lie beyond one fixed end is lopsided (30 and 40 with `scale_max: 20` give -30 to 20; `color_scale`, `charts.py`)
- [ ] `waterfall` in 9:16: a zero line that crosses numbers shows its gaps before those numbers appear
- [ ] `ranges`: the `highlight` action (`style: color`) paints the unseen edge of a row's label and values too, so the texts look smeared; give the row target a `recolor` as `box_plot` does
- [ ] In a video, `at: 0.5` of a beat's `ambience` on a line the next beat overlaps or interrupts counts over the whole line, in an audio-only render until the next beat starts (`_add_designed_ambience` in `render/pipeline.py`)
- [ ] A short line laid over a long one (`overlap: 3` with one second of speech, then a plain beat): the plain beat starts while the long line still speaks, because `beat_windows` (`overlap.py`) looks only at the beat before
