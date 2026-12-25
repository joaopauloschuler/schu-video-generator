"""``vidgen subtitles``: a language variant's translated subtitles for the base video.

The cues are the variant's beat texts at the times of the base video's ``timings.json``, written
beside the video as ``<output>[_preview].<language>.srt`` and ``.vtt`` (many players load a file
named that way by themselves). The narration is in another language, so no word times are read
from it: the words are estimated over each beat (over the full line of one that is interrupted).
The variant's ``subtitles:`` says whether and how the video's sounds are described.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vidgen.errors import VidgenError
from vidgen.export import source_video
from vidgen.fileio import write_text_atomic
from vidgen.output_guard import refuse_overwriting_sources
from vidgen.project import Project
from vidgen.render.pipeline import _render_command
from vidgen.sound_cues import heard_sounds, with_sounds
from vidgen.subtitles import cues_from_timings, format_srt
from vidgen.text_units import has_letter
from vidgen.transcripts import format_vtt
from vidgen.translation import _few, source_text_beats

log = logging.getLogger("vidgen.subtitles")


@dataclass(frozen=True)
class TranslatedVideo:
    """The rendered base ``video`` with its ``timings``, and a variant in another ``language`` whose
    beats fit it (:func:`translated_video`): the ids of the beats that have the source text
    (``untranslated``; ``stale``: the source changed since it was translated) and of those whose text
    changed since the video was rendered (``outdated``)."""

    video: Path
    timings: dict[str, Any]
    language: str
    untranslated: list[str]
    stale: list[str]
    outdated: list[str]

    def warn(self, verb: str) -> None:
        """Log a warning for each kind of beat; ``verb``: what a beat does with the source text."""
        if self.untranslated:
            log.warning("%d beat(s) are not translated and %s the source text: %s", len(self.untranslated), verb, _few(self.untranslated))
        if self.stale:
            log.warning(
                "%d beat(s) %s the source text because it changed since they were translated (stale): %s", len(self.stale), verb, _few(self.stale)
            )
        if self.outdated:
            log.warning("the video still says the old text of %s; render it again", _few(self.outdated))


@dataclass
class SubtitlesResult:
    """What :func:`write_translated_subtitles` wrote: the files, the ``source`` video, the
    ``language``, how many ``cues``, and the ids of the beats that show the source text
    (``untranslated``; ``stale``: the source changed since it was translated) and of those whose
    text changed since the video was rendered (``outdated``)."""

    srt: Path
    vtt: Path
    source: Path
    language: str
    cues: int
    untranslated: list[str]
    stale: list[str]
    outdated: list[str]


def _places(project: Project) -> list[str]:
    """Every scene id and ``<scene id>.<beat id>``, in video order."""
    return [place for scene in project.config.scenes for place in (scene.id, *(f"{scene.id}.{b.id}" for b in scene.beats))]


def _video_places(timings: dict[str, Any]) -> list[str]:
    """:func:`_places` of a rendered video."""
    return [place for scene in timings["scenes"] for place in (scene["id"], *(f"{scene['id']}.{b['id']}" for b in scene["beats"]))]


def _difference(wanted: list[str], found: list[str]) -> str:
    """How the places ``found`` differ from those ``wanted``."""
    missing = [p for p in wanted if p not in found]
    extra = [p for p in found if p not in wanted]
    parts = ([f"missing: {_few(missing)}"] if missing else []) + ([f"extra: {_few(extra)}"] if extra else [])
    return "; ".join(parts) or "another order"


def translated_video(base: Project, variant: Project, preview: bool) -> TranslatedVideo:
    """The rendered video of ``base`` (the same project without a variant), checked against
    ``variant``. Raises :class:`VidgenError` when the variant has no language or translation of its
    own or other scenes or beats than the video."""
    video, timings = source_video(base, preview)
    name, language = variant.variant, variant.config.language
    if language is None or language == base.config.language:
        raise VidgenError(f"variant '{name}' has no language of its own; set language: in it")
    template_hint = f"`vidgen translate-template --variant {name}`"
    if variant.translation is not None and variant.translation.missing:
        raise VidgenError(f"the translation file {variant.translation.file} of variant '{name}' does not exist; {template_hint} writes it")
    places = _places(base)
    if places != _video_places(timings):
        raise VidgenError(
            f"{video.name} has other scenes or beats than the config ({_difference(places, _video_places(timings))}); "
            f"run `{_render_command(base, preview)}` again (and remove a beat that its custom scene never narrates)"
        )
    if places != _places(variant):
        raise VidgenError(
            f"variant '{name}' has other scenes or beats than {video.name} ({_difference(places, _places(variant))}), "
            f"so its texts do not fit that video; it needs its own render: `{_render_command(variant, False)}`"
        )
    untranslated, stale = source_text_beats(base, variant)
    texts = {beat.id: beat.text for _, beat in variant.beats()}
    kept = {*untranslated, *stale, *(b.id for _, b in base.beats() if b.text == texts[b.id] and not has_letter(b.text))}
    if not any(text.strip() and beat_id not in kept for beat_id, text in texts.items()):
        raise VidgenError(f"variant '{name}' translates no beat; {template_hint} lists the texts to translate")

    spoken_texts = {beat["id"]: beat["text"] for scene in timings["scenes"] for beat in scene["beats"]}
    outdated = [beat.id for _, beat in base.beats() if beat.text != spoken_texts[beat.id]]
    return TranslatedVideo(video, timings, language, untranslated, stale, outdated)


def write_translated_subtitles(base: Project, variant: Project, preview: bool = False) -> SubtitlesResult:
    """Write the SRT and WebVTT files of ``variant``'s language for the rendered video of ``base``.
    Raises :class:`VidgenError`, before writing anything, when they do not fit
    (:func:`translated_video`); logs a warning for beats without a translation or changed since the render."""
    checked = translated_video(base, variant, preview)
    video, timings, language = checked.video, checked.timings, checked.language
    texts = {beat.id: beat.text for _, beat in variant.beats()}
    translated = {
        **timings,
        "scenes": [{**scene, "beats": [{**beat, "text": texts[beat["id"]]} for beat in scene["beats"]]} for scene in timings["scenes"]],
    }
    cues = cues_from_timings(translated, speakers=variant.speaker_tags(), language=language, interrupted=base.interrupted_lines())
    cues = with_sounds(cues, heard_sounds(base, timings, variant.config), timings["duration"])
    srt = video.with_name(f"{video.stem}.{language}.srt")
    vtt = srt.with_suffix(".vtt")
    for project in (base, variant):
        refuse_overwriting_sources(project, [srt, vtt])
    write_text_atomic(srt, format_srt(cues))
    write_text_atomic(vtt, format_vtt(cues))
    checked.warn("show")
    return SubtitlesResult(srt, vtt, video, language, len(cues), checked.untranslated, checked.stale, checked.outdated)
