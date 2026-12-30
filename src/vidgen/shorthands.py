"""Params that may be written shorter, in vidgen and in its JSON Schema: one item instead of a list, or a
plain value (a name, a number, ``true``) instead of a mapping."""

from __future__ import annotations

from typing import Annotated, Any, ClassVar, Union

from pydantic import AfterValidator, BaseModel

#: The JSON Schema type of each type a model may list in ``also_accepts``.
_JSON_TYPES: dict[type, str] = {str: "string", bool: "boolean", int: "integer", float: "number", list: "array"}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def one_or_many(item: Any) -> Any:
    """The type of a field for a list that may also be written as a single item
    (``highlight: Lint`` means ``[Lint]``); the validated value is always a list."""
    return Annotated[Union[list[item], item], AfterValidator(_as_list)]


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
