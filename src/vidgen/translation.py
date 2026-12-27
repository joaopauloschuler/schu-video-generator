"""Translations: a video's texts in another language from a translation file.

A variant (or the config itself) names a YAML **translation file** with ``translations:``.
Every translatable text of the config is listed there under a stable **key** — its path in the
config, with scenes, beats and overlays named by their ids — with the source text, a hash of it
and the translation::

    entries:
      scenes.intro.beats.intro_b1.text:
        source: What if a model could ...
        hash: 3f2a9c1b7e
        text: E se um modelo pudesse ...
      scenes.list.params.items[0]: {source: Faster, hash: 1b2c3d4e5f, text: Mais rápido}

When the project loads, the texts are replaced in the raw config before it is validated, so
everything downstream — narration, TTS, subtitles, captions, on-screen text, chapters, the
thumbnail — sees the translated video. A translation follows its source text to another place of the
scene, and is still used, with a warning, when the text changed a little (*reworded*). A key without
a translation, or whose source changed more (*stale*), keeps the source text; ``vidgen validate``
lists them.

**What is translatable** is declared by the models: a ``Params`` / options field typed
:data:`TranslatableStr` or :data:`TranslatableWords` (or a model's :attr:`text_shorthand` /
:attr:`text_defaults`) holds on-screen text; a :data:`TextRef` field names such a text (a bar chart's ``highlight: "4K"``) and
follows its translation. Beat texts, a scene's ``chapter``, the video ``title``, ``metadata``
texts, ``chapters.intro``, the ``title`` and ``description`` of ``publish`` and the thumbnail's
``title``, ``subtitle`` and ``highlight`` are translatable too.
The source of a text with variables (:mod:`vidgen.variables`) is the text as written, ``In ${city}``, so
a new value makes no translation stale; a translation may use them too.
Applying a file needs no scene types (the keys are plain paths); listing the texts
(:func:`extract_texts`, ``vidgen translate-template``) needs the registered models.

**Key syntax**: ``.name`` a mapping key (or, in ``scenes`` / ``beats`` / ``overlays``, the item
with that id), ``[3]`` a list item, ``["any key"]`` a mapping value under a key that is not a
name, ``{"key"}`` the mapping key itself (the text is the key, e.g. a chart series name),
``=field`` a shorthand string standing for ``{field: string}`` (a diagram node ``Data`` is
``{id: Data}``; the next field defaults to that one), ``$:`` the text after the first ``:`` of
a shorthand string (``"a -> b: label"``).

No manim import.
"""

from __future__ import annotations

import hashlib
import json
import re
import types
import typing
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from os.path import commonprefix
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal, NamedTuple, Union

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, GetJsonSchemaHandler, ValidationError, field_validator, model_validator

from vidgen.config import ACTION_KEYS, ID_PATTERN, OVERLAY_KEYS, LanguageTag
from vidgen.errors import Problem, UnknownVariantError, VidgenError
from vidgen.text_units import has_letter, reading_words
from vidgen.translation_check import missing_terms, number_difference
from vidgen.validation import validation_problems
from vidgen.variables import REFERENCE, Filled, Variables, as_written
from vidgen.yamlload import unshared_copy

if TYPE_CHECKING:
    from vidgen.project import Project

# ----- markers -----------------------------------------------------------------------------------


class TextMarker(NamedTuple):
    """Marker in a field's annotation: ``kind`` ``"text"`` (on-screen text a translation
    replaces) or ``"ref"`` (names such a text of the same scene and follows its translation)."""

    kind: str

    def __get_pydantic_json_schema__(self, core_schema: Any, handler: GetJsonSchemaHandler) -> dict[str, Any]:
        """Mark the field's JSON Schema with ``x-vidgen-text: text|ref``."""
        schema = handler(core_schema)
        schema["x-vidgen-text"] = self.kind
        return schema


def _blank_to_empty(value: Any) -> Any:
    return "" if isinstance(value, str) and not value.strip() else value


TRANSLATABLE = TextMarker("text")
TEXT_REF = TextMarker("ref")
#: A ``Params`` / options field holding text shown on screen (listed by ``vidgen
#: translate-template`` and replaced by a translation file).
TranslatableStr = Annotated[str, TRANSLATABLE]
#: A :data:`TranslatableStr` drawn as a text of its own: only spaces count as no text, so they fail
#: ``min_length=1`` and else draw what ``""`` draws. Not for a text where a space means something.
TranslatableWords = Annotated[str, BeforeValidator(_blank_to_empty), TRANSLATABLE]
#: A field naming a text of the same scene (a label used as an id: ``highlight: "4K"``); it is
#: not listed for translators and follows the translation of the text it names.
TextRef = Annotated[str, TEXT_REF]

#: Top-level texts (besides scenes and overlays) and the translatable keys of some sections.
TOP_LEVEL_TEXTS: tuple[str, ...] = ("title",)
METADATA_TEXTS: tuple[str, ...] = ("title", "album", "comment", "description")
PUBLISH_TEXTS: tuple[str, ...] = ("title", "description")
THUMBNAIL_TEXTS: tuple[str, ...] = ("title", "subtitle", "highlight")

# ----- keys --------------------------------------------------------------------------------------


class Seg(NamedTuple):
    """One step of a key: ``kind`` ``field`` (``.name``), ``index`` (``[3]``), ``item``
    (``["key"]``), ``key`` (``{"key"}``: the key itself), ``as`` (``=field``) or ``after``
    (``$:``)."""

    kind: str
    value: Any


_NAME = re.compile(r"[A-Za-z0-9_]+")
_STRING = r'"(?:[^"\\]|\\.)*"'
_TOKEN = re.compile(rf"\.([A-Za-z0-9_]+)|\[(\d+)\]|\[({_STRING})\]|\{{({_STRING})\}}|=([A-Za-z0-9_]+)|\$(.)")


def format_key(segs: Sequence[Seg]) -> str:
    """The key text of ``segs`` (the first a field name without a dot)."""
    out = ""
    for seg in segs:
        if seg.kind == "field":
            out += f".{seg.value}" if out else seg.value
        elif seg.kind == "index":
            out += f"[{seg.value}]"
        elif seg.kind == "item":
            out += f".{seg.value}" if _NAME.fullmatch(seg.value) else f"[{json.dumps(seg.value, ensure_ascii=False)}]"
        elif seg.kind == "key":
            out += "{" + json.dumps(seg.value, ensure_ascii=False) + "}"
        elif seg.kind == "as":
            out += f"={seg.value}"
        else:
            out += f"${seg.value}"
    return out


def parse_key(key: str) -> list[Seg]:
    """The steps of a key; ``ValueError`` when it is not one."""
    first = _NAME.match(key)
    if first is None:
        raise ValueError(f"{key!r} is not a translation key (it starts with a config key such as title or scenes)")
    segs = [Seg("field", first.group())]
    pos = first.end()
    while pos < len(key):
        match = _TOKEN.match(key, pos)
        if match is None:
            raise ValueError(f"{key!r} is not a translation key (cannot read it from {key[pos:]!r})")
        name, index, item, mapkey, as_field, after = match.groups()
        if name is not None:
            segs.append(Seg("field", name))
        elif index is not None:
            segs.append(Seg("index", int(index)))
        elif item is not None:
            segs.append(Seg("item", json.loads(item)))
        elif mapkey is not None:
            segs.append(Seg("key", json.loads(mapkey)))
        elif as_field is not None:
            segs.append(Seg("as", as_field))
        else:
            segs.append(Seg("after", after))
        pos = match.end()
    for k, seg in enumerate(segs[:-1]):
        if seg.kind in ("key", "after"):
            raise ValueError(f"{key!r}: {format_key([seg])} must be the last step")
    return segs


def names_key(key: str) -> bool:
    """Whether the text ``key`` names is a mapping key."""
    return parse_key(key)[-1].kind == "key"


def source_hash(text: str) -> str:
    """The hash stored with a translation: the first 10 hex digits of the source text's sha1."""
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


# ----- reading and writing the config by key -----------------------------------------------------


def default_overlay_ids(overlays: Sequence[Any]) -> list[str | None]:
    """Ids of raw ``overlays:`` entries as :mod:`vidgen.overlays` gives them: ``id``, else the
    type (``<type><n>`` when several entries without an id share it)."""
    types_ = [o.get("type") if isinstance(o, dict) and o.get("id") is None else None for o in overlays]
    counts = {t: types_.count(t) for t in types_ if t is not None}
    seen: dict[str, int] = {}
    out: list[str | None] = []
    for o, t in zip(overlays, types_):
        if isinstance(o, dict) and o.get("id") is not None:
            out.append(str(o["id"]))
        elif isinstance(t, str):
            seen[t] = seen.get(t, 0) + 1
            out.append(t if counts[t] == 1 else f"{t}{seen[t]}")
        else:
            out.append(None)
    return out


def _item_ids(owner: Any, name: Any, items: list[Any]) -> list[str | None]:
    """Ids of the items of the list ``owner[name]``: beats default to ``<scene id>_b<n>``,
    overlays to their type; others by ``id``."""
    if name == "overlays" and isinstance(owner, dict) and "scenes" in owner:
        return default_overlay_ids(items)
    out: list[str | None] = []
    for n, item in enumerate(items, start=1):
        ident = item.get("id") if isinstance(item, dict) else None
        if ident is None and name == "beats" and isinstance(owner, dict) and isinstance(owner.get("id"), str):
            ident = f"{owner['id']}_b{n}"
        out.append(None if ident is None else str(ident))
    return out


