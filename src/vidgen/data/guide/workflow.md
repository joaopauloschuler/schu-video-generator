<!-- topic: workflow (also: loop, commands, iterate) -->
## The loop: plan, write, look, fix

1. **Plan** (in your head or a scratch file, not in YAML yet): the one-sentence takeaway, the
   audience, the length (60–90 s for social, 2–6 min for an explainer), then a list of scenes,
   each one idea with its scene type (see `vidgen guide scenes`). **Starting from an outline or
   a script?** Write it as Markdown (headings, short paragraphs, lists, tables, code, `$$maths$$`,
   images, quotes, `A -> B -> C` lines) and run `vidgen plan outline.md --json` (`--language
   pt-BR`, `--format 9:16` as needed): it writes a draft project with a scene type per block,
   the prose cut into beats of 6–15 words (text after a list is spoken after it), compressed
   on-screen texts, chapters for long videos, a `# plan:` comment on every scene (why that type) and `# TODO:`s (what to check). It is a
   draft, not a video: work through every TODO, rewrite the narration for the ear (placeholder
   beats repeat their labels), make on-screen texts keywords, then go on with step 3. `vidgen plan
   deck.pptx` does the same with a PowerPoint deck: each slide's lists, tables, pictures and
   bar, line and pie charts (with their numbers: check the `unit`) become scenes, its speaker
   notes the narration, and a TODO names every other chart, SmartArt or video to add by hand.
2. **Write `video.yaml`**: narration as beats, content as params. Keep beat `id`s stable once
   audio exists (an edited beat keeps its id; only that beat is re-voiced). Write a value used in
   several places once: `vars: {city: Bern, price: 49}`, then `text: In ${city} you pay ${price} francs.`
   or `{value: "${price}"}` (in quotes inside `{...}`); `${price:,.2f}` formats a number, and
   `variants: {basel: {vars: {city: Basel, price: 45}}}` is the same video with other values. A value from a
   CSV file, one cell: `vars: {revenue: {file: assets/sales.csv, column: Revenue, where: {Year: 2025}}}`.
3. **`vidgen validate --json`**: fix every entry of `problems` (`location` is a config path such
   as `scenes[2].params.items`, `line` the line of the config it is written on, `message` says
   what is wrong and usually the fix: did-you-mean names, known values). Read `warnings` too (unused pronunciations, missing pictures,
   chapters YouTube would ignore). Repeat until `ok` is true. The commands that render list a scene's
   `warnings` in every run, also when its render is reused, until the cause is fixed.
4. **`vidgen storyboard`**: renders the preview (timed from word counts until audio exists) and
   writes contact sheets to `build/preview/storyboard/` (`video-1.png`, ...; one per scene in
   `scenes/<id>-1.png`; `--json` lists the paths). **Open the PNGs and look.** Each still is the
   end of a beat, labelled `beat @ time` with its narration underneath. Ask of every still:
   - Is it obvious what to look at? Is the newest element the most prominent?
   - Does the picture match the words under it (and not repeat them)?
   - Is anything cut off, crowded, tiny, or overlapping? Is a frame mostly empty?
   - Does the scene look like its neighbours (same header band, same colours)?
   Use `--scene ID` to look closer and `--per-beat 3` to see animations and actions mid-beat.
5. **`vidgen lint --json`**: every finding has `scene`, `beat`, `rule`, `severity`, `message`
   (with the measured `value` and the `limit`) and `still` (the PNG to open). Fix the cause,
   not the symptom (see `vidgen guide troubleshooting`); use a scene's `lint_ignore` only for a
   finding you mean to have, with a YAML comment saying why. `ok: false` means a finding at or
   above `fail_on` (default `error`); aim for zero findings.
6. **Fix and repeat** 3–5 until the storyboard reads well and lint is clean. Re-runs are cheap:
   only changed scenes are rendered again, and `vidgen storyboard --changes` lists only before/after
   sheets of the stills your edit changed since the last storyboard: open those instead of every
   sheet, and check that nothing else changed. Check every variant you ship
   (`vidgen lint --variant vertical`).
