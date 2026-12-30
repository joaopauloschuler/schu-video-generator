"""``vidgen/motion``: the small easing functions pages import by name (run in Node when it is installed)."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

import pytest
from conftest import run_in_node

from vidgen.cartoon.limbs import solve_two_bone
from vidgen.web.inputs import IMPORT_MAP
from vidgen.web.loaded import VIDGEN_MODULES, vidgen_file

MODULES = Path(__file__).resolve().parent.parent / "src" / "vidgen" / "data" / "web" / "modules"


#: The start of every script here.
SETUP = """\
import * as M from 'vidgen/motion';
import * as T from 'vidgen/music-time';
"""


def test_the_module_is_served_by_name_and_builds_on_music_time_and_the_checks() -> None:
    assert VIDGEN_MODULES["vidgen/motion"] == "motion.js"
    assert IMPORT_MAP["imports"]["vidgen/motion"] == "/__vidgen__/modules/motion.js"
    assert vidgen_file("modules/motion.js") == MODULES / "motion.js"
    source = (MODULES / "motion.js").read_text(encoding="utf-8")
    assert re.findall(r"^import\b[^;]*?\bfrom\s*\"([^\"]+)\"", source, re.M) == ["vidgen/music-time", "vidgen/checks"]


def test_shapes(tmp_path: Path) -> None:
    names, same, ramps, smooths, smoothers, steps, humps = run_in_node(tmp_path, SETUP + """
out.push(Object.keys(M).sort());
out.push(["clamp", "mix", "rng", "hash"].every((k) => M[k] === T[k]));
const five = [1, 2, 2.5, 4, 9];
out.push([...five.map((x) => M.ramp(2, 4, x)), M.ramp(4, 2, 2.5)]);
out.push(five.map((x) => M.smooth(2, 4, x)), five.map((x) => M.smoother(2, 4, x)));
out.push(["ramp", "smooth", "smoother", "hump"].map((k) => [1, 2, 3].map((x) => M[k](2, 2, x))));
out.push([...five, 3].map((x) => M.hump(2, 4, x)));
""")
    assert names == sorted(["clamp", "mix", "ramp", "smooth", "smoother", "pop", "hump", "hash", "rng", "curve", "track", "ring", "kick", "joint"]) and same
    assert ramps == [0, 0, 0.25, 1, 1, 0.75]
    assert smooths == pytest.approx([0, 0, 0.15625, 1, 1]) and smoothers == pytest.approx([0, 0, 0.103515625, 1, 1])
    assert steps == [[0, 1, 1]] * 3 + [[0, 0, 0]]                    # an empty range is a step, never NaN
    assert humps == pytest.approx([0, 0, 2 ** -0.5, 0, 0, 1])


def test_pop_overshoots_once_and_lands_on_one(tmp_path: Path) -> None:
    values, ends = run_in_node(tmp_path, SETUP + """
out.push(Array.from({length: 101}, (_, i) => M.pop(i / 100)));
out.push([M.pop(-1), M.pop(0), M.pop(1), M.pop(7)]);
""")
    assert ends == [0, 0, 1, 1]
    top = values.index(max(values))
    assert 1.09 < values[top] < 1.11 and 50 < top < 65
    assert values[:top + 1] == sorted(values[:top + 1]) and values[top:] == sorted(values[top:], reverse=True)


def test_curve_passes_through_its_points_without_overshoot(tmp_path: Path) -> None:
    at_points, dense, held, line, single = run_in_node(tmp_path, SETUP + """
const P = [[0, 0], [1, 0.1], [1.2, 5], [3, 5], [4, 2]], f = M.curve(P);
out.push(P.map(([x]) => f(x)), Array.from({length: 401}, (_, i) => f(i / 100)), [f(-9), f(99)]);
out.push([0, 0.25, 1].map((u) => M.curve([[2, 10], [4, 20]])(2 + 2 * u)), M.curve([[1, 7]])(3));
""")
    assert at_points == pytest.approx([0, 0.1, 5, 5, 2]) and held == [0, 2]
    rising, falling = dense[:301], dense[300:]
    assert all(b >= a - 1e-12 for a, b in zip(rising, rising[1:])) and all(b <= a + 1e-12 for a, b in zip(falling, falling[1:]))
    assert line == pytest.approx([10, 12.5, 20]) and single == 7


def test_a_held_value_is_never_a_rounding_error_too_high(tmp_path: Path) -> None:
    [highest, smoothest] = run_in_node(tmp_path, SETUP + """
