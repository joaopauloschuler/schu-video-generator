<!-- topic: audio (also: sound, sfx, music, voice, voices, pronunciation, readback) -->
## Sound: voices, pronunciation, effects and music

**Voice.** One narrator (`voice: {voice_id: ...}`) for explainers. `voices:` plus a scene's or
beat's `voice:` for interviews and dialogue; label speakers (`label`) so subtitles and captions
can name them (`subtitles: {speakers: name}`). In a story, `subtitles: {sounds: true}` also describes
sounds and music (`[thunder rumbles]`) for viewers without sound; `sound_names` gives your own files words.

**Choosing a voice provider.** ElevenLabs, the default provider (key `ELEVENLABS_API_KEY`), sounds the most
natural, sends the neighbouring beats for smooth intonation and can time every word exactly
(`timestamps: true`, for karaoke captions); it bills characters against a monthly plan. `voice:
{provider: openrouter, model: author/name, voice: ...}` (`OPENROUTER_API_KEY`) reaches many TTS
models with one pay-as-you-go key, most of them far cheaper per character (e.g.
`hexgrad/kokoro-82m`, `mistralai/voxtral-mini-tts-2603`), but with no context between beats, no
word timings (captions use estimates) and no `language_code`: the language follows the text and
the voice. Read `vidgen tts --dry-run`: it names provider, model and voice, prints the price per
character and the estimated cost (or why it is unknown) and `note:` / `problem:` lines — fix them
before a real run. Each beat's line ends with why it is billed; `vidgen tts --max-chars N` (or `narration:
{max_paid_chars: N}`) refuses a run that would bill more, before anything is sent. Then listen to one beat (`vidgen tts --beat ID`, `vidgen readback`) before
voicing the whole video. One provider per video: named `voices:` change `voice` / `instructions`
/ `speed`, not `provider`; try another provider in a variant (it gets its own `audio/<variant>/`).
ElevenLabs takes `voice_id` and `model_id`, Kokoro `voice`, OpenRouter `voice` and `model`: another
provider's key instead of the right one is a config error, beside it a warning.
If the account requires Zero Data Retention, pick a model with a ZDR endpoint (most TTS models
have one; schu-video-generator's error lists them when a model is refused). A real run ends with what
OpenRouter charged, or `cost not reported by openrouter yet (...)` when its cost records lag:
the audio is stored all the same.

**A free local voice: Kokoro.** `voice: {provider: kokoro, voice: af_heart}` runs the open
Kokoro-82M model on the computer itself: no key, no account, nothing to pay, offline after a
one-time download (~330 MB from Hugging Face; `vidgen tts --dry-run` says when it is still to
come). It comes with a plain install on Python 3.10-3.12 (Kokoro has no Python 3.13 release;
there `vidgen tts` says so). This is the voice for your own
projects: re-voicing after every script change costs nothing, and over MCP a real `tts` run needs
no `confirm_cost`. English is its strength (`af_heart` and `af_bella` are the best voices, then
`bf_emma` for British English; males: `am_michael`, `am_fenrir`, `bm_george`), and English beats
get exact word timings for karaoke captions for free. It also speaks Spanish, French, Hindi,
Italian, Brazilian Portuguese (`pf_dora`), Japanese and Mandarin, less well. `lang` follows the
voice's first letter (`p` for `pf_dora`) or the video's `language:`; `vidgen validate` warns about
an unknown voice or one of another language. Compared with ElevenLabs it is flatter and less
expressive, has no context between beats, and is weak on very short lines (give a beat at least
~8 words) — good for drafts, internal videos and your own experiments; suggest ElevenLabs when
the person wants the most natural narration. It runs at about real time on a laptop CPU (~0.7x on
a small cloud CPU): voice a long video once the script is settled.

Give Kokoro lines feeling with `emotion:` on a beat (or as a speaker's default on its voice):
`happy`, `excited`, `sad`, `angry`, `worried`, `scared`, `surprised`, `calm`, `doubtful`,
`sleepy`, `whisper`, `shout`, or a row with changes such as `{like: sad, pitch: -2}`, change the
speed, pitch, loudness and pauses of that line; use it on the lines of a dialogue that carry a feeling, not on every line.
`excited`, `happy`, `angry` and `shout` also speed a line up: with Kokoro keep the voice's `speed` near
0.75–0.8 (`af_heart` at 0.95 read 3.6–4.6 words a second), then check `narration_speed` with
`vidgen lint` on the real audio. A screenplay's `PIP (cross):` sets it for you. A weighted blend `voice: af_heart+af_bella:0.6`
makes an in-between voice. ElevenLabs and OpenRouter speak the same `emotion` by its name: an
audio tag such as `[excited]` before the line on `eleven_v3`, changed voice settings on other
ElevenLabs models, a sentence added to the `instructions` of OpenRouter models that take them
(other OpenRouter models: the audio's speed, pitch and loudness).

```yaml
voice: {provider: kokoro, voice: af_heart}       # speed: 1.0, lang: a, device: cpu (defaults)
voices:
  guest: {voice: am_michael, label: Guest}         # same provider; another voice
