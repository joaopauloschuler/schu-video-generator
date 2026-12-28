"""The studio's song strip, timeline and track list (Step 194): value edits that
keep the score's comments, Roman numerals of the templates' chords, the song edits (tracks and
sections), versions from edits, the energy curve and listening mixes with tracks muted."""

from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np
import pytest
import yaml

from vidgen.errors import VidgenError
from vidgen.studio import INSTRUMENTS, music_template_text
from vidgen.studio.templates import template_names
from vidgen.studio.theory import parse_chord, parse_key
from vidgen.studio_app import song
from vidgen.studio_app.app import AUDIO_NAME, StudioApp, check_text
from vidgen.studio_app.edits import apply_edits, delete_value, flow, insert_item, parse_path, rename_key, set_value
from vidgen.studio_app.server import start_in_thread

TEXT = """\
# a score
key: A minor   # the key
tempo: 120
progression: "i VI"
sections:
  - {name: a, bars: 1}   # first
  # the second
  - name: b
    bars: 1
tracks:
  # the kick
  kick: {instrument: kick, steps: "x... x... x... x..."}
  bass:
    instrument: synth_bass
    steps: '1.1. 1.1. 1.1. 1.1.'
    only: [b]
"""


@pytest.fixture
def app(tmp_path: Path) -> StudioApp:
    return StudioApp(None, studio=tmp_path / "studio")


def data(text: str) -> dict:
    return yaml.safe_load(text)


# ----- value edits -------------------------------------------------------------------------------


def test_parse_path_and_flow() -> None:
    assert parse_path("sections[2].bars") == ["sections", 2, "bars"]
    assert parse_path("tracks.bass.settings.tone") == ["tracks", "bass", "settings", "tone"]
    with pytest.raises(VidgenError, match="cannot read the path"):
        parse_path("tracks..x")
    assert flow({"instrument": "fm_pluck", "steps": "1.3. 5.8.", "volume": -6, "only": ["b"]}) == '{instrument: fm_pluck, steps: "1.3. 5.8.", volume: -6, only: [b]}'
    assert flow("G minor") == "G minor" and flow("true") == '"true"' and flow(120.0) == "120" and flow(0.25) == "0.25"


def test_set_replaces_one_value_and_keeps_everything_else() -> None:
    out = set_value(TEXT, "tempo", 126)
    assert out == TEXT.replace("tempo: 120", "tempo: 126")
    out = set_value(TEXT, "key", "G minor")
    assert "key: G minor   # the key" in out
    out = set_value(TEXT, "tracks.kick.steps", "x.x. x... x... x...")
    assert 'steps: "x.x. x... x... x..."}' in out  # a double-quoted string stays double-quoted
    out = set_value(TEXT, "tracks.bass.steps", "1... 1...")
    assert "steps: '1... 1...'" in out  # and a single-quoted one single-quoted
    out = set_value(TEXT, "sections[1].bars", 3)
    assert "    bars: 3\n" in out and data(out)["sections"][1]["bars"] == 3


def test_set_adds_a_missing_key_by_its_siblings() -> None:
    out = set_value(TEXT, "tracks.kick.volume", -3)
    assert 'kick: {instrument: kick, steps: "x... x... x... x...", volume: -3}' in out
    out = set_value(TEXT, "tracks.bass.pan", 0.25)
    assert "    only: [b]\n    pan: 0.25\n" in out
    out = set_value(TEXT, "tracks.bass.settings.tone", 900)
    assert "    settings: {tone: 900}\n" in out
    out = set_value(TEXT, "tracks.pad", {"instrument": "pad", "play": "chords"})
    assert out.endswith("  pad:\n    instrument: pad\n    play: chords\n")
    assert check_text(out)[1] is not None


def test_set_replaces_a_block_value_with_a_flow_one() -> None:
    text = music_template_text("momentum")
    out = set_value(text, "progression", "i VI III VII")
    assert 'progression: "i VI III VII"\nsections:' in out and "Gm(add9)" not in out.split("sections:")[0]
    assert check_text(out)[1] is not None


