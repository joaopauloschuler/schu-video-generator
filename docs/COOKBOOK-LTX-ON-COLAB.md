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

The rules and numbers here hold for 768x448 clips of 4 s at 24 fps on an L4, with people walking
in a city. What varies most from clip to clip is the walking speed and the camera's speed: check
those two first, and again with any other model or subject.

## 1. The rule: starting picture + stylesheet, no guide

**Give each LTX shot a starting picture and a stylesheet, and no guide video.** The picture sets the
place and the look, and LTX holds it (frame 0 is the picture, with no cut or morph after it); the
sheet keeps the person the same (face, clothes, bag, hair, close-ups included); the prompt carries
the camera and the motion, because nothing else does.

With a depth guide **the place comes from the guide**: it overrides the starting picture and the
sheet's place panel. A starting picture together with a guide fails: LTX shows the picture for one
frame, then cuts to the guide's place (`opening match` / `abrupt change at 0.04 s` in the QA). A
picture blended into the guide (`first_frame_in: guide`) fails too: it morphs into the guide's place
over about 0.4 s. With a guide the sheet still keeps the face and clothes, but the hair drifts.

Unlike Seedance (a guide for every shot, which the model follows as much as it decides), LTX follows
a depth guide frame by frame, so the guide wins against the picture. Use a guide only when the
layout or the camera path must be exact (section 8).

| | no guide (sections 2-6) | blockout + depth guide (section 8) | restyle a render: canny or final guide (section 8) |
|---|---|---|---|
| the place | the starting picture's | the blockout's boxes, painted | the render's |
| the person | the sheet | the sheet | the sheet or the first frame |
| camera and motion | the prompt only | the guide, frame by frame | the guide |
| GPU time, 4 s clip with a sheet, L4 | 154-390 s (section 7) | 428-514 s | about 460 s |

## 2. The recipe: from an empty project to a film

The worked case is [examples/ltx-on-colab-blue-hour](../examples/ltx-on-colab-blue-hour/README.md)
(60 s, 9 scenes, 15 shots, three 9-frame joins and three one-picture joins): copy its shape instead of
starting from nothing. Its README gives the commands in order.

