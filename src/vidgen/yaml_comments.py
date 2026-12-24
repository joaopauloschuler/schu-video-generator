"""Text YAML drops as a comment: ``text: We are #1 in the world`` keeps only ``We are``.
``vidgen validate`` and ``vidgen tts`` warn; nothing is changed. No manim import."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import yaml

from vidgen.includes import project_relative
from vidgen.yamlload import UniqueKeyLoader

if TYPE_CHECKING:
    from vidgen.project import Project

#: Characters shown of the kept and of the lost text.
MAX_SHOWN_CHARS = 40

#: ``#1`` or ``#fff`` after a space; ``# comment`` and ``## heading`` are meant as comments.
_LOST = re.compile(r" +(#[^\s#].*)")
#: The tokens that may follow ``key:``, ``-`` or a comma when no value does.
_NO_VALUE = (yaml.KeyToken, yaml.BlockEndToken, yaml.FlowEntryToken, yaml.FlowMappingEndToken, yaml.FlowSequenceEndToken,
             yaml.DocumentEndToken, yaml.DocumentStartToken, yaml.StreamEndToken)


class LostText(NamedTuple):
    """The text ``lost`` as a comment on ``line`` (from 1), after the value ``kept`` (``""``: none)."""

    line: int
    kept: str
    lost: str


def lost_after_hash(text: str) -> list[LostText]:
    """Where the YAML ``text`` (one that loads) loses the rest of an unquoted value, or a whole
    value, because `` #`` starts a comment and the next character is no space."""
    if not _LOST.search(text):
        return []
    found: list[LostText] = []
    tokens = list(yaml.scan(text, Loader=UniqueKeyLoader))
    for token, following in zip(tokens, tokens[1:]):
        if isinstance(token, yaml.ScalarToken) and token.plain:
            kept = token.value
        elif isinstance(token, (yaml.ValueToken, yaml.BlockEntryToken)) and _has_no_value(token, following):
            kept = ""
        else:
            continue
        lost = _LOST.match(text, token.end_mark.index)
        if lost is not None:
            found.append(LostText(token.end_mark.line + 1, kept, lost[1].rstrip()))
    return found


def _has_no_value(token: yaml.Token, following: yaml.Token) -> bool:
    """Whether the ``key:`` or ``-`` of ``token`` is empty. A ``-`` after ``key:`` starts its list."""
    return isinstance(following, _NO_VALUE) or (isinstance(token, yaml.BlockEntryToken) and isinstance(following, yaml.BlockEntryToken))


def yaml_comment_warnings(project: Project) -> list[str]:
    """One warning for each text lost after `` #`` in the project's YAML files: the config, its
    ``include:`` files, its ``translations:`` and its ``pronunciation_file``."""
    named = [*([project.config.translations] if project.config.translations else []), *project.config.pronunciation_files]
    paths = [project.config_file, *project.included_files, *(project.root / rel for rel in named)]
    return [
        _message(project_relative(path, project.root), lost)
        for path in dict.fromkeys(paths)
        if path.suffix.lower() != ".json" and path.is_file()   # a translation may not be written yet
        for lost in lost_after_hash(path.read_text(encoding="utf-8-sig"))
    ]


def _message(file: str, found: LostText) -> str:
    kept, lost = " ".join(found.kept.split()), found.lost
    if len(kept) > MAX_SHOWN_CHARS:
        kept = "…" + kept[1 - MAX_SHOWN_CHARS :]
    if len(lost) > MAX_SHOWN_CHARS:
        lost = lost[: MAX_SHOWN_CHARS - 1] + "…"
    value = f'the value is "{kept}"' if kept else "the value is empty"
    return (
        f'{file} line {found.line}: YAML reads "{lost}" as a comment, so it is lost; {value}. '
        'Put the whole text in quotes (or, for a comment, write "# " with a space)'
    )
