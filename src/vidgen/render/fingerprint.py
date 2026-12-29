"""Scene fingerprints: has anything that a scene's render depends on changed since it was made?

The worker records :func:`scene_fingerprint` in the scene's timings (``render.fingerprint``);
``vidgen storyboard`` reuses a scene's stills only while the fingerprint still matches.

What counts: the scene's config (type, params, beats; not ``lint_ignore``), every other config
section except ``scenes``, ``variants``, ``lint`` and a ``cut`` (already applied to the scenes) (theme, narration, format...) but including
``lint.rules.min_font.min_size`` (``vidgen.regions.readable_size`` lays text out by it) and, on scenes
that draw captions or lyrics, ``lint.rules.contrast.min_ratio`` (their colours and plate keep it), the narration MP3s of the scene's
beats (size and modification time), the source of vidgen itself (with its bundled fonts and
icons) and of
the project's extension folders (file contents), and the files under ``<project>/assets`` (size and modification time)
except ``assets/music``, whose files count for the scenes that name them, and, without extension
code, those that cannot reach the scene (:mod:`vidgen.render.asset_use`): pictures and clips only
other scenes name, other scenes' generated pictures, and what the sounds in ``assets/sfx`` contain.
The ``include:`` files are part of the config (merged into it), and so are the sets a scene uses
(in its params); the SVGs and pictures an included file names outside ``assets/`` count like assets.
With a ``terminal_compare`` scene, the contents of both transcript files wherever they are in the project.
With overlays that follow the video, also what the planned timeline reads from every scene (``vidgen.videoplan``);
when only captions and watermarks are drawn, only that of the scene and of one a transition joins to its
end, the speaker tags of its beats and the voices (:func:`_scene_overlay_inputs`);
with ``lyrics``, where the music starts and stops and the lyric files scenes name.
Without overlays, the stored word times of the beats whose words time something in the scene
(:func:`_word_times`); with ``audio.sfx_room`` or a cue with ``room: true``, the room (:func:`_effect_rooms`).
On an isometric place with name tags, the labels and colours of the voices whose characters may speak there.
With transitions, the one into the next scene (it changes how the scene ends); with the video's own
``transition``, whether the scene is the first, which it does not lead into.
With symbols taken from other scenes (``from_scene``), the type and params of those scenes and of
those they take values from.
With ``carry``: what the next scene carries out of the scene (kept on screen at
its end), and for a scene that carries objects in, the fingerprint of the scene before.
With a ``web`` scene (also a scene of an extension type that subclasses
``Web``): its page or script file and every file its page loaded
in the last render that drew its clip (contents; the record beside the clip lists them; the
worker records the files as the page loaded them, :func:`drawn_inputs`), and the beats'
stored alignments (``ctx.beats`` has word times); with ``film_data``, the film's planned times (every scene's beats and words).
With ``match_previous`` (a ``video_clip`` continuing the clip before it): the
fingerprint of the scene before and its clip file.
The theme's font families that are not installed: installing one renders the scenes again.
With a ``$`` in its params, that LaTeX is missing (a ``$formula$`` in a text is then plain characters).
Not the music and the final mix (``music``, ``audio``, a scene's ``music``, a beat's
``music_pause``): they are applied when
the video is joined; nor ``chapters``, ``metadata``, ``publish`` and ``thumbnail`` (outputs made after it);
nor ``title``, ``output``, ``output_dir``, ``vars`` (filled in where they are used) and ``render.keep_intermediates``; nor ``preview`` (a
render's size and frame rate are compared with the wanted format beside the fingerprint).
An extension that seems to read one of these settings or the music files keeps it
(:func:`_unread_settings`, :func:`_reads_music_files`).
Any other file the scene or those config sections name, in or outside the project (size and
modification time), except in ``build/`` and the output folder, which rendering writes.
In a project with extension code, also the other files of the project and of its extension folders
that Python opened in the last render of the scene, such as a data file its code reads or a module
outside the extension folders (contents; :mod:`vidgen.render.opened_files`).
Not tracked (``--force`` renders again): files that code lists without opening them (a new CSV in a
folder), those opened by native libraries, databases and other programs and, without extension code,
those that a named file refers to.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections.abc import Iterable, Iterator, Mapping
from contextlib import nullcontext
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from vidgen import __version__, carry
from vidgen.config import ContrastRule, SceneConfig, VideoConfig
from vidgen.errors import VidgenError
from vidgen.fonts import missing_families, project_font_files
from vidgen.imagegen import REPLACED_DIR
from vidgen.imagegen.received import RECEIVED_DIR
from vidgen.includes import project_relative
from vidgen.music import PROJECT_MUSIC_DIR
from vidgen.project import DEFAULT_OUTPUT_DIR, Project
from vidgen.pronunciation import Spoken
from vidgen.references import has_citations
from vidgen.word_anchors import is_word_anchor, translated_beats

if TYPE_CHECKING:
    from vidgen.overlays import OverlayEntry

#: Bumped when the fingerprint's inputs change (old renders then count as stale).
FINGERPRINT_VERSION = 1

_PACKAGE_DIR = Path(__file__).resolve().parent.parent

#: vidgen modules that cannot change a scene's pixels or timing (commands, output documents,
#: contact sheets, TTS, sound synthesis); every other module, including new ones, is part of the
#: fingerprint.
NOT_RENDER_INPUTS: frozenset[str] = frozenset(
    {
        "__main__.py", "cli.py", "describe.py", "iconlist.py", "jsonout.py", "lint", "schema.py", "sheets.py", "storyboard.py", "storyboard_changes.py",
        "render/asset_use.py", "render/fingerprint.py", "render/join_inputs.py", "render/opened_files.py", "render/pipeline.py", "render/reasons.py", "render/size_limit.py", "render/ffmpeg.py", "sfx.py", "sound_cues.py", "sound_track.py", "subtitles.py", "themelist.py", "tts",
        "loudness.py", "media_check.py", "mix.py", "music.py", "music_pieces.py", "studio", "studio_app", "musicfit.py", "composer.py", "score.py", "synth.py", "soundfont.py", "thumbnail.py", "export.py", "translation.py", "article.py", "deck.py", "slides.py",
        "slides_pdf.py", "stt", "readback.py", "speech_flags.py", "httpapi.py", "imagegen/openai.py", "imagegen/openrouter.py",
        "imagegen/received.py", "imagegen/run.py", "filelock.py", "guide.py", "gallery.py", "outline.py", "pptx_charts.py", "pptx_outline.py", "prose.py", "plan.py", "plan_yaml.py", "publish.py",
        "mcp_server.py", "mcp_tools.py", "animatic.py", "audio_only.py", "review.py", "player.py", "transcripts.py", "dub_track.py", "translated_files.py", "translated_subtitles.py", "narration_apply.py", "narration_edit.py", "narration_script.py", "next_command.py", "output_guard.py", "scene_checks.py", "config_lines.py", "data_files.py", "variables.py", "film_at.py", "video_length.py", "videogen", "written_texts.py", "yaml_comments.py",
        # Colab sessions and `vidgen remote` move files and start commands; they draw nothing
        "colab.py", "colab_rsync.py", "colab_ssh.py", "colab_transfer.py", "colab_vm.py", "remote.py",
    }
)


def _files(folder: Path, suffix: str | None = None) -> Iterator[Path]:
    """Regular files under ``folder`` (sorted; ``__pycache__`` skipped), optionally by suffix."""
    if not folder.is_dir():
        return
    for path in sorted(folder.rglob("*")):
        if "__pycache__" in path.parts or not path.is_file():
            continue
        if suffix is None or path.suffix == suffix:
            yield path


def _contents_digest(paths: Iterable[Path], root: Path) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _render_input(path: Path) -> bool:
    rel = path.relative_to(_PACKAGE_DIR).as_posix()
    return rel not in NOT_RENDER_INPUTS and rel.split("/", 1)[0] not in NOT_RENDER_INPUTS


@lru_cache(maxsize=1)
def vidgen_source_digest() -> str:
    """Digest of vidgen's own Python source that renders depend on (built-in scenes, helpers,
    the scene base, the worker...; not :data:`NOT_RENDER_INPUTS`), of its bundled fonts and of
    its vendored icons (SVGs and manifest), of the 3D page with its vendored three.js and of the
    ``web`` scene's page files."""
    paths = [p for p in _files(_PACKAGE_DIR, ".py") if _render_input(p)]
    paths += [p for p in _files(_PACKAGE_DIR / "data" / "fonts") if p.suffix in (".ttf", ".otf")]
    paths += [p for p in _files(_PACKAGE_DIR / "data" / "icons") if p.suffix in (".svg", ".json")]
    paths += [p for p in _files(_PACKAGE_DIR / "data" / "three") if p.suffix in (".html", ".js")]
    paths += [p for p in _files(_PACKAGE_DIR / "data" / "web") if p.suffix in (".html", ".js")]
    return _contents_digest(paths, _PACKAGE_DIR)


