# Blue Hour: a 60 s film of LTX-2.3 shots with no guide

A woman walks through a futuristic city at dusk and watches the lights come on at blue hour.
9 scenes, 15 clips of 4 s made by LTX-2.3 (`ltx-2.3-union-control`) from a starting picture and a
stylesheet, with no guide, cut to 59.67 s; 768x448, 24 fps, plain cuts between scenes, a synthesized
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
vidgen remote ltx generate inputs . --shot s1_c1 --seed 29 --seed 11 --seed 47   # starting pictures to compare
#   look at starts/s1_c1/*.png, set first_frame_seed: to the best; the same for s2_c1 ... s9_c1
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
camera. The starting pictures' seeds are set in `video.yaml` (`first_frame_seed:`).

`film.yaml` plays `takes/<shot>/<N>.mp4` with `N` = 1 for every clip: edit each `N` to the take
you picked (`vidgen generate takes . --shot ID` lists them). Until the takes exist, `vidgen validate
film.yaml` reports `file not found` for each clip.

Second clips of a scene:
- **s3, s6, s7, s9** continue the first clip's last 9 frames (`continue_frames: 9` in `video.yaml`),
  so the camera keeps its speed across the join. In `film.yaml` the continuing clip has
  `continues: true` and no `trim:`: vidgen reads the frames from the take's record and sets both
  trims (the first clip plays 3.708333 s, the second 4.333333 s from its frame 1) and
  `match_previous: {follow: true, seconds: 2}` (cookbook, section 5.1).
- **s1, s4** continue from one picture: their second clip changes the camera move (crane down,
  crane up), and a 9-frame continuation keeps the previous move. The second clip drops its frame 0
  (`trim:` from 0.041667 s) and has `match_previous: true` (cookbook, section 5.2).

s5_c1 is cut to 3.5 s (cut a clip short where its picked take goes soft or dark).

## Cost

About 34 video jobs (2 seeds a clip, 2 more where a prompt is reworded): about 6 700 GPU s, about
4 compute units on an L4, about 2 hours; 31 starting pictures, about 500 GPU s.
