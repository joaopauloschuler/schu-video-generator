# Cookbook: films with LTX-2.3 on Colab

Make real-looking clips with the open video model **LTX-2.3** (`ltx-2.3-union-control`) in
**ComfyUI on a Google Colab GPU**, driven from your machine with `vidgen remote`. vidgen keeps the
shots, the stylesheet, the takes and the final cut; LTX paints the footage. Everything downloaded is
ungated on Hugging Face: no login, no token. The paid route through OpenRouter (Seedance and others)
is [COOKBOOK-3D-SCENE-TO-SEEDANCE.md](COOKBOOK-3D-SCENE-TO-SEEDANCE.md). Settings:
[CONFIG.md, Generated video](CONFIG.md#generated-video-videogen-vidgen-generate) and
`vidgen guide outputs` ("First frame + sheet, no guide", "Stylesheets", "Use a Colab session").
Session scripts: [tools/colab/README.md](../tools/colab/README.md). **local** = your machine,
**VM** = the Colab machine.

**How much is known.** Every result here comes from 768x448 clips of 4 s at 24 fps on an L4, with
the subject "a woman walking in a futuristic city" (the owner's `video-projects/city-walk/`,
`dusk-walk/` and `starfall/`). The measurements come from stills and numbers (contact sheets, crops,
frame differences). The owner watched the finished 58 s film and judged it usable but not perfect:
"From clip to clip, what changes the most: the walking speed and the speed of the camera." Check
those two first with any new model. The owner also watched the joins of section 5.1.

## 1. The rule: starting picture + stylesheet, no guide

**Give each LTX shot a starting picture and a stylesheet, and no guide video.** The picture sets the
place and the look, and LTX holds it; the sheet keeps the person the same; the prompt carries the
camera and the motion, because nothing else does. With a depth guide **the place comes from the
guide**: it overrides the starting picture (LTX drops it after frame 0) and the sheet's place panel.

Measured, the first 4 s of the walk (one take each, seed 42, the same sheet and prompt):

| variant | inputs | the place | opening | camera |
|---|---|---|---|---|
| **A** | starting picture + sheet, **no guide** | the picture's glass-tower boulevard | **holds**: frame 0 = the picture (difference 4.0 of 255), no cut, no morph | tracks back at her pace, small sway; nothing of the blockout's orbit |
| **B** | sheet + depth guide, `first_frame: none` | the guide's walls: a concrete plaza with a footbridge | clean | follows the guide |
| C | starting picture + sheet + depth guide | the plaza, after frame 0 | **fails**: the picture for 1 frame, then a cut (QA: abrupt change at 0.04 s) | follows the guide |
| D | picture blended into the guide (`first_frame_in: guide`) + sheet + depth guide | the plaza, after 0.4 s | **fails**: a version of the picture (difference 34.3) morphing into the plaza over 0.4 s; yellow lines on the paving | follows the guide |

In all four she kept the sheet's face, clothes and bag. With a guide her hair drifted (longer, wavy,
wind-blown); with no guide it stayed as in the sheet for 12 s, close-ups included. The rule then
held over a 12 s chain of three no-guide clips and a 58 s film of 9 scenes (section 4).

This differs from the Seedance cookbook (a guide for every shot): Seedance decides how much to
follow a guide; LTX follows a depth guide frame by frame, so the guide wins against the picture.
Use a guide only when the layout or the camera path must be exact (section 8).

| | no guide (sections 2-6) | blockout + depth guide (section 8) | restyle a render: canny or final guide (section 8) |
|---|---|---|---|
| the place | the starting picture's | the blockout's boxes, painted | the render's |
| the person | the sheet | the sheet | the sheet or the first frame |
| camera and motion | the prompt only | the guide, frame by frame | the guide |
| cost, 4 s clip, L4 | 0.15-0.26 units | about 0.30 | about 0.30 |

## 2. The recipe: from an empty project to a film

The worked case is [examples/ltx-on-colab-blue-hour](../examples/ltx-on-colab-blue-hour/README.md)
(58 s, 9 scenes, 15 shots): copy its shape instead of starting from nothing. Its README gives the
commands in order and the seeds the measured run picked.

1. **Ask the owner** before creating a GPU session (it spends compute units). Then, from vidgen's
   source folder: `python tools/colab/setup_session.py ltx --gpu L4 --no-comfy-compiler --reserve-vram 10`
   and the keepalive (section 6).
2. **Two files.** `video.yaml` holds the shots and is never rendered; `film.yaml` is the cut. In
   `video.yaml`: `videogen: {provider: comfyui, comfyui: {colab: ltx, units_per_hour: 1.94}}` (the
   rate `colab usage` shows), one `text_card` scene per film scene, one beat per clip. The beat's
   `text:` is only a label; its `generated_shot:` has `model: ltx-2.3-union-control`, no `guide:`,
   `first_frame:`, `subjects:` (or `sheet:` + `sheet_prompt:`), `prompt:`, `size: 768x448`,
   `duration: 4`, `line: false`, `place: false`. The YAML: `vidgen guide outputs`, "First frame +
   sheet, no guide".
3. **The stylesheet.** Write each panel as a subject view with only `prompt:` (section 3.1), at most
   4 panels per shot, the place as a `location: true` subject.
   ```bash
   vidgen remote ltx generate subjects .          # Z-Image-Turbo draws every panel in one batch
   vidgen generate subjects . --approve NAME      # after looking at sheets/NAME/contact.png; or --approve-all
   ```
   For another picture from the same words, change the subject's `seed:`. To compare seeds, write the
   same view under several subject names, make them in one batch and approve the best.