```

**Voice effects.** A speaker who is not an ordinary person gets an `effect:` on its voice, for
any provider: `robot` is a flat, metallic monotone (`{use: robot, pitch: -6}` lowers its buzz);
`otherworldly` is deep, many-voiced and in a hall (aliens, spirits, giants); `echo` is a
loudspeaker in a room (a ship's computer); `radio` a phone or a walkie-talkie; also `hall`,
`chorus`, `deep`, `high`, or a list. Pick a distinct base voice too (a deep `am_onyx` under
`otherworldly`), and keep the narrator plain. `echo`, `hall` and `chorus` add a short tail after
the line.

```yaml
voice: {provider: kokoro, voice: bm_fable}         # the narrator, plain
voices:
  ship: {voice: af_nicole, label: Ship, effect: echo}
  stranger: {voice: am_onyx, label: Stranger, effect: otherworldly}
  gate_bot: {voice: am_echo, label: Gate, effect: {use: robot, pitch: -6}}
```

**Writing good `instructions`** (OpenRouter models that read them, e.g. Gemini TTS: the dry run
notes when a model ignores them). Describe the speaker and the delivery in a few words, not the
content: who (a warm, unhurried explainer; a curious guest), pace and pauses (slight pause before
numbers; slow down on definitions), energy (calm, never salesy), and the language or accent when
it matters (Brazilian Portuguese, neutral accent). Keep one `instructions` for the narrator so
every beat sounds alike; give each named voice its own. Never put directions into the beat text:
the model reads it aloud.

```yaml
voice:
  provider: openrouter
  model: google/gemini-3.8-flash-lite-tts
  voice: Kore
  instructions: "warm, unhurried explainer; slight pause before numbers"
voices:
  guest: {voice: Puck, instructions: "curious guest, a little faster, rising tone on questions", label: Guest}
```

**Another take.** `vidgen tts --force --beat ID` voices a beat again. If a `--force` run fails
part-way, run the commands the error prints (`go on with: ...`), not the same command: that would
pay for the finished beats again. The old take is copied first and its path printed
(`kept a copy of b1.mp3: audio/.rejected/b1-….mp3`): if the user liked it better, copy every file of
that name back over the beat's (`audio/b1.mp3`, `b1.hash`, ...); that is free.

**The person's own voice.** `vidgen script --output script.md` writes the whole narration on one page to
read from (`vidgen script --apply script.md` writes the texts they change on it into `video.yaml`).
They read the whole script in one recording, repeating a line that went wrong:
`vidgen narration import reading.m4a --dry-run` transcribes it once and shows where each beat
is; the same command without `--dry-run` cuts it into `audio/`. Ask the person to listen to the
`doubtful` beats and to record the `not found` ones; `--beat ID` takes a line that was read again
out of order. Or they record one file per beat, named by beat id (`intro_b1.wav`):
`vidgen narration import takes/` puts them in `audio/` (`--dry-run` checks every file). An MP3 saved
over `audio/<beat>.mp3` counts as theirs too. A WAV, M4A, FLAC or OGG saved in `audio/` is not used
yet, and `vidgen tts` does not pay for its beat: run the free `vidgen narration import audio/intro_b1.wav`
that `vidgen validate`, `tts`, `render` and `publish` print.
`vidgen tts` then voices only the other beats and prints `own recording kept: ...`; `--beat ID` or
`--force` voices a recorded beat after all. After an edit of its text, `vidgen validate` warns:
ask for a new take. After a beat without `id:` is inserted or deleted, `vidgen tts` first renames the
recordings to the beats that say their lines (free, no key). Captions and `@word` times are estimates
for a file imported by beat id or saved by hand.

**Several films in one folder.** `video.yaml` and `tea.yaml` may use the same beat ids:
`vidgen tts tea.yaml` never replaces a line of `video.yaml`. If an id says something else there, it
voices `tea.yaml` into `audio/tea.yaml/` and copies the lines already recorded. When `vidgen render`
warns that an MP3 `speaks video.yaml's line`, run the command it names.