def _split_shorthand(value: str, sep: str) -> tuple[str, str]:
    """The text before and after the first ``sep`` of a shorthand string (``"a -> b: label"``), each
    :class:`Filled` when ``value`` is; a ``sep`` inside a ``${...}`` as written is no separator."""
    left, right = value.split(sep, 1)
    left, right = left.rstrip(), right.strip()
    if isinstance(value, Filled):
        place = REFERENCE.sub(lambda ref: " " * len(ref[0]), value.written).find(sep)
        if place >= 0:   # else a variable's value gave the separator
            return Filled(left, value.written[:place].rstrip()), Filled(right, value.written[place + len(sep):].strip())
    return left, right


class _Cursor:
    """Where a key leads in a raw config: a ``get`` / ``set`` of the text it names (a mapping
    key is renamed with :class:`_KeyRenames` instead of ``set``). A text made from variables is
    :class:`Filled`."""

    def __init__(self, data: Any, segs: Sequence[Seg]) -> None:
        self.ok = False
        self._wrappers: list[tuple[dict[str, Any], Any, Any, int]] = []  # (virtual, container, key, size)
        node: Any = data
        container: Any = None
        slot: Any = None
        owner: Any = None
        name: Any = None
        default_from: str | None = None
        for seg in segs[:-1]:
            if seg.kind == "as":
                if not isinstance(node, dict):
                    virtual = {seg.value: node}
                    self._wrappers.append((virtual, container, slot, 1))
                    node = virtual
                default_from = seg.value
                continue
            step = self._step(node, seg, owner, name)
            if step is None:
                return
            owner, name = node, seg.value
            container, slot = node, step
            node = node[step]
            default_from = None
        last = segs[-1]
        self.kind = last.kind
        if last.kind == "after":
            if not isinstance(node, str) or last.value not in node:
                return
            self.container, self.slot, self.sep = container, slot, last.value
        elif last.kind == "key":
            if not isinstance(node, dict) or last.value not in node:
                return
            self.container, self.slot = node, last.value
        elif last.kind == "as":
            return
        else:
            if isinstance(node, dict) and last.kind == "field" and last.value not in node and default_from in node:
                self.default = node[default_from]
                self.container, self.slot = node, last.value
                self.ok = isinstance(self.default, str)
                return
            step = self._step(node, last, owner, name)
            if step is None:
                return
            self.container, self.slot = node, step
        self.default = None
        self.ok = isinstance(self.get(), str)

    @staticmethod
    def _step(node: Any, seg: Seg, owner: Any, name: Any) -> Any:
        if isinstance(node, dict) and seg.kind in ("field", "item"):
            return seg.value if seg.value in node else None
        if isinstance(node, list):
            if seg.kind == "index":
                return seg.value if seg.value < len(node) else None
            if seg.kind == "field":
                ids = _item_ids(owner, name, node)
                return ids.index(seg.value) if seg.value in ids else None
        return None

    def get(self) -> str | None:
        """The text the key names now (``None`` if it names none)."""
        if self.kind == "key":
            return self.slot if isinstance(self.slot, str) else None
        if getattr(self, "default", None) is not None and self.slot not in self.container:
            return self.default
        value = self.container[self.slot]
        if self.kind == "after":
            return _split_shorthand(value, self.sep)[1] or None
        return value if isinstance(value, str) else None

    def set(self, text: str) -> None:
        """Replace the text the key names with ``text``."""
        if self.kind == "after":
            left = as_written(_split_shorthand(self.container[self.slot], self.sep)[0])
            self.container[self.slot] = f"{left}{self.sep} {text}"
            return
        self.container[self.slot] = text
        for virtual, container, key, size in reversed(self._wrappers):
            if len(virtual) > size and container is not None:
                container[key] = virtual


class _KeyRenames:
    """Renames of mapping keys, collected and then made at once per mapping, so that swapped
    names and names that follow each other do not overwrite an entry."""

    def __init__(self) -> None:
        self._mappings: dict[int, tuple[dict[Any, Any], dict[str, str], list[tuple[str, str]]]] = {}

    def add(self, place: str, cursor: _Cursor, text: str) -> None:
        """Rename the mapping key at ``cursor`` (its translation key is ``place``) to ``text``."""
        _, names, places = self._mappings.setdefault(id(cursor.container), (cursor.container, {}, []))
        names[cursor.slot] = text
        places.append((place, cursor.slot))

    def drop_clashing(self) -> list[str]:
        """Drop the renames after which two entries of a mapping would have the same key;
        returns their places (each only once)."""
        dropped = []
        for container, names, places in self._mappings.values():
            while True:  # a source name that is kept can clash with another translation
                counts = Counter(names.get(key, key) for key in container)
                clashing = [key for key, text in names.items() if text != key and counts[text] > 1]
                if not clashing:
                    break
                for key in clashing:
                    del names[key]
            dropped += [place for place, key in places if key not in names]
            places[:] = [(place, key) for place, key in places if key in names]
        return dropped

    def apply(self) -> None:
        """Rename the keys, keeping each mapping's order."""
        for container, names, _ in self._mappings.values():
            items = [(names.get(key, key), value) for key, value in container.items()]
            container.clear()
            container.update(items)


def read_text(data: Any, key: str) -> str | None:
    """The text ``key`` names in the raw config ``data``, or ``None`` (not there / not text)."""
    cursor = _Cursor(data, parse_key(key))
    return cursor.get() if cursor.ok else None


# ----- the translation file ----------------------------------------------------------------------


