"""Command-line interface."""

from __future__ import annotations

import argparse
import difflib
import json
import logging
import math
import os
import shutil
import sys
import tempfile
import time
import traceback
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager, redirect_stdout
from functools import partial
from pathlib import Path
from typing import Any, NoReturn

from pydantic import ValidationError

from vidgen import __version__, jsonout
from vidgen.colab import via_arg
from vidgen.config import preview_warnings
from vidgen.describe import describe_params
from vidgen.errors import Interrupted, Problem, VidgenError
from vidgen.includes import project_relative
from vidgen.next_command import go_on_text, render_command, tts_command
from vidgen.project import CONFIG_NAMES, CONFIG_SUFFIXES, Project, find_config_file
from vidgen.registry import SceneType
from vidgen.render.jobs import AUTO as AUTO_JOBS, PER_JOB_BYTES, JobsChoice, choose_jobs
from vidgen.scene_checks import backdrop_problems, each_warning_once, reveals_problems, scene_file_problems, themed_params
from vidgen.sheets import DEFAULT_WIDTH as DEFAULT_SHEET_WIDTH, parse_time
from vidgen.theme import Theme
from vidgen.validation import validation_problems

TEMPLATES_DIR = Path(__file__).parent / "templates"
#: Template files copied as ``.<name>`` by ``vidgen init``.
TEMPLATE_DOTFILES: tuple[str, ...] = ("gitignore",)
#: Subcommands that accept ``--json``.
JSON_COMMANDS: tuple[str, ...] = (
    "validate", "list-scenes", "list-themes", "list-icons", "list-sfx", "list-music", "list-pronunciation", "render", "schema", "storyboard", "lint",
    "thumbnail", "export", "subtitles", "dub-track", "translate-template", "slides", "article", "review", "player", "readback", "guide", "gallery", "plan",
    "init", "tts", "imagegen", "character-sheet", "direct", "screenplay", "cast", "animatic", "music", "story", "shorts", "audio",
    "generate", "motion", "at", "parts", "space-page", "publish", "narration", "script", "timings", "font",
)

#: What a command function returns: an exit code, or (with ``--json``) the JSON document.
CommandResult = int | dict[str, Any]


def _format_seconds(seconds: float) -> str:
    minutes, secs = divmod(round(seconds), 60)
    return f"{minutes}:{secs:02d}"


def cmd_init(args: argparse.Namespace) -> CommandResult:
    """Scaffold a new project from a template."""
    target = Path(args.dir)
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise VidgenError(f"{target} already exists and is not an empty directory")
    scaffold_project(target, args.example)
    if args.json:
        return jsonout.init_document(target, args.example)
    print(f"created project in {target}")
    print("next: edit video.yaml, then `vidgen validate`, `vidgen storyboard` (look at the PNGs), `vidgen lint`; "
          "when it reads well, `vidgen tts` and `vidgen render`")
    print("guide: `vidgen guide` (how to make a good video: workflow, pacing, scene types; for AI agents too)")
    return 0


