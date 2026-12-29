"""``vidgen/motion``: the small easing functions pages import by name (run in Node when it is installed)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from vidgen.web.inputs import IMPORT_MAP
from vidgen.web.loaded import VIDGEN_MODULES, vidgen_file

MODULES = Path(__file__).resolve().parent.parent / "src" / "vidgen" / "data" / "web" / "modules"


def _run_in_node(tmp_path: Path, body: str) -> list:
    """``body``'s ``out`` list, with the module imported as ``M`` and music-time as ``T``."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    package = tmp_path / "node_modules" / "vidgen"
    package.mkdir(parents=True)
    for name in ("motion.js", "music-time.js"):
        shutil.copy(MODULES / name, package / name)
    (package / "package.json").write_text(json.dumps({"name": "vidgen", "type": "module", "exports": {
        "./motion": "./motion.js", "./music-time": "./music-time.js"}}), encoding="utf-8")
    (tmp_path / "t.mjs").write_text("import * as M from 'vidgen/motion';\nimport * as T from 'vidgen/music-time';\nconst out = [];\n"
                                    "const err = (f) => { try { f(); return null; } catch (e) { return e.message; } };\n"
                                    f"{body}\nconsole.log(JSON.stringify(out));\n", encoding="utf-8")
    done = subprocess.run([node, "t.mjs"], cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=30, check=True)
    return json.loads(done.stdout)


def test_the_module_is_served_by_name_and_builds_on_music_time() -> None:
    assert VIDGEN_MODULES["vidgen/motion"] == "motion.js"
    assert IMPORT_MAP["imports"]["vidgen/motion"] == "/__vidgen__/modules/motion.js"
    assert vidgen_file("modules/motion.js") == MODULES / "motion.js"
    source = (MODULES / "motion.js").read_text(encoding="utf-8")
    assert re.findall(r"^import\b[^;]*?\bfrom\s*\"([^\"]+)\"", source, re.M) == ["vidgen/music-time"]


def test_shapes(tmp_path: Path) -> None:
    names, same, ramps, smooths, smoothers, steps, humps = _run_in_node(tmp_path, """
out.push(Object.keys(M).sort());
out.push(["clamp", "mix", "rng", "hash"].every((k) => M[k] === T[k]));
const five = [1, 2, 2.5, 4, 9];
out.push([...five.map((x) => M.ramp(2, 4, x)), M.ramp(4, 2, 2.5)]);
out.push(five.map((x) => M.smooth(2, 4, x)), five.map((x) => M.smoother(2, 4, x)));
out.push(["ramp", "smooth", "smoother", "hump"].map((k) => [1, 2, 3].map((x) => M[k](2, 2, x))));
out.push([...five, 3].map((x) => M.hump(2, 4, x)));
""")
    assert names == sorted(["clamp", "mix", "ramp", "smooth", "smoother", "pop", "hump", "hash", "rng", "curve"]) and same
    assert ramps == [0, 0, 0.25, 1, 1, 0.75]
    assert smooths == pytest.approx([0, 0, 0.15625, 1, 1]) and smoothers == pytest.approx([0, 0, 0.103515625, 1, 1])
    assert steps == [[0, 1, 1]] * 3 + [[0, 0, 0]]                    # an empty range is a step, never NaN
    assert humps == pytest.approx([0, 0, 2 ** -0.5, 0, 0, 1])


def test_pop_overshoots_once_and_lands_on_one(tmp_path: Path) -> None:
    values, ends = _run_in_node(tmp_path, """
out.push(Array.from({length: 101}, (_, i) => M.pop(i / 100)));
out.push([M.pop(-1), M.pop(0), M.pop(1), M.pop(7)]);
""")
    assert ends == [0, 0, 1, 1]
    top = values.index(max(values))
    assert 1.09 < values[top] < 1.11 and 50 < top < 65
    assert values[:top + 1] == sorted(values[:top + 1]) and values[top:] == sorted(values[top:], reverse=True)


def test_curve_passes_through_its_points_without_overshoot(tmp_path: Path) -> None:
    at_points, dense, held, line, single = _run_in_node(tmp_path, """
const P = [[0, 0], [1, 0.1], [1.2, 5], [3, 5], [4, 2]], f = M.curve(P);
out.push(P.map(([x]) => f(x)), Array.from({length: 401}, (_, i) => f(i / 100)), [f(-9), f(99)]);
out.push([0, 0.25, 1].map((u) => M.curve([[2, 10], [4, 20]])(2 + 2 * u)), M.curve([[1, 7]])(3));
""")
    assert at_points == pytest.approx([0, 0.1, 5, 5, 2]) and held == [0, 2]
    rising, falling = dense[:301], dense[300:]
    assert all(b >= a - 1e-12 for a, b in zip(rising, rising[1:])) and all(b <= a + 1e-12 for a, b in zip(falling, falling[1:]))
    assert line == pytest.approx([10, 12.5, 20]) and single == 7


def test_a_held_value_is_never_a_rounding_error_too_high(tmp_path: Path) -> None:
    [highest, smoothest] = _run_in_node(tmp_path, """
const f = M.curve([[0, 0], [1, 1], [2, 1], [3, 0]]);
out.push(Math.max(...Array.from({length: 181}, (_, i) => f(i / 60))));
let top = 0;
for (let i = 0; i <= 1e6; i++) top = Math.max(top, M.smoother(0, 1, i / 1e6));
out.push(top);
""")
    assert highest == 1 and smoothest == 1        # a canvas ignores a globalAlpha above 1


def test_curve_refuses_points_it_cannot_join(tmp_path: Path) -> None:
    unsorted, twice, *malformed = _run_in_node(tmp_path, """
for (const p of [[[0, 0], [2, 1], [1, 2]], [[0, 0], [0, 1]], [], [[0, NaN]], [[0]], 3]) out.push(err(() => M.curve(p)));
""")
    assert "x must increase, but 1 comes after 2" in unsorted and "x must increase, but 0 comes after 0" in twice
    assert all("[x, y] pairs of numbers" in message for message in malformed)