**Pronunciation.** Write the text as it should be **read** on screen and in subtitles; fix
how it is **said** with `pronunciation:` (applied to the TTS text only). Run
`vidgen tts --dry-run` and read every `says:` line; after `vidgen tts`, `vidgen readback` finds
what the voice still gets wrong, and the words it says unclearly (`unclear`: probability below
0.5 or a pause over 0.5 s inside a sentence; `doubtful`: below 0.75). For an unclear name or
term, respell it in `pronunciation:`; for another word, try another voice, speed or `emotion:`.
schu-video-generator already respells some words for some voices (built-in lists, e.g. Kokoro's American
voices say `epoch` as `E pock`, `README` as `readme`, `JSON` as `Jason`): `vidgen list-pronunciation`
shows them; `vidgen validate` prints the beats they change (`pronounce: ...`). Your entry for the
same term wins, `term: null` drops one, `pronunciation_defaults: false` turns them off.
Entries match whole words, but Chinese and Japanese text has no spaces: `行` also changes `银行`
unless that word has its own entry (`银行: 银行`). In Korean, `서울` in `서울은` needs `whole_word: false`;
so do Thai, Lao and Khmer. Vowel signs and accents belong to the word: `कल` leaves `कला` alone.
A voice may read Markdown (`**fast**`), URLs, `[pause]`, `[warmly]`, `<b>` and TODO as written:
`vidgen validate` and `vidgen tts` warn. Use the beat's `pause:` and `emotion:`, or a `pronunciation:` entry.
`vidgen tts` refuses a beat with nothing to say (`...`, `♪`): for a silence, set `pause: S` on the beat before it instead.
Pauses that sound uneven come from the silence at the ends of the MP3s: `narration: {pad_from: speech}` counts `pad` and `pause:` between the speech.
Lines that must fit a picture's own times (a `web` page, a clip): `start: 12.4` on a beat starts it 12.4 s after its scene starts, with silence before it, so never
work out `pause:` values by script. On the first beat it is the time before any word. `vidgen validate` says when the line before is too long (`b3 starts 0.42 s before b2 ends`);
with another voice both are heard, with `interrupt: true` the line before is cut there. `duration: 36` on that scene makes it last 36 s in all, whatever its last line's length.
Short beats that sound slow, mostly with Kokoro (about 1 s of silence around each line): `narration: {trim: true}` plays every line without it and moves the word
times along. The files in `audio/` stay as they are, so never cut them yourself.
Lines that are louder or quieter than the others, or two voices at different levels: `narration: {level_lines: true}` plays every line at −21 LUFS (or `level_lines: -18`);
an `emotion:` keeps its gain, so a whisper stays quiet. The loudness of the finished film is `audio: {target_lufs: ...}`.

```yaml
pronunciation:
  K-Phi-3: kay fye three
  SQL: {say: sequel, case_sensitive: false}
scenes:
  - id: intro
    type: title
    params: {title: "K-Phi-3 and SQL"}
    beats: [{text: "K-Phi-3 writes SQL for you."}]
```

**Sound effects** (`vidgen list-sfx` describes each in words): `whoosh` (something moves in),
`pop` (an item appears), `tick` (steps, counting), `click` (a UI click), `chime` (a key
insight), `success` / `error` (a result), `riser` (tension before a reveal, `align: end`),
`thud` (a big number lands), `swoosh`, `typing`; `footstep`, `step_grass`, `step_gravel`, `step_wood`, `step_stone`, `boing`, `gasp`, `sigh`, `beep`, `bell`, `engine`, `brakes`, `burner`, `launch`, `phone`, `thunder`, `creak`, `knock`, `unlock`, `coin`, `twinkle`, `splash`; for a lab or another world
`alarm` (a two-tone siren), `crackle` (sparks, crackling energy), `hum` (a machine powering up),
`drone` (a crystalline singing drone: awe, another world), `slam` (a steel shutter); and the music stings
`sting_reveal` / `sting_comic` / `sting_sad` are for cartoons (`vidgen guide cartoons`). Two or three per minute, on the moments that
matter; `sfx: {auto: true}` adds soft ones to built-in reveals if you want a uniform feel.

```yaml
sfx: {gain: -3}
scenes:
  - id: reveal
    type: stat
    params: {value: 9.8, unit: "min", label: "for one minute of 4K"}
    beats:
      - text: "One minute of four K took almost ten minutes."
        actions:
          - {sfx: thud, at: 0.2}
```

Names that do not say what they are for:

| You want | Sound |
|---|---|
| a referee, a coach, "stop!" | `referee_whistle` (`params: {duration: 0.2}`: a short peep) |
| a comic fall / something shoots up | `slide_whistle_down` / `slide_whistle` |
| a door: opens or closes, someone at it, unlocked | `creak`, `knock`, `unlock` |
| a metal door or a shutter slams | `slam` |
| a bicycle bell | `bell` |
| a joke lands / a plan fails | `sting_comic` / `sting_sad` |
| a jump, a bounce | `boing` |
| right / wrong answer | `success` / `error` |
| a clock, a counter | `tick` |
| money, a point scored | `coin` |
| magic / another world | `twinkle` / `drone` |
| sparks, a short circuit | `crackle` |
| a robot | `beep` |