def scaffold_project(target: Path, example: str = "minimal") -> None:
    """Copy the ``example`` template into ``target`` (created if needed): its files with dot files
    restored, ``assets/`` and ``extensions/``, the title derived from the folder name."""
    template = TEMPLATES_DIR / example
    # pip compiles a template's Python files where it installs them
    shutil.copytree(template, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    # Dot files are not packaged in the wheel, so the template stores them without the dot.
    for name in TEMPLATE_DOTFILES:
        if (target / name).is_file():
            (target / name).replace(target / f".{name}")
    for folder in ("assets", "extensions"):
        (target / folder).mkdir(exist_ok=True)
    config_file = target / "video.yaml"
    title = json.dumps(target.resolve().name.replace("_", " ").replace("-", " ").title(), ensure_ascii=False)
    config_file.write_text(
        config_file.read_text(encoding="utf-8").replace("__TITLE__", title), encoding="utf-8"
    )


def cmd_plan(args: argparse.Namespace) -> CommandResult:
    """Write a draft project from a Markdown outline, a plain-text script or a PowerPoint deck."""
    from vidgen.languages import normalize_language
    from vidgen.outline import parse_outline
    from vidgen.plan import PlanOptions, make_plan
    from vidgen.plan_yaml import write_plan
    from vidgen.pptx_outline import DECK_SUFFIXES, Deck, read_deck
    from vidgen.presets import BUILTIN_PRESETS

    source = Path(args.input)
    if not source.is_file():
        raise VidgenError(f"{source}: no such file (give a Markdown outline, a plain-text script or a PowerPoint deck)")
    is_deck = source.suffix.lower() in DECK_SUFFIXES
    try:
        text = "" if is_deck else source.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise VidgenError(f"{source}: cannot read it as UTF-8 text: {exc}") from None
    try:
        language = normalize_language(args.language) if args.language else None
    except ValueError as exc:
        raise VidgenError(f"--language: {exc}") from None
    if args.preset not in BUILTIN_PRESETS:
        close = difflib.get_close_matches(args.preset, list(BUILTIN_PRESETS), n=1)
        hint = f"; did you mean '{close[0]}'?" if close else ""
        raise VidgenError(f"unknown theme preset '{args.preset}'{hint} (presets: {', '.join(BUILTIN_PRESETS)})")
    with tempfile.TemporaryDirectory(prefix="vidgen-plan-") as pictures:  # those inside a deck
        if is_deck:
            deck = read_deck(source, Path(pictures))
        else:
            deck = Deck(parse_outline(text, plain=source.suffix.lower() in (".txt", ".text")))
        if not deck.blocks:
            raise VidgenError(f"{source}: no text to plan from")
        options = PlanOptions(
            title=args.title,
            default_title=source.stem.replace("_", " ").replace("-", " ").strip().capitalize() or "Untitled",
            language=language,
            base=Path(pictures) if is_deck else source.resolve().parent,
            chapters=not is_deck,  # every slide would get a card
        )
        plan = make_plan(deck.blocks, options)
        plan.notes.extend(deck.notes)
        output = Path(args.output) if args.output else Path(source.stem)
        result = write_plan(plan, output, fmt=args.format, preset=args.preset, source=source.name, force=args.force)
    project = Project.load(result.config)
    problems, _ = validate_all(project, keep_going=True)
    if args.json:
        return jsonout.plan_document(project, plan, result, problems, args.format)
    beats = sum(len(s.beats) for s in plan.scenes)
    print(
        f"planned {len(plan.scenes)} scenes ({beats} beats), about {_format_seconds(project.estimated_duration())}; "
        f"{plan.todo_count} TODOs to review (# TODO: in the config)"
    )
    id_width = max((len(s.id) for s in plan.scenes), default=0)
    type_width = max((len(s.type) for s in plan.scenes), default=0)
    for scene in plan.scenes:
        count = f"{len(scene.beats)} beat{'s' if len(scene.beats) != 1 else ''}" if scene.beats else f"{scene.duration:g} s"
        print(f"  {scene.id:<{id_width}}  {scene.type:<{type_width}}  {count:<8}  {scene.reason}")
    created = "created project in" if result.created else "wrote"
    print(f"{created} {result.root if result.created else result.config}")
    for rel in result.assets:
        print(f"  copied {rel}")
    for problem in problems:
        print(f"problem: {problem}", file=sys.stderr)
    print("next: refine the draft (read its # plan: and # TODO: comments), then `vidgen validate`, `vidgen storyboard`, `vidgen lint`")
    return 1 if problems else 0


def cmd_screenplay(args: argparse.Namespace) -> CommandResult:
    """Write a stage project from a screenplay."""
    from vidgen.plan_yaml import commented_yaml, write_project
    from vidgen.random_cast import parse_species
    from vidgen.screenplay import parse_screenplay, screenplay_project

    source = Path(args.input)
    if not source.is_file():
        raise VidgenError(f"{source}: no such file (give a screenplay, e.g. story.md)")
    try:
        text = source.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise VidgenError(f"{source}: cannot read it as UTF-8 text: {exc}") from None
    try:
        play = parse_screenplay(text)
    except VidgenError as exc:
        raise VidgenError(f"{source}: {exc}") from None
    output = Path(args.out) if args.out else Path(source.stem)
    cast, include = None, None
    if args.cast:
        from vidgen.includes import read_include_file

        cast_file = Path(args.cast)
        if not cast_file.is_file():
            raise VidgenError(f"--cast {cast_file}: no such file (give an include file with characters, voices and sets)")
        cast = read_include_file(cast_file)
        folder = output.parent if output.suffix.lower() in (".yaml", ".yml") else output
        include = project_relative(cast_file.resolve(), folder.resolve())
    draft = screenplay_project(
        play, source.stem.replace("_", " ").replace("-", " ").strip().capitalize() or "Untitled", cast, include,
        species=parse_species(args.species), seed=args.seed,
    )
    header = [
        f"# Written by `vidgen screenplay` from {source.name}: the screenplay's scenes as stage scenes, one",
        "# beat per line. Characters without a declaration got a generated look and a voice; auto_direct adds",
        "# the looks, reactions, gestures and close-ups. Check the # TODO: lines, then: vidgen validate,",
        "# vidgen storyboard, vidgen lint (`vidgen guide cartoons`).",
    ]
    scene_notes = [list(todos) for todos in draft.scene_todos]
    key_notes = {"characters": [f"generated: {', '.join(draft.generated)} (look and colours to adjust; `vidgen character-sheet --all`)"]} if draft.generated else {}
    if draft.notes:
        key_notes["voices" if "voices" in draft.config else "voice"] = [f"TODO: {n}" for n in draft.notes]
    yaml_text = commented_yaml(draft.config, header, key_notes, scene_notes, draft.beat_todos)
    result = write_project(yaml_text, output, force=args.force)
    project = Project.load(result.config)
    problems, _ = validate_all(project, keep_going=True)
    if args.json:
        return jsonout.screenplay_document(project, draft, result, problems)
    beats = sum(len(s.get("beats", [])) for s in draft.config["scenes"])   # a silent card has none
    print(
        f"wrote {len(draft.config['scenes'])} scenes ({beats} beats), {len(project.config.characters)} characters, "
        f"about {_format_seconds(project.estimated_duration())}; {draft.todo_count} TODOs to review (# TODO: in the config)"
    )
    print(f"{'created project in' if result.created else 'wrote'} {result.root if result.created else result.config}")
    for problem in problems:
        print(f"problem: {problem}", file=sys.stderr)
    print("next: `vidgen character-sheet --all`, `vidgen direct`, `vidgen storyboard`, `vidgen lint`; then `vidgen tts`")
    return 1 if problems else 0


def cmd_story(args: argparse.Namespace) -> CommandResult:
    """Draft a story cartoon project from a story in prose."""
    from vidgen import kokoro_voices
    from vidgen.fileio import write_text_atomic
    from vidgen.plan_yaml import target_paths, write_project
    from vidgen.story_draft import DraftOptions, draft_story, free_report_path, report_markdown, story_yaml
    from vidgen.story_text import read_story

    source = Path(args.input)
    if not source.is_file():
        raise VidgenError(f"{source}: no such file (give a story, e.g. story.md or story.txt)")
    try:
        text = source.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise VidgenError(f"{source}: cannot read it as UTF-8 text: {exc}") from None
    if args.narrator and args.narrator not in kokoro_voices.catalog()["voices"]:
        close = difflib.get_close_matches(args.narrator, list(kokoro_voices.catalog()["voices"]), n=1)
        hint = f"; did you mean '{close[0]}'?" if close else ""
        raise VidgenError(f"--narrator: '{args.narrator}' is not a Kokoro voice{hint} (e.g. {', '.join(kokoro_voices.voices_of('b')[:4])})")
    story = read_story(text)
    if not any(scene.lines for scene in story.scenes):
        raise VidgenError(f"{source}: no story text to draft from")
    title = source.stem.replace("_", " ").replace("-", " ").strip().capitalize() or "Untitled"
    options = DraftOptions(style=args.style, fmt=args.format, narrator=args.narrator, default_title=title, seed=args.seed, audio=args.audio)
    draft = draft_story(story, options)
    output = Path(args.out) if args.out else Path(source.stem)
    root, config_file = target_paths(output)
    if config_file.exists() and config_file.samefile(source):
        raise VidgenError(f"{config_file} is the story itself; choose another --out")
    report = free_report_path(root, source, args.force)
    result = write_project(story_yaml(draft, source.name, report.name), output, force=args.force)
    write_text_atomic(report, report_markdown(draft, source.name, result.config.name))
    project = Project.load(result.config)
    problems, _ = validate_all(project, keep_going=True)
    if args.json:
        return jsonout.story_document(project, draft, result, report, problems)
    doubtful = sum(1 for a in draft.attributions if a.speaker is None or a.confidence < 0.6)
    beats = sum(len(s.beats) for s in project.config.scenes)
    print(
        f"drafted {len(draft.scenes)} {'sections (audio only)' if args.audio else 'scenes'} ({beats} beats), {len(draft.cast)} characters, "
        f"{'first' if story.first_person else 'third'}-person, about {_format_seconds(project.estimated_duration())}; "
        f"{len(draft.attributions)} lines of dialogue ({doubtful} to check)"
    )
    for scene in draft.scenes:
        place = "" if args.audio else f" {scene.place:<8} {scene.light:<8}"
        print(f"  {scene.id:<16}{place} {', '.join(scene.cast) or '-'}")
    print(f"{'created project in' if result.created else 'wrote'} {result.root if result.created else result.config}; report: {report}")
    for problem in problems:
        print(f"problem: {problem}", file=sys.stderr)
    if args.audio:
        print(f"next: read {report.name}, then `vidgen validate`; `vidgen tts` when it reads well, then `vidgen render` (the .wav)")
    else:
        print(f"next: read {report.name}, then `vidgen validate`, `vidgen storyboard`, `vidgen lint`; `vidgen tts` when it reads well")
    return 1 if problems else 0


def cmd_shorts(args: argparse.Namespace) -> CommandResult:
    """Suggest Shorts cut from the video, and write them as variants."""
    from vidgen.shorts_suggest import report_text, suggest_shorts, write_suggestions

    project = Project.load(args.project)
    found = suggest_shorts(
        project, args.count, args.min, args.max, teaser=args.teaser, spoilers=args.spoilers, end_text=args.end_card,
    )
    written, problems = None, []
    if args.write and (found.shorts or found.teaser):
        written = write_suggestions(project, found, args.out)
        project = Project.load(project.config_file)
        problems, _ = validate_all(project, keep_going=True)
    if args.json:
        return jsonout.shorts_document(project, found, written, problems)
    print(
        f"{len(found.shorts)} Short(s) from {found.candidates} windows of {found.min_seconds:g}-{found.max_seconds:g} s "
        f"(film {_format_seconds(found.film_seconds)}, timed by {found.timed_by})"
    )
    if not found.shorts and found.teaser is None:
        print("no window fits: try other --min / --max")
        return 0
    print(report_text(found))
    if written is not None:
        print(f"{'wrote' if written.file_changed else 'unchanged:'} {written.file}" + (f"; {project.config_file.name} includes it" if written.config_changed else ""))
        for backup in written.backups:
            print(f"  backup: {backup}")
        for problem in problems:
            print(f"problem: {problem}", file=sys.stderr)
        names = [s.name for s in [*found.shorts, *([found.teaser] if found.teaser else [])]]
        print(f"next: vidgen storyboard --variant {names[0]} --per-beat 2 (look at the framing), vidgen lint --variant {names[0]}")
    else:
        print("next: --write to add them as variants (shorts.yaml, included by the config)")
    return 1 if problems else 0


def cmd_cast(args: argparse.Namespace) -> CommandResult:
    """Write a random, well-contrasted cast as an include file."""
    from vidgen.cartoon.contrast import MIN_CONTRAST
    from vidgen.config import CharacterEntry
    from vidgen.languages import normalize_language
    from vidgen.random_cast import cast_yaml, parse_species, random_cast

    species = parse_species(args.species)
    try:
        language = normalize_language(args.language) if args.language else None
    except ValueError as exc:
        raise VidgenError(f"--language: {exc}") from None
    out = Path(args.out)
    if out.suffix.lower() not in (".yaml", ".yml"):
        raise VidgenError(f"--out {out}: give a .yaml file (the cast is an include file)")
    if out.exists() and not args.force:
        raise VidgenError(f"{out} already exists (use --force to replace it)")
    voice = {"provider": args.provider, **({"voice": args.narrator} if args.narrator else {}), **({"model": args.model} if args.model else {})}
    if args.provider == "kokoro" and not args.narrator:
        voice["voice"] = "bf_emma"   # vidgen screenplay's narrator
    cast = random_cast(args.random, args.seed, species=species, voice=voice, language=language)
    for entry in cast.characters:   # what schu-video-generator wrote must load (a bug otherwise, never the user's fault)
        CharacterEntry.model_validate(entry)
    command = f"vidgen cast --random {args.random} --seed {args.seed}" + (f" --species {' '.join(species)}" if species != ["human"] else "")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(cast_yaml(cast, command), encoding="utf-8")
    if args.json:
        return jsonout.cast_document(out, cast, args.seed, species, voice["provider"], MIN_CONTRAST)
    print(f"wrote {len(cast.characters)} characters to {out} (lowest contrast between two: {cast.lowest_contrast:.2f}; lint look_alike warns below {MIN_CONTRAST:g})")
    for entry in cast.characters:
        look = entry["look"]
        said = cast.voices[entry["voice"]].get("voice", "set by hand")
        print(f"  {entry['name']:<6} {cast.kinds[entry['name']]:<9} voice {said:<12} {look.get('species', 'human')}, body {look['body']}, "
              f"hair {look.get('hair', 'none')}, clothes {entry['colors']['clothes']}")
    for note in cast.notes:
        print(f"TODO: {note}", file=sys.stderr)
    print(f"next: `include: [{out.name}]` in video.yaml or `vidgen screenplay STORY.md --cast {out}`; `vidgen character-sheet --all`")
    return 0


def project_problems(project: Project) -> list[Problem]:
    """Checks beyond config structure; returns the problems found (empty if none).

    Loads built-ins and the project's extensions in isolation (nothing leaks into the caller's
    registry), checks that every scene ``type`` is registered, validates each scene's
    ``params`` against the type's ``Params`` model (theme tokens against the project's theme)
    and runs the type's ``validate_project`` (e.g. missing asset files); checks the beats'
    ``actions`` (action names, options, targets of the scene) and the ``overlays`` (types,
    options, scene references); also checks the project's ``assets/icons``,
    the sounds of the scenes' ``sfx:`` lists and ``assets/sfx``, the ``music:`` sources, the narration MP3s, the
    ``soundfont:`` file, a designed
    ``thumbnail:``'s icon, image, highlight, preset and background and the ``characters:`` colours,
    SVG files and the shapes of their own poses, and the host's floor colour and a
    scene's own ``host:`` on a type that draws none, the ``backdrop:`` pictures, an audio
    file's cover, and that no render would overwrite a file the config names. Each problem points where its
    value is written: an ``include:`` file, a set.
    """
    from vidgen import extensions, registry
    from vidgen.actions import scene_actions
    from vidgen.audio_encode import cover_problems
    from vidgen.carry import carry_problems
    from vidgen.cartoon.cast import character_color_problems, character_look_problems, character_pose_problems
    from vidgen.cartoon.host import host_color_problems
    from vidgen.icons import PROJECT_ICONS_DIR, project_icons
    from vidgen.imagegen import imagegen_problems
    from vidgen.music import config_problems as music_problems
    from vidgen.videogen.shots import shot_problems
    from vidgen.output_guard import overwrite_problems, possible_outputs
    from vidgen.overlays import overlay_problems
    from vidgen.clip_join import match_previous_problems
    from vidgen.clip_pace import pace_problems
    from vidgen.sfx import config_problems as sfx_problems
    from vidgen.sound_cues import config_problems as sound_name_problems
    from vidgen.soundfont import soundfont_problems
    from vidgen.subtitles import file_problems as subtitle_file_problems
    from vidgen.thumbnail import thumbnail_problems
    from vidgen.terms import term_color_problems
    from vidgen.transitions import color_problems as transition_color_problems
    from vidgen.transitions import iris_problems
    from vidgen.overlap import start_problems
    from vidgen.tts.cache import narration_problems
    from vidgen.voices import voice_color_problems

    problems: list[Problem] = []
    try:
        with extensions.project_session(project) as theme:
            try:
                theme.preset_chain()
            except VidgenError as exc:  # every theme lookup would fail; nothing else to check
                return [Problem("theme.preset", str(exc))]
            try:
                project_icons(project.root)
            except VidgenError as exc:
                problems.append(Problem(PROJECT_ICONS_DIR.as_posix(), str(exc)))
            for i, scene in enumerate(project.config.scenes):
                entry = registry.find(scene.type)
                if entry is None:
                    problems.append(Problem(f"scenes[{i}].type", registry.unknown_type_message(scene.type)))
                    continue
                beat_problem = entry.cls.check_beat_count(len(scene.beats))
                if beat_problem is not None:
                    problems.append(Problem(f"scenes[{i}].beats", f"type '{scene.type}' {beat_problem}"))
                if scene.host not in (None, False) and not entry.cls.takes_host:
                    problems.append(Problem(f"scenes[{i}].host", f"type '{scene.type}' draws no host (remove host: here; the video's host: skips it)"))
                problems.extend(reveals_problems(i, scene, entry))
                params, param_problems = themed_params(i, scene, entry, theme)
                problems.extend(param_problems)
                _, action_problems = scene_actions(scene.type, entry.cls, scene, params, theme)
                problems.extend(Problem(f"scenes[{i}].{loc}", message) for loc, message in action_problems)
                if params is not None:
                    problems.extend(scene_file_problems(i, entry, params, project))
                    problems.extend(backdrop_problems(i, scene, entry, params, project))
            problems.extend(overlay_problems(project, theme))
            problems.extend(voice_color_problems(project.config, theme))
            problems.extend(character_color_problems(project.config, theme))
            problems.extend(host_color_problems(project.config, theme))
            problems.extend(character_look_problems(project.config, project.root))
            problems.extend(character_pose_problems(project.config, project.root))
            problems.extend(transition_color_problems(project.config, theme))
            problems.extend(Problem(loc, message) for loc, message in term_color_problems(project.config, theme))
            problems.extend(iris_problems(project.config))
            problems.extend(carry_problems(project.config))
            problems.extend(match_previous_problems(project.config))
            problems.extend(pace_problems(project.config))
            problems.extend(Problem(loc, message) for loc, message in sfx_problems(project.config, project.root))
            problems.extend(Problem(loc, message) for loc, message in sound_name_problems(project.config, project.root))
            problems.extend(Problem(loc, message) for loc, message in subtitle_file_problems(project))
            problems.extend(Problem(loc, message) for loc, message in music_problems(project.config, project.root))
            problems.extend(Problem(loc, message) for loc, message in soundfont_problems(project.config.soundfont, project.root))
            unreadable = narration_problems(project)
            problems.extend(unreadable or start_problems(project)[0])   # which measures the recordings
            problems.extend(thumbnail_problems(project, theme))
            problems.extend(cover_problems(project))
            problems.extend(overwrite_problems(project, possible_outputs(project)))
            problems.extend(Problem(loc, message) for loc, message in imagegen_problems(project))
            problems.extend(Problem(loc, message) for loc, message in shot_problems(project))
    except VidgenError as exc:
        problems.extend(exc.problems or [Problem("", str(exc))])
    return project.attributed(problems)


def check_project(project: Project) -> list[str]:
    """:func:`project_problems` as the lines ``vidgen validate`` prints."""
    return [str(p) for p in project_problems(project)]


@each_warning_once()
def validate_all(
    project: Project, keep_going: bool = False
) -> tuple[list[Problem], dict[str, Project | None]]:
    """Check ``project`` and every variant; returns the problems and the loaded variants.

    Problems and logged warnings of a variant that equal the base config's are not repeated. Each
    problem has the line and the scene it is written in (:meth:`Project.located`).
    A variant whose config does not load raises its :class:`VidgenError`, or with
    ``keep_going`` adds its problems and maps the variant to ``None``.
    """
    base = project_problems(project)
    problems = project.located(base)
    variants: dict[str, Project | None] = {}
    for name in project.config.variants:
        try:
            variant = Project.load(project.config_file, variant=name)
        except VidgenError as exc:
            if not keep_going:
                raise
            variants[name] = None
            problems.extend(exc.problems or [Problem("", str(exc), name)])
            continue
        variants[name] = variant
        problems.extend(p.in_variant(name) for p in variant.located(p for p in project_problems(variant) if p not in base))
    return problems, variants


def theme_warnings(project: Project) -> list[str]:
    """The project theme's colour pairs below WCAG AA (``theme_contrast``), as messages; empty
    when the theme cannot be resolved (an unknown preset is a problem, reported elsewhere)."""
    from vidgen import extensions
    from vidgen.lint.color import theme_contrast

    try:
        with extensions.project_session(project) as theme:
            checks = theme_contrast(theme)
    except VidgenError:
        return []
    return [f"theme contrast: {check}" for check in checks if not check.ok]


def missing_font_warnings(project: Project) -> list[str]:
    """One message per font family of the theme that is not installed; empty when the theme cannot
    be resolved, as in :func:`theme_warnings`."""
    from vidgen.fonts import missing_font_message
    from vidgen.render.fingerprint import missing_theme_fonts

    try:
        return [missing_font_message(family, project.root) for family in missing_theme_fonts(project)]
    except VidgenError:
        return []


def pronunciation_warnings(project: Project) -> list[str]:
    """``pronunciation:`` entries that match no beat, never apply or collide;
    built-in entries are not reported."""
    from vidgen.pronunciation import pronunciation_warnings as check

    return check(project.pronunciation, ((beat.id, beat.text) for _, beat in project.beats()), project.beat_pronunciation)


def validate_warnings(project: Project) -> list[str]:
    """What ``vidgen validate`` warns about (not problems): :func:`theme_warnings`,
    :func:`missing_font_warnings`,
    :func:`pronunciation_warnings`, named voices no beat uses and transitions that hold the
    scene before them longer, carries through a transition that moves them,
    a YouTube chapter list YouTube would ignore, texts a translation file leaves in
    the source language, words to highlight on the thumbnail that lack a translation and base
    pronunciations kept in another language, generated
    pictures not made yet and prompts asking for words in a picture, OpenRouter TTS models
    and voices not in the bundled list and ``timestamps`` it cannot honour, and SVG
    characters' unavailable actions and part warnings, parts the characters' own
    poses name that they do not have, characters sharing a voice and beat actions on a
    character that lacks the parts they need, front views asked of SVG characters,
    a host speaking only in its own voice without one, lines that overlap a
    line of their own voice, dubbed voices that lose their kind or merge and
    composed music without the ``music`` extra or the SoundFont, a cut that leaves out the scene of
    the thumbnail, a Short that is not vertical or longer than its ``max_seconds``, a planned length outside
    ``length:`` or an MP3 it cannot be planned with, ``3d`` scenes without Playwright or its Chromium,
    ``.woff2`` files in the project's ``fonts/`` folder, which vidgen does not read,
    emoji left out of on-screen texts, formulas and other marks drawn as written, narration the voice would read literally, text YAML drops as a comment, unused ``vars``, a
    ``preview`` of another shape than the ``format``, redacted files shown elsewhere and generated takes made for another shot."""
    from vidgen.carry import carry_warnings
    from vidgen.cuts import cut_warnings, shorts_warnings
    from vidgen.cartoon.cast import acting_warnings, character_look_warnings, character_pose_warnings, front_view_warnings, shared_voice_warnings
    from vidgen.cartoon.host import host_warnings
    from vidgen.chapter_export import chapter_warnings
    from vidgen.dubbing import dub_warnings
    from vidgen.drawable import emoji_warnings
    from vidgen.fonts import font_warnings
    from vidgen.imagegen import imagegen_warnings
    from vidgen.inline_marks import mark_warnings
    from vidgen.music import music_warnings
    from vidgen.music_pieces import piece_warnings
    from vidgen.narration_text import narration_text_warnings
    from vidgen.overlap import overlap_warnings, start_problems
    from vidgen.browser.chromium import install_warnings
    from vidgen.redact import redact_warnings
    from vidgen.thumbnail import thumbnail_warnings
    from vidgen.transitions import transition_warnings
    from vidgen.translation import has_own_translations, language_warnings, translation_warnings, untranslated_warnings
    from vidgen.tts import tts_warnings
    from vidgen.variables import variable_warnings
    from vidgen.video_length import length_warnings
    from vidgen.voices import voice_warnings
    from vidgen.videogen.take_moves import take_warnings
    from vidgen.word_anchors import word_anchor_warnings
    from vidgen.yaml_comments import yaml_comment_warnings

    return (
        yaml_comment_warnings(project)
        + variable_warnings(project)
        + preview_warnings(project.config)
        + theme_warnings(project)
        + missing_font_warnings(project)
        + font_warnings(project.root)
        + pronunciation_warnings(project)
        + narration_text_warnings(project)
        + voice_warnings(project.config, project.origins)
        + tts_warnings(project)
        + transition_warnings(project)
        + carry_warnings(project.config)
        + chapter_warnings(project)
        + translation_warnings(project)
        + ([] if has_own_translations(project) else untranslated_warnings(project))   # its own file: warned about above
        + language_warnings(project)
        + thumbnail_warnings(project)
        + imagegen_warnings(project)
        + character_look_warnings(project.config, project.root)
        + character_pose_warnings(project.config, project.root)
        + shared_voice_warnings(project.config)
        + acting_warnings(project)
        + front_view_warnings(project.config)
        + host_warnings(project.config)
        + overlap_warnings(project.config)
        + start_problems(project)[1]
        + word_anchor_warnings(project)
        + dub_warnings(project)
        + music_warnings(project.config)
        + piece_warnings(project.config, project.root)
        + cut_warnings(project)
        + shorts_warnings(project)
        + length_warnings(project)
        + install_warnings(project)
        + emoji_warnings(project)
        + mark_warnings(project)
        + redact_warnings(project)
        + take_warnings(project)
    )


def log_validate_warnings(project: Project, variants: dict[str, Project | None]) -> None:
    """Log :func:`validate_warnings` of ``project`` and of every loaded variant (a variant's
    warning that equals the base config's is not repeated), then those about files."""
    from vidgen.translated_files import last_film_warnings

    log = logging.getLogger("vidgen")
    base = validate_warnings(project)
    for message in base:
        log.warning(message)
    for name, variant in variants.items():
        if variant is not None:
            for message in validate_warnings(variant):
                if message not in base:
                    log.warning("[%s] %s", name, message)
    for message in variant_path_warnings(project, variants) + shared_output_warnings(project) + last_film_warnings(project):
        log.warning(message)


def shared_output_warnings(project: Project) -> list[str]:
    """One warning for each other config in the project folder that writes the same video."""
    video = project_relative(project.base_output_path(), project.root)
    return [
        f"{other} writes the same {video} as {project.config_file.name}: vidgen render refuses to replace the video of one "
        f"with that of the other; {project.own_name_advice(other)}"
        for other in project.configs_sharing_output()
    ]


def variant_path_warnings(project: Project, variants: dict[str, Project | None]) -> list[str]:
    """One warning for each pair of the video and its loaded ``variants`` whose renders write the
    same video or build folder (letter case ignored, as Windows and macOS do)."""
    warnings: list[str] = []
    seen: list[tuple[str | None, dict[str, tuple[Path, str]]]] = []
    for name, loaded in ((None, project), *variants.items()):
        if loaded is None:
            continue
        written = {str(path).casefold(): (path, render) for path, render in loaded.written_paths().items()}
        for other, others in seen:
            shared = next((key for key in written if key in others), None)
            if shared is None:
                continue
            path, (other_path, render) = written[shared][0], others[shared]
            shown = path.relative_to(project.root).as_posix() if path.is_relative_to(project.root) else str(path)
            warnings.append(
                f"variant '{name}' writes {shown}, which the {render} of {'the video' if other is None else f'variant {other!r}'} also writes"
                + ("" if path == other_path else " (Windows and macOS ignore letter case)")
                + (": rename the variant" if other is None else ": rename one of the variants")
            )
        seen.append((name, written))
    return warnings


def _invalid_project(project: Project, problems: list[Problem]) -> VidgenError:
    lines = [f"{project.config_file.name}: invalid project"]
    for problem in problems:
        lines.extend(f"  {line}" for line in str(problem).splitlines())
    return VidgenError("\n".join(lines), problems=problems)


def cmd_validate(args: argparse.Namespace) -> CommandResult:
    """Load the project (and every variant), check it and print a short summary."""
    from vidgen.music import music_summary, music_summary_line

    if args.json:
        return _validate_json(args.project)
    project = Project.load(args.project)
    # A variant that does not load is reported with the others' problems, not the end of the check.
    problems, variants = validate_all(project, keep_going=True)
    log_validate_warnings(project, variants)
    if problems:
        raise _invalid_project(project, problems)

    config = project.config
    n_beats = sum(1 for _ in project.beats())
    print(f"title:     {config.title}")
    print(f"scenes:    {len(config.scenes)}")
    print(f"beats:     {n_beats}")
    print(f"duration:  {duration_summary(project)}")
    if project.included_files:
        print(f"included:  {', '.join(project.included_labels)}")
    if config.variants:
        print(f"variants:  {', '.join(config.variants)}")
    if config.voices:
        counts = Counter(name or "default" for name in project.voice_names().values())
        print(f"voices:    {', '.join(f'{name} ({n} beats)' for name, n in counts.items())}")
    for line in pronunciation_summary_lines(project):
        print(line)
    for line in language_summary_lines(project, variants):
        print(line)
    for line in audio_summary_lines(project):
        print(line)
    for line in images_summary_lines(project, variants):
        print(line)
    for entry in music_summary(config, project.root):
        print(f"music:     {music_summary_line(entry)}")
    for line in hdr_summary_lines([project, *(v for v in variants.values() if v is not None)]):
        print(line)
    print("ok")
    return 0


def _validate_json(path: str) -> dict[str, Any]:
    """``vidgen validate --json``: like the human command, but every problem is reported in the
    document (a variant that does not load is a problem, not the end of the command)."""
    try:
        project = Project.load(path)
    except VidgenError as exc:
        return jsonout.validate_document(None, exc.problems or [Problem("", str(exc))], {}, exc)
    problems, variants = validate_all(project, keep_going=True)
    log_validate_warnings(project, variants)
    error = _invalid_project(project, problems) if problems else None
    from vidgen.music import music_summary

    images = [jsonout.images_json(p, found) for p, found in variant_images(project, variants)]
    return jsonout.validate_document(project, problems, variants, error, images=images, music=music_summary(project.config, project.root))


def duration_summary(project: Project) -> str:
    """``~3:44 (planned; 27 of 27 beats timed by their recordings)``: the planned length and what
    it comes from; the word-count estimate when it cannot be planned."""
    from vidgen import tts
    from vidgen.video_length import planned_length

    seconds = planned_length(project).seconds
    if seconds is None:
        return f"~{_format_seconds(project.estimated_duration())} (estimated from word count)"
    states = Counter(status.state for status in tts.audio_status(project))
    recorded = states.total() - states["missing"]
    if recorded:
        basis = f"planned; {recorded} of {states.total()} beats timed by their recordings"
        if states["stale"]:
            basis += f", {states['stale']} outdated"
    else:
        basis = "planned from word count" if states else "planned"
    return f"~{_format_seconds(seconds)} ({basis})"


def pronunciation_summary_lines(project: Project) -> list[str]:
    """``pronounce: built-in kokoro-en-us changes 3 beat(s): epoch (2), README (1)`` when
    built-in pronunciation entries change beats' spoken text; else nothing."""
    changes = project.builtin_changes()
    if not changes:
        return []
    counts = Counter(term for terms in changes.values() for term in terms)
    lists = sorted({str(project.beat_pronunciation(beat_id).builtin_list) for beat_id in changes})
    terms = ", ".join(f"{term} ({n})" for term, n in counts.items())
    return [f"{'pronounce:':<10} built-in {', '.join(lists)} changes {len(changes)} beat(s): {terms} (vidgen list-pronunciation)"]


def language_summary_lines(project: Project, variants: dict[str, Project | None]) -> list[str]:
    """``language: pt-BR (translations/pt.yaml: 40 translated, 2 stale)`` for the base config
    and each variant with a language or a translation file, each followed by
    ``dub [pt]: default bf_emma -> pf_dora (auto), ...`` when its voices are dubbed."""
    from vidgen.dubbing import dub_summary

    lines = []
    for p in [project, *(v for v in variants.values() if v is not None)]:
        report = p.translation
        if p.config.language is None and report is None:
            continue
        if p.variant is not None and p.config.language == project.config.language and report is None:
            continue
        what = p.config.language or "not set"
        if report is not None:
            counts = [f"{len(report.applied)} translated", *(f"{len(keys)} {word}" for word, keys in (("stale", report.stale), ("clashing", report.clashing)) if keys)]
            what += f" ({report.file}: {', '.join(counts)})"
        label = "language:" if p.variant is None else f"language [{p.variant}]:"
        lines.append(f"{label:<10} {what}" if p.variant is None else f"{label} {what}")
        dubbed = dub_summary(p)
        if dubbed is not None:
            label = "dub:" if p.variant is None else f"dub [{p.variant}]:"
            lines.append(f"{label:<10} {dubbed}" if p.variant is None else f"{label} {dubbed}")
    return lines


def audio_summary_lines(project: Project) -> list[str]:
    """``audio: 18 ok, 2 stale, 1 missing`` for the base config and for each variant that has
    its own audio folder (no API key needed)."""
    from vidgen import tts

    lines = []
    projects = [project] + [Project.load(project.config_file, variant=name) for name in project.config.variants]
    for p in projects:
        if p.variant is not None and not p.has_own_audio:
            continue
        label = "audio:" if p.variant is None else f"audio [{p.variant}]:"
        summary = tts.format_audio_summary(tts.audio_status(p))
        orphans = tts.orphaned_audio(p)
        if orphans:
            summary += f" ({len(orphans)} orphaned mp3)"
        lines.append(f"{label:<10} {summary}" if p.variant is None else f"{label} {summary}")
    return lines


def variant_images(project: Project, variants: dict[str, Project | None]) -> list[tuple[Project, list[Any]]]:
    """The ``generate:`` pictures (``SceneImage``) of the base config and of each loaded variant
    whose pictures differ from the base's; configs without any are left out."""
    from vidgen.imagegen import scene_images

    out: list[tuple[Project, list[Any]]] = []
    base_keys: set[str] | None = None
    for p in [project, *(v for v in variants.values() if v is not None)]:
        try:
            images = scene_images(p)
        except VidgenError:  # extensions that do not load are a problem reported above
            images = []
        keys = {i.request.key for i in images}
        if base_keys is None:
            base_keys = keys
        elif keys == base_keys:
            continue
        if images:
            out.append((p, images))
    return out


def images_summary_lines(project: Project, variants: dict[str, Project | None]) -> list[str]:
    """``images: 3 generated, 1 missing`` for the base config and each variant whose pictures
    differ (none without ``generate:`` params)."""
    from vidgen.imagegen import images_summary

    lines = []
    for p, images in variant_images(project, variants):
        label = "images:" if p.variant is None else f"images [{p.variant}]:"
        lines.append(f"{label:<10} {images_summary(images)}" if p.variant is None else f"{label} {images_summary(images)}")
    return lines


def _clip_names(project: Project) -> Iterator[str]:
    """The files of ``project``'s ``video_clip`` scenes, and of its ``picture_in_picture`` and
    ``cutaways`` overlays, as written."""
    from vidgen.clips import CLIP_SUFFIXES
    from vidgen.overlays import overlay_entries

    config = project.config
    yield from (str(spec.params["path"]) for spec in config.scenes if spec.type == "video_clip" and spec.params.get("path"))
    for entry in overlay_entries(project)[0]:
        if entry.config.type == "picture_in_picture":
            for options in (entry.raw, *(entry.override(spec) or {} for spec in config.scenes)):
                yield from map(str, (options.get("clips") or {}).values())
        elif entry.config.type == "cutaways":
            for options in (entry.raw, *(entry.override(spec) or {} for spec in config.scenes)):
                paths = (str(item.get("path")) for item in options.get("items") or [] if isinstance(item, dict))
                yield from (path for path in paths if path.lower().endswith(CLIP_SUFFIXES))


def hdr_summary_lines(projects: Sequence[Project]) -> list[str]:
    """``clips: assets/phone.mov is HDR (HLG); vidgen shows it in standard colours``: a line per
    kind of HDR among the clips that ``projects`` (a config and its variants) show."""
    from vidgen.clips import probe_clip

    by_kind: dict[str, list[str]] = {}
    for name, root in dict.fromkeys((name, p.root) for p in projects for name in _clip_names(p)):
        try:
            hdr = probe_clip(root / name).hdr
        except VidgenError:  # a scene type of the project's own may draw what is no clip
            continue
        if hdr is not None:
            by_kind.setdefault(hdr, []).append(name)
    return [
        f"{'clips:':<10} {', '.join(names)} {'is' if len(names) == 1 else 'are'} HDR ({hdr}); vidgen shows {'it' if len(names) == 1 else 'them'} in standard colours"
        for hdr, names in by_kind.items()
    ]


def cmd_imagegen(args: argparse.Namespace) -> CommandResult:
    """Generate the pictures of ``generate:`` params that are missing."""
    from vidgen.imagegen.run import run_imagegen

    started = time.monotonic()
    project = Project.load(args.project, variant=args.variant)
    plan = run_imagegen(project, scene_ids=args.scene, force=args.force, dry_run=args.dry_run)
    if args.json:
        return jsonout.imagegen_document(project, plan, args.dry_run, args.force, time.monotonic() - started)
    return 0


def variants_to_run(args: argparse.Namespace) -> dict[str | None, str | None]:
    """The variants a command runs, in order, each with its language (``None``: the base config):
    the ``--variant`` names, with ``--all-variants`` the base config and every variant, with
    ``--all-languages`` the base config and every variant in another language. Several: every config
    is loaded and the ``--scene`` / ``--only`` ids are looked up in it, before anything runs."""
    from vidgen.dubbing import language_variants

    options = vars(args)   # `tts` takes one --variant, `storyboard` and `thumbnail` no --all-languages
    all_languages, all_variants = options.get("all_languages", False), options.get("all_variants", False)
    names = options["variants"] if "variants" in options else [args.variant] if args.variant is not None else []
    chosen: list[str | None] = list(dict.fromkeys(names))
    if all_languages or all_variants:
        option, what = ("--all-variants", "every variant") if all_variants else ("--all-languages", "every variant in another language")
        others = [name for name, given in (("--variant", chosen), ("--all-languages", all_languages and all_variants)) if given]
        if others:
            raise VidgenError(f"{option} makes the base config and {what}: leave out {' and '.join(others)}")
        base = Project.load(args.project)
        chosen = [None, *(base.config.variants if all_variants else [name for name, _ in language_variants(base)])]
    elif len(chosen) < 2:   # its own run loads and checks it
        return {(chosen[0] if chosen else None): None}
    scene = options.get("scene") or []   # `thumbnail` takes one, not a list
    scene_ids = [*([scene] if isinstance(scene, str) else scene), *options.get("only", [])]
    languages: dict[str | None, str | None] = {}
    for name in chosen:
        project = Project.load(args.project, variant=name, output_dir=options.get("output_dir"), draft=options.get("draft", False))
        for scene_id in scene_ids:
            try:
                project.scene(scene_id)
            except VidgenError as exc:
                raise VidgenError(f"{'base config' if name is None else f'variant {name!r}'}: {exc}") from None
        languages[name] = project.config.language
    return languages


def each_variant(
    args: argparse.Namespace, command: str, variants: Mapping[str | None, str | None], run: Callable[[str | None], CommandResult]
) -> CommandResult:
    """``run(variant)`` for each of ``variants`` (:func:`variants_to_run`) in turn. One variant asked
    for: its own result. Else a heading line before each and the worst exit code, or with ``--json``
    one document whose ``variants`` (``--all-languages``: ``languages``) lists each one's."""
    all_languages, all_variants = (vars(args).get(name, False) for name in ("all_languages", "all_variants"))
    if len(variants) == 1 and not all_languages and not all_variants:
        return run(next(iter(variants)))
    results: list[CommandResult] = []
    for variant, language in variants.items():
        if not args.json:
            print(f"== {variant or 'base config'} ({language or 'no language'}) ==", flush=True)
        results.append(run(variant))
    if args.json:
        docs = [r for r in results if isinstance(r, dict)]
        return jsonout.envelope(command, all(d.get("ok", True) for d in docs), **{"languages" if all_languages else "variants": docs})
    return max((r for r in results if isinstance(r, int)), default=0)


def cmd_tts(args: argparse.Namespace) -> CommandResult:
    """Generate narration audio for beats whose MP3 is missing or stale (``--all-languages``: for
    every language, :func:`each_variant`, when all together are within the limit)."""
    variants = variants_to_run(args)
    planned = _paid_by_language(args, list(variants)) if args.all_languages and not args.dry_run else {}
    billed: dict[str | None, int] = {}

    def run(variant: str | None) -> CommandResult:
        try:
            result, billed[variant] = _tts(args, variant, planned.get(variant))
            return result
        except (VidgenError, KeyboardInterrupt) as exc:
            if args.all_languages and args.force and not args.dry_run:
                error = exc if isinstance(exc, VidgenError) else Interrupted()
                command = partial(tts_command, force=True, beat_ids=args.beat, voices=args.voice)
                raise _with_variants_left(args, list(variants), variant, error, "languages not voiced", command) from None
            raise

    result = each_variant(args, "tts", variants, run)
    if args.all_languages and args.dry_run:
        from vidgen.tts.run import paid_limit

        limit = paid_limit(Project.load(args.project), args.max_chars)
        problem = None if limit is None else limit.problem(sum(billed.values()), _all_languages(billed))
        print(f"dry run of all languages: {sum(billed.values())} characters to bill")
        if problem is not None:
            print(f"  problem: {problem} (a real run refuses)")
        if isinstance(result, dict):
            result |= {"paid_characters": sum(billed.values()), "problems": [problem] if problem is not None else []}
    return result


def _all_languages(billed: Mapping[str | None, int]) -> str:
    """``all languages together (base config 400, pt 450)``."""
    parts = [f"{variant or 'base config'} {paid}" for variant, paid in billed.items()]
    return f"all languages together ({', '.join(parts)})"


def _paid_by_language(args: argparse.Namespace, variants: Sequence[str | None]) -> dict[str | None, int]:
    """The characters ``vidgen tts --all-languages`` would bill for each of ``variants`` (``None``: the
    base config); refused when all together are over ``--max-chars`` or the base config's limit, or one is
    over its own. Empty when no limit is set."""
    from vidgen import extensions
    from vidgen.tts.run import over_limit_error, paid_limit, plan_without_writing

    projects = [Project.load(args.project, variant=name) for name in variants]
    limits = {project.variant: paid_limit(project, args.max_chars) for project in projects}
    if not any(limits.values()):
        return {}
    billed: dict[str | None, int] = {}
    for project in projects:
        with extensions.project_session(project):
            billed[project.variant] = plan_without_writing(project, beat_ids=args.beat, force=args.force, voices=args.voice).paid_characters
    command = partial(tts_command, projects[0].config_file, force=args.force, beat_ids=args.beat, voices=args.voice, dry_run=True)
    if (total := limits[None]) is not None and (problem := total.problem(sum(billed.values()), _all_languages(billed))) is not None:
        raise over_limit_error(problem, command(all_languages=True))
    for variant, limit in limits.items():
        if limit is not None and (problem := limit.problem(billed[variant], variant or "the base config")) is not None:
            raise over_limit_error(problem, command(variant=variant))
    return billed


def _with_variants_left(
    args: argparse.Namespace, variants: Sequence[str | None], failed: str | None, error: VidgenError, not_done: str, command: Callable[..., str]
) -> VidgenError:
    """``error`` of a run of several ``variants`` in the variant ``failed``, with the commands
    (``command(config_file, variant=...)``) for those that are ``not_done`` ("variants not rendered"):
    with ``--force`` or ``--scene`` the same command would make the finished ones again. Without, the
    text keeps saying to run it again, and only the details' ``commands`` name each variant."""
    left = list(variants[variants.index(failed):])
    started = error.details.get("commands", [])   # the beats or scenes left in the failed variant
    if "remaining" in error.details:   # these commands, or none when only a later step failed, finish it
        left = left[1:]
    if not left or len(left) == len(variants):   # the error says how to go on, or nothing was made
        return error
    commands = [command(find_config_file(args.project), variant=name) for name in left]
    text = str(error)
    if args.force or vars(args).get("scene"):
        text += f"\n{not_done} yet: {len(left)}; {'then ' if started else ''}{go_on_text(commands)}"
    error_type = Interrupted if isinstance(error, Interrupted) else VidgenError
    return error_type(text, problems=error.problems, details=error.details | {"commands": [*started, *commands]})


def _log_untranslated(project: Project) -> None:
    """Warn, before anything is voiced or rendered, that a language variant speaks the source text or
    keeps translations of texts that changed."""
    from vidgen.translation import reworded_warnings, untranslated_warnings

    for message in untranslated_warnings(project) + reworded_warnings(project):
        logging.getLogger("vidgen").warning(message)


def _tts(args: argparse.Namespace, variant: str | None, planned: int | None) -> tuple[CommandResult, int]:
    """``vidgen tts`` of one variant, and the characters it bills. ``planned``: what the check of all
    languages counted for it; it may not bill more."""
    from vidgen import extensions
    from vidgen.tts.run import run_tts

    started = time.monotonic()
    project = Project.load(args.project, variant=variant)
    _log_untranslated(project)
    with extensions.project_session(project):
        plan = run_tts(
            project, beat_ids=args.beat, force=args.force, dry_run=args.dry_run, voices=args.voice,
            max_chars=args.max_chars if planned is None else planned,
            limit_source="--max-chars" if planned is None else "what the check of all languages counted",
        )
    if args.json:
        return jsonout.tts_document(project, plan, args.dry_run, args.force, time.monotonic() - started), plan.paid_characters
    return 0, plan.paid_characters


def cmd_narration(args: argparse.Namespace) -> CommandResult:
    """``vidgen narration import``: the author's own recordings into the audio folder, by beat id
    or cut from one long reading (exit code 1 when a beat was not found in it)."""
    from vidgen.narration_import import import_narration

    started = time.monotonic()
    project = Project.load(args.project, variant=args.variant)
    source = Path(args.path)
    result = import_narration(project, source, beat_ids=args.beat, dry_run=args.dry_run)
    if args.json:
        return jsonout.narration_document(project, source, result, args.dry_run, time.monotonic() - started)
    return 1 if result.not_found else 0


def _print_any_language(text: str) -> None:
    """Print ``text``, which may be in any language, also when stdout is redirected on Windows: a
    redirected page gets a legacy code page there, which lacks most scripts."""
    if not sys.stdout.isatty() and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    print(text, end="")


def cmd_script(args: argparse.Namespace) -> CommandResult:
    """Print the whole narration on one page, or write it to ``--output``; with ``--compare``
    print what an edited page changes, with ``--apply`` write that into the project's files (exit
    code 1 when a changed beat was not written)."""
    from vidgen.narration_script import narration_script, script_page, write_script_page

    if args.beat and args.apply is None:
        raise VidgenError("--beat: only with --apply")
    if args.compare is not None or args.apply is not None:
        return _read_script_page(args)
    project = Project.load(args.project, variant=args.variant)
    _log_untranslated(project)
    script = narration_script(project)
    output = Path(args.output).resolve() if args.output else None
    page = script_page(script, args.format, output)
    if output is not None:
        write_script_page(project, page, output)
    if args.json:
        return jsonout.script_document(project, script, output)
    if output is None:
        _print_any_language(page)
    else:
        print(f"script: {output}")
    return 0


def cmd_timings(args: argparse.Namespace) -> CommandResult:
    """Print where every scene, beat and line of the planned film is, or write it with the words' times to ``--output``."""
    from vidgen.film_timings import film_timings, film_timings_text, write_film_timings

    project = Project.load(args.project, variant=args.variant)
    _log_untranslated(project)
    timings = film_timings(project, project.render_format(args.preview).fps)
    output = Path(args.output).resolve() if args.output else None
    if output is not None:
        write_film_timings(project, timings, output)
    if args.json:
        return jsonout.timings_document(project, timings, args.preview, output)
    if output is None:
        _print_any_language(film_timings_text(timings) + "\n")
    else:
        print(f"timings: {output}")
    return 0


def _read_script_page(args: argparse.Namespace) -> CommandResult:
    """``vidgen script --compare`` and ``--apply``."""
    from vidgen.narration_apply import apply_page, apply_report
    from vidgen.narration_edit import compare_page, comparison_report, load_page

    option = "--compare" if args.compare is not None else "--apply"
    wrong = [name for name, given in (("--output", args.output), ("--format", args.format)) if given]
    if wrong:
        raise VidgenError(f"{', '.join(wrong)}: only for writing the page, not with {option}")
    file = Path(args.compare if args.compare is not None else args.apply)
    page = load_page(file)
    project = Project.load(args.project, variant=args.variant)
    _log_untranslated(project)
    if args.apply is not None:
        comparison, applied = apply_page(project, page, args.beat)
        if args.json:
            return jsonout.script_apply_document(project, file, comparison, applied)
        _print_any_language(apply_report(project, comparison, applied) + "\n")
        return 1 if applied.not_written else 0
    comparison = compare_page(project, page)
    if args.json:
        return jsonout.script_comparison_document(project, file, comparison)
    _print_any_language(comparison_report(comparison) + "\n")
    return 0


def cmd_readback(args: argparse.Namespace) -> CommandResult:
    """Transcribe the beats' MP3s (speech to text, cached) and compare them with their texts:
    word error rate, differing words, unclear words and suggested fixes per beat."""
    from vidgen.readback import report_lines, run_readback

    started = time.monotonic()
    project = Project.load(args.project, variant=args.variant)
    result = run_readback(project, beat_ids=args.beat, force=args.force, max_wer=args.max_wer)
    if args.json:
        return jsonout.readback_document(project, result, time.monotonic() - started)
    for line in report_lines(result):
        print(line)
    return 0


def _config_text(data: dict[str, Any], config_file: Path) -> str:
    """``data`` in the format of ``config_file`` (JSON or YAML), to paste into it."""
    import yaml

    if config_file.suffix.lower() == ".json":
        return json.dumps(data, indent=2, ensure_ascii=False)
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True).rstrip("\n")


def cmd_translate_template(args: argparse.Namespace) -> CommandResult:
    """Write (or update) a variant's translation file: every translatable text with its source,
    keeping the translations it already holds. For a variant not in the config yet, print the
    entry to add."""
    from vidgen.translation import load_for_template, write_template

    project, new_variant = load_for_template(args.project, args.variant, args.lang)
    output = Path(args.output).resolve() if args.output else None
    result = write_template(project, language=args.lang, output=output, new_variant=new_variant)
    if args.json:
        return jsonout.translate_template_document(project, result)
    s = result.stats
    print(f"translations: {result.path}")
    print(f"language:     {result.language or 'not set (give --language, e.g. --language pt-BR)'}")
    parts = [f"{s.translated} translated", f"{len(s.untranslated)} to translate"]
    for name, keys in (("stale", s.stale), ("moved", s.moved), ("obsolete", s.obsolete), ("removed", s.removed), ("dropped", s.dropped)):
        if keys:
            parts.append(f"{len(keys)} {name}")
    print(f"texts:        {result.total} ({', '.join(parts)}); {result.references} references")
    if result.variants_entry is not None:
        print(f"next: add this to {project.config_file.name} (under an existing `variants:`, only the inner part), fill in the texts, then `vidgen validate`")
        print(_config_text({"variants": result.variants_entry}, project.config_file))
        return 0
    if not result.linked:
        where = f"variant '{project.variant}'" if project.variant else "config"
        print(f"next: add `translations: {result.rel}` to the {where}, fill in the texts, then `vidgen validate`")
    if result.language is not None and project.config.language != result.language:
        print(f"note: set `language: {result.language}` in the {'variant' if project.variant else 'config'} too")
    return 0


def cmd_render(args: argparse.Namespace) -> CommandResult:
    """Render what changed (every scene with ``--force``, or the ``--scene`` ones), join the
    scenes and write the MP4 and SRT (of each variant asked for, :func:`each_variant`)."""
    if args.jobs < 1:
        raise VidgenError("--jobs must be at least 1")
    if args.frames_per_beat is not None and args.frames_per_beat < 1:
        raise VidgenError("--frames-per-beat must be at least 1")
    whole_film = [name for name, given in (
        ("--scene", args.scene), ("--max-scenes", args.max_scenes), ("--audio-only", args.audio_only), ("--frames", args.frames),
        ("--frames-per-beat", args.frames_per_beat), ("--guide-passes", args.guide_passes), ("--keep-going", args.keep_going), ("--dry-run", args.dry_run),
    ) if given]
    if args.only and whole_film:
        raise VidgenError(f"--only: not with {', '.join(whole_film)}")
    variants = variants_to_run(args)

    def run(variant: str | None) -> CommandResult:
        try:
            return _render(args, variant)
        except VidgenError as exc:
            more_to_name = args.force or args.scene or "remaining" in exc.details   # the last: --max-scenes, whose details name commands
            if len(variants) > 1 and more_to_name and not args.audio_only and not args.dry_run:
                command = partial(
                    render_command, preview=args.preview, draft=args.draft, output_dir=Path(args.output_dir).resolve() if args.output_dir else None,
                    force=args.force, scene_ids=args.scene, max_scenes=args.max_scenes, no_audio=args.no_audio, keep_going=args.keep_going,
                    jobs=args.jobs, frames=_stills_per_beat(args), guide_passes=_guide_passes(args), intermediate=args.intermediate,
                    clean_intermediates=args.clean_intermediates, only=args.only,
                )
                raise _with_variants_left(args, list(variants), variant, exc, "variants not rendered", command) from None
            raise

    return each_variant(args, "render", variants, run)


