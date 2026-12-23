"""``vidgen subtitles``: a language variant's translated subtitles for the base video.

The cues are the variant's beat texts at the times of the base video's ``timings.json``, written
beside the video as ``<output>[_preview].<language>.srt`` and ``.vtt`` (many players load a file
named that way by themselves). The narration is in another language, so no word times are read
from it: the words are estimated over each beat (over the full line of one that is interrupted).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vidgen.errors import VidgenError
from vidgen.export import source_video
from vidgen.fileio import write_text_atomic
from vidgen.project import Project
from vidgen.subtitles import cues_from_timings, format_srt
from vidgen.transcripts import format_vtt
from vidgen.translation import _few

log = logging.getLogger("vidgen.subtitles")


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


def _source_text_beats(base: Project, variant: Project) -> tuple[list[str], list[str]]:
    """The ids of the beats that show the source text: ``(untranslated, stale)``."""
    own_file = variant.source_config.translations != base.source_config.translations
    report = variant.translation if own_file else None   # the base's own file translates nothing for the variant
    base_texts = {beat.id: beat.text for _, beat in base.beats()}
    untranslated, stale = [], []
    for scene, beat in variant.beats():
        key = f"scenes.{scene.id}.beats.{beat.id}.text"
        if report is not None and key in report.stale:
            stale.append(beat.id)
        elif beat.text.strip() and beat.text == base_texts[beat.id] and (report is None or key not in report.applied):
            untranslated.append(beat.id)
    return untranslated, stale


def write_translated_subtitles(base: Project, variant: Project, preview: bool = False) -> SubtitlesResult:
    """Write the SRT and WebVTT files of ``variant``'s language for the rendered video of
    ``base`` (the same project without a variant). Raises :class:`VidgenError`, before writing
    anything, when the variant has no language or translation of its own or other scenes or beats
    than the video; logs a warning for beats without a translation or changed since the render."""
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
            f"run `vidgen render{' --preview' if preview else ''}` again (and remove a beat that its custom scene never narrates)"
        )
    if places != _places(variant):
        raise VidgenError(
            f"variant '{name}' has other scenes or beats than {video.name} ({_difference(places, _places(variant))}), "
            f"so its texts do not fit that video; it needs its own render: `vidgen render --variant {name}`"
        )
    untranslated, stale = _source_text_beats(base, variant)
    texts = {beat.id: beat.text for _, beat in variant.beats()}
    if not any(text.strip() and beat_id not in untranslated and beat_id not in stale for beat_id, text in texts.items()):
        raise VidgenError(f"variant '{name}' translates no beat; {template_hint} lists the texts to translate")

    spoken_texts = {beat["id"]: beat["text"] for scene in timings["scenes"] for beat in scene["beats"]}
    outdated = [beat.id for _, beat in base.beats() if beat.text != spoken_texts[beat.id]]
    translated = {
        **timings,
        "scenes": [{**scene, "beats": [{**beat, "text": texts[beat["id"]]} for beat in scene["beats"]]} for scene in timings["scenes"]],
    }
    cues = cues_from_timings(translated, speakers=variant.speaker_tags(), language=language, interrupted=base.interrupted_lines())
    base_srt = base.srt_path(preview)
    srt = base_srt.with_name(f"{base_srt.stem}.{language}.srt")
    vtt = srt.with_suffix(".vtt")
    write_text_atomic(srt, format_srt(cues))
    write_text_atomic(vtt, format_vtt(cues))
    if untranslated:
        log.warning("%d beat(s) are not translated and show the source text: %s", len(untranslated), _few(untranslated))
    if stale:
        log.warning("%d beat(s) show the source text because it changed since they were translated (stale): %s", len(stale), _few(stale))
    if outdated:
        log.warning("the video still says the old text of %s; render it again", _few(outdated))
    return SubtitlesResult(srt, vtt, video, language, len(cues), untranslated, stale, outdated)