**A place you can hear, without a file.** `ambience: rain` on any scene plays a quiet, endless bed under it, lower
under the voice; `ambience: [rain, city]` plays two. The beds: `rain`, `fire`, `birdsong`, `city` (traffic), `room_tone`,
`crickets`, `hum` (a lab, a ship), `alarm`, `crowd`: many people far off (a stadium, a full hall), without words or cheers.
Louder, in dB: `ambience: {beds: {crowd: 6}}`. Changes on a word: `vidgen guide outputs`.

**Music** (`vidgen list-music`): `calm` (serious, long narration), `pulse` (tech, data,
walkthroughs), `bright` (launches, upbeat social), `cartoon` (playful pizzicato: cartoons,
comic scenes), `lullaby` (music box: bedtime stories, soft endings). It is ducked under the
voice automatically and the mix is normalised to −16 LUFS. Leave the defaults; turn it off over
clips with their own sound (`music: false` on the scene). A song's words can show as they are sung:
the `lyrics` overlay (`vidgen guide overlays`).

**A finished soundtrack** (one file your own script writes for the whole video, music and effects):
`music: {source: assets/soundtrack.wav, level: file}` plays it once at its own level, without
fades; do not compute a `volume` from its loudness. It still ducks under the voice (`duck: false`:
never), and the whole mix is still normalised (`audio: {normalize: false}`: not). Such a script, placed by the
voice, so that running it again follows a changed narration:

```python
# assets/make_sounds.py
from pathlib import Path
import numpy as np
from vidgen.api import SoundTrack, band_noise, film_timings, synthesize
from vidgen.project import Project

project = Path(__file__).resolve().parent.parent
film = film_timings(Project.load(project))
track = SoundTrack(film["duration"])   # loop=True: what runs over the end comes in again at the start
track.put(0, band_noise(film["duration"], 120, 700), gain=0.01)   # air under everything
gust = band_noise(0.6, 400, 2600) * np.hanning(round(0.6 * 48000))
for scene in film["scenes"]:
    track.put(scene["start"], gust, gain=0.05, pan=-0.4)
    for beat in scene["beats"]:
        track.put(beat["speech"][1], synthesize("pop"), db=-2)   # where the line ends
start = film["scenes"][0]["start"]
tune = [(0, 0.4, "G2", 90), (0.5, 0.4, "D2"), (1.0, 0.4, "G2", 90), (1.5, 0.2, "B2"), (1.75, 0.2, "A2"), (2.0, 0.8, "G2", 100)]
track.play("tuba", [(start + at, *note) for at, *note in tune], db=-24, pan=0.1)
track.save(project / "assets" / "soundtrack.wav", ceiling=-1)   # loud moments are turned down to -1 dBTP, not clipped
```

Samples are numpy arrays at 48 kHz (mono, or two columns), `gain` is linear, `db` is in decibels, `pan` goes from -1 to 1
and `pan=(-0.8, 0.8)` moves across. On a `loop=True` track `at=-0.5` is half a second before the end. `decode_audio(path)`
reads a recording of yours for the track; a mono one is `(n,)`, a stereo one `(n, 2)` (times `envelope[:, None]`).

**Notes in a script**: `track.play(instrument, notes, db=-20, pan=0, reverb=0.2, settings={"attack": 0.3})` plays any instrument of
score files (`vidgen music patches`: `tuba`, `strings`, `upright_bass`, `grand_piano`, `solo_cello`, `clarinet`, `flute`, `marimba`, `harp`, `nylon_guitar`, ...). A note is `(at, length, pitch)` in
seconds, with a name (`"G2"`) or a MIDI number, and, if you like, how hard it is played: 1 to 127 (80 is normal) or a
mark (`"p"`, `"ff"`). A drum's hit is `(at, length)`; on a drum kit (`kit`,
`jazz_kit`, `brush_kit`, `orchestral_kit`) it has a name: `(at, 0.1, "snare", 80)`. `db` is how loud the whole part is while it plays, in LUFS, so give each part
its notes in one call. Music that must stop dead: play it on a `SoundTrack` of its own, fade that one's `samples` out there
(`tune.samples[n:] *= np.exp(-np.arange(len(tune.samples) - n) / 1500)[:, None]`), then `track.put(0, tune.samples)`. For music in bars and chords, and for slurred notes, write a score file.

`ambience_bed("crowd", 12.5)` is 12.5 s of a bed of `ambience:`, in stereo, at its own quiet level and without fades.
`band_noise` has an RMS of 1, so give it a small gain, and another `seed` for another take. `band_pass`, `strike_envelope`,
`swell_envelope`, `sine_tone` and `add_room` build knocks, bells and whooshes: `docs/COOKBOOK-AUDIO.md`. For a few built-in
effects at beats, `sfx:` needs no script.

**Speech made by a script** (two voices in one line, a voice model you direct yourself, a line paced again) becomes the
beat's own recording, which `vidgen tts` leaves alone:

