"""Project: locate and load a project's config (with its ``include:`` files), apply a variant, resolve paths."""

from __future__ import annotations

import copy
import json
import os
from collections.abc import Iterable, Iterator, Mapping
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from vidgen.config import BeatConfig, FormatConfig, SceneConfig, VideoConfig, VoiceConfig, _invalid_config, draft_format, merge_scene_pauses, parse_config
from vidgen.config_lines import ConfigLines, located_errors
from vidgen.cuts import apply_cut
from vidgen.data_files import expand_data_files, expand_variables
from vidgen.delivery import apply_delivery, scene_sources
from vidgen.emotions import Prosody, named_cues, prosody
from vidgen.errors import Problem, UnknownVariantError, VidgenError
from vidgen.fileio import read_user_text
from vidgen.includes import (
    ConfigSource,
    Origin,
    after_variant,
    attributed,
    attributed_error,
    expand_character_size,
    expand_sets,
    project_relative,
    read_project_config,
)
from vidgen.kokoro_voices import voice_parts
from vidgen.pronunciation import Pronunciation, PronunciationValue, Spoken, build_pronunciation, builtin_entries, builtin_list_name, project_entries
from vidgen.sections import expand_sections, section_error, section_problems
from vidgen.translation import TranslationReport, apply_translations, names_key, read_translation_file
from vidgen.variables import Variables, fill, plain_texts
from vidgen.word_anchors import pin_after_lines, pin_translated_anchors, retime_project_anchors
from vidgen.voices import audio_fields, beat_voice_names, ignored_voice_keys, output_format_problems, resolve_voice, speaker_tags
from vidgen.voicesounds import is_tagged_voice, voiced_spoken
from vidgen.yamlload import DuplicateJsonKeyError, DuplicateKeyError, load_json, load_yaml

if TYPE_CHECKING:
    from vidgen.videoplan import VideoPlan

CONFIG_NAMES: tuple[str, ...] = ("video.yaml", "video.yml", "video.json")
CONFIG_SUFFIXES: tuple[str, ...] = (".yaml", ".yml", ".json")
#: Folder of the deliverables (MP4, SRT, chapter list, thumbnail) without ``output_dir:`` or ``--output-dir``.
DEFAULT_OUTPUT_DIR = "output"