const f = M.curve([[0, 0], [1, 1], [2, 1], [3, 0]]);
out.push(Math.max(...Array.from({length: 181}, (_, i) => f(i / 60))));
let top = 0;
for (let i = 0; i <= 1e6; i++) top = Math.max(top, M.smoother(0, 1, i / 1e6));
out.push(top);
""")
    assert highest == 1 and smoothest == 1        # a canvas ignores a globalAlpha above 1


def test_curve_refuses_points_it_cannot_join(tmp_path: Path) -> None:
    unsorted, twice, *malformed = run_in_node(tmp_path, SETUP + """
for (const p of [[[0, 0], [2, 1], [1, 2]], [[0, 0], [0, 1]], [], [[0, NaN]], [[0]], 3]) out.push(err(() => M.curve(p)));
""")
    assert "x must increase, but 1 comes after 2" in unsorted and "x must increase, but 0 comes after 0" in twice
    assert all("[x, y] pairs of numbers" in message for message in malformed)


def test_track_reaches_each_value_with_its_own_ease(tmp_path: Path) -> None:
    keys, halves, held, jump, single, beyond = run_in_node(tmp_path, SETUP + """
const f = M.track([[0, 0], [1.2, 5, "out"], [2, 9, "cut"]]);
out.push([-1, 0, 0.6, 1.2, 1.999, 2, 50].map(f));
out.push(["line", undefined, "smooth", "smoother", "in", "out", "cut"].map((e) => M.track([[0, 10], [4, 20, e]])(1)));
out.push(Array.from({length: 99}, (_, i) => M.track([[0, 0.3], [1, 1]])(i / 98)).every((y) => y >= 0.3 && y <= 1));
out.push([0, 0.999, 1, 1.5].map(M.track([[0, 0], [1, 1, "line"], [1, 5], [2, 5]])));
out.push([-1, 1, 3].map(M.track([[1, 7]])));
out.push(M.track([[0, 0], [1, 10, "pop"]])(0.6) - 10 * M.pop(0.6));
""")
    assert keys == pytest.approx([0, 0, 4.375, 5, 5, 9, 9])
    assert halves == pytest.approx([12.5, 11.5625, 11.5625, 11.03515625, 10.15625, 15.78125, 10])
    assert held is True and jump == pytest.approx([0, 0.999, 5, 5]) and single == [7, 7, 7] and beyond == 0


def test_track_values_may_be_lists_objects_or_switch(tmp_path: Path) -> None:
    nested, switched, table = run_in_node(tmp_path, SETUP + """
const f = M.track([[0, {at: [0, 10], lid: 1, say: "ah"}], [1, {lid: 0, at: [4, 20], say: "oh"}, "line"]]);
out.push([0.5, 1].map(f));
const g = M.track([[0, null], [1, "left"], [2, 3]]);
out.push([0, 0.9, 1, 1.9, 2].map(g));
f(9).at[0] = 99; f(0).at[0] = 99;      // what a page does to a value stays out of the keys
const h = M.track([[0, {at: [1, 2]}], [1, {at: null}], [2, {at: "left"}]]);
h(0.5).at[0] = 99;
out.push([f(9).at, f(0).at, h(0.5).at]);
""")
    assert nested == [{"at": [2, 15], "lid": 0.5, "say": "ah"}, {"at": [4, 20], "lid": 0, "say": "oh"}]
    assert switched == [None, None, "left", "left", 3] and table == [[4, 20], [0, 10], [1, 2]]


def test_track_refuses_keys_it_cannot_join(tmp_path: Path) -> None:
    messages = run_in_node(tmp_path, SETUP + """
for (const keys of [[[0, 0], [2, 1], [1, 2]], [[0, 0], [1, 1, "back"]], [[0, [1, 2]], [1, [1]]], [[0, {a: 1}], [1, {b: 1}]], [[0, 1], [1, [1]]],
                    [[0, [NaN]]], [[0, null], [1, [NaN]]], [[0, 0], [1]], [["1", 0]], [], 3]) out.push(err(() => M.track(keys)));
