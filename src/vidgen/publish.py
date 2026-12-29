"""``vidgen publish``: the final video's upload texts (title, description, tags) in one text file,
and a checklist of what is still missing. Nothing is uploaded and no address is opened."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from vidgen import extensions
from vidgen.chapter_export import chapter_from_json, clean_title, video_tags, youtube_list, youtube_problems, youtube_time
from vidgen.errors import VidgenError
from vidgen.imagegen import scene_images
from vidgen.next_command import render_command, thumbnail_command, translate_template_command, tts_command
from vidgen.output_guard import refuse_overwriting_sources
from vidgen.project import Project
from vidgen.render.join_inputs import changed_join_inputs
from vidgen.render.pipeline import description_sources, joined_video, last_join, outdated_video_note, stored_warnings
from vidgen.text_units import estimated_words
from vidgen.translated_files import outdated_file_warnings
from vidgen.translation import _few, has_own_translations, is_in_other_language, source_language_texts, untranslated_warnings
from vidgen.tts.cache import BeatAudioStatus, audio_status, mp3_path, recording_warnings, voicing_commands
from vidgen.videogen.compose import credit_line as footage_line
from vidgen.videogen.compose import mock_takes, mock_takes_text
from vidgen.videoplan import Chapter, video_chapters
from vidgen.written_texts import write_text_keeping_edits

# YouTube's limits, read on 2026-12-24.
# https://developers.google.com/youtube/v3/docs/videos (title, description, tags)
MAX_TITLE = 100
MAX_DESCRIPTION = 5000
MAX_TAGS = 500   # all tags together, counted by tags_length
# https://support.google.com/youtube/answer/6390658
MAX_HASHTAGS = 60   # with more, YouTube ignores all of them
# https://support.google.com/youtube/answer/72431
MAX_THUMBNAIL_BYTES = 50 * 1024 * 1024

#: What a title or description may not hold, with the words around it.
_NOT_ALLOWED = re.compile(r".{0,20}[<>].{0,20}")
#: A hashtag in a text (not the ``#part`` of a URL).
_HASHTAG = re.compile(r"(?<!\S)#\w")
#: When YouTube asks for the disclosure: https://support.google.com/youtube/answer/14328491
_DISCLOSURE = "say yes only when realistic pictures, sound or people were made or changed; drawn animation needs none"

Status = Literal["ok", "warning", "error", "reminder"]


@dataclass(frozen=True)
class PublishTexts:
    """The texts to paste; the title is one line."""

    title: str
    description: str
    tags: list[str]

    def file_text(self) -> str:
        """The text file: each text under a line that names its field on the platform."""
        fields = (("TITLE", self.title), ("DESCRIPTION", self.description), ("TAGS", ", ".join(self.tags)))
        return "\n\n".join(f"=== {name} ===\n{text}" for name, text in fields if text) + "\n"


@dataclass(frozen=True)
class PublishCheck:
    """One line of the checklist. An ``error`` stops an upload or loses a text; a ``reminder`` is for the person who uploads."""

    name: str
    status: Status
    message: str

    def to_json(self) -> dict[str, str]:
        """``{name, status, message}``."""
        return {"name": self.name, "status": self.status, "message": self.message}

    def __str__(self) -> str:
        return f"{self.status:<9} {self.name}: {self.message}"


@dataclass(frozen=True)
class PublishResult:
    """The file written, its texts and the checklist."""

    path: Path
    texts: PublishTexts
    checks: list[PublishCheck]

    @property
    def failed(self) -> bool:
        """Whether a check is an error."""
        return any(check.status == "error" for check in self.checks)


@dataclass(frozen=True)
class Film:
    """The final video's file (which may not exist) and, when it is there, its combined timings and the
    :data:`~vidgen.render.join_inputs.PARTS` that changed since it was joined."""

    path: Path
    timings: dict[str, Any] | None
    checks: list[PublishCheck]
    changed_join_inputs: Sequence[str] = ()


# ----- the texts ---------------------------------------------------------------------------------


def publish_texts(project: Project, chapters: Sequence[Chapter]) -> PublishTexts:
    """The upload texts with ``chapters`` (as published; none: no list) in the description."""
    publish, tags = project.config.publish, video_tags(project.config)
    blocks = [
        publish.description or tags.get("description", ""),
        "\n".join(f"{link.label}: {link.url}" if link.label else link.url for link in publish.links),
        youtube_list(chapters),
        "\n".join(publish.credits),
        *description_sources(project),
        " ".join(f"#{tag}" for tag in publish.hashtags),
    ]
    description = "\n\n".join(block.strip() for block in blocks if block.strip())
    return PublishTexts(clean_title(publish.title or tags["title"]), description, list(publish.tags))


def tags_length(tags: Sequence[str]) -> int:
    """The characters of ``tags`` as YouTube counts them: a separator between two tags, and quotation
    marks around a tag with a space."""
    return sum(len(tag) + (2 if " " in tag else 0) for tag in tags) + max(0, len(tags) - 1)


# ----- the checks --------------------------------------------------------------------------------


def _final_render_command(project: Project) -> str:
    return render_command(project.config_file, variant=project.variant, output_dir=project.output_dir_override)


def final_film(project: Project) -> Film:
    """The final video of ``project``, with a check that is ``ok`` only when it is up to date and its timings are known."""
    path, timings, note = project.output_path(), None, None
    try:
        join = last_join(project, False)
        if join is not None:
            _, timings = join
            path, note = joined_video(project, False, timings)
    except VidgenError as exc:
        return Film(path, None, [PublishCheck("video", "error", str(exc))])
    if not path.is_file():
        return Film(path, None, [PublishCheck("video", "error", f"no final render {path.name}; run `{_final_render_command(project)}`")])
    if timings is None:
        message = f"{path.name} is there, but build/ has no record of its render: vidgen cannot tell whether it is up to date"
        return Film(path, None, [PublishCheck("video", "warning", message)])
    notes = [message for message in (note, outdated_video_note(project, timings, path)) if message is not None]
    checks = [PublishCheck("video", "warning", message) for message in notes]
    checks = checks or [PublishCheck("video", "ok", f"{path.name} ({youtube_time(timings['duration'])})")]
    return Film(path, timings, checks, changed_join_inputs(project, timings))


def _scene_checks(film: Film) -> list[PublishCheck]:
    """A warning for each one its scenes' renders gave (:func:`~vidgen.render.pipeline.stored_warnings`)."""
    checks = []
    for scene in () if film.timings is None else film.timings["scenes"]:
        for message in stored_warnings(scene):
            where = "" if message.startswith("scene '") else f"scene '{scene['id']}': "
            checks.append(PublishCheck("scenes", "warning", f"{where}{message}"))
    return checks