class TranslationEntry(BaseModel):
    """One text of a translation file: the ``source`` text, its ``hash`` and the translation
    ``text`` (empty: not translated yet)."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True)

    source: str | None = None
    """The text in the source language that was translated."""
    hash: str | None = None
    """source_hash of the source text when it was translated; a different hash now means that the text moved or changed."""
    text: str | None = None
    """The translation; empty or missing: the source text is shown."""
    stale: bool = False
    """The source changed since the text was translated (set by translate-template): used, with a warning, only when it is close to old_source, until a person checks it and removes the flag."""
    old_source: str | None = None
    """The source text the stale translation was made from."""
    obsolete: bool = False
    """The key no longer exists in the config (kept by translate-template so the text is not lost)."""
    checked: bool = False
    """A person checked the translation: validate does not compare its numbers and glossary terms with the source, until the source changes."""

    @property
    def translated(self) -> bool:
        """True when ``text`` holds a translation."""
        return bool(self.text and self.text.strip())


class RemovedTranslation(TranslationEntry):
    """A translation whose key now holds another text (a beat or list item moved or was deleted)."""

    key: str
    """The key the translation had."""


class TranslationFile(BaseModel):
    """A translation file (``vidgen translate-template``)."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True)

    version: Literal[1] = 1
    """File format version."""
    language: LanguageTag | None = None
    """Language of the translations (BCP-47)."""
    source_language: LanguageTag | None = None
    """Language of the source texts."""
    glossary: dict[str, str | list[str]] = Field(default_factory=dict)
    """Terms of the source texts and how to translate them (term: translation, or a list of accepted ones); validate names the translations that do not."""
    entries: dict[str, TranslationEntry] = Field(default_factory=dict)
    """Translatable texts by key: {source, hash, text, stale, old_source, obsolete, checked}, or the translation alone."""
    references: dict[str, str] = Field(default_factory=dict)
    """Places that name a translated text (key: the key of that text); written by translate-template."""
    removed: list[RemovedTranslation] = Field(default_factory=list)
    """Translations whose key now holds another text: {key, source, hash, text, stale, old_source, checked}; not used, kept by translate-template in case the source text returns."""

    @field_validator("entries", mode="before")
    @classmethod
    def _short_entries(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return {k: {"text": v} if isinstance(v, str) or v is None else v for k, v in value.items()}
        return value

    @field_validator("removed", mode="before")
    @classmethod
    def _emptied_removed(cls, value: Any) -> Any:
        return [] if value is None else value   # every item deleted by hand, the `removed:` line left

    @model_validator(mode="after")
    def _keys(self) -> TranslationFile:
        bad = []
        for key in [*self.entries, *self.references, *self.references.values(), *(r.key for r in self.removed)]:
            try:
                parse_key(key)
            except ValueError as exc:
                bad.append(str(exc))
        if bad:
            raise ValueError("; ".join(bad))
        return self


def read_translation_file(path: Path, rel: str) -> TranslationFile:
    """The translation file at ``path`` (``rel``: as written in the config); ``VidgenError``
    with ``translations (<rel>)`` problems if it is missing or invalid."""
    from vidgen.project import read_config_file

    where = f"translations ({rel})"
    if not path.is_file():
        message = f"file not found: {rel} (looked for {path}); `vidgen translate-template --variant NAME` writes it"
        raise VidgenError(f"translations: {message}", problems=[Problem("translations", message)])
    try:
        data = read_config_file(path)
    except VidgenError as exc:
        raise VidgenError(str(exc), problems=[Problem(where, str(exc))]) from None
    try:
        return TranslationFile.model_validate(data if data is not None else {})
    except ValidationError as exc:
        problems = [Problem(f"{where}.{p.location}" if p.location else where, p.message) for p in validation_problems(exc, model=TranslationFile, noun="key")]
        raise VidgenError(f"{rel}: invalid translation file\n" + "\n".join(f"  {p}" for p in problems), problems=problems) from None


_HEADER = """\
# Translation of {title!r} ({what}), written by `vidgen translate-template`.
# Fill in each `text:` (the `source:` is the original; an empty text shows the source).
# `stale: true`: the source changed since it was translated (the text is used only when the change
# is small); check the text, then delete the `stale` and `old_source` lines. `obsolete: true`: the
# key is gone from the config (kept so the text is not lost; delete it when done). Run the command again after editing the config: it
# keeps your translations. `references` are written by the command (do not edit them).
# `removed` holds translations whose key now has another text; they are not shown, but the
# command uses them again if their source returns to the scene (delete those you do not need).
# `vidgen validate` compares the numbers, and the terms of an optional `glossary: {{term: translation}}`;
# `checked: true` in an entry says that its translation is right.
"""


def _entry_dict(entry: TranslationEntry) -> dict[str, Any]:
    out: dict[str, Any] = {"source": entry.source, "hash": entry.hash, "text": entry.text}
    if entry.stale:
        out["stale"] = True
    if entry.old_source is not None:
        out["old_source"] = entry.old_source
    if entry.obsolete:
        out["obsolete"] = True
    if entry.checked:
        out["checked"] = True
    return out


def dump_translation_file(doc: TranslationFile, title: str, what: str) -> str:
    """The YAML text of ``doc`` with an explanatory header (``what``: e.g. ``variant 'pt'``)."""
    import yaml

    body: dict[str, Any] = {"version": doc.version}
    if doc.language is not None:
        body["language"] = doc.language
    if doc.source_language is not None:
        body["source_language"] = doc.source_language
    if doc.glossary:
        body["glossary"] = dict(doc.glossary)
    body["entries"] = {key: _entry_dict(entry) for key, entry in doc.entries.items()}
    if doc.references:
        body["references"] = dict(doc.references)
    if doc.removed:
        body["removed"] = [{"key": entry.key, **_entry_dict(entry)} for entry in doc.removed]
    text = yaml.safe_dump(body, allow_unicode=True, sort_keys=False, width=100, default_flow_style=False)
    return _HEADER.format(title=title, what=what) + text


# ----- applying a file ---------------------------------------------------------------------------


class Reworded(NamedTuple):
    """The source texts (as written) of a translation used although its source changed: ``old_source`` it was
    made from and ``source`` now; ``numbers_differ``: their digits are not the same."""

    old_source: str
    source: str
    numbers_differ: bool


@dataclass
class TranslationReport:
    """What applying a translation file did, by the key of the text's place in the config:
    ``applied`` key -> (source, translation); ``moved`` key -> the key its entry has in the file;
    ``reworded`` the applied ones whose source changed a little; ``stale`` ones not used because it
    changed more; still ``untranslated``. ``unknown`` file keys: nothing at that place, or a text that another
    entry translates (obsolete ones not included). ``references`` followed (place ->
    key), ``broken`` ones (no place names the text) and ``clashing`` places: mapping keys (chart
    series names) that keep the source name because two of a mapping would become the same. ``checked``
    places: a person checked the translation of the source as it is now; ``glossary`` and ``source_language``: the file's."""

    file: str
    language: str | None
    applied: dict[str, tuple[str, str]] = field(default_factory=dict)
    moved: dict[str, str] = field(default_factory=dict)
    reworded: dict[str, Reworded] = field(default_factory=dict)
    stale: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    untranslated: list[str] = field(default_factory=list)
    broken: list[str] = field(default_factory=list)
    clashing: list[str] = field(default_factory=list)
    references: dict[str, str] = field(default_factory=dict)
    checked: set[str] = field(default_factory=set)
    glossary: dict[str, str | list[str]] = field(default_factory=dict)
    source_language: str | None = None
    #: The file does not exist (yet): nothing was translated.
    missing: bool = False


class _SiblingTexts:
    """The texts of the raw config ``data``, or those of ``items``, whose keys differ from a given one only
    in list indexes and the id of the beat or top-level overlay (both may come from its position)."""

    def __init__(self, data: Any, items: Sequence[TextItem] = ()) -> None:
        self._data = data
        self._texts: dict[tuple[Seg, ...], dict[str, str]] = {}
        self._places: dict[tuple[Seg, ...], dict[str, list[str]]] = {}
        for item in items:
            self._texts.setdefault(self.pattern(item.key), {})[item.key] = item.source

    @staticmethod
    def _is_item_id(segs: Sequence[Seg], depth: int) -> bool:
        if depth == 1:
            return segs[0].value == "overlays"
        return depth == 3 and segs[0].value == "scenes" and segs[2].value == "beats"

    def pattern(self, key: str) -> tuple[Seg, ...]:
        """``key`` without its list indexes and item ids: the same for all siblings."""
        segs = parse_key(key)
        return tuple(Seg(seg.kind, None) if seg.kind == "index" or self._is_item_id(segs, depth) else seg for depth, seg in enumerate(segs))

    def at(self, key: str) -> str | None:
        """The text at ``key`` as written, or ``None``."""
        text = self.of(key).get(key)
        return as_written(read_text(self._data, key) if text is None else text)

    def of(self, key: str) -> dict[str, str]:
        """Key -> text, in config order (the text at ``key`` too)."""
        pattern = self.pattern(key)
        if pattern not in self._texts:
            cursors = {format_key(segs): _Cursor(self._data, segs) for segs in self._keys(pattern)}
            self._texts[pattern] = {place: text for place, cursor in cursors.items() if cursor.ok and (text := cursor.get()) is not None}
        return self._texts[pattern]

    def with_hash(self, key: str, digest: str) -> list[str]:
        """The keys of :meth:`of` whose text as written has the hash ``digest``."""
        pattern = self.pattern(key)
        if pattern not in self._places:
            places = self._places[pattern] = {}
            for place, text in self.of(key).items():
                places.setdefault(source_hash(as_written(text)), []).append(place)
        return self._places[pattern].get(digest, [])

    def _keys(self, pattern: Sequence[Seg]) -> list[list[Seg]]:
        found: list[tuple[list[Seg], Any, Any, Any]] = [([], self._data, None, None)]   # key so far, its node, the node's owner and name
        for depth, seg in enumerate(pattern):
            longer: list[tuple[list[Seg], Any, Any, Any]] = []
            for segs, node, owner, name in found:
                if seg.kind == "as":
                    if not isinstance(node, dict):
                        longer.append(([*segs, seg], {seg.value: node}, owner, name))
                    elif pattern[depth + 1 : depth + 2] != (Seg("field", seg.value),):   # else the key of a full mapping has no ``=field``
                        longer.append(([*segs, seg], node, owner, name))
                    continue
                choices = [seg]
                if seg.value is None:
                    items = node if isinstance(node, list) else []
                    values = range(len(items)) if seg.kind == "index" else [ident for ident in _item_ids(owner, name, items) if ident is not None]
                    choices = [Seg(seg.kind, value) for value in values]
                for choice in choices:
                    if depth == len(pattern) - 1:
                        longer.append(([*segs, choice], None, None, None))
                    elif (step := _Cursor._step(node, choice, owner, name)) is not None:
                        longer.append(([*segs, choice], node[step], node, choice.value))
            found = longer
        return [segs for segs, *_ in found]


#: How alike two source texts are (0 to 1) for the translation of one to be used for the other; a
#: text of at most ``_SHORT_WORDS`` words needs ``_ALIKE_SHORT`` and the same digits.
_ALIKE, _ALIKE_SHORT, _SHORT_WORDS = 0.6, 0.87, 2


def _numbers(text: str) -> list[str]:
    return re.findall(r"\d+", text)


def _likeness(old: str, new: str, above: float = 0.0) -> float:
    """How alike two texts are, by their characters or their words (the higher ratio, 0 to 1); 0 when not over ``above``."""
    old, new = old.casefold(), new.casefold()
    best = 0.0
    for a, b in ((old, new), (old.split(), new.split())):
        matcher = SequenceMatcher(None, a, b, autojunk=False)
        if min(matcher.real_quick_ratio(), matcher.quick_ratio()) > max(above, best):
            best = max(best, matcher.ratio())
    return best if best > above else 0.0


def _is_alike(old: str, new: str) -> bool:
    """Whether ``new`` is ``old`` with a small change, so that its translation is still worth using."""
    if min(reading_words(old), reading_words(new)) <= _SHORT_WORDS:
        return _numbers(old) == _numbers(new) and SequenceMatcher(None, old.casefold(), new.casefold(), autojunk=False).ratio() >= _ALIKE_SHORT
    return _likeness(old, new) >= _ALIKE


def _made_from(entry: TranslationEntry) -> str | None:
    """The source text that the entry's translation was made from, when the file has it."""
    return entry.old_source if entry.stale else entry.source


def _entry_places(entries: Mapping[str, TranslationEntry], siblings: _SiblingTexts) -> dict[str, str]:
    """The key of each entry whose source text is in the config -> where: at that key, else at a
    text with its hash in the same scene that no other entry has (translated entries choose first). As many
    entries as there are places of one text keep their order, so an insertion does not swap their translations."""
    places: dict[str, str] = {}
    taken: set[str] = set()

    def settle(key: str, place: str) -> None:
        places[key] = place
        taken.add(place)

    for is_translated in (True, False):
        same_source: dict[tuple[tuple[Seg, ...], str], list[str]] = {}
        for key, entry in entries.items():
            if entry.translated is not is_translated:
                continue
            text, digest = siblings.at(key), _entry_hash(entry)
            is_own = text is not None and (digest is None or _made_from(entry) == text or digest == source_hash(text))
            if is_own and key not in taken and (digest is None or key not in siblings.with_hash(key, digest)):
                settle(key, key)
            elif digest is not None:
                same_source.setdefault((siblings.pattern(key), digest), []).append(key)
        for (_, digest), keys in same_source.items():
            free = [place for place in siblings.with_hash(keys[0], digest) if place not in taken]
            if len(keys) != len(free) or set(keys) == set(free):
                for key in [key for key in keys if key in free]:
                    settle(key, key)
                    keys.remove(key)
                    free.remove(key)
            for key, place in zip(keys, free):
                settle(key, place)
    return places


class _Rivals:
    """Tells whether a changed text at the key of an entry is more likely the text of another entry: beats
    and list items without an id get another key when one before them is inserted or deleted."""

    def __init__(self, doc: TranslationFile, places: Mapping[str, str], siblings: _SiblingTexts) -> None:
        self._siblings = siblings
        self._sources: dict[tuple[Seg, ...], list[tuple[str, str]]] = {}   # of the entries whose source text is not in the config
        self._settled: set[str] = set()   # the places of the others
        for key, entry in [*doc.entries.items(), *((removed.key, removed) for removed in doc.removed)]:
            source, place = _made_from(entry), places.get(key) if doc.entries.get(key) is entry else None
            if place is not None and source in (None, siblings.at(place)):
                self._settled.add(place)
            elif source is not None:
                self._sources.setdefault(siblings.pattern(key), []).append((key, source))

    def fit_better(self, key: str, place: str, old_source: str, source: str) -> bool:
        """Whether ``source``, the text at ``place``, is more like the source of another entry than like
        ``old_source``, that of the entry at ``key``, or a text that no entry has is more like ``old_source``."""
        likeness = _likeness(old_source, source)
        others = (text for other, text in self._sources.get(self._siblings.pattern(key), []) if other != key)
        texts = (as_written(text) for other, text in self._siblings.of(place).items() if other != place and other not in self._settled)
        return any(_likeness(other, source, likeness) for other in others) or any(_likeness(old_source, text, likeness) for text in texts)


def apply_translations(data: dict[str, Any], doc: TranslationFile, rel: str = "") -> tuple[dict[str, Any], TranslationReport]:
    """``data`` (a raw config mapping, not modified) with the translations of ``doc`` in place,
    and a :class:`TranslationReport`. An entry whose source moved within its scene follows it; one whose
    source changed a little (:func:`_is_alike`) is still used, unless another one fits better (:class:`_Rivals`). Texts first, then references, then all
    mapping keys at once (every key and reference is a path in the source config)."""
    out = unshared_copy(data)
    report = TranslationReport(rel, doc.language, glossary=doc.glossary, source_language=doc.source_language)
    renames = _KeyRenames()
    siblings = _SiblingTexts(data)
    places = _entry_places(doc.entries, siblings)
    taken = set(places.values())
    rivals = _Rivals(doc, places, siblings)
    ordered = sorted(doc.entries.items(), key=lambda kv: names_key(kv[0]))
    for key, entry in ordered:
        place = places.get(key, key)
        current = read_text(data, place)
        if current is None or (key not in places and place in taken):
            if not entry.obsolete and (current is None or entry.translated):
                report.unknown.append(key)
            continue
        if place != key:
            report.moved[place] = key
        if not entry.translated:
            report.untranslated.append(place)
            continue
        source, old_source = as_written(current), _made_from(entry)
        if old_source != source and (entry.stale or key not in places):
            if old_source is None or not _is_alike(old_source, source) or rivals.fit_better(key, place, old_source, source):
                report.stale.append(place)
                continue
            report.reworded[place] = Reworded(old_source, source, _numbers(old_source) != _numbers(source))
        elif entry.checked:
            report.checked.add(place)
        text = entry.text or ""
        if not current.endswith("\n"):
            text = text.rstrip("\n")  # a YAML block scalar ends with a line break
        cursor = _Cursor(out, parse_key(place))
        if cursor.kind == "key":
            renames.add(place, cursor, text)
        else:
            cursor.set(text)
        report.applied[place] = (str(current), text)
    report.clashing = renames.drop_clashing()
    for key in report.clashing:
        del report.applied[key]
        report.reworded.pop(key, None)
    _follow_references(out, doc.references, Variables.of(data), renames, siblings, report)
    report.clashing += renames.drop_clashing()
    renames.apply()
    return out, report


def _follow_references(
    out: dict[str, Any], references: Mapping[str, str], variables: Variables, renames: _KeyRenames, siblings: _SiblingTexts, report: TranslationReport
) -> None:
    """Rename the ``references`` of a translation file in ``out`` to the translations of the texts they
    name. A place that no longer names its text (a beat was inserted before it) passes to a sibling that does."""
    def follow(place: str, key: str) -> bool:
        source, text = report.applied[key][0], str(variables.value(report.applied[key][1]))
        cursor = _Cursor(out, parse_key(place))
        value = cursor.get() if cursor.ok else None
        if value is None:
            return False
        renamed = _renamed(value, source, text)
        if renamed is None:
            return _renamed(value, text, text) is not None
        if cursor.kind == "key":
            renames.add(place, cursor, renamed)
        else:
            cursor.set(renamed)
        return True

    filed = {report.moved.get(key, key): key for key in report.applied}
    lost = []
    for place, file_key in references.items():
        key = filed.get(file_key)
        if key is not None and follow(place, key):
            report.references[place] = key
        elif key is not None:
            lost.append((place, key))
    for place, key in lost:
        source = report.applied[key][0]
        now = next((other for other, value in siblings.of(place).items() if other not in report.references and _renamed(value, source, "") is not None), None)
        if now is not None and follow(now, key):
            report.references[now] = key
        else:
            report.broken.append(place)


# ----- listing the texts of a config (needs the models) ------------------------------------------


@dataclass(frozen=True)
class TextItem:
    """A translatable text: its ``key``, ``source`` (the text as written in the config now) and, when
    that has variables, the text ``filled`` with their values."""

    key: str
    source: str
    filled: str | None = None

    @property
    def shown(self) -> str:
        """The text the video shows or says."""
        return self.source if self.filled is None else self.filled


#: ``model_for(name) -> Params / Options model or None`` for scene types, actions, overlay types.
ModelLookup = Callable[[str], "type[BaseModel] | None"]


@dataclass
class _Sink:
    texts: list[TextItem] = field(default_factory=list)
    refs: list[tuple[str, str]] = field(default_factory=list)

    def text(self, path: Sequence[Seg], value: str) -> None:
        if not isinstance(value, Filled):
            if value.strip():
                self.texts.append(TextItem(format_key(path), value))
        elif REFERENCE.fullmatch(value.written.strip()) is None:   # one variable alone is translated by its value
            self.texts.append(TextItem(format_key(path), value.written, str(value)))

    def ref(self, path: Sequence[Seg], value: str) -> None:
        self.refs.append((format_key(path), value))


def _strip(ann: Any) -> tuple[Any, list[TextMarker]]:
    markers: list[TextMarker] = []
    while typing.get_origin(ann) is Annotated:
        args = typing.get_args(ann)
        markers += [m for m in args[1:] if isinstance(m, TextMarker)]
        ann = args[0]
    return ann, markers


def _is_union(ann: Any) -> bool:
    return typing.get_origin(ann) in (Union, types.UnionType)


def _is_model(ann: Any) -> bool:
    return isinstance(ann, type) and issubclass(ann, BaseModel)


def _shorthand(model: type[BaseModel], kind: type) -> Any:
    return dict(getattr(model, "text_shorthand", {}) or {}).get(kind)


def _rank(ann: Any, value: Any) -> int | None:
    """How well ``ann`` takes the raw ``value`` (lower is better; ``None``: it does not)."""
    base, markers = _strip(ann)
    origin = typing.get_origin(base)
    if _is_union(base):
        ranks = [r for r in (_rank(a, value) for a in typing.get_args(base)) if r is not None]
        return min(ranks) if ranks else None
    if isinstance(value, str):
        if base is str:
            return 0 if markers else 1
        if origin is Literal:
            return 1 if value in typing.get_args(base) else None
        if _is_model(base):
            return 2 if str in getattr(base, "also_accepts", ()) else None
        return None
    if isinstance(value, (bool, int, float)):
        kinds = (bool,) if isinstance(value, bool) else (int, float)
        if base in kinds or (origin is Literal and value in typing.get_args(base)):
            return 0
        return 2 if _is_model(base) and any(k in getattr(base, "also_accepts", ()) for k in kinds) else None
    if isinstance(value, list):
        if origin in (list, tuple):
            args = typing.get_args(base)
            if value and args and not (origin is tuple and args[-1] is not Ellipsis):
                return _rank(args[0], value[0])
            return 0
        if _is_model(base) and list in getattr(base, "also_accepts", ()):
            return 1
        return 2 if base in (list, tuple) else None
    if isinstance(value, dict):
        if _is_model(base):
            names = _field_names(base)
            return 10 - sum(1 for k in value if k in names)
        return 11 if origin in (dict, Mapping) or base is dict else None
    return None


def _field_names(model: type[BaseModel]) -> set[str]:
    names: set[str] = set()
    for name, info in model.model_fields.items():
        names.update(_raw_keys(name, info))
    return names


def _raw_keys(name: str, info: Any) -> list[str]:
    keys = [name]
    if info.alias:
        keys.append(info.alias)
    choices = getattr(info.validation_alias, "choices", None)
    if choices:
        keys += [c for c in choices if isinstance(c, str)]
    elif isinstance(info.validation_alias, str):
        keys.append(info.validation_alias)
    return list(dict.fromkeys(keys))


def walk_value(ann: Any, value: Any, path: list[Seg], sink: _Sink) -> None:
    """Report the translatable texts and text references in the raw ``value`` of a field typed
    ``ann`` at ``path``."""
    if value is None or isinstance(value, (bool, int, float)):
        return
    base, markers = _strip(ann)
    if isinstance(value, str) and markers and base is str:
        (sink.text if markers[0].kind == "text" else sink.ref)(path, value)
        return
    if _is_union(base):
        ranked = sorted(
            ((r, k, a) for k, a in enumerate(typing.get_args(base)) if (r := _rank(a, value)) is not None),
            key=lambda t: (t[0], t[1]),
        )
        if ranked:
            walk_value(ranked[0][2], value, path, sink)
        return
    origin = typing.get_origin(base)
    args = typing.get_args(base)
    if _is_model(base):
        _walk_model(base, value, path, sink)
    elif origin in (list, tuple) and isinstance(value, list):
        positional = origin is tuple and args and args[-1] is not Ellipsis
        for i, item in enumerate(value):
            if positional and i >= len(args):
                break
            walk_value(args[i] if positional else (args[0] if args else Any), item, [*path, Seg("index", i)], sink)
    elif origin in (dict, Mapping) and isinstance(value, dict) and len(args) == 2:
        _, key_markers = _strip(args[0])
        for key, item in value.items():
            if key_markers and isinstance(key, str):
                (sink.text if key_markers[0].kind == "text" else sink.ref)([*path, Seg("key", key)], key)
            walk_value(args[1], item, [*path, Seg("item", str(key))], sink)


def _walk_model(model: type[BaseModel], value: Any, path: list[Seg], sink: _Sink) -> None:
    """A model's raw value: a mapping of its fields, or a shorthand (``text_shorthand``)."""
    if isinstance(value, (str, list)):
        how = _shorthand(model, str if isinstance(value, str) else list)
        if how is None:
            return
        if how == "text" and isinstance(value, str):
            sink.text(path, value)
        elif how[0] == "after" and isinstance(value, str):
            if how[1] in value and value.split(how[1], 1)[1].strip():
                sink.text([*path, Seg("after", how[1])], _split_shorthand(value, how[1])[1])
        elif how[0] == "field":
            _walk_model(model, {how[1]: value}, [*path, Seg("as", how[1])], sink)
        elif how[0] == "fields" and isinstance(value, list):
            for i, (name, item) in enumerate(zip(how[1], value)):
                info = model.model_fields[name]
                walk_value(_annotation(info), item, [*path, Seg("index", i)], sink)
        return
    if not isinstance(value, dict):
        return
    other = _shorthand(model, dict)
    if other is not None and not set(value) & _field_names(model):
        walk_value(other[1], value, path, sink)   # ("model", M): a mapping of another model's fields
        return
    defaults = dict(getattr(model, "text_defaults", {}) or {})
    for name, info in model.model_fields.items():
        keys = [k for k in _raw_keys(name, info) if k in value]
        if name in defaults:
            source = value.get(keys[0]) if keys else value.get(defaults[name])
            prefix = path if path and path[-1] == Seg("as", defaults[name]) else [*path, Seg("as", defaults[name])]
            if isinstance(source, str):
                sink.text([*prefix, Seg("field", name)], source)
            continue
        if keys:
            walk_value(_annotation(info), value[keys[0]], [*path, Seg("item", keys[0])], sink)


def _annotation(info: Any) -> Any:
    """A pydantic field's type with its metadata (pydantic moves ``Annotated`` extras there)."""
    return Annotated[(info.annotation, *info.metadata)] if info.metadata else info.annotation


def _action_parts(raw: dict[str, Any], known: Callable[[str], bool]) -> tuple[str | None, str | None]:
    """``(action name, key holding the targets)`` of a raw action (canonical or shorthand)."""
    if "action" in raw:
        return (str(raw["action"]), "target")
    names = [k for k in raw if isinstance(k, str) and k not in ACTION_KEYS]
    if not names:
        return None, None
    chosen = names[0] if known(names[0]) or len([k for k in names if known(k)]) != 1 else next(k for k in names if known(k))
    return chosen, chosen


def extract_texts(
    data: Mapping[str, Any],
    scene_model: ModelLookup,
    action_model: ModelLookup,
    overlay_model: ModelLookup,
) -> tuple[list[TextItem], dict[str, str]]:
    """Every translatable text of the raw config ``data`` in config order, and the references:
    places (action targets ``kind:<label>``, :data:`TextRef` fields) that name a text of their
    scene, mapped to that text's key."""
    sink = _Sink()
    references: dict[str, str] = {}
    for name in TOP_LEVEL_TEXTS:
        if isinstance(data.get(name), str):
            sink.text([Seg("field", name)], data[name])
    for group, names in (("metadata", METADATA_TEXTS), ("publish", PUBLISH_TEXTS), ("thumbnail", THUMBNAIL_TEXTS)):
        section = data.get(group)
        if isinstance(section, dict):
            for name in names:
                value, path = section.get(name), [Seg("field", group), Seg("field", name)]
                if isinstance(value, str):
                    sink.text(path, value)
                elif isinstance(value, list):   # thumbnail.highlight
                    for i, item in enumerate(value):
                        if isinstance(item, str):
                            sink.text([*path, Seg("index", i)], item)
    chapters = data.get("chapters")
    if isinstance(chapters, dict) and isinstance(chapters.get("intro"), str):
        sink.text([Seg("field", "chapters"), Seg("field", "intro")], chapters["intro"])
    overlays = data.get("overlays") if isinstance(data.get("overlays"), list) else []
    overlay_types: dict[str, str] = {}
    for entry, oid in zip(overlays, default_overlay_ids(overlays)):
        if not isinstance(entry, dict) or oid is None:
            continue
        overlay_types[oid] = str(entry.get("type"))
        _walk_options(overlay_model(str(entry.get("type"))), entry, OVERLAY_KEYS, [Seg("field", "overlays"), Seg("field", oid)], sink)
    for scene in data.get("scenes", []) if isinstance(data.get("scenes"), list) else []:
        if not isinstance(scene, dict) or not isinstance(scene.get("id"), str):
            continue
        _scene_texts(scene, scene_model, action_model, overlay_model, overlay_types, sink, references)
    return sink.texts, references


def _walk_options(model: type[BaseModel] | None, raw: dict[str, Any], common: Sequence[str], path: list[Seg], sink: _Sink) -> None:
    if model is not None:
        _walk_model(model, {k: v for k, v in raw.items() if k not in common}, path, sink)


def _scene_texts(
    scene: dict[str, Any],
    scene_model: ModelLookup,
    action_model: ModelLookup,
    overlay_model: ModelLookup,
    overlay_types: dict[str, str],
    sink: _Sink,
    references: dict[str, str],
) -> None:
    sid = scene["id"]
    base = [Seg("field", "scenes"), Seg("field", sid)]
    chapter = scene.get("chapter")
    if isinstance(chapter, str):
        sink.text([*base, Seg("field", "chapter")], chapter)
    elif isinstance(chapter, dict) and isinstance(chapter.get("title"), str):
        sink.text([*base, Seg("field", "chapter"), Seg("field", "title")], chapter["title"])
    first_text, first_ref = len(sink.texts), len(sink.refs)
    model = scene_model(str(scene.get("type")))
    if model is not None and isinstance(scene.get("params"), dict):
        _walk_model(model, scene["params"], [*base, Seg("field", "params")], sink)
    params_texts = {item.shown: item.key for item in sink.texts[first_text:]}
    refs = sink.refs[first_ref:]
    del sink.refs[first_ref:]
    beats = scene.get("beats") if isinstance(scene.get("beats"), list) else []
    ids = _item_ids(scene, "beats", beats)
    for beat, bid in zip(beats, ids):
        if not isinstance(beat, dict) or bid is None:
            continue
        path = [*base, Seg("field", "beats"), Seg("field", bid)]
        if isinstance(beat.get("text"), str):
            sink.text([*path, Seg("field", "text")], beat["text"])
        actions = beat.get("actions") if isinstance(beat.get("actions"), list) else []
        for k, raw in enumerate(actions):
            if not isinstance(raw, dict):
                continue
            name, target_key = _action_parts(raw, lambda n: action_model(n) is not None)
            if name is None:
                continue
            at = [*path, Seg("field", "actions"), Seg("index", k)]
            _walk_options(action_model(name), raw, (*ACTION_KEYS, target_key or "target"), at, sink)
            targets = raw.get(target_key) if target_key else None
            if isinstance(targets, str):
                refs.append((format_key([*at, Seg("item", target_key)]), targets))
            elif isinstance(targets, list):
                refs += [
                    (format_key([*at, Seg("item", target_key), Seg("index", i)]), t) for i, t in enumerate(targets) if isinstance(t, str)
                ]
    own = scene.get("overlays")
    if isinstance(own, dict):
        for key, value in own.items():
            if isinstance(value, dict):
                kind = value.get("type") or overlay_types.get(str(key))
                if isinstance(kind, str):
                    _walk_options(overlay_model(kind), value, OVERLAY_KEYS, [*base, Seg("field", "overlays"), Seg("item", str(key))], sink)
    for place, value in refs:
        named = next((part for part in _named_parts(value) if part in params_texts), None)
        if named is not None:
            references[place] = params_texts[named]


def _named_parts(value: str) -> list[str]:
    """The parts of a reference that may name a text: all of it, what follows ``kind:``, and
    what comes before an ``@`` of those (``point:<series>@<label>`` names the series)."""
    parts = [value]
    if ":" in value:
        parts.append(value.split(":", 1)[1])
    parts += [p.split("@", 1)[0] for p in list(parts) if "@" in p]
    return parts


def _renamed(value: str, source: str, text: str) -> str | None:
    """``value`` (a reference) with the name ``source`` replaced by ``text``, where
    :func:`_named_parts` would find it; ``None`` when it does not name ``source``."""
    if value == source:
        return text
    kind, sep, rest = value.partition(":")
    for head, tail in ((kind + sep, rest), ("", value)) if sep else (("", value),):
        if tail == source:
            return head + text
        if tail.startswith(source + "@"):
            return head + text + tail[len(source):]
    return None


# ----- the template: listing merged with an existing file ----------------------------------------


@dataclass
class MergeStats:
    """What :func:`merge_template` did: keys ``untranslated`` (listed without a translation),
    ``kept`` (translation still current), ``stale`` (source changed: text kept and marked,
    also under a new key), ``moved`` (a current translation found under another key of the scene, or in ``removed``, with the
    same source), ``obsolete`` (translated keys gone from the config, kept and marked),
    ``removed`` (keys of every translation in the file's ``removed`` list), ``dropped``
    (untranslated keys gone)."""

    untranslated: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    stale: list[str] = field(default_factory=list)
    moved: list[str] = field(default_factory=list)
    obsolete: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)

    @property
    def translated(self) -> int:
        """Keys with a current translation."""
        return len(self.kept) + len(self.moved)