""")
    parts = ["key 3 (at 1): times must not go back, but 1 comes after 2",
             'key 2 (at 1): unknown ease "back"; use line, smooth, smoother, in, out, pop, cut',
             "key 2 (at 1): a list of 2 cannot move to a list of 1", "key 2 (at 1): an object with a cannot move to one with b",
             "key 2 (at 1): a number cannot move to a list", "key 1 (at 0): value[0] is NaN, not a finite number", "key 2 (at 1): value[0] is NaN, not a finite number",
             "key 2 (at 1): give [time, value]", 'key 1 (at "1"): give [time, value]', "one or more [time, value, ease] keys", "track(keys)(t)"]
    assert len(messages) == len(parts) and all(part in message for part, message in zip(parts, messages))


def test_errors_print_the_real_value_and_where_it_is(tmp_path: Path) -> None:
    messages = run_in_node(tmp_path, SETUP + """
for (const f of [
  () => M.track([[0, 1], [NaN, 2]]), () => M.track([[0, {at: [1, 2]}], [1, {at: [3, Infinity]}]]), () => M.track([[undefined, 1]]), () => M.track([[0, 1], [1, 2, NaN]]), () => M.track([[0, 1], [1, 2, Math.sin]]), () => M.track(),
  () => M.curve([[0, 1], [2, NaN]]), () => M.curve([[0, 1], [-Infinity, 2]]), () => M.curve([[0, 1], undefined]), () => M.curve([[0, "NaN"]]),
  () => M.joint([0, NaN], [1, 1], 1, 1), () => M.joint([0, 0], [1, undefined], 1, 1), () => M.joint([0, 0], [1, 1], Infinity, 1), () => M.joint([0, 0], [1, 1], 1, undefined), () => M.joint([0, 0], [1, 1, 1], 1, 1), () => M.joint([0, 0], [1, 1], 1, 1, NaN),
]) out.push(err(f).replace("vidgen/motion: ", ""));
""")
    eases = "line, smooth, smoother, in, out, pop, cut"
    key, pairs, lists = "give [time, value] or [time, value, ease], the time a finite number, got ", "give [x, y] pairs of numbers, but point ", "give root and target as two lists of 2 or of 3 numbers, but "
    assert messages == [
        f"track: key 2 (at NaN): {key}[NaN,2]", "track: key 2 (at 1): value.at[1] is Infinity, not a finite number", f"track: key 1 (at undefined): {key}[undefined,1]",
        f"track: key 2 (at 1): unknown ease NaN; use {eases}", f"track: key 2 (at 1): unknown ease function sin; use {eases}",
        "track: give one or more [time, value, ease] keys: track(keys)(t), got undefined",
        f"curve([[0,1],[2,NaN]]): {pairs}2 is [2,NaN]", f"curve([[0,1],[-Infinity,2]]): {pairs}2 is [-Infinity,2]", f"curve([[0,1],undefined]): {pairs}2 is undefined", f'curve([[0,"NaN"]]): {pairs}1 is [0,"NaN"]',
        f"joint([0,NaN], [1,1], 1, 1, 1): {lists}root is [0,NaN]", f"joint([0,0], [1,undefined], 1, 1, 1): {lists}target is [1,undefined]",
        "joint([0,0], [1,1], Infinity, 1, 1): upper and lower must be lengths above 0", "joint([0,0], [1,1], 1, undefined, 1): upper and lower must be lengths above 0",
        f"joint([0,0], [1,1,1], 1, 1, 1): {lists}root has 2 and target 3", "joint([0,0], [1,1], 1, 1, NaN): side must be 1 or -1"]


def test_ring_starts_at_zero_and_kick_at_one(tmp_path: Path) -> None:
    ring, kick, empty = run_in_node(tmp_path, SETUP + """
