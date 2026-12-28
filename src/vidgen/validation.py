"""Pydantic validation errors as problems of the config the author wrote.

Pydantic reports a value that fits no choice of a union (``transition: a name | a mapping``)
once per choice, each at a location that holds an internal tag for the choice.
:func:`found_errors` follows each location through the model's core schema, where a union is
known for what it is: it drops the tags, and makes one error of the choices, or keeps only the
errors of the choice the author meant.
"""

from __future__ import annotations

import datetime
import difflib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any

from pydantic import BaseModel, ValidationError

from vidgen.errors import Problem
from vidgen.variables import FilledFloat, FilledInt
from vidgen.yamlload import changed_number_message

Location = tuple[str | int, ...]


def format_location(loc: Location) -> str:
    """Render a pydantic error location as a config path, e.g. ``scenes[2].beats[0].id``."""
    out = ""
    for part in loc:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            out += f".{part}" if out else str(part)
    return out


#: Longest wrong value an error message quotes, in characters.
_SHOWN_VALUE = 60

#: pydantic error types whose message is written by vidgen or is not about the value given.
_NOT_ABOUT_VALUE = frozenset({"value_error", "assertion_error", "extra_forbidden", "missing"})
_MAPPING_EXPECTED = frozenset({"dict_type", "mapping_type", "model_type", "model_attributes_type", "dataclass_type"})
_LIST_EXPECTED = frozenset({"list_type", "tuple_type", "set_type", "frozen_set_type"})
_NUMBER_EXPECTED = frozenset({"int_type", "int_parsing", "float_type", "float_parsing"})


def _shown_value(value: Any) -> str:
    """A wrong value as an error message names it: short, on one line, booleans as in YAML."""
    if isinstance(value, dict):
        return "a mapping"
    if isinstance(value, (list, tuple)):
        return "a list"
    if isinstance(value, bool):
        return str(value).lower()
    text = repr(value) if isinstance(value, str) else str(value)
    return text if len(text) <= _SHOWN_VALUE else text[: _SHOWN_VALUE - 3] + "..."


def _value_hint(kind: str, value: Any) -> str | None:
    """What was given and how to fix it, for a pydantic error of type ``kind`` about ``value``."""
    if kind in _NOT_ABOUT_VALUE:
        return None
    if value is None:
        return "the value is empty"
    if kind == "string_type":
        if isinstance(value, bool):
            return f"got {_shown_value(value)}; quote the text (YAML reads unquoted Yes, No, On, Off as true/false)"
        if isinstance(value, (FilledInt, FilledFloat)):
            name = value.written[2:-1]
            return f'got {value} from {value.written}; write "${{{name}:{"d" if isinstance(value, int) else "g"}}}" to use it as text'
        changed = changed_number_message(value)
        if changed is not None:
            return changed
        if isinstance(value, (int, float, datetime.datetime)):   # may differ from what was written: 1.10 is loaded as 1.1
            return f"got {_shown_value(value)}; quote the text as you wrote it (YAML reads unquoted 12:30 as 750, 1.10 as 1.1)"
        if isinstance(value, datetime.date):
            return f'got {value}; quote it: "{value}"'
        if isinstance(value, dict):
            return 'got a mapping; quote text that contains ": "'
    if kind == "finite_number":
        return f"got {_shown_value(value)}"
    if kind in _NUMBER_EXPECTED and isinstance(value, str):
        separators = "; write it without separators (1000, 1.5)" if "," in value else ""
        return f"got {_shown_value(value)}{separators}"
    if kind in _MAPPING_EXPECTED:
        return f"expected a mapping (key: value lines), got {_shown_value(value)}"
    if kind in _LIST_EXPECTED:
        return f"expected a list (- item lines), got {_shown_value(value)}"
    if kind == "union":
        return f"got {_shown_value(value)}"
    return None


#: What a wrong-type error asks for, by the first word of its pydantic type (``int_parsing``).
_FORMS = {"string": "text", "bool": "true/false", "int": "an integer", "float": "a number", "none": "nothing"}


@dataclass(frozen=True)
class FoundError:
    """One mistake: its real config location, pydantic's error type (``union``: no choice of a
    union fits) and the complete message. ``forms`` names what would be accepted, when the value
    is of a wrong type or not one of the names; ``names`` are the literal values among them."""

    loc: Location
    kind: str
    message: str
    value: Any
    forms: tuple[str, ...] = ()
    names: tuple[Any, ...] = ()


