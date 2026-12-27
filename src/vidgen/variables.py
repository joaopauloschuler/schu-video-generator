"""``vars:``, values written once and used as ``${name}`` in the texts of a config.

``${name}`` or ``${name:format}`` stands for a declared variable in every string value of the config
and its ``include:`` files, not in keys, nor under ``vars``, ``variants`` (a variant is filled when it is
loaded) and ``include``. A string that is only ``${name}`` becomes the value with its type.
A filled value keeps the text it was ``written`` as (:class:`Filled`), which translation files show.
"""

from __future__ import annotations

import copy
import datetime
import difflib
import math
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

import yaml

from vidgen.errors import Problem
from vidgen.number_marks import ENGLISH_MARKS, NumberMarks, localized_number, marks_for
from vidgen.yamlload import changed_number_message, unshared_copy

if TYPE_CHECKING:
    from vidgen.project import Project

#: ``${name}`` or ``${name:format}``.
REFERENCE = re.compile(r"\$\{([A-Za-z0-9_]+)(?::([^{}]*))?\}")
_NAME = re.compile(r"[A-Za-z0-9_]+")
#: The number formats a variable takes: Python's, without a fill character or huge widths.
_FORMAT = re.compile(r"[<>=^]?[-+ ]?#?\d{0,2}[,_]?(?:\.\d{1,2})?[bdeEfFgGoxX%]?")
#: Top-level keys whose strings are left as they are.
_UNFILLED_KEYS = frozenset({"vars", "variants", "include"})
_STR_TAG = "tag:yaml.org,2002:str"
#: A larger whole number is no finite float, so few formats and no number field take it.
_MAX_BITS = 1023


class Filled(str):
    """A text made from variables; ``written`` is the text in the config."""

    written: str

    def __new__(cls, value: str, written: str = "") -> Filled:
        text = super().__new__(cls, value)
        text.written = written
        return text


class FilledInt(int):
    """:class:`Filled` for a whole number."""

    written: str

    def __new__(cls, value: int, written: str = "") -> FilledInt:
        number = super().__new__(cls, value)
        number.written = written
        return number


class FilledFloat(float):
    """:class:`Filled` for a number with a fraction."""

    written: str

    def __new__(cls, value: float, written: str = "") -> FilledFloat:
        number = super().__new__(cls, value)
        number.written = written
        return number


for _kind in (Filled, FilledInt, FilledFloat):
    yaml.SafeDumper.add_representer(_kind, lambda dumper, value: dumper.represent_str(value.written))


def as_written(value: Any) -> Any:
    """``value`` with everything filled in it, at any depth, as it is written in the config (a copy)."""
    return unshared_copy(value, lambda leaf: leaf.written if isinstance(leaf, (Filled, FilledInt, FilledFloat)) else leaf)


def plain_texts(data: Any) -> Any:
    """The config ``data`` with plain ``str`` texts, as code outside vidgen may need them; itself without ``vars:``."""
    if not isinstance(data, Mapping) or not data.get("vars"):
        return data
    return unshared_copy(data, lambda leaf: str(leaf) if isinstance(leaf, Filled) else leaf)