def _stills_per_beat(args: argparse.Namespace) -> int:
    """The stills per beat ``--frames`` / ``--frames-per-beat`` ask for (0: none)."""
    return args.frames_per_beat or (1 if args.frames else 0)


def _render(args: argparse.Namespace, variant: str | None) -> CommandResult:
    from vidgen.render.pipeline import render_project
    from vidgen.render.size_limit import encode_text

    started = time.monotonic()
    project = Project.load(args.project, variant=variant, output_dir=args.output_dir, draft=args.draft)
    _log_untranslated(project)
    if args.audio_only or (project.config.audio_only and not args.only):
        return _render_audio(args, project, started)
    if args.intermediate is not None:   # the command line wins over render: in the config
        project.config.render.intermediate = args.intermediate
    if args.clean_intermediates:
        project.config.render.keep_intermediates = False
    if args.only:
        return _render_only(args, project, started)
    if args.dry_run:
        return _render_dry_run(args, project, started)
    result = render_project(
        project,
        preview=args.preview or args.draft,
        scenes=args.scene or None,
        no_audio=args.no_audio,
        keep_going=args.keep_going,
        jobs=args.jobs,
        frames=_stills_per_beat(args),
        force=args.force,
        max_scenes=args.max_scenes,
        guide_passes=_guide_passes(args),
    )
    if args.json:
        return jsonout.render_document(project, result, args.preview or args.draft, time.monotonic() - started)
    reused = f", {len(result.reused)} reused" if result.reused else ""
    print(f"rendered {len(result.rendered)} scene(s){reused}")
    print(f"video:     {result.output}")
    if "encode" in result.timings:
        print(f"encoded:   {encode_text(result.timings['encode'])}")
    print(f"subtitles: {result.srt}")
    if result.chapters is not None:
        print(f"chapters:  {result.chapters}")
    if result.frames_index is not None:
        print(f"frames:    {result.frames_index}")
    if result.thumbnail is not None:
        print(f"thumbnail: {result.thumbnail.path}")
    for scene_id, files in result.guide_passes.items():
        print(f"guide passes ({scene_id}): {', '.join(f.name for f in files)} in {files[0].parent}")
    print(f"duration:  {_format_seconds(result.duration)} ({result.duration:.2f} s)")
    mix = result.timings.get("mix")
    if mix is not None:
        print(f"loudness:  {_loudness_line(mix)}")
    if result.disk is not None:
        print(f"build:     {_build_line(project, args.preview or args.draft, result)}")
    return 0


def _render_only(args: argparse.Namespace, project: Project, started: float) -> CommandResult:
    """``vidgen render --only``: the scenes asked for with their sound, in a file of their own."""
    from vidgen.render.only import render_only

    preview = args.preview or args.draft
    result = render_only(project, preview, args.only, no_audio=args.no_audio, jobs=args.jobs, force=args.force)
    if args.json:
        return jsonout.render_only_document(project, result, preview, time.monotonic() - started)
    scenes = result.timings["scenes"]
    reused = len(scenes) - sum(scene["id"] in result.rendered for scene in scenes)
    print(f"rendered {len(result.rendered)} scene(s)" + (f", {reused} reused" if reused else ""))
    print(f"video:     {result.output}")
    for scene in scenes:
        print(f"  {_format_seconds(scene['start'])}  {scene['id']} ({scene['duration']:.2f} s)")
    print(f"duration:  {_format_seconds(result.duration)} ({result.duration:.2f} s)")
    if "mix" in result.timings:
        print(f"loudness:  {_loudness_line(result.timings['mix'])}")
    return 0


def _render_dry_run(args: argparse.Namespace, project: Project, started: float) -> CommandResult:
    """``vidgen render --dry-run``: which scenes would be rendered, why and roughly how long it takes; writes nothing."""
    from vidgen.browser.frames_clip import duration_text
    from vidgen.render.pipeline import plan_render, planned_join_changes
    from vidgen.render.reasons import reasons_text

    preview = args.preview or args.draft
    plan = plan_render(
        project, preview, args.scene or None, args.no_audio, _stills_per_beat(args), args.force, args.max_scenes, _guide_passes(args),
    )
    join_changes = planned_join_changes(project, preview)
    if args.json:
        return jsonout.render_plan_document(project, plan, join_changes, preview, not args.no_audio, time.monotonic() - started)
    width = max(len(scene.id) for scene in plan)
    said = {"render": "render", "later": "later run", "current": "current", "stale": "reused, out of date"}
    for scene in plan:
        time_text = f"~{duration_text(scene.seconds)}" if scene.seconds is not None else "time unknown" if scene.status in ("render", "later") else ""
        print("  ".join(part for part in (f"{scene.id:<{width}}", said[scene.status], reasons_text(scene.reasons), time_text) if part))
    to_render, later = ([scene for scene in plan if scene.status == status] for status in ("render", "later"))
    total = jsonout.total_seconds(plan)
    line = f"{len(to_render)} of {len(plan)} scene(s) to render"
    if to_render:
        line += f", {'time unknown' if total is None else f'~{duration_text(total)}'} with one job, without the join"
    if later:
        line += f"; {len(later)} more in later runs (--max-scenes), then the video is joined"
    elif join_changes:
        line += f"; the video is joined again: {', '.join(join_changes)} changed"
    print(line)
    return 0


def _build_line(project: Project, preview: bool, result: Any) -> str:
    """The build folder's size, its frames clips, the free disk and what this run deleted."""
    from vidgen.render.disk import size_text

    disk = result.disk
    line = f"{project.render_dir(preview)} {size_text(disk.total)} (frames clips {size_text(disk.frames_clips)}), {size_text(disk.free)} free"
    if result.removed:
        line += f"; {size_text(result.removed)} of frames clips deleted (keep_intermediates: false)"
    return line


def _guide_passes(args: argparse.Namespace) -> tuple[str, ...]:
    """The guide passes ``--guide-passes`` asks for."""
    from vidgen.three_d.passes import parse_passes

    try:
        return parse_passes(args.guide_passes, "--guide-passes")
    except ValueError as exc:
        raise VidgenError(str(exc)) from None


def _render_audio(args: argparse.Namespace, project: Project, started: float) -> CommandResult:
    """``vidgen render --audio-only`` (or ``audio_only: true``): the sound alone."""
    from vidgen.audio_only import render_audio

    video_only = [name for name, given in (
        ("--scene", args.scene), ("--no-audio", args.no_audio), ("--frames", args.frames or args.frames_per_beat),
        ("--max-scenes", args.max_scenes), ("--keep-going", args.keep_going), ("--guide-passes", args.guide_passes),
        ("--intermediate", args.intermediate), ("--clean-intermediates", args.clean_intermediates), ("--dry-run", args.dry_run),
    ) if given]
    if video_only:
        raise VidgenError(f"{', '.join(video_only)}: not with an audio-only render (no scene is rendered)")
    preview = args.preview or args.draft
    result = render_audio(project, preview=preview)
    if args.json:
        return jsonout.audio_render_document(project, result, preview, time.monotonic() - started)
    print(f"{'playlist:' if result.files else 'audio:':<10} {result.output}")
    split = result.timings.get("audio_output", {}).get("files", []) if result.files else []
    for entry, path in zip(split, result.files):
        verdict = "" if "check" not in entry else "  PASS" if entry["check"]["ok"] else "  FAIL"
        print(f"  {path.name}  {_format_seconds(entry['end'] - entry['start'])}{verdict}")
    print(f"timing:    {result.timing} ({len(result.timings['scenes'])} scenes, {sum(len(s['beats']) for s in result.timings['scenes'])} beats)")
    print(f"duration:  {_format_seconds(result.duration)} ({result.duration:.2f} s)")
    print(f"loudness:  {_loudness_line(result.timings['mix'], limiter=True)}")
    if result.check is not None and not result.files:
        print(f"check:     {result.check.line()}")
    elif result.check is not None:
        print(f"check:     {result.check.preset} {'PASS' if result.check.ok else 'FAIL'} (vidgen audio check: each file)")
    if "stereo" in result.timings:
        stereo = result.timings["stereo"]
        verdict = "PASS" if stereo["ok"] else "FAIL"
        print(f"mono:      {verdict}  " + "; ".join(f"{i['name']} {i['value']} ({i['target']})" for i in stereo["items"]))
    for kind, path in result.transcripts.items():
        print(f"{kind + ':':<10} {path}")
    print(f"timings:   {result.timings_file}")
    return 0


def cmd_audio(args: argparse.Namespace) -> CommandResult:
    """``vidgen audio check FILE|PROJECT``: measure an audio file and check it against the
    loudness presets; exit code 1 when the preset asked for (``--preset``, or
    the project's ``audio_output.loudness``) fails, or with ``--mono`` when a stereo file does not
    fold to mono well."""
    from vidgen import audio_check, delivery
    from vidgen.config import AudioConfig

    target = Path(args.target)
    audio = AudioConfig()
    wanted = args.preset
    project: Project | None = None
    timings: dict[str, Any] | None = None
    if target.is_dir() or target.name in CONFIG_NAMES:
        project = Project.load(target, variant=args.variant, output_dir=args.output_dir, draft=args.draft)
        audio = project.config.audio
        files, timings = delivery.rendered_files(project, args.preview or args.draft)
        for file in files:
            if not file.path.is_file():
                raise VidgenError(f"{file.path}: not rendered yet (vidgen render --audio-only)")
        if wanted is None and project.config.audio_output.loudness != "none":
            wanted = project.config.audio_output.loudness
    else:
        files = [delivery.RenderedFile(target, 0.0, math.inf, target.stem)]
    custom = args.lufs is not None or args.true_peak is not None
    if custom:
        audio = audio.model_copy(update={k: v for k, v in (("target_lufs", args.lufs), ("true_peak", args.true_peak)) if v is not None})
    names = [wanted] if wanted is not None else [*audio_check.PRESETS, *(["custom"] if custom else [])]
    presets = [audio_check.preset_named(n, audio) for n in names]
    lines = any(p.dialogue for p in presets) and project is not None and timings is not None
    failed = False
    documents = []
    measured_all = []
    for file in files:
        measured = audio_check.measure_file(file.path, momentary=lines)
        dialogue = delivery.dialogue(project, timings, file.start, file.end) if lines and project is not None and timings is not None else None
        results = audio_check.check_all(measured, presets, dialogue)
        measured_all.append((measured, dialogue))
        failed = failed or (wanted is not None and not results[0].ok)
        if measured.channels == 2:
            mono = audio_check.mono_check(measured)
            results.append(mono)
            failed = failed or (args.mono and not mono.ok)
        documents.append((file.path, measured, results))
    across = audio_check.files_check(measured_all) if len(files) > 1 else None
    failed = failed or (wanted is not None and across is not None and not across.ok)
    if args.json:
        path, measured, results = documents[0]
        extra: dict[str, Any] = {}
        if across is not None:
            extra = {"files": [{"file": str(p), "measured": m.to_json(), "checks": [r.to_json() for r in rs]} for p, m, rs in documents],
                     "files_check": across.to_json()}
        return jsonout.envelope("audio", not failed, file=str(path), measured=measured.to_json(), checks=[r.to_json() for r in results], **extra)
    for path, measured, results in documents:
        print(f"{path}: {audio_check.summary_line(measured)}")
        for result in results:
            print(f"  {result.line()}")
    if across is not None:
        print(f"{len(files)} files: {across.line()}")
    return 1 if failed else 0


def _loudness_line(mix: dict[str, Any], limiter: bool = False) -> str:
    """``-16.0 LUFS integrated, true peak -1.6 dBTP (normalised to -16, +4.2 dB; music: calm)``;
    with ``limiter`` also the limiter's largest gain reduction."""
    if mix["integrated_lufs"] is None:
        level = "silent"
    elif mix.get("mono"):  # both channels the same: what the one-channel file measures
        from vidgen.mix import DUAL_MONO_LU

        level = f"{mix['integrated_lufs'] - DUAL_MONO_LU:.1f} LUFS integrated (mono)"
    else:
        level = f"{mix['integrated_lufs']:.1f} LUFS integrated"
    peak = "" if mix["true_peak_dbtp"] is None else f", true peak {mix['true_peak_dbtp']:.1f} dBTP"
    notes = []
    if mix["normalized"] and mix.get("target_rms") is not None:
        notes.append(f"normalised to RMS {mix['target_rms']:g} dB, {mix['gain_db']:+.1f} dB")
    elif mix["normalized"] and mix.get("mono"):
        from vidgen.mix import DUAL_MONO_LU

        notes.append(f"normalised to {mix['target_lufs'] - DUAL_MONO_LU:.3g} as mono, {mix['gain_db']:+.1f} dB")
    elif mix["normalized"]:
        notes.append(f"normalised to {mix['target_lufs']:g}, {mix['gain_db']:+.1f} dB")
    if mix.get("levelled_db") is not None:
        notes.append(f"voice levelled up to {mix['levelled_db']:.1f} dB")
    if limiter and mix.get("limited_db"):
        notes.append(f"limiter up to {mix['limited_db']:.1f} dB")
    if mix["music"]:
        notes.append("music: " + ", ".join(m["source"] for m in mix["music"]))
    return level + peak + (f" ({'; '.join(notes)})" if notes else "")


def cmd_motion(args: argparse.Namespace) -> CommandResult:
    """``vidgen motion check FILE|PROJECT``: watch a rendered video at low resolution for blank
    frames, flashes, flicker, pops, strobing, flashing that can trigger seizures, frozen stretches
    and jumps at cuts, with a contact strip per finding; nothing is rendered."""
    from vidgen import motion_check

    target = Path(args.target)
    thresholds = motion_check.Thresholds().with_overrides(args.threshold)
    if target.is_dir() or target.suffix.lower() in CONFIG_SUFFIXES:
        project = Project.load(target, variant=args.variant, output_dir=args.output_dir, draft=args.draft)
        preview = args.preview or args.draft
        source = motion_check.project_source(project, preview, args.source)
        out = Path(args.out) if args.out else project.render_dir(preview) / "motion"
    else:
        if args.source == "scenes" or args.variant or args.preview or args.draft:
            raise VidgenError(f"motion check {target}: --source scenes, --variant, --preview and --draft are for a project folder, not a video file")
        source = motion_check.file_source(target)
        out = Path(args.out) if args.out else Path(f"{target.stem}_motion")
    report = motion_check.run_check(source, thresholds, None if args.no_strips else out, args.subject, args.loop)
    failed = report.fails(args.fail_on)
    if args.json:
        return jsonout.envelope("motion", not failed, action="check", **motion_check.report_json(report))
    print(motion_check.report_text(report))
    return 1 if failed else 0


def cmd_at(args: argparse.Namespace) -> CommandResult:
    """``vidgen at [PROJECT] TIME...``: the scene, the beat, their lines in the config and the word at times of the
    rendered film, each with its picture."""
    from vidgen.film_at import look_at, look_text

    folder, times = _project_and_times(args.times)
    project = Project.load(folder, variant=args.variant, output_dir=args.output_dir)
    look = look_at(project, args.preview, times, args.around, args.count)
    if args.json:
        return jsonout.at_document(project, look, args.preview)
    _print_any_language(look_text(look) + "\n")
    return 0


def _project_and_times(values: Sequence[str]) -> tuple[str, list[float]]:
    """``[PROJECT] TIME...``, told apart by their form (a folder named ``12`` is written ``./12``)."""
    times: list[float] = []
    others: list[tuple[str, ValueError]] = []
    for value in values:
        try:
            times.append(parse_time(value))
        except ValueError as exc:
            others.append((value, exc))
    if len(others) > 1 or not times:
        raise VidgenError(str(others[-1][1]))
    return others[0][0] if others else ".", times


def cmd_storyboard(args: argparse.Namespace) -> CommandResult:
    """Render what is needed with frame stills and write contact sheets (PNG) of the video (of each
    variant asked for, :func:`each_variant`)."""
    return each_variant(args, "storyboard", variants_to_run(args), partial(_storyboard, args))


def _storyboard(args: argparse.Namespace, variant: str | None) -> CommandResult:
    from vidgen.storyboard import make_storyboard
    from vidgen.storyboard_changes import changes_text

    started = time.monotonic()
    project = Project.load(args.project, variant=variant)
    result = make_storyboard(
        project,
        preview=not args.final,
        scenes=args.scene or None,
        per_beat=args.per_beat,
        width=args.width,
        jobs=args.jobs,
        force=args.force,
        changes=args.changes,
    )
    if args.json:
        return jsonout.storyboard_document(project, result, time.monotonic() - started)
    reused = f", {len(result.reused)} reused" if result.reused else ""
    print(f"rendered {len(result.rendered)} scene(s){reused}")
    if result.changes is not None:
        print(changes_text(result.changes))
    print(f"storyboard: {result.folder}")
    for sheet in result.sheets:
        rel = sheet.path.relative_to(result.folder).as_posix()
        print(f"  {rel}  ({len(sheet.stills)} still{'s' if len(sheet.stills) != 1 else ''}, {sheet.width}x{sheet.height})")
    return 0


def cmd_animatic(args: argparse.Namespace) -> CommandResult:
    """The storyboard's stills timed to the narration, with its audio and captions, as an MP4."""
    from vidgen.animatic import make_animatic

    started = time.monotonic()
    project = Project.load(args.project, variant=args.variant, output_dir=args.output_dir)
    result = make_animatic(project, no_audio=args.no_audio, captions=args.captions, jobs=args.jobs)
    elapsed = time.monotonic() - started
    if args.json:
        return jsonout.animatic_document(project, result, elapsed)
    reused = f", {len(result.reused)} reused" if result.reused else ""
    print(f"rendered {len(result.rendered)} scene(s) for their stills{reused}")
    print(f"animatic:  {result.output}")
    print(f"stills:    {len(result.holds)} ({result.format.width}x{result.format.height}, captions {'on' if result.captions else 'off'})")
    print(f"duration:  {_format_seconds(result.duration)} ({result.duration:.2f} s), made in {elapsed:.1f} s")
    if result.mix is not None:
        print(f"loudness:  {_loudness_line(result.mix)}")
    return 0


def _cli_thumbnail(project: Project, args: argparse.Namespace) -> Any:
    """The frame thumbnail of ``--scene`` / ``--beat`` / ``--at`` / ``--no-overlays`` (keeping the
    config's ``jpeg``); ``None`` without ``--scene``."""
    from vidgen.config import ThumbnailConfig

    if args.scene is None:
        if args.beat is not None or args.at is not None or args.no_overlays:
            raise VidgenError("--beat, --at and --no-overlays choose a frame of --scene ID; add --scene")
        return None
    beat: str | int | None = args.beat
    if beat is not None and beat.isdigit() and beat not in {b.id for b in project.scene(args.scene).beats}:
        beat = int(beat)  # a beat number, unless a beat is called that
    try:
        spec = ThumbnailConfig(
            scene=args.scene, beat=beat, at=args.at, overlays=False if args.no_overlays else None,
            jpeg=project.config.thumbnail.jpeg if project.config.thumbnail is not None else False,
        )
    except ValidationError as exc:
        raise VidgenError("; ".join(str(p) for p in validation_problems(exc, ("thumbnail",), ThumbnailConfig))) from None
    problems = project.config.thumbnail_problems(spec)
    if problems:
        raise VidgenError("; ".join(problems))
    return spec


def cmd_thumbnail(args: argparse.Namespace) -> CommandResult:
    """Write the video's thumbnail (the config's ``thumbnail:``, or a frame chosen with ``--scene``),
    of each variant asked for (:func:`each_variant`)."""
    if args.jobs < 1:
        raise VidgenError("--jobs must be at least 1")
    return each_variant(args, "thumbnail", variants_to_run(args), partial(_thumbnail, args))


def _thumbnail(args: argparse.Namespace, variant: str | None) -> CommandResult:
    from vidgen.thumbnail import make_thumbnail

    started = time.monotonic()
    project = Project.load(args.project, variant=variant, output_dir=args.output_dir)
    spec = _cli_thumbnail(project, args)
    result = make_thumbnail(project, preview=args.preview, spec=spec, jpeg=True if args.jpeg else None, jobs=args.jobs)
    if args.json:
        return jsonout.thumbnail_document(project, result, args.preview, time.monotonic() - started)
    source = result.source
    if result.kind == "frame":
        what = f"frame {source['frame']} of {source['scene']}" + (f" ({source['beat']})" if source["beat"] else "")
        what += f" @ {source['time']:.2f} s" + ("" if source["overlays"] else ", no overlays" if source["render"] else ", its page alone with the thumbnail's data")
    else:
        what = f"designed, title {source['title_px']} px"
    if result.kept_edit:
        print(f"thumbnail: {result.path}  (your edited file, left as it is)")
    else:
        print(f"thumbnail: {result.path}  ({result.width}x{result.height}, {what}, {result.bytes / 1e3:.0f} KB)")
    if result.jpeg is not None and result.jpeg_bytes is not None:
        print(f"jpeg:      {result.jpeg}  ({result.jpeg_bytes / 1e3:.0f} KB)")
    if not result.kept_edit:   # the small copy shows vidgen's own picture
        print(f"small:     {result.small}  (as YouTube shows it small; look at it)")
    if result.rendered:
        print(f"rendered {len(result.rendered)} scene(s) for it: {', '.join(result.rendered)}")
    for check in result.checks:
        print(str(check))
    return 0


def cmd_publish(args: argparse.Namespace) -> CommandResult:
    """Write the final video's upload texts and print what is still missing; exit code 1 when a check is an error."""
    from vidgen.publish import write_publish

    project = Project.load(args.project, variant=args.variant, output_dir=args.output_dir)
    result = write_publish(project)
    if args.json:
        return jsonout.publish_document(project, result)
    print(f"publish: {result.path}")
    for check in result.checks:
        print(str(check))
    return 1 if result.failed else 0


def cmd_still(args: argparse.Namespace) -> CommandResult:
    """Write single frames of a ``web`` scene's page (PNG) without rendering its clip."""
    from vidgen.web.still import Moment, make_web_stills

    if args.scene is None:
        raise VidgenError("which scene? give --scene ID (vidgen still draws frames of one web scene's page)")
    started = time.monotonic()

    def report(still: Any) -> None:
        print(f"still: {still.path}  (frame {still.frame}, {still.time:.3f} s, drawn in {still.seconds:.2f} s)", flush=True)

    result = make_web_stills(
        args.project, args.scene, moments=[Moment(kind, value) for kind, value in args.moments or []], count=args.count,
        size=args.size, variant=args.variant, out=Path(args.out) if args.out else None,
        sheet=Path(args.sheet) if args.sheet else None, columns=args.columns, exact=args.exact, transparent=args.transparent,
        data=dict(args.data), on_still=report,
    )
    elapsed = time.monotonic() - started
    if args.json:
        return jsonout.still_document(result, elapsed)
    if result.sheet is not None:
        print(f"sheet: {result.sheet}")
    drawing = sum(still.seconds for still in result.stills)
    print(f"{len(result.stills)} still(s) of {result.scene} ({result.entry}) at {result.width}x{result.height}, {result.fps} fps "
          f"({result.size}{', every frame stepped' if result.exact else ''}): page ready in {result.load_seconds:.1f} s, "
          f"{drawing / len(result.stills):.2f} s per still, {elapsed:.1f} s in all")
    return 0


def cmd_space_page(args: argparse.Namespace) -> CommandResult:
    """``vidgen space-page``: write the page a ``space`` scene draws as a ``web`` scene's script, to go on
    in code, and print the ``web`` scene to put in its place."""
    import yaml

    from vidgen import extensions
    from vidgen.cellworld import did_you_mean
    from vidgen.scenes.space import Space, written_out

    if args.scene is None:
        raise VidgenError("which scene? give --scene ID (a space scene of the project)")
    project = Project.load(args.project)
    known = [s.id for s in project.config.scenes]
    if args.scene not in known:
        raise VidgenError(f"unknown scene '{args.scene}'{did_you_mean(args.scene, known)} (space scenes: "
                          f"{', '.join(s.id for s in project.config.scenes if s.type == 'space') or 'none'})")
    spec = project.scene(args.scene)
    if spec.type != "space":
        raise VidgenError(f"scene '{args.scene}' is a {spec.type} scene: vidgen space-page writes out the page of a space scene")
    with extensions.project_session(project):
        params = Space.Params.model_validate(spec.params)
    rel = args.out or f"extensions/{spec.id}.js"
    target = project.root / rel
    if not target.resolve().is_relative_to(project.root.resolve()):
        raise VidgenError(f"--out {rel}: the script goes in the project folder (a path inside {project.root})")
    if target.exists() and not args.force:
        raise VidgenError(f"{rel} exists already (use --force to write over it)")
    seconds = spec.duration - Space.outro_seconds(spec.params) if spec.duration else None
    source, web = written_out(params, spec.id, Path(rel).as_posix(), seconds)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")
    scene = {"id": spec.id, "type": "web", **({"duration": spec.duration} if spec.duration else {}), "params": web}
    text = yaml.safe_dump([scene], sort_keys=False, allow_unicode=True, width=120)
    if args.json:
        return jsonout.space_page_document(spec.id, target, scene)
    print(f"wrote {target} ({len(source.splitlines())} lines): the page of space scene '{spec.id}', yours to edit")
    print("put this web scene in its place in video.yaml (it draws the same picture):")
    print(text.rstrip())
    return 0


def cmd_parts(args: argparse.Namespace) -> CommandResult:
    """``vidgen parts``: a labelled contact sheet of the ready-made three.js parts, or with
    ``--list`` their names and the line that uses each."""
    from vidgen.web import parts

    chosen = parts.select_parts(parts.read_parts(), args.names, args.kind)
    if args.list:
        if args.json:
            return jsonout.envelope("parts", True, action="list", parts=[p.to_json() for p in chosen])
        print(parts.list_text(chosen))
        return 0
    tile = parts.parse_tile(args.size, len(chosen) == 1)
    out = Path(args.out) if args.out else Path("parts_sheet.png")

    def report(k: int, n: int, done: Any) -> None:
        print(f"[{k}/{n}] {done.part.name}  {done.seconds:.2f} s", file=sys.stderr if args.json else sys.stdout, flush=True)

    result = parts.make_parts_sheet(chosen, out, tile=tile, columns=args.columns, time_limit=args.time_limit, on_tile=report)
    drawing = sum(t.seconds for t in result.tiles)
    if args.json:
        return jsonout.envelope("parts", True, action="sheet", sheet=str(result.path), size=list(result.size), tile=list(result.tile),
                                columns=result.columns, parts=[{**t.part.to_json(), "seconds": round(t.seconds, 3)} for t in result.tiles],
                                skipped=[p.name for p in result.skipped], load_seconds=round(result.load_seconds, 3), seconds=round(result.seconds, 3))
    print(f"sheet: {result.path}  ({result.size[0]}x{result.size[1]}, {len(result.tiles)} part(s) at {tile[0]}x{tile[1]})")
    if result.skipped:
        print(f"left out at the time limit ({args.time_limit:g} s): {', '.join(p.name for p in result.skipped)}")
    if result.tiles:
        print(f"page ready in {result.load_seconds:.1f} s, {drawing / len(result.tiles):.2f} s per part, {result.seconds:.1f} s in all")
    return 0


def cmd_character(args: argparse.Namespace) -> int:
    """Print a declared character's look, colours, poses and expressions; with ``--png``, also write one still of it."""
    from vidgen import extensions
    from vidgen.cartoon.cast import character_lines, find_character, pose_lines

    project = Project.load(args.project, variant=args.variant)
    entry = find_character(project.config, args.name)
    with extensions.project_session(project) as theme:
        for line in [*character_lines(entry, theme, project.root), *pose_lines(entry)]:
            print(line)
        if args.png is not None:
            from vidgen.cartoon.still import write_character_png

            still = write_character_png(project, entry, theme, Path(args.png) if args.png else None, facing=args.facing)
            print(f"png: {still.path}  ({still.width}x{still.height}, facing {args.facing})")
    return 0