def _did_you_mean(value: Any, names: Iterable[Any]) -> str:
    """``; did you mean 'wipe'?`` for text close to one of ``names``, else nothing."""
    known = {name.lower(): name for name in names if isinstance(name, str)}
    close = difflib.get_close_matches(value.lower(), known, n=1) if isinstance(value, str) else []
    return f"; did you mean {known[close[0]]!r}?" if close else ""


def _forms(kind: str, message: str, names: Sequence[Any]) -> tuple[str, ...]:
    """What an error of type ``kind`` says is accepted; empty when the value has a right type."""
    if names:
        return tuple(str(name).lower() if isinstance(name, bool) else repr(name) for name in names)
    if kind in _MAPPING_EXPECTED:
        return ("a mapping (key: value lines)",)
    if kind in _LIST_EXPECTED:
        return ("a list (- item lines)",)
    if kind.endswith(("_type", "_parsing")) or kind == "none_required":
        return (_FORMS.get(kind.split("_")[0]) or message.removeprefix("Input should be "),)
    return ()


def _inner(node: dict[str, Any] | None, definitions: dict[str, Any]) -> dict[str, Any] | None:
    """The first core schema at or inside ``node`` that takes part in error locations (a union,
    fields, a list, ...): validators, defaults, optionals, models and references do not."""
    while node is not None:
        if node["type"] == "definitions":
            definitions.update((d["ref"], d) for d in node["definitions"])
        if node["type"] == "definition-ref":
            node = definitions.get(node["schema_ref"])
        elif isinstance(node.get("schema"), dict):
            node = node["schema"]
        else:
            break
    return node


def _child(node: dict[str, Any] | None, part: Location) -> dict[str, Any] | None:
    """The schema of the field, dict value, dict key (``(name, "[key]")``) or list item ``part``."""
    kind = node["type"] if node else None
    if kind == "model-fields":
        for name, field in node["fields"].items():
            alias = field.get("validation_alias")
            aliases = [alias] if isinstance(alias, str) else [a[0] if isinstance(a, list) else a for a in alias or ()]
            if part[0] in (name, *aliases):
                return field["schema"]
    elif kind == "dict":
        return node.get("keys_schema" if len(part) > 1 else "values_schema")
    elif kind == "tuple":
        items, index = node["items_schema"], node.get("variadic_item_index")
        return items[index if index is not None else part[0]] if index is not None or part[0] < len(items) else None
    elif kind == "list":
        return node.get("items_schema")
    return None


def _choice(branches: list[list[FoundError]], path: Location) -> list[FoundError]:
    """The errors to report for a union at ``path``, given those of each of its choices: a choice
    the value does not have the type of is left out when another choice got further."""
    here = [found for branch in branches for found in branch if found.loc == path]
    misfits = [b for b in branches if all(f.loc == path and f.forms for f in b)]
    if len(misfits) == len(branches):
        value = here[0].value
        forms = list(dict.fromkeys(form for found in here for form in found.forms))
        names = tuple(name for found in here for name in found.names)
        kinds = [found.kind for found in here]
        hints = (_value_hint(k, value) for k in kinds if k == "string_type" or k in _NUMBER_EXPECTED)
        hint = next(filter(None, hints), None) or _value_hint("union", value)
        expected = " or ".join(filter(None, [", ".join(forms[:-1]), forms[-1]]))
        message = f"Input should be {expected}; {hint}{_did_you_mean(value, names)}"
        return [FoundError(path, "union", message, value, tuple(forms), names)]
    kept = [b for b in branches if b not in misfits or any(_may_be_misspelled(f) for f in b)]
    texts = list(dict.fromkeys("; ".join(_below(found, path) for found in branch) for branch in kept))
    if len(texts) == 1:
        return kept[0]
    return [FoundError(path, "union", f"fits none of the accepted forms: {' | '.join(texts)}", here[0].value if here else None)]


def _may_be_misspelled(found: FoundError) -> bool:
    """Whether the wrong value is text that may stand for one of the names, or for a number."""
    return isinstance(found.value, str) and (found.kind in _NUMBER_EXPECTED or any(isinstance(name, str) for name in found.names))


def _below(found: FoundError, path: Location) -> str:
    """The message of ``found``, after its location below ``path``."""
    where = format_location(found.loc[len(path):])
    return f"{where}: {found.message}" if where else found.message