@dataclass(frozen=True)
class Variables:
    """The variables of a config, and the marks their formatted numbers are written with."""

    values: Mapping[str, bool | int | float | str] = field(default_factory=dict)
    marks: NumberMarks = ENGLISH_MARKS

    @classmethod
    def of(cls, data: Any) -> Variables:
        """The variables the raw config ``data`` (filled or not) declares; invalid ones are left out."""
        declared = data.get("vars") if isinstance(data, Mapping) else None
        if not isinstance(declared, Mapping):
            return cls()
        found = cls({name: value for name, value in declared.items() if isinstance(name, str) and _is_value(value)})
        if not found.values:
            return cls()
        return replace(found, marks=_raw_marks(found.filled(data.get("number_marks", "auto")), found.filled(data.get("language"))))

    def value(self, text: str) -> Any:
        """What ``text`` stands for; ``text`` itself when it uses no variable or is already filled."""
        if isinstance(text, Filled) or "${" not in text:
            return text
        whole = REFERENCE.fullmatch(text)
        if whole is not None and whole[2] is None and whole[1] in self.values:
            value = self.values[whole[1]]
            if isinstance(value, bool):
                return value
            return (Filled if isinstance(value, str) else FilledInt if isinstance(value, int) else FilledFloat)(value, text)
        shown = REFERENCE.sub(self._shown, text)
        return text if shown == text else Filled(shown, text)

    def _shown(self, reference: re.Match[str]) -> str:
        if reference[1] not in self.values or self._message(reference) is not None:
            return reference[0]
        value = self.values[reference[1]]
        if reference[2] is not None:
            return localized_number(format(value, reference[2]), self.marks)
        return str(value).lower() if isinstance(value, bool) else str(value)

    def filled(self, value: Any) -> Any:
        """A copy of ``value`` with every string in it, at any depth, filled; mapping keys stay."""
        return unshared_copy(value, lambda leaf: self.value(leaf) if isinstance(leaf, str) else leaf)

    def filled_config(self, data: Mapping[str, Any]) -> Any:
        """The raw config ``data`` filled, each variant in it with its own values; itself without
        variables. A ``${...}`` with a mistake stays as it is (:func:`fill` reports it)."""
        if not self.values:
            return data
        out = {key: value if key in _UNFILLED_KEYS else self.filled(value) for key, value in data.items()}
        if isinstance(data.get("variants"), Mapping):
            out["variants"] = {name: self._filled_variant(data, override) for name, override in data["variants"].items()}
        return out

    def _filled_variant(self, data: Mapping[str, Any], override: Any) -> Any:
        if not isinstance(override, Mapping):
            return override
        own = override.get("vars")
        settings = {key: data[key] for key in ("number_marks", "language") if key in data}
        merged = {**settings, **override, "vars": {**self.values, **(own if isinstance(own, Mapping) else {})}}
        return Variables.of(merged).filled_config(override)

    def messages(self, text: str, in_key: bool = False) -> list[str]:
        """What is wrong with each ``${...}`` of ``text``; ``in_key``: it is a mapping key."""
        if isinstance(text, Filled):
            return []
        if in_key:
            found = [f"{ref[0]} is in a key; variables work only in values" for ref in REFERENCE.finditer(text) if ref[1] in self.values]
        else:
            found = [message for ref in REFERENCE.finditer(text) if (message := self._message(ref)) is not None]
        return list(dict.fromkeys(found))

    def _message(self, reference: re.Match[str]) -> str | None:
        shown, name, spec = reference[0], reference[1], reference[2]
        if name not in self.values:
            close = _close(name, self.values)
            return None if close is None else (
                f"{shown}: no variable '{name}'; did you mean ${{{close}}}? "
                f"(variables: {', '.join(self.values)}; if the text is meant as it is, rename the variable)"
            )
        value = self.values[name]
        if spec is None:
            return None
        if isinstance(value, (bool, str)):
            return f"{shown}: {name} is {'a text' if isinstance(value, str) else 'true/false'}; a format is for numbers"
        examples = "(examples: ${%s:,.0f}, ${%s:.2f})" % (name, name)
        if _FORMAT.fullmatch(spec) is None:
            return f"{shown}: '{spec}' is no number format {examples}"
        try:
            format(value, spec)
        except (ValueError, OverflowError):
            return f"{shown}: '{spec}' is no number format for {value} {examples}"
        return None

    def problems(self, node: Any, where: str, around: tuple[Any, ...] = ()) -> Iterator[Problem]:
        """One problem for each mistake in the strings and keys of ``node``, the value at ``where``."""
        if isinstance(node, str):
            yield from (Problem(where, message) for message in self.messages(node))
        if not isinstance(node, (dict, list)) or any(node is outer for outer in around):   # an alias inside its own anchor
            return
        around = (*around, node)
        if isinstance(node, list):
            for index, item in enumerate(node):
                yield from self.problems(item, f"{where}[{index}]", around)
            return
        for key, item in node.items():
            here = f"{where}.{key}" if where else str(key)
            if isinstance(key, str):
                yield from (Problem(here, message) for message in self.messages(key, in_key=True))
            yield from self.problems(item, here, around)


def _is_value(value: Any) -> bool:
    """Whether a variable can have the value: a text, true/false or a finite number."""
    if isinstance(value, int):
        return value.bit_length() <= _MAX_BITS
    return isinstance(value, str) or (isinstance(value, float) and math.isfinite(value))


def _close(name: str, known: Mapping[str, Any]) -> str | None:
    """The name in ``known`` that ``name`` is probably a slip of."""
    by_fold = {other.casefold(): other for other in known}
    found = difflib.get_close_matches(name.casefold(), by_fold, n=1, cutoff=0.75)
    return by_fold[found[0]] if found else None


def _raw_marks(number_marks: Any, language: Any) -> NumberMarks:
    """:func:`~vidgen.number_marks.marks_for` of a config not validated yet; English marks for invalid settings."""
    from vidgen.config import NumberMarksConfig
    from vidgen.languages import normalize_language

    try:
        chosen = number_marks if number_marks in ("auto", "english") else NumberMarksConfig.model_validate(number_marks)
        return marks_for(chosen, None if language is None else normalize_language(language))
    except (ValueError, TypeError):
        return ENGLISH_MARKS


def _shown_kind(value: Any) -> str:
    if isinstance(value, datetime.date):
        return "a date; put it in quotes"
    kinds = ((type(None), "nothing"), (list, "a list"), (Mapping, "a mapping"), (float, str(value)), (str, "a text"))
    return next((shown for kind, shown in kinds if isinstance(value, kind)), type(value).__name__)