def _group(key: str) -> str:
    """Texts may move between keys within one scene (a list item inserted before them)."""
    segs = parse_key(key)
    return format_key(segs[:2]) if segs[0].value == "scenes" and len(segs) > 1 else ""


def _entry_hash(entry: TranslationEntry) -> str | None:
    if entry.hash is not None:
        return entry.hash
    return source_hash(entry.source) if entry.source is not None else None


def merge_template(
    items: Sequence[TextItem],
    references: Mapping[str, str],
    existing: TranslationFile | None,
    language: str | None,
    source_language: str | None,
) -> tuple[TranslationFile, MergeStats]:
    """The translation file listing ``items`` (in order), keeping what ``existing`` holds. In
    order: a translation under the same key with the same source is kept, and one whose source moved
    among its siblings follows it, as when the project loads (:func:`_entry_places`); one whose source now
    sits under any other key of the same scene moves there; one of the
    ``removed`` list whose source is in its scene again returns; one whose key remains but whose
    source changed is kept with ``stale: true`` and ``old_source``, unless another entry fits the text
    better (:class:`_Rivals`). A translated entry used by none
    of these is kept as ``obsolete``, or in ``removed`` when its key now holds another text; an
    untranslated one is dropped.
    A hand-written entry without ``source`` / ``hash`` is kept as it is."""
    stats = MergeStats()
    old = dict(existing.entries) if existing is not None else {}
    digests = {item.key: source_hash(item.source) for item in items}
    used: set[str] = set()
    found: dict[str, tuple[str, TranslationEntry]] = {}   # item key -> (how, entry)
    siblings = _SiblingTexts({}, items)
    places = _entry_places(old, siblings)
    for key, place in places.items():   # 1. the same source under the same key, or where it moved among its siblings
        if old[key].translated:
            found[place] = ("stale" if old[key].stale else "kept" if place == key else "moved", old[key])
            used.add(key)
    pool: dict[tuple[str, str], list[str]] = {}
    for key, entry in old.items():
        digest = _entry_hash(entry)
        if key not in used and entry.translated and digest is not None:
            pool.setdefault((_group(key), digest), []).append(key)
    for item in items:   # 2. the same source under another key of the scene
        if item.key in found:
            continue
        candidates = [k for k in pool.get((_group(item.key), digests[item.key]), []) if k not in used]
        if candidates:
            entry = old[candidates[0]]
            found[item.key] = ("stale" if entry.stale else "moved", entry)
            used.add(candidates[0])
    removed = [entry for entry in existing.removed if entry.translated] if existing is not None else []
    for same_key in (True, False):   # 3. a removed translation of the same source, its own key first
        for item in items:
            if item.key in found:
                continue
            wanted = (_group(item.key), digests[item.key])
            for index, entry in enumerate(removed):
                if (entry.key == item.key or not same_key) and (_group(entry.key), _entry_hash(entry)) == wanted:
                    found[item.key] = ("stale" if entry.stale else "moved", TranslationEntry(**entry.model_dump(exclude={"key"})))
                    del removed[index]
                    break
    rivals = _Rivals(existing or TranslationFile(), places, siblings)
    taken = set(places.values())
    for item in items:   # 4. the key remains, its source changed
        previous = old.get(item.key)
        if item.key not in found and item.key not in taken and item.key not in used and previous is not None and previous.translated:
            made_from = _made_from(previous)
            if made_from is not None and _is_alike(made_from, item.source) and rivals.fit_better(item.key, item.key, made_from, item.source):
                continue
            found[item.key] = ("changed", previous)
            used.add(item.key)
    entries: dict[str, TranslationEntry] = {}
    for item in items:
        digest = digests[item.key]
        how, previous = found.get(item.key, ("new", TranslationEntry()))
        if how == "new":
            entries[item.key] = TranslationEntry(source=item.source, hash=digest, text=None)
            stats.untranslated.append(item.key)
        elif how == "changed":
            entries[item.key] = TranslationEntry(
                source=item.source, hash=digest, text=previous.text, stale=True, old_source=_made_from(previous) or previous.source
            )
            stats.stale.append(item.key)
        else:
            entries[item.key] = previous.model_copy(update={"source": item.source, "hash": digest, "obsolete": False})
            {"kept": stats.kept, "stale": stats.stale, "moved": stats.moved}[how].append(item.key)
    for key, entry in old.items():
        if key in used:
            continue
        if key in entries:   # another text took the key
            displaced = RemovedTranslation(key=key, **entry.model_dump(exclude={"obsolete"}))
            if entry.translated and displaced not in removed:
                removed.append(displaced)
        elif entry.translated:
            entries[key] = entry.model_copy(update={"obsolete": True})
            stats.obsolete.append(key)
        else:
            stats.dropped.append(key)
    stats.removed = [entry.key for entry in removed]
    doc = TranslationFile(
        language=language or (existing.language if existing else None),
        source_language=source_language or (existing.source_language if existing else None),
        glossary=existing.glossary if existing else {},
        entries=entries,
        references=dict(references),
        removed=removed,
    )
    return doc, stats