def _resolve(
    errors: list[tuple[Location, dict[str, Any]]], path: Location, schema: dict[str, Any] | None,
    definitions: dict[str, Any], leaf: Callable[[Location, dict[str, Any], Sequence[Any]], FoundError],
) -> list[FoundError]:
    """The errors at or below the config location ``path``, whose core schema is ``schema``, each
    with the rest of its pydantic location; ``leaf`` makes one from its real location, the raw
    error and the literal values accepted there. Without a known schema a location stays as it is."""
    node = _inner(schema, definitions)
    kind = node["type"] if node else None
    found: list[FoundError] = []
    groups: dict[Location, list[tuple[Location, dict[str, Any]]]] = {}
    for rest, item in errors:
        if rest and node:
            size = 2 if kind == "dict" and rest[1:2] == ("[key]",) else 1
            groups.setdefault(rest[:size], []).append((rest[size:], item))
        else:
            names = node["expected"] if kind == "literal" and item["type"] == "literal_error" else ()
            found.append(leaf((*path, *rest), item, names))
    if kind == "tagged-union":
        choices = {str(tag): choice for tag, choice in node["choices"].items()}
        for (tag,), group in groups.items():
            found += _resolve(group, path, choices.get(str(tag)), definitions, leaf)
    elif kind == "union" and len(groups) == len(node["choices"]):   # every choice failed, in this order
        choices = [c[0] if isinstance(c, tuple) else c for c in node["choices"]]
        found += _choice([_resolve(g, path, c, definitions, leaf) for g, c in zip(groups.values(), choices)], path)
    else:
        for part, group in groups.items():
            found += _resolve(group, (*path, *part), _child(node, part), definitions, leaf)
    return found


def _at_entry(found: FoundError) -> FoundError:
    """``found``, about a key of a mapping (``(..., name, "[key]")``), at the entry of that key."""
    loc = found.loc[:-1]
    return replace(found, loc=loc, message=f"key {str(loc[-1])!r}: {found.message}")


def found_errors(error: ValidationError, model: type[BaseModel] | None = None, noun: str = "parameter") -> list[FoundError]:
    """The mistakes behind ``error``, raised by validating ``model``: one per value that fits no
    choice of a union, with the choices' internal tags left out of the locations. Without
    ``model``, pydantic's errors as they are. For ``noun`` see :func:`validation_problems`."""
    from vidgen.describe import accepts_text, unknown_key_message

    def leaf(loc: Location, item: dict[str, Any], names: Sequence[Any]) -> FoundError:
        kind, value = item["type"], item["input"]
        # Model validators raise from the model itself; drop pydantic's "Value error, " prefix.
        message = item["msg"].removeprefix("Value error, ")
        if kind in ("too_short", "too_long") and isinstance(value, str):   # a length limit on a text type with a validator
            word, limit = ("least", item["ctx"]["min_length"]) if kind == "too_short" else ("most", item["ctx"]["max_length"])
            message = f"String should have at {word} {limit} character{'' if limit == 1 else 's'}"
        forms = _forms(kind, message, names)
        if kind == "extra_forbidden" and model is not None:
            message = unknown_key_message(model, item["loc"], noun) or message
        hint_kind = kind
        if kind == "model_type" and not isinstance(value, (list, tuple)) and model is not None and accepts_text(model, item["loc"]):
            hint_kind = "string_type"   # e.g. a bullet written as 2020: quoting it is the fix
        hint = _value_hint(hint_kind, value)
        message += (f"; {hint}" if hint else "") + _did_you_mean(value, names)
        return FoundError(loc, kind, message, value, forms, tuple(names))

    schema = model.__pydantic_core_schema__ if model is not None else None
    found = _resolve([(item["loc"], item) for item in error.errors()], (), schema, {}, leaf)
    return [_at_entry(one) if one.loc[-1:] == ("[key]",) else one for one in found]


def validation_problems(
    error: ValidationError, prefix: Location = (), model: type[BaseModel] | None = None, noun: str = "parameter"
) -> list[Problem]:
    """One :class:`~vidgen.errors.Problem` per mistake; ``prefix`` is prepended to every location
    (e.g. ``("scenes", 2, "params")`` gives ``scenes[2].params.values``). With ``model`` (the
    model validated), a value that fits no choice of a union is one problem, and an unknown key
    gets a did-you-mean message and the known names (``noun``: what a key is called, e.g.
    ``option``). A value of the wrong type gets a hint: what was given and how to write it."""
    return [Problem(format_location((*prefix, *found.loc)), found.message) for found in found_errors(error, model, noun)]


def validation_error_lines(error: ValidationError, prefix: Location = (), model: type[BaseModel] | None = None) -> list[str]:
    """One ``path: message`` line per error (see :func:`validation_problems`)."""
    return [str(problem) for problem in validation_problems(error, prefix, model)]
