"""The catalogue of score-file instruments and effects in words (``vidgen music patches``): what each one sounds like, its settings with default and range, and
how each effect is written."""

from __future__ import annotations

from typing import Any

from vidgen.studio.effects import EFFECTS, Field
from vidgen.studio.instruments import GROUPS, INSTRUMENTS, Instrument, Setting, find_instrument
from vidgen.studio.kit import hit_catalog

_KIND_WORDS = {
    "kit": "a drum kit: steps of its hits by name (kick . hat? . snare+hat)",
    "drum": "a drum or noise: steps of x X o . - (no pitch)",
    "note": "notes: steps of degrees, notes, x (the bass note) or * (the chord)",
    "pad": "a pad: play: chords holds the progression, or notes and chords in steps",
}


def _number(value: float) -> float | int:
    return int(value) if float(value).is_integer() else value


def _field(f: Field) -> dict[str, Any]:
    return {"default": f.default, "low": f.low, "high": f.high, "words": f.words}


def _setting(s: Setting) -> dict[str, Any]:
    """A setting as data; one with named values also has ``choices`` (the names of 0, 1, ...)."""
    out: dict[str, Any] = {"default": _number(s.default), "low": _number(s.low), "high": _number(s.high), "words": s.words}
    if s.choices:
        out["choices"] = list(s.choices)
    return out


def _in_order(group: str) -> list[Instrument]:
    """The instruments of a family, each followed by its presets."""
    members = [i for i in INSTRUMENTS.values() if i.group == group]
    return sorted(members, key=lambda i: [m.name for m in members].index(i.preset_of if i.preset_of in {m.name for m in members} else i.name))


def patch_catalog() -> dict[str, Any]:
    """Every instrument (name, family, kind, description, level, default octave, settings;
    ``range`` when it has a written one; a drum kit's ``hits`` with their General MIDI ``keys``; ``dynamics: true`` when a dynamic mark changes its tone
    as well as its level, ``slurs: true`` when it can slur, ``preset_of``: the
    instrument a preset is, with other defaults) and every effect
    (description, example, fields), as data."""
    return {
        "instruments": [
            {
                "name": i.name,
                "group": i.group,
                "kind": i.kind,
                "plays": _KIND_WORDS["kit" if i.hits else i.kind],
                "words": i.words,
                "level": i.level,
                "octave": i.octave,
                "settings": {k: _setting(s) for k, s in i.settings.items()},
                **({"range": list(i.range)} if i.range else {}),
                **({"hits": {name: {"keys": list(keys), "words": words} for name, (keys, words) in hit_catalog().items()}} if i.hits else {}),
                **({"dynamics": True} if i.respond is not None else {}),
                **({"slurs": True} if i.slurs is not None else {}),
                **({"preset_of": i.preset_of} if i.preset_of else {}),
            }
            for group in GROUPS
            for i in _in_order(group)
        ],
        "effects": [{"name": e.name, "words": e.words, "example": e.example, "fields": {k: _field(f) for k, f in e.fields.items()}} for e in EFFECTS.values()],
    }


def _range(f: dict[str, Any]) -> str:
    if f["low"] is None:
        if f["default"] is None:
            return "required"
        return f"default {str(f['default']).lower() if isinstance(f['default'], bool) else f['default']}"
    default = "none" if f["default"] is None else f"{_number(f['default'])}"
    return f"default {default}, {_number(f['low'])} to {_number(f['high'])}"


def patch_named(name: str) -> dict[str, Any]:
    """:func:`patch_catalog` with only the instrument or the effect called ``name``; a :class:`VidgenError` with the
    nearest name for another."""
    kind = "effects" if name in EFFECTS else "instruments"
    wanted = name if kind == "effects" else find_instrument(name).name
    return {k: [entry for entry in entries if k == kind and entry["name"] == wanted] for k, entries in patch_catalog().items()}