# ----- a project's translations ------------------------------------------------------------------

#: Where ``vidgen translate-template`` writes a variant's file when the config names none.
DEFAULT_FOLDER = "translations"
#: How many keys a warning lists before "and N more".
_SHOWN = 8
#: How much of a changed text a warning shows.
_SHOWN_CHARS = 60
#: The key of a beat's text; the group is the beat's id.
BEAT_TEXT_KEY = re.compile(r"scenes\.\w+\.beats\.(\w+)\.text")


def project_texts(project: Project) -> tuple[list[TextItem], dict[str, str]]:
    """The translatable texts and references of ``project``'s source config (before its own
    translations), with the registered scene types, actions and overlays (call inside a
    project session: :func:`vidgen.extensions.project_session`)."""
    from vidgen import registry

    def scene_model(name: str) -> type[BaseModel] | None:
        entry = registry.find(name)
        return entry.params_model if entry is not None else None

    def action_model(name: str) -> type[BaseModel] | None:
        entry = registry.find_action(name)
        return entry.cls.Options if entry is not None else None

    def overlay_model(name: str) -> type[BaseModel] | None:
        entry = registry.find_overlay(name)
        return entry.cls.Options if entry is not None else None

    return extract_texts(project.source_data, scene_model, action_model, overlay_model)