4. **The starting pictures.** `first_frame: drawn` with `first_frame_prompt:` (section 3.2) on the
   first shot of each scene:
   ```bash
   vidgen remote ltx generate inputs . --shot s1_c1 --seed 29 --seed 11 --seed 47
   ```
   Look at `starts/s1_c1/*.png`, set `first_frame_seed:` to the best (already drawn: nothing is sent
   again). Or `first_frame:` a picture file of yours (vidgen fits it to the clip), or
   `first_frame: restyled` (section 8).
5. **Check the plan.** `vidgen validate . && vidgen generate plan .` lists each shot's first frame,
   sheet and L4 GPU time, and every blocked shot with the command that unblocks it.
6. **The takes.** Two or three seeds per shot in one run (section 4):
   ```bash
   vidgen remote ltx generate run . --pay --shot s1_c1 --seed 42 --seed 7
   vidgen generate takes . --shot s1_c1           # look at takes/s1_c1/<N>.contact.png and the QA lines
   vidgen generate pick . --shot s1_c1 --take N
   ```
7. **A second clip of a scene** (`first_frame: last_of:s1_c1`, `continue_frames: 9`, its own
   prompt): pick first, by the speed numbers too (section 5), then
   ```bash
   vidgen remote ltx generate inputs . --shot s1_c2   # cuts the picked take's last 9 frames, on the VM
   vidgen remote ltx generate run . --pay --shot s1_c2 --seed 42 --seed 7
   ```
   At most two or three clips per chain; start the next scene from a new starting picture (section 5).
8. **The cut.** `film.yaml`: one `video_clip` per clip, `path: takes/<shot>/<N>.mp4` with `N` the
   picked take, `region: bleed`, `fit: cover`, `fade: false`, `mute: true`; at a 9-frame join the
   continuing clip has `continues: true` and vidgen sets both trims and `match_previous: {follow:
   true, seconds: 2}` (section 5.1); after a one-picture continuation it drops only its frame 0
   (`trim: [0.041667, 4.041667]`) and has `match_previous: true` (section 5.2); a title over
   the first clip (`title:` + `title_over: {start, end, fade}`), a fade in (`transition: {type:
   fade_color, color: "#000000", duration: 1.0}` on the first scene), `fade_out: N` on the last, and
   `music:`. Cut a clip short with `trim:` where it goes soft or dark. Then `vidgen render film.yaml`.
9. **Stop the session** when the owner says so (section 6.5).

## 3. Prompts

### 3.1 Stylesheet panels: text alone

Each panel is drawn by the image model **from words only**. Never give the image model a render, a
frame of a clip, a canny or depth picture or a still of your scene: its own design is the look LTX
follows. Panels from repainted renders were judged very poor by the owner; panels from text were not.

- **Subjects the image model knows from many real photos work**: people, cities, streets,
  landscapes. Seven words ("beautiful woman walking on a futuristic city") gave a usable panel.
- **Invented objects and exact machinery fail**: 90 text-only spaceship candidates gave aircraft
  with canopies, sea battleships, literal objects (a tuning fork on a table) and famous film ships.
  LTX at 768x448 also invents parts (extra springs, a bar, a plate); on a mechanism every invention
  reads as a mistake. Pick bold, forgiving subjects.
- **Faces**: name the look closely ("East Asian", "straight shoulder-length dark brown hair"); a
  vaguer first round did not look like the intended woman.
- **Length**: at most about 75 words (the city-walk panels are 40-55). 52-68-word prompts followed
  shape far better than longer ones; a 230-word prompt confused Z-Image-Turbo.
- **Positive words only.** Z-Image-Turbo runs at cfg 1, where a negative prompt does nothing, and a
  named negation adds the thing ("no canopy", "no tower", "not a wedge" gave canopies, towers, wedges).
  "Fighter" and "pilot" bring a cockpit.
- **Share wording**: write the person once and use the same words in every panel, the
  `first_frame_prompt:`, the sheet prompt and the shot prompt.
- **The sheet's background**: LTX carries the sheet's brightness into the clip.
  `sheet_background: location` keeps an indoor, lamp-lit scene lit; `black` (the default) suits
  daylight outdoor shots and dark scenes.

Other image models, measured once (twelve ship prompts, not installed by `setup_session.py`):
ERNIE-Image (50 steps, cfg 4, 165 s a picture) followed the written shape best, a bit CG;
HiDream-O1-Image drew toy-like product shots; Z-Image-Turbo was the most photographic.

### 3.2 Starting pictures