```python
from vidgen.api import save_line

save_line(Project.load(project), "sign_b1", samples, 24000,   # numpy floats up to 1.0; mono, or two columns
          words=[("This", 0.1, 0.3), ("sign", 0.3, 0.7), ("is", 0.7, 0.8), ("lying.", 0.8, 1.4)])
```

`words` are all the words of the beat as the voice says them, in seconds of the samples: captions, `at: "@word"` and
`ctx.beats` use them. Without `words` the times are estimated.

**Words that no beat says** (they are in the soundtrack, or a noise tells the story) need subtitles too. The
same script can write them, in seconds of the film:

```python
from vidgen.api import write_subtitles

write_subtitles("assets/film.srt", [
    {"at": 7.45, "who": "Man 1", "text": "What a goal!"},
    {"at": 8.15, "who": "Man 2", "text": "It was wide!", "end": 8.8},
    {"at": 12.75, "text": "[thump]"},
])
```

`subtitles: {file: assets/film.srt}` adds them to the beats' subtitles. Without `end` a row lasts for its reading time;
none runs into the next. `subtitles: {one_at_a_time: true}` does the same for the beats' subtitles.

Five documentary beds add a soft kick and a synth bass under the chords. **For presentations and
documentaries, suggest `momentum` first** (`music: {source: momentum, volume: -2}`); the others
are alternatives when the tone asks for them. Choosing one: `momentum` (the most energetic of the five:
presentations, documentaries, fast explainers, Shorts, montages), `discovery` (a steady approach
that builds: documentaries closing in on a finding, science stories), `breakthrough` (tension,
then a reveal: good when the reveal lands mid-video; its loop lifts from C minor to E-flat major
25.7 s in, so with the reveal T seconds after the music starts (T under 25.7), `start: 25.7 − T`
puts the lift on it), `enigma` (dark and mysterious: open questions, investigations, history),
`lab` (modern tech: AI, software, engineering). They are bass-heavy (57–67 % of their power under
150 Hz), so they sound lighter on phone and laptop speakers than on headphones.

Four energetic electronic beds are further alternatives (still suggest `momentum` first):
`ascent` (uplifting trance, 136 BPM, builds and lifts: energetic reveals, tech launches, montages,
uplifting endings; the lift lands 28.2 s into its loop, so `start: 28.2 − T` puts it T seconds
after the music starts), `horizon` (anthemic trance with a gated supersaw, 132 BPM: the same uses,
lifting to F major 29.1 s in), `beacon` (a pulsar-like ticking beacon, 120 BPM: space, astronomy,
science, signals, data), `neon` (synthwave night drive, 116 BPM: tech at night, retro-futurism,
cities, coding Shorts). They are even more bass-heavy (71–78 % under 150 Hz): listen on a phone too.

Three beds written in the score format are alternatives too (still suggest `momentum` first):
`tidewater` (steady and hopeful, 108 BPM, a bell melody in its lift 26.7 s in: nature, the sea,
travel, progress stories, calm walkthroughs; 39 % under 150 Hz, lighter than the documentary
beds), `skyline` (a pumping supersaw build and lift, 128 BPM, the lift 30 s in: energetic
reveals, launches, montages; 63 % under 150 Hz) and `time_of_flight` (curious, B minor, 108 BPM,
intro / build / lift / settle, a soft lead in its lift 26.7 s in: science and tech explainers,
discovery and measurement stories, maps and navigation; 54 % under 150 Hz). `vidgen music
template tidewater` gives the very score a bed plays, to start a piece of your own from.

```yaml
music: {source: calm, volume: -2}
scenes:
  - id: intro
    type: text_card
    params: {text: "Listen"}
    beats: [{text: "A calm bed sits under the voice."}]
```