#: Config settings no built-in scene reads: they name the outputs, size only preview renders
#: (compared beside the fingerprint), or are already filled in the config (``vars``). An extension may read them (:func:`_unread_settings`).
OUTPUT_SETTINGS = ("title", "output", "output_dir", "preview", "vars")


def _extension_source(project: Project) -> str:
    """The Python source of all the project's extension folders, as one text."""
    return "\n".join(path.read_text(encoding="utf-8", errors="replace") for folder in project.extension_dirs for path in _files(folder, ".py"))


def _unread_settings(extension_source: str) -> set[str]:
    """The :data:`OUTPUT_SETTINGS` the extensions do not read, told by words: one counts as read when
    the source has its name and ``config`` anywhere (a false match only renders more often)."""
    if "config" not in extension_source:
        return set(OUTPUT_SETTINGS)
    return {key for key in OUTPUT_SETTINGS if not re.search(rf"\b{key}\b", extension_source)}


def _reads_music_files(extension_source: str) -> bool:
    """Whether the extensions may open files under ``assets/music`` (their source has the word)."""
    return "music" in extension_source.lower()


def _makes_characters_speak(extension_source: str) -> bool:
    """Whether an extension may make a character speak whatever its voice (its source has the
    scene's method ``speak`` or the ``Say`` action, as words)."""
    return re.search(r"\b(speak|Say)\b", extension_source) is not None


def _reads_word_times(extension_source: str) -> bool:
    """Whether an extension may time something by the words of any beat (its source has one of the
    names of ``vidgen.api`` that give word times, the mouth shapes made from them (``beat_visemes``) or
    the alignment files')."""
    return re.search(r"word_times|film_timings|word_anchor|visemes|align\.json", extension_source) is not None


#: The ways to the video's other scenes, planned timeline and voices, not the package ``vidgen.scenes``.
_WHOLE_VIDEO = re.compile(r"(?<!vidgen)\.scenes\b|['\"]scenes['\"]|\.beats\(|video_chapters|film_timings|video_?plan|\bvoices\b|voice_names|speaker_", re.IGNORECASE)


def _reads_whole_video(extension_source: str) -> bool:
    """Whether an extension's scene type or action may show something of the video's other scenes
    (its source has one of the names; a false match only renders more often)."""
    return _WHOLE_VIDEO.search(extension_source) is not None