def test_delete_insert_rename() -> None:
    out = delete_value(TEXT, "tracks.kick")
    assert "kick" not in out and "# the kick" not in out and "bass:" in out
    out = delete_value(TEXT, "sections[1]")
    assert "# the second" not in out and "name: b" not in out and "{name: a, bars: 1}   # first" in out
    assert delete_value(TEXT, "tracks.bass.only") == TEXT.replace("    only: [b]\n", "")
    out = delete_value(TEXT, "tracks.kick.steps")
    assert "kick: {instrument: kick}" in out
    out = insert_item(TEXT, "sections", 1, {"name": "c", "bars": 2})
    assert "  - {name: a, bars: 1}   # first\n  - {name: c, bars: 2}\n  # the second\n" in out
    out = insert_item(TEXT, "sections", 2, {"name": "c", "bars": 2})
    assert [s["name"] for s in data(out)["sections"]] == ["a", "b", "c"]
    out = insert_item(TEXT, "tracks.bass.only", 0, "a")
    assert "only: [a, b]" in out
    out = rename_key(TEXT, "tracks.kick", "kick_2")
    assert "  kick_2: {instrument: kick" in out
    with pytest.raises(VidgenError, match="already there"):
        rename_key(TEXT, "tracks.kick", "bass")
    with pytest.raises(VidgenError, match="nothing there"):
        delete_value(TEXT, "tracks.nope")
    with pytest.raises(VidgenError, match="unknown op"):
        apply_edits(TEXT, [{"op": "explode", "path": "tempo"}])


# ----- edits and anchors (&name / *name) ---------------------------------------------------------

ANCHORED = ["cartoon", "lullaby", "horizon"]


def one(text: str, op: str, path: str, **rest: object) -> str:
    return apply_edits(text, [{"op": op, "path": path, **rest}])


@pytest.mark.parametrize("name", ANCHORED)
def test_section_edits_in_a_template_with_anchors_change_nothing_else(name: str) -> None:
    text = music_template_text(name)
    for i, section in enumerate(data(text)["sections"]):
        expected = data(text)
        del expected["sections"][i]
        assert data(one(text, "delete", f"sections[{i}]")) == expected, section["name"]
        ops, _ = song.remove_section(data(text), section["name"])
        out = apply_edits(text, ops)
        assert data(out)["sections"] == expected["sections"] and check_text(out)[1] is not None, section["name"]
    expected = data(text)
    expected["sections"][0]["progression"] = "I IV"
    out = one(text, "set", "sections[0].progression", value="I IV")
    assert data(out) == expected and check_text(out)[1] is not None


def test_removing_a_definition_keeps_the_chord_shared() -> None:
    out = one(music_template_text("cartoon"), "delete", "sections[0]")
    assert out.count("&G ") == 1 and "- &G {chord: G,  notes: [G3, B3, D4, G4], bass: G2}\n" in out and "*G" in out