1. **Ask the user** before creating a GPU session (it spends compute units). Then, from vidgen's
   source folder: `python tools/colab/setup_session.py ltx --gpu L4 --no-comfy-compiler --reserve-vram 10`
   and the keepalive (section 6.2).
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
   vidgen remote ltx generate inputs . --shot s1_c1 --shot s2_c1 --seed 29 --seed 11 --seed 47
   ```
   Every `--seed` is drawn for every `--shot`, in one model load. Look at `starts/<shot>/*.png`, set
   each `first_frame_seed:` to the best (already drawn: nothing is sent again). Or `first_frame:` a
   picture file of yours (vidgen fits it to the clip), or `first_frame: restyled` (section 8).
5. **Check the plan.** `vidgen validate . && vidgen generate plan .` lists each shot's first frame,
   sheet and L4 GPU time, and every blocked shot with the command that unblocks it.
6. **The takes.** Two or three seeds per shot in one run (section 4):
   ```bash
   vidgen remote ltx generate run . --pay --shot s1_c1 --seed 42 --seed 7
   vidgen generate takes . --shot s1_c1           # look at takes/s1_c1/<N>.contact.png, the QA and speed lines
   vidgen generate pick . --shot s1_c1 --take N
   ```
7. **A second clip of a scene**: `first_frame: last_of:s1_c1`, `continue_frames: 9` where the move
   goes on (no `continue_frames:` where it must change or the first clip ends nearly still, section
   5.1), its own prompt. Pick the first clip's take first, by the speed numbers too (a `last_of:`
   shot whose source has several takes and no pick is blocked), then
   ```bash
   vidgen remote ltx generate inputs . --shot s1_c2   # cuts the picked take's last 9 frames, on the VM
   vidgen remote ltx generate run . --pay --shot s1_c2 --seed 42 --seed 7
   ```
   Start the next scene from a new starting picture (section 5.2).
8. **The cut.** `film.yaml`: one `video_clip` per clip, `path: takes/<shot>/<N>.mp4` with `N` the
   picked take, `region: bleed`, `fit: cover`, `fade: false`, `mute: true`. At a 9-frame join write
   `continues: true` on the continuing clip and no `trim:`: vidgen sets both trims and
   `match_previous: {follow: true, seconds: 2}` (section 5.1). After a one-picture continuation the
   continuing clip drops only its frame 0 (`trim: [0.041667, 4.041667]`) and has
   `match_previous: true` (section 5.2). A title over the first clip (`title:` + `title_over:
   {start, end, fade}`), a fade in (`transition: {type: fade_color, color: "#000000", duration: 1.0}`
   on the first scene), `fade_out: N` on the last, and `music:`. Cut a clip short with `trim:` where
   it goes soft or dark. Then `vidgen render film.yaml`.
9. **Stop the session** when the user says so (section 6.5).

## 3. Prompts

### 3.1 Stylesheet panels: text alone

Each panel is drawn by the image model **from words only**. Never give the image model a render, a
frame of a clip, a canny or depth picture or a still of your scene: its own design is the look LTX
follows. Panels repainted from renders come out poor.

- **Subjects the image model knows from many real photos work**: people, cities, streets,
  landscapes. A short prompt is enough ("beautiful woman walking on a futuristic city").
- **Invented objects and exact machinery fail**: an original spaceship comes out as an aircraft with
  a canopy, a sea battleship, a literal object or a famous film ship. LTX at 768x448 also invents
  parts (extra springs, a bar, a plate); on a mechanism every invention reads as a mistake. Pick
  bold, forgiving subjects.
- **Faces**: name the look closely ("East Asian", "straight shoulder-length dark brown hair"); vague
  words give another person.
- **Length**: at most about 75 words; prompts of about 40-70 words follow the shape best; a prompt
  of over 200 words confuses Z-Image-Turbo.
- **Positive words only.** Z-Image-Turbo runs at cfg 1, where a negative prompt does nothing, and a
  named negation adds the thing ("no canopy", "no tower", "not a wedge" give canopies, towers, wedges).
  "Fighter" and "pilot" bring a cockpit.
- **Share wording**: write the person once and use the same words in every panel, the
  `first_frame_prompt:`, the sheet prompt and the shot prompt.
- **The sheet's background**: LTX carries the sheet's brightness into the clip.
  `sheet_background: location` keeps an indoor, lamp-lit scene lit; `black` (the default) suits
  daylight outdoor shots and dark scenes.

Z-Image-Turbo is the most photographic of the image models compared; ERNIE-Image and
HiDream-O1-Image are not installed by `setup_session.py`.

### 3.2 Starting pictures

`first_frame_prompt:` is the whole picture in positive words: who (in the panels' words), where,
framing, light, lens; about 60-80 words; draw 3 seeds per scene to compare. Name the framing
plainly: "high angle" comes out at eye level, "Aerial view looking down from high above" does not;
a portrait can cut off the head unless the prompt says "her whole head in the centre of the frame
with space above her hair".

### 3.3 The shot prompt

LTX gets `Reference sheet: <sheet prompt>. Generated video: <prompt>` and nothing else. So:

- **Start with a film term** naming one clear, ordinary camera move: "Tracking shot from behind:",
  "Crane shot, rising:", "Close-up, side profile:".
- Then the subject, the motion, the camera again in plain words ("The camera tracks steadily
  backwards in front of her at her pace"), the place, the light. About 70 words, positive only.
- Lengths: 8k+1 frames (97 = 4 s at 24 fps; 121 = 5 s, the most); width and height multiples of 64.

Camera wording and what LTX does ("continuing" = the clip starts from the end of a clip that
already moved another way):

| wording in the shot prompt | what LTX does |
|---|---|
| "The camera tracks steadily backwards in front of her at her pace" | obeys |
| "Tracking shot from behind ... The camera follows behind her at her pace, keeping her centred" | obeys; on some seeds she draws ahead a little |
| "... tracks sideways at ground level alongside her heels" / "Close-up tracking shot in profile ... tracks sideways alongside her" | obeys; a close-up may push in to her face instead |
| "The camera glides slowly forwards between the towers" (high angle, city only) | obeys, with a slight tilt up, on some seeds up into the sky |
| "The camera pushes slowly forwards towards her" / "Close-up portrait ... pushes in slowly on her face" | obeys, slowly |
| "The camera keeps pushing slowly forwards past her shoulder" | partly: pushes in on her back |
| "The camera stops and she walks up close, then the camera pans to the right to follow her as she passes" | obeys: a close three-quarter view in 2 s, then a pan |
| "The camera keeps gliding backwards ahead of her and slowly drifts round to her left side ..." | ignores the drift: keeps tracking straight back |
| "Static shot ... The camera stays still as she comes closer ... and walks past it" | ignores it: a track-back |
| "The camera cranes slowly down towards the wide plaza" / "The camera cranes slowly upwards behind her" (continuing a glide or a follow) | ignores it: keeps the previous move |
| "**Crane shot, descending:** ... The camera tilts down and lowers steadily towards the wide plaza" | roughly obeys: a gentle descent |
| "**Crane shot, rising:** ... The camera rises slowly straight upwards behind her and tilts down" | obeys; how far it rises varies by seed |
| "Medium-full shot, low angle: ... walks ... towards the camera ... The camera tracks slowly backwards" (she starts in three-quarter view) | ignores it: she and the camera go sideways |
| "**Tracking shot, low angle:** ... walks straight towards the camera ... The camera moves backwards in front of her" | obeys on some seeds; on others still sideways |
| "(Arc shot ...) The camera slowly arcs to the right around her" | overdoes it: swings round past her or behind her |
| "The camera pulls slowly backwards and upwards, away from her" / "Aerial drone shot pulling away: ... The drone flies slowly backwards and rises higher" (extreme wide, high angle) | ignores it: moves forwards or stays nearly still |
| "**Slow zoom out:** ... The view widens slowly as the camera zooms out" | roughly obeys from a closer view (a modest widening); from an extreme wide high view it tends to stay nearly still |

So: a named film term first turns a move that a plain description leaves undone into one LTX
obeys. A gentle "drifts" is ignored, and so is a still camera with the motion given to the person.
A clip keeps the move of the clip it continues unless the prompt starts with another named move.
A pull-back from an extreme wide high view may not happen with any wording: plan that scene as a
still wide shot, or start the picture closer. A named arc is overdone. Where no take obeys, reword
and make 2 more takes. Do not add fixed pace wording ("The camera moves at her pace, ..."): it does
not even out speeds between clips and can stop a named move (a crane) from happening; the seed and
the clip before set the speed more.

## 4. Takes

LTX does not do equally well on every seed of the same prompt. Make **2 or 3 takes of each shot**,
all seeds in one `generate run`: each run unloads the models before its first job, so a run of one
take costs about 363-380 GPU s. Takes of one prompt back to back reuse ComfyUI's cached text
encoding: about 154 GPU s instead of 224. Another seed is another take in `takes/<shot>/`; the shot's
`seed:` stays as it is. One bad take says nothing against the method. With several `--shot`, every
`--seed` applies to every shot; a seed whose request already has a take is skipped at no cost (the
run prints `cached`), so adding a third seed to a run makes only the new takes.

What to expect with no guide:

- Every take keeps its starting picture (drawn or LTX's last frame) as frame 0, also where the place
  differs from the sheet's place panel.
- About 1 shot in 3 needs a reworded prompt because neither of 2 takes obeys the camera, and in
  about 1 shot in 3 only one of 2 takes is usable.
- About 1 take in 7 has a defect: a hard cut to another place and face, a one-frame white flash, an
  object flying through, a misty smear, a grey patch, the sheet drawn as the picture (its panels side
  by side in the frame). Second people, extra limbs, warped hands or feet and text are rare.
- From a repainted starting picture, a take can cut to another place after frame 0 and turn the
  sheet's back-view panel into a second person.

**Judge a take** from its contact sheet (`takes/<shot>/<N>.contact.png`, a row of stills with the
QA lines) and vidgen's QA: `opening match` (SSIM of frame 0 against the starting picture; a warning
under 0.7), `abrupt change at ...` (a cut inside the clip; on a continuation take it names the
frame and whether it is at the join, the first new frame, or after it), and the flicker, frozen and
black checks. QA can miss a short cut-away that returns to the same view: look at the contact
sheet. Reference numbers (mean absolute RGB difference, 0-255): frame 0 against a held starting
picture 2-7; a cut about 73 against about 4 between neighbouring frames; a flash, a level jump such
as 79 -> 208 -> 83. Also look at the **last** frame before you continue from a take: the subject
must be in frame and sharp; do not continue from a take that ends with the subject leaving the frame.

## 5. Chains and the join

`first_frame: last_of:<shot>` starts a clip from the take that shot shows; pick that take first.
With `continue_frames: 9` the clip starts from that take's last 9 frames, otherwise from its last
frame. With no guide, LTX's own last frame holds: a chained clip opens on it with no cut. With
`continue_frames: N` the take is N - 1 frames longer (105 for 4 s; at most 121 frames, so 17
frames allow at most 4 s) and needs `place: false`. A beat longer than 5 s is split by vidgen into
`<beat>_p1`, `_p2` ... each starting from the part before; make them in order (a run never pays for
a clip and the clip it starts from in one pass). So each link of a chain is its own run and pays the
model loading again: about 350-390 GPU s for its first take instead of 154-252 s.

### 5.1 Nine frames or one picture

**Continue from the last 9 frames (`continue_frames: 9`) where the move goes on**; continue from one
picture where the camera move must change, and where the first clip ends nearly still (last-second
camera under about 0.3 px/frame in `generate takes`) or with the subject very close to the lens: a
9-frame continuation of such a clip tends to cut away to another place at the join.

| | one picture | 9 frames (`continue_frames: 9`) |
|---|---|---|
| camera speed over the first 6 frames after the join | 1.3-8x the speed before it | usually 0.83-0.91x |
| speed later in the clip | speeds up on its own after 1-2 s | usually keeps the previous clip's speed for all 4 s |
| a new camera move in the prompt | obeyed when the prompt starts with it ("Crane shot, rising") | ignored: keeps the previous move |
| the first new frame | a burst of motion | a small pop in most takes |
| bad takes | | about 1 take in 8 cuts to another place at the pop; most do after a nearly still clip |
| GPU time, after the session's first job | about 150 s | about 159 s (+6 %) |

A 9-frame continuation can also reinterpret the move at a link: a track backwards in front of her
becomes a sideways track in profile, 2-4x faster. The links after it keep the new move and speed
(their joins meet at 0.9-1.1x). Write the next link's prompt for the move the clip now has.

17 frames (`continue_frames: 17`) keep the speed about as well as 9 (0.90-1.01x) and cost +12-17 %
GPU time.
Make 2-3 seeds either way. **Where the move changes** (follow, then crane), continue from one picture
and pick the first clip by its **last-second speed**: a first clip that ends nearly still gives the
worst join.

**Speed numbers.** `vidgen generate takes` prints, under each take:

```
    speed: first second diff 4.07, camera 0.90 px/frame; last second diff 3.52, camera 0.87; step into frame 9: 5.3 (median 3.5)
    join: against shot walk1 take 1 (last second diff 3.89, camera 0.83): diff 0.18 apart (1.05x), camera 0.08 apart (1.09x)
```

`diff` is the mean frame-to-frame change (0-255); `camera` is vidgen's estimate of the background's
motion (a block motion of the left and right thirds), in px/frame. The first second starts at the
step into the first new frame (frame 9 of a 9-frame continuation); `step into frame 9` is the pop
to look for. vidgen measures each take once and keeps the numbers in its record. Pick the pair whose
numbers meet and look at the stills; vidgen picks nothing.

**The cut of a 9-frame join**: the continuing clip's frames 0-8 repeat the previous clip's last 9
(re-encoded by the VAE). The cut goes at the **start** of that overlap: the previous clip plays its
frames 0-88, the continuing clip from its frame 1 (frame 0 is the copy of frame 88). Write
`continues: true` on the continuing clip; vidgen reads the frames from the take's record and sets
both trims (`[0, 3.708333]` and `[0.041667, 4.375]`; 17 frames: `[0, 3.375]` and
`[0.041667, 4.708333]`) and `match_previous: {follow: true, seconds: 2}` unless the clip has its own.
The scenes' `duration:` stay written (9 frames: 3.708333 and 4.333333; 17 frames: 3.375 and
4.666667):

```
  - {id: walk1, type: video_clip, duration: 3.708333,
     params: {path: takes/walk1/1.mp4, region: bleed, fit: cover, fade: false, mute: true}}
  - {id: walk2, type: video_clip, duration: 4.333333,
     params: {path: takes/walk2/2.mp4, region: bleed, fit: cover, fade: false, mute: true, continues: true}}
```

Cutting at the end of the overlap instead (the previous clip whole, the continuing one from frame 9)
joins two drawings of one moment and shows a jump. `match_previous` then measures the previous
clip's frame 88 against the continuing clip's frame 1 (the copy of frame 89): one ordinary frame
step apart.

**Brightness at a 9-frame join.** The frames at the cut match, but the continuing clip darkens **by
itself** just after its 9 given frames: about 10 % in 6 frames, then a little back.
`match_previous: true` corrects only the small VAE step at the cut and cannot reach it; `seconds:`,
`hold:` and `dissolve:` cannot either. `match_previous: {follow: true, seconds: 2}` (what
`continues: true` sets) takes the level smoothly from the previous clip's to the continuing clip's
own at 2 s, whatever its frames do in between, and the brightness change no longer shows. A
one-picture join darkens too, at once (about 7 % in 3 frames).

### 5.2 The join

- **A chain of 5 clips of 9-frame joins holds**: the same person and place, joins with no visible
  step, no loss of sharpness from link to link (each link re-encodes the given frames, which costs
  little). The risk is a link that reinterprets the move (5.1), not the length. Details such as the
  hair colour or the bag can change once at a link and then stay. Start every scene from its own
  drawn picture.
- **Frame 0 of a one-picture continuation is a copy** of the previous last frame: drop it with `trim:`
  from 0.041667 s, so 3 clips of 97 frames cover exactly 288 frames (12.00 s).
- **A 9-frame join** (5.1): `continues: true` on the continuing clip. `vidgen validate` refuses a written `trim:` or a
  `duration` of the scene before that disagrees with the join, and a take whose record names no
  `continue_frames`. A written `trim:` may cut the outer ends (the previous clip's start, the
  continuing clip's end). Films with written trims and no `continues:` play as written. At a
  `continues: true` join `match_previous` always applies: a fast camera move alone makes the two
  frames differ more than the "is it a continuation" test of a plain `match_previous` allows.
- **`match_previous: true`** gives the clip's first frame the brightness and colour of the previous
  clip's last frame and eases the correction out over 1 s. `match_previous: {dissolve: 3}` also mixes
  the first 3 frames with the previous last frame; joins rarely need it.
- **What a one-picture join shows**: position, pose, size and the place continue, and with
  `match_previous: true` the brightness matches within a fraction of a level. What remains is a
  **speed step** when the first clip ends nearly still and the second moves at once. A dissolve does
  not fix it; the 9-frame continuation (5.1) does.

**When a join fails** (every take cuts away, or the move is wrong), in this order:

1. **More seeds**: `generate run --pay --shot ID --seed 11` (the seeds already made are skipped).
   Rewording does not help a 9-frame continuation: it keeps the previous move.
2. **Continue from one picture**: remove `continue_frames:` from the shot, `generate inputs --shot
   ID`, new takes. In `film.yaml` the first clip plays whole (`duration: 4.0`, `trim: [0, 4]`) and
   the continuing clip has `duration: 4.0`, `trim: [0.041667, 4.041667]`, `match_previous: true`
   instead of `continues: true`.
3. **Another take of the first clip**: one that ends moving, with the subject in frame at mid
   distance; pick it (`generate pick`), cut the inputs again and make the continuation again.
4. **A plain cut**: the first clip plays whole (`trim: [0, 4]`) and the continuing take plays from
   after its cut-away (`trim: [START, END]`, its `duration:` = END - START, no `continues:`, no
   `match_previous:`).

`continues: true` sets only the trims of a 9-frame join; for 2-4 write the trims and durations by hand.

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
ready one 10-20 s. After an error, run it again: it goes on where it stopped (a new session may need
two or three runs). It never stops a session. `vidgen remote` refuses to run when the VM's vidgen
differs from this checkout (also after uncommitted edits) and prints the `--vidgen-only` command.

The flags on an L4 (22.5 GB usable): with ComfyUI's dynamic VRAM, or with `--reserve-vram 8`, a
sheet clip runs out of memory; with `--reserve-vram 10` it peaks at 19.2 GB. A shot with a sheet
needs `--no-comfy-compiler` (ComfyUI's `--disable-comfy-compiler`): with the model compiler on, the
routing node (`LTX Multi IC-LoRA`) never finishes its first step, so vidgen refuses such a shot
before sending it. A G4 (`--gpu G4`, about 11.2 units an hour: set `units_per_hour: 11.2`) needs
`--no-comfy-compiler` but none of the VRAM flags; the timings here are all L4.

### 6.2 Safety rules

- **Never restart the video server while it works.** Re-running `setup_session.py` with other flags
  restarts a running ComfyUI, and its job is lost. Never create, stop or restart a session the user
  did not ask for.
- **Keep the L4 alive** between experiments: Colab can end an L4 session that is used only over SSH.
  `python tools/colab/keepalive.py ltx --hours 8` (one tiny `colab exec` every 7 min, skipped when
  another `colab` call was recent; SSH calls, such as a `vidgen remote` run, do not count; never
  creates or stops a session; stops by itself when the session is gone).
- After a session vanished, an SSH retry can create a new CPU session of the same name: check
  `colab sessions` shows the GPU before you trust the name again. The VM's disk goes with the
  session; `vidgen remote` brings each run's takes back as it ends, also a failed one's.
- Run one `vidgen remote` at a time per project.

### 6.3 One model at a time

Batch the work of one model, then unload it; never interleave image and video jobs. vidgen does the
unloading on the server it uses (port 8188): `generate subjects` unloads after its batch, and
`generate run --pay` posts `/free` before its first job. After a clip ComfyUI can still hold 3-10 GB,
after a batch of panels about 7.5 GB (Z-Image); `/free` brings it under 1 GB.

The L4 flags slow image models down: Z-Image-Turbo takes about 27 s a panel on 8188 and 11 s on a
second ComfyUI with default flags (peak 18.3 GB). `setup_session.py` does not make such a second
ComfyUI and vidgen does not use one; if you run one (for example on port 8189), it shares the card,
so it must hold no models when a video job starts.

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
`hashu786/comfyui-hrnodes` `1f91974824c7e4e190d59aae9b38cd9cdd39a590` (`LTXMultiICLoRA`). Known to
work on: Python 3.13, torch 2.14.1+cu130, CUDA 13.0, L4 23 GB, 52 GB RAM, 236 GB disk.

The job vidgen sends (`src/vidgen/videogen/ltx_graph.py`): the distilled-1.1 Q5_K_M GGUF, Gemma fp8
+ connectors on the CPU, 8 steps, cfg 1, sampler `euler_ancestral_cfg_pp`, negative "pc game, console
game, video game, cartoon, childish, ugly", tiled decode, h264 at crf 16, no audio. With no guide,
the Ingredients IC-LoRA alone (strength 1.0) reads the sheet; the first frame goes in at strength 1.0.

### 6.5 Stop

Stop the keepalive too. Stop an L4 kept between experiments when the user says so; stop any other
GPU when the work is done. An idle session still bills.

```bash
colab stop -s ltx          # "Session terminated."
colab sessions             # "No active sessions found on server."
colab usage                # 0.00/hr when nothing runs
```

## 7. Costs and timings (L4)

Compute units = GPU seconds x the rate / 3600 (an L4: 1.94 units an hour, vidgen's default for
`videogen.comfyui.units_per_hour`; `colab usage` shows the current rate).

| item | GPU time or wall time |
|---|---|
| session start | 8 s-3 min, plus about 3 min per HTTP 503 try |
| `setup_session.py`, new / ready session / `--vidgen-only` | about 6 min / 10-20 s / 36-45 s |
| panel (Z-Image-Turbo, 1440x768, 8 steps) on 8188 | about 106 s for the first (load), 27 s each after |
| drawn starting picture (1536x896 -> 768x448) on 8188, one `generate inputs` run | about 88 s for the first (load), then about 27 s for each shot's first seed and 18 s for each further seed; about 14 s on a default-flag ComfyUI |
| restyled first frame (Qwen-Image-Edit, with the load) | 112 s |
| no-guide clip, 97 frames 768x448, a session's first job | about 390 s GPU, about 7 min 20 s door to door; peak 13.3 GB |
| the same, later jobs | 224-252 s GPU, about 4 min; peak 13.6 GB |
| the same, after a take with the same prompt | about 154 s GPU |
| a film like the example (60 s, 15 clips): about 34 video jobs + 27 drawn pictures (9 shots, 3 seeds) | about 6 700 + 570 GPU s; about 2 hours |
| guide, no sheet, 97 frames | about 120-240 s GPU |
| depth guide + sheet clip, 97 frames | 428-514 s GPU, 7.5-9 min door to door |
| sheet clip, 97 frames, peak VRAM | 19.2 GB (about 26 s a sampling step, the text step on the CPU about 150 s) |
| `generate inputs --guide`, one 4 s 3D shot, software WebGL | about 50 s, no GPU job |

`vidgen generate plan` shows the GPU time per shot; each take records its GPU seconds and units
(`videogen.comfyui.units_per_hour`).

**Disk.** Every clip is kept twice: as made, in `assets/generated_video/<hash>.mp4`, and as a take,
in `takes/<shot>/<N>.mp4` (with its `.json` record and contact sheet). Deleting a rejected take
frees only its copy. After `generate pick` you can delete rejected takes (with their `.json` and
`.contact.png`) and the `assets/generated_video/` files; keep the picked takes and their records
(`continues: true` reads them) and `takes/picks.json`. A picked take stays `cached` (a run copies it
back to `assets/generated_video/`). A seed with neither file left is no longer `cached`: a run of it
asks the video server for that job again. `build/` holds the cut inputs
(`generate inputs` makes them again) and the render cache; `starts/` the drawn pictures (keep the
picked seed's) and `sheets/` the panels.

## 8. The guided method (exact layout or camera path)

A guide makes LTX follow a control video frame by frame. Use it when an orbit, a crane or where
things stand must be exact, and accept that the place follows the guide.

**Blockout + depth.** A plain `type: 3d` scene of primitives (boxes as buildings, cylinders as
lamps, flat colours, no textures or labels) with `guide_passes: depth` and a `depth_range:`; the shot
has `guide: depth`, `first_frame: none` (a starting picture fights the guide, section 1) and a
sheet. The look comes from the sheet and the prompt.

```bash
VIDGEN_WEBGL=swiftshader vidgen remote ltx generate inputs . --guide      # look at build/videogen/<shot>/guide.depth.mp4
vidgen remote ltx generate run . --pay --shot ID                          # about 438 s GPU, 8 min door to door
```

Render with `VIDGEN_WEBGL=swiftshader` on the L4: its GPU WebGL leaves black holes in some renders (a
scene rendered with one backend is drawn again with the other). What the guide costs:

- **The place follows the boxes**: a sheet's tall-tower street becomes whatever the blockout is (a
  concrete plaza with a footbridge). Outlines come from the primitives (bar wings stay straight;
  ships take the sheet's look and the blockout's proportions), surfaces and colour from the sheet.
- **Beyond `depth_range` reads as open sky** (linear depth, clamped at the far end): on a street,
  `[2, 40]` turns half the street into sky, `[2, 120]` keeps buildings on both sides, `[3, 80]` ends
  the street at a rooftop-like horizon. A very wide range costs contrast near the figure: with
  `[3, 260]` a stand-in nearly vanishes into the floor.
- **Every bump is painted**: `standin`'s facing marker (its nose) becomes a pale arm-like shape beside
  the shoulder once the camera circles. Build a plain capsule instead: a `group` with a `cylinder`
  body (0.45 x 1.3 x 0.4) and a `sphere` at each end (0.45 x 0.4 x 0.4, at y ±0.65).
- **A built figure over-controls the person**: swinging limbs (timed `object_rotate`) freeze the legs
  in a wide split (a glide); the plain capsule gives a real stepping cycle.
- `camera_orbit: her` with `run_time:` circles a moving figure in one action. A beat action's `at`
  counts only the beat's spoken words, not its `pause:`, so keyframes cannot be timed inside a silent
  beat's pause.
- Chained guided clips (`last_of:`) open without a cut (an opening match of about 0.99: LTX's own
  frame agrees with the guide).

**Restyling a render** (`guide: canny | final | depth`, `vidgen guide outputs`, "Real footage from a
web scene"): for keeping a render's layout and lighting when the render already looks right.
`final` keeps the parts and the lighting best and follows the camera from frame 0, but keeps some
of the render's look; `depth` invents surfaces where the render has texture; `canny` invents the most
and can lag the camera by up to 2 s. On a space scene, prefer `depth` to `final`.
`canny: {low: 92, high: 200, glint: 150}` drops edges in bright areas (a sun glint LTX paints as
surf). For a horizon over the sea, canny holds it level where a 1 / z depth guide rolls it 15-30°.

**`first_frame: restyled`**: `generate inputs --guide` renders the scene and Qwen-Image-Edit-2511
repaints its first frame into `build/videogen/<shot>/first_frame.restyled.png`, with
`first_frame_prompt:` as the edit instruction (name the CG pattern to replace and say what must not
move). It works on a no-guide shot too (the render is for the picture only). Check `overlay.png`
(the picture over the guide's first frame): Qwen can keep the figure exactly on the capsule but move
the buildings back, lower the horizon or leave things out, which the overlay does not make obvious.
With no guide that does not matter; with a guide it makes LTX drop the picture.

**Up to 10 s in one clip: `fps: 12`** (guided or not): vidgen generates at 12 fps (2, 4, 6, 8 or 10
s) and doubles to 24 fps with RIFE 4.26 in the same job (n frames become 2n - 1). An 8 s clip is 97
frames, the GPU time of a 4 s clip at 24 fps; the interpolation takes 3-4 s and about 550 MiB. A
sudden step is spread over 2 frames: keep `fps: 24` for fast motion with fine detail.

## 9. What vidgen does not do

- A no-guide film is two files: the take numbers in `film.yaml`, and the trims of one-picture
  continuations and of clips cut short, are written by hand after `generate pick` (`continues: true`
  sets only the trims of a 9-frame join; a `video_clip` that names a shot is open work).
- A subject's `seed:` covers all its views: panels that need different seeds are separate subjects.
- A picture of yours cannot be one panel among subjects unchanged (a view from `image:` is repainted
  by Qwen-Image-Edit); supply the whole sheet as `sheet:` + `sheet_prompt:` instead.
- No 2x upscale: the spatial upscaler (`ltx-2.3-spatial-upscaler-x2-1.1`) is not installed or used;
  it gives a modest gain on wide shots and changes faces (open work in `tasklist.md`).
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
| a continuing clip ignores its new camera move | `continue_frames: 9` keeps the previous move | continue from one picture (section 5.1) |
| every take of a 9-frame continuation cuts away at the join | the first clip ends nearly still, or with the subject very close to the lens | "When a join fails" (section 5.2) |
| a chain's link changes the move and the speed | the link reinterpreted the move (section 5.1) | keep it and write the next links for the new move, or more seeds of that link |
| `vidgen remote` refuses: the VM's vidgen differs | this checkout changed | `setup_session.py NAME --vidgen-only` |
| a retry made a new session, or a running session is gone | `colab ssh --proxy-mode` creates a missing one; Colab ended it | `colab sessions`; keepalive; `setup_session.py ltx` makes a new one |
| out of memory in the first sampling steps | dynamic VRAM, or another model still loaded | `--reserve-vram 10`; nothing loaded on a second ComfyUI |
| a sheet shot is refused before sending | ComfyUI's model compiler is on | `setup_session.py NAME --no-comfy-compiler` |
