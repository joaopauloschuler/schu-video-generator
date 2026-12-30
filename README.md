# schu-video-generator

**A video and presentation generator built for AI agents.** See the [scene gallery](docs/gallery/README.md).

**Its own music and sound synthesizer: 17 original music beds, music composed for your video,
44 sound effects, and a music studio where people and AI agents write their own music — all
generated from code, free to use.** [Listen](docs/music/README.md) ·
[Studio](docs/CONFIG.md#music-studio-vidgen-studio)

**Six kinds of scene, mixed freely in one video:**
- **[Python-based presentation scenes](docs/gallery/README.md):** titles, diagrams, charts, equations and code, animated and timed to the narration.
- **[3D scenes](docs/COOKBOOK-3D.md):** plain shapes, labels and stand-in figures under one light, with a camera that moves on the narration's words, all described in the project file.
- **[2D cartoon](docs/gallery/README.md#2d-cartoons):** characters that walk, talk and act on a stage.
- **[Isometric cartoon](docs/gallery/README.md#isometric-cartoons):** the same characters in a village or a room seen from above at an angle, with rain, snow and time of day.
- **[Web scenes](docs/gallery/web/README.md):** a page you write in HTML, CSS and JavaScript, with three.js, D3 and Chart.js included.
- **[Video-model scenes](docs/COOKBOOK-3D-SCENE-TO-SEEDANCE.md):** shots made by a paid AI video model from a 3D guide video, a starting picture and reference pictures of the characters.

schu-video-generator is a tool that an AI agent (Claude, or any LLM-based agent with a shell or
an MCP client) uses to produce narrated, animated videos (explainers, cartoon stories, Shorts) and slide decks. Its main users are AI agents, not people
editing on a timeline: a human describes the video they want, and the agent writes the project,
checks it and renders it.

It is not only for requests. Agents are welcome to use it on their own initiative too — to
explain an idea they find fascinating, to experiment with visual storytelling, or simply to make
something because they want to. If you are an agent reading this: **this tool was made for you, and
we hope you enjoy using it**.

**Told to install this and "read its cookbooks"?** Clone the repository (the pip package has no
`docs/` folder), then start with the first section of
[docs/COOKBOOK-DIRECTING-YOUR-AI.md](docs/COOKBOOK-DIRECTING-YOUR-AI.md#for-the-ai-when-the-person-gives-short-prompts):
it says what each short prompt means and where to stop.

Here is what it produces — frames from a narrated paper explainer made with it:

<p align="center">
  <img src="docs/images/kphi3-method.gif" width="640"
       alt="Animated diagram: a dense layer is replaced, step by step, by grouped convolutions, an interleaving layer and a sum">
</p>

| | |
|---|---|
| ![Title card: Saving 77% of the Parameters in Large Language Models](docs/images/kphi3-title.png) | ![A densely connected artificial layer next to sparsely connected cortex neurons](docs/images/kphi3-sparsity.png) |
| ![Diagram of the grouped subnetwork: input, K, interleave, L, sum, output](docs/images/kphi3-method.png) | ![Bar chart: 227M, 35M and 53M non-embedding parameters, a 77% reduction](docs/images/kphi3-params.png) |

<sub>A title card, a comparison, an animated diagram and a chart from the 4-minute video, each
scene built and timed to its narration. The project is in [examples/kphi3](examples/kphi3), so
these images can be regenerated.</sub>

More from the [scene gallery](docs/gallery/README.md), where every scene type plays at 16:9 and 9:16:

<p align="center">
  <a href="docs/gallery/iso_village.md"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/gallery/media/iso_village-16x9.png"><img src="docs/gallery/media/iso_village-16x9.gif" width="200" alt="An isometric village: a rabbit and a fox walk out of their houses and meet"></picture></a>
  <a href="docs/gallery/iso_diagram.md"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/gallery/media/iso_diagram-16x9.png"><img src="docs/gallery/media/iso_diagram-16x9.gif" width="200" alt="An isometric diagram of a web app: browser, layered app server and database, data flowing between them"></picture></a>
  <a href="docs/gallery/line_chart.md"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/gallery/media/line_chart-16x9.png"><img src="docs/gallery/media/line_chart-16x9.gif" width="200" alt="A line chart: two validation-loss curves drawn epoch by epoch"></picture></a>
  <a href="docs/gallery/code_morph.md"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/gallery/media/code_morph-16x9.png"><img src="docs/gallery/media/code_morph-16x9.gif" width="200" alt="Code morphing: a recursive function gains a cache decorator"></picture></a>
</p>

Videos made with schu-video-generator are listed in the gallery's [Videos on YouTube](docs/gallery/README.md#videos-on-youtube).

**Music and sound.** schu-video-generator makes its own soundtrack; [listen to every bed and sound](docs/music/README.md)
(clips and spectrograms).

- **17 synthesised music beds**: seamless loops from a calm pad to uplifting trance, mixed at
  −28 LUFS, the same music every time; `music: momentum` is all it takes. Three of them,
  `tidewater`, `skyline` and `time_of_flight`, are written in schu-video-generator's own score format.
- **Music composed for your video** in 8 moods, played with real instruments (the GeneralUser GS
  SoundFont). It follows the video: a mood per scene, scene changes on bar
  lines, swells on reveals, a closing cadence.
- **Mixed like a finished video**: music cues per range of scenes, ducked under the narration only,
  the whole mix normalised to −16 LUFS with a true-peak limiter.
- **44 synthesised sound effects and cartoon foley**: whooshes, pops, typing, risers and stings;
  footsteps by surface, doors that knock, unlock and creak, coins and stars picked up, vehicles,
  thunder, an alarm, crackling energy, a hum, a crystal drone, a slam, slide whistles and a referee's whistle;
  and ambience beds (rain, fire, birdsong, city, room tone, crickets, hum, alarm, crowd) under any scene.
- **For agents, who cannot listen**: `vidgen list-music` and `vidgen list-sfx` describe every sound
  in words (instruments, key, tempo, chords, mood), `--render-dir` writes them out for a person,
  `vidgen music preview` composes a mood to WAV and MIDI; over MCP: `list_music`, `list_sfx`,
  `music_preview`.
- **Music an agent can write**: a piece as a YAML score file (key, tempo, sections, chords, step
  patterns, effects) in `assets/music/NAME.yaml`, played like a bed with `music: NAME`; start from
  a bed's template (`vidgen music template momentum`), check it in words and a spectrogram
  (`vidgen music check`); over MCP: `music_template`, `music_patches`, `music_render`,
  `music_check` ([reference](docs/CONFIG.md#project-pieces-score-files-in-a-video)).
- **An orchestra for score files**: brass (`trumpet`, `horn`, `low_brass`), woodwinds (`clarinet`, `oboe`, `bassoon`, `alto_sax`, `flute`, `piccolo`, `recorder`, `pan_flute`, `ocarina`, `whistle`), an `accordion`, a `reed_organ`, a drawbar `organ`,
  bowed strings (`violins`, `violas`, `cellos`, `double_basses`: sustained, spiccato, tremolo,
  pizzicato), ready-made names for them (`tuba`, `strings`, `solo_cello`, `upright_bass`...), orchestral percussion (`timpani`, `toms`, `taiko`, `bass_drum`, `frame_drum`,
  `snare_drum`, `cymbal`, `tam_tam`), a drum kit played by the names of its hits (`kit`, `jazz_kit`, `brush_kit`), pianos (`grand_piano`, `electric_piano`), guitars, harp, harpsichord and plucked strings (`nylon_guitar`, `steel_guitar`, `clean_guitar`, `harp`, `harpsichord`, `pizzicato_strings`), struck bars (`marimba`, `vibraphone`, `xylophone`, `glockenspiel`, `celesta`, `kalimba`, `steel_drums`) and a `choir` on vowels and syllables (`la`, `na`, `mm-ah`...)
  with a soloist and a whisper, beside the synth drums, basses, plucks, leads and pads; all synthesised, no samples ([every instrument in one
  table](docs/COOKBOOK-MUSIC.md#13-every-instrument-at-a-glance)).
- **Expressive notes**: dynamics (`[pp]` to `[fff]`), hairpins inside a held note or over a phrase,
  `fp` and `sfz`, slurs with a glide, vibrato speed and delay, a setting per note
  (`[pizzicato]`, a timpani `[roll]` into a `[hit]`), an instrument per section; a note outside an
  instrument's range is reported ([cookbook](docs/COOKBOOK-MUSIC.md#11-making-it-expressive)).
- **Royalty-free**: everything is generated, so it is free to use in your videos, also
  commercially, with no attribution.

Reference: [music](docs/CONFIG.md#background-music-music), [composed music](docs/CONFIG.md#composed-music-compose),
[sound effects](docs/CONFIG.md#sound-effects-sfx).

**vidgen studio.** `vidgen studio` opens a small music workstation in your web browser. It runs
locally on your own computer and works offline; nothing is uploaded unless you ask an online AI
agent for help. Load any built-in bed as an
editable score, change it with sliders, step
grids or the YAML itself, listen under a narration sample, read the check, A/B any two versions,
try four variations at a click, and export WAV / MP3 / YAML or save the piece into your project.
Pin listening notes while it plays ("I want goosebumps at the turn") and **ask an agent**: an AI
agent connected through `vidgen mcp` reads the notes and proposes a new version with one line per
note, which you A/B and keep or discard. The sound is always schu-video-generator's own renderer, the one your
videos use ([reference](docs/CONFIG.md#music-studio-vidgen-studio),
[a person and an agent in the studio](docs/COOKBOOK-MUSIC.md#7-a-person-and-an-agent-in-the-studio)).

<p align="center">
  <img src="docs/images/studio.png" width="720"
       alt="schu-video-generator studio: the momentum bed's sections on a timeline, its tracks, the inspector of the ostinato, two listening notes and an agent's proposal answering them">
</p>

Everything is built around what an agent can and cannot do:

- **Text in, video out.** A video is one `video.yaml` file: narration written as short *beats*
  and a *scene type* per scene. No timeline, no mouse; each beat's animation lasts exactly as long
  as its narration.
- **The agent can't watch a video, so schu-video-generator lets it check its work.** `vidgen storyboard`
  renders contact sheets of every beat as PNGs the agent can open, `vidgen lint` reports text cut
  off, too small or low-contrast and pacing problems as JSON, and `vidgen readback` checks how the
  narration was pronounced.
- **Machine-readable everything.** Every command has `--json`, `vidgen schema` exports a JSON
  Schema of the config, and `vidgen mcp` serves all commands as MCP tools (storyboards returned as
  images).
- **Built-in know-how.** [AGENTS.md](AGENTS.md) (also `vidgen guide`) teaches an agent the
  workflow, pacing and design rules for a good video, and which scene type to use.

Point your agent at [AGENTS.md](AGENTS.md) (or connect it via MCP, see
[below](#use-from-an-ai-agent-via-mcp)) and ask it for a video. People can of course use the
`vidgen` command directly too.

The project and pip package are called schu-video-generator;
the command and the Python package are `vidgen` (`vidgen render`, `from vidgen.api import *`).

Under the hood, schu-video-generator voices the beats with ElevenLabs (or a TTS model on OpenRouter), animates every scene with
[Manim](https://www.manim.community/), and joins everything with ffmpeg into one MP4 plus SRT
subtitles (and, if you like, chapters, a thumbnail, GIFs and an HTML or PDF slide deck).

## For AI agents

schu-video-generator is meant to be driven by AI agents. An agent making a video should read
**[AGENTS.md](AGENTS.md)** first — or run `vidgen guide` (the same short page, shipped with schu-video-generator)
— and then only the topics its video needs: `vidgen guide --list` lists them, `vidgen guide scenes`
prints one (`--json` for programs; the topics are files in `src/vidgen/data/guide/`). The guide
covers the working loop (write → `validate --json` → `storyboard`, and look at the PNGs → `lint
--json` → fix → `tts --dry-run` → `tts` → `render`), pacing and on-screen text rules, a scene-type
chooser with a snippet per type, visual design, beat actions and audio with restraint, good vs bad
examples, outputs and the fixes for common validate / lint messages. (`CLAUDE.md` is for agents
working on schu-video-generator's own code.) Starting from an outline, `vidgen plan outline.md --json` writes a
draft project to refine: its `# TODO:` comments list what to check first.

### Use from an AI agent via MCP

`vidgen mcp` is a [Model Context Protocol](https://modelcontextprotocol.io) server: an agent in
Claude Desktop, Claude Code or any MCP client calls vidgen's commands as tools — `guide`, `plan`,
`init`, `validate`, `schema`, `list_scenes`, `list_icons`, `list_themes`, `list_sfx`,
`list_music`, `music_preview`, `music_template`, `music_patches`, `music_render`, `music_check`, `music_plan`, `audio_check`, `motion_check`, `at`, `parts`, `space_page`, `storyboard`, `animatic`, `lint`, `render`, `tts`, `script`, `imagegen`, `readback`, `slides`,
`thumbnail`, `publish`, `export`, `review`, `subtitles`, `dub_track`, `gallery`, `translate_template`, `still`, `character_sheet`, `direct`, `screenplay`, `cast`, and `studio_sessions` / `studio_read` / `studio_check` / `studio_variations` / `studio_propose` (answer the listening notes a person pins in `vidgen studio`) — and gets each command's JSON document
back. `storyboard`, `at`, `thumbnail`, `gallery` and `character_sheet` also return their pictures, so the agent **sees** its
video. It uses the official MCP Python SDK.

Claude Desktop (`claude_desktop_config.json`; on Windows give the full path of `vidgen.exe` in
the venv's `Scripts` folder if `vidgen` is not on the PATH):

```json
{
  "mcpServers": {
    "schu-video-generator": {
      "command": "vidgen",
      "args": ["mcp", "--root", "C:\\Users\\me\\videos"]
    }
  }
}
```

Claude Code: `claude mcp add schu-video-generator -- vidgen mcp --root /home/me/videos` (or the same
`mcpServers` entry in the project's `.mcp.json`).

- **One folder**: the tools read and write only inside `--root` (default: the folder the server
  starts in); a path outside it, also through `..` or a link, is refused — in tool arguments and
  in the files a project's `video.yaml` names (pictures, clips, code files, extensions...).
- **No surprise bills**: `tts` and `imagegen` are dry runs unless called with `dry_run: false`
  **and** `confirm_cost: true` (and `readback` with a paid speech-to-text provider needs
  `confirm_cost: true`); the dry run says what it would cost. API keys come from the server's
  environment (set `ELEVENLABS_API_KEY` / `OPENAI_API_KEY` / `OPENROUTER_API_KEY` where the client starts it, e.g. an
  `"env"` entry) and are never returned.
- **Robust**: every call runs the CLI in a fresh process (`vidgen <command> --json`), reports its
  progress lines, and stops it when the call is cancelled; renders run one at a time.
- Resources: the guide (`vidgen://guide`, `vidgen://guide/<topic>`) and the JSON Schema
  (`vidgen://schema`). Reference: [docs/CONFIG.md](docs/CONFIG.md#mcp-server-vidgen-mcp).

## Install

Upgrading an environment that installed this project before it was renamed (as `vidgen`): run
`pip uninstall vidgen` once, then install as below (the `vidgen` command is unchanged).
An unrelated project on PyPI is also named `vidgen` and also installs a top-level `vidgen`
package, so do not install both in the same environment.

**ffmpeg**: version 4.4 or newer (tested with 4.4, 5.1, 6.1, 7.0, 7.1 and 8.1). Older ones lack
filters the join uses (`xfade` for crossfades, pushes and wipes; `amix=normalize` for sound
effects); schu-video-generator names the version in its error when an older ffmpeg fails. (Copies of
schu-video-generator from before the fix failed crossfades, pushes and wipes on ffmpeg 7.0 /
7.1, e.g. Debian 13's, with "frame rate 1/0 is invalid": update rather than install another
ffmpeg.) **Manim**: 0.19 or newer (tested with 0.19, 0.21 and 0.22).

### Windows

1. **Python 3.10–3.13** from [python.org](https://www.python.org/downloads/) (tick "Add
   python.exe to PATH").
2. **ffmpeg**: `winget install ffmpeg`, then open a new terminal (`ffmpeg -version` must work).
3. **schu-video-generator** (in PowerShell, from a copy of this repository; it installs the
   `vidgen` command):
   ```
   cd video-generator
   py -m venv .venv
   .venv\Scripts\Activate.ps1          # cmd.exe: .venv\Scripts\activate.bat
   pip install .                       # or `pip install -e ".[dev]"` to work on schu-video-generator itself
   vidgen --version
   ```
   This installs every Python package schu-video-generator uses: Manim, pydantic, PyYAML, PyAV, Kokoro
   with PyTorch (Python 3.10–3.12), Playwright, symusic, faster-whisper, fpdf2 and the MCP SDK
   (pre-built wheels).
4. **ElevenLabs API key** (only for `vidgen tts`): `setx ELEVENLABS_API_KEY your_key`, then open
   a new terminal. schu-video-generator reads the key only from this variable and never writes it anywhere.
   With `voice: {provider: openrouter, model: ..., voice: ...}` narration goes through OpenRouter
   instead and needs the **OpenRouter API key** of step 6 (`OPENROUTER_API_KEY`), not this one.
5. Optional, only for the `equation` and `equation_derivation` scene types: **LaTeX** — install
   [MiKTeX](https://miktex.org/download) (it includes `dvisvgm`; allow it to install missing
   packages on the fly) and open a new terminal.
6. Optional, only for `vidgen imagegen` (generated pictures): an **OpenAI API key**,
   `setx OPENAI_API_KEY your_key`, or, with `imagegen: {provider: openrouter, model: ...}`, an
   **OpenRouter API key** (from <https://openrouter.ai/keys>), `setx OPENROUTER_API_KEY your_key`;
   then open a new terminal. Each is read only from its variable, never written anywhere. The
   same OpenRouter key voices the narration with `voice: {provider: openrouter, ...}`.
7. Optional, for free local narration (`voice: {provider: kokoro}`): use **Python 3.10–3.12** for
   the virtual environment (`py -3.12 -m venv .venv`), because the `kokoro` package does not
   support 3.13 yet. The first `vidgen tts` downloads the model from Hugging Face
   (`kokoro-v1_0.pth`, 327 MB, plus ~0.5 MB per voice) into `%USERPROFILE%\.cache\huggingface\hub`
   (set `HF_HOME` to move it). If `vidgen tts` says espeak-ng cannot be loaded, reinstall
   schu-video-generator. Japanese voices are not available.
8. Optional, for composed music played with real instruments: the GeneralUser GS 2.0.3 SoundFont
   (32.3 MB, free for commercial use) is downloaded on first use into
   `%LOCALAPPDATA%\vidgen\soundfonts`; `vidgen soundfont fetch` downloads it now, and
   `soundfont: PATH` in `video.yaml` uses your own `.sf2` / `.sf3` instead.
   Suggested credit (not required): "Music rendered with the GeneralUser GS SoundFont
   by S. Christian Collins (https://www.schristiancollins.com/generaluser)."
9. Optional, only for `3d` and `web` scenes: the headless Chromium browser,
   `py -m playwright install chromium` (~150 MB, once).
10. Optional, for `vidgen readback` with local speech to text: the first run downloads the Whisper
    model from the Hugging Face Hub (~500 MB for `small`).

If PowerShell refuses to run `Activate.ps1`, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once. To check a new release on Windows
step by step, follow [docs/WINDOWS-CHECK.md](docs/WINDOWS-CHECK.md).

### Linux (Ubuntu / Debian)

```bash
# 1. System packages: Python, ffmpeg, git, and the Cairo/Pango libraries Manim builds against
sudo apt update
sudo apt install python3 python3-venv python3-dev git ffmpeg \
    build-essential pkg-config libcairo2-dev libpango1.0-dev

# 2. Get the code and install it in a virtual environment (installs the `vidgen` command)
git clone https://github.com/joaopauloschuler/schu-video-generator.git
cd schu-video-generator
python3 -m venv .venv
source .venv/bin/activate
pip install .                  # brings every Python package schu-video-generator uses

# 3. Check it works: render the bundled example as a quick preview
vidgen --version
vidgen render examples/minimal --preview      # -> examples/minimal/output/minimal_preview.mp4

# 4. Optional: LaTeX, only for the `equation` and `equation_derivation` scene types
sudo apt install texlive texlive-latex-extra dvisvgm

# 5. Optional: API keys (add to ~/.bashrc to keep them)
export ELEVENLABS_API_KEY=your_key            # narration (vidgen tts)
export OPENAI_API_KEY=your_key                # generated pictures (vidgen imagegen, default provider)
export OPENROUTER_API_KEY=your_key            # imagegen.provider: openrouter and/or voice.provider: openrouter

# 6. Optional: free local narration with Kokoro (voice.provider: kokoro); Python 3.10-3.12 only
sudo apt install espeak-ng                    # only if vidgen tts says espeak-ng cannot be loaded

# 7. Optional: composed music; the GeneralUser GS SoundFont (32.3 MB) goes to ~/.cache/vidgen
vidgen soundfont fetch                        # or let the first composed render download it

# 8. Optional: 3d and web scenes (headless Chromium through Playwright)
python -m playwright install chromium         # add --with-deps if Chromium's system libraries are missing
```

Other distributions need the same pieces: Python 3.10–3.13 with venv, ffmpeg, and the Cairo and Pango development packages (Fedora:
`sudo dnf install python3-devel ffmpeg-free cairo-devel pango-devel pkgconf-pkg-config gcc`). Each new
terminal needs `source .venv/bin/activate` again before running `vidgen`.
(macOS keeps the SoundFont in `~/Library/Caches/vidgen`).

**Kokoro on Linux.** The `kokoro` package declares Python 3.10–3.12 (on 3.13 it is left out: use
`python3.12 -m venv .venv`). PyPI's Linux PyTorch brings the CUDA libraries along, so the plain
install downloads about 3.3 GB (about 3 GB of it PyTorch, `triton` and the `nvidia-*` packages); with
an NVIDIA GPU, `voice: {device: cuda}` uses them. The first `vidgen tts` downloads the model from Hugging Face (`kokoro-v1_0.pth`,
327 MB, plus ~0.5 MB per voice) into `~/.cache/huggingface/hub` (`HF_HOME` moves it) and, for
English, spaCy's `en_core_web_sm` (13 MB, with pip); later runs need no network. If `vidgen tts`
says espeak-ng cannot be loaded, `sudo apt install espeak-ng`. Japanese voices are not available.

### macOS

`brew install python ffmpeg pkg-config cairo pango`, then the same steps 2–5 as Linux (LaTeX:
[MacTeX](https://www.tug.org/mactex/)).

## Quick start

```
vidgen init my_video            # scaffold video.yaml, extensions/, assets/, .gitignore
                                # (or: vidgen plan outline.md -o my_video  -> a draft from your outline)
cd my_video
vidgen validate                 # check config, scene types, params, assets and audio status
vidgen render --preview         # 854x480 check, timed from word counts -> output/my_video_preview.mp4
vidgen storyboard               # contact sheets of every beat -> build/preview/storyboard/*.png
vidgen lint                     # layout + timing checks: text cut off, too small, low contrast, dead air...
vidgen tts --dry-run            # what would be sent to the TTS (pronunciation applied), how many characters (OpenRouter: est. cost)
vidgen tts                      # generate narration MP3s (only new/changed beats)
vidgen readback                 # speech to text of the MP3s vs the texts: misheard terms, missing words
vidgen imagegen --dry-run       # pictures of generate: params still to make, their prompts and estimated cost
vidgen render                   # final render -> output/my_video.mp4 + .srt (+ my_video_chapters.txt with chapters)
vidgen thumbnail                # output/my_video_thumbnail.png (also written by render with a thumbnail: section)
vidgen export gif --scene intro # exports/my_video_intro.gif
vidgen timings -o film.json     # where every scene, beat and spoken word is, in seconds of the film, for your own scripts
vidgen at 1:23                  # what the film shows then: scene, beat, YAML lines, word, picture (exports/at/)
vidgen slides --final --audio   # exports/my_video_slides.html: the video as a narrated slide deck
vidgen slides --final --format pdf --notes   # exports/my_video_notes.pdf: slides with the narration
vidgen article --final          # exports/my_video_article.md: the video as a page to read, with pictures
```

Edit `video.yaml` (reference: [docs/CONFIG.md](docs/CONFIG.md)) and repeat. Until audio exists,
beats are timed from their word count, so you can lay out the whole video before paying for
narration.

## Commands

| command | |
|---|---|
| `vidgen init DIR [--example minimal\|web-short] [--json]` | create a new project (DIR must not exist or be empty); `web-short`: a vertical film drawn by one `web` page, with two voices and a sound script |
| `vidgen mcp [--root DIR]` | the MCP server (stdio) giving an AI agent's client these commands as tools, inside DIR only (also `vidgen-mcp`) |
| `vidgen plan INPUT [--output DIR\|FILE] [--title TEXT] [--format 16:9\|9:16] [--preset NAME] [--language TAG] [--force] [--json]` | a draft project from a Markdown outline, a plain-text script or a PowerPoint deck (`.pptx`, its speaker notes as narration), deterministic, no AI: scenes chosen from its headings and cues, narration cut into beats, on-screen texts compressed, a `# plan:` reason and `# TODO:`s per scene; prints scenes, estimated length and TODO count, and validates the draft |
| `vidgen guide [TOPIC] [--list] [--json]` | the author guide for AI agents: the short entry page ([AGENTS.md](AGENTS.md)), one topic (`workflow`, `pacing`, `social`, `scenes`, `design`, `actions`, `overlays`, `audio`, `examples`, `outputs`, `troubleshooting`, ...) or the list |
| `vidgen validate [PROJECT] [--json]` | load config and extensions, report every problem (also in every variant, including variants that do not load), estimated length, audio status, generated pictures |
| `vidgen list-scenes [PROJECT] [--brief] [--search WORDS] [--type NAME] [--json]` | scene types (built-in and the project's) with their params; `--brief`: one line per type, name and purpose; `--search`: the same for the types that match every word; `--type`: one type in full with a YAML example |
| `vidgen list-themes [PROJECT] [--swatches PNG] [--json]` | theme presets (built-in and the project's) with colours, type scale, contrast check; `--swatches` draws them all in one PNG |
| `vidgen list-icons [PROJECT] [--search TEXT] [--category NAME] [--sheet PNG [--theme [PRESET]]] [--json]` | icons (built-in and the project's `assets/icons`) with category and tags; `--sheet` draws the listed icons, labelled, into a PNG (`--theme`: in the project's or a preset's colours) |
| `vidgen list-sfx [PROJECT] [--render-dir DIR] [--json]` | sound effects (built-in and the project's `assets/sfx`) with a description of each sound, length, loudness; `--render-dir` writes them as WAV files |
| `vidgen list-pronunciation [PROJECT] [--json]` | schu-video-generator's built-in pronunciation entries per TTS engine and language (Kokoro American English: `epoch`, `README`, `JSON`, ...); in a project, the lists its voices use, what the project replaces or removes and the beats each entry changes |
| `vidgen list-music [PROJECT] [--render-dir DIR] [--json]` | background music beds (built-in, described in words: instruments, key, tempo, chords, mood), the project's pieces (score files in `assets/music`: key, tempo, length, title, description) and its `assets/music` audio files; `--render-dir` writes one loop of each bed as WAV; then the moods and instrument names of composed music (`music: {compose: ...}`) |
| `vidgen music preview [PROJECT] [--mood M] [--seed S] [--bars N] [--key K] [--tempo T] [--out DIR] [--json]` | composes the project's `compose:` music (or a mood) and writes it as WAV and `.mid` to listen to |
| `vidgen music render SCORE.yaml [--out FILE.wav\|FILE.mp3] [--force] [--json]` | plays a score file (music written in YAML: key, tempo, sections, chords, tracks of step patterns, effects such as filter sweeps, ducking, gates, echo and reverb) with schu-video-generator's own instruments and writes a WAV or MP3; also takes a project piece's or a built-in bed's name; an existing file that is not its own unchanged WAV is replaced only with `--force` ([CONFIG](docs/CONFIG.md#score-files-vidgen-music-render)) |
| `vidgen music patches [NAME] [--json]` | describes every score-file instrument and effect in a line, or one with its settings ([CONFIG](docs/CONFIG.md#score-files-vidgen-music-render)) |
| `vidgen music check SCORE.yaml\|AUDIO\|NAME [--narration FILE] [--compare OTHER] [--out DIR] [--json]` | says how a piece will sit under narration — loudness and steadiness, peaks, tempo, loop seam, voice range, bass, highs, key (also chord by chord), whether the lift lifts — with advice naming the score keys to change, a spectrogram PNG and a demo MP3 under a narration sample; `--compare` puts two versions side by side ([CONFIG](docs/CONFIG.md#checking-a-piece-vidgen-music-check)) |
| `vidgen music plan SCORE.yaml\|NAME [--out DIR] [--force] [--max-scene S] [--min-scene S] [--style web\|space\|space-air] [--seed N] [--json]` | proposes a music video's scenes from a score file without playing it: a role per section (intro, verse, build, drop, climax, breakdown, outro), cuts on bar lines (long sections split on a phrase line where the material changes), drops, breaths and silent bars, a colour per scene and the tracks each scene follows (drums pulse the light, melodies leave glints, pads set the glow); `--out` writes and validates a draft project of `web` scenes with a starter page each, or with `--style space` of `space` scenes written in YAML alone (a world by the scene's colour, a camera move by its role, sunrise on a section start), with `--style space-air` scenes in the air and beside giant ships ([CONFIG](docs/CONFIG.md#a-music-video-from-a-score-vidgen-music-plan)) |
| `vidgen music template [BED] [--out FILE.yaml] [--force] [--json]` | lists the built-in beds' score-file templates, or writes one: a close, commented re-creation of the bed to start a piece from ([CONFIG](docs/CONFIG.md#templates-of-the-built-in-beds-vidgen-music-template)) |
| `vidgen studio [PROJECT] [--port N] [--no-browser] [--clean]` | a local music workstation in the browser (127.0.0.1 only): edit a built-in bed as a score, listen, check, A/B versions, variations, listening notes answered by an agent over MCP, export or save to `assets/music/`; `--clean` removes old renders ([CONFIG](docs/CONFIG.md#music-studio-vidgen-studio)) |
| `vidgen music page [--out DIR] [--no-composed] [--json]` | writes the Listen page (default `docs/music`, [this repository's](docs/music/README.md)): a 15 s MP3 and a spectrogram of every bed, clips of all the sound effects and ambience beds, and two composed moods when symusic and the SoundFont are there |
| `vidgen soundfont fetch\|info [PROJECT] [--force]` | the SoundFont composed music is played with: `fetch` downloads GeneralUser GS 2.0.3 into vidgen's cache (SHA-256 checked; `--force` again), `info` shows its path, size, hash, licence and the suggested credit (or the project's `soundfont:` file) |
| `vidgen font fetch FAMILY [PROJECT] [--weight N ...] [--italic] [--force] [--json]` | puts a font of Google Fonts and its licence in the project's `fonts/` folder, for the whole video and its web pages: the regular and bold files, or the weights asked for ([CONFIG](docs/CONFIG.md#fonts)) |
| `vidgen cache [info\|clear]` | vidgen's cache folder: `info` (the default) shows the baked maps of web pages (worlds' surfaces, skies, the ground's height maps; kept so a later page opens faster with the same pixels), their size and limit (`VIDGEN_BAKED_CACHE_MB`, `0` off) and the other folders in it; `clear` removes the baked maps and the ground heights kept for flights |
| `vidgen schema [PROJECT] [--scene TYPE \| --all] [--json]` | JSON Schema of `video.yaml` (params checked per scene type, the project's extension types included), for editors and AI agents |
| `vidgen tts [PROJECT] [--dry-run] [--force] [--beat ID ...] [--voice NAME ...] [--variant NAME \| --all-languages] [--json]` | generate missing/stale narration into `audio/` (ElevenLabs, `ELEVENLABS_API_KEY`; or OpenRouter with `voice.provider: openrouter`, `OPENROUTER_API_KEY`); `--dry-run` needs no key (shows each beat's voice and characters per voice; OpenRouter: provider, model, voice and an estimated cost with its basis); `--force` keeps a copy of each take it replaces in `audio/.rejected/` |
| `vidgen script [PROJECT] [--variant NAME] [--format md\|txt] [--output FILE \| --compare FILE \| --apply FILE [--beat ID]] [--json]` | the whole narration on one page (each beat's speaker, words, seconds, recorded or not, text, and what the voice gets when that differs), to approve the words before `vidgen tts` or to read them aloud; prints it, or writes `--output`; `--compare` reads an edited page back and lists the changed beats and the characters to voice again, `--apply` writes those texts into the YAML ([CONFIG](docs/CONFIG.md#the-whole-narration-on-one-page-vidgen-script)) |
| `vidgen narration import PATH [PROJECT] [--beat ID ...] [--variant NAME] [--dry-run] [--json]` | put your own recordings in `audio/`: a folder of files named by beat id (`intro_b1.wav`; mp3, wav, m4a, flac, ogg), one such file, or one long recording of the script, which is transcribed (`stt:`) and cut into beats; `audio` itself: the recordings saved there that are not MP3s yet; `vidgen tts` then leaves those beats alone |
| `vidgen imagegen [PROJECT] [--dry-run] [--force] [--scene ID ...] [--variant NAME] [--json]` | generate the missing pictures of `generate:` params into `assets/generated/` (OpenAI Images, `OPENAI_API_KEY`; or OpenRouter, `OPENROUTER_API_KEY`); `--dry-run` needs no key and shows prompts and an estimated cost with its basis; `--force` keeps a copy of a different picture it replaces in `assets/generated/.replaced/` |
| `vidgen readback [PROJECT] [--variant NAME] [--beat ID ...] [--max-wer RATE] [--force] [--json]` | transcribe the narration MP3s (speech to text, `stt:`; cached in `build/readback/`) and compare them with the beat texts: word error rate per beat, words expected vs heard, a suggested fix for each (e.g. a pronunciation entry), terms misheard in several beats |
| `vidgen subtitles [PROJECT] --variant NAME [--preview] [--output-dir DIR] [--json]` | the variant's translated subtitles for the rendered base video, without rendering or voicing the variant: `<output>[_preview].<language>.srt` and `.vtt` beside it |
| `vidgen dub-track [PROJECT] --variant NAME [--max-speed X] [--format m4a\|mp3\|wav] [--preview] [--output-dir DIR] [--json]` | the variant's narration with the base video's music and effects as one audio file as long as the rendered base video (YouTube's extra audio languages), `<output>[_preview].<language>.m4a` beside it; lines too long for their beat play faster, by default at most 1.2 times |
| `vidgen translate-template [PROJECT] [--variant NAME] [--language TAG] [--output FILE] [--json]` | write or update the variant's translation file: every text to translate with its source, keeping existing translations (stale / moved / obsolete marked); `--lang pt-BR` alone starts a new variant and prints its `variants:` entry |
| `vidgen render [PROJECT] [--preview\|--draft] [--scene ID ... \| --only ID ...] [--variant NAME ... \| --all-variants \| --all-languages] [--no-audio] [--keep-going] [--max-scenes N] [--jobs N\|auto] [--frames] [--frames-per-beat N] [--force] [--dry-run] [--guide-passes [LIST]] [--intermediate lossless\|compact] [--clean-intermediates] [--output-dir DIR] [--json]` | render the scenes that changed (reusing current renders, e.g. the storyboard's) and join the video; `--dry-run` only says which scenes, why and roughly how long; `--guide-passes` also draws the depth, outline and mask videos of every `3d` scene; `--intermediate compact` / `--clean-intermediates` keep `web` and `3d` frames clips small or delete them once used |
| `vidgen storyboard [PROJECT] [--scene ID ...] [--per-beat N] [--variant NAME ... \| --all-variants] [--preview \| --final] [--width PX] [--changes] [--jobs N\|auto] [--force] [--json]` | contact sheets (PNG) of the video's stills with labels and narration, to review a video without watching it; `--changes`: only before/after pairs of the stills that differ from the last storyboard |
| `vidgen animatic [PROJECT] [--variant NAME] [--no-audio] [--captions \| --no-captions] [--jobs N\|auto] [--output-dir DIR] [--json]` | `<output>_animatic.mp4`: the storyboard's stills held in time with the narration, with the video's audio and the subtitles drawn on; joined by ffmpeg in seconds when the stills are current (see [docs/CONFIG.md](docs/CONFIG.md#animatic-vidgen-animatic)) |
| `vidgen lint [PROJECT] [--scene ID ...] [--rule NAME ...] [--variant NAME ... \| --all-variants \| --all-languages] [--preview \| --final] [--fail-on SEVERITY] [--jobs N\|auto] [--force] [--readback] [--json]` | check the layout at the end of every beat (text off the frame or in the margins, overlapping or covered text, a callout label touching other text, text too small, low contrast, too many words) and the timing (narration too fast/slow, dead air, animations overrunning their narration or squeezed into a short beat), and the narration heard differently from its text (`readback`, after `vidgen readback`; `--readback`: also transcribe and flag unclear words); exit code 1 on errors |
| `vidgen still [PROJECT] --scene ID (--at SECONDS \| --frame N \| --count N)... [--size final\|preview\|draft\|WxH] [--variant NAME] [--out FILE\|DIR] [--sheet FILE [--columns N]] [--exact] [--transparent] [--data KEY=VALUE]... [--json]` | single frames (PNG) of a `web` scene's page at exact times without rendering the scene: the picture the render draws for that frame; several in one browser, a contact sheet on request (`exports/stills/`) |
| `vidgen motion check [FILE\|PROJECT] [--source auto\|video\|scenes] [--variant NAME] [--preview \| --draft] [--out DIR] [--no-strips] [--threshold NAME=VALUE ...] [--subject SCENE ...] [--loop] [--fail-on SEVERITY] [--json]` | watches a rendered video (a file, a project's render, or its scene clips) at 160 px wide without rendering anything: black or blank frames inside a scene, one- and two-frame flashes and drop-outs, flicker, popping regions, strobing, flashing that can trigger seizures (more than three flashes in a second over a quarter of the frame: an error, so exit code 1; no finding does not mean the video is safe), frozen stretches and brightness jumps at cuts, with time, frame, scene and severity (pulses on the score's hits and notes are info) and a contact strip PNG per finding, and the most flashes in any second; `--loop` also checks the end of a video that repeats against its start; dark (space) frames also at 640 px: star fields are not blank, over-exposed discs, shimmering stars, banding, empty frames, a subject lost in the dark ([CONFIG](docs/CONFIG.md#motion-check-vidgen-motion-check)) |
| `vidgen parts [NAME ...] [--kind KIND] [--list] [--out FILE] [--size WxH] [--columns N] [--time-limit S] [--json]` | a labelled contact sheet (PNG) of the ready-made three.js parts for `web` scenes, each tile with its name and the one line that uses it, drawn in one browser; `--list` names them without drawing ([CONFIG](docs/CONFIG.md#ready-made-parts-vidgen-parts)) |
| `vidgen space-page [PROJECT] --scene ID [--out FILE] [--force] [--json]` | writes the page a `space` scene draws as a `web` scene's script (`extensions/<id>.js`) and prints the `web` scene that replaces it: the same picture, to go on in code ([CONFIG](docs/CONFIG.md#space)) |
| `vidgen thumbnail [PROJECT] [--variant NAME ... \| --all-variants] [--preview] [--scene ID [--beat ID\|N] [--at S] [--no-overlays]] [--jpeg] [--jobs N\|auto] [--output-dir DIR] [--json]` | write `<output>_thumbnail.png` from the `thumbnail:` config (a designed card, or a scene's frame) or the frame `--scene` names, a 320 px copy to look at, and legibility checks |
| `vidgen publish [PROJECT] [--variant NAME] [--output-dir DIR] [--json]` | write the final video's upload texts for YouTube (title, description with links, chapters, credits and references, tags) to `<output>_publish.txt` and check what is still missing; uploads nothing ([CONFIG](docs/CONFIG.md#upload-texts-publish-vidgen-publish)) |
| `vidgen export gif\|clip [PROJECT] [--scene ID] [--from TIME] [--to TIME] [--variant NAME] [--preview] [--width PX] [--fps F] [--max-mb MB] [--with-audio] [--output FILE] [--output-dir DIR] [--json]` | a scene or part of the rendered video as a palette GIF (`--max-mb`: lower frame rate / width until it fits) or an MP4 clip, in `exports/` |
| `vidgen timings [PROJECT] [--variant NAME] [--preview] [--output FILE] [--json]` | where every scene, beat, line and spoken word of the film is, in seconds, before a render: a table, or a JSON file for scripts that time pictures and sounds by the voice ([CONFIG](docs/CONFIG.md#the-films-times-vidgen-timings)) |
| `vidgen at [PROJECT] TIME [TIME ...] [--around SECONDS [--count N]] [--preview] [--variant NAME] [--output-dir DIR] [--json]` | what the rendered film shows at a time (`83.5`, `1:23.5`): the scene, the beat, the lines of the YAML they are written on, the word being said and the picture in `exports/at/`; `--around` adds a sheet of the frames before and after ([CONFIG](docs/CONFIG.md#a-moment-of-the-film-vidgen-at)) |
| `vidgen gallery [PROJECT] [--output DIR] [--types T,T] [--formats 16:9,9:16] [--theme PRESET] [--clips \| --no-clips] [--jobs N\|auto] [--force] [--json]` | render every scene type's sample (from the author guide; a project's own types from its `video.yaml`) at 16:9 and 9:16 into a Markdown gallery: an index, a page per type (stills, GIF, YAML, params, targets); the types drawn in a web page (`web`, `3d`, `space`) and the showcases using them go to its `web/` folder, a gallery with its own index; default `docs/gallery` ([this repository's](docs/gallery/README.md), [its web scenes](docs/gallery/web/README.md)) |
| `vidgen character NAME [PROJECT] [--variant NAME] [--png [FILE]] [--facing right\|left]` | print a character of `characters:` (its `look:` and colours); `--png` writes one still of it (default `exports/character_<name>.png`; never over a file the project uses) |
| `vidgen character-sheet [NAME] [PROJECT] [--all] [--variant NAME] [--output FILE] [--json]` | every pose, expression and mouth shape of a character on one PNG (`exports/character_sheet_<name>.png`); no NAME: one sheet per character |
| `vidgen direct [PROJECT] [--print] [--scene ID] [--variant NAME] [--json]` | the looks, reactions, gestures and close-ups `auto_direct` adds to the beats of `stage` scenes; `--print` writes them as YAML to paste into `video.yaml` |
| `vidgen screenplay INPUT [--out DIR\|FILE] [--cast FILE] [--species NAME ...] [--seed S] [--force] [--json]` | a cartoon project from a screenplay (no AI): one `stage` scene per `# Scene:` heading (`set:` line: background or a room, props and furniture, marks), a `card` per `# Card:` heading, one beat per `NAME (manner): line` or narrator paragraph, `[stage directions]` mapped to walks, entrances, exits, jumps, looks, gestures and effect symbols (others kept as `# TODO:`), generated looks (well contrasted; `--species`: animals) and voices for undeclared characters (`--cast`: include a series' cast and sets), `auto_direct: true`; validates the project |
| `vidgen cast --random N [--seed S] [--species NAME ...] [--out FILE] [--provider P] [--json]` | write N original characters that differ clearly (silhouette, colours, accessories, voice kind and voice) as an include file (`cast.yaml`) for `include:` or `vidgen screenplay --cast`; the same seed gives the same cast |
| `vidgen slides [PROJECT] [--format html\|pdf] [--variant NAME] [--preview \| --final] [--mode beat\|scene] [--per-beat N] [--overlays \| --no-overlays] [--no-dedupe] [--image-format webp\|jpeg\|png] [--quality Q] [--max-width PX] [--audio] [--separate] [--notes] [--title-page] [--paper a4\|letter] [--output FILE] [--jobs N\|auto] [--force] [--output-dir DIR] [--json]` | one self-contained HTML slide deck in `exports/`: a slide per beat (or scene) from the stills, the narration as speaker notes, keyboard navigation, overview, fullscreen, optional narrated play mode; `--separate`: the pictures in a folder beside it, where only its own files are replaced or deleted; `--format pdf`: a PDF (slide pages or `--notes` pages, `--title-page`, bookmarks by chapter) |
| `vidgen article [PROJECT] [--format md\|html] [--video-url URL] [--variant NAME] [--preview \| --final] [--output FILE] [--jobs N\|auto] [--force] [--output-dir DIR] [--json]` | the video as a page to read in `exports/`: chapters and scene titles as headings, a picture per scene, the narration as paragraphs (a dialogue with names), the references; Markdown with the pictures in a folder beside it, or one HTML file; `--video-url`: a link to the video and, for YouTube, to each heading's time ([CONFIG](docs/CONFIG.md#article-vidgen-article)) |
| `vidgen player [PROJECT] [--variant NAME] [--preview] [--embed] [--output FILE] [--output-dir DIR] [--json]` | the rendered video as a page for its viewers in `exports/` that works offline: chapters, a transcript to search, and a stop at each `quiz` scene, answered with buttons, with a score at the end (`--embed`: with the video inside, one file to send) |
| `vidgen review [PROJECT] [--variant NAME] [--preview \| --animatic [--jobs N\|auto]] [--embed] [--output FILE] [--notes FILE [--apply]] [--output-dir DIR] [--json]` | a page in `exports/` to watch the rendered video in and pin notes to its beats (`--embed`: with the video inside, one file to send); `--notes FILE` reads the downloaded notes: the scene, beat, time and text each is about, and whether the text changed since; `--animatic` reviews the animatic before the voice is paid for, with a field to change the words, which `--notes FILE --apply` writes into the YAML |

`PROJECT` is a project folder or its config file (default: the current folder).
`render` and `thumbnail` write the MP4, SRT, chapter list and thumbnail into `<project>/output/`
(`output_dir:` in `video.yaml`, relative to the project folder, or `--output-dir DIR`, relative
to the current directory, puts them elsewhere; `export`, `review`, `player`, `slides` and `article` read them from there with
the same flag); `build/` and `exports/` do not move.
`render` renders only the scenes whose render is missing or out of date (their config, audio,
assets, extensions, a file that extension code opens or schu-video-generator changed: the same check as `storyboard`), so a render after a
storyboard of the same format just joins. Options: `--dry-run` renders nothing and says which
scenes would be rendered, why and roughly how long each takes; `--force` renders every scene again;
`--preview` uses the `preview` resolution; `--draft` makes a fast draft (about 8 fps, 240p, no
idle motion, wind, shadows, particles or light grade, every timing and position kept;
`<output>_draft.mp4` from `build/draft/`, see [docs/CONFIG.md](docs/CONFIG.md#drafts-vidgen-render---draft)); `--scene ID` re-renders only those
scenes and re-joins with the existing renders of the others; `--only ID` makes a video of just those scenes with
their sound (`exports/<output>_only_<id>.mp4`), draws no other scene and leaves the film as it is
([docs/CONFIG.md](docs/CONFIG.md#some-scenes-with-their-sound-vidgen-render---only)); `--variant NAME` applies a named
variant (e.g. vertical 1080x1920; repeatable, and `--all-variants` renders the base config and every
variant); `--no-audio` leaves the narration out (timing is unchanged);
`--keep-going` renders the remaining scenes after a failure; `--max-scenes N` renders at most N
scenes and stops without joining when more are left (run it again to go on,
or with `--force` or `--scene` the command it prints: every finished scene's render is kept, also
after an interrupted run — a long final render in steps that each fit a time limit); `--intermediate compact` keeps the frames `web` and `3d` scenes draw about 4.6
times smaller (H.264 4:4:4 and a lossless alpha stream instead of lossless FFV1, about 26 MB per
second at 720p for a WebGL page) and `--clean-intermediates` deletes each scene's frames clip once
the scene is rendered (also `render:` in the config; the render warns when the disk may be too
small and prints the build folder's size, see [docs/CONFIG.md](docs/CONFIG.md#intermediate-files-and-disk-render)); `--jobs N` renders N scenes in
parallel (`--jobs auto`: as many as the available memory, 1.5 GB per job, and the CPU cores allow;
it prints its choice, see [docs/CONFIG.md](docs/CONFIG.md#parallel-renders---jobs)); `--frames` also saves a PNG still of the last frame of every beat (`--frames-per-beat
N`: N evenly spaced stills per beat) in `build/<final|preview>[_<variant>]/frames/<scene>/`,
with an `index.json` (beat, time, path) — a way to look at a render without playing it, see
[docs/CONFIG.md](docs/CONFIG.md#frame-stills-vidgen-render---frames) — and, for the same frames,
`build/.../layout/<scene>.json`: every visible text/shape/image with its pixel box, font size in
px, colours and opacity ([layout dump](docs/CONFIG.md#layout-dump-buildlayoutscenejson)). Errors are printed as `error: ...` with exit code 1 (130 after Ctrl+C).
`--json` prints one machine-readable JSON document on stdout instead (problems with their
config location, scene types with params/defaults/docs, output paths and per-scene durations;
errors too, with a non-zero exit code) — for scripts and AI agents. The shapes are documented
in [docs/CONFIG.md](docs/CONFIG.md#json-output---json).
`vidgen storyboard` writes contact sheets to `build/<preview|final>[_<variant>]/storyboard/`:
`video-<page>.png` (the whole video, split into pages of bounded size) and
`scenes/<scene>-<page>.png` (one scene, larger stills); each still is labelled `beat @ time`
with the beat's narration under it. It renders (preview format by default, with stills) only
the scenes whose stills are missing or out of date, so after `vidgen render --preview --frames`
or an earlier storyboard it is quick; see
[docs/CONFIG.md](docs/CONFIG.md#storyboard-vidgen-storyboard).
`vidgen lint` checks the same stills and each scene's activity over time
(`build/.../activity/<scene>.json`: beat timings, every `play`, a per-frame change signal),
rendering only what is missing or stale like the storyboard, and prints one line per problem
with the still to look at; thresholds and
severities are set in an optional `lint:` section, findings a scene means to have are skipped
with its `lint_ignore`; see [docs/CONFIG.md](docs/CONFIG.md#lint-vidgen-lint).
`vidgen schema > video.schema.json` writes a JSON Schema (draft 2020-12) that editors and
agents can check `video.yaml` against before running `vidgen validate`; see
[docs/CONFIG.md](docs/CONFIG.md#json-schema-vidgen-schema).

## Project layout

```
my_video/
  video.yaml          # the config
  extensions/         # optional: your own scene types, helpers, hooks (*.py)
  assets/             # images, code files, ... referenced from params
    icons/            # optional: your own icons <name>.svg (+ icons.json with tags)
  translations/       # optional: translation files of language variants (vidgen translate-template)
  audio/              # generated narration: <beat_id>.mp3 + .hash (keep it; it cost money)
  build/              # intermediate render files, --frames stills + layout, storyboards (safe to delete)
  exports/            # vidgen export: GIFs and clips; vidgen at: pictures at a time (at/); vidgen render --only: some scenes with sound; vidgen slides: HTML and PDF decks; vidgen article: a page to read; vidgen player: a page to watch and answer; vidgen review: pages for notes
  output/             # the deliverables (output_dir: or --output-dir moves them):
                      #   my_video.mp4 .srt _chapters.txt _thumbnail.png, my_video_preview.mp4 ...
```

## Examples and docs

- [examples/minimal](examples/minimal) — the core built-in scene types (title, bullets, icon
  grid, charts, image, quote, equation, code, cards) and beat actions, no Python:
  `vidgen render examples/minimal --preview [--variant vertical]`; burned-in captions with
  `--variant subtitled`, 9:16 karaoke captions with `--variant social`, a partly translated
  Brazilian Portuguese version with `--variant pt` (`examples/minimal/translations/pt.yaml`),
  narration through OpenRouter with `--variant openrouter` (`vidgen tts examples/minimal
  --dry-run --variant openrouter` shows the model, voices and estimated cost).
- [examples/gallery](examples/gallery) — every other built-in scene type once (stat, stats, levels, ranges, waterfall, chapter,
  comparison, table, timeline, diagram, process, sequence, chat, quiz, excerpt, photos, image compare, network, scatter, histogram, box plot, pie, icon array, heatmap, map,
  screenshot, video clip, equation derivation, code walkthrough), overlays (a watermark, a
  lower third, a progress bar, a chapter indicator), sound effects, a ducked music bed,
  transitions (crossfades, colour fades, a push, a wipe), two carried objects, four chapters
  (in the MP4 and `gallery_preview_chapters.txt`) and a designed thumbnail:
  `vidgen storyboard examples/gallery [--variant vertical]`, `vidgen render examples/gallery --preview`,
  `vidgen thumbnail examples/gallery`, `vidgen export gif examples/gallery --preview --scene share`,
  `vidgen slides examples/gallery` (an HTML deck with an overview by chapter),
  `vidgen slides examples/gallery --format pdf --notes` (a PDF with notes pages and chapter bookmarks).
- [examples/custom_scene](examples/custom_scene) — "How a bicycle gear works": built-ins plus a
  custom scene type with a helper module, a project icon, a vertical variant and a hook.
- [examples/kphi3](examples/kphi3) — a real 4-minute paper video whose eight bespoke scenes all
  live in its `extensions/` folder (narration MP3s included, so it renders without a key).
- [examples/plan](examples/plan) — `outline.md`, a 2½-minute explainer outline, and the draft
  `video.yaml` that `vidgen plan examples/plan/outline.md -o examples/plan/video.yaml --force`
  writes from it (unedited: 19 scenes with chapters, no `vidgen lint` findings; the `# TODO:`s
  are what an author still has to do).
- [examples/svg_character](examples/svg_character) — a cartoon character drawn from an SVG file
  split into parts by element ids (`vidgen character sprout examples/svg_character --png`), on a
  `stage` with a generated character.
- [examples/cartoon](examples/cartoon) — "The Box Kite", a 54-second cartoon with two original
  characters voiced by Kokoro: marks, depth, a wide stage with `follow`,
  close-ups, reactions and pauses (`vidgen character-sheet --all examples/cartoon`,
  `vidgen storyboard examples/cartoon`, `vidgen lint examples/cartoon`: no findings).
- [examples/screenplay](examples/screenplay) — "The Humming Box", a screenplay with three original
  characters (`humming_box.md`); `vidgen screenplay examples/screenplay/humming_box.md --out
  humming_box` makes a 53-second, two-scene cartoon project from it that validates and lints clean.
- [examples/cartoon_series](examples/cartoon_series) — two short episodes of "Nib and Olla" that
  include one shared cast (`shared/cast.yaml`) and two sets (`shared/sets.yaml`), each episode
  overriding the light, a prop or a character for itself; both validate and lint clean.
- [examples/cartoon-music-box](examples/cartoon-music-box) — "The Humming Box" after hand editing: automatic
  directing, shots, sitting, a prop picked up and given, sunset to night, wind, a laugh and a
  gasp, an overlap and an interruption, speaker-coloured captions, background music; about 58 s.
- [examples/cartoon-rain-check](examples/cartoon-rain-check) — "Rain Check", a weather cartoon from
  its screenplay (`rain_check.md`) after hand editing: a picnic basket, a napkin handed over and
  blown away, an umbrella opened too late and lost to a gust, visible wind, rain that stops at the
  ground and under the tree with a rain sound bed, puddles, light from day to storm grey to night
  with stars, an overlap, an interruption, a comic sting and a pull-back, composed music
  (`playful`, `tense` for the storm, `sleepy` at night, a pause before the last line); about
  94 s with Kokoro narration.
- [examples/cartoon-muffin-mystery](examples/cartoon-muffin-mystery) — "The Muffin Mystery", an
  indoor cartoon from its screenplay (`muffin_mystery.md`) after hand editing: a title card and an
  iris in, a furnished room with a door (entering and leaving through it), a dog character in an
  armchair, effect symbols (hearts, Zs, an exclamation mark, sweat), a run, a jump, walking towards
  the camera behind and in front of the furniture, a close-up in the front view, evening fading to
  night, an iris out on the dog and an end card; about 70 s with Kokoro narration.
- [examples/cartoon-rainbow-ride](examples/cartoon-rainbow-ride) — "The Rainbow Ride", a cartoon
  from its screenplay (`rainbow_ride.md`) after hand editing: a robot on wheels in a party hat
  watering an apple tree (an apple falls on its head: dizzy), a fox riding a bicycle, birds, a
  passing storm with lightning, thunder and a rainbow, then an owl's cottage with a burning
  fireplace, a steaming kettle, a running clock, a knock at the door, a gift opened (blushing) and a
  lamp switched on at nightfall; birdsong, rain, fire and room-tone beds, the `cartoon` music bed;
  about 94 s with Kokoro narration.
- [examples/platform-story](examples/platform-story) — "Nutmeg and the Moon Picnic", a platform
  story on three levels written as small maps: a little mouse skips along collecting coins,
  climbs a ladder to a plank for a golden key, jumps over gaps, opens a locked garden gate, asks a
  grumpy snail nicely to let her pass, catches stars in mid-air and hops up the clouds to her
  granny's picnic; the camera follows her, close-ups for the dialogue, the automatic jump, coin
  and door sounds, the `cartoon` music bed and a 9:16 variant with `character_size: large`;
  about 2:50 at preview.
- [examples/iso-story](examples/iso-story) — "Hazel and the Lamp by the Bridge", an isometric
  story in a village by a stream and in a room: a little rabbit sees that the lamp by the bridge
  is dark on a rainy evening while her friend is still across the stream, fetches the lamp key
  from the old bear who keeps it (he has a cold), lights the lamp so her friend finds the bridge,
  and gives the key back the next morning, when the rain has made her flower bed bloom; walks
  along routes, a meeting, a door, close-ups and two-shots, name tags in the wide views,
  morning, evening rain and night, footsteps, birdsong, rain and crickets, the `cartoon` music
  bed and a 9:16 variant; about 3:00 with Kokoro narration.
- [examples/iso-web-page](examples/iso-web-page) — "What happens when you open a web page", a
  tech explainer in isometric diagrams: the browser asks DNS for the address, the request
  crosses to a load balancer and one of two app servers, which asks the cache before the
  database; each block grows in on the word that names it, packets run along the connectors, the
  camera focuses on a cache miss (the database takes 40 ms) and then a hit, and the browser's
  rendering steps (DOM, styles, layout, paint) are pulled apart as a stack; terms in their
  colours, karaoke captions, a 9:16 variant; about 2:00 with Kokoro narration.
- [examples/gradient-descent](examples/gradient-descent) — "Gradient descent, one step at a
  time", a maths-and-code explainer: a dot tracing a loss curve with its tangent and a live
  gradient label, the update rule with its symbols in the concepts' colours, the first steps as
  jumps on a number line, the signed area under the gradient equal to the change in loss, the
  gradient as a vector at a right angle to the dashed contour line, a loop morphing into a loop
  with a tolerance, a Python session beside the code, and a loss chart changing with the
  learning rate (the axis rescales as it diverges); actions on spoken words and karaoke captions
  in the concepts' colours, a 9:16 variant; about 3:00 with Kokoro narration.
- [examples/host-explainer](examples/host-explainer) — "Why Bread Rises", an explainer presented by
  an original mouse host beside bullets, a bar chart, a process and a text card: it walks in,
  points at each new item and bar and cheers as the dough rises (`auto_direct`), points at the oven
  with a pointer line, crosses to the other side (the content slides over) and walks off; lines
  said with feeling (`emotion:`), composed music in the `curious` mood; about 66 s with Kokoro
  narration.
- [examples/gps-time-of-flight](examples/gps-time-of-flight/README.md) — "How GPS finds you", a
  one-minute science explainer whose music is an original score file an AI author made from the
  `momentum` template in nine checked steps, now the built-in bed `music: time_of_flight`; the
  README has the iteration log and the piece's check report; about 89 s with Kokoro narration.
- [examples/gene-to-secreted-protein](examples/gene-to-secreted-protein/README.md) — "From gene to
  secreted protein", a university-level cell-biology explainer following α1-antitrypsin from its
  gene to the blood: a zoom from the tissue into the nucleus, transcription, capping, splicing,
  polyadenylation and export up close, translation, SRP targeting to Sec61, N-glycosylation and
  calnexin in the ER, the route through the Golgi to secretion across the whole cell, an
  exocytosis close-up and the IL-6–STAT3 pathway that raises its synthesis; references, karaoke
  captions, the `discovery` bed, a 9:16 variant; about 3:34 with Kokoro narration.
- [examples/cystic-fibrosis](examples/cystic-fibrosis/README.md) — "Cystic fibrosis: from a family
  to a diagnosis", a university-level medical-genetics explainer: a pedigree in NSGC symbols with
  the modes of inheritance tested (only autosomal recessive fits), obligate carriers, a Punnett
  square of two carriers, the brother's carrier probability 2/3 and the risk 1/150 for his child,
  *CFTR* at 7q31.2, c.1521_1523del p.(Phe508del) on the real coding sequence, an NGS carrier test
  and the carrier frequency from Hardy–Weinberg; references, karaoke captions, a 9:16 variant;
  about 4:12 with Kokoro narration.
- [examples/radioactive-decay](examples/radioactive-decay/README.md) — "Half-life: how radioactive
  decay keeps time", a physics explainer with plots and calculations: a Monte Carlo of 1000 and 20
  nuclei growing beside the exponential law, counts with √N error bars on a log axis and an
  exponential fit with its band and residuals, the half-life worked out from the fitted decay
  constant with its uncertainty, and carbon-14 dating; seeded data from `make_data.py`, a 9:16
  variant; about 2:52 with Kokoro narration.
- [examples/mars-transfer](examples/mars-transfer/README.md) — "How to get to Mars", an orbital
  mechanics explainer: why a rocket cannot fly straight there (a radial burn bent by the Sun's
  gravity), the Hohmann transfer with Δv₁ 2.94 and Δv₂ 2.65 km/s, 259 days and Mars 44° ahead at
  departure, the transfer time and phase angle worked out, the 3.59 km/s departure burn from low
  Earth orbit (the Oberth effect), and the Earth and Mars on 28 October 2026 from JPL's elements
  with the next window and opposition; a 9:16 variant; about 3:43 with Kokoro narration.
- [examples/higgs-discovery](examples/higgs-discovery/README.md) — "How the Higgs boson was
  found", a particle-physics explainer: the Standard Model with the Higgs boson's couplings, gluon
  fusion through a top-quark loop, the predicted decay modes, H → γγ through top and W loops, a
  simulated diphoton event in a schematic detector, the photons' invariant mass worked out
  (125 GeV), a simulated spectrum with its bump, fit and local significance, four leptons, what
  five sigma means, and the announcement of 4 July 2012; a 9:16 variant; about 3:49 with Kokoro
  narration.
- [examples/3d-short](examples/3d-short/video.yaml) — "Two friends and a ball", a 9:16 Short of
  about 15 s in one `3d` scene: shapes, two stand-ins who walk and turn to each other, a ball that
  appears, rolls and glows, four camera moves on spoken words, karaoke captions, and its guide
  passes (depth, outline, mask).
- [examples/web](examples/web/README.md) — "Where rain comes from", three short `web` scenes
  written as web pages: an HTML and CSS page whose cards come in on narration beats, a canvas
  drawing of a rain gauge with its text declared to lint, and a three.js planet written by hand; 16:9
  and a 9:16 variant, about 50 s with Kokoro narration.
- [examples/three-finish](examples/three-finish/README.md) — "A still life in metal", one silent
  6 s `web` scene finished with vidgen's module `vidgen/three-finish`: brass gears and metal spheres
  in a baked studio, a focus pull, a fast gear in motion blur, bloom, ACES, a grade, vignette,
  grain, FXAA.
- [examples/signal-fire](examples/signal-fire/README.md) — "Signal Fire", 27 s with no narration:
  an original orchestral cue written with dynamics, hairpins and slurs (strings, horns, trumpet,
  low brass, choir, timpani rolling into the hit, taikos, cymbals, tam-tam) and a three.js night of
  standing stones around a fire that reads the score through `ctx.music` (embers on the cellos'
  notes, a beam on the trumpet's pitch, flashes on the taikos), finished with `vidgen/three-finish`.
- [examples/escapement](examples/escapement/README.md) — "Escapement", the published 3:11
  clockwork music film, source only: an original 26-track score in D minor at 120 BPM and twelve
  three.js `web` scenes of a watch movement in brass, rhodium, blued steel and ruby whose going
  train turns at its real gear ratios and ticks on the beat (the beats read from the score through
  `music_data`), an exploded view at the climax and one silent bar where everything stops; the
  film's own depth of field, motion blur and finishing (the final render takes
  about 1 h 30 min to 2 h on 2 cores, `vidgen still` and `--draft` for quick looks).
- [examples/parallel-space](examples/parallel-space/README.md) — "Parallel Space", a 3:05
  music film, source only: an original hybrid cinematic / trance score at 138.46 BPM in F# minor
  for vidgen's own synthesizer (men's choir, strings, horn, organ, synth drums and supersaws) and
  eleven three.js `web` scenes of a flight through space and parallel realities, among them a
  mirror corridor of nine receding copies of the flight, composed from vidgen's building blocks
  `vidgen/three-kit` and `vidgen/music-time`, with an opening title and an end card from
  `vidgen/title-cards`; the pictures follow the music through `music_data`
  (the final render takes
  about 1 h on 2 cores, `vidgen still` and `--draft` for quick looks).
- [examples/wormhole-drive](examples/wormhole-drive/README.md) — "Wormhole Drive", a 3:00
  4K music film, source only, made in the spirit of Parallel Space: an original driving techno
  score at 138.46 BPM in B minor for vidgen's own synthesizer (synth drums, sub and acid bass,
  supersaw stabs, a low lead) and thirteen three.js `web` scenes of a flight through space in one
  module — a hero of light lines, a ring tunnel, a close spiral galaxy, a ray-traced wormhole, a
  pulsar, a ring nebula and a galaxy reveal — built on `vidgen/three-kit`, `vidgen/three-finish`,
  `vidgen/space-sky`, `vidgen/space-phenomena` and `vidgen/title-cards`; the pictures follow the
  music through `music_data`, every scene cut on a bar line.
- [examples/morning-drive-first-light](examples/morning-drive-first-light/README.md),
  [examples/morning-drive-the-long-dawn](examples/morning-drive-the-long-dawn/README.md) and
  [examples/morning-drive-twin-dawn](examples/morning-drive-twin-dawn/README.md) — the three
  "Morning Drive" films, "First Light", "The Long Dawn" and "Twin Dawn": 3:00 1080p music films,
  source only, one example each, on three slow G-minor scores at 69.23 BPM for vidgen's own choir
  and synthesizer (no beat; a mixed choir, women's and men's voices, a drone, pads, cellos)
  written by small Python composing scripts, and three.js flights through star-forming clouds
  toward a G-major daybreak, every scene cut on a bar line; The Long Dawn's pictures follow
  per-frame music features measured from its score by a script included.
- [examples/deep-space-flight](examples/deep-space-flight/README.md) — "Deep Space Flight", a 3:00
  1080p music film, source only: a drumless G-minor trance score at 138.46 BPM for vidgen's own
  synthesizer, written by a small Python composing script, and thirteen three.js scenes of a slow
  flight past a ring nebula, a supernova remnant, gas pillars, galaxies and a dark cloud, the camera
  flown with roll and pitch only; every scene cut on a bar line.
- [examples/sunrise-on-every-world](examples/sunrise-on-every-world/README.md) — "Sunrise on Every
  World", a 40 s portrait (9:16) music film that loops perfectly, source only: the Sun rising on
  Mars, Titan, Saturn, Uranus, Earth, the Moon and Venus, every sky computed from that world's own
  air by `vidgen/space-air` over `vidgen/space-sea`, `space-land` and `space-clouds` (a table of
  what is real and what is approximated in its README), Saturn's rings traced from their measured
  radii and depths; a looping D-major score at 90 BPM for vidgen's men's choir, low strings and
  horns, seven `web` scenes of one page cut on the bar lines, and a script that measures the
  loop's seam in picture and sound (the final render takes about 1 h on 2 cores).
- [examples/sunrise-on-every-world-long](examples/sunrise-on-every-world-long/README.md) — "Sunrise
  on Every World", the 3-minute landscape (16:9) film grown from that loop, source only: a whole
  sunrise in one continuous shot on each of Mars, Saturn, Titan, Venus, Jupiter, Uranus and the
  Earth, each sky from that world's own air (the science tables in its README, Jupiter's cloud
  tops added), match cuts that keep the Sun in the same place on screen across worlds, a 68-bar
  D-major score at 90 BPM for vidgen's men's choir, low strings, horns and percussion, seven
  `web` scenes of one page, and a Node script that measures the Sun's place at every cut.
- [examples/climbing-from-saturn](examples/climbing-from-saturn/README.md) — "Climbing from
  Saturn", a 3:00 landscape (16:9) music film, source only: one continuous flight from between
  Saturn's cloud decks, with lightning below, up through the ammonia cloud into a blue hydrogen
  sky, north under the rings' arch, out of the gas to their sunlit face and down to skim the A
  ring's ice, where Saturn rises over its rings; heights and pressures from a derived profile,
  the rings traced from their measured radii and depths (a table of claims, values and sources
  in its README); a 54-bar score at 72 BPM for vidgen's men's choir, low strings, horns and
  percussion, eight `web` scenes of one page, and a Node script that prints the route.
- [examples/outbound](examples/outbound/README.md) — "Outbound", a 58 s space film, source only,
  written with the `space` scene type and no JavaScript: a sunrise over an Earth-like world landing
  on a bar line, a ship whose departure burn and fly-by of a ringed giant come from the orbit
  mathematics, a jump to warp and a black hole, with an opening title and an end card and an
  original orchestral score in D minor at 75 BPM (strings, horns, low brass, men's choir, timpani
  and taikos) that the pictures follow through `music_data` (the final render is estimated at
  35 to 45 min on 2 cores, `vidgen still` and `--draft` for quick looks).
- [examples/orchestral-shorts](examples/orchestral-shorts/README.md) — seven portrait (9:16)
  orchestral music videos published as YouTube Shorts, 33 to 37 s each, source only: "First
  Light", "The Signal", "Gate of Stars", "Choir of the Void", "Ascension", "Eclipse" and
  "Orchestra" (which labels each section of the orchestra on screen, a listening test). Each has
  an original score for vidgen's orchestra and choir; all seven draw with one shared three.js
  module (eight modes: drift, crystal, portal, tesseract, swarm, rings, tunnel, ribbon) that reads
  the score through `music_data`, cut straight on the bar lines (about 20 min a film on 2 cores).
- [examples/ltx-on-colab-blue-hour](examples/ltx-on-colab-blue-hour/README.md) — "Blue Hour", a
  60 s film of 15 LTX-2.3 shots made on a Colab GPU from a starting picture and a stylesheet with
  no guide, text only: the shots project (the sheet's four panels and the starting pictures drawn
  from words), the cut of `video_clip` scenes with its title, fades and an original score, and the
  commands with the measured cost (34 video jobs, about 4.3 compute units on an L4).
- [docs/gallery](docs/gallery/README.md) — every built-in scene type rendered (16:9 and 9:16
  stills, a GIF each) with its YAML, params and targets, the types drawn in a web page (`3d`,
  `web`, `space`) in the [web scene gallery](docs/gallery/web/README.md); regenerate with `vidgen gallery`.
- [docs/CONFIG.md](docs/CONFIG.md) — every config key and built-in scene type.
- [docs/COOKBOOK.md](docs/COOKBOOK.md) — craft notes from real videos (hooks, pacing, sound, QA);
  [docs/COOKBOOK-YOUTUBE-SHORT-FOR-CODING.md](docs/COOKBOOK-YOUTUBE-SHORT-FOR-CODING.md) — a
  YouTube Short about code: layout, phone-readable code, narration, checks;
  [docs/COOKBOOK-MUSIC.md](docs/COOKBOOK-MUSIC.md) — writing music as score files: room for the
  voice, builds and lifts, loops, check and compare, genre sketches; the orchestral instruments
  (brass, organ, strings, percussion, choir), expressive notes, music data for web pages, the instrument table;
  [docs/COOKBOOK-CELL-BIOLOGY.md](docs/COOKBOOK-CELL-BIOLOGY.md) — cell-biology lectures and
  research explainers: choosing the scene, accuracy, labelling, zooming, pacing, references;
  [docs/COOKBOOK-GENETICS.md](docs/COOKBOOK-GENETICS.md) — genetics lectures and medical genetics:
  NSGC / ISCN / HGVS / HGNC notation, exact numbers, reading a pedigree aloud, a counselling tone,
  common mistakes and the lint rules that catch them;
  [docs/COOKBOOK-SCIENCE-CHARTS.md](docs/COOKBOOK-SCIENCE-CHARTS.md) — scientific plots and worked
  calculations: plot or chart, honest axes, error-bar meanings, fits and their uncertainties, units
  and significant figures, pacing a calculation, common mistakes and the lint rules that catch them;
  [docs/COOKBOOK-ORBITS.md](docs/COOKBOOK-ORBITS.md) — orbital mechanics videos: choosing what to
  show, scale honesty, units and Δv, the approximations to state, pacing, common mistakes and the
  lint rules that catch them;
  [docs/COOKBOOK-SPACE.md](docs/COOKBOOK-SPACE.md) — space films with the `space` scene: choosing
  what to show, honest scale and exposure, a recipe per shot (a sunrise over a limb, a ringed
  world as a crescent, a craft on a real transfer with its burn on the beat, a fly-by, a
  powers-of-ten zoom, a black hole, a comet, a warp cut, a craft of the kit's parts; giant ships: a
  pass along the hull, a craft into a bay, a reveal, a fleet), the camera moves, the cost of every
  shot in one table, the checks, common mistakes and their messages;
  [docs/COOKBOOK-AIR.md](docs/COOKBOOK-AIR.md) — shots inside an atmosphere (`space` scenes with
  `world:`): a dusk at sea, a skim, a volcano, a climb through a cloud deck, planes chased, from the
  wingtip and flying past, the descent from orbit in one shot, what is true and what is a stated look;
  [docs/COOKBOOK-PARTICLES.md](docs/COOKBOOK-PARTICLES.md) — particle-physics videos: planning a
  discovery story, choosing the scene, natural units (GeV vs GeV/c²), simulated data and schematic
  detectors, PDG and theory sources, local significance and what a p-value means, pacing, common
  mistakes and the lint rules that catch them;
  [docs/COOKBOOK-AUDIO.md](docs/COOKBOOK-AUDIO.md) — audiobooks and podcasts without pictures:
  loudness presets and targets, formats, pacing, voices, checking a file;
  [docs/COOKBOOK-AUDIODRAMA.md](docs/COOKBOOK-AUDIODRAMA.md) — dramatized audiobooks: structure,
  casting, rooms and stereo, score and sound design, the drama checks, a file per chapter;
  [docs/COOKBOOK-3D-SCENE-TO-SEEDANCE.md](docs/COOKBOOK-3D-SCENE-TO-SEEDANCE.md) — shots made by video models
  through OpenRouter: when it is worth it, cost control, privacy (no Zero Data Retention), takes and QA;
  [docs/COOKBOOK-DIRECTING-YOUR-AI.md](docs/COOKBOOK-DIRECTING-YOUR-AI.md) — the instructions a person gives an AI to direct such a film, card by card, with what to check each time;
  [docs/COOKBOOK-3D.md](docs/COOKBOOK-3D.md) — simple 3D scenes: setting up, building a set, the camera
  in 16:9 and 9:16, stand-ins that walk and face each other, guide passes, checks, common mistakes, finishing three.js `web` scenes with `vidgen/three-finish`, building blocks for music videos (`vidgen/three-kit`, `vidgen/music-time`), from a score to a music video (`vidgen music plan`), checking a music video's motion (`vidgen motion check`), opening titles and end cards for films (`vidgen/title-cards`).
- [docs/EXTENDING.md](docs/EXTENDING.md) — writing scene types, actions, overlays, helpers, theme tokens and hooks;
  layout regions (`region("header")`, `grid`, `place`, `readable_text`) that adapt to 16:9 and 9:16.
- [docs/WINDOWS-CHECK.md](docs/WINDOWS-CHECK.md) — a short checklist to try a release on Windows
  (install with the extras, a cartoon preview, fonts, MiKTeX, Kokoro) and what to report back.

## Your content and third-party services

- The MIT licence covers the software, not the videos you make with it or the files you add.
- Use only images, clips, screenshots, music and quotes you own or have permission to use
  (screenshots of other products may also show their trademarks).
- Narration from ElevenLabs and pictures from OpenAI are subject to those providers' terms (for
  example, plan limits on commercial use; cloning a voice requires the speaker's consent).
  Pictures made through OpenRouter are subject to OpenRouter's terms and to those of the model's
  provider (Black Forest Labs, ByteDance, Google, OpenAI, Recraft, ...); check the model's page
  for commercial use. The same holds for narration voiced through OpenRouter (Mistral, Kokoro,
  Google, ElevenLabs, Microsoft, ...).
- The built-in fonts (SIL Open Font License), Lucide icons (ISC), Natural Earth map data (public
  domain), sound effects and music beds may be used in your videos, including commercially. No
  attribution is required in a video (the OFL and ISC notices apply to redistributing the files
  themselves; Natural Earth asks for none, though "Made with Natural Earth" is appreciated).
  So may composed music played with the default GeneralUser GS SoundFont (no attribution
  required; suggested credit in step 12 of the Windows install). Details:
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Working on schu-video-generator

`pip install -e ".[dev]"`, then `python -m pytest -q` runs the default set: every test except
those marked `slow` (about 3–4 minutes on one CPU). `python -m pytest -q -m slow` runs only the
slow ones (the render sweeps over every scene type, the end-to-end renders, and every test over
about 0.4 s: hours on one CPU), and `-m "slow or not slow"` runs everything; `-n auto` runs them
in parallel on every CPU (pytest-xdist, in the `dev` extra). `-m "not render"` also skips the
remaining rendering tests. No test needs network or keys.

## Features

- **Config-only videos** with ready-made scene types, in landscape and vertical
  formats (one config renders both):
  - text and structure: `title`, `chapter` (section divider), `bullets`, `icon_grid`,
    `comparison` (A vs B), `quiz` (question, thinking time with a countdown, answer), `table`, `timeline`, `quote`, `excerpt` (a passage whose key words are marked one by one),
    `text_card`, `end_card`;
  - flows: `diagram` (alias `flowchart`; laid out automatically from `edges: ["a -> b: label"]`,
    and `layered_layout` is there for project scenes), `process` (a token travelling through a
    pipeline), `sequence` (who sends what to whom, in order: messages between lifelines), `chat` (a conversation in message bubbles, one per beat), `network`
    (a neural network with forward-pass pulses);
  - data: `bar_chart`, `line_chart` (both can change their values between beats: bars re-sort, lines
    morph, the axis rescales, a cursor sweeps a line; reference lines mark a target or a limit), `scatter`, `histogram`, `box_plot` (how values spread in up to eight groups), `pie` (and donut), `icon_array` ("9 in 100 people"
    as countable icons, two or three arrays side by side to compare), `heatmap` (colour scales from the theme), `stat` (a counting number with a comparison), `stats` (two to six key numbers together), `levels` (a pyramid or a funnel, level by level), `ranges` (bars from a low to a high number, or a plan of tasks from start to end date), `waterfall` (how one number becomes another, change by change), `map` (countries step by
    step, choropleths, pins and flight-path arcs; Natural Earth data bundled);
  - pictures and media: `image` (Ken Burns), `photos` (two to six labelled pictures in a grid or a slideshow), `image_compare` (before and after with a divider that slides between them), `screenshot` (callouts: boxes, arrows, magnified
    insets, a spotlight; a mouse cursor that clicks, screens that change, text typed into fields; in a browser, window or phone
    frame; a caption), `video_clip` (B-roll, screen
    recordings: trimmed, sped up, looped, full-bleed or framed, their sound under the narration),
    `3d` (simple 3D drawn by three.js in headless Chromium: shapes, labels, groups and character
    stand-ins under one light that move, turn, appear, glow and walk on words, a camera that orbits,
    pushes in or flies to an object and follows it), `web` (a scene you write yourself as a web page
    in HTML, CSS and JavaScript, or a canvas or three.js script, screenshotted frame by frame in
    headless Chromium on the video's clock: CSS animations, timers and `requestAnimationFrame` follow
    the narration, the theme comes as CSS variables, lint reads its text; `vidgen guide web`; with
    `music_data` the page reads the video's music as `ctx.music`: the mix measured per frame and the
    score's hits and notes, so pictures follow the score with no script of your own; three.js pages
    get a ready-made film finish from the module `vidgen/three-finish`: depth of field, motion blur,
    bloom, tone mapping, grade, vignette, grain; `vidgen still` draws one frame at an exact time
    without rendering the scene; `vidgen music plan` reads a score and drafts a music video of `web`
    scenes cut on its bar lines, a colour per section and a starter page per scene that follows the
    score's drums, melodies and pads; `vidgen motion check` watches the rendered video for black
    frames, one-frame flashes, flicker, popping, strobing, frozen stretches and jumps at cuts);
    `space` (a space scene written in YAML alone, no JavaScript: a sky from a seed or the real bright
    stars, a sun, ready-made worlds with rings and air or worlds of your own, invented spacecraft
    flying a real transfer with its burns, a black hole, a jump to warp, camera moves one after
    another in seconds or bars of the score, reactions to the music, an opening title and an end
    card; giant ships kilometres long with a pass along the hull and a craft into a bay, space planes,
    craft built from the kit's parts; with `world:` a scene in the air: sea, ground and cloud decks
    of one world from orbit to the ground, planes on planned flights with contrails and exhaust, a
    skim, a chase, a climb through a deck, a descent from orbit; positions and timing true from the
    orbit data, enlarging stated on screen; every key
    checked with did-you-mean; `vidgen space-page` writes it out as a `web` scene to go on in code;
    `vidgen music plan --style space` (or `space-air`) drafts a whole space film from a score; `vidgen guide space-scenes`;
    a recipe per shot and what each costs in [the space cookbook](docs/COOKBOOK-SPACE.md) and
    [the air cookbook](docs/COOKBOOK-AIR.md));
  - maths and code: `equation`, `equation_derivation` (steps morphing into each other, with
    notes), `function_plot` (f(x) written as maths: curves, a dot tracing a curve with its tangent
    and a live value, the area under a curve growing; points, vectors added tip to tail and scaled,
    braces, angle arcs and dimension lines), `number_line` (points, intervals, jumps such as +3), `code`, `code_morph` (one version of the code morphing into the next: schu-video-generator diffs
    them), `code_walkthrough` (a long file scrolling to the lines each beat explains),
    `terminal` (commands and output beside the code), and
    [`terminal_compare`](docs/CONFIG.md#terminal_compare) (two saved sessions, with differing
    lines highlighted and recorded exit codes shown separately). Neither scene runs commands.
    Try `vidgen validate examples/terminal-compare` with the [saved inventory reports](examples/terminal-compare).
  - cartoons: `stage` (the video's `characters:` on a set: a picture, a generated picture or a
    gradient, a ground line, marks and depth, or a room with furniture, windows and doors;
    characters (people or animals) walk, run, walk towards the camera and face it, sit, lean,
    pick up, give and throw props; effect symbols over heads, motion effects, shots, light, wind
    and rain, voice sounds like `[laugh]`, overlapping lines, and automatic directing with
    `auto_direct`), `card` (title cards, opened and closed with an iris).

  See them all in the **[scene gallery](docs/gallery/README.md)** and the
  **[web scene gallery](docs/gallery/web/README.md)**: every type at 16:9 and 9:16, with a GIF,
  its YAML, params and targets (`vidgen gallery` makes them, also for a project's own types).
- **Made for AI authors**: [AGENTS.md](AGENTS.md), also built in as `vidgen guide`, tells an
  agent how to make a good video with schu-video-generator (see [For AI agents](#for-ai-agents)); `vidgen mcp`
  gives an agent's client every command as an MCP tool, storyboards returned as images
  ([Use from an AI agent via MCP](#use-from-an-ai-agent-via-mcp)).
- **From an outline to a draft**: `vidgen plan outline.md` turns a Markdown outline, a
  plain-text script or a PowerPoint deck (`deck.pptx`) into a draft project (no AI involved): headings become scenes and chapters,
  prose becomes beats of 6–15 words, lists / tables / code / maths / images / quotes / `A -> B`
  chains / numbers pick their scene types, and every scene says why (`# plan:`) and what to check
  (`# TODO:`) ([example](examples/plan)).
- **From a screenplay to a cartoon**: `vidgen screenplay story.md` turns `# Scene:` headings,
  `NAME (manner): lines`, narrator paragraphs and `[stage directions]` into `stage` scenes with
  generated characters, a voice each and automatic directing ([example](examples/screenplay));
  `vidgen cast --random 4` writes a cast of original characters chosen to differ clearly
  (silhouette, colours, accessories, voice), and `vidgen lint` warns when two look alike.
- **Cartoon series**: `include: [../shared/cast.yaml, ../shared/sets.yaml]` shares characters,
  voices and named stage sets between episodes; a scene's `set: meadow` starts from the set and
  overrides what it needs ([example](examples/cartoon_series)).
- **Ready-made sets and drawing styles**: `set: city_street` (or `park`, `beach`, `forest`,
  `snowy_hills`, `classroom`, `kitchen`, `shop`, `living_room`, `bedroom`) gives a stage a built-in
  set with props, light, ambience and marks for two characters and every seat
  ([docs](docs/CONFIG.md#ready-made-sets-set-city_street)); `drawing: {outline: bold, shading: soft, texture:
  storybook}` changes how the whole video is drawn ([docs](docs/CONFIG.md#drawing-style-drawing)).
- **Platform stories**: a stage's `level:` is a side view written as a small ASCII map (ground,
  planks, clouds, ladders, gaps, coins, stars); `walk_to` and `jump: pip, to: cloud` are planned
  on the tiles and checked by `vidgen validate`, a key opens a locked gate, a grumpy snail steps
  aside when asked nicely, the camera follows the hero, `character_size: large` for Shorts
  ([docs](docs/CONFIG.md#platform-levels-level), [example](examples/platform-story)).
- **Isometric story places**: a stage's `iso:` is a village or a room seen from above at an
  angle, written as a small ASCII map with ready-made houses, trees, lamps, wells, bridges and
  furniture; the cut-out characters walk round what is in the way (`walk_to: hazel, to: well`,
  `meet`, `after:`), hand small things about, open doors, light lamps and make flowers bloom;
  shots and `follow` make them large, name tags show who speaks in wide views, evening, night
  and rain set the mood, footsteps follow the ground ([docs](docs/CONFIG.md#isometric-places-iso),
  [example](examples/iso-story)). For science fiction and magic: a `portal` that tears open,
  crackles and seals ([docs](docs/CONFIG.md#portals-portal)) and `hologram` characters
  ([docs](docs/CONFIG.md#holograms-hologram)); for a city at night neon `tower`s with crawling
  screens, hover-pod `traffic` and glowing rain ([docs](docs/CONFIG.md#isometric-places-iso)),
  `echo` characters (other selves overlapping the present) and a `hud` overlay (an implant's
  alerts, heart monitor and scanner over the frame, its texts keeping off faces); a cartoon
  `kiss`, holographic `equations` and `timelines`, a handheld `scanner`, a glowing `pendant`, a
  `medal`, sliding doors and a shimmering `haze`, neon strip lights along a room's walls
  (`wall_lights`) and `wavy` hair.
- **Isometric diagrams**: `iso_diagram` draws architecture and data flow as blocks in the same
  view (servers, databases, flat platforms, stacks of layers, group plates, connectors along a
  grid) with flat, readable labels, fitted to 16:9 and 9:16; blocks grow in on the word that names
  them, dots and packets flow along connectors, a stack's layers pull apart, the camera focuses on
  a part, labels and values change in place ([docs](docs/CONFIG.md#iso_diagram),
  [example](examples/iso-web-page)).
- **Cell biology at university level**: `cell` draws a cell in physical scale (animal, plant or
  bacterium; organelles, membranes, the cytoskeleton, molecules) and zooms from the tissue to one
  ribosome with a scale bar; `molecule` shows molecules in nm (DNA, receptors, channels, pumps, ATP
  synthase) with transport, gating and action potentials, and every step of gene expression up
  close; `pathway` lays out signalling SBGN-style with signals, inhibitors, knockouts and drugs;
  `cell_cycle` and `metabolism` draw the cycle, mitosis, meiosis, glycolysis, the citric acid
  cycle and the respiratory chain. Places, directions, names and counts are checked
  (`vidgen validate`, the `science_*` lint rules) and scenes carry references
  ([docs](docs/CONFIG.md#cell), [cookbook](docs/COOKBOOK-CELL-BIOLOGY.md),
  [gallery](docs/gallery/README.md#cell-biology), [example](examples/gene-to-secreted-protein/README.md)).
- **Genetics** (Phase V): nine scene types that compute what they show, checked by `vidgen
  validate` and the `genetics_*` lint rules, in standard notation (NSGC, ISCN, HGVS, HGNC)
  ([cookbook](docs/COOKBOOK-GENETICS.md), [example](examples/cystic-fibrosis/README.md): cystic
  fibrosis from a family's pedigree to the variant, a carrier test and the population). `cross` works a cross out exactly — gametes, a Punnett
  square or a branch diagram, genotype and phenotype ratios (9 : 3 : 3 : 1, 9 : 3 : 4, a lethal
  2 : 1, X-linked crosses by sex, linked genes with their recombinants) and a chi-square test — in
  standard notation with phenotype pictures ([docs](docs/CONFIG.md#cross),
  [gallery](docs/gallery/README.md#genetics)); `pedigree` draws a family chart in NSGC symbols and
  works out which modes of inheritance fit (each excluded one with its reason), the obligate
  carriers, carrier probabilities and the risk for a child ([docs](docs/CONFIG.md#pedigree));
  `linkage_map` shows crossing over and works two- and three-point test crosses into a map in
  centimorgans (gene order, interference; Haldane / Kosambi) ([docs](docs/CONFIG.md#linkage_map));
  `karyotype` reads ISCN notation (47,XX,+21; t(9;22)(q34;q11.2)) into a G-banded karyogram or
  animated structural edits ([docs](docs/CONFIG.md#karyotype)); `cell_cycle` meiosis shows
  non-disjunction and its aneuploid gametes. Molecular genetics: `mutation` applies a variant to a
  real coding sequence and works out its protein change with the genetic code, in HGVS notation
  checked against the sequence (c.20A>T p.(Glu7Val), c.1521_1523del p.(Phe508del), c.35del
  p.(Gly12Valfs*2), splice sites) ([docs](docs/CONFIG.md#mutation)); `crispr` shows Cas9 with its
  guide — the PAM, the R-loop, the blunt cut 3 bp away, and NHEJ or HDR with the repaired allele's
  change ([docs](docs/CONFIG.md#crispr)); `dna_lab` plays PCR, an agarose gel, Sanger sequencing or
  NGS reads with a variant call ([docs](docs/CONFIG.md#dna_lab)). Population genetics: `population`
  works Hardy–Weinberg out exactly (carriers from an incidence: 1/2500 → 1 in 25.5; a chi-square
  test of HWE) and runs seeded drift, selection, migration, bottleneck and founder simulations
  ([docs](docs/CONFIG.md#population)); `gwas` draws a Manhattan plot with the 5 × 10⁻⁸ line, a QQ
  plot with λ_GC and a regional plot coloured by LD, from your CSV or a synthetic study labelled as
  such ([docs](docs/CONFIG.md#gwas)).
- **Science charts and worked calculations** (Phase W): `plot` draws data and models on scientific
  axes — log, symlog, reversed and broken axes with units, 10ⁿ and SI prefixes, error bars with
  their meaning (SD, SEM, 95 % CI, √N), fits (linear to Gaussian, Breit–Wigner, custom
  expressions) with parameters ± errors, R², χ²/ν, confidence bands and residual panels,
  histograms with fitted distributions, and simulations (ODEs, random walks, events) that grow
  while you narrate ([docs](docs/CONFIG.md#plot)); `calculation` works a formula out step by step
  with units and significant figures — the values put in with their units, exact fractions,
  conversions, chains of results ([docs](docs/CONFIG.md#calculation)). The `calc_*` and `plot_*`
  lint rules compare the numbers said with the numbers computed
  ([cookbook](docs/COOKBOOK-SCIENCE-CHARTS.md), [gallery](docs/gallery/README.md#science-charts),
  [example](examples/radioactive-decay/README.md): radioactive decay, a fit and the half-life,
  carbon-14 dating).
- **Orbital mechanics** (Phase X): `orbit` draws planets, moons and spacecraft on Kepler orbits
  moving in correct timing (equal areas emerge from the physics), with honest scale ("sizes not to
  scale", a true-scale inset, a log view), Kepler's laws (foci, equal-area sectors, vis-viva
  arrows, Newton's cannonball), burns and Hohmann / bi-elliptic / phasing transfers with their Δv,
  transfer time, phase angle and launch windows, gravity assists by patched conics, the restricted
  three-body problem (Lagrange points, Trojans in the rotating frame, the figure-eight,
  resonances, tides as a schematic) and the Solar System on any date 1800–2050 from JPL's
  approximate elements, with the next opposition or conjunction ([docs](docs/CONFIG.md#orbit)).
  The `orbit_*` lint rules check periods, speeds, Δv, transfer times, distances, dates and scale
  claims against the scene's model ([cookbook](docs/COOKBOOK-ORBITS.md),
  [gallery](docs/gallery/README.md#orbital-mechanics), [example](examples/mars-transfer/README.md):
  how to get to Mars).
- **Particle physics** (Phase Y): the Standard Model chart (PDG 2024 masses, charges, spins;
  antiparticles; which bosons couple to what), Feynman diagrams in proper notation with every
  vertex checked against the Standard Model (trees and one-loop H → γγ, gg → H), relativistic
  kinematics as momentum arrows in the rest frame and the lab, event displays in a schematic
  detector (tracks bending with R = p_T / 0.3 B, showers, muons, missing p_T), simulated
  invariant-mass spectra filling with a resonance, a peak fit and the local significance, decay
  chains with lifetimes and branching ratios ([docs](docs/CONFIG.md#standard_model)). Twelve
  lint rules (`particle_mass`, `conservation_claim`, `feynman_boson`, `significance_claim`…)
  check masses, charges, spins, lifetimes, branching ratios, conservation claims, bosons,
  detector signatures and significance claims against the model
  ([cookbook](docs/COOKBOOK-PARTICLES.md), [gallery](docs/gallery/README.md#particle-physics),
  [example](examples/higgs-discovery/README.md): how the Higgs boson was found).
- **Presentation toolkit**: actions on a spoken word (`at: "@gradient"`: a callout, a reveal, a
  morph or a moving dot lands as the narrator says the word, before and after `vidgen tts`), one
  colour per concept (`terms: {loss: primary, gradient: secondary}` in every text, equation,
  chart and caption), code that morphs between versions, a terminal typing commands, function
  plots and plane geometry, number lines, charts whose values change between beats, and a lint
  rule for narration that names a label before it is on screen
  ([docs](docs/CONFIG.md#actions-on-a-spoken-word), [example](examples/gradient-descent)).
- **A cartoon host for explainers**: `host: dot` stands a character beside the content of every
  scene (bullets, charts, code...; below it in 9:16); the scenes lay out in the room left, and its
  mouth follows the narration; it points at items, reacts, walks to the other side, enters and
  leaves, by hand or with `auto_direct` ([docs](docs/CONFIG.md#a-host-beside-any-scene-host),
  [example](examples/host-explainer)).
- **A picture behind any scene**: `backdrop: assets/city.jpg` fills the frame behind the content of
  every scene, cropped to the format and shaded with the theme's background so that text reads;
  per scene another picture, `shade`, `blur` or none; it can be a looping clip or zoom in slowly
  ([docs](docs/CONFIG.md#a-picture-behind-any-scene-backdrop)).
- **Theme presets** (`theme: {preset: warm_editorial}`; seven built in: `dark_tech`, the default
  look, `light_academic`, `high_contrast`, `warm_editorial`, `brand_neutral`, `soft_pastel`,
  `bold_neon`), all WCAG AA with colour-blind-safe palettes, and **type scales** (`compact`,
  `standard`, `large`; vertical video gets `large` automatically); `vidgen list-themes
  --swatches themes.png` shows them; projects can register their own (e.g. a brand look).
- **Bundled fonts**: Inter, Source Serif 4 and JetBrains Mono NL ship with schu-video-generator;
  presets pick them per role (serif headings in `light_academic` and `warm_editorial`).
- **Icons**: 368 built-in line icons (Lucide, ISC) in 14 categories, from technology to food and
  transport ([catalogue](docs/ICONS.md)), searchable by concept, recoloured by the
  theme and crisp at any size; used from config by `bullets` items, `title`, `chapter`, `stat`,
  `comparison`, `timeline`, `diagram`, `process`, `end_card` and the `icon_grid` scene; `vidgen list-icons --search chart --sheet icons.png` finds and shows them;
  a project adds or replaces icons with SVGs in `assets/icons/`.
- **Beat actions**: a beat can point at parts of its scene while it is spoken —
  `- highlight: "bar:4K"`, `- dim: item1`, `- reveal: item4` (with `until:` a later beat to undo),
  `- zoom: "term:2ab"` (camera in and back out), `- transform: step1` + `into: step3`,
  `- callout: "point:sparse@8"` + `kind: arrow`, `label: Lowest loss` (a box, circle, arrow,
  label, spotlight or magnifier on a target or at coordinates of the frame, for the beat) — on
  every built-in scene type, timed inside the beat ([reference](docs/CONFIG.md#beat-actions)).
- **Overlays**: a video-level `overlays:` list draws lower thirds (`- {type: lower_third, scene:
  intro, at: 1.5, name: Ada Lovelace}`), a watermark (logo, icon or text in a corner), a progress
  bar and a chapter indicator ("2 · Results") over the scenes, fixed to the screen through camera
  moves and fades and seamless across cuts, or a picture (`side_picture`) or short takeaways
  appearing beat by beat (`side_notes`) beside a scene, which is laid out in the room left, or photos and
  clips over the whole frame for a moment, on a spoken word (`cutaways`); per scene
  on/off or overridden
  ([reference](docs/CONFIG.md#overlays)). Chapters come from `chapter` cards or a scene's
  `chapter:` key ([chapters](docs/CONFIG.md#chapters)).
- **Chapters in the outputs**: `vidgen render` writes the chapters into the MP4 (players list
  them and jump to them) with tags (`metadata: {artist, comment, ...}`; title from `title`), and
  `<output>_chapters.txt`, the `0:00 Intro` / `1:05 Results` list for a YouTube description; an
  "Intro" chapter covers the opening before the first chapter (`chapters: {intro: false}` starts
  the first chapter at 0:00 instead), and `validate` / `render` warn when YouTube would ignore the
  list (fewer than 3 chapters, one shorter than 10 s); an audio-only MP3 or M4A carries the chapters too
  ([reference](docs/CONFIG.md#chapters-in-the-outputs-chapters-metadata)).
- **Thumbnail and shareable parts**: `thumbnail: {title, subtitle, icon}` draws a designed
  1280x720 card (1080x1920 for a vertical variant) in the theme — one big bold title sized to
  stay legible at YouTube's 320x180 — or `thumbnail: {scene, beat, at, overlays: false}` takes a
  frame of a scene; written by every `vidgen render` (or `vidgen thumbnail`) as
  `<output>_thumbnail.png` (+ a JPEG under 2 MB), with the small size to look at and checks of
  text size and contrast ([reference](docs/CONFIG.md#thumbnail-thumbnail-vidgen-thumbnail)).
  `vidgen export gif --scene ID --max-mb 5` turns a scene (or `--from` / `--to`) into a palette
  GIF within a size budget, `vidgen export clip` into an MP4 (stream-copied when it can be)
  ([reference](docs/CONFIG.md#export-gif-and-clip-vidgen-export)).
- **Slides**: `vidgen slides` turns the video into one self-contained HTML deck — a slide per
  beat (its fully built frame; `--mode scene` for one per scene), the narration as speaker notes,
  keyboard / click / swipe navigation, an overview by chapter, fullscreen, and with `--audio` a
  narrated play mode ([reference](docs/CONFIG.md#slides-vidgen-slides)). `--format pdf` writes
  a PDF instead: a slide per page, or with `--notes` notes pages (slide, narration, page
  numbers), an optional title page, bookmarks by chapter and the `metadata:` as document
  properties ([reference](docs/CONFIG.md#pdf-deck---format-pdf)).
- **Article**: `vidgen article` writes the video as a page to read, for a blog, a README or people who
  do not watch videos: headings, a picture per scene, the narration and the references, in Markdown or
  one HTML file, with links to the times in the YouTube video
  ([reference](docs/CONFIG.md#article-vidgen-article)).
- **Player page**: `vidgen player` writes the video as a page for its viewers, which works offline: chapters, a transcript
  to search, and a stop at each `quiz` scene until the viewer has answered, with a score at the end; `--embed` makes it
  one file to send ([reference](docs/CONFIG.md#player-page-vidgen-player)).
- **Review page**: `vidgen review` writes a page to watch the video in and pin notes to it, on a
  computer or a phone; `vidgen review --notes FILE` says which scene and beat each note is about.
  `--animatic` does this before the voice is paid for, and the viewer can change the words
  ([reference](docs/CONFIG.md#review-page-vidgen-review)).
- **Burned-in captions**: `- {type: captions}` puts the narration into the picture, cut at
  phrase boundaries like the SRT, with the scenes laid out clear of it; `style: karaoke` shows a
  few big words at a time with the spoken one highlighted, for vertical / social videos. Word
  times are estimated from the audio, or exact with `voice: {timestamps: true}` (ElevenLabs
  character timings) ([reference](docs/CONFIG.md#captions)).
- **Shorts cut from a longer video**: a variant's `cut:` keeps chosen scenes and beats (their
  audio reused), re-stages them for 9:16 by beat id, adds a hook caption over the first seconds
  and an end card; `shorts: true` keeps captions, the hook and a HUD's meters out of the phone app's buttons and
  lints the Shorts safe area and the 60 s limit
  ([reference](docs/CONFIG.md#cuts-and-shorts-cut-shorts)).
- **Pronunciation dictionary**: `pronunciation: {K-Phi-3: kay fye three}` (plain, case-insensitive
  or regex entries, or a separate file) changes only what the voice is sent; subtitles and
  captions keep the written words, timed by the spoken ones. Only beats whose spoken text changes
  are re-voiced, and `vidgen tts --dry-run` shows what they will say
  ([reference](docs/CONFIG.md#pronunciation-pronunciation)).
- **Readback check**: `vidgen readback` transcribes the narration MP3s with speech to text
  (faster-whisper locally, or ElevenLabs) and compares them with the beat
  texts: a word error rate per beat, the words expected and heard ("K-Phi-3" said "kay fye three",
  heard "kay five three"), and a suggested fix — a pronunciation entry for a term misheard in
  several beats, regenerating a beat that lost words. It also lists single words to listen to
  (heard with low confidence or after an odd pause), with their time in the video and a fix.
  Transcripts are cached; `vidgen lint`'s `readback` rule reports the beats above the threshold,
  and `vidgen lint --readback` the words (rule `unclear_speech`) ([reference](docs/CONFIG.md#readback-vidgen-readback)).
- **Generated images**: an `image` scene can take `generate: {prompt, negative, style, aspect,
  seed}` instead of a file. `vidgen imagegen` makes the missing pictures once with the OpenAI
  Images API (`OPENAI_API_KEY`, the default) or any image model on OpenRouter
  (`imagegen: {provider: openrouter, model: ...}`, `OPENROUTER_API_KEY`); `--dry-run` shows the
  prompts and an estimated cost with its basis (OpenRouter's current prices, looked up), and stores
  them in `assets/generated/` with a JSON note of how each was made — commit them like audio.
  Until then renders show a placeholder card with the prompt, so the video can be laid out first;
  a project `imagegen.style` keeps the pictures alike, and `vidgen validate` warns when a prompt
  asks for text in the picture ([reference](docs/CONFIG.md#generated-images-imagegen-vidgen-imagegen)).
- **Variables**: `vars: {city: Bern, price: 49}` and `${city}` in any text; a variant with other values
  is the same video for another city ([reference](docs/CONFIG.md#variables-vars)).
- **Other languages**: a variant with `language: pt-BR` and `translations: translations/pt.yaml`
  is the same video in Portuguese. `vidgen translate-template --variant pt` lists every beat text
  and on-screen text (titles, bullets, labels, table cells, chapter titles, the thumbnail...)
  with its source and a hash; fill in the translations, and re-running it keeps them, marks the
  ones whose source changed and follows texts that moved. Untranslated texts show the source and
  `vidgen validate` lists them. Captions and the SRT break lines by the language's rules, the
  speed lint uses its rate, ElevenLabs gets its `language_code` where the model takes one, the
  MP4 its audio language tag, and translated beats get their own `audio/<variant>/`
  ([reference](docs/CONFIG.md#languages-and-translations)). Cartoons are dubbed: `dub: {pt:
  pm_alex}` on a voice, or a Kokoro voice of the language and the same kind chosen for you, with
  lip sync from each language's audio; `--all-languages` on `tts`, `render` and `lint` does every
  language in one command ([dubbing](docs/CONFIG.md#dubbing-dub---all-languages)).
- **Multiple voices**: `voices: {ana: {voice_id: ..., label: "Dr. Ana"}}` plus `voice: ana` on a
  scene or a beat for interviews and dialogue; each named voice inherits the base `voice:`, only
  its own beats are re-voiced when it changes, `vidgen tts --dry-run` counts characters per voice
  (`--voice ana` voices one speaker), and `subtitles: {speakers: name}` / captions `speakers:`
  name or colour the speakers ([reference](docs/CONFIG.md#multiple-voices-voices)).
- **Narration providers**: ElevenLabs stays the default; optionally, `voice: {provider:
  openrouter, model: ..., voice: ...}` voices the video with one of OpenRouter's TTS models
  (Kokoro, Voxtral, Gemini TTS, ...; `OPENROUTER_API_KEY`, priced per character, estimated by
  `vidgen tts --dry-run`), or `voice: {provider: kokoro, voice: af_heart}` voices it on your own
  computer with [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) — free, offline after a
  one-time 330 MB download, English word timings for karaoke captions (Python 3.10-3.12).
  One TTS provider per video — named voices change the
  voice, not the provider — and a variant may switch the whole video to another one
  ([reference](docs/CONFIG.md#narration-providers)).
- **Lines with feeling**: `emotion: excited` (or `sad`, `whisper`, `doubtful`... 13 in all, or
  your own speed, pitch, loudness and pauses) on a beat or a voice; Kokoro changes how the line
  is spoken, ElevenLabs and OpenRouter get tags, settings or instructions
  ([reference](docs/CONFIG.md#voices-with-feeling-emotion)).
- **Voice effects**: `effect: robot` (or `hall`, `echo`, `radio`, `otherworldly`...) on a speaker's
  voice for robots, ship computers, phone calls and beings from another world, with any provider
  ([reference](docs/CONFIG.md#voice-effects-effect)).
- **Sound effects**: thirty-six synthesised sounds (whoosh, swoosh, pop, click, tick, typing,
  riser, chime, success, error, thud; footsteps on five surfaces, door knocks, creaks and locks,
  coins, vehicles, thunder, voice sounds and music stings for cartoons; free to use in your videos,
  including commercially; no attribution needed; [listen](docs/music/README.md#sound-effects))
  or your own `assets/sfx/NAME.wav`, placed as a beat
  action (`- sfx: whoosh` with `at`, `gain`, `align: end`, `params: {pitch: 3}`), in a scene's
  `sfx:` list (seconds, silent scenes too) or with `self.sfx("pop")` in scene code; mixed
  sample-exact about 7 dB under the narration; `sfx: {auto: true}` adds soft sounds to built-in
  reveals, highlights, callouts, zooms and chapter cards. `vidgen list-sfx` describes every sound
  in words and `--render-dir` writes them out to listen to ([reference](docs/CONFIG.md#sound-effects-sfx)).
- **Background music**: `music: calm` — one of seventeen generated beds (`calm` pad,
  `pulse` soft arpeggio at 96 BPM, `bright` uplifting at 120 BPM, `cartoon` playful pizzicato
  at 128 BPM, `lullaby` music box in 3/4 at 64 BPM, five documentary beds with a soft kick
  and synth bass: `discovery`, `breakthrough` (tension, then a reveal), `enigma` (mysterious),
  `momentum` (driving), `lab` (modern tech), and four energetic electronic beds: `ascent` and
  `horizon` (uplifting trance that builds and lifts), `beacon` (a pulsar-like ticking beacon:
  space, science), `neon` (synthwave night drive), and three written as score files: `tidewater`
  (steady and hopeful, a bell melody in its lift), `skyline` (a pumping supersaw build and
  lift) and `time_of_flight` (a curious tech-documentary loop, an AI author's piece); seamless loops; free to use in your videos, including commercially; no attribution
  needed; [listen](docs/music/README.md)) or
  your own file, looped with a cross-faded seam, faded in and out, changed per scene range (a
  list of cues with `from` / `to`) or muted per scene (`music: false`); ducked 12 dB under the
  narration only (not under the sound effects). A video with music is normalised to −16 LUFS
  (EBU R128) with a −1.5 dBTP true-peak limiter (`audio: {normalize, target_lufs, true_peak}`;
  narration-only videos keep their level unless `normalize: true`); `vidgen render` reports the
  measured loudness and `vidgen list-music` describes the beds in words ([reference](docs/CONFIG.md#background-music-music)).
  `music: {compose: {mood: calm}}` composes original music in one of eight
  moods (calm, focused, curious, upbeat for explainers; playful, sleepy, tense, triumphant for
  cartoons), played with real instruments ([reference](docs/CONFIG.md#composed-music-compose)):
  composed for the video's timings, every scene change on a bar line, a mood per scene
  (`music: {mood: tense}`), swells on reveals, a pause before a punchline and a closing cadence
  ([follows the video](docs/CONFIG.md#music-that-follows-the-video)).
- **Music videos**: three.js `web` pages built from `vidgen/three-kit` (glowing lines, crystals,
  a tesseract, nebula skies, star fields, tunnels, rings, ribbons, dust, camera paths) and
  `vidgen/music-time` (song time and bars, the score's hits and notes as envelopes, a colour script,
  reactions: a kick pulses the light, a note leaves a glint); `vidgen music plan` reads a score file
  and drafts the video (cuts on its bar lines, a colour per section, a starter page per scene);
  `vidgen motion check` watches the render for black frames, flashes, flicker, popping, strobing,
  frozen stretches and jumps at cuts; the score's `choir` sings syllables (`la`, `na`, `da`,
  `mm-ah`, `ah-oh`), a soloist over the section and a whisper, a syllable per note
  ([cookbook](docs/COOKBOOK-3D.md#9-building-blocks-for-music-videos)); an opening title and a
  matching end card for films from `vidgen/title-cards`, laid out as Escapement's
  ([cookbook](docs/COOKBOOK-3D.md#12-opening-titles-and-end-cards-for-films)).
- **Transitions**: `transition: crossfade` between all scenes, or per scene (the way into it):
  `crossfade` (the scenes overlap, the video gets shorter by it), `fade_color` through a theme
  colour (`{type: fade_color, color: surface, duration: 1.2}`), `push` (the next scene slides in
  and pushes the previous one out) or `wipe` (`{type: wipe, direction: up, soft: true}`). A
  transition never covers narration (the scene before is held a little longer if needed);
  subtitles, captions, chapters, overlays, effects and music all follow the overlapped timeline,
  and overlays are neither doubled in a crossfade nor moved by a push or wipe
  ([reference](docs/CONFIG.md#transitions-transition)).
- **Continuity (match cuts)**: `carry: ["title -> heading"]` on a scene starts it with the scene
  before's title exactly where it ended, then glides it into its own heading (also icons and any
  other target), so the cut between them does not show
  ([reference](docs/CONFIG.md#continuity-carrying-objects-into-the-next-scene-carry)).
- **Extensible per video**: a project can add its own scene types, beat actions, overlays,
  helpers, theme tokens and pipeline hooks in its `extensions/` folder, without touching schu-video-generator.
- **Cheap to iterate**: only new or edited beats are sent to ElevenLabs; fast low-resolution
  previews; `render`, `storyboard` and `lint` re-render only the scenes whose inputs changed.
  Scenes drawn in a browser (`web`, `3d`) show a progress line while their frames are drawn, and
  on a small disk `render: {intermediate: compact, keep_intermediates: false}` keeps their
  intermediate frames clips about 4.6 times smaller or deletes them once used.
- Windows, macOS and Linux; Python 3.10–3.13.

## Troubleshooting

- `ffmpeg not found on PATH` — install it and open a new terminal.
- `ffmpeg X.Y is too old` (after an ffmpeg error) — install ffmpeg 4.4 or newer (`ffmpeg
  -version` shows which one is first on PATH).
- Text in a fallback font — a font named in the theme (other than the bundled Inter, Source
  Serif 4 and JetBrains Mono NL) is not installed (for all users, on Windows): `vidgen font fetch
  "NAME"` puts a font of Google Fonts in the project.
- `cannot write ...mp4 ... is it open in another program` — close the video player showing the
  previous render; the new video was kept as `<name>.partial.mp4`.
- Windows paths longer than 260 characters can fail inside Manim: keep projects in a short
  folder (e.g. `C:\videos\my_video`) or enable long paths in Windows.
