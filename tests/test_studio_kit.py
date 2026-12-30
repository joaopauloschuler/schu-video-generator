"""The drum kit (:mod:`vidgen.studio.kit`): hits by name in score files and scripts, the hat that closes, takes."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

import vidgen
from vidgen.composer import MOODS, compose_piece
from vidgen.errors import VidgenError
from vidgen.sfx import RATE, loudness
from vidgen.sound_track import SoundTrack
from vidgen.studio import parse_music_score
from vidgen.studio.events import score_events
from vidgen.studio.instruments import INSTRUMENTS, find_instrument
from vidgen.studio.kit import HIT_NAMES, KIT_KINDS, hit_name, kit_sound, take_order
from vidgen.studio.patches import patch_catalog, patch_text
from vidgen.studio.render import render_track_stem
from vidgen.studio_app import inspector
from vidgen.studio_app.song import default_steps
from vidgen.web.music import _track_columns

SETTINGS = {name: setting.default for name, setting in INSTRUMENTS["kit"].settings.items()}


def score(steps: str, instrument: str = "kit", bars: int = 1, loop: bool = False, **track: object):
    return parse_music_score({"key": "C", "tempo": 120, "bars": bars, "loop": loop, "tracks": {"drums": {"instrument": instrument, "steps": steps, **track}}})


def centre(sound: np.ndarray) -> float:
    power = np.abs(np.fft.rfft(sound.mean(axis=1))) ** 2
    return float((np.fft.rfftfreq(len(sound), 1 / RATE) * power).sum() / power.sum())


@pytest.mark.parametrize("name", HIT_NAMES)
def test_a_hit_starts_and_ends_without_a_click(name: str) -> None:
    x = kit_sound(SETTINGS, name)
    peak = np.abs(x).max()
    assert x.shape[1] == 2 and np.isfinite(x).all() and 0.1 < peak < 6
    assert np.abs(x[0]).max() < 0.05 * peak and np.abs(x[-50:]).max() < 0.001 * peak


def test_general_midi_keys_and_names_find_the_hit_and_a_wrong_one_the_nearest() -> None:
    assert [hit_name(key) for key in (35, 36, 38, 42, 44, 46, 49, 51, 54, 75, 82)] == [
        "kick", "kick", "snare", "hat", "pedal_hat", "open_hat", "crash", "ride", "tambourine", "claves", "shaker"]
    assert hit_name("Open Hat") == "open_hat"
    for wrong, words in (("snair", "did you mean 'snare'"), ("tom", "'low_floor_tom' or 'floor_tom' or 'low_tom'"), (99, "no hit for the General MIDI drum key 99")):
        with pytest.raises(VidgenError, match=words):
            hit_name(wrong)


def test_every_drum_key_of_composed_music_is_a_hit() -> None:
    keys = {note.pitch for mood in MOODS for part in compose_piece(mood).score.parts if part.drums for note in part.notes}
    assert keys and all(hit_name(key) for key in keys)


def test_every_way_to_play_a_hit_differs_a_little() -> None:
    order = take_order("hat", 200)
    assert all(a != b for a, b in zip(order, order[1:])) and set(order) == set(range(6))
    first, second = kit_sound(SETTINGS, "snare", 0), kit_sound(SETTINGS, "snare", 1)
    assert not np.allclose(first, second, atol=0.01) and abs(loudness(first) - loudness(second)) < 1.6


def test_kinds_change_the_drums_that_differ() -> None:
    assert KIT_KINDS == ("acoustic", "jazz", "brushes", "orchestral")
    kinds = [kit_sound({**SETTINGS, "kind": k}, "snare") for k in range(4)]
    assert loudness(kinds[2]) < loudness(kinds[0]) - 6 and centre(kinds[2]) > centre(kinds[0])
    assert np.array_equal(kit_sound({**SETTINGS, "kind": 1}, "claves").shape, kit_sound(SETTINGS, "claves").shape)
    assert find_instrument("brush_kit").settings["kind"].default == 2


def test_settings_change_what_they_say() -> None:
    assert len(kit_sound({**SETTINGS, "decay": 0.5}, "mid_tom")) < 0.6 * len(kit_sound(SETTINGS, "mid_tom"))
    dark, bright = (kit_sound({**SETTINGS, "brightness": b}, "hat") for b in (0.1, 0.9))
    assert centre(bright) > 1.2 * centre(dark) and loudness(bright) == pytest.approx(loudness(dark), abs=0.3)
    middle = kit_sound({**SETTINGS, "width": 0}, "ride")
    assert np.allclose(middle[:, 0], middle[:, 1])
    left = kit_sound(SETTINGS, "ride")
    assert loudness(left[:, :1]) > loudness(left[:, 1:]) + 1


def test_the_kick_and_the_cymbals_have_a_level_of_their_own() -> None:
    lighter = {**SETTINGS, "kick": -6, "cymbals": 6}
    for name, gain in (("kick", 10 ** (-6 / 20)), ("hat", 10 ** (6 / 20)), ("crash", 10 ** (6 / 20)), ("snare", 1.0)):
        assert np.allclose(kit_sound(lighter, name), gain * kit_sound(SETTINGS, name)), name


def test_a_closed_hat_stops_the_open_one_also_round_a_loop() -> None:
    def rest(steps: str, **options: object) -> float:
        stem = render_track_stem(score(steps, **options), "drums")   # type: ignore[arg-type]
        return float(np.abs(stem.piece[int(0.7 * RATE) : int(0.95 * RATE)]).max())

    rings = rest("open_hat . . . kick . . .")
    assert rest("open_hat pedal_hat . . . . . .") < 0.1 * rings
    assert rest("open_hat clap? . . . . . .") > 0.9 * rings   # another drum does not
    looped = render_track_stem(score("hat . . . . . . open_hat", loop=True), "drums").data
    alone = render_track_stem(score(". . . . . . . open_hat", loop=True), "drums").data
    part = slice(int(0.4 * RATE), int(0.9 * RATE))
    assert np.abs(looped[part]).max() < 0.05 * np.abs(alone[part]).max()


def test_steps_name_hits_together_accented_and_soft() -> None:
    events = score_events(score("kick+crash! hat? . snare+hat - ."))["drums"]
    assert [event.hits for event in events] == [("kick", "crash"), ("hat",), ("snare", "hat")]
    assert [event.gain for event in events] == [1.5, 0.5, 1.0] and all(event.pitches == () for event in events)
    assert _track_columns(events, "drum")["h"] == [["kick", "crash"], ["hat"], ["snare", "hat"]]   # what a page reads as e.hits
    assert "h" not in _track_columns(score_events(score("x . x .", "hat"))["drums"], "drum")   # the data of other scores stays as it was


def test_a_louder_hit_is_brighter() -> None:
    soft, loud = (render_track_stem(score(f"[{mark}] snare . . ."), "drums").data for mark in ("p", "ff"))
    assert loudness(loud) > loudness(soft) + 10 and centre(loud) > 1.5 * centre(soft)


@pytest.mark.parametrize(("steps", "instrument", "options", "message"), [
    ("x . x .", "kit", {}, "low_woodblock"),
    ("C4 . . .", "kit", {}, "kick"),
    ("kick . snair .", "kit", {}, "unknown hit 'snair'.*did you mean 'snare'"),
    ("KICK . crash_cymbal .", "kit", {}, "unknown hit 'KICK'.*did you mean 'kick'"),
    ("kick . crash_cymbal .", "kit", {}, "did you mean 'crash'"),
    ("bass_drum . . .", "kit", {}, "unknown symbol 'b'.*hits are kick, snare"),
    ("kick . . .", "hat", {}, "kit"),
    ("kick . . .", "piano", {}, "kit"),
    ("x . . .", "drum_kit", {}, "kit"),
    ("x . . .", "ride", {}, "kit"),
])
def test_mistakes_say_what_to_write(steps: str, instrument: str, options: dict, message: str) -> None:
    with pytest.raises(VidgenError, match=message):
        score(steps, instrument, **options)


def test_a_kit_is_followed_by_its_kick_when_another_track_ducks() -> None:
    def pad(steps: str, to: str = "drums") -> np.ndarray:
        data = {"key": "C", "tempo": 120, "bars": 1, "progression": "I", "tracks": {
            "drums": {"instrument": "hat" if "x" in steps else "kit", "steps": steps}, "pad": {"instrument": "pad", "play": "chords", "duck": to}}}
        return render_track_stem(parse_music_score(data), "pad").data

    assert np.array_equal(pad("kick+hat hat snare hat"), pad("x . . ."))
    with pytest.raises(VidgenError, match="'drums' is a drum kit without a kick"):
        pad("hat . snare .")
    with pytest.raises(VidgenError, match="no track 'kick'; duck: drums follows the kick"):
        pad("kick . snare .", "kick")


def test_a_kick_leaves_no_slow_push() -> None:
    for kind in range(4):
        power = np.abs(np.fft.rfft(kit_sound({**SETTINGS, "kind": kind}, "kick").sum(axis=1), 1 << 17)) ** 2
        assert power[: 20 * (1 << 17) // RATE].sum() < 0.003 * power.sum()


def test_a_section_with_another_drum_needs_its_own_steps() -> None:
    with pytest.raises(VidgenError, match="tracks.drums.sections.main.steps: kit plays its hits by name"):
        score("x . x .", "hat", sections={"main": {"instrument": "kit"}})
    with pytest.raises(VidgenError, match="hat is no drum kit"):
        score("kick . hat .", sections={"main": {"instrument": "hat"}})
    assert score("kick . hat .", sections={"main": {"instrument": "brush_kit"}})


def test_a_script_plays_the_kit_by_name_or_key_as_a_score_does() -> None:
    def played(*notes: tuple, name: str = "kit") -> np.ndarray:
        track = SoundTrack(2.0)
        track.play(name, notes)
        return track.samples

    named = played((0, 0.1, "kick"), (0.5, 0.1, "open_hat", 80), (1.0, 0.1, "hat", "f"))
    assert np.array_equal(named, played((1.0, 0.1, 42, "f"), (0, 0.1, 36), (0.5, 0.1, 46)))
    stem = render_track_stem(score("kick open_hat [f] hat ."), "drums").piece[: 2 * RATE]
    gain = float(np.vdot(stem, named) / np.vdot(stem, stem))
    assert np.abs(named - gain * stem).max() < 1e-3 * np.abs(named).max()
    with pytest.raises(VidgenError, match=r"SoundTrack.play: .*notes\[1\]: unknown hit 'hatt'"):
        played((0, 0.1, "kick"), (1, 0.1, "hatt"))
    with pytest.raises(VidgenError, match='such as .*"hat", 80.*for a drum kit'):
        played((0, 0.1))


def test_the_catalogue_lists_the_hits() -> None:
    entry = next(i for i in patch_catalog()["instruments"] if i["name"] == "jazz_kit")
    assert entry["hits"]["snare"] == {"keys": [38, 40], "words": "the snare drum"} and list(entry["hits"]) == list(HIT_NAMES)
    assert "snare (38/40)" in patch_text("kit")


def test_the_studio_changes_a_drum_to_a_kit_and_back() -> None:
    def steps_after(before: str, steps: str, after: str) -> str | None:
        data = {"key": "C", "tempo": 120, "bars": 1, "progression": "I", "tracks": {"t": {"instrument": before, "steps": steps}}}
        ops, _, _ = inspector.change_instrument(data, parse_music_score(data), "t", after)
        return next((op["value"] for op in ops if op["path"] == "tracks.t.steps"), None)

    assert steps_after("kick", "x . x .", "kit") == default_steps("kit", "drum", (4, 4))
    assert "x" in (steps_after("kit", "kick . snare .", "hat") or "")
    assert steps_after("kit", "kick . snare .", "brush_kit") is None and steps_after("kick", "x . x .", "clap") is None


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_step_grid_reads_hits_as_cells() -> None:
    grid = Path(vidgen.__file__).parent / "studio_app" / "static" / "stepgrid.js"
    code = (f"import {{ readSteps, cellKind }} from {json.dumps(grid.as_uri())};"
            "const cells = (t) => readSteps(t).bars.map((b) => b.map((c) => [c.text, cellKind(c.text).kind]));"
            "console.log(JSON.stringify([cells('kick . open_hat!|snare+hat? -'), cells('xxo.x---'), readSteps('ab').error]))")
    out = json.loads(subprocess.run(["node", "--input-type=module", "-e", code], check=True, capture_output=True, encoding="utf-8").stdout)
    assert out[0] == [[["kick", "hit"], [".", "rest"], ["open_hat!", "accent"]], [["snare+hat?", "soft"], ["-", "hold"]]]
    assert [text for text, _ in out[1][0]] == list("xxo.x---") and out[2].startswith("unknown symbol 'a'")