def _stat(path: Path) -> list[int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return [st.st_size, st.st_mtime_ns]


def strings_in(value: Any) -> Iterator[str]:
    """Every string among the values of nested mappings and lists."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from strings_in(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings_in(v)


def _named_files(project: Project, nodes: Iterable[Any], tracked: set[str]) -> dict[str, list[int] | None]:
    """The existing files that strings in ``nodes`` name (as :meth:`Project.asset` finds them), by
    project-relative path; not those ``tracked`` elsewhere, the config file or what rendering writes."""
    root = project.root.resolve()
    # not --output-dir: a command-line option must not make renders stale
    output = (root / (project.config.output_dir or DEFAULT_OUTPUT_DIR)).resolve()
    written = [project.build_dir.resolve()]
    if not root.is_relative_to(output):
        written.append(output)
    config_file = project.config_file.resolve()
    files: dict[str, list[int] | None] = {}
    for text in {text for node in nodes for text in strings_in(node)}:
        path = project.named_file(text)
        if path is None:
            continue
        resolved = path.resolve()
        key = project_relative(path, project.root)
        if key not in tracked and resolved != config_file and not any(resolved.is_relative_to(folder) for folder in written):
            files[key] = _stat(path)
    return files


#: Beat keys left out of a scene's config in the fingerprint while unset (``_joins``), so that
#: renders made before Step 100 stay valid.
JOIN_KEYS = ("overlap", "interrupt")


def _joins(spec: SceneConfig) -> dict[str, list[Any]]:
    """Beat id -> ``[overlap, interrupt]`` of the beats that overlap or interrupt the one before."""
    return {b.id: [b.overlap, b.interrupt] for b in spec.beats if b.overlap is not None or b.interrupt}


def _pauses(spec: SceneConfig) -> dict[str, float]:
    """Beat id -> ``pause`` of the beats that set one."""
    return {b.id: b.pause for b in spec.beats if b.pause is not None}


def _changed_outro(spec: SceneConfig) -> float | None:
    """The scene's fade-out in seconds when its params change it from its type's own, else ``None``."""
    from vidgen import registry
    from vidgen.videoplan import scene_outro

    entry = registry.find(spec.type)
    if entry is None:
        return None
    seconds = scene_outro(spec)
    return seconds if seconds != float(getattr(entry.cls, "outro", 0.0)) else None


def _set_timing(project: Project, spec: SceneConfig) -> dict[str, Any]:
    """``pauses`` and ``outro`` of a scene that sets them, and with ``narration.trim`` the silence its beats keep for
    their voice sounds, without the unset ones: each changes its planned length."""
    from vidgen.narration_lines import kept_silence

    pauses, outro = _pauses(spec), _changed_outro(spec)
    kept = {b.id: list(kept_silence(project, b)) for b in spec.beats if b.voice_sounds} if project.config.narration.trim else {}
    return {**({"pauses": pauses} if pauses else {}), **({"outro": outro} if outro is not None else {}), **({"kept_silence": kept} if kept else {})}


def _line_gains(project: Project, spec: SceneConfig) -> dict[str, float]:
    """Beat id -> dB that its emotion adds to ``narration.level_lines``, without those that add none."""
    from vidgen.narration_lines import emotion_gain

    return {b.id: gain for b in spec.beats if (gain := emotion_gain(project, b))} if project.config.narration.level_lines else {}


def _staging(project: Project, spec: Any) -> Any:
    """The scene's voice staging: each beat's pan and room, and whether its
    speakers' places pan them; ``None`` when every voice plays centred and dry."""
    from vidgen.staging import beat_staging

    cfg = project.config
    beats = {b.id: beat_staging(cfg, spec, b).to_json() for b in spec.beats}
    follow = cfg.audio.follow_stage and spec.type == "stage"
    if not follow and all(beat_staging(cfg, spec, b).plain for b in spec.beats):
        return None
    return {"beats": beats, "follow_stage": follow}


def _effect_rooms(project: Project, spec: SceneConfig, extension_source: str) -> dict[str, str]:
    """The rooms the scene's sound effects play in that its own config does not tell: ``default``,
    that of effects without a ``room`` (``audio.sfx_room``), and ``scene``, that of ``room: true``
    when a cue or an extension may ask for it. Dry ones are left out."""
    from vidgen.staging import ROOM_PRESETS, cue_room

    # an `sfx` action whose keys a tool sorted has its name among the options
    actions = [act for beat in spec.beats for act in beat.actions if act.action == "sfx" or "sfx" in act.options]
    # an action's options are as written, so `room: "yes"` is true too: anything but dry and a room's name
    in_scene_room = (any(cue.room is True for cue in spec.sfx) or any(act.options.get("room") not in (None, False, *ROOM_PRESETS) for act in actions)
                     or re.search(r"\broom\b", extension_source) is not None)
    rooms = {"default": cue_room(project.config, spec, None), "scene": cue_room(project.config, spec, True) if in_scene_room else None}
    return {key: room for key, room in rooms.items() if room is not None}


def _cut_on_a_word(spec: SceneConfig) -> set[str]:
    """The beats the next one interrupts without an ``overlap``: their last word says where."""
    return {beat.id for beat, follower in pairwise(spec.beats) if follower.interrupt and follower.overlap is None}


def _alignments(project: Project, beat_ids: Iterable[str]) -> dict[str, list[int] | None]:
    """The stored alignment of each of the beats that has one."""
    paths = {beat_id: project.audio_dir / f"{beat_id}.align.json" for beat_id in beat_ids}
    return {beat_id: _stat(path) for beat_id, path in paths.items() if path.is_file()}


def _word_times(project: Project, spec: SceneConfig, extension_source: str) -> dict[str, list[int] | None]:
    """The stored alignments of the scene's beats whose words time something in its render: an action
    or a sting on a word, a voice sound, the next beat's ``interrupt``, the ``highlight`` of a
    ``text_card``, or anything of an extension that reads word times."""
    any_beat = _reads_word_times(extension_source) or (
        bool(spec.params.get("highlight")) and (spec.type == "text_card" or "TextCard" in extension_source))
    cut = _cut_on_a_word(spec)
    return _alignments(project, [
        beat.id for beat in spec.beats
        if any_beat or beat.id in cut or beat.voice_sounds or any(act.anchor is not None for act in beat.actions)
        or (beat.sting is not None and is_word_anchor(beat.sting.at))
    ])


def _said(spoken: Spoken) -> str | list[Any]:
    """What captions time a beat's words by: its spoken text and, where that differs from the
    written one, which characters stand for which."""
    places = [[r.start, r.end, r.spoken_start, r.spoken_end] for r in spoken.replacements]
    return [spoken.spoken, places] if places else spoken.spoken


def _overlay_inputs(project: Project) -> Any:
    """What the video's overlays read from its scenes (their planned timeline: types, durations, beat
    texts, pauses and MP3s, fade-outs, chapters), the beats' stored alignments (captions),
    their voices, the named voices and ``subtitles.speakers`` (the captions' default), the source
    texts of translated beats (:func:`vidgen.word_anchors.locate_word_anchor`), the gene symbols
    captions write in italics (:func:`_session_inputs`), the order of the named voices when it is
    not alphabetical (a speaker's default colour is its position's; the digest sorts the names), and with lyrics what times them (:func:`_lyrics_inputs`),
    with picture_in_picture or side_picture the scenes' own clips and pictures (:func:`_clip_inputs`);
    ``None`` without overlays. A scene records its part of it (:func:`_scene_overlay_inputs`)."""
    cfg = project.config
    if not cfg.overlays and not any(isinstance(s.overlays, dict) for s in cfg.scenes):
        return None
    said = {b.id: _said(project.spoken(b)) for _, b in project.beats()}
    speakers = project.voice_names()  # captions name / colour speakers
    scenes = [
        {
            "id": s.id,
            "type": s.type,
            "duration": s.duration,
            "title": s.params.get("title") if s.type == "chapter" else None,
            "number": s.params.get("number") if s.type == "chapter" else None,
            "chapter": s.model_dump(mode="json")["chapter"],
            "overlays": s.overlays,
            "transition": s.model_dump(mode="json")["transition"],  # crossfades move later scenes
            **({"joins": _joins(s)} if _joins(s) else {}),  # overlapping lines move later beats
            **_set_timing(project, s),
            "beats": [
                [
                    b.id, b.text, said[b.id], speakers[b.id],
                    _stat(project.audio_dir / f"{b.id}.mp3"), _stat(project.audio_dir / f"{b.id}.align.json"),
                ]
                for b in s.beats
            ],
        }
        for s in cfg.scenes
    ]
    sources = {beat_id: beat.text for beat_id, beat in translated_beats(project).items()}
    order = list(cfg.voices)
    genes = _session_inputs(project).genes
    return {"scenes": scenes, "voices": cfg.model_dump(mode="json", include={"voices": True, "subtitles": {"speakers"}}), **({"sources": sources} if sources else {}),
            **({"voice_order": order} if order != sorted(order) else {}), **({"genes": genes} if genes else {}), **_lyrics_inputs(project), **_clip_inputs(project)}


class _SessionInputs(NamedTuple):
    """What the fingerprint takes from the types of a project's overlays and scenes and from its
    theme, which its extensions may define: with captions, the ``genes`` the scenes declare, the
    locations of the overlay entries ``following`` the video (:func:`vidgen.overlays.follows_video`)
    and the theme's font ``families``."""

    genes: list[str]
    following: frozenset[str]
    families: list[str]


#: The last config :func:`_session_inputs` was asked for and its answer.
_SESSION_INPUTS: dict[str, tuple[VideoConfig, _SessionInputs]] = {}


def _session_inputs(project: Project) -> _SessionInputs:
    """The project's :class:`_SessionInputs`. Outside a session of the project its extensions are loaded,
    as they may add or override types and theme presets, once per project config: the answer is the same in
    and outside a session."""
    from vidgen import extensions, runtime
    from vidgen.overlays import follows_video, overlay_entries

    last = _SESSION_INPUTS.get("last")
    if last is not None and last[0] is project.config:
        return last[1]
    in_session = runtime.has_context() and runtime.current_project().extension_dirs == project.extension_dirs
    with nullcontext() if in_session else extensions.project_session(project):
        genes: list[str] = []
        entries = overlay_entries(project)[0]
        if any(_is_overlay(entry, ("captions",), "vidgen.scenes.captions", "Captions") for entry in entries):
            from vidgen.scenes.captions import video_gene_symbols

            genes = sorted(video_gene_symbols(project))
        known = _SessionInputs(genes, frozenset(entry.location for entry in entries if follows_video(entry)),
                               runtime.current_theme().derive(project.config.theme).families())
    _SESSION_INPUTS["last"] = (project.config, known)
    return known


def missing_theme_fonts(project: Project) -> list[str]:
    """The font families the project's theme names that it cannot draw with
    (:func:`vidgen.fonts.missing_families`)."""
    return missing_families(_session_inputs(project).families, project.root)


def _drawn_scenes(project: Project, spec: SceneConfig) -> list[SceneConfig]:
    """The scenes whose overlays the scene's render draws: its own and, when a crossfade leads out
    of it, the next scene's."""
    from vidgen.transitions import effective

    scenes = project.config.scenes
    after = [s.id for s in scenes].index(spec.id) + 1
    crossfade = after < len(scenes) and effective(project.config, after).type == "crossfade"
    return [spec, scenes[after]] if crossfade else [spec]


def overlays_follow_video(project: Project, scene_id: str) -> bool:
    """Whether an overlay drawn in the scene's render may depend on the rest of the video
    (:func:`vidgen.overlays.follows_video`)."""
    from vidgen.overlays import overlay_entries

    following = _session_inputs(project).following
    drawn = _drawn_scenes(project, project.scene(scene_id))
    return any(entry.location in following and entry.selects(scene) for entry in overlay_entries(project)[0] for scene in drawn)


def _scene_overlay_inputs(project: Project, spec: SceneConfig, video: Any, extension_source: str) -> Any:
    """The scene's part of ``video``, the project's :func:`_overlay_inputs`: all of it when an
    overlay it draws follows the video or an extension may read it (:func:`_reads_whole_video`).
    Else the scene itself (its alignments also time its actions and interruptions) and the next
    one when a transition joins them (its length limits the transition), and for the captions and
    watermarks drawn the voices, the genes and the drawn beats' ``tags``, the speaker labels (one
    depends on who spoke before), and for its cutaways the source texts of its translated beats."""
    from vidgen.overlays import overlay_entries
    from vidgen.transitions import effective

    if video is None or _reads_whole_video(extension_source) or overlays_follow_video(project, spec.id):
        return video
    config = project.config
    drawn = _drawn_scenes(project, spec)
    first = last = [s.id for s in config.scenes].index(spec.id)
    if first + 1 < len(config.scenes) and effective(config, first + 1).type != "cut":
        last += 1
        if len(drawn) > 1 and drawn[1].references and config.citations.show == "card":
            last += 1   # the next scene's card is timed from its end, which the transition after it may move
    part = {"scenes": video["scenes"][first : last + 1]}
    if not any(entry.selects(scene) for entry in overlay_entries(project)[0] for scene in drawn):
        return part
    beats = {beat.id for scene in drawn for beat in scene.beats}
    part["tags"] = {beat_id: label for beat_id, label in project.speaker_tags("name").items() if beat_id in beats}
    if any(entry.config.type == "cutaways" and entry.selects(spec) for entry in overlay_entries(project)[0]):
        sources = {beat.id: video["sources"][beat.id] for beat in spec.beats if beat.id in video.get("sources", {})}
        part |= {"sources": sources} if sources else {}
    return {**part, **{key: video[key] for key in ("voices", "voice_order", "genes") if key in video}}


def _lyrics_inputs(project: Project) -> dict[str, Any]:
    """With a ``lyrics`` overlay: the scenes and start of the music it follows, and the files the
    scenes' own overlays name (a crossfade draws the next scene's lyrics; the video's overlays
    are in "config"). Nothing else of the music moves lyrics. Empty without lyrics."""
    from vidgen.overlays import overlay_entries

    if not any(_is_overlay(entry, ("lyrics",), "vidgen.scenes.lyrics", "Lyrics") for entry in overlay_entries(project)[0]):
        return {}
    files = _named_files(project, [s.overlays for s in project.config.scenes], set())
    return {"lyrics_music": [[cue.start, cue.from_, cue.to] for cue in project.config.music_cues], **({"lyrics_files": files} if files else {})}


def _clip_inputs(project: Project) -> dict[str, Any]:
    """With a ``picture_in_picture`` or ``side_picture`` overlay: the files the scenes' own overlays
    name, as with lyrics. Empty without them."""
    from vidgen.overlays import overlay_entries

    types = {"picture_in_picture": "PictureInPicture", "side_picture": "SidePicture"}
    if not any(_is_overlay(entry, (name,), f"vidgen.scenes.{name}", cls) for entry in overlay_entries(project)[0] for name, cls in types.items()):
        return {}
    files = _named_files(project, [s.overlays for s in project.config.scenes], set())
    return {"clip_files": files} if files else {}


def _is_class_or_subclass(cls: type, module: str, name: str) -> bool:
    """Whether ``cls`` is the class ``name`` of ``module`` or derives from it (told by its bases,
    so ``module`` is not imported)."""
    return any(base.__module__ == module and base.__name__ == name for base in cls.__mro__)


def _is_overlay(entry: OverlayEntry, builtins: tuple[str, ...], module: str, cls: str) -> bool:
    """Whether the overlay's type derives from the class ``cls`` of ``module``, as the types
    ``builtins`` do (told by name while no type is registered)."""
    if entry.kind is None:
        return entry.config.type in builtins
    return _is_class_or_subclass(entry.kind.cls, module, cls)


def _name_tag_voices(project: Project, spec: SceneConfig, extension_source: str) -> dict[str, list[Any]]:
    """What the name tags of an isometric place show of each voice that a character may speak in
    during the scene: its label, and its colour or (its default colour) its position in ``voices:``.
    A ``say`` action or an extension (:func:`_makes_characters_speak`) may let any character speak."""
    from vidgen import registry
    from vidgen.cartoon.cast import beat_voice

    entry = registry.find(spec.type)
    on_stage = spec.type == "stage" if entry is None else _is_class_or_subclass(entry.cls, "vidgen.scenes.stage", "Stage")
    iso = spec.params.get("iso")
    if not on_stage or not isinstance(iso, dict) or iso.get("name_tags") is False:
        return {}
    config = project.config
    spoken = {character.voice for character in config.characters}
    if not _makes_characters_speak(extension_source) and not any(act.action == "say" for beat in spec.beats for act in beat.actions):
        spoken &= {beat_voice(spec, beat) for beat in spec.beats}
    return {name: [voice.label, index if voice.color is None else voice.color]
            for index, (name, voice) in enumerate(config.voices.items()) if name in spoken}


def _caption_contrast(project: Project, spec: SceneConfig) -> float | None:
    """The contrast ratio the captions and lyrics drawn in the scene's render keep (its own, and
    the next scene's during a crossfade); ``None`` without any or at the rule's default."""
    from vidgen.overlays import overlay_entries

    ratio = project.config.lint.rules.contrast.min_ratio
    if ratio == ContrastRule().min_ratio:
        return None

    captions = [entry for entry in overlay_entries(project)[0]
                if _is_overlay(entry, ("captions", "lyrics"), "vidgen.scenes.captions", "TimedText")]
    return ratio if any(entry.selects(scene) for entry in captions for scene in _drawn_scenes(project, spec)) else None


def _next_scene(project: Project, scene_id: str) -> Any:
    """The scene after ``scene_id`` (``None`` for the last)."""
    scenes = project.config.scenes
    i = [s.id for s in scenes].index(scene_id)
    return scenes[i + 1] if i + 1 < len(scenes) else None


def _next_transition(project: Project, scene_id: str) -> Any:
    """The transition into the scene after ``scene_id`` with what limits its length (that
    scene's duration, beats, pauses, MP3s, interrupted lines' word times and fade-out); a cut alone, and ``None`` for the last scene."""
    from vidgen.transitions import effective

    config = project.config
    ids = [s.id for s in config.scenes]
    i = ids.index(scene_id)
    if i + 1 >= len(ids):
        return None
    t = effective(config, i + 1)
    if t.type == "cut":
        return "cut"
    after = config.scenes[i + 1]
    # a crossfade's or fade's length is limited by the next scene's own length (its beats)
    beats = [[b.id, _stat(project.audio_dir / f"{b.id}.mp3"), b.text] for b in after.beats]
    optional = [part for part in (_joins(after), _set_timing(project, after), _alignments(project, sorted(_cut_on_a_word(after)))) if part]
    return [t.model_dump(mode="json"), after.duration, beats, *optional]


def _value_sources(project: Project, spec: SceneConfig) -> dict[str, list[Any]]:
    """Scene id -> ``[type, params]`` of the scenes whose results the scene's ``symbols`` take
    (``from_scene: <id>`` or ``<id>.<result>``), directly or through one another."""
    scenes = {s.id: s for s in project.config.scenes}
    found: dict[str, list[Any]] = {}
    waiting = [spec]
    while waiting:
        symbols = waiting.pop().params.get("symbols")
        for symbol in symbols if isinstance(symbols, list) else []:
            reference = symbol.get("from_scene") if isinstance(symbol, dict) else None
            source = scenes.get(reference.partition(".")[0].strip()) if isinstance(reference, str) else None
            if source is not None and source.id != spec.id and source.id not in found:
                found[source.id] = [source.type, source.model_dump(mode="json", include={"params"})["params"]]
                waiting.append(source)
    return found


def scene_fingerprint(project: Project, scene_id: str, overlays: Any = None, with_opened: bool = True) -> str:
    """A hex digest of everything (that schu-video-generator knows of) the render of ``scene_id`` depends on.
    ``overlays``: the project's :func:`_overlay_inputs`, slow to make for each of many scenes.
    ``with_opened``: see :func:`fingerprint_inputs`."""
    return fingerprint_digest(fingerprint_inputs(project, scene_id, overlays, with_opened))


def fingerprint_digest(inputs: dict[str, Any]) -> str:
    """The hex digest of :func:`fingerprint_inputs`."""
    text = json.dumps(inputs, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


#: A section with more parts than this is recorded as one digest: timings stay small.
MAX_RECORDED_PARTS = 500


def _short_digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()[:8]


def input_digests(inputs: dict[str, Any]) -> dict[str, Any]:
    """Short digests of the parts of :func:`fingerprint_inputs`, by section (``params``, ``beats``,
    ``files``, ``config``...) and there by name. A render records them only to say later what
    changed (:mod:`vidgen.render.reasons`); whether anything did is the fingerprint's to tell."""
    rest = dict(inputs)
    scene, audio = dict(rest.pop("scene")), rest.pop("audio")
    web = dict(rest.pop("web", {}))
    web.pop("kind", None)   # page or script: the params say so
    if "carry" in rest:
        scene["carry"] = rest.pop("carry")
    files: dict[str, list[Any]] = {}   # a file may be told by its date and, loaded by a page, by its contents
    for named in ({f"assets/{rel}": stat for rel, stat in rest.pop("assets").items()},
                  *(rest.pop(section, {}) for section in ("included_files", "fonts", "named_files")),
                  {web.pop("path"): web.pop("sha256")} if "path" in web else {}, web.pop("loaded", {}), rest.pop("opened", {})):
        for rel, state in named.items():
            files.setdefault(rel, []).append(state)
    by_beat = [rest.pop(section, {}) for section in ("emphasis", "joins", "voice_sounds")]
    sounds = [audio, rest.pop("visemes", {}), web.pop("align", {})]
    word_times = rest.pop("word_times", {})
    beats = {beat["id"]: [beat, *(part.get(beat["id"]) for part in by_beat)] for beat in scene.pop("beats")}
    sections = {
        **rest,
        "params": scene.pop("params"),
        "scene": scene,
        "beats": beats,
        # only a beat with word times gets one more part, so the others' digests stay those recorded without any
        "audio": {beat_id: [*(part.get(beat_id) for part in sounds), *([word_times[beat_id]] if beat_id in word_times else [])] for beat_id in beats},
        "files": files,
        **({"web": web} if web else {}),
    }
    return {
        section: {str(name): _short_digest(part) for name, part in value.items()}
        if isinstance(value, dict) and len(value) <= MAX_RECORDED_PARTS else _short_digest(value)
        for section, value in sections.items()
    }


def _transcript_inputs(project: Project, spec: SceneConfig) -> dict[str, str | None]:
    """Hash each file a terminal comparison reads. Validation reports unreadable or invalid inputs."""
    from vidgen.scenes.terminal_transcript import TranscriptSource

    digests: dict[str, str | None] = {}
    for side in ("left", "right"):
        try:
            rel = TranscriptSource.model_validate(spec.params.get(side)).path
            if rel is not None:
                path = project.root / rel
                digests[side] = _contents_digest([path], project.root) if path.is_file() else None
        except (OSError, ValueError):
            digests[side] = None
    return digests


def _web_records(project: Project, scene_id: str) -> list[Path]:
    """The records of a ``web`` scene's clips (final and preview renders of this project)."""
    from vidgen.web.loaded import record_path

    return [record_path(project.render_dir(preview) / "web", scene_id) for preview in (False, True)]


def _web_inputs(project: Project, spec: SceneConfig) -> dict[str, Any]:
    """A ``web`` scene's part: its page or script file, the files its clips' pages loaded (their
    contents now) and its beats' stored alignments."""
    from vidgen.web.entry import entry_digest, served_params, served_root
    from vidgen.web.loaded import current_loaded, recorded_loaded

    paths = [rel for record in _web_records(project, spec.id) for rel in recorded_loaded(record)]
    root = served_root(project)
    data = {
        **entry_digest(root, served_params(project, spec.params)),
        "loaded": current_loaded(root, paths),
        "align": {beat.id: _stat(project.audio_dir / f"{beat.id}.align.json") for beat in spec.beats},
    }
    music = _web_music(project, spec)
    if music is not None:   # left out without music_data:, so other web scenes keep their fingerprints
        data["music"] = music
    return data


def _wants_film(spec: SceneConfig) -> bool:
    """Whether a ``web`` scene's page is given the film's times (``film_data:`` in its params, or by its type's default)."""
    from vidgen import registry

    if "film_data" in spec.params:
        return bool(spec.params["film_data"])
    entry = registry.find(spec.type)
    model = entry.params_model if entry is not None else None
    field = model.model_fields.get("film_data") if model is not None else None
    return field is not None and bool(field.default)


def _film_digest(project: Project) -> str | None:
    """The digest of the film's planned times at the video's frame rate, ``None`` when the project has none
    (``audio_only`` timed by its speech: it draws no page)."""
    from vidgen.film_timings import film_timings
    from vidgen.web.music import payload_digest

    try:
        return payload_digest(film_timings(project, project.config.format.fps))
    except VidgenError:
        return None


def _web_music(project: Project, spec: SceneConfig) -> str | None:
    """The key of the music data a ``web`` scene with ``music_data:`` is given (the music's settings and files and the planned timeline, at the video's frame
    rate, made without rendering any music), ``None`` without it or when the video plays none."""
    from vidgen.web.music import has_music, music_data_key, scene_music_settings

    try:
        settings = scene_music_settings(spec.params)
    except ValueError:
        return None
    if settings is None or not has_music(project.config):
        return None
    return music_data_key(project, project.config.format.fps, settings.bands)


def _recorded_opened(project: Project, scene_id: str) -> set[str]:
    """The files the scene's code opened in its last final and preview renders, as their timings record them."""
    from vidgen.render.worker import scene_timings_path
    from vidgen.web.loaded import read_record

    paths: set[str] = set()
    for preview in (False, True):
        render = (read_record(scene_timings_path(project, preview, scene_id)) or {}).get("render")
        opened = render.get("opened") if isinstance(render, dict) else None
        paths |= set(opened) if isinstance(opened, dict) else set()
    return paths


def _with_opened(inputs: dict[str, Any], project: Project, scene_id: str, drawn: Mapping[str, str | None]) -> dict[str, Any]:
    """``inputs`` with the section ``opened``: the contents of the files the scene's code opened, unless
    another section has the file. As ``drawn`` (this render's) first read them, else as ``inputs`` has
    them, else as they are now. No section without such files."""
    from vidgen.render.opened_files import contents_sha
    from vidgen.web.entry import served_root

    before, web = inputs.get("opened", {}), inputs.get("web", {})
    tracked = {*inputs.get("named_files", ()), *inputs.get("included_files", ())}
    if web:
        root = served_root(project)
        tracked |= {project_relative(root / rel, project.root) for rel in (web.get("path"), *web["loaded"]) if rel is not None}
    paths = sorted((_recorded_opened(project, scene_id) | set(drawn)) - tracked)
    opened = {rel: drawn[rel] if rel in drawn else before[rel] if rel in before else contents_sha(project.root / rel) for rel in paths}
    return {**{section: value for section, value in inputs.items() if section != "opened"}, **({"opened": opened} if opened else {})}


def drawn_inputs(
    inputs: dict[str, Any], project: Project, preview: bool, scene_id: str, opened: Mapping[str, str | None] | None = None,
) -> dict[str, Any]:
    """The inputs whose fingerprint a finished render records: :func:`fingerprint_inputs` taken when it
    started, with a ``web`` scene's loaded files as its page loaded them in this render (from
    its clip's record) and the files the scene's code ``opened`` as it read them (``None``: not
    recorded), so the next run compares them with the files as they are then."""
    if "web" in inputs:
        inputs = {**inputs, "web": {**inputs["web"], "loaded": _drawn_loaded(inputs["web"]["loaded"], project, preview, scene_id)}}
    return inputs if opened is None else _with_opened(inputs, project, scene_id, opened)


def _drawn_loaded(before: Mapping[str, str | None], project: Project, preview: bool, scene_id: str) -> dict[str, str | None]:
    """The files a ``web`` scene's page loaded as it loaded them in this render; those only its other
    render loaded as they were ``before`` it, else as they are now."""
    from vidgen.web.entry import served_root
    from vidgen.web.loaded import current_loaded, record_path, recorded_loaded

    drawn = recorded_loaded(record_path(project.render_dir(preview) / "web", scene_id))
    paths = sorted({rel for record in _web_records(project, scene_id) for rel in recorded_loaded(record)})
    now = current_loaded(served_root(project), [rel for rel in paths if rel not in drawn and rel not in before])
    return {rel: drawn[rel] if rel in drawn else before[rel] if rel in before else now[rel] for rel in paths}


def fingerprint_inputs(project: Project, scene_id: str, overlays: Any = None, with_opened: bool = True) -> dict[str, Any]:
    """What :func:`scene_fingerprint` digests (a JSON-able mapping). ``with_opened``: with the files the
    scene's code opened, which only its render knows (also those of a scene it carries objects from)."""
    spec = project.scene(scene_id)
    # Lint settings cannot change pixels or timing (except the readable text size scenes use and
    # the contrast captions keep, "caption_contrast" below):
    # editing them must not make renders stale.
    # The pronunciation changes only the audio (tracked below) and, with overlays, the captions'
    # word times (the spoken texts are in "overlays"); editing it must not re-render every scene.
    # Named voices and subtitle settings change only audio and, with overlays, captions
    # (and the name tags of an isometric place: "name_tags" below).
    # Music and the final mix are added when the video is joined: no pixels, no timing
    # (so is the SoundFont composed music is played with).
    # So are the MP4's chapters and tags, the YouTube chapter list, the upload texts and the thumbnail.
    # A translation file's texts are already in the config; its path changes nothing.
    # Speech to text (`vidgen readback`) only reads the audio.
    # `imagegen` stays in: it decides which generated picture (or placeholder) a scene shows;
    # the pictures themselves are files under assets/.
    # `include` files are already merged into the config, and each scene's set into its params:
    # the file names and the unused sets change nothing.
    excluded = {
        "scenes", "variants", "lint", "pronunciation", "pronunciation_file", "pronunciation_defaults", "voices", "subtitles", "music", "audio", "score",
        "chapters", "metadata", "publish", "thumbnail", "translations", "stt", "include", "sets", "soundfont",
        # citations change pixels only on scenes with references ("citations" below)
        "citations",
        # a draft's size and frame rate: only drafts use them, checked like any format
        "draft",
        # spoken credits and a cold open are already scenes; audio_output is the audio-only file
        "credits", "cold_open", "audio_output",
        # generated video: the provider, budget and key settings, the style sheet, the subjects' sheet panels; the clips are files
        "videogen", "style_sheet", "subjects",
        # how long the video should be: only checked
        "length",
        # where web pages are served from: the page's files are in "web" (_web_inputs)
        "web_root",
    }
    extension_source = _extension_source(project)
    excluded |= _unread_settings(extension_source)
    if project.config.cut is not None:
        # a cut is already applied to the scenes (and its hook to the overlays, its end
        # card to the scenes): a change for one scene must not re-render the others. Left in
        # (null) without a cut, so other projects' renders stay current.
        excluded.add("cut")
    # characters' reference sheets are inputs of generated shots, not of renders
    # deleting the frames clips after a render, and encoding the joined film, change no scene (`render.intermediate` can)
    # the limit of a `vidgen tts` run changes no audio; `trim` and `level_lines` are left out when they are off, so those renders stay current
    unread_narration = {"max_paid_chars", *(key for key in ("trim", "level_lines") if not getattr(project.config.narration, key))}
    config = project.config.model_dump(mode="json", exclude={**dict.fromkeys(excluded, True), "characters": {"__all__": {"reference_sheet"}},
                                                             "render": {"keep_intermediates", "crf", "max_mb"}, "narration": unread_narration})
    assets = project.root / "assets"
    # generated clips reach renders only as takes ("generated" below); music files are mixed at
    # the join, and count only for the scenes that name them ("named_files" below); no scene reads
    # the kept replies of image providers and the pictures new ones replaced
    untracked_assets = [assets / "generated_video"]
    if not _reads_music_files(extension_source):
        untracked_assets.append(project.root / PROJECT_MUSIC_DIR)
    asset_files = {path.relative_to(assets).as_posix(): path for path in _files(assets)
                   if path.parent.name not in (RECEIVED_DIR, REPLACED_DIR) and not any(path.is_relative_to(folder) for folder in untracked_assets)}
    from vidgen.extensions import has_extension_code
    from vidgen.render.asset_use import unused_assets

    # asked of the loader, not of extension_source, which misses packages behind a symbolic link
    extended = has_extension_code(project)
    unused = set() if extended else unused_assets(project, spec, asset_files)
    data: dict[str, Any] = {
        "fingerprint": FINGERPRINT_VERSION,
        "vidgen": __version__,
        "vidgen_source": vidgen_source_digest(),
        "config": config,
        "readable": project.config.lint.rules.min_font.min_size,
        # A scene's `chapter:` only matters to overlays (in "overlays" below when there are any).
        # a scene's and a beat's ambience and a beat's motif are mixed when the video is joined: no pixels, no timing
        "scene": spec.model_dump(mode="json", exclude={"lint_ignore": True, "chapter": True, "music": True, "carry": True, "set": True,
                                                       "references": True, "figure_credit": True, "ambience": True,
                                                       "beats": {"__all__": {*JOIN_KEYS, "reveals", "music_pause", "cite", "ambience", "motif", "generated_shot"}}}),
        "audio": {beat.id: _stat(project.audio_dir / f"{beat.id}.mp3") for beat in spec.beats},
        "extensions": [_contents_digest(_files(folder, ".py"), folder) for folder in project.extension_dirs],
        # a scene asks which sounds sfx/ has (a file replaces a built-in sound), so their names count
        "assets": {rel: None if rel in unused else _stat(path) for rel, path in asset_files.items()
                   if rel not in unused or rel.startswith("sfx/")},
        "overlays": _scene_overlay_inputs(project, spec, _overlay_inputs(project) if overlays is None else overlays, extension_source),
        # the transition out of the scene changes its end: held instead of faded, faded to a
        # colour, or held longer
        "next_transition": _next_transition(project, scene_id),
    }
    after = _next_scene(project, scene_id)
    if has_citations([spec] + ([after] if after is not None else [])):
        # this scene's citations (or the next scene's, drawn in a crossfade) are numbered across
        # the video; scenes without citations on either side keep their fingerprints
        data["citations"] = {
            "settings": project.config.citations.model_dump(mode="json"),
            "scenes": [s.model_dump(mode="json", include={"id": True, "references": True, "figure_credit": True, "beats": {"__all__": {"id", "cite"}}})
                       for s in project.config.scenes if s.references or s.figure_credit is not None or s.id == scene_id],
        }
    if after is not None and (project.config.host is not None or spec.host is not None or after.host is not None):
        # a host the next scene shows unchanged stays in this scene's fade-out
        data["next_host"] = [after.type, after.model_dump(mode="json", include={"host"})]
    named = [path for path in project.files_named_by_includes if not path.resolve().is_relative_to(assets.resolve())]
    if named:
        # SVGs and pictures an include: file names outside assets/, e.g. a shared folder's
        data["included_files"] = {project_relative(path, project.root): _stat(path) for path in named}
    marked = {beat.id: beat.marked_text for beat in spec.beats if beat.marked_text != beat.text}
    if marked:
        # *word* marks are taken out of the beat's text but steer automatic gestures
        data["emphasis"] = marked
    if spec.cut_places is not None:
        # which of its steps are on screen when a kept beat starts
        data["cut_places"] = {"kept": list(spec.cut_places.kept), "of": spec.cut_places.of}
    if spec.full_reveals is not None:
        # how many steps each beat shows, also of the beats a cut leaves out
        data["reveals"] = list(spec.full_reveals)
    joins = _joins(spec)
    if joins:
        # overlapping and interrupting lines change the beats' times and their voices
        data["joins"] = joins
    after_lines = {beat.id: moments for beat in spec.beats if (moments := [[k, act.after_line] for k, act in enumerate(beat.actions) if act.after_line is not None])}
    if after_lines:
        # a translated beat's actions in the pause after its line: "scene" has the line's end for them
        data["after_lines"] = after_lines
    staged = _staging(project, spec)
    if staged:
        # pans and rooms are in the scene's sound; the voices' and audio's settings are
        # left out of "config" above
        data["staging"] = staged
    effect_rooms = _effect_rooms(project, spec, extension_source)
    if effect_rooms:
        data["effect_rooms"] = effect_rooms
    sounds = {beat.id: [list(s) for s in beat.voice_sounds] for beat in spec.beats if beat.voice_sounds}
    if sounds:
        # [laugh] marks are taken out of the text but make sounds, faces and mouths
        data["voice_sounds"] = sounds
    levels = _line_gains(project, spec)
    if levels:
        # how much louder or quieter than `level_lines` they play; the voices' own emotions are not in "config" above
        data["line_gains"] = levels
    name_tags = _name_tag_voices(project, spec, extension_source)
    if name_tags:
        data["name_tags"] = name_tags
    caption_contrast = _caption_contrast(project, spec)
    if caption_contrast is not None:   # left out at the default, so those renders stay current
        data["caption_contrast"] = caption_contrast
    fonts = {path.relative_to(project.root).as_posix(): _stat(path) for path in project_font_files(project.root)}
    if fonts:
        data["fonts"] = fonts  # the project's own fonts: any scene's text may be drawn in one
    missing_fonts = missing_theme_fonts(project)
    if missing_fonts:   # text drawn in a fallback font until they are installed
        data["missing_fonts"] = missing_fonts
    if project.config.characters:
        # a character's mouth follows the beat's viseme track, stored or built from its alignment
        data["visemes"] = {
            beat.id: [_stat(project.audio_dir / f"{beat.id}.visemes.json"), _stat(project.audio_dir / f"{beat.id}.align.json")]
            for beat in spec.beats
        }
    # continuity: what the next scene carries changes how this one fades out;
    # what this scene carries in is the end of the scene before (its render's inputs)
    carried_out = carry.carried_out(project.config, scene_id)
    if carried_out:
        data["next_carry"] = [str(e) for e in carried_out]
    before = carry.carried_from(project.config).get(scene_id)
    if before is not None:
        data["carry"] = [str(e) for e in spec.carry]
        data["carry_from"] = scene_fingerprint(project, before, with_opened=with_opened)
    index = [s.id for s in project.config.scenes].index(scene_id)
    if spec.transition is None and project.config.transition is not None and project.config.transition.type != "cut":
        # the video's transition leads into every scene but the first
        data["incoming"] = index > 0
    if "$" in str(spec.params) and shutil.which("latex") is None:
        data["missing_latex"] = True   # a $formula$ in a text is drawn as plain characters
    value_sources = _value_sources(project, spec)
    if value_sources:
        data["from_scenes"] = value_sources
    if index > 0 and spec.params.get("match_previous"):
        # a clip matched to the clip of the scene before reads that clip's last
        # shown frame: that scene's render inputs and its clip file, wherever it is; not the files its
        # code opened, which are unknown while both are rendered at once
        previous = project.config.scenes[index - 1]
        clip = previous.params.get("path")
        data["match_previous"] = [scene_fingerprint(project, previous.id, with_opened=False), _stat(project.root / clip) if isinstance(clip, str) else None]
    if spec.type == "terminal_compare":
        transcripts = _transcript_inputs(project, spec)
        if transcripts:
            data["transcripts"] = transcripts
    from vidgen.web.entry import is_web_type

    if is_web_type(spec.type):
        # the page or script file a web scene names and the files its page loaded;
        # also for an extension's scene type that subclasses Web (Step 341)
        data["web"] = _web_inputs(project, spec)
        if _wants_film(spec):
            data["film_times"] = _film_digest(project)
    if data["overlays"] is None and "visemes" not in data and "web" not in data:   # each of them has the alignments
        word_times = _word_times(project, spec, extension_source)
        if word_times:
            data["word_times"] = word_times
    # "transcripts" and "web" track the files in these scene types' params by content
    params_tracked = spec.type == "terminal_compare" or "web" in data
    scene = {key: value for key, value in data["scene"].items() if key != "params" or not params_tracked}
    tracked = {f"assets/{rel}" for rel in data["assets"]} | set(data.get("included_files", ())) | set(fonts)
    tracked |= {project_relative(path, project.root) for folder in project.extension_dirs for path in _files(folder, ".py")}
    named_files = _named_files(project, [data["config"], scene], tracked)
    if params_tracked:
        # a scene type's Python may read a music file its params name, which no page loads
        in_params = _named_files(project, [spec.params], tracked)
        named_files |= {rel: stat for rel, stat in in_params.items() if Path(rel).is_relative_to(PROJECT_MUSIC_DIR)}
    if named_files:
        data["named_files"] = named_files
    from vidgen.videogen.compose import scene_placements

    placed = scene_placements(project, scene_id)
    if placed:
        # generated takes laid over beats: the take files, where and how they go
        data["generated"] = [p.fingerprint(project.root) for p in placed]
    return _with_opened(data, project, scene_id, {}) if extended and with_opened else data