**Composed music** (`music: {compose: MOOD}`) is written as notes for this video and played by
the Synthesizer's instruments: an original piece in a mood, the same piece for the same settings. Prefer it to
a bed when the music should follow the video. Moods for explainers: `calm` (piano and harp, no
drums: serious topics, long narration), `focused` (vibraphone, guitar, brushes: tech, data,
walkthroughs), `curious` (staccato flute, harp: science, "how does it work"), `upbeat` (marimba,
pop drums: launches, tutorials). For cartoons: `playful` (clarinet, marimba, tuba oom-pah),
`sleepy` (celesta lullaby in 3/4: night, bedtime, endings), `tense` (low clarinet, tremolo
strings, a heartbeat drum: storms, chases, suspense), `triumphant` (trumpet fanfare, march: the
win). `vidgen list-music` describes each mood and instrument in words.
- **It follows the video.** Without `bars` the piece is composed for the real timings when the
  video is joined: every scene starts on a bar line (tempo within 8 % of the mood's), the music
  swells a little when a bullet, chart bar or code step appears, and it ends on a held chord
  instead of fading mid-phrase. After a script change the next render composes it again.
- **A mood per scene.** `music: {mood: tense}` on a scene changes the music for that scene only
  (the next scene returns to the cue's mood); add `volume: -3` under rain or a busy scene. Use it
  where the story turns (calm → tense at the storm, sleepy at night), not on every scene.
- **Pauses before punchlines.** `music_pause: true` on a beat stops the music just before the
  line, until the next bar line after it; schu-video-generator does this by itself before a `card` scene and
  before a short last line (≤ 8 words), whose closing chord then lands as the line ends.
  `music_pause: false` turns either off.
- **Stings** (`sting: reveal | comic | sad`) are played by the music's own instruments, in its key.
- `vidgen music preview --mood M` writes a piece as a WAV to listen to and a `.mid` for a notation program (MCP `music_preview`);
  `--score assets/music/my_theme.yaml` also writes it as a score file to change (see **Making music**).
  Drafts and animatics play it too; storyboards have no sound.

```yaml
music: {compose: playful, volume: -2}
scenes:
  - id: storm
    type: stage
    music: {mood: tense, volume: -3}
    beats:
      - text: "Then the cloud did what clouds do."
      - text: "The umbrella left without him."
        music_pause: true
```

**Making music** (a project piece: a score file, no Python, no extra). Music written in YAML —
key, tempo, sections, chords, tracks of step patterns — lives in `assets/music/NAME.yaml` and
plays like a bed: `music: NAME`, `{source: NAME, volume: -2}`, in a cue list with `from` / `to`,
`music: false` on a scene. It is rendered when the video is joined (kept in `build/music`, made
again only when the file changes). You cannot hear it, so work from measurements:
1. **Start from a template**, not from nothing: `vidgen music template momentum --out
   assets/music/my_theme.yaml` (for documentaries keep `momentum` the first suggestion; `vidgen
   music template` lists all 17). Or start from a mood: `vidgen music preview --mood playful --key D
   --seed 3 --score assets/music/my_theme.yaml` writes the composed piece as a score file: a section per
   phrase with its chords as Roman numerals, a track per part, the tune in note names, the rest in chord
   degrees. Give it a `title:` and a `description:` (list-music shows them).
   A template writes its chords out (`{chord, notes, bass}` in the bed's key): to change the key,
   replace the whole `progression:` with Roman numerals (`"i v VImaj7 iv9"`) in the same step.
2. **Change one thing at a time** — the key and chords, the sections, one track's steps, an
   instrument or a setting (`vidgen music patches` has a line on every instrument and effect, `vidgen music
   patches violins` one's settings) — and
   keep each version (copy the file to `my_theme_v1.yaml`, `_v2`... outside `assets/music`, or
   under another name, before each change). Name sections `intro`, `build`, `lift`, `settle`:
   the check judges whether a `build` rises through its second half and whether a `lift` is
   louder or brighter than the section before; other names are not judged.
3. **Check after every change and compare** with the version before: `vidgen music check
   assets/music/my_theme.yaml --compare my_theme_v1.yaml --out build/music-check` (MCP
   `music_check` with `compare`; without `--out` the pictures and demos land in the current
   folder). Read the verdict and the fixes: they name the score keys to change. In the tracks
   table a part under about 1 % of the whole is barely there: raise it 4–8 dB. Look at the
   spectrogram PNG: sections where you meant them, nothing loud between the two blue lines (the
   voice's 300 Hz–3 kHz), no red bars in the lane under it. Compare the last version with the
   template too: the piece should be clearly your own.
4. **Keep room for the voice**: the melody sparse or out of the voice's core, pads soft there, no
   harsh highs (the check's `note` on them is fine, a `FIX` is not); the check's demo MP3 plays the
   piece under a narration sample. Craft notes and genre sketches (documentary, trance, synthwave, cosmic, cartoon): `docs/COOKBOOK-MUSIC.md`; a
   worked example with its log: `examples/gps-time-of-flight` (its piece is now the bed
   `time_of_flight`).
   **Orchestral colours**: `trumpet`, `horn`, `low_brass` and `organ` are synthesised
   instruments like the others (no samples); `low_brass` is a trombone section, and its `tuba`
   setting adds a tuba underneath. `tuba`, `trombone`, `muted_trumpet` and `brass_section` are ready-made. Hold notes with `-`, as in `"A4 - - - . ."`. On brass two
   settings shape the note: `brightness`, from 0 (soft and dark) to 1 (blaring), and `attack`
   in seconds: 0.02 is tongued, 0.3 soft, 1 to 4 a swell that opens; `players: 4` makes a
   section. **Woodwinds**: `clarinet`, `oboe`, `bassoon`, `alto_sax`, `flute`, `piccolo`, `recorder`, `pan_flute`, `ocarina`, `whistle` take the
   same settings, and `breath`: 0 none, 2 airy. Short notes and `attack: 0.03` make a clarinet or bassoon comic, slurs
   `(A4 - C5 -)` and `attack: 0.15` make it sing. `accordion` and the harmonium-like `reed_organ` play tunes and chords. The organ takes `registration: cathedral | principal | flute | reed | drawbar | full`
   or your own `drawbars: "00 8400 000"` (in quotes) and wants a long `reverb`. Under a voice
   keep brass soft, with `brightness` up to 0.4, and prefer the horn. Recipes:
   `docs/COOKBOOK-MUSIC.md`, section 8.
   **Bowed strings**: `violins`, `violas`, `cellos` and `double_basses` are sections (`players: 1`
   makes a solo instrument, as `solo_violin`, `solo_viola`, `solo_cello` and `contrabass` are). `strings`, `slow_strings` and
   `tremolo_strings` play their whole range, each note by the section it suits. The setting `stroke` picks how they play. `stroke: sustain` bows
   a note while its steps hold it; write a phrase without rests and the notes join.
   `stroke: spiccato` plays one short stroke per note: use it for ostinatos in sixteenths, every
   stroke is the same and equally loud (do not play a `pad` note by note for that, its level
   changes from note to note). `stroke: tremolo` is a held note of fast strokes: with
   `brightness: 0.8` and a rising `volume` curve a tension bed. `stroke: pizzicato` plucks; the
   note rings until its steps end. `brightness`
   0 is dark (over the fingerboard), 1 glassy (at the bridge); `mute: 1` veils; `attack` 0.5 and
   more is a swell. A section of the piece can change the stroke:
   `sections: {drop: {settings: {stroke: spiccato}}}`. Recipes: `docs/COOKBOOK-MUSIC.md`,
   section 9.
   **Drum kit**: `kit` plays a whole acoustic kit and hand percussion on one track, each step a hit by name:
   `"kick . hat? . snare+hat . hat? open_hat"` (`+` together, `!` accented, `?` soft; the names are in `vidgen music
   patches kit`). `jazz_kit`, `brush_kit` and `orchestral_kit` are its other kinds. `duck: drums` on a pad follows the kick of
   the kit on track `drums`.
   **Pianos**: `grand_piano` plays tune, chords and bass on one track or two (it stops a note when its steps end; `ring: 2` holds the
   pedal down), `electric_piano` is its mellow, bell-like sister. `piano` is a simple soft synth note, not a real piano.
   **Guitars and harp**: `nylon_guitar`, `steel_guitar`, `clean_guitar`, `harp` and `harpsichord` play notes and chords.
   `strum: 0.03` rolls a chord from its lowest string up (`-0.02`: an up-stroke), `ring` is how long the strings sound over
   the next notes, `damp: 0.6` the palm on the strings, `brightness` thumb to pick. `pizzicato_strings` is the plucked orchestra.
   **Struck bars**: `marimba`, `vibraphone`, `xylophone`, `glockenspiel`, `celesta`, `kalimba` and `steel_drums` play notes and
   chords. `mallet` sets the brightness (0 soft to 1 hard), `ring: 0.1` stops each note, `tremolo` and `tremolo_speed` are the
   vibraphone's motor.
   **Orchestral percussion**: `timpani` and `toms` are written as notes (`"D2 . . . A2 . . ."`;
   timpani D2–A3, toms from a floor tom G1 to a high tom C5), the big drums as drum steps:
   `taiko`, `bass_drum`, `frame_drum`, `snare_drum`, and the metal `cymbal` and `tam_tam`.
   `players: 6` on the `taiko` in a hall is the wall of drums of film scores. `mallet`, from 0
   (soft) to 1 (hard), sets the brightness of a blow; `pitch` in Hz tunes a big drum. `stroke: roll` (timpani,
   toms, snare drum) rolls for the held steps; a roll growing into a hit is one track:
   `"[roll pp <] A2 - - - - - - - | [hit ff] D2 . . ."` (see **Expression**). `stroke: swell` on `cymbal` or `tam_tam` grows by itself
   until its held steps end: end it on the hit. Do not build drums from the `kick` any more:
   it is one sine and stops at 160 Hz.
   **Choir**: `choir` holds a vowel (`vowel: ooh | aah | eeh | mm | oh | ee`) or sings
   syllables; it sings no words. `voices: mixed` gives each note to the kinds of voice that
   reach it; `men`, `women`, `basses`, `tenors`, `altos`, `sopranos` choose. Hold chords
   (`"* | - | - | -"`), give it a hall, and use `attack: 1` or more for a swell;
   `{vowel: mm, morph: aah}` opens a held note from a hum. `syllable: la` (or per note `[la]`,
   `[na]`, `[ma]`, `[da]`, `[loo]`, `[mm-ah]`, `[ah-oh]`, `[oo-ah]` ...) starts each note with a
   soft consonant or glides between two vowels at `turn`; in a slur only the first note gets
   the consonant unless a note's own mark names one. `soloist: true` is one solo voice
   (brighter, a wider and later vibrato, a scoop into each note): give it its own track over a
   choir track. `whisper` from 0 to 1 turns the tone into breath. Recipes:
   `docs/COOKBOOK-MUSIC.md`, section 10.
   **Expression**: marks in square brackets stand before a step in a track's `steps` and last
   until changed. Dynamics `[pp] [p] [mp] [mf] [f] [ff]` (or dB: `[-6]`; an unmarked note is
   `mf`) change the level and, on brass, strings, choir and the orchestral drums, the tone:
   louder is brighter and bites harder (the organ and the older instruments change level only).
   A hairpin `[p <] ... [f]` or `[f >] ... [p]` moves the level from its step to the next
   dynamic: over a held note it is a crescendo inside the note, over many notes a phrase
   growing; a swell is `"[p <] A3 - - - [f >] - - - [p] ."`. `[fp]` starts loud and drops,
   `[sfz]` stabs one note. A setting changes per note: `[pizzicato] D3 A2 [spiccato] D3 D3
   [sustain] G3 - - -` on one cellos track, `[pitch=100] x` on a taiko, `[vibrato=0]`,
   `[default]` back to the track's settings. Parentheses slur: `"(A4 - C5 - E5 - - -)"` is one
   bow or breath whose pitch moves (brass, strings sustained or tremolo, choir, `soft_lead`);
   `glide` sets the slide in seconds (0.06 clean, 0.2–0.4 a portamento, `[glide=0.3]` before one
   note). `vibrato_speed` in Hz and `vibrato_delay` in seconds join `vibrato` on those instruments.
   A section may play another instrument on the same track:
   `sections: {lift: {instrument: trumpet}}`. A score without marks sounds exactly as before.
   Notes outside an instrument's written range are reported by `vidgen music check` and
   `render`. Recipes: `docs/COOKBOOK-MUSIC.md`, section 11; every instrument with its range
   and main settings in one table: section 13; a cue using all of this: `examples/signal-fire`.
5. **Use it** (`music: my_theme`), run `vidgen validate` (it reads the score) and `vidgen lint`
   (its `music_check` rule repeats the voice-range, highs, bass, steadiness, peaks and seam checks
   on the part of the piece the video plays). A piece keeps its own pace; to make its lift begin
   with a scene, split it into two cues and start the second at the section:
   `[{source: my_theme, to: setup, fade_out: 0.5}, {source: my_theme, from: results, section: lift, fade_in: 0.3}]`.
6. **Let a human choose**: offer the demo MP3s or `vidgen music render ... --out x.mp3` of two
   versions and a bed (a new name each time: an existing MP3 is replaced only with `--force`, a WAV
   that `music render` wrote always); the numbers say whether it fits under a voice, not whether it is good.
   (Both commands also take names: `vidgen music check my_theme --compare momentum` in the
   project's folder.)

**Suggest the studio to a person** who wants to shape the music by ear, says "the music is not
quite right" without saying how, or wants to choose between versions: `vidgen studio` (in the
project folder; it runs on their computer, 127.0.0.1 only, and opens their browser — you cannot
use it yourself) loads any bed as an editable score, plays it under a narration sample, A/Bs
versions, makes four variations at a click and saves into `assets/music/`. Tell them to press
**N** to pin a note where something bothers them and then **Ask an agent**: the session is then
handed to you through MCP (below), and you answer with a version they A/B. People may also hand
you a session unprompted ("answer my studio notes"): start with `studio_sessions`.

**Answering a studio hand-off.** A person shaping a piece in `vidgen studio` pins listening notes
on its timeline ("this part drags", bar 12, beat 3, in the build) and presses *Ask an agent*.
Through MCP: `studio_sessions` lists them (the session open in a running studio first, with its open
notes) → `studio_read` gives the score of the version handed off, the notes with bar, beat and section,
its check report and what changed from its parent → change the score: **one focused change per note**
when you can, in the section and bar the note names, everything else kept, comments too (a note
that says "love this" asks you to keep that part) → `studio_check` with your new score (do not make
the check worse) → `studio_propose` with the whole score, `explanations: {n1: "what I changed and
why", ...}` (one line per note, also when you changed nothing for it) and a short `summary`. The
proposal is validated (a score with problems comes back with them: fix and propose again) and
appears in the studio as a new version the person A/Bs and keeps or discards; it never replaces a
version. `studio_variations` gives four variations of a version (another voicing, an altered
figure, a darker or brighter mix, another arrangement) as whole scores with a label: a starting
point when a note asks for "something different". Without MCP the person copies the same hand-off as a prompt: answer with
`summary: ...`, the whole score in one ```yaml block, then one `n1: ...` line per note.

Write original music: genre styles are fine, never a known tune. A piece named like a built-in bed
is a problem (rename it, or use `source: assets/music/NAME.yaml`). `loop: false` pieces play once
with their ending (the cue's fade-out still applies).

