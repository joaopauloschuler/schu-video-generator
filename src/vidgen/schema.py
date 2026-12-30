"""JSON Schema export (``vidgen schema``): the schema of ``video.yaml`` and of scene params.

The schemas are generated from the pydantic models (``vidgen.config`` and each scene type's
``Params``) and then made as precise as the registered scene types allow, so an editor or an
AI agent can check a config before running ``vidgen validate``:

- ``scenes[].type`` is an ``enum`` of the registered types, and ``scenes[].params`` is checked
  against the ``Params`` schema of the scene's type (``allOf`` of ``if``/``then``); a type's
  beat count (``beat_count``) becomes ``minItems``/``maxItems`` of ``beats``;
- theme color/size params (``ThemeColor``/``ThemeSize``, marked ``x-vidgen-theme``) accept a
  hex color / positive number or one of the theme's token names (base config and variants);
  icon params (``IconName``, ``x-vidgen-theme: icon``) one of the icon names or aliases
  (built-in and the project's ``assets/icons``);
- the silent-scene rule (``duration`` iff no beats), even ``width``/``height``, optional beat
  ids and the bodies of ``variants`` (partial configs) are expressed too;
- beat ``actions``: the canonical ``{action: NAME, ...}`` form with ``action``
  an ``enum`` of the registered actions and each action's options (``if``/``then``), and the
  shorthand ``{NAME: TARGET, ...options}`` (one ``anyOf`` branch per action). Targets depend on
  the scene's params, so only their shape is checked here;
- ``overlays``: ``type`` an ``enum`` of the registered overlay types and each
  type's options (``if``/``then``); a scene's ``overlays`` overrides are only checked for shape.

What JSON Schema cannot say is left to ``vidgen validate``: unique scene/beat ids, asset files,
``validate_project`` checks, action targets and ``until`` beats, and validators written in
Python. A date is a string in JSON: give it unquoted in YAML and an editor reads it so, but PyYAML makes it a
``datetime.date``, to be turned into text before a check in Python. Dialect: draft 2020-12.
"""

from __future__ import annotations

import copy
import inspect
import logging
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel

from vidgen import __version__
from vidgen.config import ACTION_KEYS, HEX_COLOR_PATTERN, OVERLAY_KEYS, VideoConfig, parse_config
from vidgen.data_files import DATA_FILE_KEYS
from vidgen.describe import other_names, scene_doc
from vidgen.errors import VidgenError
from vidgen.presets import code_styles
from vidgen.project import Project, find_config_file, read_config_file
from vidgen.registry import ActionType, OverlayType, SceneType
from vidgen.theme import Theme

log = logging.getLogger("vidgen.schema")

DIALECT = "https://json-schema.org/draft/2020-12/schema"
#: Annotation on theme color/size and icon params (set by ``vidgen.scene.ThemeToken``).
THEME_KEY = "x-vidgen-theme"
_REF_PREFIX = "#/$defs/"


def theme_tokens(themes: Iterable[Theme]) -> dict[str, list[str]]:
    """``{"color": [...], "size": [...], "icon": [...]}``: the token names defined in any of
    ``themes`` and the icons of the active project (built-ins without one)."""
    from vidgen.icons import active_icons, builtin_icons, icon_names

    colors: set[str] = set()
    sizes: set[str] = set()
    for theme in themes:
        try:
            colors.update(theme.colors)
            sizes.update(theme.sizes)
        except VidgenError:  # unknown preset: `vidgen validate` reports it
            continue
    try:
        icons = icon_names(active_icons())
    except VidgenError:  # a broken project icon folder: `vidgen validate` reports it
        icons = icon_names(builtin_icons())
    return {"color": sorted(colors), "size": sorted(sizes), "icon": icons}


def theme_presets(themes: Iterable[Theme]) -> list[str]:
    """Names of the presets known to any of ``themes`` (built-in and project presets)."""
    return sorted({name for theme in themes for name in theme.presets})