def _voicing_commands(project: Project, statuses: Sequence[BeatAudioStatus]) -> str:
    """The commands that make the film with every voice, as text: :func:`voicing_commands`, then the render."""
    return ", then ".join(f"`{command}`" for command in [*voicing_commands(project, statuses), _final_render_command(project)])


def _length_source(project: Project, beat: dict[str, Any]) -> str | None:
    """Where the render took the length of ``beat`` (an entry of ``timings.json``) from: ``audio``,
    ``estimate`` or, when nothing tells, ``None``. An older vidgen recorded no ``source``: a beat
    exactly as long as its word-count estimate had no MP3 then, even if it has one now."""
    if "source" in beat:
        return beat["source"]
    estimate = estimated_words(beat["text"]) / project.config.narration.words_per_second
    if abs(beat["end"] - beat["start"] - estimate) < 5e-6:   # both times are rounded to 1 µs
        return "estimate"
    return "audio" if mp3_path(project.audio_dir, beat["id"]).is_file() else None


def _voice_checks(project: Project, film: Film) -> list[PublishCheck]:
    """Whether the film has the voice of each of its beats, as its render recorded it; none without a
    record of the render or, in a film with sound, without narrated beats."""
    if film.timings is None:
        return []
    beats = [beat for scene in film.timings["scenes"] for beat in scene["beats"]]
    is_meant = project.config.publish.no_voice
    statuses = audio_status(project)
    run = f"run {_voicing_commands(project, statuses)}"
    if film.timings.get("audio") is False:
        if is_meant:
            return [PublishCheck("voice", "ok", f"none, as publish.no_voice says; {film.path.name} was rendered with --no-audio and has no other sound either")]
        message = f"{film.path.name} was rendered with --no-audio; {run}, or set publish.no_voice: true if that is meant"
        return [PublishCheck("voice", "error" if beats else "warning", message)]
    if not beats:
        return []
    sources = {beat["id"]: _length_source(project, beat) for beat in beats}
    silent = [beat_id for beat_id, source in sources.items() if source == "estimate"]
    unknown = [beat_id for beat_id, source in sources.items() if source is None]
    outdated_ids = {status.beat_id for status in statuses if status.state == "stale" and status.moved_from is None}
    outdated = [beat_id for beat_id, source in sources.items() if beat_id in outdated_ids and source != "estimate"]
    checks = []
    if silent and not is_meant:
        message = f"no voice in {film.path.name} for {_few(silent)}; {run}, or set publish.no_voice: true if that is meant"
        checks.append(PublishCheck("voice", "error", message))
    if unknown and not is_meant:
        message = f"no recording of {_few(unknown)}, and {film.path.name} does not say whether it has the voice; to be sure, {run}"
        checks.append(PublishCheck("voice", "warning", message))
    if outdated:
        checks.append(PublishCheck("voice", "warning", f"the recording of {_few(outdated)} is of an older text or voice; {run}"))
    checks += [PublishCheck("voice", "warning", message) for message in recording_warnings(project, statuses)]
    if checks:
        return checks
    voiced = len(beats) - len(silent) - len(unknown)
    if voiced == len(beats):
        return [PublishCheck("voice", "ok", f"{voiced} beat{'' if voiced == 1 else 's'}")]
    return [PublishCheck("voice", "ok", f"{f'{voiced} of {len(beats)} beats' if voiced else 'none'}, as publish.no_voice says")]