def _lang_option(tag: str) -> str:
    """The ``--lang`` value in the usual case; ``VidgenError`` for a malformed tag."""
    from vidgen.languages import normalize_language

    try:
        return normalize_language(tag)
    except ValueError as exc:
        raise VidgenError(f"--lang: {exc}") from None


def _same_language(a: str, b: str) -> bool:
    """Whether one tag is the other or its more general form (``pt`` and ``pt-BR``, not ``pt-BR`` and ``pt-PT``)."""
    from vidgen.languages import language_matches

    return language_matches(a, b) or language_matches(b, a)


def _variants_in(base: Project, language: str) -> dict[str, str]:
    """The variants of ``base`` that set ``language``, with the tag each one sets: those with
    exactly this tag, else those with a more general or more specific one."""
    tags = {name: override.get("language") for name, override in base.config.variants.items()}
    same = {name: tag for name, tag in tags.items() if isinstance(tag, str) and _same_language(tag, language)}
    return {name: tag for name, tag in same.items() if tag.lower() == language.lower()} or same


def _other_config_of(base: Project, new_variant: str) -> str | None:
    """The other config in the project folder whose translations the file of ``new_variant`` holds:
    it names the file, or (its entry not added yet) it has the title the file translates."""
    path, rel = template_path(base, new_variant)
    if not path.is_file():
        return None
    entry = read_translation_file(path, rel).entries.get("title")
    title = entry.source if entry is not None and entry.source != as_written(base.source_data.get("title")) else None
    for sibling, data in base.sibling_configs():
        if not isinstance(data, Mapping):
            continue
        variants = data.get("variants")
        parts = [data, *(variants.values() if isinstance(variants, Mapping) else ())]
        files = [part.get("translations") for part in parts if isinstance(part, Mapping)]
        if any(isinstance(file, str) and (base.root / file).resolve() == path.resolve() for file in files):
            return sibling.name
        if title is not None and data.get("title") == title:
            return sibling.name
    return None