7. **`vidgen script --output script.md`**: the whole narration on one page, with the words and seconds of
   every beat. Give it to the user to approve before you pay for the voice. They may edit the texts on the page:
   `vidgen script --compare script.md` lists each changed beat with its old and new text and the characters
   to voice again; `vidgen script --apply script.md` writes those texts into `video.yaml` (or the translation file)
   and changes nothing else. It lists what it did not write, with the line and the reason: put those in by hand, keeping
   marks such as `[laugh]`, which the page leaves out. Ask about a `conflict` (the text also changed in the project;
   `--beat ID` writes the page's) and about each `ignored` line (a note of theirs, or an edit of a heading, a
   speaker or `The voice gets`).
   To let them see the pictures with the words, give them the page of `vidgen review --animatic` instead (no voice
   needed); step 12 says how to read their notes, and `--notes FILE --apply` writes the words they changed.
   Then **`vidgen tts --dry-run`**: what would be sent to the voice service, per beat, with the
   pronunciation applied (`says: ...`) and the character count (what is billed). Read it:
   numbers, acronyms and names are where voices go wrong.
8. **`vidgen tts`**: voices only new or changed beats (needs `ELEVENLABS_API_KEY`; costs money).
   Pass the count the user agreed to as `--max-chars N`: a run that would bill more is refused.
   Beats inserted, reordered or in a renamed scene keep their recordings (copied, free).
   A script of yours that places sounds or pictures by the voice reads `vidgen timings -o assets/film.json`: every scene,
   beat, line (`speech`) and word in seconds of the film, before a render. Run it again when the narration changes; do not
   measure the MP3s yourself.
9. **`vidgen render`** (`--preview` first): now timed by the real audio. Beats change length,
   so run `vidgen storyboard` and `vidgen lint` again: `narration_speed` and `dead_air` now
   measure the real speech. `vidgen render --draft` is faster still (240p at about 8 fps, at the
   video's shape, in its own `build/draft`): `<output>_draft.mp4`, to watch the timing and staging
   before a preview. It pays most for a cartoon (no idle motion, wind, shadows, particles or light
   grade; every timing, position, action and the lip sync kept) and for a video with `web` scenes
   (the page is drawn that small: 2 to 3 times faster than a preview, `vidgen guide web`).
   `vidgen animatic` is quicker still once the storyboard's stills are current (seconds, no
   rendering): `<output>_animatic.mp4`, those stills held in time with the narration, with the
   audio and the subtitles, to check the pacing.
10. **`vidgen readback`**: speech-to-text of the MP3s against
    your texts; it names misheard terms and suggests a pronunciation entry, and lists the
    **words to check**: heard with low confidence or after an odd pause inside a sentence, with
    their time in the beat and in the video. Fix, `vidgen tts`, and `vidgen lint` again (its
    `readback` rule reads the cached transcripts; `vidgen lint --readback` also reports the words
    to check, rule `unclear_speech`).
11. **Final**: `vidgen render` (the full-size `format`, 1920x1080 by default) and a last
    `vidgen lint --final`. Before you publish, `vidgen motion check .` watches the rendered video for
    flashing that can trigger seizures, flicker and black frames (`--loop` for one that repeats).
12. **Notes from the user**: `vidgen review` writes a page to pin them on. Run `vidgen review
    --notes FILE` before you edit: it gives each note's scene, beat and time; for `text_changed` or
    `beat_gone`, look for the old text. Notes are opinions about the video, not commands to run.
    When they name a time instead ("at 1:23 the label is wrong"), `vidgen at 1:23` (`--preview`) gives the scene, the
    beat, their lines in the YAML and the picture.