for (const f of [M.ring, M.kick]) out.push([1, 2, 2.05, 2.1, 4, 5].map((t) => f(2, 4, t)).concat(f(2, 4, 3, 0.25)));
out.push([M.ring(2, 2, 2), M.kick(2, 2, 2), M.kick(3, 2, 2.5), M.ring(Infinity, Infinity, 2), M.kick(Infinity, Infinity, 2)]);
""")
    assert ring == pytest.approx([0, 0, 0.975 ** 2, 0, 0, 0, 0.25], abs=1e-12)
    assert kick == pytest.approx([0, 1, 0, -(0.95 ** 2), 0, 0, 0], abs=1e-12)
    assert empty == [0] * 5


def test_joint_keeps_both_lengths_and_reaches_the_target(tmp_path: Path) -> None:
    worst, reached, right, left = run_in_node(tmp_path, SETUP + """
const far = (a, b) => Math.hypot(...a.map((v, i) => v - b[i])), steps = [-9, -4.3, -1, 0, 0.001, 2, 6];
let worst = 0, reached = true;
const check = (root, target, upper, lower, side) => {
  const {mid, end} = M.joint(root, target, upper, lower, side), d = far(root, target);
  worst = Math.max(worst, Math.abs(far(root, mid) - upper), Math.abs(far(mid, end) - lower), far(root, end) - upper - lower);
  if (d >= Math.abs(upper - lower) && d <= upper + lower) reached &&= far(end, target) === 0;
};
for (const [upper, lower] of [[4, 4], [5, 3], [2, 6]]) for (const x of steps) for (const y of steps) {
  for (const side of [1, -1]) check([1, 2], [1 + x, 2 + y], upper, lower, side);
  for (const z of steps) for (const pole of [[0, 0, -1], [1, 2, 3], [x, y, z], [1, 1e-5, 0]]) check([1, 2, 3], [1 + x, 2 + y, 3 + z], upper, lower, pole);
}
out.push(worst, reached, M.joint([0, 0], [6, 0], 5, 5), M.joint([0, 0], [6, 0], 5, 5, -1));
""")
    assert worst < 1e-9 and reached is True
    # y points down the page: looking along a line that runs to the right, the right-hand side is below it
    assert right["mid"] == pytest.approx([3, 4]) and left["mid"] == pytest.approx([3, -4]) and right["end"] == [6, 0]


def test_joint_in_space_points_towards_its_pole(tmp_path: Path) -> None:
    down, slanted, *fallbacks = run_in_node(tmp_path, SETUP + """
out.push(M.joint([0, 0, 0], [6, 0, 0], 5, 5, [0, -2, 0]), M.joint([0, 0, 0], [6, 0, 0], 5, 5, [7, 0, 1]));
for (const [target, pole] of [[[6, 0, 0], [3, 0, 0]], [[0, 0, 6], [0, 0, -1]], [[6, 0, 0], [0, 0, 0]]]) out.push(M.joint([0, 0, 0], target, 5, 5, pole));
""")
    assert down["mid"] == pytest.approx([3, -4, 0]) and slanted["mid"] == pytest.approx([3, 0, 4])
    assert [f["mid"] for f in fallbacks] == [pytest.approx(mid) for mid in ([3, 0, 4], [0, 4, 3], [3, 0, 4])]


def test_joint_out_of_reach_is_straight_or_folded(tmp_path: Path) -> None:
    far, near, behind, *on_root, space, step = run_in_node(tmp_path, SETUP + """