def _new_variant_name(base: Project, language: str) -> str:
    """The name of a new variant in ``language``: ``pt``, else ``pt_PT``. A name is taken when a
    variant has it or its translation file is in another language (a variant not yet in the config)
    or belongs to another config in the folder."""
    from vidgen.languages import primary_language

    names = list(dict.fromkeys([primary_language(language), language.replace("-", "_")]))
    for name in names:
        if name in base.config.variants:
            continue
        path, rel = template_path(base, name)
        file_language = read_translation_file(path, rel).language if path.is_file() else None
        if (file_language is None or _same_language(file_language, language)) and _other_config_of(base, name) is None:
            return name
    raise VidgenError(f"--lang {language}: a variant or translation file already uses the name {' and '.join(repr(n) for n in names)}; give a new one with --variant NAME")


def load_for_template(path: str | Path, variant: str | None = None, language: str | None = None) -> tuple[Project, str | None]:
    """The project whose texts ``vidgen translate-template`` lists, and the name of the variant to
    start (``None``: the project's own file). A ``language`` other than the base config's never
    means the base config itself, unless that has ``translations:``: it is the variant in that
    language, or a new one."""
    from vidgen.languages import primary_language
    from vidgen.project import Project

    if language is not None:
        language = _lang_option(language)
    try:
        project = Project.load(path, variant=variant)
    except UnknownVariantError as exc:
        if language is None:
            raise VidgenError(f"{exc}; add --lang TAG to start it") from None
        if variant is None or not re.fullmatch(ID_PATTERN, variant):
            raise VidgenError(f"--variant {variant}: a variant name has only letters, digits and _ (e.g. {language.replace('-', '_')})") from None
        return Project.load(path), variant
    if variant is not None or language is None or project.source_config.translations is not None:
        return project, None
    if primary_language(language) == primary_language(project.config.language):
        return project, None
    found = _variants_in(project, language)
    if len(found) > 1:
        listed = ", ".join(f"{name} ({tag})" for name, tag in found.items())
        raise VidgenError(f"--lang {language}: several variants are in this language: {listed}; choose one with --variant NAME")
    if found:
        return Project.load(path, variant=next(iter(found))), None
    return project, _new_variant_name(project, language)


def template_path(project: Project, new_variant: str | None = None) -> tuple[Path, str]:
    """The translation file of ``project`` and its path as written in the config: the
    ``translations:`` it names, else ``translations/<variant>.yaml`` (``<language>.yaml``, or
    ``translations.yaml``, without a variant). With ``new_variant``: that variant's file."""
    rel = project.source_config.translations if new_variant is None else f"{DEFAULT_FOLDER}/{new_variant}.yaml"
    if rel is None:
        stem = project.variant or project.config.language or "translations"
        rel = f"{DEFAULT_FOLDER}/{stem}.yaml"
    return project.root / rel, rel


@dataclass
class TemplateResult:
    """What ``vidgen translate-template`` wrote: the ``path`` (``rel`` as the config would name
    it), the file's ``language``, the texts listed (``total``), the merge ``stats``, how many
    references, whether the config already names the file (``linked``) and the variant it starts
    (``new_variant``: not in the config yet)."""

    path: Path
    rel: str
    language: str | None
    total: int
    stats: MergeStats
    references: int
    linked: bool
    new_variant: str | None = None

    @property
    def variants_entry(self) -> dict[str, dict[str, Any]] | None:
        """What to add under the config's ``variants:`` for :attr:`new_variant`."""
        if self.new_variant is None:
            return None
        return {self.new_variant: {"language": self.language, "translations": self.rel}}


def write_template(project: Project, language: str | None = None, output: Path | None = None, new_variant: str | None = None) -> TemplateResult:
    """Write (or update) the translation file of ``project`` (a variant, usually): every
    translatable text of its source config merged with what the file already holds
    (:func:`merge_template`). ``language`` (BCP-47) defaults to the config's ``language``;
    ``output`` to :func:`template_path`. ``new_variant``: the file is for a variant of that name
    that the config does not have yet (``project`` is the base config; ``language`` is needed)."""
    from vidgen import extensions
    from vidgen.fileio import write_text_atomic

    if language is not None:
        language = _lang_option(language)
    path, rel = template_path(project, new_variant)
    if output is not None:
        path = output
        try:
            rel = path.resolve().relative_to(project.root.resolve()).as_posix()
        except ValueError:
            rel = str(path)
    elif new_variant is not None and (other := _other_config_of(project, new_variant)) is not None:
        raise VidgenError(f"--variant {new_variant}: {rel} holds the translations of {other}; give another name, or another file with --output FILE")
    with extensions.project_session(project):
        items, references = project_texts(project)
    existing = read_translation_file(path, rel) if path.is_file() else None
    # A variant that does not set its own language has the base's: only --lang names the file's.
    own = project.source_config.language
    if project.variant is not None and own == project.base_config.language:
        own = None
    lang = language or own
    doc, stats = merge_template(items, references, existing, lang, project.base_config.language)
    variant = new_variant or project.variant
    what = f"variant '{variant}'" if variant else "the base config"
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, dump_translation_file(doc, as_written(project.source_data["title"]), what))
    named = project.source_config.translations if new_variant is None else None
    linked = named is not None and (project.root / named).resolve() == path.resolve()
    return TemplateResult(path, rel, doc.language, len(items), stats, len(doc.references), linked, new_variant)


def _few(keys: Sequence[str]) -> str:
    shown = ", ".join(keys[:_SHOWN])
    return shown + (f" and {len(keys) - _SHOWN} more" if len(keys) > _SHOWN else "")


def _shown_change(old: str, new: str) -> tuple[str, str]:
    """The words of ``old`` and ``new`` that differ, each on one line, in quotes, with ``…`` for what is left out."""
    is_spaced = max(map(len, [*old.split(), *new.split()])) <= _SHOWN_CHARS // 2   # else Chinese, Japanese...: by character
    a, b = (text.split() if is_spaced else list(" ".join(text.split())) for text in (old, new))
    start = len(commonprefix([a, b]))
    after = len(commonprefix([a[start:][::-1], b[start:][::-1]]))
    if start in (len(a) - after, len(b) - after):   # words only added or only taken out: show the one before, else after
        start, after = (start - 1, after) if start else (start, max(after - 1, 0))

    def shown(units: list[str]) -> str:
        part = (" " if is_spaced else "").join(units[start : len(units) - after])
        is_cut = len(part) > _SHOWN_CHARS
        return f'"{"…" if start else ""}{part[:_SHOWN_CHARS]}{"…" if after or is_cut else ""}"'

    return shown(a), shown(b)


def reworded_warnings(project: Project, spoken_only: bool = False) -> list[str]:
    """One warning for each text (``spoken_only``: of a beat) that keeps its translation although its
    source changed since it was translated, at most ``_SHOWN``, then how many more there are."""
    report = project.translation
    if report is None:
        return []
    command = f"vidgen translate-template{f' --variant {project.variant}' if project.variant else ''}"
    reworded = {key: change for key, change in report.reworded.items() if not spoken_only or BEAT_TEXT_KEY.fullmatch(key)}
    out = []
    for key, change in list(reworded.items())[:_SHOWN]:
        is_respaced = change.old_source.split() == change.source.split()
        what = "only its spaces" if is_respaced else " -> ".join(_shown_change(change.old_source, change.source))
        out.append(
            f"translations ({report.file}): {key} keeps its translation, but its source changed: {what}; "
            f"check it, run `{command}`, then delete its `stale: true`{'; the numbers differ' if change.numbers_differ else ''}"
        )
    if len(reworded) > _SHOWN:
        out.append(f"translations ({report.file}): and {len(reworded) - _SHOWN} more texts keep their translation although their source changed")
    return out


def has_own_translations(project: Project) -> bool:
    """Whether a variant names a translation file that is not the base config's."""
    return project.source_config.translations not in (None, project.base_config.translations)


def filled_beats(project: Project) -> dict[str, str]:
    """Beat id -> the source text as written, for the beats whose text has variables."""
    found = {}
    for scene in project.source_data.get("scenes") or []:
        beats = scene.get("beats") or []
        found.update({ident: beat["text"].written for ident, beat in zip(_item_ids(scene, "beats", beats), beats) if isinstance(beat.get("text"), Filled)})
    return found


def _is_translated_by_values(written: str) -> bool:
    """Whether ``written`` has no words around its variables: their values translate it."""
    return not has_letter(REFERENCE.sub("", written))


def _before_translations(base: Project, variant: Project) -> list[Project]:
    """``base`` as its config is written, when its own translations hide the texts that ``variant``'s file translates."""
    is_hidden = base.config.translations is not None and has_own_translations(variant)
    return [type(base).load(base.config_file)] if is_hidden else []