`first_frame_prompt:` is the whole picture in positive words: who (in the panels' words), where,
framing, light, lens; 59-82 words in the film; 3 seeds per scene to compare. Her likeness was close
in every candidate. Name the framing plainly: "high angle" came out at eye level until "Aerial view
looking down from high above"; a portrait cut off her head until "her whole head in the centre of
the frame with space above her hair".

### 3.3 The shot prompt

LTX gets `Reference sheet: <sheet prompt>. Generated video: <prompt>` and nothing else. So:

- **Start with a film term** naming one clear, ordinary camera move: "Tracking shot from behind:",
  "Crane shot, rising:", "Close-up, side profile:".
- Then the subject, the motion, the camera again in plain words ("The camera tracks steadily
  backwards in front of her at her pace"), the place, the light. 70-74 words, positive only.
- Lengths: 8k+1 frames (97 = 4 s at 24 fps; 121 = 5 s, the most); width and height multiples of 64.

Measured camera wording (the 12 s chain and the 58 s film; "continuing" = the clip starts from the
last frame of a clip that already moved that way):

| instruction in the shot prompt | result | seed |
|---|---|---|
| "The camera tracks steadily backwards in front of her at her pace" | obeyed | 42 |
| "Tracking shot from behind ... The camera follows behind her at her pace, keeping her centred" | obeyed | 7 (42: she drew ahead a little) |
| "... tracks sideways at ground level alongside her heels" / "Close-up tracking shot in profile ... tracks sideways alongside her" | obeyed | 42, 7 / 42 (7: pushed in to her face) |
| "The camera glides slowly forwards between the towers" (high angle, city only) | obeyed, a slight tilt up | 42 (7: tilted up into the sky) |
| "The camera pushes slowly forwards towards her" / "Close-up portrait ... pushes in slowly on her face" | obeyed (slow) | 42 / 7 |
| "The camera keeps pushing slowly forwards past her shoulder" | partly: pushed in on her back | 42 |
| "The camera stops and she walks up close, then the camera pans to the right to follow her as she passes" | obeyed: a close three-quarter view in 2 s, then a pan | 7 |
| "The camera keeps gliding backwards ahead of her and slowly drifts round to her left side ..." | ignored: kept tracking straight back | 42 |
| "Static shot ... The camera stays still as she comes closer ... and walks past it" | ignored: still a track-back | 42 |
| "The camera cranes slowly down towards the wide plaza" (continuing a forward glide) | ignored: kept gliding and tilting up | 42, 7 |
| "**Crane shot, descending:** ... The camera tilts down and lowers steadily towards the wide plaza" | roughly obeyed: a gentle descent | 2024 (11: descends, a flying artefact) |
| "The camera cranes slowly upwards behind her" (continuing a follow) | ignored: kept following at eye level | 42, 7 |
| "**Crane shot, rising:** ... The camera rises slowly straight upwards behind her and tilts down" | obeyed | 11 (2024: a smaller rise) |
| "Medium-full shot, low angle: ... walks ... towards the camera ... The camera tracks slowly backwards" (she starts in three-quarter view) | ignored: she and the camera went sideways | 42, 7 |
| "**Tracking shot, low angle:** ... walks straight towards the camera ... The camera moves backwards in front of her" | obeyed | 2024 (11: still sideways) |
| "(Arc shot ...) The camera slowly arcs to the right around her" | overdone: swung round past her or behind her | 7 (chain); 42, 7 (film) |
| "The camera pulls slowly backwards and upwards, away from her" (extreme wide, high angle) | ignored: moved forwards (42), stayed still (7) | 42, 7 |
| "Aerial drone shot pulling away: ... The drone flies slowly backwards and rises higher" | ignored: nearly static | 11, 2024 |
| "**Slow zoom out:** ... The view widens slowly as the camera zooms out" | roughly obeyed: a modest widening | 7 |

So: a named film term first turned moves the plain description left undone into obeyed ones. A
gentle "drifts" is ignored, and so is a still camera with the motion given to her. A clip keeps the
move of the clip it continues unless the prompt starts with another named move. Pulling back from a
high, wide view is the hardest (ignored in 4 takes with 2 wordings; only "Slow zoom out" widened
it). A named arc is overdone (3 takes of 3). Where no take obeys, reword and make 2 more takes.
Fixed pace wording ("The camera moves at her pace, ...") changed no speed across clips measurably
(s7, seed 42: camera 0.63 against 0.67 px/frame with the film's wording) and lost the crane in s4
(0 of 3 takes rose; "Crane shot, rising" rose in 1 of 1): seed and the clip before matter more.

## 4. Takes

LTX does not do equally well on every seed of the same prompt. Make **2 or 3 takes of each shot**,
all seeds in one `generate run` (each run unloads the models before its first job: three takes in
three runs took 363-380 GPU s each). Takes of one prompt back to back reuse ComfyUI's cached text
encoding: about 154 GPU s instead of 224. Another seed is another take in `takes/<shot>/`; the shot's
`seed:` stays as it is. One bad take says nothing against the method.

**Measured, the 58 s film:** 34 takes, all of which kept their starting picture (drawn or LTX's
last frame) as frame 0, also where the place differs from the sheet's place panel (a walkway,
rooftops, blue hour). 2 seeds per clip, 2 more with a reworded prompt where neither obeyed the
camera (4 clips of 13); in 5 of 13 clips only one of 2 takes was usable. 5 takes of 34 had a defect
(a hard cut at frame 12 to another place and face, a one-frame white flash, a flying black pole, a
misty smear, a grey patch on a tower); a sixth, with a blurred passer-by, was passed over. No picked
take had a second her, extra limbs, warped hands or feet, or text. **In the 12 s chain**, one seed of
two from a *repainted* starting picture cut after frame 0 to another street and grew a second woman
(the sheet's back-view panel as a person).

**Judge a take** from its contact sheet (`takes/<shot>/<N>.contact.png`, a row of stills with the
QA lines) and vidgen's QA: `opening match` (SSIM of frame 0 against the starting picture; a warning
under 0.7), `abrupt change at ...` (a cut inside the clip), and the flicker, frozen and black
checks. Reference numbers (mean absolute RGB difference, 0-255): frame 0 against a held starting
picture 2-7; the cut 73 against about 4 between neighbouring frames; the flash, a level of 79 -> 208
-> 83. Also look at the **last** frame before you continue from a take: the subject in frame and
sharp (the arc take ended with her leaving the frame and was not continued).

## 5. Chains and the join

`first_frame: last_of:<shot>` starts a clip from the take that shot shows; pick that take first.
With `continue_frames: 9` the clip starts from that take's last 9 frames, otherwise from its last
frame. With no guide, LTX's own last frame holds: every take of the chained clips opened on it
(difference 2.4-2.8), no cut. A beat longer than 5 s is split by vidgen into `<beat>_p1`, `_p2`
... each starting from the part before; make them in order (a run never pays for a clip and the clip
it starts from in one pass).

### 5.1 Nine frames or one picture

**Continue from the last 9 frames (`continue_frames: 9`) where the move goes on**: the owner, watching
both scenes of the speed test: "The 9 frames continuation looks very good in all cases."; in the
walkway scene (s4) all four joins looked good. Continue from one picture only where the camera move
must change. Measured (speed test, scenes s4 and s7 of the 58 s film, 2 seeds each, 768x448;
`diff` = mean frame-to-frame change 0-255, camera = background motion in px/frame):

| | one picture | 9 frames (`continue_frames: 9`) | 17 frames |
|---|---|---|---|
| camera speed, 6 frames after / before the join | 1.33-8.09x (8.09: the film's s7 join) | 0.83-0.91x | 0.90-1.01x |
| speed later in the clip | speeds up on its own after 1-2 s (s7: 0.65 to 3.9 px/frame) | the previous clip's speed for all 4 s | same |
| change at the join (neighbours 3.1-4.2) | 6.2-12.6 | 4.3-5.2 | 4.5-5.5 |
| a new camera move in the prompt | obeyed when the prompt starts with it ("Crane shot, rising") | ignored: keeps the previous move (0 of 4 rose) | same |
| first new frame | a burst (5-8.5 at steps 1-2) | a small pop in most takes (5.0-5.7) | 5.1-13.1 |
| bad takes | | 1 of 4 cut to another place at the pop | 1 of 4 a grey smear |
| GPU time, after the session's first job | 150 s | 159 s (+6 %) | 168-175 s (+12-17 %) |

So: 2-3 seeds either way. **Where the move changes** (follow, then crane), continue from one picture
and pick the first clip by its **last-second speed**: the film's worst join came after a take that
ended nearly still (camera 0.34 against 0.71 for the other seed).

**Speed numbers.** `vidgen generate takes` prints, under each take:

```
    speed: first second diff 4.07, camera 0.90 px/frame; last second diff 3.52, camera 0.87; step into frame 9: 5.3 (median 3.5)
    join: against shot s7_c1 take 1 (last second diff 3.89, camera 0.83): diff 0.18 apart (1.05x), camera 0.08 apart (1.09x)
```

The first second starts at the step into the first new frame (frame 9 of a 9-frame continuation);
`step into frame 9` is the pop to look for. Measured once per take and kept in its record. `camera`
is vidgen's own estimate (a block motion of the left and right thirds), which reads about 1.1-1.3
times the OpenCV numbers above. Pick the pair whose numbers meet and look at the stills; vidgen
picks nothing.

**The cut of a 9-frame join**: the continuing clip's frames 0-8 repeat the previous clip's last 9
(re-encoded by the VAE). Cut at the **start** of that overlap: the previous clip plays its frames
0-88, the continuing clip from its frame 1 (frame 0 is the copy of frame 88). In `film.yaml`,
`continues: true` makes vidgen set both trims from the take's record (`[0, 3.708333]` and
`[0.041667, 4.375]`) and `match_previous: {follow: true, seconds: 2}`:

```
  - {id: s7_c1, type: video_clip, duration: 3.708333,
     params: {path: takes/s7_c1/1.mp4, region: bleed, fit: cover, fade: false, mute: true}}
  - {id: s7_c2, type: video_clip, duration: 4.333333,
     params: {path: takes/s7_c2/2.mp4, region: bleed, fit: cover, fade: false, mute: true, continues: true}}
```

(17 frames: durations 3.375 and 4.666667.) Dropping the overlap instead (the
previous clip whole, the continuing one from frame 9) joins two drawings of one moment: 6.4-8.1 at
the join, 1.19-1.54x over 6 frames. `match_previous` measures the previous clip's frame 88 against
the continuing clip's frame 1 (the copy of frame 89): one ordinary frame step apart.

**Brightness at a 9-frame join.** The owner saw a brightness change at the joins, "not too bad". The
frames at the cut match (s7: level 88.2 on both sides), but the continuing clip darkens **by
itself** just after its 9 given frames: in both scenes and in all four 9-frame takes it drops about
10 % in 6 frames, then comes a little back (s7: 88 -> 78.5 at 0.4 s -> 81 at 1 s; s4: 113 -> 103
-> 106). `match_previous: true` corrects only the 1-level VAE step at the cut and cannot reach it;
`seconds:`, `hold:` and `dissolve:` neither. `match_previous: {follow: true, seconds: 2}` takes the
level smoothly from the previous clip's to the continuing clip's own at 2 s, whatever its frames do
in between. On the speed test's joins (levels every 3 frames from the cut, largest change between
two frames over the 2 s after it):

| join | level after the cut | largest step |
|---|---|---|
| s7, `match_previous: true` | 87.9 88.1 86.5 80.3 78.5 78.6 80.5 80.6 81.0 ... 82.3 | 2.74 |
| s7, `{follow: true}` (1 s) | 87.9 87.9 87.1 85.7 84.7 83.1 82.2 81.5 81.0 ... 82.2 | 0.74 |
| s7, `{follow: true, seconds: 2}` | 87.9 88.1 87.9 87.3 87.2 86.9 86.5 85.6 85.4 ... 82.5 | 0.54 |
| s4, `match_previous: true` | 112.2 112.8 111.8 105.6 103.4 103.2 105.4 105.7 ... 106.5 | 2.71 |
| s4, `{follow: true, seconds: 2}` | 112.2 112.2 112.2 111.6 111.4 110.9 110.5 110.0 ... 106.5 | 0.43 |

The one-picture joins darken too, at once (s7: 88 -> 82 in 3 frames). The owner watched
the `follow` joins against the plain ones: the brightness change is gone.

**Made with vidgen** (s7 again, `continue_frames: 9`, the film's prompts, 2 seeds per shot, picked by
the speed numbers): the continuing take's first second against the first take's last second 0.98x
(diff) and 0.87x (camera); in the joined film 0.93x and 0.85x over 6 frames, 5.1 at the join against
3.2-3.4 next to it, the pop 5.4 at the first new frame, no repeated frame. Level after the cut with
`match_previous: true` 87.9 -> 78.5 (largest step 2.16), with `{follow: true, seconds: 2}` a smooth
87.9 -> 82.8 (largest step 0.55). GPU time 164 s for the continuing take after one with the same
prompt (154 s for the first clip's).

### 5.2 The join

- **At most two or three clips per chain.** Sharpness drops a little from clip to clip (each starts
  from a re-encoded frame), and the close-up of clip 3 of the 12 s chain had strong motion blur. The
  film started every scene from its own drawn picture, so sharpness restarts at each scene.
- **Frame 0 of a one-picture continuation is a copy** of the previous last frame: drop it with `trim:`
  from 0.041667 s, so 3 clips of 97 frames cover exactly 288 frames (12.00 s).
- **A 9-frame join** (5.1): `continues: true` on the continuing clip; vidgen sets both trims and
  `match_previous: {follow: true, seconds: 2}`. `vidgen validate` refuses a written `trim:` or a
  `duration` of the scene before that disagrees with the join, and a take whose record names no
  `continue_frames`. Films with written trims and no `continues:` play as written.
- **`match_previous: true`** gives the clip's first frame the brightness and colour of the previous
  clip's last frame and eases the correction out over 1 s. `match_previous: {dissolve: 3}` also mixes
  the first 3 frames with the previous last frame; no join measured here needed it.

Measured joins (no dissolve):

| chain, join | mean level before | after | change at the join | change next to it (before / after) |
|---|---|---|---|---|
| guided, clip 1 to 2 | 99.8 | 99.9 | 6.96 | 5.8-6.8 |
| guided, clip 2 to 3 | 75.0 | 75.1 | 7.80 | 6.5-7.1 |
| no guide, clip 1 to 2 | 79.9 | 80.1 | 7.96 | 3.5 / 5.0-5.4 |
| no guide, clip 2 to 3 | 73.6 | 73.7 | 9.59 | 3.4 / 9.1-10.5 |

No join shows in the stills: her position, pose, size, the bag and the street continue. At the six
joins of the 58 s film the brightness matched within 0.2 level and the change at the join was
7.2-13.3, 1-2.5 above the second clip's own motion and far below a scene cut (58-82). What remains
is a **speed step**: the first clip ends nearly still and the second moves at once (change per frame
1.6 -> 9.6, 1.7 -> 11.9, 1.2 -> 10.9, 3.5 -> 10.6 at four of six joins). A dissolve does not fix it;
the film's joins are one-picture continuations, and the 9-frame continuation (section 5.1) removes the step.

The 12 s no-guide chain (seeds picked 42, 42, 7): the same woman and street for 12 s, colour held;
0-8 s is nearly one held composition, and the last 4 s change quickly (full body to a shoulder
close-up in about 2.5 s). The film's weak spots, from stills: the speed steps, a motion-blurred end
of a clip, no closing pull-back (a nearly static last view, the woman 10-15 px wide).

## 6. The session

### 6.1 Set up (local, from vidgen's source folder)

Prerequisites: the `colab` CLI (google-colab-cli 0.8.0) logged in (`colab usage` prints the
balance; `colab skill` prints its agent guide), compute units, `ssh`, `ffmpeg`, Python 3.10+, `rsync`
(without it `vidgen remote` syncs with tar). `colab ssh --proxy-mode -s NAME`, which every SSH call
uses, **creates a session that does not exist**: check `colab sessions` lists the session, as the
GPU you expect, before you use it.

```bash
python tools/colab/setup_session.py ltx --gpu L4 --no-comfy-compiler --reserve-vram 10
python tools/colab/setup_session.py ltx --vidgen-only     # after vidgen's code changed: 36-45 s
```

It reuses or creates the session (retrying HTTP 503), creates `~/.ssh/colab_ed25519` when missing,
skips what is done, installs ComfyUI + LTX-2.3 and the image models, starts ComfyUI on port 8188 and
installs this checkout's vidgen. A new session takes about 6 min once up (35-85 GB of downloads); a
ready one 10-20 s. After an error, run it again: it goes on where it stopped (a new L4 needed three
runs: the image downloads started before the `hf` tool was installed, then one download failed). It
never stops a session. `vidgen remote` refuses to run when the VM's vidgen differs from this checkout
(also after uncommitted edits) and prints the `--vidgen-only` command.

Why the flags on an L4 (22.5 GB usable): a sheet clip ran out of memory with ComfyUI's dynamic VRAM
and with `--reserve-vram 8`; with 10 it peaked at 19.2 GB. The routing node of a
sheet + guide clip (`LTX Multi IC-LoRA`) stalls at step 0 with ComfyUI's model compiler on, so vidgen
refuses such a shot without `--disable-comfy-compiler`. A G4 (`--gpu G4`, about 11.2 units an hour:
set `units_per_hour: 11.2`) needs `--no-comfy-compiler` but none of the VRAM flags; the measurements
here are all L4.

### 6.2 Safety rules

- **Never restart the video server while it works.** Re-running `setup_session.py` with other flags
  restarts a running ComfyUI, and its job is lost. Never create, stop or restart a session the owner
  did not ask for.
- **Keep the L4 alive** between experiments: Colab ended two L4 sessions in use over SSH.
  `python tools/colab/keepalive.py ltx --hours 8` (one tiny call every 7 min, skipped when another
  call was recent; never creates or stops a session; stops by itself when the session is gone).
- After a session vanished, an SSH retry can create a new CPU session of the same name: check
  `colab sessions` shows the GPU before you trust the name again. The VM's disk goes with the
  session; `vidgen remote` brings each run's takes back as it finishes.
- Run one `vidgen remote` at a time per project.

### 6.3 One model at a time

Batch the work of one model, then unload it; never interleave image and video jobs. vidgen does the
unloading on the server it uses (port 8188): `generate subjects` unloads after its batch, and
`generate run --pay` posts `/free` before its first job. Measured: after a clip ComfyUI still held
3.3-10.4 GB, after a batch of panels 7.5 GB (Z-Image); `/free` brought it to 0.4-0.7 GB each time.

The L4 flags slow image models down: Z-Image-Turbo took 27 s a panel on 8188 and 11 s on a ComfyUI
with default flags (peak 18.3 GB). The owner's `ltx` session also runs such a second ComfyUI on port
8189 (`/content/ComfyUI-img`, made by hand, not by `setup_session.py`). vidgen does not use it; it
shares the card, so it must hold no models when a video job starts.

### 6.4 What is installed

| repo (ungated) | commit | file | size |
|---|---|---|---|
| `unsloth/LTX-2.3-GGUF` | `96e8ed4925ead3db9ff4d0084f165ef6a74f28d0` | `distilled-1.1/ltx-2.3-22b-distilled-1.1-Q5_K_M.gguf`; `vae/ltx-2.3-22b-distilled_video_vae`, `_audio_vae`; `text_encoders/ltx-2.3-22b-distilled_embeddings_connectors` (`.safetensors`) | 15.93; 1.45, 0.36; 2.31 GB |
| `Lightricks/LTX-2.3-22b-IC-LoRA-Union-Control` | `20a580c8606c06a0988d40375a61309e0fe5893d` | `ltx-2.3-22b-ic-lora-union-control-ref0.5.safetensors` (reads a control video) | 0.65 GB |
| `Comfy-Org/ltx-2` | `ccde4ba417d7900669fd56dd292a883cee11ff37` | `split_files/text_encoders/gemma_3_12B_it_fp8_scaled.safetensors` | 13.21 GB |
| `Comfy-Org/ltx-2.3` | `f20f3a54378001e5e6d642acc84719cc78addf4b` | `split_files/loras/ltx-2.3-22b-ic-lora-ingredients-0.9.safetensors` (reads the sheet) | 1.31 GB |
| `Comfy-Org/Frame-Interpolation` | `aa7009be4d1471ea0bac91d6fe4d7e4b637cbbfc` | `frame_interpolation/rife_v4.26.safetensors` (`fps: 12`) | 0.02 GB |
| `Comfy-Org/Z-Image-Turbo` | | `z_image_turbo_bf16`, `qwen_3_4b`, `ae` (panels, drawn pictures) | 12.31 + 8.04 + 0.34 GB |
| `unsloth/Qwen-Image-Edit-2511-GGUF`, `lightx2v/Qwen-Image-Edit-2511-Lightning`, `Comfy-Org/Qwen-Image` | | `qwen-image-edit-2511-Q4_K_M.gguf`, the Lightning 4-step LoRA, `qwen_2.5_vl_7b_fp8_scaled`, `qwen_image_vae` (`first_frame: restyled`) | 12.84 + 0.85 + 9.38 + 0.25 GB |
| `alibaba-pai/Z-Image-Turbo-Fun-Controlnet-Union-2.1` | | `Z-Image-Turbo-Fun-Controlnet-Union-2.1-8steps.safetensors` | 6.71 GB |

`bash tools/colab/check_hf.sh` (`--image` for the image models) prints `gated=False` per repo; if a
repo is gated, stop: never put a token in these scripts. Use the `distilled_` VAE and connectors with
the distilled-1.1 transformer, and do not add the distilled LoRA on top of the distilled GGUF.
`ref0.5` was trained with the control at half the output size: sizes are multiples of 64.

ComfyUI and its nodes, at these commits (`--latest`: their newest), requirements installed without
the torch lines (Colab's CUDA torch stays): `Comfy-Org/ComfyUI` `da8bd08e48deee74d9f6c3bc00aed365b00ec209`
(0.46), `Lightricks/ComfyUI-LTXVideo` `ced6bad92b82f90028e1e1fd5a37527302550fc5`, `city96/ComfyUI-GGUF`
`6ea2651e7df66d7585f6ffee804b20e92fb38b8a`, `Kosinkadink/ComfyUI-VideoHelperSuite`
`4d907bee61e92c2e65af3bd6383a4e4d356126d1`, `kijai/ComfyUI-KJNodes` `187868f53a7d9df007dbfe85891dab41453f7933`,
`hashu786/comfyui-hrnodes` `1f91974824c7e4e190d59aae9b38cd9cdd39a590` (`LTXMultiICLoRA`). Test VM:
Python 3.13, torch 2.14.1+cu130, CUDA 13.0, L4 23 GB, 52 GB RAM, 236 GB disk.

The job vidgen sends (`src/vidgen/videogen/ltx_graph.py`): the distilled-1.1 Q5_K_M GGUF, Gemma fp8
+ connectors on the CPU, 8 steps, cfg 1, sampler `euler_ancestral_cfg_pp`, negative "pc game, console
game, video game, cartoon, childish, ugly", tiled decode, h264 at crf 16, no audio. With no guide,
the Ingredients IC-LoRA alone (strength 1.0) reads the sheet; the first frame goes in at strength 1.0.

### 6.5 Stop

Stop the keepalive too. An L4 kept between experiments is stopped when the owner says so; any other
GPU when the work is done. An idle session still bills.

```bash
colab stop -s ltx          # "Session terminated."
colab sessions             # "No active sessions found on server."
colab usage                # 0.00/hr when nothing runs
```

## 7. Costs and timings (L4, units at 2.33 an hour as the projects set)

| item | measured |
|---|---|
| session start | 8 s-3 min, plus about 3 min per HTTP 503 try |
| `setup_session.py`, new / ready session / `--vidgen-only` | about 6 min / 10-20 s / 36-45 s |
| panel (Z-Image-Turbo, 1440x768, 8 steps) on 8188 | about 106 s for the first (load), 27 s each after |
| drawn starting picture (1536x896 -> 768x448) | about 27 s on 8188; 13.7-14.4 s on a default-flag ComfyUI (first 99.7 s) |
| restyled first frame (Qwen-Image-Edit, with the load) | 112 s, 0.073 units |
| no-guide clip, 97 frames 768x448, a session's first job | about 390 s GPU, 0.25 units, about 7 min 20 s; peak 13.3 GB |
| the same, later jobs | 224-252 s GPU, 0.15-0.16 units, about 4 min; peak 13.6 GB |
| the same, after a take with the same prompt | about 154 s GPU |
| 12 s no-guide chain: 5 new jobs | 1 313 s GPU, 0.85 units |
| 58 s film: 34 video jobs + 31 drawn pictures | 6 689 s GPU (about 4.3 units) + 518 GPU s; about 2 hours |
| depth guide + sheet clip, 97 frames | 428-514 s GPU, 0.28-0.33 units, 7.5-9 min door to door |
| sheet clip, 97 frames, peak VRAM | 19.2 GB (about 26 s a sampling step, the text step on the CPU about 150 s) |
| `generate inputs --guide`, one 4 s 3D shot, software WebGL | about 50 s, no GPU job |
| guided 12 s walk: 1 picture + 4 clips | 1 935 s GPU, 1.25 units |

`vidgen generate plan` shows the measured GPU time per shot; each take records its GPU seconds and
units (`videogen.comfyui.units_per_hour`, vidgen's default 1.94 for an L4).

## 8. The guided method (exact layout or camera path)

A guide makes LTX follow a control video frame by frame. Use it when an orbit, a crane or where
things stand must be exact, and accept that the place follows the guide.

**Blockout + depth.** A plain `type: 3d` scene of primitives (boxes as buildings, cylinders as
lamps, flat colours, no textures or labels) with `guide_passes: depth` and a `depth_range:`; the shot
has `guide: depth`, `first_frame: none` (a starting picture fights the guide: variants C and D) and
a sheet. The look comes from the sheet and the prompt.

```bash
VIDGEN_WEBGL=swiftshader vidgen remote ltx generate inputs . --guide      # look at build/videogen/<shot>/guide.depth.mp4
vidgen remote ltx generate run . --pay --shot ID                          # about 438 s GPU, 8 min door to door
```

Render with `VIDGEN_WEBGL=swiftshader` on the L4: its GPU WebGL left black holes in some renders (a
scene rendered with one backend is drawn again with the other). What the guide costs:

- **The place follows the boxes**: the sheet's tall-tower street became a concrete plaza with a
  footbridge. Outlines come from the primitives (a fighter kept its straight bar wings; ships took
  the sheet's look and the blockout's proportions), surfaces and colour from the sheet.
- **Beyond `depth_range` reads as open sky** (linear depth, clamped at the far end): with `[2, 40]`
  half a street became sky, with `[2, 120]` it had buildings on both sides, with `[3, 80]` the street
  ended at a rooftop-like horizon. A very wide range costs contrast near the figure: with `[3, 260]`
  the stand-in nearly vanished into the floor.
- **Every bump is painted**: `standin`'s facing marker (its nose) became a pale arm-like shape beside
  her shoulder for 5 s once the camera circled. Build a plain capsule instead: a `group` with a
  `cylinder` body (0.45 x 1.3 x 0.4) and a `sphere` at each end (0.45 x 0.4 x 0.4, at y ±0.65).
- **A built figure over-controls the person**: swinging limbs (timed `object_rotate`) froze the legs
  in a wide split from 1 s to 4 s (a glide); the plain capsule gave a real stepping cycle (and once a
  skin-coloured flap on her shorts, cause unknown).
- `camera_orbit: her` with `run_time:` circles a moving figure in one action. A beat action's `at`
  counts only the beat's spoken words, not its `pause:`, so keyframes cannot be timed inside a silent
  beat's pause.
- Chained guided clips (`last_of:`) open with a match of 0.992 (LTX's own frame agrees with the
  guide). The guided 12 s walk kept the face, hair and clothes; its faults: the 0.4 s opening morph
  of variant D, a place less "futuristic city" than the sheet, the stand-in's nose as a pale limb,
  the handbag merging with her leg near the end.

**Restyling a render** (`guide: canny | final | depth`, `vidgen guide outputs`, "Real footage from a
web scene"): for keeping a render's layout and lighting when the render already looks right. Once,
on an 8 s clockwork shot with a sheet: `final` kept the parts and the lighting best and followed the
camera from frame 0 but kept some of the render's look; `depth` invented surfaces where the render
had texture; `canny` invented the most and lagged the camera by up to 2 s. On a space film the owner,
watching, preferred `depth` to `final`. `canny: {low: 92, high: 200, glint: 150}` drops edges in
bright areas (a sun glint LTX paints as surf); on a glider over the sea, canny held the horizon level
where 1 / z depth rolled it 15-30°.

**`first_frame: restyled`**: `generate inputs --guide` renders the scene and Qwen-Image-Edit-2511
repaints its first frame into `build/videogen/<shot>/first_frame.restyled.png`, with
`first_frame_prompt:` as the edit instruction (name the CG pattern to replace and say what must not
move). It works on a no-guide shot too (the render is for the picture only). Check `overlay.png`
(the picture over the guide's first frame): in city-walk the figure sat exactly on the capsule, but
Qwen also moved the buildings back, lowered the horizon and left out a bridge, which the overlay does
not make obvious. With no guide that does not matter; with a guide it made LTX drop the picture.

**Up to 10 s in one clip: `fps: 12`** (guided or not): vidgen generates at 12 fps (2, 4, 6, 8 or 10
s) and doubles to 24 fps with RIFE 4.26 in the same job (n frames become 2n - 1). An 8 s clip is 97
frames, the GPU time of a 4 s clip at 24 fps; the interpolation took 3-4 s and about 550 MiB. A
sudden step is spread over 2 frames: keep `fps: 24` for fast motion with fine detail.

## 9. What vidgen does not do

- A no-guide film is two files: the take numbers and trims in `film.yaml` are written by hand after
  `generate pick` (a `video_clip` that names a shot is open work).
- A subject's `seed:` covers all its views: panels that need different seeds are separate subjects.
- A picture of yours cannot be one panel among subjects unchanged (a view from `image:` is repainted
  by Qwen-Image-Edit); supply the whole sheet as `sheet:` + `sheet_prompt:` instead.
- No 2x upscale (`ltx-2.3-spatial-upscaler-x2-1.1.safetensors`, ungated, 1 GB; core nodes
  `LatentUpscaleModelLoader` + `LTXVLatentUpsampler`, no restart). Tried by hand on the L4's installed
  setup, two shots, one seed each, from stills and numbers: peak VRAM the same (14 GB); about 130
  GPU s more per 4 s clip in the same job, or 134-150 s to upscale a finished clip; layout and motion
  kept. The gain is modest and uneven: cleaner edges on a wide shot but details redrawn (car lights become blur dots);
  almost none on a soft close-up, and the face changes (expression and shading smoothed) at every
  setting tried; frame 0 is sharper than the frames after it. Not adopted: at most an optional
  finishing pass for wide shots without faces. Workflows: the owner's `video-projects/upscale-test/`
  (`jobs/*.json` as sent, built by `make_twostage.py` and `make_v2v.py`; `NOTES.md`).
- The other route, `colab exec` (`--via exec`), never restarts ComfyUI and refuses
  `--no-comfy-compiler` and `--reserve-vram`, so it cannot set up the L4 recipe.

## 10. Troubleshooting

| symptom | cause | fix |
|---|---|---|
| a guided clip shows the starting picture for one frame, then another place | the picture disagrees with the guide | no guide, or `first_frame: none` with the guide |
| the place is a plaza or a box street, not the sheet's | the depth guide sets the place | no guide, or build the blockout as the place you want |
| open sky at the end of a street | beyond `depth_range` | widen the far end, or close the street within it |
| a pale limb beside a figure | the `standin` nose in the depth guide | a plain capsule of primitives |
| a second person, or a cut to another place, in one take | a bad seed | another take (section 4) |
| the camera move is ignored | wording | start the prompt with the film term (section 3.3) |
| `vidgen remote` refuses: the VM's vidgen differs | this checkout changed | `setup_session.py NAME --vidgen-only` |
| a retry made a new session, or a running session is gone | `colab ssh --proxy-mode` creates a missing one; Colab ended it | `colab sessions`; keepalive; `setup_session.py ltx` makes a new one |
| out of memory in the first sampling steps | dynamic VRAM, or another model still loaded | `--reserve-vram 10`; nothing loaded on a second ComfyUI |
| a sheet shot is refused before sending | ComfyUI's model compiler is on | `setup_session.py NAME --no-comfy-compiler` |

The projects these results come from stay in the owner's `video-projects/`: `city-walk/` (the
four-variant test, the joins, the no-guide chain), `dusk-walk/` (the 58 s film), `starfall/`
(text-only panels, the blockout test, the image-model comparison), `escapement-remake/` (guide choice,
12 fps, the L4 memory fit), `footage-test/ltx-test/` (the canny and first-frame tests).