def cmd_character_sheet(args: argparse.Namespace) -> CommandResult:
    """Write a character sheet (every pose, expression and mouth shape on one PNG) of one declared
    character, or of each with no NAME / ``--all``."""
    from vidgen import extensions
    from vidgen.cartoon.cast import find_character
    from vidgen.cartoon.still import write_character_sheet

    started = time.monotonic()
    name, where = args.name, args.project
    if args.all:
        if name is not None and where != ".":
            raise VidgenError("--all takes no character name: vidgen character-sheet --all [PROJECT]")
        name, where = None, name or where
    project = Project.load(where, variant=args.variant)
    if name is not None and args.output:
        targets = [(find_character(project.config, name), Path(args.output))]
    elif args.output:
        raise VidgenError("--output needs a character NAME (each character gets its own sheet)")
    else:
        entries = [find_character(project.config, name)] if name is not None else list(project.config.characters)
        if not entries:
            raise VidgenError("the video declares no characters (characters: in video.yaml)")
        targets = [(entry, None) for entry in entries]
    with extensions.project_session(project) as theme:
        sheets = [write_character_sheet(project, entry, theme, path) for entry, path in targets]
    if args.json:
        return jsonout.character_sheet_document(project, sheets, time.monotonic() - started)
    for sheet in sheets:
        counts = ", ".join(f"{len(s.names)} {s.title}" for s in sheet.sections)
        print(f"character sheet: {sheet.path}  ({sheet.width}x{sheet.height}, {counts}, {sheet.bytes / 1e3:.0f} KB)")
    return 0


def cmd_direct(args: argparse.Namespace) -> CommandResult:
    """Show the actions automatic directing (``auto_direct``) adds to the beats of the stage
    scenes; with ``--print``, as YAML to paste into ``video.yaml``."""
    from vidgen import extensions
    from vidgen.cartoon.directing import auto_label, directions_yaml, project_directions

    project = Project.load(args.project, variant=args.variant)
    known = [s.id for s in project.config.scenes]
    unknown = [sid for sid in args.scene if sid not in known]
    if unknown:
        raise VidgenError(f"unknown scene(s): {', '.join(unknown)}; scenes: {', '.join(known)}")
    with extensions.project_session(project):
        directed = project_directions(project, args.scene or None)
    if args.json:
        return jsonout.direct_document(project, directed)
    if args.print:
        print(directions_yaml(directed), end="")
        return 0
    if not directed:
        print("auto_direct adds nothing: it is off (auto_direct: true turns it on), or no character speaks to another on a stage")
        return 0
    for scene_id, beats in directed.items():
        count = sum(len(b.actions) for b in beats)
        print(f"scene {scene_id}: {count} automatic action{'s' if count != 1 else ''}")
        for beat in beats:
            print(f"  {beat.beat}: {'  ·  '.join(auto_label(a) for a in beat.actions)}")
    print("vidgen direct --print writes them as YAML to paste into video.yaml and edit")
    return 0


def _slides_options(args: argparse.Namespace) -> None:
    """Options of one deck format given with the other are errors (before anything renders)."""
    if args.format == "pdf":
        wrong = [name for name, given in (("--audio", args.audio), ("--separate", args.separate)) if given]
        if wrong:
            raise VidgenError(f"{', '.join(wrong)}: only for the HTML deck (--format html)")
    else:
        wrong = [name for name, given in (("--notes", args.notes), ("--title-page", args.title_page), ("--paper", args.paper)) if given]
        if wrong:
            raise VidgenError(f"{', '.join(wrong)}: only for the PDF deck (--format pdf); the HTML deck always has the notes")


def cmd_slides_pdf(args: argparse.Namespace, project: Project, started: float) -> CommandResult:
    """``vidgen slides --format pdf``: the PDF deck."""
    from vidgen.slides_pdf import DEFAULT_PDF_QUALITY, make_slides_pdf

    result = make_slides_pdf(
        project,
        preview=not args.final,
        mode=args.mode,
        per_beat=args.per_beat,
        overlays=args.overlays,
        dedupe=not args.no_dedupe,
        notes=args.notes,
        title_page=args.title_page,
        paper=args.paper or "a4",
        image_format=args.image_format or "jpeg",
        quality=args.quality if args.quality is not None else DEFAULT_PDF_QUALITY,
        max_width=args.max_width,
        output=Path(args.output).resolve() if args.output else None,
        jobs=args.jobs,
        force=args.force,
    )
    if args.json:
        return jsonout.slides_pdf_document(project, result, time.monotonic() - started)
    deck = result.deck
    reused = f", {len(deck.reused)} reused" if deck.reused else ""
    print(f"rendered {len(deck.rendered)} scene(s){reused}")
    note = f", {deck.merged} alike merged" if deck.merged else ""
    print(f"slides: {result.path}  ({len(deck.slides)} slides from {deck.stills} stills{note}, {result.pages} pages, {result.bytes / 1e6:.1f} MB)")
    options = result.options
    quality = "" if options.image_format == "png" else f" q{options.quality}"
    layout = f"notes pages ({options.paper})" if options.notes else "a slide per page"
    title = ""
    if options.title_page:
        title = ", title page" + (f" with {result.thumbnail.name}" if result.thumbnail is not None else " (no thumbnail: `vidgen thumbnail` adds it)")
    print(f"pictures: {result.width}x{result.height} {options.image_format}{quality}; {layout}{title}; {result.bookmarks} bookmarks")
    return 0


def cmd_slides(args: argparse.Namespace) -> CommandResult:
    """Write a slide deck (HTML, or PDF with ``--format pdf``) of the video's key frames with the
    narration as speaker notes."""
    from vidgen.slides import DEFAULT_IMAGE_FORMAT, DEFAULT_QUALITY, make_slides

    started = time.monotonic()
    _slides_options(args)
    project = Project.load(args.project, variant=args.variant, output_dir=args.output_dir)
    if args.format == "pdf":
        return cmd_slides_pdf(args, project, started)
    result = make_slides(
        project,
        preview=not args.final,
        mode=args.mode,
        per_beat=args.per_beat,
        overlays=args.overlays,
        dedupe=not args.no_dedupe,
        image_format=args.image_format or DEFAULT_IMAGE_FORMAT,
        quality=args.quality if args.quality is not None else DEFAULT_QUALITY,
        max_width=args.max_width,
        audio=args.audio,
        separate=args.separate,
        output=Path(args.output).resolve() if args.output else None,
        jobs=args.jobs,
        force=args.force,
    )
    if args.json:
        return jsonout.slides_document(project, result, time.monotonic() - started)
    deck = result.deck
    reused = f", {len(deck.reused)} reused" if deck.reused else ""
    print(f"rendered {len(deck.rendered)} scene(s){reused}")
    note = f", {deck.merged} alike merged" if deck.merged else ""
    print(f"slides: {result.path}  ({len(deck.slides)} slides from {deck.stills} stills{note}, {result.bytes / 1e6:.1f} MB)")
    quality = "" if result.image_format == "png" else f" q{result.quality}"
    sound = f", {result.audio} narration MP3s" if result.audio else ""
    print(f"pictures: {result.width}x{result.height} {result.image_format}{quality}{sound}")
    if result.files_dir is not None:
        print(f"files: {result.files_dir}")
    return 0


def cmd_article(args: argparse.Namespace) -> CommandResult:
    """Write the film as a page to read: a picture per scene, the narration as paragraphs, the references."""
    from vidgen.article import make_article

    started = time.monotonic()
    project = Project.load(args.project, variant=args.variant, output_dir=args.output_dir)
    _log_untranslated(project)
    result = make_article(
        project,
        page_format=args.format,
        video_url=args.video_url,
        preview=not args.final,
        output=Path(args.output).resolve() if args.output else None,
        jobs=args.jobs,
        force=args.force,
    )
    if result.no_time_links is not None:
        logging.getLogger("vidgen").warning(f"article: no links to times in the video: {result.no_time_links}")
    if args.json:
        return jsonout.article_document(project, result, time.monotonic() - started)
    deck = result.deck
    print(f"rendered {len(deck.rendered)} scene(s){f', {len(deck.reused)} reused' if deck.reused else ''}")
    print(f"article: {result.path}  ({result.pictures} picture{'' if result.pictures == 1 else 's'}, {result.article.words} words)")
    if result.files_dir is not None:
        print(f"pictures: {result.files_dir}")
    return 0


def cmd_export(args: argparse.Namespace) -> CommandResult:
    """Export a part of the rendered video (a scene, or ``--from`` / ``--to``) as a GIF or an MP4 clip."""
    from vidgen.export import export_clip, export_gif

    started = time.monotonic()
    project = Project.load(args.project, variant=args.variant, output_dir=args.output_dir)
    output = Path(args.output).resolve() if args.output else None
    common = {"preview": args.preview, "scene": args.scene, "start": args.from_, "end": args.to, "width": args.width, "fps": args.fps, "output": output}
    if args.kind == "gif":
        if args.with_audio:
            raise VidgenError("--with-audio is for clips: a GIF has no sound")
        result = export_gif(project, max_mb=args.max_mb, **common)
    else:
        if args.max_mb is not None:
            raise VidgenError("--max-mb is for GIFs (a clip's size follows its length and resolution)")
        result = export_clip(project, audio=args.with_audio, **common)
    if args.json:
        return jsonout.export_document(project, result, args.preview, time.monotonic() - started)
    part = f"scene {result.scene}, " if result.scene else ""
    print(f"{result.kind}: {result.path}")
    print(f"part:  {part}{result.start:.2f}-{result.end:.2f} s of {result.source.name} ({result.end - result.start:.2f} s)")
    sound = ", with audio" if result.audio else ""
    print(f"size:  {result.width}x{result.height}, {result.fps:g} fps, {result.bytes / 1e6:.2f} MB ({result.method}{sound})")
    if len(result.attempts) > 1:
        tries = ", ".join(f"{a['width']} px {a['fps']:g} fps {a['bytes'] / 1e6:.2f} MB" for a in result.attempts)
        print(f"budget {result.max_mb:g} MB: {tries}")
    return 0


def cmd_review(args: argparse.Namespace) -> CommandResult:
    """Write the page a person watches the video (``--animatic``: its animatic) in and pins notes to its
    beats, or with ``--notes`` print what the notes of such a page are about; ``--apply`` writes their new
    words into the project's files (exit code 1 when a beat was not written)."""
    from vidgen.narration_apply import applied_lines, apply_notes
    from vidgen.review import check_notes, make_review_page, notes_report, read_notes

    if args.jobs is not None and not args.animatic:
        raise VidgenError("--jobs: only with --animatic")
    if args.notes is None:
        if args.apply:
            raise VidgenError("--apply: only with --notes FILE")
        project = Project.load(args.project, variant=args.variant, output_dir=args.output_dir)
        page = make_review_page(
            project, args.preview, args.embed, Path(args.output).resolve() if args.output else None, animatic=args.animatic, jobs=args.jobs or 1,
        )
        if args.json:
            return jsonout.review_document(project, page, args.preview)
        print(f"review: {page.path}  ({page.beats} beats in {page.scenes} scenes, {page.bytes / 1e6:.1f} MB)")
        print(_page_video_line(page.video, page.embedded))
        apply_hint = ", and --apply writes the new words into the YAML" if page.animatic else ""
        print(f"next: open the page in a browser, add notes and download them; then `vidgen review PROJECT --notes FILE` says what each is about{apply_hint}")
        return 0
    wrong = [name for name, given in (("--animatic", args.animatic), ("--embed", args.embed), ("--output", args.output)) if given]
    if wrong:
        raise VidgenError(f"{', '.join(wrong)}: only for writing the page, not with --notes")
    notes = read_notes(Path(args.notes))
    if notes.animatic and args.preview:
        raise VidgenError("--preview: these notes are about the animatic; leave it out")
    project = Project.load(args.project, variant=args.variant, output_dir=args.output_dir)
    preview = args.preview or notes.preview
    checked = check_notes(project, notes, preview)
    applied = apply_notes(project, checked) if args.apply else None
    if args.json:
        return jsonout.review_notes_document(project, Path(args.notes), notes, checked, preview, applied)
    lines = [notes_report(checked)]
    if applied is not None:
        lines += ["", *applied_lines(project, applied)]
    elif any(entry.note.new_text is not None and not entry.is_applied for entry in checked):
        lines += ["", "next: the same command with --apply writes the new words into the YAML"]
    _print_any_language("\n".join(lines) + "\n")
    return 1 if applied is not None and applied.not_written else 0


def cmd_player(args: argparse.Namespace) -> CommandResult:
    """Write the page viewers watch the rendered video in: chapters, a transcript to search, questions to answer."""
    from vidgen.player import make_player_page

    project = Project.load(args.project, variant=args.variant, output_dir=args.output_dir)
    page = make_player_page(project, args.preview, args.embed, Path(args.output).resolve() if args.output else None)
    if args.json:
        return jsonout.player_document(project, page, args.preview)
    print(f"player: {page.path}  (chapters: {page.chapters}, questions: {page.quizzes}, {page.bytes / 1e6:.1f} MB)")
    print(_page_video_line(page.video, page.embedded))
    return 0


def _page_video_line(video: Path, is_embedded: bool) -> str:
    return f"video:  {video} ({'inside the page' if is_embedded else 'linked: do not move the page without it, or use --embed'})"


def cmd_subtitles(args: argparse.Namespace) -> CommandResult:
    """Write a language variant's translated subtitles for the base video."""
    from vidgen.translated_subtitles import write_translated_subtitles

    base = Project.load(args.project, output_dir=args.output_dir)
    result = write_translated_subtitles(base, Project.load(args.project, variant=args.variant), args.preview)
    if args.json:
        return jsonout.subtitles_document(base, args.variant, result, args.preview)
    print(f"subtitles [{result.language}]: {result.cues} cues for {result.source.name}")
    print(f"srt: {result.srt}")
    print(f"vtt: {result.vtt}")
    return 0


def cmd_dub_track(args: argparse.Namespace) -> CommandResult:
    """Write a language variant's narration as an audio track for the base video."""
    from vidgen.dub_track import write_dub_track

    base = Project.load(args.project, output_dir=args.output_dir)
    result = write_dub_track(base, Project.load(args.project, variant=args.variant), args.preview, args.format, args.max_speed)
    if args.json:
        return jsonout.dub_track_document(base, args.variant, result, args.preview)
    print(f"dub track [{result.language}]: {result.seconds:.2f} s for {result.source.name}")
    if result.speeds:
        print(f"sped up: {', '.join(f'{beat_id} {speed:g}x' for beat_id, speed in result.speeds.items())}")
    if result.cut:
        print(f"cut by the next line: {', '.join(result.cut)}")
    print(f"file: {result.file}")
    return 0


def cmd_lint(args: argparse.Namespace) -> CommandResult:
    """Check the layout of every beat-end still (rendering what is needed) and report problems
    (in each variant asked for, :func:`each_variant`)."""
    variants = variants_to_run(args)
    if args.all_languages and (unchecked := [name for name in Project.load(args.project).config.variants if name not in variants]):
        logging.getLogger("vidgen").warning(f"not checked: {', '.join(unchecked)} (same language as the base); --all-variants checks them")
    return each_variant(args, "lint", variants, partial(_lint, args))


def _lint(args: argparse.Namespace, variant: str | None) -> CommandResult:
    from vidgen.lint import lint_project, report_lines

    started = time.monotonic()
    project = Project.load(args.project, variant=variant)
    if (not args.rule or "contrast" in args.rule) and project.config.lint.rules.contrast.severity != "off":
        for message in theme_warnings(project):  # the theme itself, as `vidgen validate` does
            logging.getLogger("vidgen").warning(message)
    if not args.final:
        for message in preview_warnings(project.config):
            logging.getLogger("vidgen").warning(message)
    result = lint_project(
        project,
        preview=not args.final,
        scenes=args.scene or None,
        rules=args.rule or None,
        fail_on=args.fail_on,
        jobs=args.jobs,
        force=args.force,
        readback=args.readback,
        log=lambda line: print(line, file=sys.stderr),
    )
    if args.json:
        return jsonout.lint_document(project, result, time.monotonic() - started)
    for line in report_lines(result, Path.cwd()):
        print(line)
    return 1 if result.failed else 0


def _print_scene_entries(entries: Sequence[SceneType]) -> None:
    """Print each scene type with its origin, beats, params and targets."""
    width = max((len(e.name) for e in entries), default=0)
    for entry in entries:
        marker = "  (overrides builtin)" if entry.overrides is not None else ""
        print(f"{entry.name:<{width}}  {entry.origin}{marker}")
        beats = entry.cls.beat_count_text()
        if beats is not None:
            print(f"    beats: {beats}")
        if entry.params_model is None:
            print("    params: free-form (no Params model)")
        for line in describe_params(entry.params_model):
            print(f"    {line}")
        if entry.cls.target_patterns:
            print(f"    targets: {', '.join(entry.cls.target_patterns)}")


def _print_scene_type(name: str, project: Project | None) -> None:
    """Print one scene type in full with its YAML example."""
    from vidgen import registry
    from vidgen.gallery import scene_type_example

    _print_scene_entries([registry.get(name)])
    example = scene_type_example(name, project)
    print()
    print("example: none (no scene of this type in video.yaml)" if example is None else f"example:\n{example.rstrip()}")


def _print_brief_scene_types(search: str | None) -> None:
    """Print one line per scene type: its name and what it is for."""
    from vidgen.describe import brief_scene_types

    found = brief_scene_types(search)
    width = max((len(t["name"]) for t in found), default=0)
    for t in found:
        print(f"{t['name']:<{width}}  {t['purpose']}".rstrip())
    if not found:
        print(jsonout.NO_SCENE_TYPE_HINT)


def _print_scene_types() -> None:
    """Print every scene type, beat action and overlay type with its params."""
    from vidgen import registry

    _print_scene_entries(registry.all())
    actions = registry.all_actions()
    if actions:
        print()
        print("actions (beat `actions:`, docs/CONFIG.md \"Beat actions\"):")
        width = max(len(a.name) for a in actions)
    for act in actions:
        marker = "  (overrides builtin)" if act.overrides is not None else ""
        undo = ", until" if act.cls.reversible else ""
        undo += ", undone by the beat's end" if act.cls.temporary else ""
        undo += ", undone when the next beat starts" if act.cls.until_next_beat else ""
        timing = f"run_time {act.cls.run_time:g} s{undo}" if act.cls.animates else "at its time, does not animate"
        print(f"{act.name:<{width}}  {act.origin}{marker}  ({timing})")
        for line in describe_params(act.cls.Options):
            print(f"    {line}")
    overlays = registry.all_overlays()
    if overlays:
        print()
        print("overlays (video `overlays:`, docs/CONFIG.md \"Overlays\"):")
        width = max(len(o.name) for o in overlays)
    for entry in overlays:
        marker = "  (overrides builtin)" if entry.overrides is not None else ""
        skip = f"  (lint skips: {', '.join(entry.cls.lint_skip)})" if entry.cls.lint_skip else ""
        print(f"{entry.name:<{width}}  {entry.origin}{marker}{skip}")
        for line in describe_params(entry.cls.Options):
            print(f"    {line}")


@contextmanager
def scene_types_session(path: str, lenient: bool = False) -> Iterator[tuple[Project | None, Theme]]:
    """Activate the scene types of the project at ``path`` (built-ins + its extensions) and yield
    ``(project, theme)``; with the default path and no config file in the current directory,
    only the built-ins (``project`` is ``None``, default theme). ``lenient`` loads a project
    whose config is invalid (see :func:`vidgen.schema.lenient_project`)."""
    from vidgen import extensions, registry
    from vidgen.schema import lenient_project

    if path == "." and not any((Path.cwd() / name).is_file() for name in CONFIG_NAMES):
        with registry.isolated():
            extensions.load_builtins()
            yield None, Theme()
        return
    project = lenient_project(path) if lenient else Project.load(path)
    with extensions.project_session(project) as theme:
        yield project, theme


def cmd_list_scenes(args: argparse.Namespace) -> CommandResult:
    """Print the scene types (built-ins and the project's extensions): every one with its params,
    a short list (``--brief``, ``--search``) or one in full with an example (``--type``)."""
    brief = args.brief or args.search is not None
    if args.type is not None and brief:
        raise VidgenError("--type shows one scene type in full; use it without --brief and --search")
    with scene_types_session(args.project, lenient=True) as (project, _):
        if args.type is not None:
            if args.json:
                return jsonout.scene_type_document(project, args.type)
            _print_scene_type(args.type, project)
            return 0
        if brief:
            if args.json:
                return jsonout.brief_scenes_document(project, args.search)
            _print_brief_scene_types(args.search)
            return 0
        if args.json:
            return jsonout.list_scenes_document(project)
        _print_scene_types()
    return 0


def cmd_list_themes(args: argparse.Namespace) -> CommandResult:
    """Print every theme preset (built-in and the project's) with its values and checks."""
    from vidgen import themelist

    with redirect_stdout(sys.stderr), scene_types_session(args.project) as (project, theme):
        entries = themelist.list_presets(theme)
        orientation = theme.orientation
        current = {"preset": theme.preset, "scale": theme.scale_setting, "scale_resolved": theme.scale}
    swatches = themelist.render_swatches(entries, Path(args.swatches)) if args.swatches else None
    if args.json:
        return jsonout.list_themes_document(project, orientation, current, entries, themelist.scales_json(), swatches)
    for line in themelist.summary_lines(entries, orientation):
        print(line)
    if swatches is not None:
        print(f"swatches: {swatches}")
    return 0


def sheet_theme(path: str, preset: str) -> Theme:
    """The theme an icon sheet is drawn in: the project's (``preset`` is ``project``; the
    default theme without a project) or the named preset (built-in or the project's)."""
    from vidgen.config import ThemeConfig

    with redirect_stdout(sys.stderr), scene_types_session(path) as (_, theme):
        if preset == "project":
            return theme
        if preset not in theme.presets:
            raise VidgenError(f"unknown theme preset '{preset}'; presets: {', '.join(theme.presets)} (or project)")
        return theme.derive(ThemeConfig(preset=preset))


def cmd_list_icons(args: argparse.Namespace) -> CommandResult:
    """Print the available icons (built-in and the project's), optionally filtered, and write a
    contact sheet of them."""
    from vidgen import iconlist
    from vidgen.icons import available_icons, search_icons

    root = None
    if args.project != "." or any((Path.cwd() / name).is_file() for name in CONFIG_NAMES):
        root = find_config_file(args.project).resolve().parent
    icons = available_icons(root)
    iconlist.check_category(args.category, list(icons.values()))
    found = search_icons(icons, args.search, args.category)
    sheets: list[Path] = []
    if args.theme is not None and not args.sheet:
        raise VidgenError("--theme draws the --sheet in a theme's colours; add --sheet PNG")
    if args.sheet:
        filters = [f"search '{args.search}'" if args.search else "", f"category {args.category}" if args.category else ""]
        title = f"schu-video-generator icons: {len(found)}" + "".join(f", {f}" for f in filters if f)
        theme = sheet_theme(args.project, args.theme) if args.theme is not None else None
        if theme is not None:
            title += f", theme {theme.preset or 'project'}"
        sheets = iconlist.render_sheets(found, Path(args.sheet), title, theme)
    if args.json:
        return jsonout.list_icons_document(
            root, args.search, args.category, found, iconlist.categories_json(list(icons.values())), sheets
        )
    for line in iconlist.summary_lines(found, len(icons)):
        print(line)
    for sheet in sheets:
        print(f"sheet: {sheet}")
    return 0


def cmd_list_sfx(args: argparse.Namespace) -> CommandResult:
    """Print the sound effects (built-in and the project's ``assets/sfx``) with what they sound
    like, and write previews."""
    from vidgen import sfx

    root = None
    if args.project != "." or any((Path.cwd() / name).is_file() for name in CONFIG_NAMES):
        root = find_config_file(args.project).resolve().parent
    preview_dir = Path(args.render_dir).resolve() if args.render_dir else None
    entries = sfx.sound_entries(sfx.SoundLibrary(root), preview_dir)
    if args.json:
        return jsonout.list_sfx_document(root, entries, preview_dir)
    width = max(len(e["name"]) for e in entries)
    for e in entries:
        span = f" ({e['duration_range'][0]:g}-{e['duration_range'][1]:g} s)" if e["duration_range"] else ""
        level = f"{e['loudness']} LUFS, peak {e['peak_db']} dBFS" if e["loudness"] is not None else "silent"
        marker = "  (overrides builtin)" if e["overrides_builtin"] else ""
        print(f"{e['name']:<{width}}  {e['origin']}{marker}  {e['duration']:.2f} s{span}  {level}")
        for key in ("description", "use"):
            if e[key]:
                print(f"    {key}: {e[key]}")
    print(
        f"params (built-in sounds): duration (s, in the sound's range), pitch (semitones {sfx.PITCH_RANGE[0]:g} to "
        f"{sfx.PITCH_RANGE[1]:g}, default 0), intensity (0-1, default 0.5)"
    )
    print(f"level at gain 0: {sfx.LOUDNESS_TARGET:g} LUFS (about 7 dB under narration), peaks at most {sfx.PEAK_CEILING:g} dBFS")
    if preview_dir is not None:
        print(f"previews: {preview_dir} ({len(entries)} WAV files)")
    return 0


def cmd_list_pronunciation(args: argparse.Namespace) -> CommandResult:
    """Print schu-video-generator's built-in pronunciation lists: every list, or in a project
    the lists its beats' voices use, with what the project replaces or removes and the beats
    each entry changes."""
    from vidgen.pronunciation import builtin_list_names, builtin_listing

    project = None
    if args.project != "." or any((Path.cwd() / name).is_file() for name in CONFIG_NAMES):
        project = Project.load(args.project)
    if project is None:
        lists = [builtin_listing(name) for name in builtin_list_names()]
        users: dict[str, int] = {}
    else:
        names = {beat.id: project.beat_pronunciation(beat.id).builtin_list for _, beat in project.beats()}
        users = dict(Counter(name for name in names.values() if name is not None))
        changes = project.builtin_changes()
        lists = [builtin_listing(name, project.pronunciation_entries, changes) for name in users]
    if args.json:
        return jsonout.list_pronunciation_document(project, lists, users)
    if project is not None and not project.config.pronunciation_defaults:
        print("pronunciation_defaults: false: no built-in entries are used")
    elif project is not None and not lists:
        print("no built-in list for this project's voices (only the project's own entries are used)")
    for listing in lists:
        entries = listing["entries"]
        used = f"; {users[listing['name']]} beat(s) use it" if listing["name"] in users else ""
        print(f"{listing['name']}: {len(entries)} entries ({', '.join(listing['files'])}){used}")
        width = max((len(e["term"]) for e in entries), default=0)
        for e in entries:
            line = f"  {e['term']:<{width}}  -> {e['say']}"
            if not e["case_sensitive"]:
                line += "  (any case)"
            if e["state"] == "replaced":
                line += f'  replaced by the project: "{e["own"]}"'
            elif e["state"] == "removed":
                line += "  removed by the project (null)"
            elif e["beats"]:
                line += f"  changes {', '.join(e['beats'])}"
            print(line)
    if lists:
        print("a project entry with the same term replaces a built-in one, `term: null` removes it; `pronunciation_defaults: false` turns them off")
    return 0


