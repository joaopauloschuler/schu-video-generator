# Blue Hour: a 60 s film of LTX-2.3 shots with no guide

A woman walks through a futuristic city at dusk and watches the lights come on at blue hour.
9 scenes, 15 clips of 4 s made by LTX-2.3 (`ltx-2.3-union-control`) from a starting picture and a
stylesheet, with no guide, cut to 59.63 s; 768x448, 24 fps, plain cuts between scenes, a synthesized
score. Text only:
the pictures, panels and takes are made by the commands below. Why each step is done this way:
[the LTX cookbook](../../docs/COOKBOOK-LTX-ON-COLAB.md) (sections 1-5).

| file | what |
|---|---|
| `video.yaml` | the shots: four subjects (the stylesheet's panels, drawn from text), one `text_card` scene per film scene, one beat per clip. Never rendered. |
| `film.yaml` | the cut: one `video_clip` per clip, `continues: true` at the 9-frame joins, trims and `match_previous` at the one-picture joins, the title, the fade in and out, the music |
| `assets/music/dusk_city.yaml` | the score, played by vidgen's synthesizer |

## Commands (from this folder; a Colab L4 session `ltx` set up as in the cookbook, section 6)

```
vidgen validate . && vidgen generate plan .      # every shot is blocked, each with the command that unblocks it
vidgen remote ltx generate subjects .            # the 4 sheet panels (Z-Image-Turbo, text alone)
vidgen generate subjects . --approve-all         # after looking at sheets/*/contact.png; another seed: change the subject's seed:
vidgen remote ltx generate inputs . --shot s1_c1 --shot s2_c1 --shot s3_c1 --shot s4_c1 --shot s5_c1 \
  --shot s6_c1 --shot s7_c1 --shot s8_c1 --shot s9_c1 --seed 29 --seed 11 --seed 47   # starting pictures to compare
#   every seed for every shot, one model load; look at starts/<shot>/*.png, set each first_frame_seed: to the best
vidgen remote ltx generate run . --pay --shot s1_c1 --seed 42 --seed 7           # 2-3 takes, one run
vidgen generate takes . --shot s1_c1             # look at every take (its contact picture), then
vidgen generate pick . --shot s1_c1 --take N
vidgen remote ltx generate inputs . --shot s3_c2 # the picked take's last 9 frames (s1_c2, s4_c2: its last frame), cut on the VM
vidgen remote ltx generate run . --pay --shot s3_c2 --seed 42 --seed 7           # then takes, pick
vidgen validate film.yaml && vidgen render film.yaml   # after editing the take numbers in film.yaml
```

Queue the takes of one prompt back to back (the second reuses the text encoding: about 154 GPU s
instead of 224). Every run gives different clips: look at every shot's takes (cuts inside the clip,
flashes, objects that appear, a camera move ignored), and reword a prompt where no take obeys the
camera. The `first_frame_seed:` values in `video.yaml` are the example author's picks from its own
draw; replace each with the best seed of yours. In a run with several `--shot` every `--seed` applies
to every shot, and a seed whose take already exists is skipped at no cost. Pick the first clip's take
(`generate pick`) before cutting its continuation's inputs: a `last_of:` shot whose source has several
takes and no pick is blocked.

`film.yaml` plays `takes/<shot>/<N>.mp4` with `N` = 1 for every clip: edit each `N` to the take
you picked (`vidgen generate takes . --shot ID` lists them). Until the takes exist, `vidgen validate
film.yaml` reports `file not found` for each clip.

Second clips of a scene:
- **s3, s6, s7** continue the first clip's last 9 frames (`continue_frames: 9` in `video.yaml`),
  so the camera keeps its speed across the join. In `film.yaml` the continuing clip has
  `continues: true` and no `trim:`: vidgen reads the frames from the take's record and sets both
  trims (the first clip plays 3.708333 s, the second 4.333333 s from its frame 1) and
  `match_previous: {follow: true, seconds: 2}` (cookbook, section 5.1).
- **s1, s4, s9** continue from one picture: the second clips of s1 and s4 change the camera move
  (crane down, crane up), which a 9-frame continuation does not do, and s9's first clip is a nearly
  still high wide view, whose 9-frame continuation tends to cut away. The second clip drops its
  frame 0 (`trim:` from 0.041667 s) and has `match_previous: true` (cookbook, section 5.2).
- s9 is planned as a still high wide view: LTX tends not to pull back from an extreme wide high
  view, whatever the wording.

When every take of s6_c2 cuts away at the join, make it a one-picture continuation: remove
`continue_frames: 9` from s6_c2 in `video.yaml`, cut its input again (`generate inputs . --shot
s6_c2`), make new takes, and in `film.yaml` give s6_c1 `duration: 4.0` and `trim: [0, 4]` and s6_c2
`duration: 4.0`, `trim: [0.041667, 4.041667]`, `match_previous: true` instead of `continues: true`.
The other ways out are in the cookbook, section 5.2 ("When a join fails").

s5_c1 is cut to 3.5 s (cut a clip short where its picked take goes soft or dark).

## Cost

About 34 video jobs (2 seeds a clip, 2 more where a prompt is reworded): about 6 700 GPU s, about
4 compute units on an L4, about 2 hours; 27 starting pictures (9 shots, 3 seeds), about 570 GPU s
in one run.
