"""The JSON Schema of params that may be written shorter: one item instead of a list, or a plain
value (a name, a number, ``true``) instead of a mapping."""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel

#: The JSON Schema type of each type a model may list in ``also_accepts``.
_JSON_TYPES: dict[type, str] = {str: "string", bool: "boolean", int: "integer", float: "number", list: "array"}


def one_or_list_schema(schema: dict[str, Any]) -> None:
    """JSON Schema of a list that may also be written as one of its items (``of: kit``, ``camera: {move: arc}``),
    which a model's ``before`` validator turns into a list: give it as the field's ``json_schema_extra``."""
    as_list = {key: schema.pop(key) for key in ("type", "items") if key in schema}
    schema["anyOf"] = [as_list["items"], as_list]


class ShorthandModel(BaseModel):
    """A model that may also be written as a plain value, converted by a ``model_validator(mode="before")``."""

    #: The types of those plain values (shown by ``vidgen list-scenes``, accepted by ``vidgen schema``).
    also_accepts: ClassVar[tuple[type, ...]] = ()

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        """The JSON Schema of the mapping, or of any type in ``also_accepts``."""
        mapping = handler(core_schema)
        plain = [{"type": _JSON_TYPES[kind]} for kind in cls.also_accepts if kind in _JSON_TYPES]
        return {"anyOf": [*plain, mapping]} if plain else mapping