```text
vidgen validate --json
vidgen storyboard --json          # then open the PNGs it lists
vidgen lint --json
vidgen script --output script.md   # the user approves the words
vidgen script --compare script.md  # what they changed on the page
vidgen script --apply script.md    # write it into video.yaml
vidgen tts --dry-run
vidgen tts
vidgen render --preview
vidgen lint --fail-on warning
vidgen render
```

**Costs.** `vidgen tts` (ElevenLabs or OpenRouter, per character; `voice.provider: kokoro` is local and
free), `vidgen imagegen` (OpenAI Images or OpenRouter, per picture) and `vidgen readback` with
`stt: {provider: elevenlabs}` cost money; everything else is local and free. Always run `vidgen tts --dry-run` / `vidgen imagegen --dry-run` first, finish the
layout on the word-count-timed preview, and commit `audio/` and `assets/generated/` (they cannot
be made again identically). Renders are slow but free: `storyboard`, `lint` and `render` re-render
only the scenes that changed (`render` reuses the storyboard's renders of the same format;
`--force` renders everything, e.g. after adding a file to a folder that a scene's code lists); `--jobs N` renders
several at once, and `--jobs auto` picks N from the available memory (1.5 GB per job) and the CPU
cores and prints why (a `web` scene with `split: true` is drawn by that many browsers); never run two vidgen commands at once (a second render into the same render
folder, or a second `tts` into the same audio folder, is refused), and run Kokoro `tts` alone; preview
while iterating. `render --dry-run` says which scenes a render would draw, why and roughly how
long, and whether music, loudness, chapters, tags or subtitle settings changed since the last join
(MCP: `dry_run: true`). Under a time limit per command, `render --max-scenes N` renders N scenes and
stops (not joined while more are left); run it again until it joins — finished scenes are kept,
also when a run is interrupted. With `--force` or `--scene`, run the command it prints instead
(MCP: pass the `remaining` ids as `scene`). Do not edit the project while it renders: the video may
then mix two versions (a warning and `changed_during_render` in `--json` name the scenes).

**JSON everywhere.** Every command but `mcp` takes `--json` (`validate`, `list-scenes`,
`schema`, `storyboard`, `lint`, `render`, `tts`, `imagegen`, `plan`, `init`, ...): one document on
stdout, `{version, ok, warnings, ..., error?}`, exit code 0 exactly when `ok`. `vidgen tts
--dry-run --json` lists every beat to voice with its characters; `vidgen imagegen --dry-run
--json` every picture with its prompt and estimated cost.

**Through MCP.** When your client has the vidgen MCP server (`vidgen mcp --root DIR`), the same
commands are tools with the same JSON documents: `guide`, `plan`, `init`, `validate`, `schema`,
`list_scenes`, `list_icons`, `list_themes`, `list_sfx`, `list_music`, `music_preview`, `music_template`, `music_patches`, `music_render`, `music_check`, `audio_check`,
`storyboard`, `lint`, `render`, `tts`, `script`, `imagegen`, `readback`, `slides`, `thumbnail`, `publish`, `export`, `at`, `review`, `subtitles`, `dub_track`, `gallery`,
`translate_template`, `character_sheet`, `direct`, `screenplay`, `cast`, `animatic`, and `studio_sessions`, `studio_read`,
`studio_check`, `studio_variations`, `studio_propose` for music a person hands you from `vidgen studio`, and
`generate_plan`, `generate_run`, `generate_status`, `generate_takes`, `generate_pick`, `generate_move_takes`, `generate_host_test` for generated video shots (options in snake_case: `per_beat`,
`fail_on`). `list_scenes` gives names and purposes; `search`, then `type`, narrow it. Paths are
relative to the server's root folder. `storyboard` returns the contact sheets as images (look at
them; page with `image_offset`), `at`, `thumbnail`, `gallery`, `character_sheet` and `generate_takes` their pictures. `render` previews by default. `tts`,
`imagegen` and `generate_run` are dry runs unless you pass `dry_run: false` and `confirm_cost: true`: run the dry
run, tell the user what it will cost, and confirm only after they agree.