def _instrument_lines(i: dict[str, Any], settings: bool) -> list[str]:
    octave = f"; octave {i['octave']}" if i["octave"] is not None else ""
    made_for = f"; {i['range'][0]} to {i['range'][1]}" if "range" in i else ""
    marks = "".join(f"; {w}" for w, key in (("dynamics", "dynamics"), ("slurs", "slurs")) if key in i)
    lines = [f"  {i['name']} ({i['kind']}{octave}{made_for}{marks}): {i['words']}"]
    base = i.get("preset_of")
    changed = []
    if base:
        theirs = INSTRUMENTS[base].settings
        changed = [f"{k} {s['choices'][s['default']] if 'choices' in s else s['default']}" for k, s in i["settings"].items() if s["default"] != theirs[k].default]
    if not settings:
        return lines
    if base:
        lines.append(f"      a preset: takes the settings of {base}{', by default ' + ', '.join(changed) if changed else ''}")
    if "hits" in i:
        lines.append("      hits (General MIDI keys): " + ", ".join(f"{name} ({'/'.join(map(str, hit['keys']))})" for name, hit in i["hits"].items()))
    for name, s in i["settings"].items():
        if "choices" in s:
            lines.append(f"      {name:<8} {s['choices'][s['default']]:>7}  ({', '.join(s['choices'])}; or its number from 0)  {s['words']}")
        else:
            lines.append(f"      {name:<8} {s['default']:>7}  ({s['low']} to {s['high']})  {s['words']}")
    return lines


def _effect_lines(e: dict[str, Any]) -> list[str]:
    lines = [f"  {e['name']}: {e['words']}", f"      e.g. {e['example']}"]
    for name, f in e["fields"].items():
        lines.append(f"      {name + ':' if name == 'value' else format(name, '<9')} {f['words']} ({_range(f)})")
    return lines


def patch_text(name: str | None = None) -> str:
    """The catalogue as text for people and agents: every instrument and effect in a line to choose from, or the one called
    ``name`` with its settings (:func:`patch_named`)."""
    if name is not None:
        found = patch_named(name)
        return "\n".join([line for i in found["instruments"] for line in _instrument_lines(i, True)] + [line for e in found["effects"] for line in _effect_lines(e)])
    catalog = patch_catalog()
    lines = [
        "Instruments of score files (tracks: {name: {instrument: NAME, settings: {...}}}) and of scripts (SoundTrack.play).",
        "The settings of one: vidgen music patches NAME (grand_piano, duck). In brackets: what it plays (note, pad, drum), the octave of",
        "steps without one, the notes it is made for, dynamics (a mark such as [p] or [f] changes its tone too), slurs.",
    ]
    group = None
    for i in catalog["instruments"]:
        if i["group"] != group:
            group = i["group"]
            lines += ["", group.upper()]
        lines += _instrument_lines(i, False)
    lines += ["", "Effects and movement (on a track, or in its sections: {name: {...}} changes; none / off switches one off there):", ""]
    lines += [f"  {e['name']}: {e['words']}" for e in catalog["effects"]]
    lines += [
        "",
        "Curves (volume, width, lowpass, highpass): a number; {from: a, to: b} ramps over the section; [[bar, value], ...]",
        "points (bars from the section's start, fractions allowed) are joined by straight lines (frequencies in octaves).",
        "",
        "Marks in a track's steps, each in force until changed (vidgen guide music, \"Expression\"):",
        "  [pp] [p] [mp] [mf] [f] [ff], [-6] (dB)   a dynamic: the level and, on instruments marked above, the tone",
        "  [p <] ... [f]    a hairpin: the level moves from this step to the next dynamic ([f >] ... [p] falls); under a held note it shapes the note",
        "  [fp] [sfz]       a loud start falling to piano; a start 7 dB over the level in force",
        "  [stroke=pizzicato] [pitch=90] [roll]   a setting of the instrument from this step on (a named value may stand alone); [default] ends them",
        "  (A4 - C5 - E5 -)  a slur: one note gliding from pitch to pitch (the glide setting: seconds)",
    ]
    return "\n".join(lines)
