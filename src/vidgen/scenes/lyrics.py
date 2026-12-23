"""Built-in overlay: ``lyrics`` — the lines of a song shown as the video's music sings them."""

from collections.abc import Sequence
from functools import cached_property
from typing import Any, Literal

from vidgen.api import *
from vidgen.lyrics import LyricCue, lyric_cues, lyrics_music, parse_lrc, song_window

from .captions import TimedText


@overlay("lyrics")
class Lyrics(TimedText):
    """The words of the song that plays as the video's music, from an ``.lrc`` file.

    Each line shows from its time stamp to the next one, over silent scenes too, drawn like the
    ``captions`` and above them when both sit at the bottom. The video has one ``music:`` cue: an
    audio file with ``loop: false``.
    """

    noun = "lyrics"
    style_defaults = {"lines": {"size": "body", "bold": False, "max_lines": 2, "max_width": 0.8}}
    yields = True
    #: They are heard, like captions: they do not count as words on screen.
    lint_skip = ("max_words",)

    class Options(TimedText.Options):
        file: str = Field(min_length=1)
        """The song's lyrics: an .lrc file relative to the project (e.g. assets/music/song.lrc), one `[mm:ss.xx] text` per line."""
        style: Literal["lines"] = "lines"
        """lines (one line of the song at a time)."""
        offset: float = 0.0
        """Seconds the lyrics show later than the file says (negative: earlier)."""

    @classmethod
    def validate_project(cls, options: Any, project: Any, scenes: Sequence[str]) -> list[str]:
        """The file must exist and parse, and the music be a song the lines can follow."""
        problems = []
        try:
            parse_lrc(project.asset_text(options.file), options.file)
        except VidgenError as exc:
            problems.append(f"file: {exc}")
        try:
            lyrics_music(project)
        except VidgenError as exc:
            problems.append(str(exc))
        return problems

    @cached_property
    def _sung(self) -> list[LyricCue]:
        """The lines sung in the video, in video time."""
        project = self.context.project
        lines = parse_lrc(project.asset_text(self.options.file), self.options.file)
        return lyric_cues(lines, self.context.plan, lyrics_music(project), self.options.offset)

    def window(self) -> tuple[float, float]:
        """While the song's scenes last."""
        return song_window(self.context.plan, lyrics_music(self.context.project))

    def shown_in(self, start: float, end: float) -> bool:
        """Only where a line is sung (an instrumental scene reserves nothing)."""
        return any(cue.start < end and cue.end > start for cue in self._sung)

    def _cue_texts(self, size: float, weight: str, max_width: float) -> list[tuple[int, CaptionCue, str | None]]:
        """The lines sung during the scene, also those begun before it; a line too long for
        ``max_lines`` is cut into several cues."""
        scene = self.context.scene
        width = self._word_width(size, weight)
        out: list[tuple[int, CaptionCue, str | None]] = []
        for k, sung in enumerate(self._sung):
            if sung.start >= scene.end or sung.end <= scene.start:
                continue
            text = sung.line.text
            cues = caption_cues(
                text, sung.start - scene.start, sung.end - scene.start, widths=[width(w) for w in timing_units(text)],
                space=width("x x") - width("xx"), max_width=max_width, max_lines=self._setting("max_lines"),
                language=self.context.project.config.language,
            )
            out.extend((k, cue, None) for cue in cues)
        return out
