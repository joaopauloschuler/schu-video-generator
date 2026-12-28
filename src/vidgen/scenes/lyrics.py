"""Built-in overlay: ``lyrics`` — the lines of a song shown as the video's music sings them."""

from collections.abc import Sequence
from functools import cached_property
from typing import Any, Literal

from vidgen.api import *

from .captions import TimedText, _Part


@overlay("lyrics")
class Lyrics(TimedText):
    """The words of the song that plays as the video's music, from an ``.lrc`` file.

    Each line shows from its time stamp to the next one, over silent scenes too, drawn like the
    ``captions`` and above them when both sit at the bottom. ``karaoke`` also highlights the word
    being sung. The video has one ``music:`` cue: an audio file with ``loop: false``.
    """

    noun = "lyrics"
    style_defaults = {
        "lines": {"size": "body", "bold": False, "max_lines": 2, "max_width": 0.8},
        "karaoke": {"size": "body", "bold": True, "max_lines": 2, "max_width": 0.9},
    }
    yields = True
    #: They are heard, like captions: they do not count as words on screen.
    lint_skip = ("max_words",)

    class Options(TimedText.Options):
        file: str = Field(min_length=1)
        """The song's lyrics: an .lrc file relative to the project (e.g. assets/music/song.lrc), one `[mm:ss.xx] text` per line."""
        style: Literal["lines", "karaoke"] = "lines"
        """lines (one line of the song at a time) or karaoke (the same, the word being sung highlighted: at the file's word times `<mm:ss.xx>`, else estimated)."""
        bold: bool | None = None
        """Bold text; default false, karaoke true."""
        max_width: float | None = Field(None, gt=0, le=1)
        """Widest the text may be, as a share of the safe width; default 0.8, karaoke 0.9 (9:16: 1)."""
        offset: float = 0.0
        """Seconds the lyrics show later than the file says (negative: earlier)."""

    @classmethod
    def validate_project(cls, options: Any, project: Any, scenes: Sequence[str]) -> list[str]:
        """The file must exist and parse, and the music be a song the lines can follow."""
        return SongLyrics.problems(project, options.file)

    @cached_property
    def _song(self) -> SongLyrics:
        """The song's lines and words in video time."""
        return SongLyrics(self.context.project, self.options.file, self.context.plan, self.options.offset)

    def window(self) -> tuple[float, float]:
        """While the song's scenes last."""
        return self._song.window

    def shown_in(self, start: float, end: float) -> bool:
        """Only where a line is sung (an instrumental scene reserves nothing)."""
        return any(cue.start < end and cue.end > start for cue in self._song.lines)

    def _cue_texts(self, size: float, weight: str, max_width: float) -> list[tuple[int, CaptionCue, str | None]]:
        """The lines sung during the scene, also those begun before it; a line too long for
        ``max_lines`` is cut into several cues."""
        scene = self.context.scene
        width = self._word_width(size, weight)
        out: list[tuple[int, CaptionCue, str | None]] = []
        for k, sung in enumerate(self._song.lines):
            if sung.start >= scene.end or sung.end <= scene.start:
                continue
            text = sung.line.text
            words = None
            if self.karaoke:
                words = [WordTime(word.text, word.start - scene.start, word.end - scene.start) for word in self._song.word_times(sung)]
            cues = caption_cues(
                text, sung.start - scene.start, sung.end - scene.start, words=words, widths=[width(w) for w in timing_units(text)],
                space=width("x x") - width("xx"), max_width=max_width, max_lines=self._setting("max_lines"),
                language=self.context.project.config.language,
            )
            out.extend((k, cue, None) for cue in cues)
        return out

    @staticmethod
    def _part(cue: CaptionCue, lines: Sequence[Mobject], first: int, tag_color: str) -> _Part:
        """As the captions', but no word is lit once the last one has been sung."""
        part = TimedText._part(cue, lines, first, tag_color)
        return _Part([*part.word_starts, cue.words[-1].end], [*part.glyphs, None])
