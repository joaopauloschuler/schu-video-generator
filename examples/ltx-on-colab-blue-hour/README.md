# Blue Hour: a 58 s film of LTX-2.3 shots with no guide

A woman walks through a futuristic city at dusk and watches the lights come on at blue hour.
9 scenes, 15 clips of 4 s made by LTX-2.3 (`ltx-2.3-union-control`) from a starting picture and a
stylesheet, with no guide; 768x448, 24 fps, plain cuts between scenes, a synthesized score. Text only:
the pictures, panels and takes are made by the commands below. Why each step is done this way:
[the LTX cookbook](../../docs/COOKBOOK-LTX-ON-COLAB.md) (sections 1-5).

| file | what |
|---|---|
| `video.yaml` | the shots: four subjects (the stylesheet's panels, drawn from text), one `text_card` scene per film scene, one beat per clip. Never rendered. |
| `film.yaml` | the cut: one `video_clip` per clip, trims, `match_previous`, the title, the fade in and out, the music |
| `assets/music/dusk_city.yaml` | the score, played by vidgen's synthesizer |

## Commands (from this folder; a Colab L4 session `ltx` set up as in the cookbook, section 6)

```
vidgen validate . && vidgen generate plan .      # every shot is blocked, each with the command that unblocks it
vidgen remote ltx generate subjects .            # the 4 sheet panels (Z-Image-Turbo, text alone)
vidgen generate subjects . --approve-all         # after looking at sheets/*/contact.png; another seed: change the subject's seed:
vidgen remote ltx generate inputs . --shot s1_c1 --seed 29 --seed 11 --seed 47   # starting pictures to compare
#   look at starts/s1_c1/*.png, set first_frame_seed: to the best; the same for s2_c1 ... s9_c1
vidgen remote ltx generate run . --pay --shot s1_c1 --seed 42 --seed 7           # 2-3 takes, one run
vidgen generate takes . --shot s1_c1             # look at every take (its contact picture), then
vidgen generate pick . --shot s1_c1 --take N
vidgen remote ltx generate inputs . --shot s1_c2 # the picked take's last frame, cut on the VM
vidgen remote ltx generate run . --pay --shot s1_c2 --seed 42 --seed 7           # then takes, pick
vidgen render film.yaml                          # after editing the take numbers in film.yaml
```

Queue the takes of one prompt back to back (the second reuses the text encoding: about 154 GPU s
instead of 224). A re-run gives different clips from the measured ones: every shot needs its takes
looked at (cuts inside the clip, flashes, objects that appear, a camera move ignored). Reword a
prompt where no take obeys the camera, as the measured run did for four clips (their reworded
prompts are the ones in `video.yaml`).

`film.yaml` plays `takes/<shot>/<N>.mp4` with `N` = 1 for every clip: edit each `N` to the take
you picked (`vidgen generate takes . --shot ID` lists them). Each scene's second clip drops its
frame 0 (`trim:` from 0.041667 s) and has `match_previous: true`; s3_c2 and s5_c1 are cut to
3.5 s, s6_c2 to 3 s, where the measured clips went soft or dark.

The second clips here continue from one picture, as measured; their speed changes at the join. For a
second clip whose move goes on, `continue_frames: 9` keeps the first clip's speed (cookbook, section 5.1).

## The measured run

34 video jobs (2 seeds a clip, 4 for the four reworded clips), 6,689 GPU s, about 4.3 compute
units on an L4, about 2 hours; 31 starting pictures, 518 GPU s. The measurements came from stills and
frame numbers; the owner watched the finished film and judged it usable but not perfect; which
flaws show in motion is not recorded.

| scene | starting picture seed | clip 1 take seed | clip 2 take seed |
|---|---|---|---|
| s1 | 29 | 42 | 2024 |
| s2 | 47 | 7 | |
| s3 | not measured | not measured | not measured |
| s4 | 89 | 7 | 11 |
| s5 | 89 | 42 | |
| s6 | 73 | 2024 | 7 |
| s7 | 89 | 42 | 42 |
| s8 | 73 | 7 | |
| s9 | 29 | 7 | 7 |

Not measured in this form:

- **The sheet's top-left panel** (`woman`, the woman walking across a plaza). The measured sheet's
  panel was a picture made outside vidgen; the other three panels (`woman_back`, `woman_face`,
  `street`) are the measured ones' words and seeds, and the sheet prompt is the measured one.
- **Scene s3.** The film reused two clips of an earlier 12 s chain (cookbook section 5); here
  it is two shots like the others with those clips' prompts (seeds 42 and 7 there), and its
  starting picture's words and seed 61 were written for this example.