def cmd_list_music(args: argparse.Namespace) -> CommandResult:
    """Print the built-in music beds (what they sound like) and the project's ``assets/music``
    files, and write previews."""
    from vidgen import music

    root = None
    if args.project != "." or any((Path.cwd() / name).is_file() for name in CONFIG_NAMES):
        root = find_config_file(args.project).resolve().parent
    from vidgen import composer, synth

    preview_dir = Path(args.render_dir).resolve() if args.render_dir else None
    entries = music.music_entries(root, preview_dir, analyse=args.json)   # the text list needs no synthesis
    if args.json:
        return jsonout.list_music_document(root, entries, preview_dir, composer.mood_entries(), composer.instrument_entries())
    for e in entries:
        if e["origin"] == "builtin":
            tempo = f"{e['tempo']} BPM" if e["tempo"] else "no beat"
            print(f"{e['name']}  builtin  {e['key']}, {tempo}, {e['loop_seconds']:g} s loop")
            print(f"    description: {e['description']}")
            print(f"    chords: {' - '.join(e['chords'])}")
            print(f"    use: {e['use']}")
        elif e["origin"] == "score":
            if e["problems"]:
                print(f"{e['name']}  project piece  {e['path']}: {len(e['problems'])} problem(s), e.g. {e['problems'][0]}")
                continue
            length = f"{e['loop_seconds']:g} s loop" if e["loop"] else f"{e['duration']:g} s, one pass with an ending"
            print(f"{e['name']}  project piece  {e['key']}, {e['tempo']:g} BPM, {e['time']}, {e['bars']} bars, {length}  ({e['path']})")
            if e["title"] or e["description"]:
                print(f"    description: {' - '.join(x for x in (e['title'], e['description']) if x)}")
            print(f"    chords: {' - '.join(e['chords'])}")
            print(f"    sections: {', '.join(e['sections'])}")
        else:
            level = f"{e['loudness']} LUFS" if e["loudness"] is not None else "silent"
            print(f"{e['name']}  project file  {e['duration']:.1f} s, {level} (played at {music.MUSIC_LEVEL:g} LUFS; at its own with level: file)")
    print(
        f"level at volume 0: {music.MUSIC_LEVEL:g} LUFS integrated (about 6.5 dB under narration), ducked "
        "12 dB under speech by default; a file anywhere under the project works as a source too; "
        "a project piece (assets/music/NAME.yaml, a score file) plays with music: NAME"
    )
    if preview_dir is not None:
        print(f"previews: {preview_dir} (one loop of each bed as WAV)")
    print()
    print(f"composed music (music: {{compose: {{mood: NAME, key, tempo, instruments, seed, bars}}}}; symusic: {synth.symusic_status()};")
    print("without symusic the bed named below plays; `vidgen music preview --mood NAME` writes a WAV and a .mid):")
    for m in composer.mood_entries():
        print(f"{m['name']}  {m['family']}  {m['key']}, {m['tempo']:g} BPM, {m['meter']}, {m['bars']} bars ({m['loop_seconds']:.0f} s loop)  [bed: {m['fallback_bed']}]")
        print(f"    description: {m['description']}")
        print(f"    use: {m['use']}")
    print("instruments (instruments: {melody|chords|pad|bass|drums: NAME | none | {instrument, volume, pan, reverb}}):")
    for i in composer.instrument_entries():
        where = "drum kit" if i["drums"] else f"{i['low']}-{i['high']}"
        print(f"    {i['name']} (GM {i['program']}, {where}): {i['description']}")
    return 0


def cmd_music(args: argparse.Namespace) -> CommandResult:
    """``preview``: compose a piece (the project's first ``compose:`` cue, changed by the options)
    and write it as ``<mood>-seed<N>.wav`` (one pass and the reverb's tail) and ``.mid``;
    ``page``: write the Listen page."""
    import math

    from vidgen import composer, loudness, soundfont, synth
    from vidgen.score import write_midi
    from vidgen.sfx import RATE, write_wav

    if args.action == "page":
        return _music_page(args)
    if args.action == "render":
        return _music_render(args)
    if args.action == "patches":
        return _music_patches(args)
    if args.action == "template":
        return _music_template(args)
    if args.action == "check":
        return _music_check(args)
    if args.action == "plan":
        return _music_plan(args)
    settings: dict[str, Any] = {}
    setting, root = None, Path.cwd()
    if args.project != "." or any((Path.cwd() / name).is_file() for name in CONFIG_NAMES):
        project = Project.load(args.project)
        setting, root = project.config.soundfont, project.root
        found = next((c.compose for c in project.config.music_cues if c.compose is not None), None)
        if found is not None and args.mood in (None, found.mood):
            settings = {"mood": found.mood, "key": found.key, "tempo": found.tempo, "instruments": found.instrument_settings(), "seed": found.seed, "bars": found.bars}
    for name in ("mood", "key", "tempo", "seed", "bars"):
        if getattr(args, name) is not None:
            settings[name] = getattr(args, name)
    if "mood" not in settings:
        raise VidgenError(f"music preview: give --mood NAME (moods: {', '.join(composer.MOODS)}) or a project with music: {{compose: ...}}")
    piece = composer.compose_piece(**settings)
    synth.require_symusic()
    audio = synth.render_score(piece.score, soundfont.resolve(setting, root))
    out = Path(args.out or ".").resolve()
    stem = f"{piece.mood.name}-seed{piece.seed}"
    wav, mid = out / f"{stem}.wav", out / f"{stem}.mid"
    write_wav(wav, audio)
    write_midi(piece.score, mid)
    peak = float(loudness.peak_envelope(audio.astype("float64")).max())
    if args.json:
        lufs = loudness.integrated_loudness(audio)
        return jsonout.music_preview_document(piece, wav, mid, len(audio) / RATE, lufs, 20 * math.log10(max(peak, 1e-9)))
    print(f"mood: {piece.mood.name} ({piece.mood.family}), seed {piece.seed}: {piece.key.name}, {piece.tempo:g} BPM, {piece.mood.meter}/4, "
          f"{piece.bars} bars = {piece.seconds:.1f} s (loops; the WAV adds {synth.TAIL_SECONDS:g} s of tail)")
    print("parts: " + ", ".join(f"{v.role} {v.instrument.name} ({v.volume:+g} dB)" for v in piece.voices))
    for k, phrase in enumerate(piece.phrases):
        print(f"    bars {4 * k + 1:>3}-{4 * k + 4:<3} {phrase:<11} " + " | ".join(" ".join(c) for c in piece.chords[4 * k : 4 * k + 4]))
    print(f"loudness: {loudness.integrated_loudness(audio):.1f} LUFS integrated, true peak {20 * math.log10(max(peak, 1e-9)):.1f} dBTP, {len(audio) / RATE:.1f} s")
    print(f"wrote: {wav}")
    print(f"wrote: {mid}")
    return 0


def _section_instruments(track: dict[str, Any]) -> str:
    """``; horn in lift`` for a track of a score outline whose sections change instrument."""
    return "".join(f"; {name} in {section}" for section, name in track.get("instruments", {}).items())


def _music_render(args: argparse.Namespace) -> CommandResult:
    """``vidgen music render SCORE.yaml [--out FILE.wav|FILE.mp3] [--force]``: play a score file."""
    from vidgen import loudness
    from vidgen.sfx import RATE, is_own_render, write_wav
    from vidgen.studio import load_music_score, render_music_score, score_outline

    from vidgen.music import BUILTIN_BEDS, bed_loop
    from vidgen.music_pieces import music_source

    if args.project == ".":
        raise VidgenError("music render: give the score file, e.g. vidgen music render my_theme.yaml --out my_theme.wav (or a project piece's or a bed's name)")
    kind, found = music_source(args.project, Path.cwd())
    stem = Path(args.project).stem if kind == "file" else Path(args.project).name
    out = Path(args.out) if args.out else Path(stem + ".wav")
    if out.suffix.lower() not in (".wav", ".mp3"):
        raise VidgenError(f"music render: --out must be a .wav or .mp3 file, got {out}")
    if found is not None and found.suffix.lower() not in (".yaml", ".yml"):
        raise VidgenError(f"music render: {found} is not a score file (.yaml); vidgen music check {found} measures an audio file")
    score = None if found is None else load_music_score(found)
    if out.is_dir():
        raise VidgenError(f"music render: {out} is a folder; give another file name with --out")
    if not args.force and out.exists() and not is_own_render(out):
        why = ("exists, and an MP3 has no mark that tells vidgen's renders from other files" if out.suffix.lower() == ".mp3"
               else "exists and is not an unchanged render of vidgen's (a render from an older vidgen has no mark to tell)")
        raise VidgenError(f"music render: {out} {why}; give another name with --out, or --force to replace it")
    if found is None or score is None:  # a bed made by its own code: its loop as it plays
        bed = BUILTIN_BEDS[args.project]
        return _write_bed(bed, bed_loop(bed.name), out, args.json)
    notes: list[str] = []
    audio = render_music_score(score, notes)
    if out.suffix.lower() == ".mp3":
        from vidgen.listen import write_mp3

        write_mp3(audio, out)
    else:
        write_wav(out, audio, mark=True)
    meter = loudness.measure(len(audio), lambda a, b: audio[a:b])
    outline = score_outline(score)
    if args.json:
        warnings = [{"scene": None, "message": n} for n in notes]
        return jsonout.music_render_document(outline, out, len(audio) / RATE, meter.integrated, meter.true_peak, warnings)
    for note in notes:
        print(f"warning: {note}", file=sys.stderr)
    print(f"{outline['title'] or found.stem}: {score.key.name}, {score.tempo:g} BPM, {outline['time']}, {score.bars} bars = {score.seconds:.2f} s "
          f"({'a seamless loop' if score.loop else f'one pass, {len(audio) / RATE:.2f} s with its ending'})")
    for s in outline["sections"]:
        print(f"    {s['start']:7.2f} s  {s['name']:<10} {s['bars']:>3} bars  {s['key']:<10} {' '.join(s['chords'])}")
    print("tracks: " + ", ".join(f"{t['name']} ({t['instrument']}{_section_instruments(t)}{': ' + ', '.join(t['effects']) if t['effects'] else ''})"
                                 for t in outline["tracks"]))
    print(f"loudness: {meter.integrated:.1f} LUFS integrated, true peak {meter.true_peak:.1f} dBTP")
    print(f"wrote: {out}")
    return 0


def _write_bed(bed: Any, audio: Any, out: Path, as_json: bool) -> CommandResult:
    """``vidgen music render <bed>`` for a bed made by its own code (not a score file): its loop
    written as it plays (-28 LUFS), with the bed's facts."""
    from vidgen import loudness
    from vidgen.sfx import RATE, write_wav

    if out.suffix.lower() == ".mp3":
        from vidgen.listen import write_mp3

        write_mp3(audio, out)
    else:
        write_wav(out, audio, mark=True)
    meter = loudness.measure(len(audio), lambda a, b: audio[a:b])
    if as_json:
        outline = {"title": bed.name, "bed": bed.name, "key": bed.key, "tempo": bed.tempo, "time": "4/4", "bars": None, "loop": True, "seed": None,
                   "seconds": round(bed.seconds, 3), "sections": [], "tracks": []}
        return jsonout.music_render_document(outline, out, len(audio) / RATE, meter.integrated, meter.true_peak)
    tempo = f"{bed.tempo} BPM" if bed.tempo else "no steady beat"
    print(f"{bed.name}: a built-in bed (its own code, not a score file): {bed.key}, {tempo}, a seamless loop of {bed.seconds:.2f} s")
    print(f"its editable score-file template (close to it, not the same): vidgen music template {bed.name}")
    print(f"loudness: {meter.integrated:.1f} LUFS integrated, true peak {meter.true_peak:.1f} dBTP")
    print(f"wrote: {out}")
    return 0


def _music_patches(args: argparse.Namespace) -> CommandResult:
    """``vidgen music patches [NAME]``: every score-file instrument and effect in a line each, or one with its settings."""
    from vidgen.studio import patch_catalog, patch_named, patch_text

    name = None if args.project == "." else args.project
    if args.json:
        return jsonout.music_patches_document(patch_named(name) if name else patch_catalog())
    print(patch_text(name))
    return 0


def _music_template(args: argparse.Namespace) -> CommandResult:
    """``vidgen music template [BED] [--out FILE.yaml]``: list the built-in beds' templates, or
    write one out as an editable score file."""
    from vidgen.studio import music_template_catalog, music_template_text, template_path

    catalog = music_template_catalog()
    if args.project == ".":
        if args.json:
            return jsonout.music_template_document(catalog)
        print("score-file templates of the built-in beds (vidgen music template <bed> --out my_theme.yaml):")
        for t in catalog:
            print(f"  {t['name']:<13} {t['key']:<10} {t['tempo']:>4g} BPM  {t['time']}  {t['bars']:>3} bars = {t['seconds']:5.1f} s  "
                  f"sections: {', '.join(t['sections'])}")
        return 0
    bed = args.project
    template_path(bed)  # an unknown bed: the error with did-you-mean
    out = Path(args.out) if args.out else Path(f"{bed}.yaml")
    if out.suffix.lower() not in (".yaml", ".yml"):
        raise VidgenError(f"music template: --out must be a .yaml file, got {out}")
    if out.exists() and not args.force:
        raise VidgenError(f"music template: {out} exists; give another --out or --force to overwrite it")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(music_template_text(bed), encoding="utf-8")
    facts = next(t for t in catalog if t["name"] == bed)
    if args.json:
        return jsonout.music_template_document(catalog, facts, out)
    print(f"{facts['title']}: {facts['key']}, {facts['tempo']:g} BPM, {facts['time']}, {facts['bars']} bars = {facts['seconds']:.2f} s")
    print(f"tracks: {', '.join(facts['tracks'])}")
    print(f"wrote: {out}")
    copy = out.with_name(f"{out.stem}_v1{out.suffix}")
    print(f"next: give it a title, keep a copy ({copy.name}), change one thing at a time and check it: "
          f"vidgen music check {out} --compare {copy}")
    print(f"to listen: vidgen music render {out} --out {out.with_suffix('.wav')}")
    return 0


def _music_check(args: argparse.Namespace) -> CommandResult:
    """``vidgen music check SCORE.yaml|AUDIO [--narration FILE] [--compare OTHER] [--out DIR]``:
    how a piece will sit under narration, in words and numbers, a spectrogram and a demo under a
    voice."""
    import time

    from vidgen.listen import write_mp3
    from vidgen.sfx import RATE, decode_audio
    from vidgen.studio import MusicScore, check, load_music_score

    from vidgen.music import bed_loop
    from vidgen.music_pieces import music_source

    if args.project == ".":
        raise VidgenError("music check: give a score file or an audio file, e.g. vidgen music check my_theme.yaml (or a project piece's or a bed's name)")
    began = time.perf_counter()

    def load(name: str) -> tuple[Path, Any, float]:
        """The piece ``name`` gives (a path, a project piece, a bed): its path (for the files'
        names) and its score or audio."""
        kind, path = music_source(name, Path.cwd())
        if kind == "bed":  # a bed made by its own code: checked as audio, as it plays
            audio = bed_loop(name)
            return Path(name), audio, len(audio) / RATE
        assert path is not None
        if path.suffix.lower() in (".yaml", ".yml"):
            score = load_music_score(path)
            return (path if kind == "file" else Path(name)), score, score.seconds
        audio = decode_audio(path)
        return path, audio, len(audio) / RATE

    def run(path: Path, piece: Any, hop: int) -> check.MusicCheck:
        if isinstance(piece, MusicScore):
            return check.check_music_score(piece, hop=hop)
        return check.check_music_audio(piece, path.stem, hop=hop)

    path, main, seconds = load(args.project)
    other_path, other, other_seconds = load(args.compare) if args.compare else (None, None, 0.0)
    hop = check.frame_hop(max(seconds, other_seconds))
    voice, narration = check.load_narration(Path(args.narration) if args.narration else None)
    tail = 3.0 if args.narration else 0.0
    out = Path(args.out or ".")
    reports = [run(path, main, hop)]
    if other_path is not None:
        reports.append(run(other_path, other, hop))
    demos = []
    for report, source in zip(reports, [path, other_path]):
        assert source is not None
        demo = out / f"{source.stem}-demo.mp3"
        write_mp3(check.add_demo(report, voice, narration, tail), demo)
        demos.append(demo)
    png = out / (f"{path.stem}-check.png" if other_path is None else f"{path.stem}-vs-{other_path.stem}.png")
    png.parent.mkdir(parents=True, exist_ok=True)
    check.spectrogram_image(reports).save(png, optimize=True)
    seconds_taken = time.perf_counter() - began
    if args.json:
        doc_files = {"spectrogram": png, "demo": demos[0]}
        compare = None
        if other_path is not None:
            compare = {"report": check.check_dict(reports[1]), "demo": str(demos[1]), "table": check.compare_rows(reports[0], reports[1])}
        return jsonout.music_check_document(check.check_dict(reports[0]), doc_files, compare, round(seconds_taken, 2))
    print(check.music_check_text(reports[0]))
    if other_path is not None:
        print()
        print(f"compared with {other_path}:")
        print(check.compare_text(reports[0], reports[1]))
    print()
    print(f"spectrogram: {png}")
    print(f"demo under narration: {', '.join(str(d) for d in demos)} ({narration}; listen to choose)")
    print(f"checked in {seconds_taken:.1f} s")
    return 0


def _music_plan(args: argparse.Namespace) -> CommandResult:
    """``vidgen music plan SCORE [--out DIR] [--force]``: a music video's scenes proposed from a
    score file (cuts on bar lines, a colour per section, the tracks each scene follows); with
    ``--out`` a draft project of ``web`` scenes with a starter page each."""
    from vidgen.music_pieces import music_source
    from vidgen.music_video_plan import plan_dict, plan_music_video, plan_text, write_music_video

    if args.project == ".":
        raise VidgenError("music plan: give the score file, e.g. vidgen music plan assets/music/my_theme.yaml (or a project piece's or a score bed's name)")
    kind, found = music_source(args.project, Path.cwd())
    if kind == "bed":
        raise VidgenError(f"music plan: the bed {args.project} is not a score file; write its score-file template and plan that: "
                          f"vidgen music template {args.project} --out {args.project}.yaml")
    if found is None or found.suffix.lower() not in (".yaml", ".yml"):
        raise VidgenError(f"music plan: {args.project} is not a score file (.yaml): the plan reads a score's sections, tracks and notes")
    plan = plan_music_video(found, max_seconds=args.max_scene, min_seconds=args.min_scene)
    space = args.style in ("space", "space-air")
    seed = args.seed if args.seed is not None else 1
    if space:
        from vidgen.music_space_plan import space_plan_text, write_space_video

        draft = write_space_video(plan, Path(args.out), force=args.force, seed=seed, style=args.style) if args.out else None
    else:
        draft = write_music_video(plan, Path(args.out), force=args.force) if args.out else None
    problems: list[str] = []
    if draft is not None:
        project = Project.load(draft.config)
        problems, _ = validate_all(project, keep_going=True)
    if args.json:
        return jsonout.music_plan_document(plan_dict(plan), draft, [str(p) for p in problems])
    print(plan_text(plan))
    if space:
        print(space_plan_text(plan, seed, args.style))
    if draft is None:
        if space:
            print(f"draft it: vidgen music plan {args.project} --style {args.style} --out my_film   (video.yaml with a space scene per cut, the score)")
        else:
            print(f"draft it: vidgen music plan {args.project} --out my_video   (video.yaml, the score, a starter page per scene)")
        return 0
    print(f"{'created' if draft.created else 'wrote'} {draft.config} ({len(plan.scenes)} {'space' if space else 'web'} scenes)")
    for rel in draft.files:
        print(f"  {rel}")
    for problem in problems:
        print(f"problem: {problem}", file=sys.stderr)
    print(f"next: vidgen still {draft.root} --scene {plan.scenes[0].id} --at 2 --size 640x360, edit the {'scenes' if space else 'pages'}, then vidgen render {draft.root} --draft")
    return 1 if problems else 0


def _music_page(args: argparse.Namespace) -> CommandResult:
    """``vidgen music page``: write the Listen page."""
    from vidgen.listen import make_listen_page

    result = make_listen_page(Path(args.out or Path("docs") / "music"), composed=args.composed)
    if args.json:
        return jsonout.listen_page_document(result)
    print(f"listen page: {result.page} ({len(result.clips)} clips, {result.bytes / 1e6:.2f} MB in {result.output})")
    if not result.composed:
        print(f"no composed clips: {result.composed_note}")
    return 0


def cmd_studio(args: argparse.Namespace) -> int:
    """``vidgen studio [PROJECT] [--port N] [--no-browser] [--clean]``: serve the music studio
    on 127.0.0.1 until Ctrl+C; ``--clean`` removes old renders and exits."""
    from vidgen.studio_app import run_studio
    from vidgen.studio_app.session import find_project_root

    if args.clean:
        from vidgen.studio_app import clean_studio_folder

        clean_studio_folder(find_project_root(args.project, Path.cwd()))
        return 0
    if not 0 <= args.port <= 65535:
        raise VidgenError(f"studio: --port must be 0 (a free port) to 65535, got {args.port}")
    run_studio(find_project_root(args.project, Path.cwd()), port=args.port, open_browser=args.browser)
    return 0


def cmd_soundfont(args: argparse.Namespace) -> int:
    """``fetch``: download the default SoundFont into vidgen's cache (checked) unless it is there;
    ``info``: show the SoundFont a project (or any project) uses."""
    from vidgen import soundfont, synth

    setting, root = None, None
    if args.project != "." or any((Path.cwd() / name).is_file() for name in CONFIG_NAMES):
        project = Project.load(args.project)
        setting, root = project.config.soundfont, project.root
    if args.action == "fetch":
        if setting:
            print(f"note: this project plays composed music with soundfont: {setting}; fetching the default one anyway")
        present = soundfont.default_path().is_file() and not args.force
        if not present:
            print(f"downloading {soundfont.NAME} ({soundfont.SIZE_BYTES / 1e6:.1f} MB) from {soundfont.URL}", flush=True)
        path = soundfont.fetch(force=args.force)
        print(f"{'already there' if present else 'saved'}: {path} (sha256 checked)")
        return 0
    found = soundfont.info(setting, root)
    print(f"soundfont: {found.path} ({'soundfont: in video.yaml' if found.origin == 'project' else soundfont.NAME + ', the default'})")
    if not found.exists:
        what = "file not found" if found.origin == "project" else "not downloaded yet: `vidgen soundfont fetch` (or the first composed render) downloads it"
        print(f"    {what}")
    else:
        assert found.size_bytes is not None
        print(f"    size: {found.size_bytes:,} bytes ({found.size_bytes / 1e6:.1f} MB)")
        print(f"    sha256: {found.sha256}")
        if found.matches is not None:
            print(f"    check: {'ok, the expected file' if found.matches else 'MISMATCH, not used: `vidgen soundfont fetch --force`'}")
    print(f"    licence: {found.licence}")
    if found.origin == "default":
        print(f"    suggested credit: {soundfont.CREDIT}")
    print(f"symusic: {synth.symusic_status()}")
    return 0


def cmd_font(args: argparse.Namespace) -> CommandResult:
    """``fetch``: download a font of Google Fonts and its licence into the project's ``fonts/`` folder."""
    from vidgen.font_fetch import fetch_font

    root = find_config_file(args.project).parent
    fetched = fetch_font(args.family, root, args.weight, args.italic, args.force)
    if args.json:
        return jsonout.font_document(root, fetched)
    print(f"font: {fetched.family} ({fetched.licence.name}), from {fetched.source}")
    for file in fetched.files:
        print(f"    {file.state.replace('_', ' ')}: {file.path}")
    print(f'use it: `theme: {{font: "{fetched.family}"}}` in {find_config_file(args.project).name} for the whole video, or in a page '
          f'`font-family: "{fetched.family}"`' + (f' (with a weight: `font: {args.weight[0]} 80px "{fetched.family}"`)' if args.weight else ""))
    if fetched.is_changed:
        print(f"note: a new file in {fetched.files[0].path.parent.name}/ renders every scene again")
    return 0


def cmd_cache(args: argparse.Namespace) -> int:
    """``info``: what vidgen's cache folder holds, the baked maps of web pages first; ``clear``: remove the baked maps (pages bake them again when they need them) and the
    ground heights flights read (fetched again from a page when needed)."""
    from vidgen.render.disk import size_text
    from vidgen.soundfont import cache_dir
    from vidgen.web.baked import FOLDER, LIMIT_ENV, BakedStore, baked_dir, limit_bytes

    limit = limit_bytes()
    store = BakedStore(baked_dir(), limit)
    if args.action == "clear":
        from vidgen.web.land import clear as clear_grounds

        was = store.clear()
        print(f"removed {was.entries} baked map{'s' if was.entries != 1 else ''} ({size_text(was.bytes)}) from {was.folder}")
        count, size = clear_grounds()
        if count:
            print(f"removed {count} ground height definition{'s' if count != 1 else ''} ({size_text(size)})")
        return 0
    used = store.usage()
    state = f"off ({LIMIT_ENV}=0)" if limit == 0 else f"limit {size_text(limit)} ({LIMIT_ENV}), least recently used removed first"
    print(f"vidgen's cache folder: {cache_dir()}")
    print(f"    baked maps: {used.entries} ({size_text(used.bytes)}), {state}; `vidgen cache clear` removes them")
    for folder in sorted(p for p in (cache_dir().iterdir() if cache_dir().is_dir() else []) if p.is_dir() and p.name != FOLDER):
        size = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
        print(f"    {folder.name}/: {size_text(size)} (kept by {CACHE_OWNERS.get(folder.name, 'another command')})")
    return 0


#: Who keeps the other folders of vidgen's cache folder (``vidgen cache info`` names them).
CACHE_OWNERS: dict[str, str] = {"soundfonts": "`vidgen soundfont`", "studio": "`vidgen studio`; `--clean` removes old renders",
                                "ground": "flights over vidgen/space-land's ground (`flight_data`); `vidgen cache clear` removes them",
                                "openrouter": "`vidgen generate models`: the list of video models"}


def cmd_generate(args: argparse.Namespace) -> CommandResult:
    """Generated video: ``models`` lists OpenRouter's video models (public list,
    cached; works offline from the cache); ``ledger`` shows a project's spending and budget."""
    from vidgen.videogen.ledger import BudgetState, Ledger, intent_text
    from vidgen.videogen.models import load_catalog, model_line, money
    from vidgen.videogen.run import ledger_path

    if args.action == "models":
        catalog = load_catalog(refresh=args.refresh)
        if catalog.note:
            logging.getLogger("vidgen.videogen").warning(catalog.note)
        stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(catalog.fetched_at))
        if args.json:
            return jsonout.envelope(
                "generate", True, action="models", source=catalog.source, fetched_at=stamp,
                models=[m.to_json() for m in catalog.with_workflows()],
            )
        print(f"{len(catalog.models)} video models on OpenRouter (list of {stamp}, {catalog.source}; --refresh fetches it again)")
        print("model | durations | resolutions | aspect ratios | frame images | estimated price without audio")
        for model in catalog.models:
            print(f"  {model_line(model)}")
        workflows = catalog.with_workflows()[len(catalog.models):]
        print(f"{len(workflows)} ComfyUI workflow(s) kept with vidgen (videogen.provider: comfyui):")
        for model in workflows:
            print(f"  {model_line(model)}")
        print("prices: vidgen's conservative estimates from the listed SKUs (~: per video token, estimated); the model's audio is never generated")
        print("references: pictures on every model; audio / video references only where the provider supports them (e.g. Seedance 2.x)")
        return 0
    if args.action == "host-test":
        return _generate_host_test(args)
    if args.action in ("plan", "sheets", "inputs", "frames", "subjects"):
        return _generate_shots(args)
    if args.action in ("run", "status", "takes", "pick", "move-takes"):
        return _generate_workflow(args)
    if args.action == "resolve":
        return _generate_resolve(args)
    project = Project.load(args.project)
    settings = project.config.videogen
    ledger = Ledger(ledger_path(project.root, settings.provider))
    jobs = ledger.jobs()
    budget = BudgetState(settings.budget_usd, ledger.spent())
    if args.json:
        return jsonout.envelope(
            "generate", True, action="ledger", ledger=str(ledger.path.resolve()), provider=settings.provider,
            budget_usd=budget.cap_usd, spent_usd=budget.spent_usd, remaining_usd=budget.remaining_usd,
            jobs=[
                {"job_id": j.job_id, "model": j.model, "request_hash": j.request_hash, "status": j.status, "estimate_usd": j.estimate_usd,
                 "cost_usd": j.cost_usd, "charged_usd": j.charged, "submitted": j.submitted}
                for j in jobs
            ],
            intents=[i.to_json() for i in ledger.intents()],
        )
    print(f"ledger: {ledger.path} ({len(jobs)} job(s), provider {settings.provider})")
    for j in jobs:
        cost = money(j.cost_usd) if j.cost_usd is not None else f"no cost reported, counted at the estimate {money(j.estimate_usd or 0.0)}"
        print(f"  {j.submitted} {j.job_id} {j.model} {j.status or 'open'}: {cost}")
    for intent in ledger.unresolved_intents():
        print(f"  unresolved submit: {intent_text(intent)}")
    print(budget.text())
    return 0