def _translation_checks(project: Project) -> list[PublishCheck]:
    """Whether the texts of a variant in another language than the base config are translated from the source
    texts of now; none for another project."""
    if not is_in_other_language(project):
        return []
    with extensions.project_session(project):
        in_source, total = source_language_texts(project.base_project, project)
    reworded = project.translation.reworded if project.translation is not None and has_own_translations(project) else {}
    other_numbers = [key for key, change in reworded.items() if change.numbers_differ]
    reworded_only = [key for key in reworded if key not in other_numbers]
    template = translate_template_command(project.config_file, variant=project.variant)
    voicing = [] if project.config.publish.no_voice else [tts_command(project.config_file, force=False, variant=project.variant)]
    remake = ", then ".join(f"`{command}`" for command in [*voicing, _final_render_command(project)])
    checks = [
        PublishCheck("translation", "error", f"{message}; a beat that stays the same needs a translation equal to its source; after translating, run {remake}")
        for message in untranslated_warnings(project)
    ]
    if other_numbers:
        message = f"the source now has other numbers than when it was translated: {_few(other_numbers)}; correct the translation, run `{template}`, delete its `stale: true`, then run {remake}"
        checks.append(PublishCheck("translation", "error", message))
    if reworded_only:
        message = f"the source changed a little since it was translated: {_few(reworded_only)}; check the translation (`vidgen validate` shows the change), run `{template}`, then delete its `stale: true`"
        checks.append(PublishCheck("translation", "warning", message))
    if in_source:
        message = (
            f"on screen, in titles or in descriptions, {len(in_source)} of {total} texts are still in the source language ({project.base_config.language or 'en'}): {_few(in_source)}; "
            f"translate them (`{template}`), then render again; a text that stays the same, such as a name, needs a translation equal to its source"
        )
        checks.append(PublishCheck("translation", "warning", message))
    return checks or [PublishCheck("translation", "ok", f"all {total} texts are translated")]


def _chapters(project: Project, film: Film) -> tuple[list[Chapter], list[PublishCheck]]:
    """The chapters for the description (none when YouTube would ignore the list) and their checks."""
    if not project.config.chapters.youtube:
        return [], []
    if film.timings is None:
        chapters = list(video_chapters(project, intro=True))
    else:
        chapters = [chapter_from_json(chapter) for chapter in film.timings.get("chapters", [])]
    problems = youtube_problems(chapters)
    if problems:
        return [], [PublishCheck("chapters", "warning", f"left out of the description: {problem.removeprefix('chapters: ')}") for problem in problems]
    if not chapters:
        return [], []
    if film.timings is None:
        return chapters, [PublishCheck("chapters", "warning", "the times are planned ones, not the film's; run `vidgen publish` again after the render")]
    if "chapters" in film.changed_join_inputs:
        message = f"{len(chapters)} chapters, with the titles they had when {film.path.name} was joined; render again"
        return chapters, [PublishCheck("chapters", "warning", message)]
    return chapters, [PublishCheck("chapters", "ok", f"{len(chapters)} chapters")]


def _length_check(name: str, length: int, limit: int) -> PublishCheck:
    if length > limit:
        return PublishCheck(name, "error", f"{length:,} characters, {length - limit:,} over YouTube's limit of {limit:,}")
    return PublishCheck(name, "ok", f"{length:,} of {limit:,} characters")


def _pasted_text_checks(name: str, text: str, limit: int) -> list[PublishCheck]:
    """The errors of the title or the description, else one ``ok``."""
    checks = [_length_check(name, len(text), limit)]
    refused = _NOT_ALLOWED.search(text)
    if refused is not None:
        checks.append(PublishCheck(name, "error", f"YouTube takes no < or > in it: {refused[0]!r}"))
    return [check for check in checks if check.status == "error"] or checks