@pytest.mark.parametrize(
    "text, op, path, rest, expected",
    [
        # below an alias: only that place is written out
        ("x: &x {v: 1}\nb: *x\nc: *x\n", "set", "b.v", {"value": 2}, "x: &x {v: 1}\nb: {v: 2}\nc: *x\n"),
        ("x: &x [1]\nb: *x\n", "insert", "b", {"index": 1, "value": 2}, "x: &x [1]\nb: [1, 2]\n"),
        # inside a definition, and the definition itself: the others keep their value
        ("x: &x {v: 1}\nb: *x\nc: *x\n", "set", "x.v", {"value": 2}, "x: {v: 2}\nb: &x {v: 1}\nc: *x\n"),
        ("x: &x\n  v: 1.5\nb: *x\n", "set", "x.w", {"value": 2}, "x:\n  v: 1.5\n  w: 2\nb: &x {v: 1.5}\n"),
        ("x: &x {v: 1}\nb: *x\n", "set", "x", {"value": 2}, "x: 2\nb: &x {v: 1}\n"),
        ("x: &x {v: 1}\nb: *x\n", "delete", "x", {}, "b: &x {v: 1}\n"),
        ("x: &x {v: 1}\nb: *x\n", "set", "b", {"value": 2}, "x: &x {v: 1}\nb: 2\n"),
        ("x: &x {v: {w: 1}}\nb: *x\n", "unset", "x.v.w", {}, "x: {v: {}}\nb: &x {v: {w: 1}}\n"),
        # nested anchors, and an alias that goes with the removed part
        ("x: &x {k: &y {v: 1}, l: *y}\nb: *x\nc: *y\n", "delete", "x", {}, "b: &x {k: {v: 1}, l: {v: 1}}\nc: &y {v: 1}\n"),
        ("x: &x {k: &y {v: 1}}\nb: *x\nc: *y\n", "set", "b.k.v", {"value": 2}, "x: &x {k: &y {v: 1}}\nb: {k: {v: 2}}\nc: *y\n"),
        # an item that ends with an alias, and one on the line below its dash
        ("x: &x 1\nl:\n  - a: 1\n    b: *x\n  - 2\n", "delete", "l[0]", {}, "x: &x 1\nl:\n  - 2\n"),
        ("l:\n  - &x\n    v: 1\n  - *x\n", "delete", "l[0]", {}, "l:\n  - &x {v: 1}\n"),
        ("l:\n  - # a - b\n    v: 1\n  - 2\n", "insert", "l", {"index": 0, "value": 3}, "l:\n  - 3\n  - # a - b\n    v: 1\n  - 2\n"),
        # merges and keys
        ("x: &x {v: 1}\nb: {<<: *x, w: 2}\n", "delete", "x", {}, "b: {<<: &x {v: 1}, w: 2}\n"),
        ("x: &x {v: 1}\nb: {<<: *x, w: 2}\n", "set", "b.v", {"value": 3}, "x: &x {v: 1}\nb: {<<: *x, w: 2, v: 3}\n"),
        ("&k name: 1\nb: *k\n", "rename", "name", {"to": "n"}, "n: 1\nb: &k name\n"),
        # empty values
        ("a:\nb: 1\n", "set", "a", {"value": 3}, "a: 3\nb: 1\n"),
        ("l:\n  -\n  - 2\n", "set", "l[0]", {"value": 3}, "l:\n  - 3\n  - 2\n"),
        ("t: {volume, b: 1}\n", "set", "t.volume", {"value": 3}, "t: {volume: 3, b: 1}\n"),
        # beside a block scalar
        ("d: |\n  x\n\nb: 1\n", "set", "d", {"value": "y"}, "d: y\n\nb: 1\n"),
        ("d: >-\n  x\nb: 1\n", "delete", "d", {}, "b: 1\n"),
        ("t:\n  d: |\n    x\nb: 1\n", "set", "t.e", {"value": 2}, "t:\n  d: |\n    x\n  e: 2\nb: 1\n"),
        ("d: |+\n  x\n\n", "set", "b", {"value": 2}, "d: |+\n  x\n\nb: 2\n"),
        ("l:\n  - |\n    x\nb: 1\n", "insert", "l", {"index": 1, "value": 2}, "l:\n  - |\n    x\n  - 2\nb: 1\n"),
        ("d: |\n  x\n  # text\n# note\nb: 1\n", "delete", "b", {}, "d: |\n  x\n  # text\n"),
        # keys and values Python compares its own way
        ("1: {true: .nan, b: 2}\n", "set", "1.b", {"value": True}, "1: {true: .nan, b: true}\n"),
        ("1: {true: 5}\n", "set", "1.true", {"value": 1e-05}, "1: {true: 1.0e-05}\n"),
    ],
)
def test_an_edit_changes_only_the_place_it_names(text: str, op: str, path: str, rest: dict, expected: str) -> None:
    assert one(text, op, path, **rest) == expected


@pytest.mark.parametrize(
    "text, op, path, message",
    [
        ("a: &a [*a]\nb: 1\n", "delete", "b", r"\*a is inside its own &a"),
        ("x: &x {v: 1}\nb: {<<: *x, v: 2, w: 3}\n", "delete", "b.v", "delete b.v: this would change other values"),
        ("x: &x {s: {v: 1, w: 2}}\nb: {<<: *x}\n", "set", "b.s.v", "set b.s.v: this would change other values"),
        ("x: &x\n  on: 1\n  v: 2\nb: *x\n", "set", "b.v", "set b.v: this would change other values"),
    ],
)
def test_an_edit_that_cannot_stay_in_place_is_refused(text: str, op: str, path: str, message: str) -> None:
    with pytest.raises(VidgenError, match=message):
        one(text, op, path, value=5)