def _generate_resolve(args: argparse.Namespace) -> CommandResult:
    """``vidgen generate resolve --intent ID --not-charged | --charged [--cost USD] | --job JOB_ID``:
    the owner records what happened to a submit whose outcome is unknown."""
    from vidgen.videogen.ledger import CHARGED, NOT_CHARGED, Ledger
    from vidgen.videogen.run import ledger_path

    if args.pay:
        raise VidgenError("`generate resolve` never pays; drop --pay")
    if not args.intent or sum([args.not_charged, args.charged, args.job is not None]) != 1:
        raise VidgenError("resolve needs --intent ID and exactly one of --not-charged, --charged [--cost USD], --job JOB_ID (`vidgen generate ledger` lists the intents)")
    if args.job is not None and not args.job.strip():
        raise VidgenError("--job: the job's id")
    if args.cost is not None and not args.charged:
        raise VidgenError("--cost goes with --charged")
    if args.cost is not None and args.cost < 0:
        raise VidgenError("--cost: US dollars, 0 or more")
    project = Project.load(args.project, variant=args.variant)
    ledger = Ledger(ledger_path(project.root, project.config.videogen.provider))
    outcome = CHARGED if args.charged else NOT_CHARGED
    intent = ledger.resolve_intent(args.intent, outcome, cost_usd=args.cost, job_id=args.job)
    if args.json:
        return jsonout.envelope("generate", True, action="resolve", intent=intent.to_json())
    what = {CHARGED: "counted as charged; the next run may pay for this request again", NOT_CHARGED: "not charged; the next run may pay for this request"}
    print(f"intent {intent.intent_id}: {what.get(intent.outcome or '', f'it is job {intent.job_id} now; the next run polls and downloads it, free')}")
    return 0


def _use_route(project: Project, via: str) -> None:
    """Send this command's Colab calls of ``videogen.comfyui.colab`` by ``via`` (``--via``)."""
    if project.config.videogen.comfyui is not None:
        project.config.videogen.comfyui.use_route(via)


def _generate_subjects(project: Project, args: argparse.Namespace) -> CommandResult:
    """``vidgen generate subjects [--subject NAME] [--force]``: the subjects' sheet panels, in one
    batch with the image model on the ComfyUI server."""
    from vidgen.videogen.subjects import make_panels

    if args.pay:
        raise VidgenError("`generate subjects` costs no money (it runs on your ComfyUI server); drop --pay")
    root = project.root
    if args.approve or args.approve_all or args.reject:
        return _approve_subjects(project, args)
    if args.view is not None:
        raise VidgenError("--view goes with --approve NAME or --reject NAME")
    result = make_panels(project, args.subject or (), force=args.force, out=print)   # with --json, print goes to stderr (`vidgen remote` shows it)
    if args.json:
        return jsonout.envelope(
            "generate", True, action="subjects", batch_seconds=result.batch_seconds, contacts=[c.relative_to(root).as_posix() for c in result.contacts],
            panels=[{"subject": o.panel.subject, "view": o.panel.view, "action": o.action, "path": o.panel.path.relative_to(root).as_posix(),
                     "record": o.panel.record_path.relative_to(root).as_posix(), "usage": o.usage, "seconds": o.seconds} for o in result.outcomes],
        )
    print("next: look at each subject's contact.png, approve its panels (`vidgen generate subjects --approve NAME` or --approve-all), "
          "then `vidgen generate inputs` composes each shot's sheet from them")
    return 0


def _approve_subjects(project: Project, args: argparse.Namespace) -> CommandResult:
    """``vidgen generate subjects --approve NAME | --approve-all | --reject NAME [--view VIEW]``."""
    from vidgen.videogen.subjects import set_approval

    if sum([bool(args.approve), args.approve_all, bool(args.reject)]) != 1 or args.subject or args.force:
        raise VidgenError("give one of --approve NAME, --approve-all or --reject NAME (not with --subject or --force; "
                          "`vidgen generate subjects --force --subject NAME` makes a subject's panels again)")
    if args.approve_all and args.view is not None:
        raise VidgenError("--view goes with --approve NAME or --reject NAME")
    approve = not args.reject
    panels = set_approval(project, args.approve or args.reject or (), args.view, approve=approve)
    word = "approved" if approve else "not approved"
    if args.json:
        return jsonout.envelope("generate", True, action="subjects", approved=approve, panels=[p.label for p in panels])
    for panel in panels:
        print(f"{panel.label}: {word}")
    then = "`vidgen generate plan` shows the shots they unblock" if approve else "the shots that name them are blocked until they are approved again"
    print(f"next: {then}")
    return 0


def _generate_shots(args: argparse.Namespace) -> CommandResult:
    """``vidgen generate plan | sheets | inputs | frames``."""
    from vidgen.videogen.inputs import make_inputs
    from vidgen.videogen.models import load_catalog
    from vidgen.videogen.sheets import run_sheets
    from vidgen.videogen.shots import plan_shots, project_shots

    project = Project.load(args.project, variant=args.variant)
    _use_route(project, args.via)
    if args.action == "sheets":
        result = run_sheets(project, args.sheet or (), pay=args.pay, out=print)
        if args.json:
            total, unknown = result.cost
            return jsonout.envelope(
                "generate", True, action="sheets", paid=args.pay, todo=[r.path.relative_to(project.root).as_posix() for r in result.plan.todo],
                estimate_usd=total, unknown_prices=unknown, paid_usd=result.paid,
                sheets=[{"owner": s.owner, "location": s.location, "approved": s.approved, "ready": s.ready, "status": s.status(),
                         "pictures": [p.request.path.relative_to(project.root).as_posix() for p in s.pictures]} for s in result.sheets],
            )
        return 0
    if args.action == "frames":
        return _generate_frames(project, args)
    if args.action == "subjects":
        return _generate_subjects(project, args)
    if args.pay:
        raise VidgenError(f"--pay is for `vidgen generate run`, `generate sheets` and `generate frames`; `generate {args.action}` never pays")
    if args.action == "inputs":
        catalog = load_catalog()
        shots = [s for s in project_shots(project, catalog) if not args.shot or s.id in args.shot or s.beat.id in args.shot]
        if args.seed and not args.shot:
            raise VidgenError("--seed is for chosen shots: `vidgen generate inputs --shot ID --seed N` draws the starting picture of a first_frame: drawn shot with each seed")
        written = make_inputs(project, shots, guide=args.guide, out=print, draw_seeds=args.seed or ())
        if args.json:
            return jsonout.envelope("generate", True, action="inputs", written=[p.relative_to(project.root).as_posix() for p in written])
        print(f"{len(written)} input file(s) written in build/videogen/")
        only = "".join(f" --shot {s}" for s in args.shot or ())
        print(f"next: look at the first frames and guides there, then `vidgen generate run --pay{only}`")
        return 0
    plan = plan_shots(project, budget_usd=args.budget, shot_ids=args.shot or ())
    root = project.root
    for line in plan.lines(root):   # with --json on stderr (`vidgen remote` shows it), the document on stdout
        print(line)
    if args.json:
        return jsonout.envelope(
            "generate", True, action="plan", clips_usd=plan.clips_cost, sheets_usd=plan.sheets_cost, total_usd=plan.total,
            budget_usd=plan.budget.cap_usd, spent_usd=plan.budget.spent_usd, remaining_usd=plan.budget.remaining_usd,
            unresolved_intents=[i.to_json() for i in plan.unresolved_intents], warnings=plan.warnings,
            shots=[
                {"id": s.shot.id, "kind": s.shot.spec.kind, "model": s.shot.spec.model, "scene": s.shot.scene_id, "beat": s.shot.beat.id,
                 "start": round(s.shot.start, 3), "length": round(s.shot.length, 3), "duration": s.shot.duration,
                 "resolution": s.shot.resolution, "aspect_ratio": s.shot.aspect_ratio, "sound": s.shot.sound, "first_frame_in": s.shot.first_frame_in,
                 "inputs": [{"role": i.role, "kind": i.kind, "path": i.path.relative_to(root).as_posix() if i.path.is_relative_to(root) else str(i.path),
                             "frame_image": i.frame, "ready": i.ready} for i in s.shot.inputs],
                 "estimate_usd": s.estimate.cost if s.estimate is not None else None, "cached": s.cached, "left_after_usd": s.left_after,
                 "request_bytes": s.request_bytes,
                 "unresolved_intent": s.unresolved_intent.intent_id if s.unresolved_intent else None,
                 "shared": [{"path": i.path.relative_to(root).as_posix() if i.path.is_relative_to(root) else str(i.path),
                             "bytes": i.path.stat().st_size if i.ready else None} for i in s.shot.shared] if s.shot.share_minutes is not None and not s.cached and not s.previous_job else [],
                 "share_max_minutes": s.shot.share_minutes,
                 "notes": [*s.shot.notes, *s.check.notes], "problems": [*s.shot.problems, *s.check.problems], "blocked": s.shot.blocked,
                 "prompt": s.shot.prompt}
                for s in plan.shots
            ],
        )
    return 0


def _generate_frames(project: Project, args: argparse.Namespace) -> CommandResult:
    """``vidgen generate frames``: paint the shots' starting pictures."""
    from vidgen.videogen.frames import run_frames, select_paint_shots
    from vidgen.videogen.models import load_catalog
    from vidgen.videogen.shots import project_shots

    shots = select_paint_shots(project_shots(project, load_catalog()), args.shot or ())
    result = run_frames(project, shots, pay=args.pay, out=print)
    if args.json:
        total, unknown = result.cost
        return jsonout.envelope(
            "generate", True, action="frames", paid=args.pay, paid_usd=result.paid, estimate_usd=total, unknown_prices=unknown,
            todo=[r.path.relative_to(project.root).as_posix() for r in result.plan.todo],
            frames=[{"shot": f.shot.id, "picture": f.request.path.relative_to(project.root).as_posix() if f.request is not None else None,
                     "made": f.request.exists if f.request is not None else False, "problems": f.problems} for f in result.frames],
        )
    return 0


def _generate_host_test(args: argparse.Namespace) -> CommandResult:
    """``vidgen generate host-test [PROJECT] [--keep SECONDS]``: a free check of
    the quick tunnel; the project (when there is one) gives its ``videogen`` settings."""
    from vidgen.config import VideogenConfig
    from vidgen.project import find_config_file
    from vidgen.videogen.host import HostSettings, host_self_test

    if args.pay:
        raise VidgenError("`generate host-test` is free and never pays; drop --pay")
    if args.keep is not None and args.keep < 0:
        raise VidgenError("--keep: seconds, 0 or more")
    try:
        find_config_file(args.project)
        has_project = True
    except VidgenError:
        if args.project != ".":
            raise
        has_project = False   # no project here: the default settings
    settings = Project.load(args.project, variant=args.variant).config.videogen if has_project else VideogenConfig()
    out = (lambda line: None) if args.json else print
    result = host_self_test(HostSettings.from_config(settings), keep_seconds=args.keep or 0.0, out=out)
    if args.json:
        doc = result.to_json()
        del doc["ok"]   # a failed test raises, so the envelope's ok is the test's
        return jsonout.envelope("generate", True, action="host-test", **doc)
    print(f"host test OK: {result.host} served the file and refused other paths; closed ({result.close_reason})")
    return 0


def cmd_split_sheet(args: argparse.Namespace) -> CommandResult:
    """``vidgen split-sheet``: cut a style sheet picture into named panels."""
    from vidgen.videogen.split_sheet import split_sheet

    panels = split_sheet(
        Path(args.picture), out_dir=Path(args.out) if args.out else None, names=args.names.split(",") if args.names else None,
        columns=args.columns, rows=args.rows, gap=args.gap, boxes=args.box or None, scale=args.scale, force=args.force,
    )
    if args.json:
        return jsonout.envelope("split-sheet", True, panels=[{"name": p.name, "path": str(p.path), "box": list(p.box), "size": list(p.size)} for p in panels])
    for panel in panels:
        print(f"{panel.path} ({panel.size[0]}x{panel.size[1]}, from x {panel.box[0]}, y {panel.box[1]}, {panel.box[2]}x{panel.box[3]} of the sheet)")
    print(f"{len(panels)} panel(s) written")
    return 0


def _generate_workflow(args: argparse.Namespace) -> CommandResult:
    """``vidgen generate run | status | takes | pick | move-takes``."""
    from vidgen.videogen.take_moves import accept_pick, move_takes
    from vidgen.videogen.takes import chosen_take, pick_take, take_speed, takes_of
    from vidgen.videogen.workflow import catalog_or_none, known_shots, run_shots, status_lines, take_speed_lines

    project = Project.load(args.project, variant=args.variant)
    _use_route(project, args.via)
    root = project.root
    if args.pay and args.action != "run":
        raise VidgenError(f"--pay is for `vidgen generate run` and `generate sheets`; `generate {args.action}` never pays")
    if args.action == "run":
        report = run_shots(project, pay=args.pay, budget_usd=args.budget, shot_ids=args.shot or (), out=print, seeds=args.seed or ())
        if args.json:
            return jsonout.envelope("generate", True, action="run", paid=args.pay, cost_usd=report.cost_usd, shots=[s.to_json(root) for s in report.shots])
        made = [s.shot for s in report.shots if s.take is not None]
        if args.pay and made:
            print(f"next: `vidgen generate takes` (look at the contact sheets), `vidgen generate pick --shot {made[0]} --take N`; "
                  "a later part of a split beat then needs `vidgen generate inputs --guide` (its first frame is this take's last)")
        return 0
    if args.action == "move-takes":
        moves, check = move_takes(project, print)
        if args.json:
            return jsonout.envelope("generate", True, action="move-takes", moves=[m.to_json() for m in moves], warnings=check.warnings)
        if not moves:
            print("nothing to move" + ("" if check.warnings else ": every take shown was made for its shot"))
        for text in check.warnings:
            print(f"warning: {text}")
        return 0
    catalog = catalog_or_none()
    if args.action == "status":
        lines, doc = status_lines(project, catalog)
        if args.json:
            return jsonout.envelope("generate", True, action="status", **doc)
        for line in lines:
            print(line)
        return 0
    known = known_shots(project, catalog)
    if args.action == "pick":
        if not args.shot or len(args.shot) != 1 or args.take is None:
            raise VidgenError("pick needs one --shot ID and --take N (or --take none: vidgen's own picture; --take auto: the newest take without QA errors)")
        shown = pick_take(root, args.shot[0], args.take, known)
        accept_pick(project, args.shot[0])
        text = f"take {shown.number} ({shown.path.relative_to(root).as_posix()})" if shown else "vidgen's own picture (no take)"
        if args.json:
            return jsonout.envelope("generate", True, action="pick", shot=args.shot[0], shown=shown.number if shown else None)
        print(f"shot {args.shot[0]} shows {text}; `vidgen render` lays it in (the scene renders again)")
        return 0
    if args.shot:
        for wanted in args.shot:
            if wanted not in known:
                from vidgen.videogen import did_you_mean

                raise VidgenError(f"no generated shot {wanted!r}{did_you_mean(wanted, known)}; shots: {', '.join(known) or 'none'}")
    chosen = [s for s in known if not args.shot or s in args.shot]
    if args.json:
        doc = []
        for shot in chosen:
            shown = chosen_take(root, shot)
            doc.append({"shot": shot, "shown": shown.number if shown else None,
                        "takes": [{"take": t.number, "path": t.path.relative_to(root).as_posix(), "model": t.model, "cost_usd": t.info.get("cost_usd"),
                                   "qa": t.qa, "speed": take_speed(t), "continues": t.info.get("continues"),
                                   "contact_sheet": t.contact.relative_to(root).as_posix()} for t in takes_of(root, shot)]})
        return jsonout.envelope("generate", True, action="takes", shots=doc)
    for shot in chosen:
        takes = takes_of(root, shot)
        shown = chosen_take(root, shot)
        print(f"shot {shot}: {len(takes)} take(s)")
        for take in takes:
            print(f"  {take.line(root, picked=shown is not None and shown.number == take.number)}")
            for check in take.qa.get("checks", []):
                print(f"    {check['severity']}: {check['message']}")
            for line in take_speed_lines(project, take):
                print(f"    {line}")
            print(f"    contact sheet: {take.contact.relative_to(root).as_posix()}")
    return 0


def cmd_schema(args: argparse.Namespace) -> CommandResult:
    """Print the JSON Schema of video.yaml (or of one scene type's params, or of a scene)."""
    from vidgen import registry, schema

    # Extension modules may print while importing; stdout must hold only the schema.
    with redirect_stdout(sys.stderr), scene_types_session(args.project, lenient=True) as (project, theme):
        themes = schema.project_themes(project, theme)
        if args.scene is not None:
            entry = registry.find(args.scene)
            if entry is None:
                raise VidgenError(registry.unknown_type_message(args.scene))
            doc = schema.params_schema(entry, themes)
        elif args.all:
            doc = schema.scene_schema(registry.all(), themes)
        else:
            doc = schema.config_schema(registry.all(), themes)
    if args.json:
        return jsonout.schema_document(project, doc)
    _print_json(doc)
    return 0


def cmd_remote(args: argparse.Namespace) -> CommandResult:
    """Run a vidgen command on a Colab session from the project folder."""
    from vidgen.colab import Colab
    from vidgen.remote import EXCLUDED_DIRS, RemoteRun

    vidgen_args = list(args.vidgen_args)
    if vidgen_args[:1] == ["--"]:
        vidgen_args = vidgen_args[1:]
    if not vidgen_args:
        raise VidgenError("give the vidgen command to run, e.g. vidgen remote NAME render")
    if vidgen_args[0] == "remote":
        raise VidgenError("vidgen remote runs a vidgen command on the session; it cannot run remote there")
    with Colab(args.session, cli=args.colab, via=args.via) as colab:
        run = RemoteRun(colab, Path.cwd(), vidgen_args, json_commands=JSON_COMMANDS,
                        exclude=(*EXCLUDED_DIRS, *args.exclude))
        return run.run()


def cmd_guide(args: argparse.Namespace) -> CommandResult:
    """Print the author guide's short entry page, one topic of the guide, or the list of topics."""
    from vidgen.guide import entry_page_text, find_topic, guide_topics, topic_lines

    if args.list and args.topic is not None:
        raise VidgenError("--list lists every topic; give either a TOPIC or --list")
    topics = guide_topics()
    topic = find_topic(args.topic) if args.topic is not None else None
    text = None if args.list else (topic.text if topic is not None else entry_page_text())
    if args.json:
        return jsonout.guide_document(topic, topics, text)
    if text is None:
        for line in topic_lines(topics):
            print(line)
    else:
        print(text, end="")
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    """Serve vidgen's commands as MCP tools on stdin / stdout until the client disconnects."""
    from vidgen.mcp_server import serve

    serve(Path(args.root))
    return 0


def cmd_gallery(args: argparse.Namespace) -> CommandResult:
    """Render every scene type's sample at 16:9 and 9:16 and write the Markdown gallery."""
    from vidgen.gallery import make_gallery

    started = time.monotonic()
    project = None
    if args.project is not None or any((Path.cwd() / name).is_file() for name in CONFIG_NAMES):
        project = Project.load(args.project or ".")
    types = [t.strip() for value in args.types for t in value.split(",") if t.strip()]
    formats = [f.strip() for f in args.formats.split(",") if f.strip()]
    result = make_gallery(
        project,
        output=Path(args.output),
        only=types or None,
        formats=formats,
        preset=args.theme,
        clips=args.clips,
        jobs=args.jobs,
        force=args.force,
    )
    for message in result.warnings:
        logging.getLogger("vidgen.gallery").warning(message)
    if args.json:
        return jsonout.gallery_document(project, result, time.monotonic() - started)
    reused = f", {len(result.reused)} reused" if result.reused else ""
    print(f"rendered {len(result.rendered)} sample(s){reused}")
    print(f"gallery: {result.index} ({result.bytes / 1e6:.1f} MB in {result.output})")
    if result.web_index is not None:
        print(f"web gallery: {result.web_index}")
    for t in result.types:
        if t.page is not None:
            print(f"  {t.name}: {t.page.name}, {len(t.stills)} still(s), {len(t.clips)} clip(s)")
    for s in result.showcases:
        if s.page is not None:
            print(f"  showcase {s.name}: {s.page.name}, {len(s.stills)} still(s), {len(s.clips)} clip(s)")
    return 0


class UsageError(Exception):
    """A command-line usage error (raised instead of argparse's print-and-exit)."""

    def __init__(self, parser: argparse.ArgumentParser, message: str) -> None:
        super().__init__(message)
        self.parser = parser
        self.message = message


class _Parser(argparse.ArgumentParser):
    """An ArgumentParser whose errors raise :class:`UsageError`, so ``--json`` can report them."""

    #: The list of positionals that also takes the ones written after an option (argparse stops at the first group).
    late_positionals: str | None = None

    def parse_known_args(self, args: Any = None, namespace: Any = None) -> tuple[Any, list[str]]:
        found, rest = super().parse_known_args(args, namespace)
        if self.late_positionals is not None and not any(value.startswith("-") for value in rest):
            getattr(found, self.late_positionals).extend(rest)
            rest = []
        return found, rest

    def error(self, message: str) -> NoReturn:
        raise UsageError(self, message)