def _text_checks(texts: PublishTexts, has_own_text: bool) -> list[PublishCheck]:
    """The checks of the title, the description (``has_own_text``: with a text, not only lists), the tags and the hashtags."""
    checks = _pasted_text_checks("title", texts.title, MAX_TITLE)
    checks += _pasted_text_checks("description", texts.description, MAX_DESCRIPTION)
    if not has_own_text:
        checks = [check for check in checks if (check.name, check.status) != ("description", "ok")]
        checks.append(PublishCheck("description", "warning", "no text that says what the video is about; set publish.description"))
    if texts.tags:
        checks.append(_length_check("tags", tags_length(texts.tags), MAX_TAGS))
    else:
        checks.append(PublishCheck("tags", "warning", "none; set publish.tags"))
    hashtags = len(_HASHTAG.findall(f"{texts.title}\n{texts.description}"))
    if hashtags > MAX_HASHTAGS:
        checks.append(PublishCheck("hashtags", "warning", f"{hashtags} in the title and description; YouTube ignores them all when there are more than {MAX_HASHTAGS}"))
    return checks


def _subtitles_check(film: Film) -> PublishCheck:
    srt = film.path.with_suffix(".srt")   # the render writes it beside the video
    if srt.is_file():
        if "subtitles" in film.changed_join_inputs:
            return PublishCheck("subtitles", "warning", f"{srt.name} was written with other subtitle settings; render again")
        if b"-->" not in srt.read_bytes():
            return PublishCheck("subtitles", "warning", f"{srt.name} is empty: the film has no beats; if it has words in its sound or picture, "
                                "give them as subtitles: {file: assets/film.srt}")
        return PublishCheck("subtitles", "ok", f"{srt.name}: upload it with the video")
    return PublishCheck("subtitles", "warning", f"no {srt.name}; `vidgen render` writes it with the video")


def _translated_file_checks(project: Project, film: Film) -> list[PublishCheck]:
    """A warning for each translated subtitle file or dub track that does not fit the film any more."""
    messages = [] if film.timings is None else outdated_file_warnings(project, False, film.path, film.timings)
    return [PublishCheck("translated files", "warning", message) for message in messages]


def _thumbnail_check(project: Project, film: Film) -> PublishCheck:
    beside_film = [film.path.with_name(f"{film.path.stem}_thumbnail{suffix}") for suffix in (".jpg", ".png")]
    own = [project.thumbnail_path(suffix=suffix) for suffix in (".jpg", ".png")]
    picture = next((path for path in [*own, *beside_film] if path.is_file()), None)
    if picture is not None:
        size = picture.stat().st_size
        if size > MAX_THUMBNAIL_BYTES:
            limit = MAX_THUMBNAIL_BYTES // (1024 * 1024)
            return PublishCheck("thumbnail", "error", f"{picture.name} is {size / (1024 * 1024):.1f} MB; YouTube takes up to {limit} MB")
        return PublishCheck("thumbnail", "ok", picture.name)
    if project.config.thumbnail is not None:
        command = thumbnail_command(project.config_file, variant=project.variant, output_dir=project.output_dir_override)
        return PublishCheck("thumbnail", "warning", f"no {own[1].name}; run `{command}`")
    return PublishCheck("thumbnail", "reminder", "none: YouTube shows a frame of the video; `vidgen thumbnail` draws a card with the title")


def _footage_checks(project: Project) -> list[PublishCheck]:
    """An error when the film shows the mock provider's test clips; else nothing."""
    mocks = mock_takes(project)
    return [PublishCheck("footage", "error", f"the film {mock_takes_text(mocks)}, then render again")] if mocks else []


def _disclosure_check(project: Project) -> PublishCheck:
    has_generated = bool(footage_line(project)) or any(image.request.stored for image in scene_images(project))
    reason = "the film shows AI-generated pictures; " if has_generated else ""
    return PublishCheck("disclosure", "reminder", f"{reason}YouTube asks whether the video has altered or synthetic content; {_DISCLOSURE}")


# ----- the command -------------------------------------------------------------------------------


def write_publish(project: Project) -> PublishResult:
    """Write the upload texts of ``project``'s final video to :meth:`~vidgen.project.Project.publish_path`,
    also when a check fails; renders nothing."""
    if project.config.audio_only:
        raise VidgenError("vidgen publish: this project renders only sound (audio_only: true)")
    path = project.publish_path()
    refuse_overwriting_sources(project, [path])
    film = final_film(project)
    chapters, chapter_checks = _chapters(project, film)
    texts = publish_texts(project, chapters)
    has_own_text = bool(project.config.publish.description or project.config.metadata.description)
    checks = [
        *film.checks, *_scene_checks(film), *_voice_checks(project, film), *_translation_checks(project), *_text_checks(texts, has_own_text), *chapter_checks,
        _subtitles_check(film), *_translated_file_checks(project, film), _thumbnail_check(project, film), *_footage_checks(project), _disclosure_check(project),
    ]
    write_text_keeping_edits(project, False, path, texts.file_text())
    return PublishResult(path, texts, checks)


__all__ = ["Film", "PublishCheck", "PublishResult", "PublishTexts", "final_film", "publish_texts", "tags_length", "write_publish"]