def uses_variable_messages(text: str, declared: Mapping[Any, Any]) -> list[str]:
    """One message for each variable of ``declared`` that ``text``, written in a variable's value, uses."""
    return [f"a variable's value cannot use a variable ({ref[0]})" for ref in REFERENCE.finditer(text) if ref[1] in declared]


def _declaration_problems(data: Mapping[str, Any]) -> list[Problem]:
    """What is wrong with the ``vars:`` of the config and with the names in those of its variants."""
    declared = data.get("vars")
    if declared is not None and not isinstance(declared, Mapping):
        return [Problem("vars", f"give a mapping (name: value lines); got {_shown_kind(declared)}")]
    declared = declared or {}
    found: list[Problem] = []
    for name, value in declared.items():
        messages: list[str] = []
        if not isinstance(name, str) or _NAME.fullmatch(name) is None:
            messages = ["a variable name has only letters, digits and _" + ("" if isinstance(name, str) else "; put it in quotes")]
        elif (changed := changed_number_message(value)) is not None:
            messages = [changed]
        elif isinstance(value, Filled):   # the text of a CSV file
            messages = []
        elif isinstance(value, str):
            messages = uses_variable_messages(value, declared)
        elif not _is_value(value):
            too_large = isinstance(value, int)
            messages = ["the number is too large; put it in quotes" if too_large else f"give a text, a number or true/false; got {_shown_kind(value)}"]
        found += [Problem(f"vars.{name}", message) for message in messages]
    variants = data.get("variants")
    for variant, override in variants.items() if isinstance(variants, Mapping) and not found else ():
        own = override.get("vars") if isinstance(override, Mapping) else None
        for name in own if isinstance(own, Mapping) else ():
            if name not in declared:
                close = _close(str(name), {str(other): None for other in declared})
                hint = f"; did you mean '{close}'?" if close else "."
                found.append(Problem(
                    f"variants.{variant}.vars.{name}",
                    f"no variable '{name}'{hint} A variant changes variables; declare it in the top-level vars: first",
                ))
    return found


def fill(data: Any, source: str = "video.yaml") -> Any:
    """The raw config ``data`` with its variables filled in; ``data`` itself without any. A mistake in
    ``vars:`` or in a ``${...}`` is a :class:`VidgenError` with one problem for each place."""
    from vidgen.config import _invalid_config

    if not isinstance(data, Mapping):
        return data
    problems = _declaration_problems(data)
    variables = Variables.of(data)
    if not problems and variables.values:
        problems = list(variables.problems({key: value for key, value in data.items() if key not in _UNFILLED_KEYS}, ""))
    if problems:
        raise _invalid_config(source, problems)
    return variables.filled_config(data)


def filled_nodes(root: yaml.Node, variables: Variables) -> yaml.Node:
    """The YAML node tree ``root`` (not changed) with its strings filled as :func:`fill` does, each
    node with its own marks."""
    if not variables.values:
        return root
    copies: dict[int, yaml.Node] = {}   # an alias repeats its node

    def filled(node: yaml.Node) -> yaml.Node:
        if id(node) in copies:
            return copies[id(node)]
        copies[id(node)] = out = copy.copy(node)
        if isinstance(node, yaml.MappingNode):
            out.value = [(key, filled(value)) for key, value in node.value]
        elif isinstance(node, yaml.SequenceNode):
            out.value = [filled(item) for item in node.value]
        elif node.tag == _STR_TAG:
            value = variables.value(node.value)
            if not isinstance(value, str):
                kind = "bool" if isinstance(value, bool) else "int" if isinstance(value, int) else "float"
                out.tag, value = f"tag:yaml.org,2002:{kind}", str(value).lower()
            out.value = str(value)
        return out

    return filled(root)


def _strings(node: Any, around: tuple[Any, ...] = ()) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, (dict, list)) and not any(node is outer for outer in around):
        for item in node.values() if isinstance(node, dict) else node:
            yield from _strings(item, (*around, node))


def variable_warnings(project: Project) -> list[str]:
    """``vidgen validate`` warnings: the variables that the config file itself declares and neither the
    config nor a translation file uses. None with extensions, whose code may read ``vars``."""
    from vidgen.includes import origin_of, read_project_config

    if project.variant is not None or not project.config.vars or any(folder.is_dir() for folder in project.extension_dirs):
        return []
    source = read_project_config(project.config_file)
    texts = list(_strings(source.data))
    named = [project.config.translations, *(variant.get("translations") for variant in project.config.variants.values())]
    for path in {project.root / name for name in named if isinstance(name, str)}:
        if path.is_file():   # it loaded, or `vidgen validate` reports it for its variant
            texts.append(path.read_text(encoding="utf-8-sig", errors="replace"))
    used = {ref[1] for text in texts for ref in REFERENCE.finditer(text)}
    own = [name for name in project.config.vars if origin_of(f"vars.{name}", source.origins).file is None]
    return [f"vars: '{name}' is not used" for name in own if name not in used]