def source_text_beats(base: Project, variant: Project) -> tuple[list[str], list[str]]:
    """The ids of the variant's beats that show the source text, in any beat of the base:
    ``(untranslated, stale)``. A text without letters has nothing to translate."""
    report = variant.translation if has_own_translations(variant) else None   # the base's own file translates nothing for the variant
    configs = [base.config, *(written.source_config for written in _before_translations(base, variant))]
    base_texts = {beat.text for config in configs for scene in config.scenes for beat in scene.beats}
    in_base = Variables.of(base.source_data)
    filled = filled_beats(variant)
    untranslated, stale = [], []
    for scene, beat in variant.beats():
        key = f"scenes.{scene.id}.beats.{beat.id}.text"
        if not has_letter(beat.text) or (report is not None and key in report.applied):
            continue
        is_source = beat.text in base_texts
        written = filled.get(beat.id)
        if not is_source and written and not _is_translated_by_values(written):
            # the same text with the variant's values is not translated either
            is_source = in_base.value(written) in base_texts or (report is not None and key in report.untranslated)
        if is_source:
            (stale if report is not None and key in report.stale else untranslated).append(beat.id)
    return untranslated, stale


def source_language_texts(base: Project, variant: Project) -> tuple[list[str], int]:
    """The keys of the variant's texts other than beats (:func:`source_text_beats`) that ``base`` shows
    too and the variant's own translation file does not translate, and how many texts, with beats, the
    variant has. A text without letters does not count (call inside a project session)."""
    items = [item for item in project_texts(variant)[0] if has_letter(item.shown)]
    applied, is_own = variant.translation.applied if variant.translation is not None else {}, has_own_translations(variant)
    in_base = Variables.of(base.source_data)
    base_texts = {item.shown for project in (base, *_before_translations(base, variant)) for item in project_texts(project)[0]}
    keys = []
    for item in items:
        if BEAT_TEXT_KEY.fullmatch(item.key) or (is_own and item.key in applied):
            continue
        written = applied[item.key][1] if item.key in applied else item.source
        # the same text with the variant's values is not translated either
        if item.shown in base_texts or (not _is_translated_by_values(written) and str(in_base.value(written)) in base_texts):
            keys.append(item.key)
    return keys, len(items)


def is_in_other_language(project: Project) -> bool:
    """Whether ``project`` is a variant in another language than the base config (``en-GB`` is not another one than ``en``)."""
    from vidgen.languages import primary_language

    return project.variant is not None and primary_language(project.config.language) != primary_language(project.base_config.language)


def untranslated_warnings(project: Project) -> list[str]:
    """A variant in another language than the base config whose beats still have the source text:
    they are spoken as they are."""
    from vidgen.languages import primary_language

    if not is_in_other_language(project):
        return []
    language, source_language = project.config.language, project.base_config.language or "en"
    untranslated, stale = source_text_beats(project.base_project, project)
    beats = [beat.id for _, beat in project.beats()]
    in_source = [beat_id for beat_id in beats if beat_id in {*untranslated, *stale}]
    if not in_source:
        return []
    return [
        f"{len(in_source)} of {len(beats)} beats still have the source text ({source_language}) although this variant is in "
        f"{language or 'en'}: {_few(in_source)}; translate them (`vidgen translate-template --variant {project.variant}`), "
        f"or set the base config's `language:` if the texts are already in {primary_language(language)}"
    ]


def _left_out_variables(project: Project, items: Sequence[TextItem], report: TranslationReport) -> dict[str, list[str]]:
    """Key -> the variables (``${city}``) of its source text that its translation does not use."""
    found = {}
    for item in items:
        if item.filled is not None and item.key in report.applied:
            used = {ref[1] for ref in REFERENCE.finditer(report.applied[item.key][1])}
            names = dict.fromkeys(ref[1] for ref in REFERENCE.finditer(item.source))
            missing = [f"${{{name}}}" for name in names if name in project.config.vars and name not in used]
            if missing:
                found[item.key] = missing
    return found


def _difference_warnings(items: Sequence[TextItem], report: TranslationReport, source_language: str | None, language: str | None) -> list[str]:
    """One warning for each translation, not ``checked``, with other numbers than its source or without the
    translation of a ``glossary`` term, at most ``_SHOWN``, then how many more there are."""
    where = f"translations ({report.file})"
    out = []
    for item in items:
        if item.key not in report.applied or item.key in report.checked:
            continue
        source, text = (REFERENCE.sub(" ", written) for written in (item.source, report.applied[item.key][1]))
        found = []
        if (numbers := number_difference(source, text, source_language, language)) is not None:
            found.append("source has {}, translation has {}".format(*(", ".join(side) for side in numbers)))
        for term, forms in missing_terms(source, text, report.glossary):
            found.append(f'"{term}" should be ' + " or ".join(f'"{form}"' for form in forms))
        if found:
            out.append(f"{where}: {report.moved.get(item.key, item.key)}: {'; '.join(found)}; correct it, or add `checked: true` to the entry if it is right")
    if len(out) > _SHOWN:
        out[_SHOWN:] = [f"{where}: and {len(out) - _SHOWN} more translations differ from their source in a number or a glossary term"]
    return out


def translation_warnings(project: Project) -> list[str]:
    """``vidgen validate`` warnings about the project's translation file: texts
    not translated (shown in the source language), translations used although their source changed
    (:func:`reworded_warnings`), stale translations (not used), entries that name nothing, names whose translations clash, places that name a translated text but are not
    updated, translations without a variable of their source, with other numbers or without a glossary term (:func:`_difference_warnings`), a file language other than the config's. Empty without ``translations:``."""
    from vidgen import extensions
    from vidgen.languages import primary_language

    report = project.translation
    if report is None:
        return []
    where = f"translations ({report.file})"
    try:
        with extensions.project_session(project):
            items, references = project_texts(project)
    except VidgenError:
        return []  # a project that does not load its extensions: `vidgen validate` reports it
    out = []
    keys = [item.key for item in items]
    if report.missing:
        return [
            f"{where}: the file does not exist, so all {len(keys)} texts show the source text; "
            f"`vidgen translate-template{' --variant ' + project.variant if project.variant else ''}` writes it"
        ]
    missing = [k for k in keys if k not in report.applied and k not in report.stale and k not in report.clashing]
    if missing:
        out.append(f"{where}: {len(missing)} of {len(keys)} texts are not translated and show the source text: {_few(missing)}")
    out += reworded_warnings(project)
    if report.stale:
        out.append(
            f"{where}: {len(report.stale)} translations are not used because their source text changed (stale): "
            f"{_few(report.stale)}; run `vidgen translate-template` (it marks them), "
            "then check those and delete their `stale: true`"
        )
    nowhere = [key for key in report.unknown if read_text(project.source_data, key) is None]
    replaced = [key for key in report.unknown if key not in nowhere]   # another text moved to the place of a deleted one
    if nowhere:
        out.append(
            f"{where}: {len(nowhere)} entries name nothing in the config: {_few(nowhere)}; "
            "run `vidgen translate-template` (it keeps their texts as obsolete)"
        )
    if replaced:
        out.append(
            f"{where}: {len(replaced)} entries translate a text that is gone from its scene: {_few(replaced)}; "
            "run `vidgen translate-template` (it keeps them under `removed`)"
        )
    if report.clashing:
        out.append(
            f"{where}: {len(report.clashing)} names keep the source text because two names of one mapping would become the same: "
            f"{_few(report.clashing)}; give each its own translation"
        )
    left_out = _left_out_variables(project, items, report)
    if left_out:
        names = ", ".join(dict.fromkeys(name for missing_names in left_out.values() for name in missing_names))
        out.append(f"{where}: {len(left_out)} translations leave out a variable of their source text: {_few(list(left_out))} (keep {names} in the text)")
    out += _difference_warnings(items, report, report.source_language or project.base_config.language, report.language or project.config.language)
    outdated = [p for p, k in references.items() if k in report.applied and report.references.get(p) != k]
    if outdated or report.broken:
        places = list(dict.fromkeys([*outdated, *report.broken]))
        out.append(
            f"{where}: {len(places)} places name a translated text but keep its source name: {_few(places)}; "
            "run `vidgen translate-template` to update the file's references"
        )
    file_lang, video_lang = report.language, project.config.language
    if file_lang is not None and primary_language(file_lang) != primary_language(video_lang):
        out.append(f"{where}: the file is in {file_lang} but the video's language is {video_lang or 'not set (English rules)'}; set language: {file_lang}")
    return out


def language_warnings(project: Project) -> list[str]:
    """A variant in another language than the base config that keeps the base's pronunciation
    entries unchanged (they were written for the base language)."""
    from vidgen.languages import primary_language
    from vidgen.pronunciation import applies_to

    if not is_in_other_language(project):
        return []
    lang, base_lang = project.config.language, project.base_config.language
    texts = [beat.text for scene in project.config.scenes for beat in scene.beats]
    inherited = [
        term
        for term, value in project.base_config.pronunciation.items()
        if value is not None
        and project.config.pronunciation.get(term) == value
        and applies_to(value, lang)
        and any(project.pronunciation.apply(text).matched & {term} for text in texts)
    ]
    if not inherited:
        return []
    terms = ", ".join(f"'{t}'" for t in inherited)
    return [
        f"pronunciation: {terms} from the base config ({base_lang or 'English rules'}) also apply in this variant's "
        f"language ({lang}); override them in the variant, set them to null, or give them language: {primary_language(base_lang)}"
    ]