def project_themes(project: Project | None, theme: Theme) -> list[Theme]:
    """``theme`` (the active one, with extension defaults and presets) plus the theme of every
    variant of ``project`` that loads (sharing those), so tokens a variant defines are accepted too."""
    themes = [theme]
    if project is None:
        return themes
    for name in project.config.variants:
        try:
            variant = Project.load(project.config_file, variant=name)
        except VidgenError:
            continue  # `vidgen validate` reports it
        themes.append(theme.derive(variant.config.theme, variant.config.format))
    return themes


def lenient_project(path: str) -> Project:
    """Load the project at ``path`` for its schema or scene types, even if its config is invalid.

    Both are most needed while a config is broken, so when :meth:`Project.load` fails the
    project is loaded from a placeholder config that keeps the file's ``extensions`` and
    ``theme`` (each only if valid) and a warning is logged. A missing project still raises.
    """
    config_file = find_config_file(path).resolve()
    try:
        return Project.load(config_file)
    except VidgenError as exc:
        first = str(exc.problems[0]) if exc.problems else str(exc).splitlines()[0]
    try:
        raw = read_config_file(config_file)
    except VidgenError:
        raw = None
    data: dict[str, Any] = {"title": "schema", "scenes": [{"id": "s", "type": "s", "duration": 1}]}
    for key in ("extensions", "theme"):
        if isinstance(raw, dict) and key in raw:
            try:
                parse_config({**data, key: raw[key]})
            except VidgenError:
                continue
            data[key] = raw[key]
    log.warning(
        "%s is not valid (run `vidgen validate`); only its extensions and theme are used, "
        "as far as they are valid. First problem: %s",
        config_file.name,
        first,
    )
    return Project(config_file.parent, config_file, parse_config(data, config_file.name), None)


# ----- helpers -----------------------------------------------------------------------------------


def _walk(node: Any) -> Iterable[dict[str, Any]]:
    """Every JSON object inside ``node`` (depth first, parents before children)."""
    if isinstance(node, dict):
        yield node
        for value in list(node.values()):
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def _apply_theme(schema: dict[str, Any], tokens: dict[str, list[str]]) -> None:
    """Replace the type of every ``x-vidgen-theme`` node by ``hex|number`` or a token name (an
    icon name for ``icon``)."""
    for node in _walk(schema):
        kind = node.get(THEME_KEY)
        if kind == "icon":
            node["enum"] = tokens["icon"]
            continue
        if kind not in ("color", "size"):
            continue
        for key in ("type", "anyOf", "pattern"):
            node.pop(key, None)
        literal = (
            {"type": "string", "pattern": HEX_COLOR_PATTERN}
            if kind == "color"
            else {"type": "number", "exclusiveMinimum": 0}
        )
        node["anyOf"] = [literal, {"enum": tokens[kind]}]


def _fix_dict_keys(schema: dict[str, Any]) -> None:
    """pydantic writes ``dict[Identifier, X]`` as ``patternProperties`` alone, which lets keys
    that do not match through; use ``propertyNames`` + ``additionalProperties`` instead."""
    for node in _walk(schema):
        patterns = node.get("patternProperties")
        if node.get("type") == "object" and isinstance(patterns, dict) and len(patterns) == 1 and "properties" not in node:
            (pattern, value), = patterns.items()
            del node["patternProperties"]
            node["propertyNames"] = {"pattern": pattern}
            node["additionalProperties"] = value


_LENGTH_KEYWORDS = {
    "array": {"minLength": "minItems", "maxLength": "maxItems"},
    "object": {"minLength": "minProperties", "maxLength": "maxProperties"},
    "string": {"minLength": "minLength", "maxLength": "maxLength"},
}


def _fix_union_lengths(schema: dict[str, Any]) -> None:
    """pydantic puts ``min_length``/``max_length`` of a union field on the ``anyOf`` as
    ``minLength``/``maxLength``, which only apply to strings; move them to each branch with the
    keyword of its type (``minItems`` for arrays, ``minProperties`` for objects)."""
    for node in _walk(schema):
        branches = node.get("anyOf")
        if not isinstance(branches, list) or "type" in node:
            continue
        for key in ("minLength", "maxLength"):
            if key not in node:
                continue
            value = node.pop(key)
            for branch in branches:
                keyword = _LENGTH_KEYWORDS.get(branch.get("type"), {}).get(key)
                if keyword is not None:
                    branch[keyword] = value