def test_edits_without_anchors_keep_the_bytes() -> None:
    ops = [
        {"op": "set", "path": "tracks.kick.volume", "value": -3},
        {"op": "insert", "path": "sections", "index": 1, "value": {"name": "c", "bars": 2}},
        {"op": "rename", "path": "tracks.kick", "to": "drum"},
        {"op": "unset", "path": "tracks.bass.only"},
        {"op": "delete", "path": "sections[0]"},
    ]
    assert apply_edits(TEXT, ops) == (
        '# a score\nkey: A minor   # the key\ntempo: 120\nprogression: "i VI"\nsections:\n'
        "  - {name: c, bars: 2}\n  # the second\n  - name: b\n    bars: 1\ntracks:\n  # the kick\n"
        '  drum: {instrument: kick, steps: "x... x... x... x...", volume: -3}\n'
        "  bass:\n    instrument: synth_bass\n    steps: '1.1. 1.1. 1.1. 1.1.'\n"
    )
    momentum = music_template_text("momentum")
    tempo = data(momentum)["tempo"]
    assert one(momentum, "set", "tempo", value=77) == momentum.replace(f"\ntempo: {tempo}", "\ntempo: 77", 1) != momentum


# ----- chords ------------------------------------------------------------------------------------


@pytest.mark.slow
def test_roman_numerals_read_back_as_the_same_chords_in_every_template() -> None:
    count = 0
    for name in template_names():
        _, score, _ = check_text(music_template_text(name))
        for section in score.sections:
            for slot in section.chords:
                numeral = song.roman_numeral(slot.chord, section.key)
                back = parse_chord(numeral, section.key)
                assert set(back.pitch_classes) == set(slot.chord.pitch_classes) and back.bass == slot.chord.bass, (name, slot.chord.name, numeral)
                count += 1
    assert count > 100


def test_roman_numeral_examples() -> None:
    g_minor = parse_key("G minor")
    assert [song.roman_numeral(parse_chord(c, g_minor), g_minor) for c in ("Gm(add9)", "Ebmaj7", "Cm9", "Dsus4(add9)", "F", "Ab", "D/F#")] == [
        "i(add9)", "VImaj7", "iv9", "Vsus4(add9)", "VII", "bII", "V/F#"]


def test_outline_shows_progressions_numerals_and_names(app: StudioApp) -> None:
    outline = app.load(preset="momentum")["score"]["outline"]
    top = outline["progression"]
    assert top["written"] == "voicings" and top["text"].startswith("i(add9) VImaj7 iv9")
    assert top["chords"][0] == {"symbol": "Gm(add9)", "numeral": "i(add9)", "name": "Gm(add9)"}
    drive, turn = outline["sections"]
    assert not drive["own_progression"] and drive["progression"]["text"] == top["text"]
    assert turn["own_progression"] and [c["numeral"] for c in turn["progression"]["chords"]] == ["V"]
    assert outline["sections_written"] and outline["steps_per_bar"] == 16 and outline["bar_seconds"] == pytest.approx(2.0, abs=0.01)
    tracks = {t["name"]: t for t in outline["tracks"]}
    assert tracks["kick"]["levels"]["drive"] == [[1.0, 0, 0, 0] * 4]
    assert tracks["ostinato"]["levels"]["drive"][0][:4] == [1.5, 1.0, 1.0, 1.5]  # accented 3+3+2
    assert tracks["pad"]["levels"] == {"drive": None, "turn": None} and tracks["riser"]["levels"].keys() == {"turn"}
    tide = app.load(preset="tidewater")["score"]["outline"]
    lift = next(s for s in tide["sections"] if s["name"] == "lift")
    assert lift["own_progression"] and lift["progression"]["text"] == "VI VII i i"
    assert [c["name"] for c in lift["progression"]["chords"]] == ["C", "D", "Em", "Em"]


# ----- song edits --------------------------------------------------------------------------------


