"""``--json`` output of the CLI: stable documents for programs (and AI agents) driving vidgen.

Every document is one JSON object written to stdout, with the envelope

``{"version": SCHEMA_VERSION, "vidgen": "<package version>", "command": "<name>", "ok": bool,
"warnings": [{"scene", "message"}], ...command fields..., "error": {...}}``

``error`` is present only when ``ok`` is false: ``{"kind", "message", "problems", "details"}``.
The shapes are documented in docs/CONFIG.md ("JSON output"); a change that removes or renames
a key, or changes a value's type, bumps :data:`SCHEMA_VERSION` (new keys do not).
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from vidgen import __version__
from vidgen.errors import Problem, VidgenError
from vidgen.project import Project

if TYPE_CHECKING:
    from vidgen.article import ArticleResult
    from vidgen.animatic import AnimaticResult
    from vidgen.cartoon.directing import DirectedBeat
    from vidgen.dub_track import DubTrackResult
    from vidgen.export import ExportResult
    from vidgen.film_at import FilmLook
    from vidgen.font_fetch import FontFetch
    from vidgen.gallery import GalleryResult
    from vidgen.guide import GuideTopic
    from vidgen.icons import IconInfo
    from vidgen.imagegen import SceneImage
    from vidgen.imagegen.run import ImagegenPlan
    from vidgen.tts.run import TTSPlan
    from vidgen.deck import Deck
    from vidgen.plan import Plan
    from vidgen.plan_yaml import PlanResult
    from vidgen.player import PlayerPage
    from vidgen.publish import PublishResult
    from vidgen.random_cast import RandomCast
    from vidgen.review import CheckedNote, ReviewNotes, ReviewPage
    from vidgen.screenplay import ScreenplayProject
    from vidgen.story_draft import StoryDraft
    from vidgen.shorts_suggest import Suggestions, WriteResult
    from vidgen.slides import SlidesResult
    from vidgen.slides_pdf import PdfResult
    from vidgen.thumbnail import ThumbnailResult
    from vidgen.translated_subtitles import SubtitlesResult
    from vidgen.translation import TemplateResult
    from vidgen.render.only import OnlyResult
    from vidgen.render.pipeline import RenderResult, ScenePlan
    from vidgen.audio_only import AudioRenderResult
    from vidgen.lint import LintResult
    from vidgen.narration_apply import AppliedTexts
    from vidgen.narration_edit import PageComparison
    from vidgen.narration_import import NarrationImport
    from vidgen.narration_script import NarrationScript
    from vidgen.readback import ReadbackResult
    from vidgen.sheets import SheetStill
    from vidgen.storyboard import StoryboardResult
    from vidgen.storyboard_changes import StoryboardChanges
    from vidgen.web.still import StillResult
    from vidgen.cartoon.still import CharacterSheet

#: Version of the JSON document shapes (not of schu-video-generator).
SCHEMA_VERSION = 1

ErrorKind = Literal["usage", "error", "internal"]


def dumps(doc: Mapping[str, Any]) -> str:
    """Serialise a document: indented, ASCII-only (valid whatever the console's code page)."""
    return json.dumps(doc, indent=2, ensure_ascii=True)


def envelope(command: str | None, ok: bool, warnings: Iterable[Mapping[str, Any]] = (), **fields: Any) -> dict[str, Any]:
    """The common top of every document followed by ``fields``."""
    return {
        "version": SCHEMA_VERSION,
        "vidgen": __version__,
        "command": command,
        "ok": ok,
        "warnings": [dict(w) for w in warnings],
        **fields,
    }


def error_json(
    kind: ErrorKind, message: str, problems: Iterable[Problem] = (), details: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """``{"kind", "message", "problems", "details"}``.

    ``kind``: ``usage`` (bad command line, exit 2), ``error`` (a problem the user can fix: config,
    files, a failed scene..., exit 1) or ``internal`` (an unexpected exception, exit 1; ``details``
    has the ``traceback``).
    """
    return {
        "kind": kind,
        "message": message,
        "problems": [p.to_json() for p in problems],
        "details": dict(details or {}),
    }


def error_document(command: str | None, exc: VidgenError, warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The document for a command that failed with ``exc``."""
    return envelope(command, False, warnings, error=error_json("error", str(exc), exc.problems, exc.details))


def warning(message: str, scene: str | None = None) -> dict[str, Any]:
    """A ``warnings`` entry: ``{"scene": id or null, "message"}``."""
    return {"scene": scene, "message": message}


def _path(path: Path) -> str:
    return str(path.resolve())


# ----- validate ----------------------------------------------------------------------------------


def audio_json(project: Project) -> dict[str, Any]:
    """Narration audio of one audio folder: counts, orphaned MP3s and each beat's state."""
    from vidgen import tts

    statuses = tts.audio_status(project)
    counts = {state: sum(1 for s in statuses if s.state == state) for state in ("ok", "own", "stale", "missing")}
    return {
        "variant": project.variant,
        "dir": _path(project.audio_dir),
        **counts,
        "orphaned": [_path(p) for p in tts.orphaned_audio(project)],
        "beats": [{"scene": s.scene_id, "beat": s.beat_id, "state": s.state, "text_changed": s.text_changed} for s in statuses],
    }


def validate_document(
    project: Project | None,
    problems: list[Problem],
    variants: Mapping[str, Project | None],
    error: VidgenError | None,
    warnings: Iterable[Mapping[str, Any]] = (),
    *,
    images: Iterable[Mapping[str, Any]] = (),
    music: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """The ``vidgen validate --json`` document.

    ``project`` is ``None`` when the base config could not be loaded (then the summary fields
    are ``null``); ``variants`` maps every variant name to its loaded project (``None`` if it
    could not be loaded). ``error`` is the error to report when there are problems. ``images``:
    :func:`images_json` of the base config and of each variant whose pictures differ;
    ``music``: what each music cue plays (``vidgen.music.music_summary``).
    """
    ok = not problems and error is None
    summary: dict[str, Any] = {
        "project": None,
        "config_file": None,
        "included": [],
        "title": None,
        "language": None,
        "translations": None,
        "scenes": None,
        "beats": None,
        "estimated_duration": None,
        "planned_duration": None,
        "length": None,
        "variants": [],
        "audio": [],
        "pronunciation_defaults": None,
    }
    if project is not None:
        summary.update(
            project=_path(project.root),
            config_file=_path(project.config_file),
            included=[_path(path) for path in project.included_files],
            title=project.config.title,
            language=project.config.language,
            translations=translation_json(project),
            scenes=len(project.config.scenes),
            beats=sum(1 for _ in project.beats()),
            estimated_duration=round(project.estimated_duration(), 2),
            **length_json(project),
            pronunciation_defaults={beat_id: list(terms) for beat_id, terms in project.builtin_changes().items()},
            variants=[
                {
                    "name": name,
                    "loaded": variant is not None,
                    "estimated_duration": None if variant is None else round(variant.estimated_duration(), 2),
                    **({"planned_duration": None, "length": None} if variant is None else length_json(variant)),
                    "problems": sum(1 for p in problems if p.variant == name),
                    "language": None if variant is None else variant.config.language,
                    "translations": None if variant is None else translation_json(variant),
                }
                for name, variant in variants.items()
            ],
            audio=[
                audio_json(p)
                for p in [project, *variants.values()]
                if p is not None and (p.variant is None or p.has_own_audio)
            ],
        )
    summary["images"] = [dict(i) for i in images]
    summary["music"] = [dict(m) for m in music]
    doc = envelope("validate", ok, warnings, **summary, problems=[p.to_json() for p in problems])
    if error is not None:
        doc["error"] = error_json("error", str(error), problems, error.details)
    return doc


def length_json(project: Project) -> dict[str, Any]:
    """``planned_duration`` (seconds; ``null`` when an MP3 cannot be read) and ``length``, the
    planned length beside the limits of ``length:`` (``null`` without one): ``{target, min, max,
    planned, over}``, ``over`` above 0 over the maximum and below 0 under the minimum."""
    from vidgen.video_length import planned_length, seconds_over

    planned, limits = planned_length(project).seconds, project.config.length_limits
    seconds = None if planned is None else round(planned, 2)
    if limits is None:
        return {"planned_duration": seconds, "length": None}
    bounds = {key: None if value is None else round(value, 2) for key, value in limits._asdict().items()}
    over = None if planned is None else seconds_over(planned, limits)
    return {"planned_duration": seconds, "length": {**bounds, "planned": seconds, "over": over}}


def images_json(project: Project, images: Iterable[SceneImage]) -> dict[str, Any]:
    """The generated pictures of one config: ``{variant, generated, missing,
    pictures: [{key, scenes, path, exists, prompt}]}``, each distinct request once."""
    pictures: dict[str, dict[str, Any]] = {}
    for image in images:
        request = image.request
        entry = pictures.setdefault(
            request.key,
            {"key": request.key, "scenes": [], "path": _path(request.path), "exists": request.exists, "prompt": request.prompt},
        )
        if image.scene_id not in entry["scenes"]:
            entry["scenes"].append(image.scene_id)
    made = sum(1 for p in pictures.values() if p["exists"])
    return {"variant": project.variant, "generated": made, "missing": len(pictures) - made, "pictures": list(pictures.values())}


# ----- init / tts / imagegen ---------------------------------------------------------------------


def screenplay_document(
    project: Project, draft: ScreenplayProject, result: PlanResult, problems: list[Problem], warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen screenplay --json`` document: where the project went, its characters (which
    ones were generated, their voices), every scene with its beats and TODOs, the video's notes
    and the problems ``vidgen validate`` finds in it (``ok`` false when any)."""
    scenes = [
        {
            "id": scene["id"],
            "beats": len(scene.get("beats", [])),
            "characters": [c["name"] for c in scene["params"].get("characters", [])],
            "actions": sum(len(b.get("actions", [])) for b in scene.get("beats", [])),
            "todos": [*todos, *(t for beat in beat_todos for t in beat)],
        }
        for scene, todos, beat_todos in zip(draft.config["scenes"], draft.scene_todos, draft.beat_todos)
    ]
    return envelope(
        "screenplay",
        not problems,
        warnings,
        project=_path(result.root),
        config=_path(result.config),
        created=result.created,
        title=draft.config["title"],
        characters=[{"name": c.name, "voice": c.voice, "generated": c.name in draft.generated} for c in project.config.characters],
        scene_count=len(scenes),
        beat_count=sum(s["beats"] for s in scenes),
        estimated_duration=round(project.estimated_duration(), 2),
        todo_count=draft.todo_count,
        notes=list(draft.notes),
        scenes=scenes,
        problems=[p.to_json() for p in problems],
    )


def story_document(
    project: Project, draft: StoryDraft, result: PlanResult, report: Path, problems: list[Problem], warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen story draft --json`` document: where the project and its report went, the
    narration (person, narrator voice, music), the cast, each scene's place, light and characters,
    every line of dialogue with its speaker and confidence, and the problems ``vidgen validate``
    finds (``ok`` false when any). The report's text is included (``report_text``)."""
    story = draft.story
    return envelope(
        "story",
        not problems,
        warnings,
        project=_path(result.root),
        config=_path(result.config),
        report=_path(report),
        report_text=report.read_text(encoding="utf-8"),
        created=result.created,
        title=draft.config["title"],
        style=draft.options.style,
        format=draft.options.fmt,
        audio_only=draft.options.audio,
        first_person=story.first_person,
        narrator=draft.config["voice"]["voice"],
        music=draft.music[0],
        characters=[dict(row) for row in draft.cast],
        scenes=[
            {"id": s.id, "place": s.place, "light": s.light, "changes": s.changes, "weather": s.weather, "objects": s.objects, "characters": s.cast,
             "off_stage": s.off_stage, "source_line": s.source_line, "reason": s.reason}
            for s in draft.scenes
        ],
        dialogue=[
            {"scene": a.scene, "beat": a.beat, "speaker": a.speaker, "confidence": round(a.confidence, 2), "method": a.method, "text": a.text}
            for a in draft.attributions
        ],
        estimated_duration=round(project.estimated_duration(), 2),
        todo_count=draft.todo_count,
        problems=[p.to_json() for p in problems],
    )


def shorts_document(
    project: Project, found: Suggestions, written: WriteResult | None, problems: list[Problem], warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen shorts suggest --json`` document: the settings, each suggested Short (and the
    teaser) with its window, score parts, hook, scenes, beats, notes and variant, what was written
    and the problems ``vidgen validate`` finds after writing (``ok`` false when any)."""

    def entry(s: Any) -> dict[str, Any]:
        w = s.window
        return {
            "name": s.name, "rank": s.rank, "teaser": s.teaser, "start": round(w.start, 2), "end": round(w.end, 2),
            "seconds": round(w.seconds, 2), "score": w.score, "parts": dict(w.parts), "spoils_ending": w.spoils,
            "hook": w.hook, "hook_source": w.hook_source, "scenes": w.scenes, "beats": [b.id for b in w.beats],
            "first_line": w.beats[0].text, "last_line": w.beats[-1].text, "notes": list(w.notes), "variant": s.variant,
        }

    return envelope(
        "shorts",
        not problems,
        warnings,
        project=_path(project.root),
        config=_path(project.config_file),
        min_seconds=found.min_seconds,
        max_seconds=found.max_seconds,
        film_seconds=round(found.film_seconds, 2),
        timed_by=found.timed_by,
        candidates=found.candidates,
        shorts=[entry(s) for s in found.shorts],
        teaser=entry(found.teaser) if found.teaser is not None else None,
        written=None if written is None else {
            "file": _path(written.file), "file_changed": written.file_changed, "config_changed": written.config_changed,
            "backups": [_path(b) for b in written.backups],
        },
        problems=[p.to_json() for p in problems],
    )


def cast_document(
    path: Path, cast: RandomCast, seed: int, species: Sequence[str], provider: str, minimum: float, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen cast --json`` document: the include file written and each character with its
    voice kind, voice and look."""
    return envelope(
        "cast",
        True,
        warnings,
        path=_path(path),
        seed=seed,
        species=list(species),
        provider=provider,
        lowest_contrast=cast.lowest_contrast,
        min_contrast=minimum,
        characters=[
            {
                "name": c["name"], "voice_kind": cast.kinds[c["name"]], "voice": c["voice"],
                "provider_voice": cast.voices[c["voice"]].get("voice"), "look": c["look"], "colors": c["colors"],
            }
            for c in cast.characters
        ],
        notes=list(cast.notes),
    )


def init_document(target: Path, example: str, warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen init --json`` document: the new project's folder, config file and template."""
    return envelope("init", True, warnings, project=_path(target), config_file=_path(target / "video.yaml"), example=example)


def font_document(root: Path, fetched: FontFetch, warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen font fetch --json`` document: the family, its licence and each file in ``fonts/``."""
    return envelope(
        "font", True, warnings,
        project=_path(root), family=fetched.family, licence=fetched.licence.name, source=fetched.source, changed=fetched.is_changed,
        files=[
            {
                "path": _path(file.path), "state": file.state, "kind": "font" if file.font else "licence",
                "weight": list(file.font.weight) if file.font else None, "italic": file.font.italic if file.font else None,
            }
            for file in fetched.files
        ],
    )


def tts_document(
    project: Project, plan: TTSPlan, dry_run: bool, force: bool, elapsed: float, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen tts --json`` document (a dry run or a run): every beat to voice (``action``
    ``generate`` (with a ``source`` and 0 characters: an effect or emotion applied to stored speech) or
    ``copy`` of a stored recording, the ``reason`` it has no current audio, its voice, characters billed and the
    spoken text when pronunciation changed it (and the built-in entries that did), the copy kept of
    a replaced MP3 without a valid hash or not written by vidgen (``keeps``), provider, model and provider voice, Kokoro's
    ``lang`` / ``device``, estimated cost), the characters per voice, the estimated total with
    its basis (OpenRouter; Kokoro: 0, "free (local)"), notes and problems, the cost the provider reported in a run, the beats generated (none
    in a dry run), up to date and left alone as the author's own recordings, those renamed after their line moved, and the orphaned MP3s."""
    from vidgen.tts.cache import import_commands, orphaned_audio

    def engine(voice: Any) -> dict[str, Any]:
        if voice.provider == "kokoro":
            from vidgen.tts.kokoro import REPO_ID

            return {
                "provider": "kokoro", "model": REPO_ID, "provider_voice": voice.voice, "instructions": None,
                "speed": voice.speed, "lang": voice.lang, "device": voice.device,
            }
        routed = voice.provider == "openrouter"
        return {
            "provider": voice.provider,
            "model": voice.model if routed else voice.model_id,
            "provider_voice": voice.voice if routed else voice.voice_id,
            "instructions": voice.instructions if routed else None,
            "speed": voice.speed if routed else None,
            "lang": None,
            "device": None,
        }

    scenes = {beat.id: scene.id for scene, beat in project.beats()}
    beats = []
    for beat in plan.todo:
        source = plan.reuse.get(beat.id) or plan.dry.get(beat.id) or plan.received.get(beat.id)
        says = plan.say(beat)
        cost = plan.beat_cost(beat)
        beats.append(
            {
                "scene": scenes.get(beat.id),
                "beat": beat.id,
                "voice": plan.voice_of(beat),
                **engine(plan.engine(beat)),
                "action": "copy" if beat.id in plan.reuse else "generate",
                "reason": plan.reasons[beat.id],
                "characters": 0 if source is not None else len(says),
                "estimated_cost": None if cost is None else round(cost, 6),
                "says": says if says != beat.text else None,
                "builtin_pronunciation": list(plan.builtin.get(beat.id, ())),
                "source": None if source is None else _path(source),
                "keeps": _path(plan.keeps[beat.id]) if beat.id in plan.keeps else None,
            }
        )
    def voice_id(voice: Any) -> str | None:   # an ElevenLabs voice id only means something there
        return voice.voice_id if voice.provider == "elevenlabs" else None

    voices = {
        name: {"voice_id": voice_id(project.voice(name)), **engine(project.voice(name)), "beats": n, "characters": chars}
        for name, (n, chars) in plan.characters_by_voice().items()
    }
    total, unknown = plan.cost
    return envelope(
        "tts",
        True,
        warnings,
        project=_path(project.root),
        variant=project.variant,
        audio_dir=_path(plan.audio_dir),
        dry_run=dry_run,
        force=force,
        provider=project.voice().provider,
        characters=plan.characters,
        paid_characters=plan.paid_characters,
        estimated_cost=round(total, 6),
        unknown_cost=unknown,
        price_note=plan.price_note,
        prices={model: {"per_character": quote.cost, "basis": quote.basis} for model, quote in plan.rates.items()},
        notes=list(plan.notes),
        problems=list(plan.problems),
        charged=None if plan.charged is None else round(plan.charged, 6),
        voices=voices,
        beats=beats,
        generated=[] if dry_run else [b["beat"] for b in beats],
        up_to_date=list(plan.up_to_date),
        own=list(plan.own),
        moved=[{"beat": beat_id, "from": _path(source)} for beat_id, source in plan.moves.items()],
        unimported=[
            {"beat": beat_id, "file": _path(file), "command": import_commands(project, [file])[0]} for beat_id, file in plan.unimported.items()
        ],
        orphaned=[_path(p) for p in orphaned_audio(project)],
        elapsed=round(elapsed, 3),
    )


def narration_document(project: Project, source: Path, result: NarrationImport, dry_run: bool, elapsed: float) -> dict[str, Any]:
    """The ``vidgen narration --json`` document: the beats that got (or, in a dry run, would get)
    a recording, those whose audio already was the file, the files named like no beat, and where
    each beat was found in a reading (``ok`` false when one was not found)."""
    return envelope(
        "narration",
        not result.not_found,
        project=_path(project.root),
        variant=project.variant,
        audio_dir=_path(result.audio_dir),
        source=_path(source),
        dry_run=dry_run,
        recordings=[
            {
                "beat": r.beat_id,
                "file": _path(r.source),
                "seconds": round(r.seconds, 3),
                "cold_open_copy": r.is_copy,
                "keeps": None if r.keeps is None else _path(r.keeps),
            }
            for r in result.recordings
        ],
        unchanged=list(result.unchanged),
        unknown=[{"file": _path(path), "suggestion": suggestion} for path, suggestion in result.unknown.items()],
        cuts=[
            {
                "beat": found.beat_id,
                "state": found.state,
                "start": None if found.start is None else round(found.start, 3),
                "end": None if found.end is None else round(found.end, 3),
                "takes": found.takes,
                "error_rate": None if found.error_rate is None else round(found.error_rate, 4),
                "differences": list(found.differences),
                "notes": list(found.notes),
            }
            for found in result.cuts
        ],
        elapsed=round(elapsed, 3),
    )


def script_document(project: Project, script: NarrationScript, output: Path | None) -> dict[str, Any]:
    """The ``vidgen script --json`` document: the narration's words, seconds of speech and beats
    per audio state, then every scene with beats; ``output`` is the page written, if any."""
    return envelope(
        "script",
        True,
        project=_path(project.root),
        variant=script.variant,
        language=script.language,
        file=None if output is None else _path(output),
        words=script.words,
        seconds=round(script.seconds, 3),
        counts=script.counts,
        scenes=[
            {
                "scene": scene.id,
                "type": scene.type,
                "chapter": scene.chapter,
                "beats": [
                    {
                        "beat": beat.id,
                        "voice": beat.voice,
                        "speaker": beat.speaker,
                        "text": beat.text,
                        "spoken": beat.spoken,
                        "words": beat.words,
                        "seconds": round(beat.seconds, 3),
                        "seconds_from": "estimated" if beat.state == "missing" else "recorded",
                        "state": beat.state,
                        "text_changed": beat.text_changed,
                        "copy_of": beat.copy_of,
                    }
                    for beat in scene.beats
                ],
            }
            for scene in script.scenes if scene.beats
        ],
    )


def timings_document(project: Project, timings: Mapping[str, Any], preview: bool, output: Path | None) -> dict[str, Any]:
    """The ``vidgen timings --json`` document: the film's timings (:func:`vidgen.film_timings.film_timings`); ``output``
    is the file they were written to, if any."""
    return envelope("timings", True, project=_path(project.root), variant=project.variant, preview=preview,
                    file=None if output is None else _path(output), **timings)


def script_apply_document(project: Project, page: Path, comparison: PageComparison, applied: AppliedTexts) -> dict[str, Any]:
    """The ``vidgen script --apply FILE --json`` document: :func:`script_comparison_document` with the
    project as it was, then the beats written and not written (``ok`` false when there is one of those)."""
    return {
        **script_comparison_document(project, page, comparison),
        "ok": not applied.not_written,
        "action": "apply",
        **_applied_texts(applied),
    }


def _applied_texts(applied: AppliedTexts) -> dict[str, Any]:
    """The beats' texts written into the project's files and those not written."""
    return {
        "written": [{**dataclasses.asdict(text), "file": _path(text.file)} for text in applied.written],
        "files": [_path(file) for file in applied.files],
        "not_written": [{**dataclasses.asdict(text), "file": _path(text.file)} for text in applied.not_written],
        "tts_characters": applied.characters,
        "record_again": list(applied.record_again),
        "stale_translations": [{"variant": stale.variant, "file": _path(stale.file), "beats": list(stale.beats)} for stale in applied.stale],
    }


def script_comparison_document(project: Project, page: Path, comparison: PageComparison) -> dict[str, Any]:
    """The ``vidgen script --compare FILE --json`` document: every beat's text on the edited ``page``
    against the project's, the most characters to voice again, and the text of no beat."""
    return envelope(
        "script",
        True,
        action="compare",
        project=_path(project.root),
        variant=project.variant,
        file=_path(page),
        beats=[dataclasses.asdict(edit) for edit in comparison.beats],
        characters=comparison.characters,
        ignored=[dataclasses.asdict(ignored) for ignored in comparison.ignored],
    )


def imagegen_document(
    project: Project, plan: ImagegenPlan, dry_run: bool, force: bool, elapsed: float, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen imagegen --json`` document (a dry run or a run): every picture to generate
    with its scenes, prompt sent, provider, model, size (OpenRouter: aspect ratio and
    resolution), estimated cost and what it is based on, notes and problems (OpenRouter: options
    the model ignores or refuses), the total estimate, the cost the provider reported in a run,
    the kept reply a picture is stored from, the copy kept of the picture it replaced, the pictures generated (none in a dry run) and up to date, and the orphaned pictures."""
    total, unknown = plan.cost
    images = []
    for r in plan.todo:
        kept = plan.kept.get(r.key)
        quote = plan.quote(r)
        images.append(
            {
                "key": r.key,
                "scenes": list(plan.scenes[r.key]),
                "prompt": r.prompt,
                "sent_prompt": r.text,
                "provider": r.provider,
                "model": r.model,
                "size": r.size,
                "aspect_ratio": r.aspect_ratio,
                "resolution": r.resolution,
                "format": r.format,
                "quality": r.quality,
                "seed": r.seed,
                "estimated_cost": quote.cost if kept is None else 0.0,
                "price_basis": quote.basis if kept is None else "paid already",
                "kept_reply": _path(kept.path) if kept is not None else None,
                "kept_copy": _path(plan.kept_copies[r.key]) if r.key in plan.kept_copies else None,
                "notes": list(plan.notes.get(r.key, [])),
                "problems": list(plan.problems.get(r.key, [])),
                "path": _path(r.path),
            }
        )
    return envelope(
        "imagegen",
        True,
        warnings,
        project=_path(project.root),
        variant=project.variant,
        dry_run=dry_run,
        force=force,
        estimated_cost=round(total, 4),
        unknown_cost=unknown,
        price_note=plan.price_note,
        charged=None if plan.charged is None else round(plan.charged, 6),
        images=images,
        generated=[] if dry_run else [i["key"] for i in images],
        up_to_date=list(plan.up_to_date),
        orphaned=[_path(p) for p in plan.orphans],
        elapsed=round(elapsed, 3),
    )


# ----- list-scenes -------------------------------------------------------------------------------


def list_scenes_document(project: Project | None, warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen list-scenes --json`` document (call with the project's scene types active)."""
    from vidgen import registry
    from vidgen.describe import action_type_json, overlay_type_json, scene_type_json

    return envelope(
        "list-scenes",
        True,
        warnings,
        project=None if project is None else _path(project.root),
        scene_types=[scene_type_json(entry) for entry in registry.all()],
        actions=[action_type_json(entry) for entry in registry.all_actions()],
        overlays=[overlay_type_json(entry) for entry in registry.all_overlays()],
    )


#: What ``vidgen list-scenes --search`` says when no scene type matches.
NO_SCENE_TYPE_HINT = "no scene type matches every word; try fewer or other words, or --brief for all of them"


def brief_scenes_document(project: Project | None, search: str | None) -> dict[str, Any]:
    """The ``vidgen list-scenes --brief`` / ``--search`` JSON document: names and purposes only."""
    from vidgen.describe import brief_scene_types

    found = brief_scene_types(search)
    return envelope(
        "list-scenes",
        True,
        project=None if project is None else _path(project.root),
        search=search,
        scene_types=found,
        hint=None if found else NO_SCENE_TYPE_HINT,
    )


def scene_type_document(project: Project | None, name: str) -> dict[str, Any]:
    """The ``vidgen list-scenes --type NAME`` JSON document: that type's full entry and its YAML
    ``example``."""
    from vidgen import registry
    from vidgen.describe import scene_type_json
    from vidgen.gallery import scene_type_example

    entry = {**scene_type_json(registry.get(name)), "example": scene_type_example(name, project)}
    return envelope("list-scenes", True, project=None if project is None else _path(project.root), scene_types=[entry])


# ----- list-themes -------------------------------------------------------------------------------


def list_themes_document(
    project: Project | None,
    orientation: str,
    current: Mapping[str, Any],
    presets: list[dict[str, Any]],
    scales: Mapping[str, Any],
    swatches: Path | None,
    warnings: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """The ``vidgen list-themes --json`` document: the project's theme choice, every preset
    (``vidgen.themelist.preset_entry``) and the type scales."""
    return envelope(
        "list-themes",
        True,
        warnings,
        project=None if project is None else _path(project.root),
        orientation=orientation,
        current=dict(current),
        presets=presets,
        type_scales=dict(scales),
        swatches=None if swatches is None else _path(swatches),
    )


# ----- list-icons --------------------------------------------------------------------------------


def list_icons_document(
    root: Path | None,
    search: str | None,
    category: str | None,
    icons: Iterable[IconInfo],
    categories: list[dict[str, Any]],
    sheets: Iterable[Path],
    warnings: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """The ``vidgen list-icons --json`` document: the filter, the built-in sources, every
    category with its icon count, the matching icons (``IconInfo.to_json``) and sheet paths."""
    from vidgen.icons import builtin_sources

    icons = list(icons)
    return envelope(
        "list-icons",
        True,
        warnings,
        project=None if root is None else _path(root),
        search=search,
        category=category,
        sources=builtin_sources(),
        categories=categories,
        count=len(icons),
        icons=[icon.to_json() for icon in icons],
        sheets=[_path(p) for p in sheets],
    )


def list_sfx_document(
    root: Path | None, sounds: Iterable[Mapping[str, Any]], previews: Path | None, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen list-sfx --json`` document: the level every sound is set to, the params of
    built-in sounds, every sound (``vidgen.sfx.sound_entries``) and the previews folder."""
    from vidgen import sfx
    from vidgen.config import SfxParams
    from vidgen.describe import params_json

    entries = [{**s, "preview": None if s["preview"] is None else _path(s["preview"])} for s in sounds]
    return envelope(
        "list-sfx",
        True,
        warnings,
        project=None if root is None else _path(root),
        rate=sfx.RATE,
        loudness_target=sfx.LOUDNESS_TARGET,
        peak_ceiling=sfx.PEAK_CEILING,
        params=params_json(SfxParams),
        count=len(entries),
        sounds=entries,
        previews=None if previews is None else _path(previews),
    )


def list_pronunciation_document(
    project: Project | None, lists: Iterable[Mapping[str, Any]], users: Mapping[str, int], warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen list-pronunciation --json`` document: the project (or
    ``null``), whether it uses built-in entries, and each list
    (:func:`vidgen.pronunciation.builtin_listing`) with the number of beats using it."""
    return envelope(
        "list-pronunciation",
        True,
        warnings,
        project=None if project is None else _path(project.root),
        defaults=True if project is None else project.config.pronunciation_defaults,
        lists=[{**listing, "beats": users.get(str(listing["name"]))} for listing in lists],
    )


def guide_document(
    topic: GuideTopic | None, topics: Iterable[GuideTopic], text: str | None, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen guide --json`` document: the topic printed (``null``: the entry page or the
    list), every topic ``{name, title, aliases}``, the Markdown ``text`` (``null`` with
    ``--list``) and the packaged file it comes from (the topic's file, else the entry page)."""
    from vidgen.guide import GUIDE_FILE

    return envelope(
        "guide",
        True,
        warnings,
        topic=None if topic is None else topic.name,
        title=None if topic is None else topic.title,
        topics=[{"name": t.name, "title": t.title, "aliases": list(t.aliases)} for t in topics],
        text=text,
        path=_path(GUIDE_FILE if topic is None else topic.path),
    )


def gallery_document(project: Project | None, result: GalleryResult, elapsed: float, warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen gallery --json`` document: the folder, its index (and the web gallery's) and
    every scene type with its gallery (``web``), page, stills and clips (by format)."""
    types = [
        {
            "name": t.name,
            "alias_of": t.alias_of,
            "sample": None if t.sample is None else t.sample.origin,
            "web": t.web,
            "page": None if t.page is None else _path(t.page),
            "stills": {fmt: _path(p) for fmt, p in t.stills.items()},
            "clips": {fmt: _path(p) for fmt, p in t.clips.items()},
        }
        for t in result.types
    ]
    showcases = [
        {
            "name": s.name,
            "section": s.showcase.section,
            "title": s.showcase.title,
            "web": s.web,
            "page": None if s.page is None else _path(s.page),
            "stills": {fmt: _path(p) for fmt, p in s.stills.items()},
            "clips": {fmt: _path(p) for fmt, p in s.clips.items()},
        }
        for s in result.showcases
    ]
    worker_warnings = [warning(message, sample) for sample, message in result.render_warnings]
    return envelope(
        "gallery",
        True,
        [*warnings, *worker_warnings],
        project=None if project is None else _path(project.root),
        output=_path(result.output),
        index=_path(result.index),
        web_index=None if result.web_index is None else _path(result.web_index),
        work=_path(result.work),
        formats=result.formats,
        rendered=result.rendered,
        reused=result.reused,
        bytes=result.bytes,
        elapsed=round(elapsed, 3),
        types=types,
        showcases=showcases,
    )


def plan_document(
    project: Project, plan: Plan, result: PlanResult, problems: list[Problem], fmt: str, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen plan --json`` document: where the draft went, its summary (scenes, beats,
    estimated seconds, TODO count, scene types), every scene with its reason and TODOs, the
    video's TODOs and the problems ``vidgen validate`` finds in it (``ok`` false when any)."""
    types: dict[str, int] = {}
    for scene in plan.scenes:
        types[scene.type] = types.get(scene.type, 0) + 1
    scenes = [
        {
            "id": s.id,
            "type": s.type,
            "beats": len(s.beats),
            "words": s.words,
            "estimated_duration": round(s.estimated_duration, 2),
            "reason": s.reason,
            "todos": list(s.todos),
        }
        for s in plan.scenes
    ]
    return envelope(
        "plan",
        not problems,
        warnings,
        project=_path(result.root),
        config=_path(result.config),
        created=result.created,
        title=plan.title,
        language=plan.language,
        format=fmt,
        chapters=plan.chapters,
        scene_count=len(plan.scenes),
        beat_count=sum(len(s.beats) for s in plan.scenes),
        estimated_duration=round(project.estimated_duration(), 2),
        todo_count=plan.todo_count,
        types=types,
        assets=list(result.assets),
        notes=list(plan.notes),
        scenes=scenes,
        problems=[p.to_json() for p in problems],
    )


def list_music_document(
    root: Path | None,
    entries: Iterable[Mapping[str, Any]],
    previews: Path | None,
    moods: Iterable[Mapping[str, Any]] = (),
    instruments: Iterable[Mapping[str, Any]] = (),
    warnings: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """The ``vidgen list-music --json`` document: the music level, the default ducking, every bed
    and project file (``vidgen.music.music_entries``), the previews folder, and composed music's
    moods and instruments (``vidgen.composer.mood_entries`` / ``instrument_entries``) with the
    symusic state."""
    from vidgen import synth

    from vidgen import music
    from vidgen.config import DuckConfig

    items = [{**e, "preview": None if e["preview"] is None else _path(e["preview"])} for e in entries]
    return envelope(
        "list-music",
        True,
        warnings,
        project=None if root is None else _path(root),
        rate=music.RATE,
        level=music.MUSIC_LEVEL,
        duck=DuckConfig().model_dump(),
        count=len(items),
        music=items,
        previews=None if previews is None else _path(previews),
        moods=[dict(m) for m in moods],
        instruments=[dict(i) for i in instruments],
        symusic=synth.symusic_status(),
    )


def music_preview_document(
    piece: Any, wav: Path, mid: Path | None, seconds: float, lufs: float, true_peak: float, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen music preview --json`` document: the files written and what the piece is
    (``mid`` ``None`` without symusic; ``piece`` a ``vidgen.composer.Piece``; ``seconds`` the WAV's length with its tail)."""
    import math

    return envelope(
        "music",
        True,
        warnings,
        action="preview",
        wav=_path(wav),
        midi=None if mid is None else _path(mid),
        mood=piece.mood.name,
        family=piece.mood.family,
        seed=piece.seed,
        key=piece.key.name,
        tempo=piece.tempo,
        meter=f"{piece.mood.meter}/4",
        bars=piece.bars,
        piece_seconds=round(piece.seconds, 3),
        seconds=round(seconds, 3),
        parts=[{"role": v.role, "instrument": v.instrument.name, "volume": v.volume} for v in piece.voices],
        phrases=[
            {"bars": [4 * k + 1, 4 * k + 4], "phrase": phrase, "chords": [list(c) for c in piece.chords[4 * k : 4 * k + 4]]}
            for k, phrase in enumerate(piece.phrases)
        ],
        loudness=round(lufs, 2) if math.isfinite(lufs) else None,
        true_peak=round(true_peak, 2),
    )


def music_render_document(
    outline: Mapping[str, Any], wav: Path, seconds: float, lufs: float, true_peak: float, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen music render --json`` document: the WAV written and what the score holds
    (``outline`` from :func:`vidgen.studio.score_outline`)."""
    import math

    return envelope(
        "music",
        True,
        warnings,
        action="render",
        wav=_path(wav),
        **dict(outline),
        wav_seconds=round(seconds, 3),
        loudness=round(lufs, 2) if math.isfinite(lufs) else None,
        true_peak=round(true_peak, 2) if math.isfinite(true_peak) else None,
    )


def music_check_document(
    report: Mapping[str, Any], files: Mapping[str, Path], compare: Mapping[str, Any] | None, seconds: float,
    warnings: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """The ``vidgen music check --json`` document: the report (``vidgen.studio.check.check_dict``:
    verdict, facts, findings with fixes, sections, tracks), the spectrogram and demo written, and
    with ``--compare`` the other piece's report and the side-by-side table."""
    return envelope(
        "music", True, warnings, action="check", **dict(report), files={k: _path(v) for k, v in files.items()},
        compare=dict(compare) if compare is not None else None, check_seconds=seconds,
    )


def music_patches_document(catalog: Mapping[str, Any], warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen music patches --json`` document: every score-file instrument and effect
    (``catalog`` from :func:`vidgen.studio.patch_catalog`)."""
    return envelope("music", True, warnings, action="patches", **dict(catalog))


def music_template_document(
    catalog: Iterable[Mapping[str, Any]], written: Mapping[str, Any] | None = None, path: Path | None = None, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen music template --json`` document: every bed's template (``catalog`` from
    :func:`vidgen.studio.music_template_catalog`) and, when one was written, its facts and path."""
    extra: dict[str, Any] = {} if written is None else {"template": dict(written), "path": _path(path) if path is not None else None}
    return envelope("music", True, warnings, action="template", templates=[dict(t) for t in catalog], **extra)


def music_plan_document(plan: Mapping[str, Any], draft: Any = None, problems: Iterable[str] = (), warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen music plan --json`` document: the plan (``plan`` from
    :func:`vidgen.music_video_plan.plan_dict`) and, with ``--out``, the draft written
    (``draft`` a :class:`vidgen.music_video_plan.DraftResult`) and its validation problems."""
    problems = list(problems)
    extra: dict[str, Any] = {"draft": None}
    if draft is not None:
        extra["draft"] = {"root": _path(draft.root), "config": _path(draft.config), "created": draft.created, "files": list(draft.files), "problems": problems}
    return envelope("music", not problems, warnings, action="plan", **dict(plan), **extra)


def listen_page_document(result: Any, warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen music page --json`` document (``result`` a ``vidgen.listen.ListenResult``):
    the page, its clips and spectrograms, their size, and whether composed clips were made."""
    return envelope(
        "music",
        True,
        warnings,
        action="page",
        output=_path(result.output),
        page=_path(result.page),
        clips=[_path(p) for p in result.clips],
        spectrograms=[_path(p) for p in result.spectrograms],
        bytes=result.bytes,
        composed=result.composed,
        composed_note=result.composed_note or None,
    )


# ----- render ------------------------------------------------------------------------------------


def _joined_scenes(result: RenderResult | OnlyResult) -> list[dict[str, Any]]:
    """The ``scenes`` of a render's document: each scene of the video it joined."""
    return [
        {
            "id": scene["id"],
            "type": scene["type"],
            "status": "rendered" if scene["id"] in result.rendered else "reused",
            **({"stale": True} if scene["id"] in result.stale else {}),
            "start": scene["start"],
            "duration": scene["duration"],
            "render_seconds": result.render_seconds.get(scene["id"]),
            "beats": [{"id": b["id"], "start": b["start"], "end": b["end"]} for b in scene["beats"]],
        }
        for scene in result.timings["scenes"]
    ]


def render_only_document(project: Project, result: OnlyResult, preview: bool, elapsed: float) -> dict[str, Any]:
    """The ``vidgen render --only --json`` document: the video of the scenes asked for."""
    timings = result.timings
    return envelope(
        "render",
        True,
        [warning(message, scene) for scene, message in result.warnings],
        project=_path(project.root),
        variant=project.variant,
        preview=preview,
        draft=project.draft,
        audio=timings["audio"],
        format=timings["format"],
        only=[scene["id"] for scene in timings["scenes"]],
        outputs={"video": _path(result.output)},
        duration=result.duration,
        elapsed=round(elapsed, 3),
        mix=timings.get("mix"),
        scenes=_joined_scenes(result),
        changed_during_render=result.changed_during_render,
    )


def render_document(
    project: Project,
    result: RenderResult,
    preview: bool,
    elapsed: float,
    warnings: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """The ``vidgen render --json`` document (``disk``: bytes of the build folder, of its frames
    clips, free on its disk and deleted in this run)."""
    timings = result.timings
    worker_warnings = [warning(message, scene) for scene, message in result.warnings]
    return envelope(
        "render",
        True,
        [*warnings, *worker_warnings],
        project=_path(project.root),
        variant=project.variant,
        preview=preview,
        draft=project.draft,
        audio=timings["audio"],
        format=timings["format"],
        outputs={
            "video": _path(result.output),
            "subtitles": _path(result.srt),
            "timings": _path(result.timings_file),
            "frames": None if result.frames_index is None else _path(result.frames_index),
            "chapters": None if result.chapters is None else _path(result.chapters),
            "thumbnail": None if result.thumbnail is None else _path(result.thumbnail.path),
        },
        guide_passes={sid: [_path(f) for f in files] for sid, files in result.guide_passes.items()},
        duration=result.duration,
        elapsed=round(elapsed, 3),
        mix=timings.get("mix"),
        encode=timings.get("encode"),
        chapters=timings.get("chapters", []),
        scenes=_joined_scenes(result),
        changed_during_render=result.changed_during_render,
        disk=None if result.disk is None else {
            "build": result.disk.total, "frames_clips": result.disk.frames_clips, "free": result.disk.free, "removed": result.removed,
        },
    )


def total_seconds(plan: Sequence[ScenePlan]) -> float | None:
    """Roughly how long the scenes to render now take one after the other; ``None`` when one is unknown."""
    seconds = [scene.seconds for scene in plan if scene.status == "render"]
    known = [value for value in seconds if value is not None]
    return round(sum(known), 1) if len(known) == len(seconds) else None


def render_plan_document(
    project: Project, plan: Sequence[ScenePlan], join_changes: list[str] | None, preview: bool, audio: bool, elapsed: float
) -> dict[str, Any]:
    """The ``vidgen render --dry-run --json`` document: what a render would do with each scene, and what
    changed of all that the join adds to them (``None``: unknown)."""
    fmt = project.render_format(preview)
    return envelope(
        "render",
        True,
        project=_path(project.root),
        variant=project.variant,
        preview=preview,
        draft=project.draft,
        dry_run=True,
        audio=audio,
        format={"width": fmt.width, "height": fmt.height, "fps": fmt.fps},
        scenes=[dataclasses.asdict(scene) for scene in plan],
        total_seconds=total_seconds(plan),
        join_changes=join_changes,
        elapsed=round(elapsed, 3),
    )


def audio_render_document(project: Project, result: AudioRenderResult, preview: bool, elapsed: float) -> dict[str, Any]:
    """The ``vidgen render --audio-only --json`` document: ``audio_only: true``,
    the ``timing`` used, what was ``left_out``, ``outputs.audio``, ``outputs.timings`` and the
    transcripts (``outputs.transcript_<kind>``), the mix report, the loudness ``check``
    (``null`` without a preset), the ``stereo`` mono-compatibility check
    (``null`` without staging), chapters and the scenes with their beats."""
    timings = result.timings
    scenes = [
        {
            "id": scene["id"],
            "type": scene["type"],
            "start": scene["start"],
            "duration": scene["duration"],
            "beats": [{"id": b["id"], "start": b["start"], "end": b["end"]} for b in scene["beats"]],
        }
        for scene in timings["scenes"]
    ]
    return envelope(
        "render",
        True,
        project=_path(project.root),
        variant=project.variant,
        preview=preview,
        draft=project.draft,
        audio_only=True,
        timing=result.timing,
        left_out=result.left_out,
        outputs={
            "audio": _path(result.output),
            "timings": _path(result.timings_file),
            **{f"transcript_{kind}": _path(path) for kind, path in result.transcripts.items()},
        },
        duration=result.duration,
        elapsed=round(elapsed, 3),
        mix=timings.get("mix"),
        check=None if result.check is None else result.check.to_json(),
        stereo=timings.get("stereo"),
        chapters=timings.get("chapters", []),
        scenes=scenes,
        **({"files": timings["audio_output"]["files"]} if result.files else {}),   # audio_output.split; outputs.audio: the playlist
    )


# ----- thumbnail / export ------------------------------------------------------------------------


def thumbnail_document(
    project: Project, result: ThumbnailResult, preview: bool, elapsed: float, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen thumbnail --json`` document: the files, what the picture shows (``source``)
    and the legibility ``checks`` (``{rule, severity, message}``)."""
    return envelope(
        "thumbnail",
        True,
        warnings,
        project=_path(project.root),
        variant=project.variant,
        preview=preview,
        kind=result.kind,
        path=_path(result.path),
        width=result.width,
        height=result.height,
        bytes=result.bytes,
        kept_edit=result.kept_edit,
        jpeg=None if result.jpeg is None else _path(result.jpeg),
        jpeg_bytes=result.jpeg_bytes,
        small=_path(result.small),
        source=result.source,
        checks=[c.to_json() for c in result.checks],
        rendered=result.rendered,
        elapsed=round(elapsed, 3),
    )


def publish_document(project: Project, result: PublishResult, warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen publish --json`` document: the file, its texts and the ``checks``
    (``{name, status, message}``); ``ok`` is false (exit code 1) when a check is an error."""
    doc = envelope(
        "publish",
        not result.failed,
        warnings,
        project=_path(project.root),
        variant=project.variant,
        file=_path(result.path),
        title=result.texts.title,
        description=result.texts.description,
        tags=result.texts.tags,
        checks=[check.to_json() for check in result.checks],
    )
    if result.failed:
        errors = [f"{check.name}: {check.message}" for check in result.checks if check.status == "error"]
        doc["error"] = error_json("error", f"not ready to upload: {'; '.join(errors)}")
    return doc


def translate_template_document(project: Project, result: TemplateResult, warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen translate-template --json`` document: the file, its language, how many
    texts it lists and what the merge with the existing file did (lists of keys)."""
    s = result.stats
    return envelope(
        "translate-template",
        True,
        warnings,
        project=_path(project.root),
        variant=project.variant,
        path=_path(result.path),
        rel=result.rel,
        language=result.language,
        linked=result.linked,
        new_variant=result.new_variant,
        variants_entry=result.variants_entry,
        texts=result.total,
        translated=s.translated,
        untranslated=s.untranslated,
        stale=s.stale,
        moved=s.moved,
        obsolete=s.obsolete,
        removed=s.removed,
        dropped=s.dropped,
        references=result.references,
    )


def translation_json(project: Project) -> dict[str, Any] | None:
    """``{file, language, applied, moved, reworded, stale, unknown, clashing, untranslated}`` of the
    project's translation file (``applied`` a count, ``moved`` key -> key in the file, ``reworded``
    a list of objects, the others key lists), or ``None`` without one."""
    report = project.translation
    if report is None:
        return None
    return {
        "file": report.file,
        "language": report.language,
        "applied": len(report.applied),
        "moved": dict(report.moved),
        "reworded": [{"key": key, **change._asdict()} for key, change in report.reworded.items()],
        "stale": list(report.stale),
        "unknown": list(report.unknown),
        "clashing": list(report.clashing),
        "untranslated": list(report.untranslated),
    }


def export_document(
    project: Project, result: ExportResult, preview: bool, elapsed: float, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen export --json`` document: the file, the part of the video and how it was made."""
    return envelope(
        "export",
        True,
        warnings,
        project=_path(project.root),
        variant=project.variant,
        preview=preview,
        kind=result.kind,
        path=_path(result.path),
        source=_path(result.source),
        scene=result.scene,
        start=result.start,
        end=result.end,
        duration=round(result.end - result.start, 6),
        width=result.width,
        height=result.height,
        fps=result.fps,
        bytes=result.bytes,
        method=result.method,
        audio=result.audio,
        max_mb=result.max_mb,
        within_budget=result.within_budget,
        attempts=result.attempts,
        elapsed=round(elapsed, 3),
    )


def at_document(project: Project, look: FilmLook, preview: bool) -> dict[str, Any]:
    """The ``vidgen at --json`` document: the film and what it shows at each time."""
    return envelope(
        "at",
        True,
        project=_path(project.root),
        variant=project.variant,
        preview=preview,
        video=_path(look.video),
        duration=look.duration,
        fps=look.fps,
        moments=[
            {**dataclasses.asdict(m), "picture": _path(m.picture), "sheet": _path(m.sheet) if m.sheet is not None else None}
            for m in look.moments
        ],
    )


def review_document(project: Project, page: ReviewPage, preview: bool, warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen review --json`` document: the page and the video it plays."""
    return envelope(
        "review",
        True,
        [*warnings, *(warning(message, scene) for scene, message in page.warnings)],
        project=_path(project.root),
        variant=project.variant,
        preview=preview,
        animatic=page.animatic,
        path=_path(page.path),
        bytes=page.bytes,
        source=_path(page.video),
        embedded=page.embedded,
        duration=page.duration,
        scenes=page.scenes,
        beats=page.beats,
    )


def player_document(project: Project, page: PlayerPage, preview: bool) -> dict[str, Any]:
    """The ``vidgen player --json`` document: the page and the video it plays."""
    return envelope(
        "player",
        True,
        project=_path(project.root),
        variant=project.variant,
        preview=preview,
        path=_path(page.path),
        bytes=page.bytes,
        source=_path(page.video),
        embedded=page.embedded,
        duration=page.duration,
        scenes=page.scenes,
        beats=page.beats,
        chapters=page.chapters,
        quizzes=page.quizzes,
    )


def review_notes_document(
    project: Project,
    file: Path,
    notes: ReviewNotes,
    checked: Sequence[CheckedNote],
    preview: bool,
    applied: AppliedTexts | None = None,
    warnings: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """The ``vidgen review --notes FILE --json`` document: each note and what it is about now; with
    ``--apply`` also the beats written and not written (``ok`` false when there is one of those)."""
    from vidgen.review import NOTES_CAUTION

    return envelope(
        "review",
        applied is None or not applied.not_written,
        warnings,
        project=_path(project.root),
        variant=project.variant,
        preview=preview,
        animatic=notes.animatic,
        file=_path(file),
        caution=NOTES_CAUTION,
        notes=[
            {
                "status": entry.status,
                "scene": entry.note.scene,
                "beat": entry.note.beat,
                "offset": entry.note.offset,
                "time": entry.time,
                "text": entry.note.text,
                "current_text": entry.current_text,
                "reviewed_text": entry.note.beat_text,
                "reviewed_time": entry.note.time,
                "new_text": entry.note.new_text,
                "is_applied": entry.is_applied,
            }
            for entry in checked
        ],
        **(_applied_texts(applied) if applied is not None else {}),
    )


def subtitles_document(
    project: Project, variant: str, result: SubtitlesResult, preview: bool, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen subtitles --json`` document: the files, the video they are for and the ids of
    the beats without a current translation or changed since the render."""
    return envelope(
        "subtitles",
        True,
        warnings,
        project=_path(project.root),
        variant=variant,
        preview=preview,
        srt=_path(result.srt),
        vtt=_path(result.vtt),
        source=_path(result.source),
        language=result.language,
        cues=result.cues,
        untranslated=result.untranslated,
        stale=result.stale,
        outdated=result.outdated,
    )


def dub_track_document(
    project: Project, variant: str, result: DubTrackResult, preview: bool, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen dub-track --json`` document: the file, the video it is for, the beats that play
    faster than recorded or are cut, and those without a current translation or changed since the render."""
    return envelope(
        "dub-track",
        True,
        warnings,
        project=_path(project.root),
        variant=variant,
        preview=preview,
        file=_path(result.file),
        source=_path(result.source),
        language=result.language,
        seconds=round(result.seconds, 3),
        speeds=[{"beat": beat_id, "speed": speed} for beat_id, speed in result.speeds.items()],
        cut=result.cut,
        untranslated=result.untranslated,
        stale=result.stale,
        outdated=result.outdated,
    )


def _deck_slides(deck: Deck) -> list[dict[str, Any]]:
    """The slides of a ``vidgen slides`` document (HTML and PDF)."""
    return [
        {
            "index": s.index,
            "scene": s.scene,
            "type": s.scene_type,
            "chapter": None if s.chapter is None else s.chapter.title,
            "beats": [b.id for b in s.beats],
            "notes": s.notes,
            "k": s.k,
            "n": s.n,
            "merged": s.merged,
            "time": s.time,
            "scene_time": s.scene_time,
            "at": s.at,
            "until": s.until,
            "still": _path(s.still),
        }
        for s in deck.slides
    ]


def slides_document(project: Project, result: SlidesResult, elapsed: float, warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen slides --json`` document: the page, how its slides were chosen and each slide."""
    deck = result.deck
    worker_warnings = [warning(message, scene) for scene, message in deck.warnings]
    fmt = deck.format
    return envelope(
        "slides",
        True,
        [*warnings, *worker_warnings],
        project=_path(project.root),
        variant=project.variant,
        language=project.config.language,
        output_format="html",
        preview=deck.preview,
        mode=deck.mode,
        per_beat=deck.per_beat,
        overlays=deck.overlays,
        dedupe=deck.dedupe,
        format={"width": fmt.width, "height": fmt.height, "fps": fmt.fps},
        path=_path(result.path),
        bytes=result.bytes,
        files_dir=None if result.files_dir is None else _path(result.files_dir),
        image_format=result.image_format,
        quality=result.quality,
        width=result.width,
        height=result.height,
        audio=result.audio,
        duration=deck.duration,
        stills=deck.stills,
        merged=deck.merged,
        rendered=deck.rendered,
        reused=deck.reused,
        elapsed=round(elapsed, 3),
        slides=_deck_slides(deck),
    )


def article_document(project: Project, result: ArticleResult, elapsed: float) -> dict[str, Any]:
    """The ``vidgen article --json`` document: the page and what is on it."""
    deck, article = result.deck, result.article
    return envelope(
        "article",
        True,
        [warning(message, scene) for scene, message in deck.warnings],
        project=_path(project.root),
        variant=project.variant,
        language=project.config.language,
        output_format=result.page_format,
        preview=deck.preview,
        path=_path(result.path),
        files_dir=None if result.files_dir is None else _path(result.files_dir),
        pictures=result.pictures,
        words=article.words,
        video_url=article.video_url,
        time_links=bool(article.time_links),
        rendered=deck.rendered,
        reused=deck.reused,
        elapsed=round(elapsed, 3),
    )


def slides_pdf_document(project: Project, result: PdfResult, elapsed: float, warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen slides --format pdf --json`` document: the PDF, its layout and each slide."""
    deck = result.deck
    worker_warnings = [warning(message, scene) for scene, message in deck.warnings]
    fmt = deck.format
    options = result.options
    return envelope(
        "slides",
        True,
        [*warnings, *worker_warnings],
        project=_path(project.root),
        variant=project.variant,
        language=project.config.language,
        output_format="pdf",
        preview=deck.preview,
        mode=deck.mode,
        per_beat=deck.per_beat,
        overlays=deck.overlays,
        dedupe=deck.dedupe,
        format={"width": fmt.width, "height": fmt.height, "fps": fmt.fps},
        path=_path(result.path),
        bytes=result.bytes,
        pages=result.pages,
        notes=options.notes,
        title_page=options.title_page,
        thumbnail=None if result.thumbnail is None else _path(result.thumbnail),
        paper=options.paper,
        bookmarks=result.bookmarks,
        image_format=options.image_format,
        quality=options.quality,
        width=result.width,
        height=result.height,
        duration=deck.duration,
        stills=deck.stills,
        merged=deck.merged,
        rendered=deck.rendered,
        reused=deck.reused,
        elapsed=round(elapsed, 3),
        slides=_deck_slides(deck),
    )


# ----- schema ------------------------------------------------------------------------------------


def schema_document(project: Project | None, schema: Mapping[str, Any], warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen schema --json`` document: the JSON Schema under ``schema``."""
    return envelope("schema", True, warnings, project=None if project is None else _path(project.root), schema=dict(schema))


# ----- storyboard --------------------------------------------------------------------------------


def space_page_document(scene: str, page: Path, web_scene: Mapping[str, Any]) -> dict[str, Any]:
    """The ``vidgen space-page --json`` document: the scene, the page written, and the ``web`` scene that replaces it."""
    return envelope("space-page", True, scene=scene, page=_path(page), web_scene=dict(web_scene))


def still_document(result: StillResult, elapsed: float) -> dict[str, Any]:
    """The ``vidgen still --json`` document: the page's size and frame rate, and every still
    written with its frame, its time (seconds from the scene's start) and the seconds drawing it took."""
    return envelope(
        "still", True,
        scene=result.scene, type=result.type, entry=result.entry, size=result.size, width=result.width, height=result.height,
        fps=result.fps, frames=result.frames, region=result.region, exact=result.exact, transparent=result.transparent,
        stills=[{"path": _path(s.path), "frame": s.frame, "time": round(s.time, 6), "seconds": round(s.seconds, 3)} for s in result.stills],
        sheet=_path(result.sheet) if result.sheet is not None else None,
        pages=result.pages, load_seconds=round(result.load_seconds, 3), seconds=round(elapsed, 3),
    )


def _changes_json(changes: StoryboardChanges) -> dict[str, Any]:
    def place(still: SheetStill) -> dict[str, Any]:
        return {"scene": still.scene_id, "beat": still.beat_id, "k": still.k, "mid": still.mid}

    return {
        "baseline": changes.baseline,
        "compared": changes.compared,
        "changed": [
            {**place(c.still), "n": c.still.n, "share": c.share, "before": _path(c.before), "after": _path(c.still.path)}
            for c in changes.changed
        ],
        "new": [{**place(still), "path": _path(still.path)} for still in changes.new],
        "removed": [place(still) for still in changes.removed],
        "uncompared": changes.uncompared,
    }


def storyboard_document(
    project: Project, result: StoryboardResult, elapsed: float, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen storyboard --json`` document: every sheet page with the stills it shows, and with
    ``--changes`` what differs from the last storyboard."""
    worker_warnings = [warning(message, scene) for scene, message in result.warnings]
    sheets = [
        {
            "kind": sheet.kind,
            "scene": sheet.scene,
            "page": sheet.page,
            "pages": sheet.pages,
            "path": _path(sheet.path),
            "width": sheet.width,
            "height": sheet.height,
            "frames": [
                {
                    "scene": still.scene_id,
                    "beat": still.beat_id,
                    "k": still.k,
                    "n": still.n,
                    "mid": still.mid,
                    "auto": [a.shorthand() for a in still.auto],
                    "time": still.time,
                    "scene_time": still.scene_time,
                    "path": _path(still.path),
                }
                for still in sheet.stills
            ],
        }
        for sheet in result.sheets
    ]
    fmt = result.format
    return envelope(
        "storyboard",
        True,
        [*warnings, *worker_warnings],
        project=_path(project.root),
        variant=project.variant,
        preview=result.preview,
        per_beat=result.per_beat,
        format={"width": fmt.width, "height": fmt.height, "fps": fmt.fps},
        folder=_path(result.folder),
        rendered=result.rendered,
        reused=result.reused,
        elapsed=round(elapsed, 3),
        sheets=sheets,
        changes=None if result.changes is None else _changes_json(result.changes),
    )


# ----- animatic --------------------------------------------------------------------------------------


def animatic_document(
    project: Project, result: AnimaticResult, elapsed: float, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen animatic --json`` document: the MP4 and the stills it holds, with times."""
    worker_warnings = [warning(message, scene) for scene, message in result.warnings]
    fmt = result.format
    fps = fmt.fps
    return envelope(
        "animatic",
        True,
        [*warnings, *worker_warnings],
        project=_path(project.root),
        variant=project.variant,
        audio=result.audio,
        captions=result.captions,
        format={"width": fmt.width, "height": fmt.height, "fps": fps},
        output=_path(result.output),
        duration=result.duration,
        elapsed=round(elapsed, 3),
        rendered=result.rendered,
        reused=result.reused,
        mix=result.mix,
        stills=[
            {
                "scene": hold.still.scene_id,
                "beat": hold.still.beat_id,
                "mid": hold.still.mid,
                "time": hold.still.time,
                "start": round(hold.start / fps, 6),
                "end": round(hold.end / fps, 6),
                "path": _path(hold.still.path),
            }
            for hold in result.holds
        ],
    )


# ----- direct ----------------------------------------------------------------------------------------


def direct_document(project: Project, directed: Mapping[str, Sequence[DirectedBeat]], warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen direct --json`` document: per scene with automatic actions, per beat the
    actions ``auto_direct`` adds, each as written in ``video.yaml`` (the shorthand form)."""
    scenes = [
        {"scene": scene_id, "beats": [{"beat": b.beat, "actions": [a.shorthand() for a in b.actions]} for b in beats]}
        for scene_id, beats in directed.items()
    ]
    return envelope("direct", True, warnings, project=_path(project.root), variant=project.variant, scenes=scenes)


# ----- character-sheet ---------------------------------------------------------------------------


def character_sheet_document(
    project: Project, sheets: Sequence[CharacterSheet], elapsed: float, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen character-sheet --json`` document: per character its sheet (PNG path, size)
    and the names it shows by section."""
    return envelope(
        "character-sheet",
        True,
        warnings,
        project=_path(project.root),
        variant=project.variant,
        elapsed=round(elapsed, 3),
        sheets=[
            {
                "character": sheet.character,
                "path": _path(sheet.path),
                "width": sheet.width,
                "height": sheet.height,
                "bytes": sheet.bytes,
                "sections": [{"kind": s.kind, "names": list(s.names), "own": list(s.own)} for s in sheet.sections],
            }
            for sheet in sheets
        ],
    )


# ----- readback ----------------------------------------------------------------------------------


def readback_document(project: Project, result: ReadbackResult, elapsed: float, warnings: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``vidgen readback --json`` document: every compared beat with its differences,
    suggestions and word flags, the beats skipped, a summary and the terms heard differently."""
    beats = result.beats
    return envelope(
        "readback",
        True,
        warnings,
        project=_path(project.root),
        variant=project.variant,
        audio_dir=_path(project.audio_dir),
        stt=dict(result.settings),
        max_wer=result.max_wer,
        flag_thresholds=result.flag_settings.model_dump(exclude={"severity"}),
        transcribed=result.transcribed,
        cached=result.cached,
        elapsed=round(elapsed, 3),
        summary={
            "beats": len(beats),
            "flagged": [b.beat for b in result.flagged],
            "words": sum(b.words for b in beats),
            "errors": sum(b.errors for b in beats),
            "wer": round(result.wer, 4),
            "worst": [{"beat": b.beat, "wer": round(b.wer, 4)} for b in result.worst()],
            "unclear": sum(1 for f in result.flags if f.level == "unclear"),
            "doubtful": sum(1 for f in result.flags if f.level == "doubtful"),
        },
        beats=[b.to_json() for b in beats],
        skipped=[{"beat": beat, "reason": reason} for beat, reason in result.skipped],
        terms=[t.to_json() for t in result.terms()],
    )


# ----- lint --------------------------------------------------------------------------------------


def lint_document(
    project: Project, result: LintResult, elapsed: float, warnings: Iterable[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The ``vidgen lint --json`` document: every finding; ``ok`` is false (exit code 1) when a
    finding is at least as severe as ``fail_on``."""
    worker_warnings = [warning(message, scene) for scene, message in result.warnings]
    fmt = result.format
    counts = result.counts()
    doc = envelope(
        "lint",
        not result.failed,
        [*warnings, *worker_warnings],
        project=_path(project.root),
        variant=project.variant,
        preview=result.preview,
        format={"width": fmt.width, "height": fmt.height, "fps": fmt.fps},
        fail_on=result.fail_on,
        rules=result.rules,
        scenes=result.scenes,
        stills=result.stills,
        rendered=result.rendered,
        reused=result.reused,
        elapsed=round(elapsed, 3),
        counts=counts,
        ignored=result.ignored,
        findings=[f.to_json() for f in result.findings],
    )
    if result.failed:
        summary = ", ".join(f"{n} {sev}" for sev, n in counts.items())
        message = f"lint found {summary} (fails on {result.fail_on} or worse)"
        doc["error"] = error_json("error", message, details={"fail_on": result.fail_on, "counts": counts})
    return doc