def _time_value(text: str) -> float:
    """The type of an option that takes a time (:func:`vidgen.sheets.parse_time`)."""
    try:
        return parse_time(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


class _OneVariantAction(argparse.Action):
    """``--variant`` of a command that takes one: a second one is an error, not a silent change of mind."""

    def __call__(self, parser: argparse.ArgumentParser, namespace: argparse.Namespace, values: Any, option_string: str | None = None) -> None:
        first = getattr(namespace, self.dest, None)
        if first is not None:
            every = ", or use --all-languages" if "all_languages" in namespace else ""
            parser.error(f"argument {option_string}: given twice ({first}, {values}); {parser.prog} takes one variant{every}")
        setattr(namespace, self.dest, values)


def _page_value(text: str) -> tuple[str, Any]:
    """``--data KEY=VALUE`` of ``vidgen still``: the key, and the value read as YAML."""
    import yaml

    from vidgen.yamlload import load_yaml

    key, equals, value = text.partition("=")
    if not equals or not key.strip():
        raise argparse.ArgumentTypeError(f"{text!r}: expected KEY=VALUE, e.g. cover=true")
    try:
        return key.strip(), load_yaml(value)
    except yaml.YAMLError as exc:
        raise argparse.ArgumentTypeError(f"{text!r}: the value is not YAML: {str(exc).splitlines()[0]}") from None


class _MomentAction(argparse.Action):
    """``--at`` and ``--frame`` of ``vidgen still``: each value (or comma-separated list) is added
    to one list of ``(kind, value)`` in the order given on the command line."""

    def __call__(self, parser: argparse.ArgumentParser, namespace: argparse.Namespace, values: Any, option_string: str | None = None) -> None:
        kind = "frame" if option_string == "--frame" else "at"
        moments = list(getattr(namespace, self.dest, None) or [])
        for part in str(values).split(","):
            try:
                moments.append((kind, float(int(part)) if kind == "frame" else float(part)))
            except ValueError:
                what = "a frame number" if kind == "frame" else "a number of seconds"
                parser.error(f"argument {option_string}: {part.strip()!r} is not {what}")
        setattr(namespace, self.dest, moments)


def build_parser() -> argparse.ArgumentParser:
    """The argparse parser for all subcommands."""
    parser = _Parser(
        prog="vidgen", description="Generate narrated, animated videos from a project folder."
    )
    parser.add_argument("--version", action="version", version=f"vidgen {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def project_arg(p: argparse.ArgumentParser) -> None:
        p.add_argument("project", nargs="?", default=".", help="project dir or config file (default: .)")

    def json_arg(p: argparse.ArgumentParser) -> None:
        p.add_argument("--json", action="store_true", help="print one JSON document on stdout (see docs/CONFIG.md)")

    def jobs_arg(p: argparse.ArgumentParser, what: str = "scenes", when: str = "") -> None:
        p.add_argument(
            "--jobs", "-j", type=_jobs_value, default=1, metavar="N|auto",
            help=f"render N {what} in parallel{when}; auto: as many as the available memory "
            f"({PER_JOB_BYTES / 1e9:.1f} GB each) and CPU cores allow (default: 1)",
        )

    def output_dir_arg(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--output-dir", metavar="DIR",
            help="folder of the rendered MP4, SRT, chapter list and thumbnail (relative to the current directory; "
            "default: output_dir: in video.yaml, else <project>/output)",
        )

    def variant_arg(p: argparse.ArgumentParser, help: str = "apply a named variant", repeatable: bool = False, required: bool = False) -> None:
        if not repeatable:
            p.add_argument("--variant", action=_OneVariantAction, required=required, metavar="NAME", help=help)
            return
        p.add_argument(
            "--variant", dest="variants", action="append", default=[], required=required, metavar="NAME",
            help=f"{help} (repeatable: these variants one after the other, without the base config)",
        )
        p.add_argument("--all-variants", action="store_true", help="the base config and then every variant, one after the other; not with --variant")

    def all_languages_arg(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--all-languages", action="store_true",
            help="the base config and then every variant whose language: differs from it (a dubbed video per language), "
            "one after the other; not with --variant",
        )

    p = sub.add_parser("init", help="scaffold a new project")
    p.add_argument("dir", help="directory to create (must not exist or be empty)")
    examples = sorted(d.name for d in TEMPLATES_DIR.iterdir() if d.is_dir())
    p.add_argument("--example", choices=examples, default="minimal", help="template (default: minimal); web-short: a vertical film drawn by one web page")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("plan", help="draft a project from a Markdown outline, a plain-text script or a PowerPoint deck (scenes, beats, TODOs; no AI)")
    p.add_argument("input", help="the outline (.md), script (.txt) or deck (.pptx: its slides, pictures and speaker notes)")
    p.add_argument("--output", "-o", metavar="DIR|FILE", help="project folder to create, or a .yaml file to write (default: a folder named after INPUT)")
    p.add_argument("--title", help="the video's title (default: the outline's top heading or the first slide's title, else the file name)")
    p.add_argument("--format", choices=["16:9", "9:16"], default="16:9", help="frame: 16:9 (default) or 9:16 (vertical)")
    p.add_argument("--preset", default="dark_tech", metavar="NAME", help="theme preset (default: dark_tech; `vidgen list-themes`)")
    p.add_argument("--language", metavar="TAG", help="language of the text (BCP-47, e.g. pt-BR): sentence and phrase rules, written as language:")
    p.add_argument("--force", action="store_true", help="write into a folder that is not empty, or replace an existing config")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("screenplay", help="a cartoon project from a screenplay: # Scene: headings, NAME: lines, [stage directions] (no AI)")
    p.add_argument("input", help="the screenplay (.md or .txt)")
    p.add_argument("--out", "-o", metavar="DIR|FILE", help="project folder to create, or a .yaml file to write (default: a folder named after INPUT)")
    p.add_argument("--cast", metavar="FILE", help="reuse a cast: an include file (characters, voices, sets) the project includes; set: NAME lines use its sets")
    p.add_argument("--species", nargs="+", action="extend", metavar="NAME", help="species of the undeclared characters: human (default), cat, dog, bird, bear, rabbit, mouse, fox, owl, frog, turtle, penguin, snail, robot (several: a mix)")
    p.add_argument("--seed", type=int, default=0, help="seed of the random looks undeclared characters get once the built-in ones are used (default: 0)")
    p.add_argument("--force", action="store_true", help="write into a folder that is not empty, or replace an existing config")
    p.set_defaults(func=cmd_screenplay)

    p = sub.add_parser("story", help="draft a story cartoon project from a story in prose: scenes, places, light, cast, voices, dialogue (no AI)")
    p.add_argument("action", choices=["draft"], help="draft: write a project folder (video.yaml + story_draft.md, a report of every decision and a TODO list)")
    p.add_argument("input", help="the story (.md or .txt)")
    p.add_argument("--out", "-o", metavar="DIR|FILE", help="project folder to create, or a .yaml file to write (default: a folder named after INPUT)")
    p.add_argument("--style", choices=["iso", "flat"], default="iso", help="iso places (default) or the flat stage's ready-made sets")
    p.add_argument("--format", choices=["16:9", "9:16"], default="16:9", help="frame: 16:9 (default) or 9:16 (vertical)")
    p.add_argument("--narrator", metavar="VOICE", help="the narrator's Kokoro voice (default: bf_emma; told in the first person: the protagonist's voice)")
    p.add_argument("--seed", type=int, default=0, help="seed of the random looks given once the built-in ones are used (default: 0)")
    p.add_argument("--audio", action="store_true", help="an audio-only project (an audiobook): sections of lines with the voices and emotions, no pictures")
    p.add_argument("--force", action="store_true", help="write into a folder that is not empty, or replace an existing config and story_draft.md (never the story itself; without --force an existing story_draft.md is kept and the report is story_draft_2.md, ...)")
    p.set_defaults(func=cmd_story)

    p = sub.add_parser("shorts", help="suggest Shorts cut from the video: scored 30-60 s windows with a hook each, written as cut: variants on request (no AI)")
    p.add_argument("action", choices=["suggest"], help="suggest: a report of the best windows; --write adds them as variants")
    project_arg(p)
    p.add_argument("--count", type=int, default=3, metavar="N", help="how many Shorts (default: 3)")
    p.add_argument("--min", type=float, default=30.0, metavar="SECONDS", help="shortest Short, end card included (default: 30)")
    p.add_argument("--max", type=float, default=60.0, metavar="SECONDS", help="longest Short, end card included (default: 60)")
    p.add_argument("--teaser", action="store_true", help="also a teaser: about 15 s of the best short lines across the film, ending on the title")
    p.add_argument("--spoilers", action="store_true", help="do not mark down windows that hold the film's ending")
    p.add_argument("--end-card", default="Full story on the channel", metavar="TEXT", help="the end card's line under the title (default: Full story on the channel)")
    p.add_argument("--write", action="store_true", help="write the variants to shorts.yaml and include it from the config (a file that changes is backed up first)")
    p.add_argument("--out", default="shorts.yaml", metavar="FILE", help="the file the variants go to, next to the config (default: shorts.yaml); an existing file this command did not write is refused")
    p.set_defaults(func=cmd_shorts)

    p = sub.add_parser("cast", help="write a cast of characters that differ clearly (looks, colours, voices) as an include file (no AI)")
    p.add_argument("--random", type=int, required=True, metavar="N", help="how many characters (1-24)")
    p.add_argument("--seed", type=int, default=0, help="the same seed gives the same cast (default: 0)")
    p.add_argument("--species", nargs="+", action="extend", metavar="NAME", help="human (default), cat, dog, bird, bear, rabbit, mouse, fox, owl, frog, turtle, penguin, snail, robot (several: a mix)")
    p.add_argument("--out", "-o", default="cast.yaml", metavar="FILE", help="the include file to write (default: cast.yaml)")
    p.add_argument("--provider", choices=["kokoro", "openrouter", "elevenlabs"], default="kokoro", help="the video's voice provider (default: kokoro)")
    p.add_argument("--narrator", metavar="VOICE", help="the narrator's voice, left out of the cast's (default for kokoro: bf_emma)")
    p.add_argument("--model", metavar="NAME", help="openrouter: the TTS model whose voices to use")
    p.add_argument("--language", metavar="TAG", help="the video's language (BCP-47): Kokoro voices of that language")
    p.add_argument("--force", action="store_true", help="replace an existing file")
    p.set_defaults(func=cmd_cast)

    p = sub.add_parser("guide", help="the author guide for AI agents making videos (workflow, pacing, scene types, ...)")
    p.add_argument("topic", nargs="?", metavar="TOPIC", help="print this topic (vidgen guide --list shows them); no topic: the short entry page")
    p.add_argument("--list", action="store_true", help="list the topics")
    p.set_defaults(func=cmd_guide)

    p = sub.add_parser("mcp", help="run the MCP server (stdio) that gives AI agents vidgen's commands as tools")
    p.add_argument("--root", metavar="DIR", default=".", help="the only folder the tools may read and write (default: the current folder)")
    p.set_defaults(func=cmd_mcp)

    p = sub.add_parser("validate", help="check the project config")
    project_arg(p)
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("list-scenes", help="list available scene types")
    project_arg(p)
    p.add_argument("--brief", action="store_true", help="one line per type: its name and what it is for")
    p.add_argument("--search", metavar="WORDS", help="as --brief, only types with every word of WORDS (quote several) in their name, purpose or description")
    p.add_argument("--type", metavar="NAME", help="only this type, in full, with a YAML example")
    p.set_defaults(func=cmd_list_scenes)

    p = sub.add_parser("list-themes", help="list theme presets (built-in and the project's) and type scales")
    project_arg(p)
    p.add_argument("--swatches", "--sheet", dest="swatches", metavar="PNG", help="also write a swatch sheet of every preset to this PNG file (--sheet: same, as in list-icons)")
    p.set_defaults(func=cmd_list_themes)

    p = sub.add_parser("list-icons", help="list icons (built-in and the project's assets/icons)")
    project_arg(p)
    p.add_argument("--search", metavar="TEXT", help="only icons whose name or tags contain every word of TEXT")
    p.add_argument("--category", metavar="NAME", help="only icons of this category (tech, data, science, ...)")
    p.add_argument("--sheet", metavar="PNG", help="also draw the listed icons, labelled, into this PNG file")
    p.add_argument("--theme", nargs="?", const="project", metavar="PRESET", help="draw the sheet in a theme's colours: the project's (no value) or a preset's")
    p.set_defaults(func=cmd_list_icons)

    p = sub.add_parser("list-sfx", help="list sound effects (built-in and the project's assets/sfx) with descriptions")
    project_arg(p)
    p.add_argument("--render-dir", metavar="DIR", help="also write every sound at its defaults as DIR/<name>.wav")
    p.set_defaults(func=cmd_list_sfx)

    p = sub.add_parser("list-pronunciation", help="list schu-video-generator's built-in pronunciation entries (per TTS engine and language) and, in a project, what they change")
    project_arg(p)
    p.set_defaults(func=cmd_list_pronunciation)

    p = sub.add_parser("list-music", help="list background music beds (built-in and the project's assets/music: score-file pieces and audio files) with descriptions")
    project_arg(p)
    p.add_argument("--render-dir", metavar="DIR", help="also write one loop of every bed as DIR/<name>.wav")
    p.set_defaults(func=cmd_list_music)

    p = sub.add_parser(
        "music",
        help="music tools: preview writes a composed piece in a mood as WAV and .mid; render plays a score file; "
        "check says how a score or audio file will sit under narration; plan proposes a music video's scenes from a score; "
        "patches describes the score files' instruments and effects; template writes a built-in bed as a score file; page writes the Listen page",
    )
    p.add_argument(
        "action", choices=["preview", "render", "check", "plan", "patches", "template", "page"],
        help="preview: compose the project's compose: music (or --mood) and write it; render: play a score file (YAML) to a WAV or MP3; "
        "check: a report in words (loudness, peaks, tempo, loop seam, voice range, bass, highs, sections, key) with advice, "
        "a spectrogram PNG and a demo MP3 under narration; "
        "plan: a music video's scenes from a score file (cuts on bar lines, a colour per section, the tracks each scene follows), "
        "with --out a draft project of web scenes with a starter page each; "
        "patches: every score-file instrument and effect in a line each, or one with its settings (vidgen music patches grand_piano); "
        "template: list the built-in beds' score-file templates, or write one (vidgen music template momentum --out my_theme.yaml); "
        "page: write the Listen page (a clip and spectrogram of every bed, the sound effects, ambience and composed moods; default --out docs/music)",
    )
    p.add_argument(
        "project", nargs="?", default=".",
        help="preview: project dir or config file (default: .); render and plan: the score file; check: a score file or an audio file "
        "(render, plan and check: or a project piece's name, assets/music/NAME.yaml here, or a built-in bed's); patches: an instrument or effect (none: all); template: the bed (none: list them)",
    )
    p.add_argument("--mood", metavar="NAME", help="the mood (calm, focused, curious, upbeat, playful, sleepy, tense, triumphant; vidgen list-music)")
    p.add_argument("--seed", type=int, metavar="N", help="preview: another seed gives another piece in the mood; plan --style space: other worlds and moves (default 1)")
    p.add_argument("--bars", type=int, metavar="N", help="length in bars, a multiple of 4 (default: the mood's)")
    p.add_argument("--key", metavar="KEY", help="e.g. E, 'Eb major', 'F# minor' (default: the mood's)")
    p.add_argument("--tempo", type=float, metavar="BPM", help="quarter notes per minute (default: the mood's)")
    p.add_argument(
        "--out", metavar="PATH",
        help="preview: folder for <mood>-seed<N>.wav and .mid (default: .); render: the .wav or .mp3 (default: <score>.wav here); "
        "check: the folder for <name>-check.png and <name>-demo.mp3 (default: .); "
        "template: the .yaml to write (default: <bed>.yaml here); page: the page's folder (default: docs/music); "
        "plan: the folder of the draft project to write (default: only print the plan)",
    )
    p.add_argument("--max-scene", type=float, default=16.0, metavar="SECONDS", help="plan: split a section longer than this on a phrase line (default: 16)")
    p.add_argument("--min-scene", type=float, default=5.0, metavar="SECONDS", help="plan: join a section shorter than this to the one before (default: 5)")
    p.add_argument("--style", choices=["web", "space", "space-air"], default="web",
                   help="plan: web (default): web scenes with a starter page each; space: space scenes written in YAML alone "
                   "(a world by the scene's colour, a camera move by its role, sunrise on a section start; --seed picks among the choices); "
                   "space-air: space scenes in the air and beside giant ships (a skim at sunset, a descent, a chase over a range, a hull pass, into a bay)")
    p.add_argument("--narration", metavar="FILE", help="check: the demo's voice (an audio file; default: a 20 s narration sample shipped with schu-video-generator)")
    p.add_argument("--compare", metavar="OTHER", help="check: a second score or audio file (or a piece's or bed's name): a side-by-side table and a two-row spectrogram")
    p.add_argument("--force", action="store_true", help="render: replace the file even if it is not vidgen's own unchanged WAV (an existing .mp3 always needs --force); "
                   "template: overwrite the --out file if it exists; plan: write the draft into a folder that is not empty")
    p.add_argument("--no-composed", dest="composed", action="store_false", help="page: leave out the composed moods' clips")
    p.set_defaults(func=cmd_music)

    p = sub.add_parser(
        "studio",
        help="a local music workstation in the browser: load a built-in bed as an editable score, change it, listen (127.0.0.1 only; Ctrl+C stops it)",
    )
    p.add_argument("project", nargs="?", default=None, help="the project whose build/studio keeps the sessions (default: this folder if it holds a video.yaml, else vidgen's cache folder)")
    p.add_argument("--port", type=int, default=0, metavar="N", help="the port on 127.0.0.1 (default: a free one)")
    p.add_argument("--no-browser", dest="browser", action="store_false", help="do not open the page in the browser (the address is printed)")
    p.add_argument("--clean", action="store_true", help="remove old renders and exports of the studio's sessions (versions, notes and checks are kept) and exit")
    p.set_defaults(func=cmd_studio)

    p = sub.add_parser("soundfont", help="the SoundFont composed music is played with: fetch downloads GeneralUser GS into vidgen's cache, info shows it")
    p.add_argument("action", choices=["fetch", "info"], help="fetch: download it (once; checked against its SHA-256); info: path, size, hash, licence")
    project_arg(p)
    p.add_argument("--force", action="store_true", help="fetch: download it again even if the cached file is there")
    p.set_defaults(func=cmd_soundfont)

    p = sub.add_parser("font", help="fetch puts a font of Google Fonts and its licence in the project's fonts/ folder, for the whole video and its web pages")
    p.add_argument("action", choices=["fetch"], help="fetch: download the font's files (OFL, Apache or Ubuntu licence)")
    p.add_argument("family", metavar="FAMILY", help='the family\'s name at fonts.google.com, in quotes when it has spaces: "Titan One"')
    project_arg(p)
    p.add_argument("--weight", type=int, action="append", default=[], metavar="N",
                   help="a weight the font must have, e.g. 900 (repeatable; default: 400 and 700, or the nearest there is; a variable font is one file for all)")
    p.add_argument("--italic", action="store_true", help="the italic files too")
    p.add_argument("--force", action="store_true", help="replace files of the same name in fonts/ that differ")
    p.set_defaults(func=cmd_font)

    p = sub.add_parser("cache", help="vidgen's cache folder: info shows what it holds (the baked maps of web pages, with their limit), clear removes the baked maps and the ground heights of flights")
    p.add_argument("action", nargs="?", choices=["info", "clear"], default="info",
                   help="info (the default): the cache folder, the baked maps' count, size and limit, the other folders; clear: remove the baked maps")
    p.set_defaults(func=cmd_cache)

    p = sub.add_parser("tts", help="generate narration audio (ElevenLabs, or OpenRouter with voice.provider: openrouter)")
    project_arg(p)
    p.add_argument("--force", action="store_true", help="regenerate even if up to date or your own recording")
    p.add_argument("--dry-run", action="store_true", help="only list what would be generated (OpenRouter: with its estimated cost)")
    p.add_argument("--beat", action="append", default=[], metavar="ID", help="only this beat, also when you recorded it (repeatable)")
    p.add_argument("--voice", action="append", default=[], metavar="NAME", help="only the beats of this voice (a voices: name or default; repeatable)")
    variant_arg(p, "apply a named variant (may have its own voice)")
    p.add_argument("--max-chars", type=_character_limit, metavar="N", help="refuse a run that would bill more characters than N, before anything is sent "
                   "(0: only free work; with --all-languages: all together; default: narration.max_paid_chars)")
    all_languages_arg(p)
    p.set_defaults(func=cmd_tts)

    p = sub.add_parser("narration", help="import puts your own recordings (one file per beat, named by beat id, or one long reading to cut) in the audio folder, where `vidgen tts` leaves them alone")
    p.add_argument("action", choices=["import"], help="import: copy or convert the recordings; a replaced one is kept")
    p.add_argument("path", help="a folder with files such as intro_b1.wav (mp3, wav, m4a, flac, ogg), one such file, or a reading of several beats, which is transcribed (stt:) and cut")
    project_arg(p)
    p.add_argument("--beat", action="append", default=[], metavar="ID", help="only this beat (repeatable); in a reading: its last complete take, also out of order")
    variant_arg(p, "apply a named variant (its audio folder)")
    p.add_argument("--dry-run", action="store_true", help="check every file and say what would be imported; write no audio (the transcript of a reading is kept in build/)")
    p.set_defaults(func=cmd_narration)

    p = sub.add_parser("script", help="the whole narration on one page (speaker, words, seconds, recorded or not, text), to approve the words before `vidgen tts` or to read them aloud")
    project_arg(p)
    variant_arg(p, "apply a named variant (its texts, voices and audio folder)")
    p.add_argument("--format", choices=["md", "txt"], help="md (Markdown, the default) or txt (plain text, the default for an --output ending in .txt)")
    p.add_argument("--output", "-o", metavar="FILE", help="write the page here, a .md or .txt file, instead of printing it; never replaces a file the project uses")
    edited = p.add_mutually_exclusive_group()
    edited.add_argument("--compare", metavar="FILE", help="read an edited page (Markdown or plain text) back and list the beats it changes and the characters to voice again; writes nothing")
    edited.add_argument("--apply", metavar="FILE", help="write the texts changed on an edited page into the project's YAML (only those `text:` values) and list those it cannot write (exit code 1)")
    p.add_argument("--beat", action="append", default=[], metavar="ID", help="with --apply: write only this beat (repeatable), also when its text changed in the project too")
    p.set_defaults(func=cmd_script)

    p = sub.add_parser("timings", help="where every scene, beat and spoken word of the film is, in seconds, before anything is rendered: for scripts that time pictures and sounds by the voice")
    project_arg(p)
    variant_arg(p)
    p.add_argument("--preview", action="store_true", help="at the preview's frame rate (beats start on whole frames)")
    p.add_argument("--output", "-o", metavar="FILE", help="write the times, words included, to this .json file instead of printing a table; never replaces another file the project uses")
    p.set_defaults(func=cmd_timings)

    p = sub.add_parser("readback", help="transcribe the narration (speech to text) and compare it with the beat texts: misheard, missing or extra words, unclear words and pauses")
    project_arg(p)
    variant_arg(p, "apply a named variant (its audio folder and language)")
    p.add_argument("--beat", action="append", default=[], metavar="ID", help="only this beat (repeatable)")
    p.add_argument("--max-wer", type=float, metavar="RATE", help="flag beats whose word error rate is above this, 0-1 (default: lint.rules.readback.max_wer, 0.1)")
    p.add_argument("--force", action="store_true", help="transcribe again even when a cached transcript exists")
    p.set_defaults(func=cmd_readback)

    p = sub.add_parser("imagegen", help="generate the pictures of generate: params that are missing (assets/generated/)")
    project_arg(p)
    p.add_argument("--dry-run", action="store_true", help="only list what would be generated, with an estimated cost (no API key needed)")
    p.add_argument("--force", action="store_true", help="generate again even when the picture exists")
    p.add_argument("--scene", action="append", default=[], metavar="ID", help="only this scene's pictures (repeatable)")
    variant_arg(p, "apply a named variant (its format, prompts and imagegen settings)")
    p.set_defaults(func=cmd_imagegen)

    p = sub.add_parser(
        "generate",
        help="generated video shots through OpenRouter's video API: models lists the video models; plan lists the shots with their inputs "
        "and cost; sheets makes the reference sheets; inputs cuts the shots' inputs; run makes the clips (a dry run unless --pay); status, "
        "takes and pick show and choose the takes the film shows; move-takes puts takes back on their shots after beats changed; subjects makes the subjects' sheet panels with the image model on the ComfyUI server; ledger shows the spending and budget; host-test checks the Cloudflare "
        "quick tunnel that shares audio / video inputs (free); frames paints shots' starting pictures from their 3D scene and reference "
        "pictures (a dry run unless --pay)",
    )
    p.add_argument(
        "action", choices=["models", "plan", "sheets", "subjects", "inputs", "frames", "run", "status", "takes", "pick", "move-takes", "ledger", "resolve", "host-test"],
        help="models: OpenRouter's video models with durations, resolutions, aspect ratios, frame images and estimated prices "
        "(public list, no key; cached, works offline from the cache); plan: every generated shot with its inputs, length, estimated cost "
        "and what the budget has left (a dry run); sheets: the reference sheets' pictures (a dry run; --pay makes them); subjects: make the "
        "subjects' sheet panels (sheets/<subject>/<view>.png) that are missing or out of date, all in one batch with the image model on "
        "the ComfyUI server, which is unloaded once after the last (free), and write each subject's contact.png to look at; "
        "--approve NAME / --approve-all / --reject NAME [--view VIEW] approve its panels or take that back (no GPU); inputs: cut each "
        "shot's voice (and with --guide its draft render) into build/videogen/ and draw first_frame: drawn starting pictures (starts/<shot>/<seed>.png, the image model on the ComfyUI server); frames: paint each shot's starting picture from its paint_first_frame: (a dry run; --pay paints, within the budget, into assets/frames/; a shot uses it with first_frame: painted); run: generate the ready shots (a dry run; --pay pays, within "
        "the budget, stopping at the first failure, never retrying; with videogen.host: quick_tunnel each shot's voice / guide is shared "
        "through its own quick tunnel while its job runs) and keep each clip as a take with QA and a contact sheet; status: each "
        "shot's takes and the one shown, the credit line; takes: every take with its QA findings and contact sheet; pick: choose a shot's "
        "take (--shot ID --take N | none | auto); move-takes: after a beat was inserted, deleted or renamed, move the takes and picks to the "
        "shots they were made for (free; status shows them first; a take another config uses is copied); ledger: the project's paid jobs, what they cost and what the budget has left; resolve: "
        "say what happened to a submit whose outcome is unknown (--intent ID and --not-charged, --job JOB_ID or --charged [--cost USD]); host-test: "
        "share one tiny generated text file through a Cloudflare quick tunnel, fetch it back through the public address and close "
        "(free: needs cloudflared, sends nothing to OpenRouter)",
    )
    project_arg(p)
    p.add_argument("--refresh", action="store_true", help="models: fetch the list again even when the cached copy is recent")
    variant_arg(p, "plan, sheets, inputs, frames, run, status, takes, pick, move-takes: apply a named variant")
    p.add_argument("--shot", action="append", metavar="ID", help="plan, inputs, frames, run, takes: only this shot or beat (repeatable); pick: the shot")
    p.add_argument("--sheet", action="append", metavar="NAME", help="sheets: only this character's sheet, or style (repeatable)")
    p.add_argument("--subject", action="append", metavar="NAME", help="subjects: only this subject's panels (repeatable)")
    p.add_argument("--force", action="store_true", help="subjects: make the panels again even when they are current")
    p.add_argument("--approve", action="append", metavar="NAME", help="subjects: approve this subject's panels after looking at its contact.png (repeatable; nothing is made)")
    p.add_argument("--approve-all", action="store_true", help="subjects: approve every subject's panels (nothing is made)")
    p.add_argument("--reject", action="append", metavar="NAME", help="subjects: take back the approval of this subject's panels (repeatable; --force makes them again)")
    p.add_argument("--view", metavar="VIEW", help="subjects --approve NAME / --reject NAME: only this view of the subject")
    p.add_argument("--pay", action="store_true", help="run, sheets, frames: pay for the clips / pictures (needs a budget); without it a dry run")
    p.add_argument("--budget", type=float, metavar="USD", help="plan, run: a lower cap than videogen.budget_usd for this run")
    p.add_argument("--seed", type=int, action="append", metavar="N", help="run (with --shot): this seed instead of the shots' seed: (repeatable: one take per seed, made one after the other in this run; "
                   "every seed applies to every --shot, and a seed whose request already has a take is skipped, free); "
                   "inputs (with --shot): draw a first_frame: drawn shot's starting picture with this seed (repeatable: pictures to compare; "
                   "every seed is drawn for every --shot, in one model load)")
    p.add_argument("--take", metavar="N", help="pick: the take number to show, none (vidgen's own picture) or auto (the newest take without QA errors)")
    p.add_argument("--intent", metavar="ID", help="resolve: the unresolved submit (`vidgen generate ledger` lists them)")
    p.add_argument("--not-charged", action="store_true", help="resolve: the provider did not charge it; the next run may pay for the request")
    p.add_argument("--charged", action="store_true", help="resolve: it was charged but there is no job to fetch; the next run may pay again, knowingly")
    p.add_argument("--cost", type=float, metavar="USD", help="resolve --charged: what was charged (default: its estimate)")
    p.add_argument("--job", metavar="JOB_ID", help="resolve: the job this submit became; the next run polls and downloads it, free")
    p.add_argument("--keep", type=float, metavar="SECONDS", help="host-test: keep the tunnel open this long after the check (the address is printed to try in a browser)")
    p.add_argument("--guide", action="store_true", help="inputs: also render the beats of shots with a guide: (true, or depth / outline / mask on a 3d scene) or first_frame: render (a draft render of their scenes)")
    via_arg(p)
    p.set_defaults(func=cmd_generate)

    p = sub.add_parser("split-sheet", help="cut a style sheet picture into named panels (PNG), by columns and rows or by explicit boxes")
    p.add_argument("picture", help="the sheet picture (png, jpg, webp)")
    p.add_argument("--columns", type=int, metavar="N", help="columns of equal panels, left to right")
    p.add_argument("--rows", type=int, metavar="N", help="rows of equal panels, top to bottom (default 1)")
    p.add_argument("--gap", type=int, default=0, metavar="PX", help="pixels between panels (with --columns / --rows)")
    p.add_argument("--box", action="append", metavar="X,Y,W,H", help="a panel in pixels, in reading order (repeatable; instead of --columns / --rows)")
    p.add_argument("--names", metavar="A,B,C", help="file names of the panels, in order (default panel1, panel2, ...)")
    p.add_argument("--scale", type=float, default=1.0, metavar="N", help="scale each panel by this factor with Lanczos resampling (default 1)")
    p.add_argument("--out", metavar="DIR", help="folder for the panels (default <sheet name>_panels beside the picture)")
    p.add_argument("--force", action="store_true", help="replace panel files that exist (never the sheet picture itself)")
    json_arg(p)
    p.set_defaults(func=cmd_split_sheet)

    p = sub.add_parser("translate-template", help="write or update a variant's translation file (every text to translate)")
    project_arg(p)
    variant_arg(p, "the variant to translate (its translations: file, else translations/NAME.yaml); a new NAME needs --lang")
    p.add_argument("--lang", "--language", dest="lang", metavar="TAG", help="language of the translation (BCP-47, e.g. pt-BR; default: the variant's language); without --variant: the variant in that language, or a new one (prints the entry to add to the config)")
    p.add_argument("--output", "-o", metavar="FILE", help="write here instead of the variant's translations: file")
    p.set_defaults(func=cmd_translate_template)

    p = sub.add_parser("render", help="render the video")
    project_arg(p)
    quality = p.add_mutually_exclusive_group()
    quality.add_argument("--preview", action="store_true", help="fast low-resolution render")
    quality.add_argument(
        "--draft", action="store_true",
        help="fastest look at the whole video, for timing and staging: 240p at ~8 fps at the video's shape (draft: in the config sets "
             "another size); a web scene's page is drawn that small (2 to 3 times faster than --preview), a cartoon has no "
             "idle / wind / shadows / particles / light grade (build/draft, ..._draft.mp4)",
    )
    p.add_argument(
        "--scene", action="append", default=[], metavar="ID",
        help="render only this scene (repeatable) and join the video again from it and the other scenes' existing renders, "
             "as they are; a scene with no render at this quality and variant yet is rendered too (a line says which)",
    )
    p.add_argument(
        "--only", action="append", default=[], metavar="ID",
        help="make a video of this scene alone (repeatable: of these scenes, in the film's order), with sound and captions, in "
             "exports/<output>_only_<id>-<id>.mp4: only these scenes are rendered, where they changed, and the film is left as it is",
    )
    variant_arg(p, repeatable=True)
    p.add_argument("--no-audio", action="store_true", help="render without narration audio")
    p.add_argument(
        "--audio-only", action="store_true",
        help="write only the sound, <output>.wav (narration, voices, music, effects; timed by pacing:), rendering no scene; also audio_only: true",
    )
    p.add_argument("--keep-going", action="store_true", help="continue after a scene fails")
    jobs_arg(p)
    p.add_argument("--frames", action="store_true", help="also save a PNG still at the end of each beat (build/.../frames/)")
    p.add_argument(
        "--frames-per-beat", type=int, metavar="N", help="save N evenly spaced stills per beat, the last at its end (implies --frames)"
    )
    p.add_argument("--force", action="store_true", help="render every scene again, even those whose render is current (with --scene: only those scenes)")
    p.add_argument(
        "--dry-run", action="store_true",
        help="render nothing: say which scenes these options would render, why, and roughly how long each takes",
    )
    p.add_argument(
        "--guide-passes", nargs="?", const="all", metavar="LIST",
        help="also draw guide passes of every 3d scene, beside its 3D clip (build/.../three_d/<scene>.<pass>.mkv): depth (near white, "
        "far dark), outline (white edges on black, like a line drawing), mask (each object one flat colour; table <scene>.mask-colors.json); "
        "alone: all three, else a comma list such as depth,mask; also guide_passes: in a 3d scene",
    )
    p.add_argument(
        "--max-scenes", type=int, metavar="N",
        help="render at most N scenes in this run, then stop without joining if more are left (run again to go on, or with "
        "--force or --scene run the command it prints; finished scenes are kept): a long project in steps",
    )
    p.add_argument(
        "--intermediate", choices=["lossless", "compact"],
        help="how web and 3d scenes keep their drawn frames until the scene plays them (build/.../web/, three_d/): lossless (FFV1, "
        "the default; about 26 MB a second at 720p for a detailed WebGL page) or compact (H.264 4:4:4 CRF 12 with a lossless alpha "
        "stream, about 4.6 times smaller, one more lossy step); also render.intermediate:",
    )
    p.add_argument(
        "--clean-intermediates", action="store_true",
        help="delete a web or 3d scene's frames clip once the scene is rendered, and every scene's after the join (the scene clips "
        "stay; a scene rendered again later draws its frames again); also render.keep_intermediates: false",
    )
    output_dir_arg(p)
    all_languages_arg(p)
    p.set_defaults(func=cmd_render)

    p = sub.add_parser(
        "audio",
        help="audio file tools: check measures an audio file (or a project's audio-only render) and checks it against the loudness presets "
        "(podcast, audiobook / ACX, broadcast / EBU R128, drama: an audio drama's loudness range and dialogue, custom)",
    )
    p.add_argument("action", choices=["check"], help="check: loudness, true and sample peak, RMS, noise floor, room tone head and tail, pass / fail per preset; mono compatibility of a stereo file")
    p.add_argument("target", nargs="?", default=".", help="an audio file (wav, mp3, m4a, ogg...), or a project dir or config file: its rendered audio (default: .)")
    p.add_argument(
        "--preset", choices=["podcast", "audiobook", "broadcast", "drama", "custom"],
        help="check against this preset only (exit code 1 if it fails); default: the project's audio_output.loudness, else every preset",
    )
    p.add_argument("--lufs", type=float, metavar="LUFS", help="the custom preset's loudness (default: audio.target_lufs, -16)")
    p.add_argument("--true-peak", type=float, metavar="DBTP", help="the custom preset's highest true peak (default: audio.true_peak, -1.5)")
    p.add_argument(
        "--mono", action="store_true",
        help="exit code 1 also when a stereo file does not fold to mono well (its mono compatibility line: channel correlation, mono fold loss)",
    )
    variant_arg(p, "a project's variant (its rendered file)")
    quality = p.add_mutually_exclusive_group()
    quality.add_argument("--preview", action="store_true", help="a project's preview render")
    quality.add_argument("--draft", action="store_true", help="a project's draft render")
    output_dir_arg(p)
    p.set_defaults(func=cmd_audio)

    p = sub.add_parser(
        "motion",
        help="motion check: watch a rendered video (a file or a project's render) at low resolution for blank or black frames, "
        "one-frame flashes, flicker, popping, strobing, flashing that can trigger seizures (more than three flashes in a second over a "
        "quarter of the frame), frozen stretches and jumps at cuts, and in dark (space) pictures for "
        "over-exposed discs, shimmering stars, banding and empty frames; a contact strip PNG per finding, and the most flashes in any second",
    )
    p.add_argument("action", choices=["check"], help="check: decode the video at 160 px wide and report each fault with its time, frame, scene and severity")
    p.add_argument("target", nargs="?", default=".", help="a video file (mp4, mov, webm...), or a project dir or config file: its rendered video, "
                   "else its rendered scene clips (default: .)")
    p.add_argument("--source", choices=["auto", "video", "scenes"], default="auto",
                   help="a project's rendered video, or its scene clips in build/ (auto: the video if rendered, else the clips; nothing is rendered)")
    variant_arg(p, "a project's variant (its render)")
    quality = p.add_mutually_exclusive_group()
    quality.add_argument("--preview", action="store_true", help="a project's preview render")
    quality.add_argument("--draft", action="store_true", help="a project's draft render")
    output_dir_arg(p)
    p.add_argument("--out", metavar="DIR", help="folder for the contact strips (default: build/<quality>/motion in a project, <video>_motion here for a file)")
    p.add_argument("--no-strips", action="store_true", help="only the report, no contact strips")
    p.add_argument("--threshold", action="append", default=[], metavar="NAME=VALUE",
                   help="change a threshold, e.g. flash=0.12 or frozen_seconds=3 (repeatable; docs/CONFIG.md lists them)")
    p.add_argument("--subject", action="append", default=[], metavar="SCENE",
                   help="a scene where a subject (planet, craft...) should stay in view: dark stretches with only stars or black are "
                   "reported as 'lost' (repeatable; all = the whole video)")
    p.add_argument("--loop", action="store_true", help="the video repeats: also look for flashing across the join of its end and its start, "
                   "and for a jump there (loop_jump: a warning)")
    p.add_argument("--fail-on", choices=["error", "warning", "info", "never"], default="error", help="lowest severity that makes the exit code 1 (default: error)")
    p.set_defaults(func=cmd_motion)

    p = sub.add_parser(
        "at", help="what is on screen at a time of the rendered film: the scene, the beat, their lines in the config, the word being said, and the picture (exports/at/)",
        usage="%(prog)s [PROJECT] TIME [TIME ...] [--around SECONDS [--count N]] [--preview] [--variant NAME] [--output-dir DIR] [--json]",
    )
    p.late_positionals = "times"   # `vidgen at . --preview 0:01`
    p.add_argument("times", nargs="+", metavar="TIME", help="seconds, M:SS or H:MM:SS (83.5, 1:23.5); an argument of another form is the project (default: .)")
    p.add_argument("--around", type=float, metavar="SECONDS", help="also a sheet (PNG) of the frames from this long before to this long after each time, at most 30")
    p.add_argument("--count", type=int, metavar="N", help="with --around: frames on the sheet, 3 to 25, odd (default: 9)")
    variant_arg(p)
    p.add_argument("--preview", action="store_true", help="the preview render")
    output_dir_arg(p)
    p.set_defaults(func=cmd_at)

    p = sub.add_parser("storyboard", help="contact sheets (PNG) of the video's frames, for review")
    project_arg(p)
    p.add_argument("--scene", action="append", default=[], metavar="ID", help="only this scene's sheet (repeatable)")
    p.add_argument("--per-beat", type=int, default=1, metavar="N", help="stills per beat, the last at its end (default: 1)")
    variant_arg(p, repeatable=True)
    quality = p.add_mutually_exclusive_group()
    quality.add_argument("--preview", action="store_true", help="use the preview format (the default)")
    quality.add_argument("--final", action="store_true", help="use the final format (slower)")
    p.add_argument("--width", type=int, default=DEFAULT_SHEET_WIDTH, metavar="PX", help=f"sheet width in pixels (default: {DEFAULT_SHEET_WIDTH})")
    jobs_arg(p)
    p.add_argument("--force", action="store_true", help="render the scenes again even if their stills are current")
    p.add_argument("--changes", action="store_true", help="list only before/after sheets of the stills that differ from the last storyboard")
    p.set_defaults(func=cmd_storyboard)

    p = sub.add_parser("animatic", help="the storyboard's stills timed to the narration, with audio and captions, as an MP4 (no Manim when the stills are current)")
    project_arg(p)
    variant_arg(p)
    p.add_argument("--no-audio", action="store_true", help="a silent animatic (no narration, effects or music)")
    p.add_argument(
        "--captions", action=argparse.BooleanOptionalAction, default=None,
        help="draw the subtitles onto the stills (default: on, unless the video burns in a captions overlay)",
    )
    jobs_arg(p, when=" when stills are missing")
    output_dir_arg(p)
    p.set_defaults(func=cmd_animatic)

    p = sub.add_parser("thumbnail", help="write the video's thumbnail (<output>_thumbnail.png) from the thumbnail: config or a scene's frame")
    project_arg(p)
    variant_arg(p, repeatable=True)
    p.add_argument("--preview", action="store_true", help="take frames from the preview render (fast; ..._preview_thumbnail.png)")
    p.add_argument("--scene", metavar="ID", help="a frame of this scene instead of the configured thumbnail")
    p.add_argument("--beat", metavar="ID|N", help="with --scene: the beat (its id or number from 1; default: the last)")
    p.add_argument("--at", type=float, metavar="SECONDS", help="with --scene: seconds into the beat (or the scene); default: the beat's end")
    p.add_argument("--no-overlays", action="store_true", help="with --scene: the frame without captions, watermark... (renders the scene again)")
    p.add_argument("--jpeg", action="store_true", help="also write <output>_thumbnail.jpg under 2 MB")
    jobs_arg(p, when=" when scenes must be rendered")
    output_dir_arg(p)
    p.set_defaults(func=cmd_thumbnail)

    p = sub.add_parser("publish", help="write the final video's upload texts (<output>_publish.txt: title, description, tags for YouTube) and check what is still missing; uploads nothing")
    project_arg(p)
    variant_arg(p)
    output_dir_arg(p)
    p.set_defaults(func=cmd_publish)

    p = sub.add_parser(
        "still", help="single frames (PNG) of a web scene's page at exact times, without rendering its clip; several in one browser, a contact sheet on request")
    project_arg(p)
    p.add_argument("--scene", metavar="ID", help="the web scene (type web or an extension type that subclasses Web)")
    p.add_argument("--at", dest="moments", action=_MomentAction, metavar="SECONDS",
                   help="a still at this time, seconds from the scene's start (repeatable; also 1,2.5,4): the frame the render shows then")
    p.add_argument("--frame", dest="moments", action=_MomentAction, metavar="N", help="a still of this frame number at the size's frame rate (repeatable; also 0,30,60)")
    p.add_argument("--count", type=int, metavar="N", help="N stills spread evenly over the scene")
    p.add_argument("--size", default="final", metavar="final|preview|draft|WxH",
                   help="the render the page is drawn for: the final format (default), the preview's, the draft's, or a frame of WIDTHxHEIGHT at the final frame rate")
    variant_arg(p)
    p.add_argument("--out", "-o", metavar="FILE|DIR", help="a .png file (one still) or a folder (default: <project>/exports/stills/; files <scene>_<seconds>s.png); never replaces a file the project uses")
    p.add_argument("--sheet", metavar="FILE", help="also write a contact sheet of the stills (PNG or JPEG), each labelled with its time and frame; never replaces a file the project uses")
    p.add_argument("--columns", type=int, metavar="N", help="with --sheet: stills per row (default: chosen from their number)")
    p.add_argument("--exact", action="store_true",
                   help="step the page through every frame before each still, as the render does (for a page that keeps state from frame to frame; slower)")
    p.add_argument("--transparent", action="store_true", help="keep the page's transparency (default: the page over the video's background colour)")
    p.add_argument("--data", action="append", default=[], type=_page_value, metavar="KEY=VALUE",
                   help="a value laid over the scene's data: for these stills (ctx.data), read as YAML: --data cover=true (repeatable)")
    json_arg(p)
    p.set_defaults(func=cmd_still)

    p = sub.add_parser("space-page", help="write the page a space scene draws as a web scene's script (extensions/<id>.js) to go on in code, "
                       "and print the web scene that replaces it")
    project_arg(p)
    p.add_argument("--scene", metavar="ID", help="the space scene")
    p.add_argument("--out", "-o", metavar="FILE", help="where the script goes, in the project folder (default: extensions/<scene>.js)")
    p.add_argument("--force", action="store_true", help="write over the file if it exists")
    p.set_defaults(func=cmd_space_page)

    p = sub.add_parser("parts", help="a labelled contact sheet (PNG) of the ready-made three.js parts (skies, bodies, structures, effects...) "
                       "with the line that uses each, so you can choose by looking; --list names them without drawing")
    p.add_argument("names", nargs="*", metavar="NAME", help="only these parts (a name or a pattern such as 'star-*'); one part gets one large tile")
    p.add_argument("--kind", metavar="KIND", help="only parts of this kind (sky, body, light, air, sea, cloud, land, craft, craft-part, phenomenon, camera, structure, effect, environment)")
    p.add_argument("--list", action="store_true", help="print the parts (name, what it is, the import and the line that uses it); nothing drawn")
    p.add_argument("--out", "-o", metavar="FILE", help="the sheet (.png or .jpg; default: parts_sheet.png here)")
    p.add_argument("--size", metavar="WxH", help="one tile's size (default 320x180; 960x540 for a single part)")
    p.add_argument("--columns", type=int, metavar="N", help="tiles per row (default: up to 5)")
    p.add_argument("--time-limit", type=float, default=300.0, metavar="SECONDS",
                   help="stop drawing after this long and write the sheet with the parts drawn so far (default 300)")
    p.set_defaults(func=cmd_parts)

    p = sub.add_parser("character", help="show a character of characters: (its look and colours); --png writes one still of it")
    p.add_argument("name", help="the character's name (from characters:)")
    project_arg(p)
    variant_arg(p)
    p.add_argument(
        "--png", nargs="?", const="", metavar="FILE",
        help="write a still of the character to FILE (default: <project>/exports/character_<name>.png); never replaces a file the project uses",
    )
    p.add_argument("--facing", choices=["right", "left", "front"], default="right", help="which way the character faces in the still: right, left or front (its front view; default: right)")
    p.set_defaults(func=cmd_character)

    p = sub.add_parser(
        "character-sheet", help="one PNG per character with every pose, expression and mouth shape (exports/character_sheet_<name>.png)"
    )
    p.add_argument("name", nargs="?", help="the character's name (from characters:; default: every character)")
    project_arg(p)
    p.add_argument("--all", action="store_true", help="every character; the one positional is then the project (vidgen character-sheet --all PROJECT)")
    variant_arg(p)
    p.add_argument("--output", metavar="FILE", help="with NAME: write the sheet to FILE, a .png file (default: <project>/exports/character_sheet_<name>.png); never replaces a file the project uses")
    p.set_defaults(func=cmd_character_sheet)

    p = sub.add_parser("direct", help="show the looks and reactions auto_direct adds to the stage scenes' beats; --print writes them as YAML")
    project_arg(p)
    p.add_argument("--print", action="store_true", help="write the added actions as YAML to paste into video.yaml and edit")
    p.add_argument("--scene", action="append", default=[], metavar="ID", help="only this scene (repeatable)")
    variant_arg(p)
    p.set_defaults(func=cmd_direct)

    p = sub.add_parser("slides", help="an HTML (or PDF) slide deck of the video's key frames, narration as speaker notes (exports/)")
    project_arg(p)
    p.add_argument("--format", choices=["html", "pdf"], default="html", help="an HTML deck (default) or a PDF")
    variant_arg(p, "apply a named variant (a language variant gives translated notes)")
    quality = p.add_mutually_exclusive_group()
    quality.add_argument("--preview", action="store_true", help="use the preview format (the default; fast)")
    quality.add_argument("--final", action="store_true", help="use the final format (sharp slides; renders at full size)")
    p.add_argument("--mode", choices=["beat", "scene"], default="beat", help="a slide per beat (default) or per scene (its last beat's end)")
    p.add_argument("--per-beat", type=int, default=1, metavar="N", help="with --mode beat: N slides per beat, the last at its end (default: 1)")
    p.add_argument("--overlays", action=argparse.BooleanOptionalAction, default=True, help="show the video's overlays (captions, watermark...) on the slides (default: yes)")
    p.add_argument("--no-dedupe", action="store_true", help="keep consecutive slides that look the same (default: merged, notes joined)")
    p.add_argument("--image-format", choices=["webp", "jpeg", "png"], help="picture format (default: webp for HTML, jpeg for PDF; a PDF takes jpeg or png)")
    p.add_argument("--quality", type=int, metavar="Q", help="webp / jpeg quality 1-100 (default: 80 for HTML, 85 for PDF)")
    p.add_argument("--max-width", type=int, metavar="PX", help="scale the pictures down to this width")
    p.add_argument("--audio", action="store_true", help="HTML: include the beats' MP3s: Play then narrates the deck")
    p.add_argument("--separate", action="store_true", help="HTML: write pictures and MP3s into <name>_files/ beside the page instead of embedding them")
    p.add_argument("--notes", action="store_true", help="PDF: a notes page per slide (picture, narration, page number) instead of full-page slides")
    p.add_argument("--title-page", action="store_true", help="PDF: start with a title page (the thumbnail if `vidgen thumbnail` made one, title, author, date)")
    p.add_argument("--paper", choices=["a4", "letter"], help="PDF: paper of the notes pages (default: a4)")
    p.add_argument(
        "--output", "-o", metavar="FILE",
        help="write here instead of exports/<output>[_<variant>][_preview]_slides.html (PDF: _slides.pdf, _notes.pdf with --notes); never replaces a file the project uses",
    )
    jobs_arg(p)
    p.add_argument("--force", action="store_true", help="render the scenes again even if their stills are current")
    output_dir_arg(p)
    p.set_defaults(func=cmd_slides)

    p = sub.add_parser("article", help="the film as a page to read: chapters and scene titles as headings, a picture per scene, the narration, the references (exports/)")
    project_arg(p)
    p.add_argument("--format", choices=["md", "html"], help="md (Markdown with the pictures in <name>_files/, the default) or html (one file with the pictures inside, the default for an --output ending in .html)")
    p.add_argument("--video-url", metavar="URL", help="where the film is online: the page links to it, and each heading to its time in a YouTube video (needs the up-to-date final render)")
    variant_arg(p, "apply a named variant (a language variant gives the page in that language)")
    quality = p.add_mutually_exclusive_group()
    quality.add_argument("--preview", action="store_true", help="pictures from the preview format (the default; fast)")
    quality.add_argument("--final", action="store_true", help="pictures from the final format (sharp; renders at full size)")
    p.add_argument("--output", "-o", metavar="FILE", help="write here instead of exports/<output>[_<variant>][_preview]_article.md (.html); never replaces a file the project uses")
    jobs_arg(p)
    p.add_argument("--force", action="store_true", help="render the scenes again even if their pictures are current")
    output_dir_arg(p)
    p.set_defaults(func=cmd_article)

    p = sub.add_parser("export", help="export a scene or part of the rendered video as a GIF or MP4 clip (exports/)")
    p.add_argument("kind", choices=["gif", "clip"], help="gif (palette GIF) or clip (MP4)")
    project_arg(p)
    p.add_argument("--scene", metavar="ID", help="this scene; --from / --to then count from its start")
    p.add_argument("--from", dest="from_", type=_time_value, metavar="TIME", help="start, in seconds or as M:SS (default: the scene's start, or 0)")
    p.add_argument("--to", type=_time_value, metavar="TIME", help="end (default: the scene's end, or the video's)")
    variant_arg(p)
    p.add_argument("--preview", action="store_true", help="export from the preview render")
    p.add_argument("--width", type=int, metavar="PX", help="width in pixels (GIF default: 480, 270 for 9:16; clip: the video's)")
    p.add_argument("--fps", type=float, metavar="F", help="frame rate (GIF default: 12; clip: the video's)")
    p.add_argument("--max-mb", type=float, metavar="MB", help="GIF: lower the frame rate, then the width, until the file is at most this big")
    p.add_argument("--with-audio", action="store_true", help="clip: keep the sound")
    p.add_argument("--output", "-o", metavar="FILE", help="write here (gif: a .gif file, clip: an .mp4 file) instead of exports/<output>_<scene>[_<from>-<to>s].gif|mp4; never replaces a file the project uses")
    output_dir_arg(p)
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("review", help="a page to watch the rendered video or its animatic in and pin notes to its beats (exports/); --notes reads the notes back")
    project_arg(p)
    p.add_argument("--notes", metavar="FILE", help="write no page: say which scene and beat each note of this file (saved by the page) is about, and whether its text changed")
    p.add_argument("--apply", action="store_true", help="with --notes: write the notes' new words into the project's YAML, only those text: values")
    variant_arg(p)
    source = p.add_mutually_exclusive_group()
    source.add_argument("--preview", action="store_true", help="the preview render (default: the final one; with --notes: the one the notes were made on)")
    source.add_argument("--animatic", action="store_true", help="make the animatic (as `vidgen animatic`; no voice or render needed first) and review that; its page can also change the words")
    jobs_arg(p, when=" for --animatic")
    p.add_argument("--embed", action="store_true", help="put the video into the page, one file to send, instead of linking to it")
    p.add_argument("--output", "-o", metavar="FILE", help="write here instead of exports/<output>[_<variant>][_preview|_animatic]_review.html")
    output_dir_arg(p)
    p.set_defaults(func=cmd_review, jobs=None)

    p = sub.add_parser("player", help="the rendered video as a page for its viewers, offline: chapters, a transcript to search, and a stop at each quiz to answer it (exports/)")
    project_arg(p)
    variant_arg(p)
    p.add_argument("--preview", action="store_true", help="the preview render (default: the final one)")
    p.add_argument("--embed", action="store_true", help="put the video into the page, one file to send, instead of linking to it")
    p.add_argument("--output", "-o", metavar="FILE", help="write here instead of exports/<output>[_<variant>][_preview]_player.html; never replaces a file the project uses")
    output_dir_arg(p)
    p.set_defaults(func=cmd_player)

    p = sub.add_parser("subtitles", help="a language variant's translated subtitles for the base video (SRT and WebVTT beside it)")
    project_arg(p)
    variant_arg(p, "the variant whose language and beat texts to use", required=True)
    p.add_argument("--preview", action="store_true", help="for the preview render")
    output_dir_arg(p)
    p.set_defaults(func=cmd_subtitles)

    p = sub.add_parser("dub-track", help="a language variant's narration with the base video's music and effects, as one audio file as long as that video")
    project_arg(p)
    variant_arg(p, "the variant whose language and recordings to use", required=True)
    p.add_argument("--max-speed", type=float, default=1.2, metavar="X", help="speed up a line that is too long for its beat at most this much, 1 to 2 (default: 1.2)")
    p.add_argument("--format", choices=("m4a", "mp3", "wav"), default="m4a", help="the audio format (default: m4a)")
    p.add_argument("--preview", action="store_true", help="for the preview render")
    output_dir_arg(p)
    p.set_defaults(func=cmd_dub_track)

    p = sub.add_parser("gallery", help="render every scene type's sample (16:9 and 9:16) into a Markdown gallery with stills, GIFs and YAML")
    p.add_argument("project", nargs="?", default=None, help="also show this project's own scene types, in its theme (default: the project in . if any)")
    p.add_argument("--output", "-o", default=str(Path("docs") / "gallery"), metavar="DIR", help="gallery folder (default: docs/gallery)")
    p.add_argument("--types", action="append", default=[], metavar="T,T", help="only these scene types or showcases (comma-separated, repeatable)")
    p.add_argument("--formats", default="16:9,9:16", metavar="F,F", help="formats to render: 16:9, 9:16 (default: both)")
    p.add_argument("--theme", metavar="PRESET", help="render in this theme preset (default: the project's theme, or the default one)")
    p.add_argument("--clips", action=argparse.BooleanOptionalAction, default=True, help="also write a GIF of each scene (default: yes)")
    jobs_arg(p, what="samples")
    p.add_argument("--force", action="store_true", help="render the samples again even if their stills are current")
    p.set_defaults(func=cmd_gallery)

    p = sub.add_parser("lint", help="check the layout of the video's stills (text off frame, too small, ...)")
    project_arg(p)
    p.add_argument("--scene", action="append", default=[], metavar="ID", help="only this scene (repeatable)")
    p.add_argument("--rule", action="append", default=[], metavar="NAME", help="only this rule (repeatable)")
    variant_arg(p, repeatable=True)
    quality = p.add_mutually_exclusive_group()
    quality.add_argument("--preview", action="store_true", help="use the preview format (the default)")
    quality.add_argument("--final", action="store_true", help="use the final format (slower)")
    p.add_argument(
        "--fail-on", choices=["error", "warning", "info", "never"], help="lowest severity that fails (default: lint.fail_on, error)"
    )
    jobs_arg(p)
    p.add_argument("--force", action="store_true", help="render the scenes again even if their stills are current")
    p.add_argument(
        "--readback", action="store_true",
        help="also run the unclear_speech rule: transcribe the narration (as `vidgen readback`, cached) and flag unclear words (slow)",
    )
    all_languages_arg(p)
    p.set_defaults(func=cmd_lint)

    p = sub.add_parser(
        "remote",
        help="run a vidgen command on a Colab session from the project folder: sync the changed files up, "
        "run it there, bring back its outputs (build/ stays on Colab)",
    )
    p.add_argument("session", help="the Colab session name (set up with tools/colab/setup_session.py NAME --vidgen-only)")
    p.add_argument("vidgen_args", nargs=argparse.REMAINDER, metavar="ARGS", help="the vidgen command and its arguments, e.g. render --preview")
    p.add_argument("--exclude", action="append", default=[], metavar="DIR",
                   help="a top folder of the project not to sync (repeatable; build, output, exports and media never are)")
    p.add_argument("--colab", default="colab", help="the colab CLI command (default: colab)")
    via_arg(p)
    p.set_defaults(func=cmd_remote)

    p = sub.add_parser("schema", help="print the JSON Schema of video.yaml")
    project_arg(p)
    which = p.add_mutually_exclusive_group()
    which.add_argument("--scene", metavar="TYPE", help="only the params schema of this scene type")
    which.add_argument("--all", action="store_true", help="the schema of one scene, with every type's params")
    p.set_defaults(func=cmd_schema)

    for name in JSON_COMMANDS:
        json_arg(sub.choices[name])
    return parser


class _LevelFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return f"{record.levelname.lower()}: {record.getMessage()}"


class _OncePerCommand(logging.Filter):
    """Drops a repeated message logged with ``extra={"once": True}``; a handler of a command has its own."""

    def __init__(self) -> None:
        super().__init__()
        self.shown: set[str] = set()

    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "once", False):
            return True
        message = record.getMessage()
        repeated = message in self.shown
        self.shown.add(message)
        return not repeated


class _CollectHandler(logging.Handler):
    """Collects log records as ``--json`` ``warnings`` entries."""

    def __init__(self, into: list[dict[str, Any]]) -> None:
        super().__init__(logging.WARNING)
        self.into = into

    def emit(self, record: logging.LogRecord) -> None:
        self.into.append(jsonout.warning(record.getMessage()))


@contextmanager
def _cli_logging(collect: list[dict[str, Any]] | None = None) -> Iterator[None]:
    """Print vidgen's log warnings as ``warning: <message>`` on stderr while a command runs
    (and, if ``collect`` is given, also append them to it as JSON ``warnings`` entries)."""
    logger = logging.getLogger("vidgen")
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_LevelFormatter())
    handlers: list[logging.Handler] = [handler] if collect is None else [handler, _CollectHandler(collect)]
    saved = (logger.level, logger.propagate)
    for h in handlers:
        h.addFilter(_OncePerCommand())
        logger.addHandler(h)
    logger.setLevel(logging.WARNING)
    logger.propagate = False
    try:
        yield
    finally:
        for h in handlers:
            logger.removeHandler(h)
        logger.setLevel(saved[0])
        logger.propagate = saved[1]