@pytest.mark.parametrize("time", ["4/4", "3/4", "6/8"])
def test_every_instrument_gets_a_default_track_that_plays(time: str) -> None:
    text = TEXT.replace("tempo: 120", f"tempo: 120\ntime: {time}")
    for instrument in INSTRUMENTS:
        _, score, _ = check_text(text)
        ops, label = song.add_track(data(text), score, instrument)
        out = apply_edits(text, ops)
        _, new, problems = check_text(out)
        assert new is not None, (instrument, problems)
        added = next(t for t in new.tracks if t.instrument.name == instrument and t.name.startswith(instrument))
        assert label.startswith(f"+ track {added.name}")
    _, score, _ = check_text(text)
    assert song.add_track(data(text), score, "kick")[0][0]["path"] == "tracks.kick_2"
    with pytest.raises(VidgenError, match="did you mean 'pluck'"):
        song.add_track(data(text), score, "plunk")


def test_sections_add_remove_rename_keep_the_tracks_right(app: StudioApp) -> None:
    ops, _ = song.rename_section(data(TEXT), "b", "lift")
    out = apply_edits(TEXT, ops)
    assert "    only: [lift]" in out and check_text(out)[1] is not None
    ops, _ = song.add_section(data(out), 0, None, 2)
    out2 = apply_edits(out, ops)
    assert [s["name"] for s in data(out2)["sections"]] == ["a", "part", "lift"] and check_text(out2)[1] is not None
    ops, label = song.remove_section(data(out2), "lift")
    assert label == "− section lift (and track bass, which played only there)"
    assert list(data(apply_edits(out2, ops))["tracks"]) == ["kick"]
    with pytest.raises(VidgenError, match="at least one section"):
        song.remove_section(data(TEXT.replace("sections:\n  - {name: a, bars: 1}   # first\n", "sections:\n")), "b")
    ops, _ = song.remove_section(data(out2), "part")
    assert check_text(apply_edits(out2, ops))[1] is not None
    with pytest.raises(VidgenError, match="already a section"):
        song.rename_section(data(TEXT), "a", "b")
    with pytest.raises(VidgenError, match="not a name"):
        song.rename_section(data(TEXT), "a", "Lift!")
    # per-section steps only: the new section is a rest for that track
    cartoon = music_template_text("cartoon")
    ops, _ = song.add_section(data(cartoon), None)
    assert check_text(apply_edits(cartoon, ops))[1] is not None
    # a section's own changes go with it
    tide = music_template_text("tidewater")
    ops, _ = song.rename_section(data(tide), "lift", "peak")
    renamed = apply_edits(tide, ops)
    notes = {k: v for k, v in data(renamed).items() if k not in ("title", "description")}
    assert check_text(renamed)[1] is not None and "lift" not in json.dumps(notes) and "peak" in json.dumps(notes["tracks"])
    ops, _ = song.remove_section(data(tide), "lift")
    assert check_text(apply_edits(tide, ops))[1] is not None


# ----- versions from edits ---------------------------------------------------------------------


def test_edit_makes_a_version_and_a_bad_edit_none(app: StudioApp) -> None:
    app.load(text=TEXT)
    doc = app.edit(None, [{"op": "set", "path": "tempo", "value": 100}], "tempo 100")
    assert doc["ok"] and doc["score"]["version"] == 2 and doc["score"]["outline"]["tempo"] == 100
    version = doc["session"]["versions"][-1]
    assert version["origin"] == "edit" and version["parent"] == 1 and version["label"] == "tempo 100"
    assert "# a score" in doc["score"]["text"] and "key: A minor   # the key" in doc["score"]["text"]
    bad = app.edit(2, [{"op": "set", "path": "tracks.kick.steps", "value": "x..q"}])
    assert not bad["ok"] and bad["problems"][0]["where"] == "tracks.kick.steps" and "unknown symbol 'q'" in bad["problems"][0]["message"]
    assert len(app.session.versions) == 2  # nothing written
    dry = app.edit(2, [{"op": "set", "path": "progression", "value": "i iv"}], dry_run=True)
    assert dry["ok"] and [c["name"] for c in dry["outline"]["progression"]["chords"]] == ["Am", "Dm"] and len(app.session.versions) == 2
    doc = app.edit(2, [{"op": "add_track", "instrument": "fm_pluck"}, {"op": "delete_track", "name": "kick"}])
    assert doc["ok"] and [t["name"] for t in doc["score"]["outline"]["tracks"]] == ["bass", "fm_pluck"]
    assert app.session.versions[-1].label == "+ track fm_pluck (fm_pluck); − track kick"
    same = app.edit(3, [{"op": "set", "path": "tempo", "value": 100}])
    assert same["ok"] and same.get("unchanged") and len(app.session.versions) == 3
    with pytest.raises(VidgenError, match="at least one track"):
        app.edit(3, [{"op": "delete_track", "name": "bass"}, {"op": "delete_track", "name": "fm_pluck"}])


