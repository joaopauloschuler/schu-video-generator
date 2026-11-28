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
instead of 224). Every run gives different clips: look at every shot's takes (cuts inside the clip,
flashes, objects that appear, a camera move ignored), and reword a prompt where no take obeys the
camera. The starting pictures' seeds are set in `video.yaml` (`first_frame_seed:`).

`film.yaml` plays `takes/<shot>/<N>.mp4` with `N` = 1 for every clip: edit each `N` to the take
you picked (`vidgen generate takes . --shot ID` lists them). Each scene's second clip continues from
one picture: it drops its frame 0 (`trim:` from 0.041667 s) and has `match_previous: true`; s3_c2
and s5_c1 are cut to 3.5 s, s6_c2 to 3 s (cut a clip short where its picked take goes soft or dark). A one-picture join
changes speed at the cut; for a second clip whose move goes on, `continue_frames: 9` with
`continues: true` in `film.yaml` keeps the first clip's speed (cookbook, section 5.1).

## Cost

About 34 video jobs (2 seeds a clip, 2 more where a prompt is reworded): about 6 700 GPU s, about
4 compute units on an L4, about 2 hours; 31 starting pictures, about 500 GPU s.