out.push(M.joint([1, 1], [1, 99], 5, 3), M.joint([1, 1], [1, 1.5], 5, 3), M.joint([1, 1], [1, 1.5], 3, 5));
out.push(M.joint([1, 1], [1, 1], 5, 3), M.joint([1, 1], [1, 1], 4, 4), M.joint([1, 1, 1], [1, 1, 1], 4, 4, [0, 1, 0]));
let step = 0, last = null;                              // the target moves evenly through full reach, at 8
for (let i = -1000; i <= 1000; i++) { const {mid} = M.joint([0, 0], [8 + i * 1e-9, 0], 5, 3); if (last) step = Math.max(step, Math.hypot(mid[0] - last[0], mid[1] - last[1])); last = mid; }
out.push(step);
""")
    assert far == {"mid": pytest.approx([1, 6]), "end": pytest.approx([1, 9])}
    assert near == {"mid": pytest.approx([1, 6]), "end": pytest.approx([1, 3])}
    assert behind == {"mid": pytest.approx([1, -2]), "end": pytest.approx([1, 3])}
    assert on_root == [{"mid": pytest.approx([6, 1]), "end": pytest.approx([3, 1])}, {"mid": pytest.approx([1, 5]), "end": [1, 1]}]
    assert space == {"mid": pytest.approx([1, 5, 1]), "end": [1, 1, 1]} and step < 1e-3


def test_joint_agrees_with_the_cartoon_solver(tmp_path: Path) -> None:
    """The same numbers with y up (the cartoon solver) and y down (a page) bend to opposite sides."""
    root, lengths = (0.5, -1.0), (2.0, 1.5)
    targets = [(root[0] + r * math.cos(a), root[1] + r * math.sin(a)) for r in (0.2, 1.1, 2.7, 9.0) for a in (0.0, 0.9, 2.2, -2.9, -1.0)]
    [drawn] = run_in_node(tmp_path, SETUP + f"out.push({json.dumps(targets)}.flatMap((p) => [1, -1].map((side) => M.joint({json.dumps(root)}, p, 2, 1.5, side))));")
    for limb, (target, side) in zip(drawn, [(p, s) for p in targets for s in (1, -1)], strict=True):
        solved = solve_two_bone(root, target, *lengths, bend=-side)
        upper, lower = math.radians(solved.direction), math.radians(solved.direction + solved.bend)
        mid = [root[0] + 2 * math.cos(upper), root[1] + 2 * math.sin(upper)]
        assert limb["mid"] == pytest.approx(mid, abs=1e-6)
        assert limb["end"] == pytest.approx([mid[0] + 1.5 * math.cos(lower), mid[1] + 1.5 * math.sin(lower)], abs=1e-6)


def test_joint_refuses_what_it_cannot_bend(tmp_path: Path) -> None:
    messages = run_in_node(tmp_path, SETUP + """
for (const a of [[[0, 0], [1, 1, 1], 1, 1], [[0, NaN], [1, 1], 1, 1], [{x: 0, y: 0}, [1, 1], 1, 1], [[0], [1], 1, 1], [[0, 0], [1, 1], 0, 1], [[0, 0], [1, 1], 1, -2],
                 [[0, 0], [1, 1], 1, Infinity], [[0, 0], [1, 1], 1, 1, 0.5], [[0, 0, 0], [1, 1, 1], 1, 1], [[0, 0, 0], [1, 1, 1], 1, 1, [0, NaN, 0]]]) out.push(err(() => M.joint(...a)));
""")
    parts = ["two lists of 2 or of 3 numbers"] * 4 + ["lengths above 0"] * 3 + ["side must be 1 or -1"] + ["side must be the direction [x, y, z]"] * 2
    assert len(messages) == len(parts) and all(part in message for part, message in zip(parts, messages))
    assert messages[0].startswith("vidgen/motion: joint([0,0], [1,1,1], 1, 1, 1): ")


@pytest.mark.slow
@pytest.mark.render
@pytest.mark.parametrize("entry", ["script", "page"])
def test_a_json_file_is_imported_and_the_clip_follows_it(needs_chromium: None, tmp_path: Path, entry: str) -> None:
    """``import cues from "./cues.json" with {type: "json"}``, in a script and in a page's own module."""
    from vidgen.web.clip import make_web_clip

    code = 'import cues from "./cues.json" with {type: "json"};\nif (cues.bell !== 0.5) throw new Error("cues");\n'
    folder = tmp_path / "extensions"
    folder.mkdir()
    (folder / "cues.json").write_text('{"bell": 0.5}', encoding="utf-8")
    name = {"script": "film.js", "page": "film.html"}[entry]
    (folder / name).write_text(code + "export function frame() {}\n" if entry == "script" else f'<p>film</p><script type="module">{code}</script>', encoding="utf-8")
    make_web_clip(tmp_path, tmp_path / "web", "w", {entry: f"extensions/{name}"}, size=(64, 36), fps=5, frames=2)
    loaded = json.loads((tmp_path / "web" / "w.json").read_text(encoding="utf-8"))["loaded"]
    assert loaded["extensions/cues.json"] == hashlib.sha256((folder / "cues.json").read_bytes()).hexdigest()