def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """Return ``base`` with ``override`` merged in.

    Mappings are merged recursively; any other value (lists included) replaces the base value.
    Neither input is modified.
    """
    merged = copy.deepcopy(dict(base))
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(merged.get(key), Mapping):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _with_variant(data: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """``data`` with a variant's ``override`` deep-merged in; its ``length`` replaces the base's
    whole value (a ``{max}`` merged into a ``{target}`` would be neither)."""
    if "length" in override:
        data = {key: value for key, value in data.items() if key != "length"}
    return deep_merge(data, override)


def find_config_file(path: str | Path) -> Path:
    """Find the config file for ``path`` (a project directory or a config file)."""
    path = Path(path)
    if path.is_file():
        if path.suffix.lower() not in CONFIG_SUFFIXES:
            raise VidgenError(f"{path}: config file must be .yaml, .yml or .json")
        return path
    if not path.is_dir():
        raise VidgenError(f"project not found: {path}")
    found = [path / name for name in CONFIG_NAMES if (path / name).is_file()]
    if not found:
        raise VidgenError(f"no config file in {path} (expected one of: {', '.join(CONFIG_NAMES)})")
    if len(found) > 1:
        names = ", ".join(p.name for p in found)
        raise VidgenError(f"more than one config file in {path} ({names}); keep only one")
    return found[0]


def read_config_file(path: Path) -> Any:
    """Parse a YAML or JSON config file (UTF-8, with or without a byte order mark)."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise VidgenError(f"{path.name}: cannot read file: {exc}") from None
    try:
        if path.suffix.lower() == ".json":
            return load_json(text)
        return load_yaml(text)
    except (DuplicateKeyError, DuplicateJsonKeyError) as exc:
        raise VidgenError(f"{path.name}: {exc}") from None
    except json.JSONDecodeError as exc:
        raise VidgenError(f"{path.name}: invalid JSON at line {exc.lineno}: {exc.msg}") from None
    except yaml.YAMLError as exc:
        raise VidgenError(f"{path.name}: invalid YAML: {exc}") from None


#: Environment variable naming a folder that every file a config refers to must lie in (set by
#: ``vidgen mcp`` for the commands it runs: its ``--root``).
CONFINE_ENV = "VIDGEN_CONFINE_ROOT"
#: Config keys (anywhere in the config, variants and sets included) whose string values are
#: files or folders of the project: scene ``path`` / ``logo``, watermark, thumbnail, stage and
#: layer ``image``, music ``source``, ``pronunciation_file``, ``translations``, ``extensions``,
#: ``web_root``, ``output_dir``, ``soundfont``, a character's ``look.svg`` and a stage prop's ``svg``,
#: a plot's ``data``, a style sheet's ``references``, a shot's ``refs`` (also ``file``), ``sheet``,
#: ``first_frame`` and ``sheet_background``, ``music``, ``backdrop`` and an audio file's ``cover``.
PATH_KEYS = frozenset({"path", "logo", "image", "source", "pronunciation_file", "translations", "extensions", "web_root", "output_dir", "soundfont",
                       "svg", "data", "references", "refs", "file", "sheet", "first_frame", "sheet_background", "music", "backdrop",
                       "cover"})
#: Config keys of mappings whose own string values may be files: ``score.themes`` (name -> music)
#: and the ``clips`` of a ``picture_in_picture`` overlay (scene id -> clip).
FILE_MAPPING_KEYS = frozenset({"themes", "clips"})
#: Config key whose value may name a file among other words: a Kokoro ``voice`` (a blend
#: ``af_bella,own.pt``) whose parts ending in ``.pt`` are voice files Kokoro reads from the
#: current folder.
VOICE_FILE_KEY = "voice"
#: Config key of a mapping whose own string values are such voices: a voice's ``dub`` (language -> voice).
DUB_KEY = "dub"


def _is_outside(path: Path, confine: Path) -> bool:
    """``path`` resolves (links followed) outside the resolved folder ``confine``; ``False`` for
    text that cannot be a file name (too long, a NUL character)."""
    try:
        return not path.resolve().is_relative_to(confine)
    except (OSError, ValueError):
        return False


def require_confined(path: Path) -> None:
    """Raise :class:`VidgenError` when :data:`CONFINE_ENV` is set and ``path`` resolves outside that folder."""
    confine = os.environ.get(CONFINE_ENV)
    if confine and _is_outside(path, folder := Path(confine).resolve()):
        raise VidgenError(f"{path} is outside the allowed folder {folder}")


@dataclass(frozen=True)
class ConfigString:
    """A string of the config: its location, and whether its key makes it a file name
    (:data:`PATH_KEYS`, :data:`FILE_MAPPING_KEYS`) or a voice (:data:`VOICE_FILE_KEY`, :data:`DUB_KEY`)."""

    location: str
    value: str
    names_file: bool
    names_voice: bool


def config_strings(node: Any, where: str = "", key: str = "") -> Iterator[ConfigString]:
    """Every string in ``node``, the value of ``key`` at the config location ``where``."""
    if isinstance(node, Mapping):
        for name, value in node.items():
            here = f"{where}.{name}" if where else str(name)
            if isinstance(value, str):
                names_file = name in PATH_KEYS or (key in FILE_MAPPING_KEYS and name != VOICE_FILE_KEY)
                yield ConfigString(here, value, names_file, name == VOICE_FILE_KEY or key == DUB_KEY)
            else:
                yield from config_strings(value, here, str(name))
    elif isinstance(node, list):
        for k, value in enumerate(node):
            here = f"{where}[{k}]"
            if isinstance(value, str):
                yield ConfigString(here, value, key in PATH_KEYS, False)
            else:
                yield from config_strings(value, here)


def confinement_problems(data: Any, root: Path, confine: Path) -> list[str]:
    """Config locations whose file (a :data:`PATH_KEYS` value or an item of its list, or a string
    in a :data:`FILE_MAPPING_KEYS` mapping, relative to ``root``, or a ``.pt`` part of a ``voice`` or ``dub`` voice,
    relative to ``root`` and to the current folder) resolves outside ``confine`` — through an absolute path, ``..`` or a link. Values that are not paths (a
    quote's ``source`` text, a music bed's name, a voice name) resolve inside and pass."""
    confine = confine.resolve()
    problems: list[str] = []

    def check(value: str, where: str, base: Path = root) -> None:
        if _is_outside(base / value, confine):
            problems.append(f"{where}: {value!r} is outside the allowed folder {confine}")

    def check_voice(value: str, where: str) -> None:
        for part in voice_parts(value):
            if part.endswith(".pt"):
                check(part, where)
                check(part, where, Path.cwd())

    for text in config_strings(data):
        if text.names_voice:
            check_voice(text.value, text.location)
        if text.names_file:
            check(text.value, text.location)
    return list(dict.fromkeys(problems))


def _confine(data: Any, root: Path, source: str) -> None:
    """Raise when :data:`CONFINE_ENV` is set and the config names a file outside that folder."""
    confine = os.environ.get(CONFINE_ENV)
    if not confine:
        return
    problems = confinement_problems(data, root, Path(confine))
    if problems:
        raise VidgenError(f"{source}: files outside the allowed folder:\n" + "\n".join(f"  {p}" for p in problems))


def _section_sources(data: Any, variant: str | None) -> list[int | str] | None:
    """:func:`vidgen.delivery.scene_sources` of a project written with ``sections:`` (its
    ``variant`` merged in); ``None`` when the sections or variables cannot be read (that error is reported)."""
    try:
        expanded = expand_sections(data)
        override = (expanded.get("variants") or {}).get(variant) if variant is not None and isinstance(expanded.get("variants"), Mapping) else None
        return scene_sources(fill(deep_merge(expanded, override) if isinstance(override, Mapping) else expanded))
    except VidgenError:   # raised again before any scene is moved
        return None


def _dump(config: VideoConfig) -> dict[str, Any]:
    """A raw mapping of ``config`` (for a project built from a validated config alone); its
    ``preview`` has only the keys the config sets, so the others still follow a variant's format."""
    data = config.model_dump(mode="json", by_alias=True, exclude_none=True)
    return {**data, "preview": config.preview.model_dump(mode="json", exclude_unset=True)}


def _parsed(data: Any, where: str, origins: Mapping[str, Origin]) -> VideoConfig:
    """:func:`parse_config` with its problems placed where their values are written."""
    try:
        return parse_config(plain_texts(data), where)
    except VidgenError as exc:
        raise attributed_error(exc, origins) from None


def _filled(data: Any, where: str, origins: Mapping[str, Origin], lines: ConfigLines) -> Any:
    """The raw config ``data`` with its ``vars:`` filled in, then the ``pause`` items of its beats
    merged (before anything numbers the beats); ``lines`` follows."""
    try:
        filled = fill(data, where)
    except VidgenError as exc:
        raise attributed_error(exc, origins) from None
    lines.data, lines.variables = merge_scene_pauses(filled), Variables.of(filled)
    return lines.data


def _filled_translation(translated: dict[str, Any], report: TranslationReport, where: str) -> dict[str, Any]:
    """``translated`` with the variables of its translated texts filled in."""
    variables = Variables.of(translated)
    problems = [
        Problem(f"translations ({report.file})", f"{key}: {message}")
        for key, (_, text) in report.applied.items() for message in variables.messages(text, in_key=names_key(key))
    ]
    if problems:
        raise _invalid_config(where, problems)
    return variables.filled_config(translated)


def _with_data_files(data: Any, root: Path, where: str, origins: Mapping[str, Origin]) -> tuple[Any, dict[Path, str]]:
    """:func:`expand_data_files` with its problems placed where their values are written."""
    try:
        return expand_data_files(data, root, where)
    except VidgenError as exc:
        raise attributed_error(exc, origins) from None


def _check_voice(config: VideoConfig, base: VideoConfig, where: str, origins: Mapping[str, Origin]) -> None:
    """Raise for the voice problems of the ``config`` being loaded over ``base`` that
    :func:`parse_config` cannot see: it does not know which provider the project's variants use."""
    problems = output_format_problems(config) + ignored_voice_keys(config, base)[0]
    if problems:
        raise attributed_error(_invalid_config(where, problems), origins)


def _translated(
    data: dict[str, Any], root: Path, where: str, origins: Mapping[str, Origin]
) -> tuple[VideoConfig, tuple[dict[str, Any], VideoConfig], TranslationReport | None]:
    """The config validated from the raw ``data`` with its ``translations:`` file applied:
    the translated config, the source ``(data, config)`` and the report."""
    config = _parsed(data, where, origins)
    source = (data, config)
    if config.translations is None:
        return config, source, None
    rel = config.translations
    if not (root / rel).is_file():  # not written yet: every text shows its source (a validate warning)
        return config, source, TranslationReport(rel, None, missing=True)
    doc = read_translation_file(root / rel, rel)
    translated, report = apply_translations(data, doc, rel)
    translated_where = f"{where} with the translations of {rel}"
    translated = _filled_translation(translated, report, translated_where)
    _confine(translated, root, translated_where)   # an entry can replace any text, a path too
    pin_translated_anchors(translated, data, config)
    parsed = _parsed(translated, translated_where, origins)
    pin_after_lines(parsed, config)
    return parsed, source, report


def _joined(root: Path, config_file: Path, config: VideoConfig) -> VideoConfig:
    """``config`` with the trims of its ``continues: true`` joins set
    (:func:`vidgen.clip_join.join_continuations`); a :class:`VidgenError` lists what disagrees."""
    from vidgen.clip_join import join_continuations

    joined, problems = join_continuations(root, config)
    if problems:
        lines = [f"{config_file.name}: invalid config", *(f"  {problem}" for problem in problems)]
        raise VidgenError("\n".join(lines), problems=problems)
    return joined


def _final_video(root: Path, output_dir: str | None, output: str | None) -> Path:
    """The final MP4 of a config with these ``output_dir:`` and ``output:`` in the folder ``root``."""
    return root / (output_dir or DEFAULT_OUTPUT_DIR) / f"{output or root.name}.mp4"


def is_project_config(data: Any) -> bool:
    """Whether the raw config ``data`` is a video's or an ``audio_only`` project's, not a file of shots,
    a music piece (its ``sections`` have no beats) or a saved ``--json`` document (no ``title``)."""
    if not isinstance(data, dict) or not isinstance(data.get("title"), str):
        return False
    sections = data.get("sections")
    has_beats = isinstance(sections, list) and any(isinstance(section, dict) and "beats" in section for section in sections)
    return isinstance(data.get("scenes"), list) or has_beats


def _video_target(root: Path, data: Any) -> Path | None:
    """The MP4 the raw config ``data`` of the project folder ``root`` renders to (no variant, no
    ``--output-dir``); ``None`` when ``data`` is not a video's config (:func:`is_project_config`, not ``audio_only``)."""
    if not is_project_config(data) or data.get("audio_only") is True:
        return None
    with suppress(VidgenError):   # reported when that config is loaded
        data = _with_variable_files(ConfigSource(data), root, "").data
    data = Variables.of(data).filled_config(data)
    output_dir, output = data.get("output_dir"), data.get("output")
    if not all(value is None or isinstance(value, str) for value in (output_dir, output)):   # an invalid config
        return None
    return _final_video(root, output_dir, output)


def _with_variable_files(included: ConfigSource, root: Path, source: str) -> ConfigSource:
    """``included`` with the values that its ``vars:`` take from CSV files (:func:`expand_variables`)."""
    try:
        data, files = expand_variables(included.data, root, source)
    except VidgenError as exc:
        raise attributed_error(exc, included.origins) from None
    return replace(included, data=data, data_files=files)


def read_config_source(config_file: Path) -> ConfigSource:
    """The config with its ``include:`` files merged and the values of its ``vars:`` read from their CSV
    files, both confined to the folder in ``CONFINE_ENV``."""
    confine = os.environ.get(CONFINE_ENV)
    included = read_project_config(config_file, Path(confine) if confine else None)
    with located_errors(ConfigLines(config_file, included.files, None, included.data)):
        return _with_variable_files(included, config_file.parent, config_file.name)


class Project:
    """A loaded project folder. Create with :meth:`Project.load`."""

    def __init__(
        self,
        root: Path,
        config_file: Path,
        config: VideoConfig,
        variant: str | None,
        base_config: VideoConfig | None = None,
        source: tuple[dict[str, Any], VideoConfig] | None = None,
        translation: TranslationReport | None = None,
        included: ConfigSource | None = None,
        origins: Mapping[str, Origin] | None = None,
        data_files: Mapping[Path, str] | None = None,
    ) -> None:
        self.root = root
        self.config_file = config_file
        self.config = config = _joined(root, config_file, config)
        self.variant = variant
        #: The config without the variant applied (equals ``config`` when there is no variant).
        self.base_config = base_config if base_config is not None else config
        #: The raw config mapping (variant merged) before its ``translations:`` were applied, and
        #: its validated form; for a project built from a config alone, its dump.
        self.source_data, self.source_config = source if source is not None else (_dump(config), config)
        #: What applying the ``translations:`` file did (``None`` without one).
        self.translation = translation
        #: The ``include:`` files merged into the config (absolute, in merge order) and the files
        #: they name (SVGs, pictures).
        self.included_files: tuple[Path, ...] = included.files if included is not None else ()
        self.files_named_by_includes: tuple[Path, ...] = included.named_files if included is not None else ()
        self._included = included   # the config as read, to load the other variants without reading it again
        #: Where values of the merged config are written (included files, sets), for :meth:`attributed`.
        self.origins: dict[str, Origin] = dict(origins or {})
        #: The CSV files that ``data:`` of its charts and tables and ``vars:`` (its variants' too) were read from
        #: -> the config location of each.
        self.data_files: dict[Path, str] = {**(included.data_files if included is not None else {}), **(data_files or {})}
        #: The project's own pronunciation entries (``pronunciation_file`` + ``pronunciation:``,
        #: ``null`` values kept): reading the files here makes a missing or
        #: invalid one a :class:`VidgenError` at load.
        self.pronunciation_entries: dict[str, PronunciationValue] = project_entries(config, root)
        self._pronunciations: dict[str | None, Pronunciation] = {}
        self._own_audio: bool | None = None
        self._voices: dict[str | None, VoiceConfig] = {}
        #: True for :meth:`without_overlays` copies: their renders go to ``build/..._bare``.
        self.bare = False
        #: False for :meth:`without_takes` copies: no generated take is laid over a beat (a
        #: shot's ``guide: final``); their renders go to ``build/..._source``.
        self.takes_shown = True
        #: True for a draft (``vidgen render --draft``): every render of it goes to
        #: ``build/draft...`` in the draft format, every output name ends in ``_draft``, whatever
        #: ``preview`` the path methods are given.
        self.draft = False
        #: True once ``vidgen tts`` gives this config its own audio folder (:attr:`audio_dir`),
        #: also in a dry run, which does not make that folder.
        self.separate_audio = False
        #: The ``--output-dir`` folder (absolute); it wins over ``output_dir:`` (see :attr:`output_dir`).
        self.output_dir_override: Path | None = None
        #: True for a project written with ``sections:``: its problems name the sections.
        self.from_sections = False
        #: Each scene's section index or the key that added it (``cold_open``, ``credits``),
        #: when a cold open or spoken credits moved or added scenes; else ``None``.
        self.section_sources: list[int | str] | None = None

    @classmethod
    def load(
        cls, path: str | Path = ".", variant: str | None = None, output_dir: str | Path | None = None, draft: bool = False,
    ) -> Project:
        """Load the project at ``path`` (directory or config file), optionally applying a variant.

        The ``include:`` files are merged first, the values of ``vars:`` read from their CSV files, the variant's
        overrides deep-merged onto the raw config, then its ``vars:`` filled in, each stage's ``set:`` applied and the ``data:`` files of charts read, all before validation.
        ``output_dir`` (the CLI's ``--output-dir``; relative to the current directory) overrides
        where the deliverables go (:attr:`output_dir`). ``draft``: load it as a draft (:attr:`draft`).
        """
        project = cls._load(path, variant)
        # Not in `_load_config`: it reads `audio_dir`, which loads the other variants (`_audio_differs`).
        retime_project_anchors(project)   # actions at a spoken word, timed by the beats' audio
        if output_dir is not None:
            project.output_dir_override = Path(output_dir).resolve()
        project.draft = draft
        return project

    @classmethod
    def _load(cls, path: str | Path, variant: str | None) -> Project:
        """:meth:`load` without the flags and without timing the word anchors by the audio."""
        config_file = find_config_file(path).resolve()
        included = read_config_source(config_file)
        if not (isinstance(included.data, dict) and "sections" in included.data):
            return cls._load_config(config_file, included, variant)
        sources = _section_sources(included.data, variant)
        try:   # an audio-only project's sections: problems located in its sections
            project = cls._load_config(config_file, included, variant)
        except UnknownVariantError:
            raise
        except VidgenError as exc:
            raise section_error(exc, sources) from None
        project.from_sections = True
        project.section_sources = sources
        return project

    @classmethod
    def _load_config(cls, config_file: Path, included: ConfigSource, variant: str | None) -> Project:
        """:meth:`_load` of the config ``included`` read from ``config_file``."""
        root = config_file.parent
        source = config_file.name
        written = expand_sections(included.data, source)   # an audio-only project's sections
        lines = ConfigLines(config_file, included.files, None, written)
        with located_errors(lines):
            data = _filled(written, source, included.origins, lines)
            _confine(data, root, source)
            lines.data, base_origins = expand_character_size(*expand_sets(*apply_delivery(*apply_cut(data, included.origins))))
            lines.data, data_files = _with_data_files(lines.data, root, source, base_origins)
            base, base_source, base_report = _translated(lines.data, root, source, base_origins)
            if variant is None:
                _check_voice(base, base, source, base_origins)
                return cls(root, config_file, base, None, base, base_source, base_report, included, base_origins, data_files)
        if variant not in base.variants:
            known = ", ".join(sorted(base.variants)) or "(none defined)"
            raise UnknownVariantError(f"{source}: unknown variant '{variant}'; available variants: {known}")
        override = written["variants"][variant]   # merged before filling: its vars also change the base's texts
        where = f"{source} (variant '{variant}')"
        try:
            varied, varied_origins = _with_variant(written, override), after_variant(included.origins, written, override)
            lines = ConfigLines(config_file, included.files, variant, varied)
            with located_errors(lines):
                varied = _filled(varied, where, varied_origins, lines)
                _confine(varied, root, where)
                cut = apply_delivery(*apply_cut(varied, varied_origins, own=data["variants"][variant]))
                lines.data, origins = expand_character_size(*expand_sets(*cut))
                lines.data, data_files = _with_data_files(lines.data, root, where, origins)
                config, merged, report = _translated(lines.data, root, where, origins)
                _check_voice(config, base, where, origins)
                return cls(root, config_file, config, variant, base, merged, report, included, origins, data_files)
        except VidgenError as exc:
            raise VidgenError(str(exc), problems=[p.in_variant(variant) for p in exc.problems]) from None

    def without_overlays(self) -> Project:
        """This project without any overlay (no video ``overlays``, every scene ``overlays:
        false``), rendering into its own folders ``build/<final|preview>[_<variant>]_bare`` (a
        frame thumbnail without overlays); the render worker's ``--bare``."""
        scenes = [scene.model_copy(update={"overlays": False}) for scene in self.config.scenes]
        config = self.config.model_copy(update={"overlays": [], "scenes": scenes})
        bare = self._copy(config)
        bare.bare = True
        return bare

    def without_takes(self) -> Project:
        """This project as vidgen draws it, without overlays and without the generated takes
        picked for its beats, rendering into ``build/<final|preview>[_<variant>]_source``: the
        finished render a shot's ``guide: final`` sends; the worker's
        ``--source``."""
        source = self.without_overlays()
        source.bare = False
        source.takes_shown = False
        return source

    @property
    def base_project(self) -> Project:
        """This project without its variant (itself when it has none), from the config already
        read: loading the base anew refuses what only the variant puts right (its ``output_format``)."""
        return self if self.variant is None else Project(self.root, self.config_file, self.base_config, None)

    def _copy(self, config: VideoConfig) -> Project:
        """A copy of this project (its flags and folders) with ``config``."""
        copy = Project(self.root, self.config_file, config, self.variant, self.base_config, (self.source_data, self.source_config), self.translation)
        copy.included_files, copy.files_named_by_includes, copy.origins = self.included_files, self.files_named_by_includes, self.origins
        copy._included, copy.data_files = self._included, self.data_files
        copy.bare, copy.takes_shown, copy.draft = self.bare, self.takes_shown, self.draft
        copy.output_dir_override, copy.separate_audio = self.output_dir_override, self.separate_audio
        copy.from_sections = self.from_sections
        copy.section_sources = self.section_sources
        return copy

    @property
    def included_labels(self) -> list[str]:
        """The ``include:`` files merged into the config, relative to the project folder."""
        return [project_relative(path, self.root) for path in self.included_files]

    def attributed(self, problems: Iterable[Problem]) -> list[Problem]:
        """``problems`` placed where their values are written: an ``include:`` file (``file``),
        a set's entry (``sets.NAME...``), the scene's own entry (:func:`vidgen.includes.attributed`);
        a project written with ``sections:``, the section's entry."""
        placed = attributed(problems, self.origins)
        return section_problems(placed, self.section_sources) if self.from_sections else placed

    def located(self, problems: Iterable[Problem]) -> list[Problem]:
        """``problems`` (:meth:`attributed`) with the line and the scene each is written in, where those are certain."""
        lines = ConfigLines(self.config_file, self.included_files, self.variant, self.source_data, Variables.of(self.source_data))
        return [lines.locate(problem) for problem in problems]

    # ----- names and paths -------------------------------------------------------------------

    @property
    def output_name(self) -> str:
        """Basename of output files: ``config.output`` or the project folder's name."""
        return self.config.output or self.root.name

    @property
    def audio_dir(self) -> Path:
        """The recorded narration MP3s and their hash files (:attr:`narration_dir`: as they are played): the folder named like the config file in
        :attr:`shared_audio_dir` when it exists (or :attr:`separate_audio`), else :attr:`shared_audio_dir`."""
        shared = self.shared_audio_dir
        own = shared / self.config_file.name
        return own if self.separate_audio or own.is_dir() else shared

    @property
    def narration_dir(self) -> Path:
        """The folder of the beats' MP3s, word times and visemes as they are played: :attr:`audio_dir`, or with
        ``narration.trim`` or ``level_lines`` the copies made here when they are not current (:mod:`vidgen.narration_lines`)."""
        from vidgen import narration_lines

        return narration_lines.narration_dir(self)

    def narration_mp3(self, beat_id: str) -> Path:
        """A beat's MP3 as it is played, in the folder that :attr:`narration_dir` gives (only this beat is brought
        up to date); it may not exist."""
        from vidgen import narration_lines

        return narration_lines.narration_mp3(self, beat_id)

    def narration_cut(self, beat_id: str) -> float:
        """Seconds of a beat's recording in :attr:`audio_dir` that ``narration.trim`` leaves out before its line."""
        from vidgen import narration_lines

        return narration_lines.cut_before(self, beat_id)

    @property
    def shared_audio_dir(self) -> Path:
        """The audio folder that the configs of the project folder share: ``<root>/audio``, or
        ``<root>/audio/<variant>`` when :attr:`has_own_audio` (its voice or beat texts differ from
        the base's, or from those of another variant that adds the same beat)."""
        base = self.root / "audio"
        return base / self.variant if self.variant and self.has_own_audio else base

    @property
    def has_own_audio(self) -> bool:
        """True for a variant whose audio would differ from the base config's: its effective
        ``voice`` differs, or a beat id present in both configs has a different spoken text (its
        text, or the pronunciation of a term in it), a different effective voice (``voices:``;
        a speaker's ``label`` / ``color`` do not count) or a different emotion. Also True when a
        beat id the base does not have differs that way in another variant that shares ``audio/``:
        both then have their own folder."""
        if self.variant is None:
            return False
        if self._own_audio is None:
            self._own_audio = self._audio_differs()
        return self._own_audio

    def _audio_differs(self) -> bool:
        base = self.base_project
        if self._differs_from(base):
            return True
        if {beat.id for _, beat in self.beats()} <= {beat.id for _, beat in base.beats()}:
            return False
        included = self._included if self._included is not None else read_config_source(self.config_file)
        for name in self.base_config.variants:
            if name == self.variant:
                continue
            try:
                other = Project._load_config(self.config_file, included, name)
            except VidgenError:
                continue  # an invalid variant is reported by `vidgen validate`
            if self._differs_from(other) and not other._differs_from(base):
                return True
        return False

    def _differs_from(self, other: Project) -> bool:
        """True when the base voice, or a beat id in both, does not sound the same in ``other``."""
        if audio_fields(self.voice()) != audio_fields(other.voice()):
            return True
        other_spoken = other.spoken_texts()
        for beat_id, spoken in self.spoken_texts().items():
            if beat_id not in other_spoken:
                continue
            if other_spoken[beat_id] != spoken or audio_fields(other.beat_voice(beat_id)) != audio_fields(self.beat_voice(beat_id)):
                return True
            if other.beat_emotion(beat_id) != self.beat_emotion(beat_id):
                return True
        return False

    # ----- voices -------------------------------------------------------------

    def voice_names(self) -> dict[str, str | None]:
        """Beat id -> name of the voice that says it (``None``: the base ``voice:``), video order."""
        return beat_voice_names(self.config)

    def voice(self, name: str | None = None) -> VoiceConfig:
        """The effective voice ``name`` (``None`` / ``default``: the base voice), see
        :func:`vidgen.voices.resolve_voice`."""
        if name not in self._voices:
            self._voices[name] = resolve_voice(self.config, name)
        return self._voices[name]

    def beat_voice(self, beat_id: str) -> VoiceConfig:
        """The effective voice of a beat."""
        names = self.voice_names()
        if beat_id not in names:
            raise VidgenError(f"unknown beat '{beat_id}'")
        return self.voice(names[beat_id])

    def beat_emotion(self, beat_id: str) -> Prosody | None:
        """How a beat's line feels: its ``emotion``, else its voice's; ``None``
        when neither is set or the emotion changes nothing (``neutral``)."""
        beat = self.beat(beat_id)
        return prosody(beat.emotion if beat.emotion is not None else self.beat_voice(beat_id).emotion)

    def speaker_tags(self, mode: str | None = None) -> dict[str, str]:
        """Beat id -> speaker label shown before it (where the speaker changes) when ``mode``
        (default ``subtitles.speakers``) shows names; empty when it is ``off``."""
        mode = self.config.subtitles.speakers if mode is None else mode
        return {} if mode in ("off", "color") else speaker_tags(self.config)

    # ----- pronunciation -------------------------------------------------

    def builtin_list(self, voice: VoiceConfig) -> str | None:
        """The built-in pronunciation list ``voice``'s text goes through
        (:func:`vidgen.pronunciation.builtin_list_name`); ``None`` with
        ``pronunciation_defaults: false`` or when schu-video-generator ships no entries for it."""
        if not self.config.pronunciation_defaults:
            return None
        name = builtin_list_name(voice, self.config.language)
        return name if builtin_entries(name) else None

    def pronunciation_for(self, voice: VoiceConfig) -> Pronunciation:
        """The project's entries over ``voice``'s built-in list (one object per list)."""
        name = self.builtin_list(voice)
        if name not in self._pronunciations:
            self._pronunciations[name] = build_pronunciation(self.pronunciation_entries, self.config.language, name)
        return self._pronunciations[name]

    @property
    def pronunciation(self) -> Pronunciation:
        """How the base voice says terms: the project's entries over its built-in list
        (:meth:`beat_pronunciation` for a beat of another voice)."""
        return self.pronunciation_for(self.voice())

    def beat_pronunciation(self, beat_id: str) -> Pronunciation:
        """How a beat's voice says terms: the project's entries over the built-in list of its
        engine and language."""
        return self.pronunciation_for(self.beat_voice(beat_id))

    def pronounced(self, beat: BeatConfig) -> Spoken:
        """``beat``'s text with its pronunciation applied (no voice sounds or emotion tag)."""
        return self.beat_pronunciation(beat.id).apply(beat.text)

    def builtin_changes(self) -> dict[str, tuple[str, ...]]:
        """Beat id -> the built-in entries that change its spoken text (only such beats), in
        video order."""
        changes = {beat.id: self.pronounced(beat).builtin_terms for _, beat in self.beats()}
        return {beat_id: terms for beat_id, terms in changes.items() if terms}

    def _untagged(self, beat: BeatConfig) -> Spoken:
        """:meth:`spoken` without the emotion's audio tag."""
        spoken = self.pronounced(beat)
        return voiced_spoken(spoken, beat.voice_sounds, self.beat_voice(beat.id)) if beat.voice_sounds else spoken

    def says_nothing(self, beat: BeatConfig) -> bool:
        """Whether ``beat`` gives its voice nothing to say (:func:`vidgen.speech.says_nothing`):
        its pronunciation and voice sounds count, the emotion tag vidgen adds does not."""
        from vidgen.speech import says_nothing   # loads numpy and PyAV

        return says_nothing(self._untagged(beat).spoken)

    def spoken(self, beat: BeatConfig) -> Spoken:
        """What the TTS gets for ``beat``: its text with its pronunciation applied, what its
        voice says for its voice sounds (:func:`vidgen.voicesounds.voiced_spoken`) and, for an
        ElevenLabs v3 voice, its emotion's audio tag before it."""
        spoken = self._untagged(beat)
        cues = named_cues(self.beat_emotion(beat.id)) if is_tagged_voice(self.beat_voice(beat.id)) else None
        return spoken.inserted([(0, f"{cues.tag} ", "emotion")]) if cues is not None else spoken

    def spoken_texts(self) -> dict[str, str]:
        """Beat id -> the text the TTS gets for it (:meth:`spoken`), in video order."""
        return {beat.id: self.spoken(beat).spoken for _, beat in self.beats()}

    @property
    def build_dir(self) -> Path:
        """``<root>/build``: all intermediate render output."""
        return self.root / "build"

    @property
    def extension_dirs(self) -> list[Path]:
        """Configured extension directories (absolute; they may not exist)."""
        return [self.root / d for d in self.config.extensions]

    def render_dir(self, preview: bool) -> Path:
        """Per-quality build folder: ``build/<final|preview|draft>[_<variant>]`` (``draft`` for a
        :attr:`draft`; ``..._bare`` for a project :meth:`without_overlays`, ``..._source`` for one
        :meth:`without_takes`)."""
        name = "draft" if self.draft else "preview" if preview else "final"
        if self.variant:
            name += f"_{self.variant}"
        if self.bare:
            name += "_bare"
        if not self.takes_shown:
            name += "_source"
        return self.build_dir / name

    def film_render_dir(self, preview: bool) -> Path:
        """The :meth:`render_dir` of the film itself, also for a project :meth:`without_overlays`."""
        folder = self.render_dir(preview)
        return folder.with_name(folder.name.removesuffix("_bare")) if self.bare else folder

    def render_format(self, preview: bool) -> FormatConfig:
        """Resolution/fps for a final or preview render, or a :attr:`draft`'s (:func:`draft_format`)."""
        if self.draft:
            return draft_format(self.config.format, self.config.draft)
        return self.config.preview if preview else self.config.format

    def video_plan(self) -> VideoPlan:
        """The planned timeline of the video at the final format's frame rate (a draft's in a draft)."""
        from vidgen.videoplan import VideoPlan

        return VideoPlan(self, self.render_format(False).fps)

    def _output_stem(self, preview: bool) -> str:
        stem = self.output_name
        if self.variant:
            stem += f"_{self.variant}"
        if self.draft:
            stem += "_draft"
        elif preview:
            stem += "_preview"
        return stem

    @property
    def output_dir(self) -> Path:
        """The folder of the deliverables (MP4, SRT, chapter list, thumbnail):
        ``--output-dir`` (:attr:`output_dir_override`), else ``output_dir:`` (relative to the
        project root, or absolute), else ``<root>/output``. Not created here: writers create it."""
        if self.output_dir_override is not None:
            return self.output_dir_override
        return self.root / (self.config.output_dir or DEFAULT_OUTPUT_DIR)

    def output_path(self, preview: bool = False) -> Path:
        """Final video path: ``<output>[_<variant>][_preview|_draft].mp4`` in :attr:`output_dir`."""
        return self.output_dir / f"{self._output_stem(preview)}.mp4"

    def srt_path(self, preview: bool = False) -> Path:
        """Subtitle path matching :meth:`output_path`."""
        return self.output_dir / f"{self._output_stem(preview)}.srt"

    def audio_path(self, preview: bool = False, suffix: str | None = None) -> Path:
        """The sound of an audio-only render matching :meth:`output_path`:
        ``<output>[_<variant>][_preview|_draft].<format>`` (``suffix``, default that of
        ``audio_output.format``)."""
        if suffix is None:
            from vidgen.audio_encode import suffix as format_suffix

            suffix = format_suffix(self.config.audio_output)
        return self.output_dir / f"{self._output_stem(preview)}{suffix}"

    def chapters_path(self, preview: bool = False) -> Path:
        """YouTube chapter list matching :meth:`output_path`: ``<output>[_<variant>][_preview|_draft]_chapters.txt``."""
        return self.output_dir / f"{self._output_stem(preview)}_chapters.txt"

    def thumbnail_path(self, preview: bool = False, suffix: str = ".png") -> Path:
        """Thumbnail matching :meth:`output_path`: ``<output>[_<variant>][_preview|_draft]_thumbnail.png``
        (``suffix`` ``.jpg`` for the JPEG copy)."""
        return self.output_dir / f"{self._output_stem(preview)}_thumbnail{suffix}"

    def publish_path(self) -> Path:
        """The upload texts of the final video (``vidgen publish``): ``<output>[_<variant>][_draft]_publish.txt``."""
        return self.output_dir / f"{self._output_stem(False)}_publish.txt"

    def animatic_path(self) -> Path:
        """The animatic (``vidgen animatic``): ``<output>[_<variant>]_animatic.mp4``
        in :attr:`output_dir`."""
        stem = self.output_name + (f"_{self.variant}" if self.variant else "")
        return self.output_dir / f"{stem}_animatic.mp4"

    def configs_sharing_output(self) -> list[str]:
        """The other config files in the project folder whose video has the same path as this
        config's (letter case, variants and ``--output-dir`` ignored), by name."""
        if self.base_config.audio_only:
            return []
        target = str(self.base_output_path().resolve()).casefold()
        targets = ((path.name, _video_target(self.root, data)) for path, data in self.sibling_configs())
        return [name for name, other in targets if other is not None and str(other.resolve()).casefold() == target]

    def sibling_configs(self) -> list[tuple[Path, Any]]:
        """The other config files in the project folder, by name, each with its raw data (``None``:
        it cannot be read); not the ``include:`` files and the ``.template.`` files."""
        skipped = {self.config_file.resolve(), *(path.resolve() for path in self.included_files)}
        siblings: list[tuple[Path, Any]] = []
        for path in sorted(self.root.iterdir()):
            if path.suffix.lower() not in CONFIG_SUFFIXES or ".template." in path.name or not path.is_file() or path.resolve() in skipped:
                continue
            try:
                siblings.append((path, read_config_file(path)))
            except (VidgenError, ValueError, RecursionError):
                siblings.append((path, None))
        return siblings

    def base_output_path(self) -> Path:
        """The final video without a variant or ``--output-dir``."""
        return _final_video(self.root, self.base_config.output_dir, self.base_config.output)

    def own_name_advice(self, other: str) -> str:
        """Which of this config and ``other`` (:meth:`configs_sharing_output`) to give which
        ``output:``: its file name without the suffix, the default config names last."""
        shared = self.base_output_path().stem.casefold()
        names = sorted((other, self.config_file.name), key=lambda name: (Path(name).stem.casefold() == shared, name in CONFIG_NAMES))
        stem = Path(names[0]).stem
        own = {"output": stem if stem.casefold() != shared else f"{stem}_2"}
        entry = yaml.safe_dump(own, allow_unicode=True, width=1000).strip()   # quotes 01 and no
        return f"give {names[0]} its own name ({entry})"

    def written_paths(self) -> dict[Path, str]:
        """The videos and build folders this project's renders write (final, preview, draft, the
        animatic; also :meth:`without_overlays` and :meth:`without_takes`), each with the render
        that writes it."""
        draft = self._copy(self.config)
        draft.draft = True
        renders = (("final render", self, False), ("preview render", self, True), ("draft render", draft, False))
        paths = {project.output_path(preview): name for name, project, preview in renders}
        paths[self.animatic_path()] = "animatic"
        for name, project, preview in renders:
            paths[project.render_dir(preview)] = name
            paths[project.without_overlays().render_dir(preview)] = f"{name} without overlays"
            paths[project.without_takes().render_dir(preview)] = f"{name} without generated takes"
        return paths

    def export_stem(self, preview: bool = False) -> str:
        """Start of the names of ``vidgen export`` files: ``<output>[_<variant>][_preview|_draft]``."""
        return self._output_stem(preview)

    @property
    def exports_dir(self) -> Path:
        """``<root>/exports``: GIFs and clips written by ``vidgen export``, videos of ``vidgen render --only``."""
        return self.root / "exports"

    def asset(self, rel: str | Path) -> Path:
        """Resolve an asset path relative to the project root; error if it does not exist or
        lies outside the folder in :data:`CONFINE_ENV`."""
        path = self.root / rel
        require_confined(path)
        if not path.exists():
            raise VidgenError(f"asset not found: {rel} (looked for {path})")
        return path

    def named_file(self, text: str) -> Path | None:
        """The existing file the config string ``text`` names (as :meth:`asset` finds it), else ``None``."""
        # two leading slashes would look up a network share on Windows
        if not text or "\n" in text or text.replace("\\", "/").startswith("//"):
            return None
        path = self.root / text
        try:
            return path if path.is_file() else None
        except (OSError, ValueError):  # cannot be a file name: too long, or has a NUL character
            return None

    def asset_text(self, rel: str | Path) -> str:
        """The text of the UTF-8 asset ``rel`` (:meth:`asset`), without a byte order mark; an
        unreadable file or another encoding is a :class:`VidgenError` naming ``rel``."""
        return read_user_text(self.asset(rel), str(rel))

    # ----- scenes and beats ------------------------------------------------------------------

    def scene(self, scene_id: str) -> SceneConfig:
        """Look up a scene by id."""
        for scene in self.config.scenes:
            if scene.id == scene_id:
                return scene
        known = ", ".join(s.id for s in self.config.scenes)
        raise VidgenError(f"unknown scene '{scene_id}'; scenes: {known}")

    def beats(self) -> Iterator[tuple[SceneConfig, BeatConfig]]:
        """Iterate over ``(scene, beat)`` pairs in video order."""
        for scene in self.config.scenes:
            for beat in scene.beats:
                yield scene, beat

    def beat(self, beat_id: str) -> BeatConfig:
        """Look up a beat by id."""
        for _, beat in self.beats():
            if beat.id == beat_id:
                return beat
        raise VidgenError(f"unknown beat '{beat_id}'")

    def interrupted_lines(self) -> dict[str, float]:
        """Beat id -> the full length in seconds of the line of each beat that the next beat
        interrupts, as it would be heard without the cut (not a line that is over before the next beat's ``start:``)."""
        from vidgen.overlap import is_next_joining
        from vidgen.videoplan import beat_seconds

        return {
            beat.id: beat_seconds(self, beat.id, beat.text)
            for scene in self.config.scenes
            for k, (beat, follower) in enumerate(zip(scene.beats, scene.beats[1:]))
            if follower.interrupt and is_next_joining(self, scene, k)
        }

    def estimated_duration(self) -> float:
        """Rough video length in seconds from word counts, padding, the beats' ``start:`` and the scenes' ``duration:``
        (less the crossfades, pushes and wipes, which overlap scenes)."""
        from vidgen.overlap import estimated_seconds
        from vidgen.transitions import effective

        total = 0.0
        for i, scene in enumerate(self.config.scenes):
            total += scene.duration if scene.duration is not None else estimated_seconds(scene, self.config.narration)
            transition = effective(self.config, i)
            if transition.overlaps:
                total -= transition.seconds
        return total