def _params(entry: SceneType, tokens: dict[str, list[str]], prefix: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The params schema of ``entry`` and its nested definitions (named ``<prefix><Model>``)."""
    model: type[BaseModel] | None = entry.params_model
    if model is None:
        return {"type": "object", "title": f"{entry.name} params", "description": "free-form params (no Params model)"}, {}
    schema = model.model_json_schema(ref_template=_REF_PREFIX + prefix + "{model}")
    defs = {prefix + name: value for name, value in schema.pop("$defs", {}).items()}
    schema["title"] = f"{entry.name} params"
    _add_synonyms(schema, model)
    for part in (schema, defs):
        _apply_theme(part, tokens)
        _fix_dict_keys(part)
        _fix_union_lengths(part)
    if entry.name in DATA_FILE_KEYS and "data" in model.model_fields:   # `data:` gives what is required
        schema["anyOf"] = [{"required": schema.pop("required")}, {"required": ["data"]}]
    return schema, defs


def _add_synonyms(schema: dict[str, Any], model: type[BaseModel]) -> None:
    """Properties for the other names a field accepts (``title`` for ``heading``...), each with
    the field's schema; giving both is an error (``not`` + ``required``)."""
    props = schema.get("properties", {})
    pairs = []
    for name, field in model.model_fields.items():
        for other in other_names(field):
            if name in props and other not in props:
                props[other] = {**copy.deepcopy(props[name]), "description": f"Another name for {name}."}
                pairs.append({"required": [name, other]})
    if pairs:
        schema["not"] = {"anyOf": pairs}


def _beat_limits(entry: SceneType) -> dict[str, Any] | None:
    """``then`` constraints for ``beats`` from the type's ``beat_count`` (``None``: any number)."""
    spec = entry.cls.beat_count
    if spec is None:
        return None
    lo, hi = (spec, spec) if isinstance(spec, int) else spec
    beats: dict[str, Any] = {}
    if lo:
        beats["minItems"] = lo
    if hi is not None:
        beats["maxItems"] = hi
    out: dict[str, Any] = {"properties": {"beats": beats}}
    if lo:
        out["required"] = ["beats"]
    return out


def _type_description(entry: SceneType) -> str:
    lines = [f"Scene type '{entry.name}' ({entry.origin})."]
    doc = scene_doc(entry)
    if doc:
        lines.append(doc)
    beats = entry.cls.beat_count_text()
    if beats:
        lines.append(f"Narrates {beats}.")
    return "\n\n".join(lines)


def _scene_schema(
    entries: list[SceneType], tokens: dict[str, list[str]], actions: list[ActionType]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The schema of one ``scenes[]`` item and the definitions it refers to."""
    scene = copy.deepcopy(VideoConfig.model_json_schema()["$defs"]["SceneConfig"])
    defs: dict[str, Any] = {"BeatConfig": _beat_schema()}
    defs.update(_action_defs(actions, tokens))
    props = scene["properties"]
    props["type"] = {
        "description": props["type"].get("description", ""),
        "enum": [e.name for e in entries],
    }
    props["beats"]["items"] = {"$ref": _REF_PREFIX + "BeatConfig"}
    rules: list[dict[str, Any]] = [
        {
            # A silent scene (no beats) needs a duration.
            "if": {"required": ["beats"], "properties": {"beats": {"minItems": 1}}},
            "else": {"required": ["duration"], "properties": {"duration": {"type": "number", "exclusiveMinimum": 0}}},
        }
    ]
    for entry in entries:
        name = f"scene.{entry.name}"
        params, nested = _params(entry, tokens, f"{name}.")
        params["description"] = _type_description(entry)
        defs[name] = params
        defs.update(nested)
        then: dict[str, Any] = {"properties": {"params": {"$ref": _REF_PREFIX + name}}}
        if params.get("required") or "anyOf" in params:
            then["required"] = ["params"]
        limits = _beat_limits(entry)
        if limits is not None:
            then["properties"].update(limits["properties"])
            then["required"] = then.get("required", []) + limits.get("required", [])
        rules.append({"if": {"required": ["type"], "properties": {"type": {"const": entry.name}}}, "then": then})
    scene["allOf"] = rules
    return scene, defs


def _beat_schema() -> dict[str, Any]:
    """BeatConfig with an optional ``id`` (filled in as ``<scene id>_b<n>`` when omitted) and
    ``actions`` items in either form (:func:`_action_defs`)."""
    beat = copy.deepcopy(VideoConfig.model_json_schema()["$defs"]["BeatConfig"])
    beat["required"] = [r for r in beat["required"] if r != "id"]
    beat_id = beat["properties"]["id"]
    beat["properties"]["id"] = {
        "description": beat_id.pop("description", ""),
        "anyOf": [beat_id, {"type": "null"}],
    }
    beat["properties"]["actions"]["items"] = {
        "anyOf": [{"$ref": _REF_PREFIX + "ActionConfig"}, {"$ref": _REF_PREFIX + "ActionShorthand"}]
    }
    return beat


def _action_defs(actions: list[ActionType], tokens: dict[str, list[str]]) -> dict[str, Any]:
    """``ActionConfig`` (``{action: NAME, ...}``), ``ActionShorthand`` (``{NAME: TARGET, ...}``)
    and each action's options model (``action.NAME``) with its nested definitions."""
    canonical = copy.deepcopy(VideoConfig.model_json_schema()["$defs"]["ActionConfig"])
    canonical.pop("additionalProperties", None)
    _fix_union_lengths(canonical)
    common = canonical["properties"]
    common["action"] = {"description": common["action"].get("description", ""), "enum": [a.name for a in actions]}
    defs: dict[str, Any] = {}
    rules: list[dict[str, Any]] = []
    shorthands: list[dict[str, Any]] = []
    for entry in actions:
        name = f"action.{entry.name}"
        options = entry.cls.Options.model_json_schema(ref_template=_REF_PREFIX + name + ".{model}")
        nested = {f"{name}.{key}": value for key, value in options.pop("$defs", {}).items()}
        for part in (options, nested):
            _apply_theme(part, tokens)
            _fix_dict_keys(part)
            _fix_union_lengths(part)
        options["title"] = f"{entry.name} options"
        options["description"] = f"Action '{entry.name}' ({entry.origin}). " + (inspect.cleandoc(entry.cls.__doc__ or ""))
        defs[name] = options
        defs.update(nested)
        option_props = options.get("properties", {})
        required = list(options.get("required", []))  # options without a default (transform's into)
        keys = {key: {} for key in ACTION_KEYS}
        target = copy.deepcopy(common["target"])
        if entry.cls.number_target:  # the shorthand ``- wind: 0.6``
            target = {"description": target.get("description", ""), "anyOf": [{"type": "number"}, *target["anyOf"]]}
        then: dict[str, Any] = {"properties": {**keys, **option_props}, "additionalProperties": False}
        if required:
            then["required"] = required
        rules.append({"if": {"required": ["action"], "properties": {"action": {"const": entry.name}}}, "then": then})
        rest = {key: copy.deepcopy(common[key]) for key in ACTION_KEYS if key not in ("action", "target")}
        shorthands.append(
            {
                "title": f"{entry.name} (shorthand)",
                "type": "object",
                "required": [entry.name, *required],
                "properties": {entry.name: target, **rest, **option_props},
                "additionalProperties": False,
            }
        )
    canonical["allOf"] = rules
    defs["ActionConfig"] = canonical
    defs["ActionShorthand"] = {
        "description": "Shorthand of an action: {NAME: TARGET, ...options}, the action name as the first key.",
        "anyOf": shorthands,
    }
    return defs


def _overlay_defs(overlays: list[OverlayType], tokens: dict[str, list[str]]) -> dict[str, Any]:
    """``OverlayConfig`` with ``type`` an ``enum`` of the overlay types and, per type, its
    options (``if``/``then``), and each type's options model (``overlay.NAME``)."""
    canonical = copy.deepcopy(VideoConfig.model_json_schema()["$defs"]["OverlayConfig"])
    canonical.pop("additionalProperties", None)
    common = canonical["properties"]
    common["type"] = {"description": common["type"].get("description", ""), "enum": [o.name for o in overlays]}
    defs: dict[str, Any] = {}
    rules: list[dict[str, Any]] = []
    for entry in overlays:
        name = f"overlay.{entry.name}"
        options = entry.cls.Options.model_json_schema(ref_template=_REF_PREFIX + name + ".{model}")
        nested = {f"{name}.{key}": value for key, value in options.pop("$defs", {}).items()}
        for part in (options, nested):
            _apply_theme(part, tokens)
            _fix_dict_keys(part)
            _fix_union_lengths(part)
        options["title"] = f"{entry.name} options"
        options["description"] = f"Overlay '{entry.name}' ({entry.origin}). " + inspect.cleandoc(entry.cls.__doc__ or "")
        defs[name] = options
        defs.update(nested)
        then: dict[str, Any] = {"properties": {**{key: {} for key in OVERLAY_KEYS}, **options.get("properties", {})}, "additionalProperties": False}
        if options.get("required"):
            then["required"] = list(options["required"])
        rules.append({"if": {"required": ["type"], "properties": {"type": {"const": entry.name}}}, "then": then})
    canonical["allOf"] = rules
    defs["OverlayConfig"] = canonical
    return defs


def _yaml_on_key(schema: dict[str, Any]) -> None:
    """YAML 1.1 (PyYAML, some editors' YAML-to-JSON) reads a bare key ``on`` as the boolean
    ``true``, written ``"true"`` in JSON; schu-video-generator takes it as ``on`` (a prop, an iso object), so
    the schema takes a ``"true"`` key wherever it takes a boolean ``on``."""
    for node in _walk(schema):
        props = node.get("properties")
        on = props.get("on") if isinstance(props, dict) else None
        boolean = isinstance(on, dict) and (on.get("type") == "boolean" or any(isinstance(o, dict) and o.get("type") == "boolean" for o in on.get("anyOf", ())))
        if boolean and "true" not in props:   # a plain or an optional (``bool | None``) boolean
            props["true"] = {**on, "description": "The key `on` as YAML 1.1 reads it unquoted: the same as `on`."}


def _document(title: str, description: str, schema: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    """A top-level schema: ``$schema``, our title/description, ``schema``'s keywords, ``$defs``."""
    for part in (schema, defs):
        _yaml_on_key(part)
    out: dict[str, Any] = {
        "$schema": DIALECT,
        "title": title,
        "description": description,
        "$comment": f"generated by schu-video-generator {__version__}",
    }
    out.update((k, v) for k, v in schema.items() if k not in ("title", "description", "$defs"))
    if defs:
        out["$defs"] = dict(sorted(defs.items()))
    return out


# ----- public ------------------------------------------------------------------------------------


def params_schema(entry: SceneType, themes: Iterable[Theme]) -> dict[str, Any]:
    """The JSON Schema of one scene type's ``params`` (``vidgen schema --scene TYPE``)."""
    schema, defs = _params(entry, theme_tokens(themes), "")
    return _document(f"{entry.name} params", _type_description(entry), schema, defs)


def _actions(actions: list[ActionType] | None) -> list[ActionType]:
    from vidgen import registry

    return registry.all_actions() if actions is None else actions


def scene_schema(entries: list[SceneType], themes: Iterable[Theme], actions: list[ActionType] | None = None) -> dict[str, Any]:
    """The JSON Schema of one ``scenes[]`` item with every type's params (``vidgen schema --all``);
    ``actions`` default to the registered ones."""
    scene, defs = _scene_schema(entries, theme_tokens(themes), _actions(actions))
    description = "One item of `scenes` in video.yaml; `params` are checked against the schema of its `type`."
    return _document("schu-video-generator scene", description, scene, defs)


def _add_sections(schema: dict[str, Any], scene: dict[str, Any]) -> None:
    """``sections:`` (an audio-only project's scenes; :mod:`vidgen.sections`) in
    the config schema: a project gives ``scenes`` or ``sections``. A section's ``voice``, ``room``,
    ``music`` and ``sfx`` are a scene's; its beats are beats or plain strings."""
    scene_props = scene["properties"]
    shared = {key: copy.deepcopy(scene_props[key]) for key in ("voice", "room", "music", "sfx", "ambience")}
    named = {"id": {"type": "string", "description": "Section id (default s<n>)."}}
    section = {
        "type": "object",
        "description": "A section: its lines (beats or plain strings), read in order; a title starts a chapter.",
        "properties": {
            **named,
            "title": {"type": "string", "description": "Heading: the chapter's title."},
            **shared,
            "beats": {"type": "array", "minItems": 1, "items": {"anyOf": [{"type": "string"}, {"$ref": _REF_PREFIX + "BeatConfig"}]}},
        },
        "required": ["beats"],
        "additionalProperties": False,
    }
    pause = {
        "type": "object",
        "description": "Silence between sections (seconds), with its own sfx, music, ambience and room.",
        "properties": {**named, "pause": {"type": "number", "exclusiveMinimum": 0},
                       **{key: shared[key] for key in ("music", "sfx", "ambience", "room")}},
        "required": ["pause"],
        "additionalProperties": False,
    }
    schema["properties"]["sections"] = {
        "type": "array",
        "minItems": 1,
        "description": "An audio-only project's scenes, without pictures (instead of scenes): sections {title, voice, room, music, sfx, ambience, beats} and pauses {pause: S}.",
        "items": {"anyOf": [section, pause]},
    }
    required = schema.get("required", [])
    if "scenes" in required:
        schema["required"] = [r for r in required if r != "scenes"]
        schema["oneOf"] = [{"required": ["scenes"]}, {"required": ["sections"]}]


def config_schema(
    entries: list[SceneType],
    themes: Iterable[Theme],
    actions: list[ActionType] | None = None,
    overlays: list[OverlayType] | None = None,
) -> dict[str, Any]:
    """The JSON Schema of the whole ``video.yaml`` for the given scene types, actions and overlay
    types (default: the registered ones) (``vidgen schema``)."""
    from vidgen import registry

    schema = VideoConfig.model_json_schema()
    _fix_dict_keys(schema)
    defs = schema.pop("$defs")
    themes = list(themes)
    theme_props = defs["ThemeConfig"]["properties"]
    theme_props["preset"]["anyOf"] = [{"enum": theme_presets(themes)}, {"type": "null"}]
    theme_props["code_style"]["anyOf"] = [{"enum": code_styles()}, {"type": "null"}]
    tokens = theme_tokens(themes)
    scene, scene_defs = _scene_schema(entries, tokens, _actions(actions))
    defs.update(scene_defs, SceneConfig=scene)
    defs.update(_overlay_defs(registry.all_overlays() if overlays is None else overlays, tokens))
    props = schema["properties"]
    # A variant is a partial config deep-merged onto this one: the same keys, none required.
    variant_props = {key: copy.deepcopy(value) for key, value in props.items() if key != "variants"}
    # ... and so is a variable's mapping, merged onto the base's.
    for choice in variant_props["vars"]["additionalProperties"]["anyOf"]:
        choice.pop("required", None)
    props["variants"]["additionalProperties"] = {
        "type": "object",
        "description": "Partial config deep-merged onto the base config (mappings merge, lists replace).",
        "properties": variant_props,
        "additionalProperties": False,
    }
    _add_sections(schema, scene)
    description = (
        "Config of a schu-video-generator video project (docs/CONFIG.md). Scene types: "
        + ", ".join(e.name for e in entries)
        + ". Not expressible here, checked by `vidgen validate`: unique scene and beat ids, "
        "files referenced by params, and checks written in Python."
    )
    return _document("schu-video-generator video.yaml", description, schema, defs)