def _character_limit(text: str) -> int:
    """A ``--max-chars`` value: a whole number from 0."""
    try:
        limit = int(text)
    except ValueError:
        limit = -1
    if limit < 0:
        raise argparse.ArgumentTypeError(f"invalid value: {text!r} (a whole number, 0 or more)")
    return limit


def _jobs_value(text: str) -> int | str:
    """A ``--jobs`` value: a whole number (checked by the command) or ``auto``."""
    if text == AUTO_JOBS:
        return AUTO_JOBS
    try:
        return int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid value: {text!r} (a whole number, or {AUTO_JOBS})") from None


def _resolve_auto_jobs(args: argparse.Namespace) -> JobsChoice | None:
    """Replace ``--jobs auto`` by the number :func:`choose_jobs` picks and print the choice and
    its reason; ``None`` when the command has no ``--jobs`` or was given a number."""
    if getattr(args, "jobs", None) != AUTO_JOBS:
        return None
    choice = choose_jobs()
    args.jobs = choice.jobs
    print(f"jobs: {choice.jobs} (auto: {choice.reason})", flush=True)
    return choice


def _print_json(doc: dict[str, Any]) -> None:
    print(jsonout.dumps(doc), flush=True)


def _usage_error(exc: UsageError, argv: Sequence[str], json_mode: bool) -> int:
    """Report a command-line error like argparse does, or as a JSON document; exit code 2."""
    if json_mode:
        command = next((a for a in argv if not a.startswith("-")), None)
        _print_json(jsonout.envelope(command, False, error=jsonout.error_json("usage", exc.message)))
    else:
        exc.parser.print_usage(sys.stderr)
        print(f"{exc.parser.prog}: error: {exc.message}", file=sys.stderr)
    return 2


#: Exit code of a command stopped with Ctrl+C (128 + SIGINT, as shells report it).
EXIT_INTERRUPTED = 130


def _run_json(func: Callable[[argparse.Namespace], CommandResult], args: argparse.Namespace) -> int:
    """Run a command with ``--json``: everything it prints goes to stderr, then its document (or
    the error document) is printed on stdout; exit code 0 if ``ok``, 130 after Ctrl+C, else 1."""
    warnings: list[dict[str, Any]] = []
    failure_code = 1
    jobs: JobsChoice | None = None
    try:
        with _cli_logging(warnings), redirect_stdout(sys.stderr):
            jobs = _resolve_auto_jobs(args)
            doc = func(args)
    except (VidgenError, KeyboardInterrupt) as exc:
        error = exc if isinstance(exc, VidgenError) else Interrupted()
        doc = jsonout.error_document(args.command, error)
        if isinstance(error, Interrupted):
            failure_code = EXIT_INTERRUPTED
    except BrokenPipeError:
        raise
    except Exception as exc:  # noqa: BLE001 - an agent needs a JSON answer even for a bug
        details = {"traceback": traceback.format_exc()}
        internal = jsonout.error_json("internal", f"{type(exc).__name__}: {exc}", details=details)
        doc = jsonout.envelope(args.command, False, error=internal)
    assert isinstance(doc, dict)
    doc["warnings"] = warnings + doc["warnings"]
    if jobs is not None:
        doc["jobs"] = jobs.to_json()
    _print_json(doc)
    return 0 if doc["ok"] else failure_code


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI; returns the process exit code."""
    for stream in (sys.stdout, sys.stderr):
        # A Windows console redirected to a file/pipe uses a legacy code page (cp1252...):
        # never crash on a character it cannot show (titles, paths, tracebacks).
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        try:
            args = build_parser().parse_args(argv)
        except UsageError as exc:
            return _usage_error(exc, argv, "--json" in argv)
        if getattr(args, "json", False):
            return _run_json(args.func, args)
        try:
            with _cli_logging():
                _resolve_auto_jobs(args)
                result = args.func(args)
        except VidgenError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_INTERRUPTED if isinstance(exc, Interrupted) else 1
        assert isinstance(result, int)
        return result
    except KeyboardInterrupt:
        print(f"error: {Interrupted()}", file=sys.stderr)
        return EXIT_INTERRUPTED
    except BrokenPipeError:  # output piped into e.g. `head` or `more`, which stopped reading
        try:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115 - silence the flush at exit
        except OSError:
            pass
        return 1
