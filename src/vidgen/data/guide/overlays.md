<!-- topic: overlays (also: transitions, transition, carry, continuity, captions, lyrics, picture_in_picture, side_picture, side_notes, cutaways, b-roll) -->
## Overlays, transitions and continuity

**Overlays** draw on top of every scene and stay fixed through camera moves:

```yaml
overlays:
  - {type: progress_bar, exclude: [intro]}
  - {type: chapter_indicator, total: true, reserve: true}
  - {type: lower_third, scene: intro, at: 1.0, name: "Ada Lovelace", title: "Mathematician"}
  - {type: watermark, icon: brain-circuit, corner: bottom_right, opacity: 0.4}
scenes:
  - id: intro
    type: title
    params: {title: "Engines that think"}
    beats: [{text: "Ada Lovelace saw it first: machines could do more than count."}]
  - id: part1
    type: chapter
    params: {number: 1, title: "The engine"}
    duration: 3.5
  - id: body
    type: text_card
    params: {text: "Cards in, numbers out"}
    beats: [{text: "The engine read its program from punched cards."}]
```

- `progress_bar` and `chapter_indicator` for videos over 2 minutes with chapters.
- `lower_third` once, when a person or place first appears (5 s).
- `watermark` small and faint, or not at all.
- `captions` for social and muted viewing (`vidgen guide social`). `stay: 0.3` takes each caption away
  0.3 s after its last word (else it waits for the next one), so it does not cover a pause; `skip: [hook]`
  gives those beats (by id) no caption, for words the picture shows itself. The SRT keeps them.
- `lyrics` when the music is a song: `{type: lyrics, file: assets/music/song.lrc}` shows each line
  (`[mm:ss.xx] text`, times from the start of the song) as it is sung, above the captions. It needs
  `music: {source: assets/music/song.mp3, loop: false}`, one cue; hide it on a scene with `exclude`.
  `style: karaoke` lights each word as it is sung. Write each word's start before it and the end
  after the last: `[00:12.50]<00:12.50>Little <00:13.20>star<00:14.10>`; words without a time are
  estimated.
- `picture_in_picture` for a presenter's face or a sign-language interpreter over the scenes:
  `{type: picture_in_picture, clips: {intro: assets/face_intro.mp4}}`, one clip per scene id, as long
  as its scene (`duration` in `build/final/timings/intro.json` after a render). It is muted,
  starts with the scene and sits above the captions; `corner`, `size`, `shape: rounded` (with
  `aspect`), `after: hold` (keep the last frame of a clip that is too short).
- `side_picture` for a still picture beside a scene (a portrait beside `bullets`, a product beside a
  `stat`): `overlays: {photo: {type: side_picture, image: assets/ada.jpg, side: right, width: 0.38,
  caption: "Portrait, 1840"}}` on the scene. The scene is laid out in the room left; in 9:16 the picture
  is a band at the top (`fit: contain` when it cuts a head). Not on `stage` or `card`; with a host set
  `host: false` or a smaller `width` when the content gets narrow. A `picture_in_picture` on the same scene
  needs the other side (`side: left`).
- `side_notes` for up to six short takeaways beside a scene (three points beside a `bar_chart`), one per
  beat: `overlays: {takeaways: {type: side_notes, heading: Remember, notes: ["Cost grows fast",
  {text: "Medium is enough", icon: check, at: "@medium"}]}}` on the scene. Without `at`, note 2 appears at
  beat 2, so give the scene a beat per note. A few words each; `side`, `width` and the 9:16 band as
  `side_picture`, on the other side from one (9:16 has room for only one). Not beside `bullets`, which already is a list.
- `cutaways` for B-roll: a photo or muted clip over the whole frame when the narration names it, then back to the
  scene, which ran on. On that scene: `overlays: {broll: {type: cutaways, items: [{path: assets/drought.jpg,
  at: "@drought", seconds: 2.2, focus: [0.5, 0.3], caption: "Minas Gerais, 2021"}, {path: assets/port.mp4,
  at: prices_b2, until: "@doubled", start: 4}]}}`. 2–4 s each, one at a time; captions stay on top. Not while the scene
  reveals something (lint `cutaway_hides`).
- `hud` on a scene where the story is seen through an implant or a visor (`at`, `duration`,
  `alert`, `lines`, `heart`, `scan`), not as decoration. Its alert and lines move to a free
  corner by themselves, off the faces; in a close-up use `compact: true` (lint `overlay_face`).
Lint's `overlay_overlap` reports an overlay over scene text: give it `reserve: true` or move it.

**Transitions** (`transition:` per scene = the way into it, or video-wide). Default: cuts (every
scene fades out by itself), which is right most of the time. `crossfade` (0.5 s) for a calm
flow, `fade_color` into `chapter` cards to mark a new section, `push` / `wipe` sparingly (one
style per video), `iris_out` / `iris_in` in cartoons (`vidgen guide cartoons`). Transitions
never cover narration.

```yaml
transition: crossfade
scenes:
  - id: intro
    type: title
    params: {title: "Results"}
    beats: [{text: "Here is what we found."}]
  - id: part2
    type: chapter
    params: {number: 2, title: "Results", icon: chart-column}
    transition: {type: fade_color, color: surface}
    duration: 3.5
  - id: big
    type: stat
    transition: cut
    carry: [icon]
    params: {value: 3.2, suffix: "x", label: "faster", icon: chart-column}
    beats: [{text: "Everything got three times faster."}]
```

**Continuity** (`carry:`): a match cut that moves an element of the scene before into this
scene (the chapter's icon into the stat's icon, `"title -> heading"`). Use it with a `cut`,
once or twice per video, where the two scenes are about the same thing.