# ----- renders: energy and listening mixes -------------------------------------------------------


def wav_rms(path: Path) -> tuple[int, float]:
    with wave.open(str(path), "rb") as w:
        frames = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64)
        return w.getnframes(), float(np.sqrt(np.mean(frames**2)))


@pytest.mark.slow
def test_render_has_energy_per_bar_and_mutes_make_a_mix(app: StudioApp) -> None:
    app.load(text=TEXT)
    full = app.render()
    full.update(app.facts(full["key"]))  # Step 196: the energy curve comes after the render plays
    assert len(full["energy"]) == 2 and all(-70 <= e < 0 for e in full["energy"]) and full["muted"] == []
    assert full["energy"][1] > full["energy"][0]  # the bass joins in section b
    mix = app.render(mute=["bass", "nope"])
    assert mix["muted"] == ["bass"] and AUDIO_NAME.match(mix["url"][len("/audio/"):])
    whole = app.audio_file(full["url"][len("/audio/"):])
    quiet = app.audio_file(mix["url"][len("/audio/"):])
    assert whole is not None and quiet is not None
    (n_full, rms_full), (n_mix, rms_mix) = wav_rms(whole), wav_rms(quiet)
    assert n_full == n_mix and 0 < rms_mix < rms_full
    # the kick alone plays at the full mix's gain: section a (kick only) is the same
    with wave.open(str(whole), "rb") as a, wave.open(str(quiet), "rb") as b:
        first = a.getnframes() // 2 - 4800
        x = np.frombuffer(a.readframes(first), dtype=np.int16).astype(float)
        y = np.frombuffer(b.readframes(first), dtype=np.int16).astype(float)
    assert np.sqrt(np.mean((x - y) ** 2)) < 0.05 * np.sqrt(np.mean(x**2))
    part = app.render(section="b", mute=["bass"])
    assert part["url"].endswith(f".m{mix['url'].split('.m')[1].split('.')[0]}-b.wav") and app.audio_file(part["url"][7:]) is not None
    assert json.loads((app.session.renders / f"{full['key']}.json").read_text(encoding="utf-8"))["energy"] == full["energy"]


@pytest.mark.slow
def test_server_edit_route(app: StudioApp) -> None:
    import http.client

    app.load(text=TEXT)
    server, thread = start_in_thread(app)
    try:
        conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=30)
        body = json.dumps({"version": 1, "ops": [{"op": "set", "path": "seed", "value": 7}], "label": "seed 7"})
        conn.request("POST", "/api/edit", body, {"Content-Type": "application/json", "Host": f"127.0.0.1:{server.port}"})
        doc = json.loads(conn.getresponse().read())
        assert doc["ok"] and doc["result"]["ok"] and doc["result"]["score"]["outline"]["seed"] == 7
        conn.request("POST", "/api/edit", json.dumps({"ops": "nope"}), {"Content-Type": "application/json", "Host": f"127.0.0.1:{server.port}"})
        response = conn.getresponse()
        assert response.status == 400 and "ops" in json.loads(response.read())["error"]
        conn.request("POST", "/api/render", json.dumps({"mute": "kick"}), {"Content-Type": "application/json", "Host": f"127.0.0.1:{server.port}"})
        response = conn.getresponse()
        assert response.status == 400 and "mute" in json.loads(response.read())["error"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)
