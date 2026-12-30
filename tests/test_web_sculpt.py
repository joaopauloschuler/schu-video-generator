"""``vidgen/sculpt``: soft shapes joined into one closed mesh (run in Node when it is installed)."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from vidgen.web.inputs import IMPORT_MAP
from vidgen.web.loaded import THREE_FILES, VIDGEN_MODULES, vidgen_file

DATA = Path(__file__).resolve().parent.parent / "src" / "vidgen" / "data"
MODULE = DATA / "web" / "modules" / "sculpt.js"

HELPERS = """
import * as THREE from "three";
import {ball, rod, block, ring, join, cut, both, mirror, place, sculpt} from "vidgen/sculpt";
const out = [], box = [[-1.3, -1.3, -1.3], [1.3, 1.3, 1.3]];
const err = (f) => { try { f(); return null; } catch (e) { return e.message; } };
const data = (g) => Object.fromEntries([["index", g.index.array], ...Object.entries(g.attributes).map(([k, a]) => [k, a.array])]);
const same = (g, h) => { const a = data(g), b = data(h); return Object.keys(a).every((k) => a[k].length === b[k].length && a[k].every((v, i) => v === b[k][i])); };
/** Edges without exactly one triangle on each side, triangles against their normals, volume. */
function look(g) {
  const I = g.index.array, P = g.attributes.position, N = g.attributes.normal, edges = new Map(), n = P.count;
  let turned = 0, volume = 0;
  for (let i = 0; i < I.length; i += 3) {
    const [a, b, c] = [0, 1, 2].map((k) => new THREE.Vector3().fromBufferAttribute(P, I[i + k]));
    volume += a.dot(b.clone().cross(c)) / 6;
    const out = b.clone().sub(a).cross(c.clone().sub(a)), mean = new THREE.Vector3();
    for (let k = 0; k < 3; k++) {
      mean.add(new THREE.Vector3().fromBufferAttribute(N, I[i + k]));
      const e = I[i + k] * n + I[i + (k + 1) % 3]; edges.set(e, (edges.get(e) ?? 0) + 1);
    }
    if (out.dot(mean) < 0) turned++;
  }
  let open = 0;
  for (const [e, count] of edges) if (count !== 1 || edges.get((e % n) * n + Math.floor(e / n)) !== 1) open++;
  return {open, turned, volume, count: n};
}
"""


def _run_in_node(tmp_path: Path, body: str) -> list:
    """``body``'s ``out`` list, with the shipped three.js and the module as packages."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    for name, files, exports in (("three", [DATA / "three" / f for f in THREE_FILES], {".": "./three.module.js"}),
                                 ("vidgen", [MODULE], {"./sculpt": "./sculpt.js"})):
        package = tmp_path / "node_modules" / name
        package.mkdir(parents=True)
        for file in files:
            shutil.copy(file, package / file.name)
        (package / "package.json").write_text(json.dumps({"name": name, "type": "module", "exports": exports}), encoding="utf-8")
    (tmp_path / "t.mjs").write_text(f"{HELPERS}\n{body}\nconsole.log(JSON.stringify(out));\n", encoding="utf-8")
    done = subprocess.run([node, "t.mjs"], cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=60, check=True)
    return json.loads(done.stdout)


def test_the_module_is_served_by_name_and_needs_only_three() -> None:
    assert VIDGEN_MODULES["vidgen/sculpt"] == "sculpt.js"
    assert IMPORT_MAP["imports"]["vidgen/sculpt"] == "/__vidgen__/modules/sculpt.js"
    assert vidgen_file("modules/sculpt.js") == MODULE
    assert re.findall(r"^import\b[^;]*?\bfrom\s*\"([^\"]+)\"", MODULE.read_text(encoding="utf-8"), re.M) == ["three"]


def test_a_ball_has_its_radius_volume_and_normals(tmp_path: Path) -> None:
    [seen, radii, normals, kinds, open_, small] = _run_in_node(tmp_path, """
const g = sculpt(ball([0.1, 0, -0.2], 0.9), {box, cell: 0.1}), P = g.attributes.position, N = g.attributes.normal, r = [], n = [];
for (let i = 0; i < P.count; i++) {
  const p = [P.getX(i) - 0.1, P.getY(i), P.getZ(i) + 0.2], l = Math.hypot(...p);
  r.push(l); n.push((p[0] * N.getX(i) + p[1] * N.getY(i) + p[2] * N.getZ(i)) / l);
}
out.push(look(g), [Math.min(...r), Math.max(...r)], Math.min(...n));
out.push([g.isBufferGeometry, Object.keys(g.attributes), same(g, sculpt(ball([0.1, 0, -0.2], 0.9), {box, cell: 0.1})), g.attributes.rest.array !== P.array && g.attributes.rest.array.every((v, i) => v === P.array[i])]);
out.push(Math.min(...g.attributes.shade.array));
out.push([g.index.array.constructor.name, sculpt(ball([0, 0, 0], 1.25), {box, cell: 0.017, folds: 0}).index.array.constructor.name]);
""")
    assert seen["open"] == seen["turned"] == 0
    assert seen["volume"] == pytest.approx(4 / 3 * math.pi * 0.9 ** 3, rel=0.01)
    assert radii == pytest.approx([0.9, 0.9], abs=1e-6) and normals > 0.99999
    assert kinds == [True, ["position", "normal", "rest", "shade"], True, True]
    assert open_ == pytest.approx(1, abs=1e-6)                         # nothing in the way of a ball
    assert small == ["Uint16Array", "Uint32Array"]                     # more than 65,535 vertices


#: Every shape and combination, thin parts among them: name -> [shape, cell].
CASES = """
const wave = (x, y, z) => Math.sin(9 * x) * Math.sin(11 * y + 1) * Math.sin(8 * z);
const body = join(0.15, ball([0, 0, 0], [0.6, 0.4, 0.5]), rod([0.3, 0, 0], [1, 0.6, 0.2], 0.12, 0.06), ring([0, 0, 0], 0.7, 0.07));
const speckle = (x, y, z) => { const s = Math.sin(Math.round(x * 25) * 12.9 + Math.round(y * 25) * 78.2 + Math.round(z * 25) * 37.7) * 43758.5; return Math.max(Math.abs(x), Math.abs(y), Math.abs(z)) > 0.7 ? 1 : s - Math.floor(s) - 0.5; };
const cases = {
  ball: [ball([0.1, 0, 0], 1), 0.08], egg: [ball([0, 0, 0], [1, 0.2, 0.5]), 0.06], disc: [ball([0, 0, 0], [1, 0.04, 0.8]), 0.03], needle: [ball([0, 0, 0], [1.1, 0.05, 0.05]), 0.03],
  rod: [rod([-1, -0.5, 0], [0.9, 0.7, 0.3], 0.1), 0.06], wedge: [rod([-0.6, -0.5, 0], [0.9, 0.7, 0.3], 0.5, 0.08), 0.06], wire: [rod([-1, -1, -1], [1, 1, 0.9], 0.04), 0.03], swallowed: [rod([0, 0, 0], [0.1, 0, 0], 0.5, 0.2), 0.06],
  block: [block([0, 0, 0], [0.5, 0.7, 0.3], 0.1), 0.06], sharp: [block([0, 0, 0], [0.5, 0.7, 0.3]), 0.06], plate: [block([0, 0, 0], [1, 0.03, 0.9], 0.03), 0.03], ring: [ring([0, 0.1, 0], 0.8, 0.1), 0.06],
  join: [body, 0.05], joinSharp: [join(0, ball([0, 0, 0], 0.5), ball([0.6, 0, 0], 0.4)), 0.06],
  cut: [cut(0.1, ball([0, 0, 0], 0.9), ball([0.7, 0.2, 0], [0.6, 0.3, 0.4])), 0.06], shell: [cut(0, ball([0, 0, 0], 0.9), ball([0, 0, 0], 0.84)), 0.03],
  both: [both(0.05, ball([-0.3, 0, 0], 0.7), ball([0.3, 0, 0], 0.7)), 0.06], mirror: [mirror(join(0.1, ball([0.5, 0, 0], 0.4), rod([0.5, 0, 0], [0.9, 0.8, 0], 0.1))), 0.06],
  place: [place(body, {at: [0.1, -0.1, 0], turn: [0.4, 1, 0.3]}), 0.05], nested: [mirror(cut(0.03, place(body, {at: [0.2, 0, 0]}), block([0.5, 0, 0.3], [0.2, 0.3, 0.2]))), 0.05],
  bumps: [(x, y, z) => body(x, y, z) + 0.05 * wave(x, y, z), 0.05], ripples: [(x, y, z) => body(x, y, z) + 0.03 * wave(4 * x, 4 * y, 4 * z), 0.05], steep: [(x, y, z) => 10 * body(x, y, z), 0.05],
  bumpsInside: [mirror(join(0.1, (x, y, z) => body(x, y, z) + 0.05 * wave(x, y, z), ball([0, 0.6, 0], 0.3))), 0.05], speckle: [speckle, 0.04],
};
"""


@pytest.mark.slow
def test_the_skipped_blocks_change_nothing_and_every_mesh_is_closed(tmp_path: Path) -> None:
    rows = _run_in_node(tmp_path, CASES + """
for (const [name, [shape, cell]] of Object.entries(cases)) {
  const g = sculpt(shape, {box, cell});
  out.push([name, same(g, sculpt(shape, {box, cell, skip: false})), look(g)]);
}""")
    assert len(rows) == 25
    for name, equal, seen in rows:
        assert equal, name
        assert seen["open"] == 0 and seen["count"] > 300, name       # `speckle` has every pattern of corners a cell can have
        assert seen["turned"] == 0 or name in {"speckle", "ripples"}, name   # those two are finer than a cell


def test_no_shape_says_it_is_farther_away_than_it_is(tmp_path: Path) -> None:
    """The proof of the skipped blocks: no distance changes faster than the place; an egg's is its true distance."""
    [steepest, farther, nearest] = _run_in_node(tmp_path, CASES + """
let seed = 5; const random = (a, b) => { seed = (seed * 1103515245 + 12345) % 2147483648; return a + (b - a) * seed / 2147483648; };
const spot = (s) => [random(-s, s), random(-s, s), random(-s, s)];
const known = Object.entries(cases).filter(([name]) => !["bumps", "ripples", "steep", "bumpsInside", "speckle"].includes(name)).map(([, [shape]]) => shape);
let steepest = 0;
for (const shape of known) for (let i = 0; i < 1500; i++) {
  const a = spot(1.3), step = spot(10 ** random(-4, 0)), b = a.map((v, k) => v + step[k]);
  steepest = Math.max(steepest, (Math.abs(shape(...a) - shape(...b)) - 1e-10) / Math.hypot(...step));
}
out.push(steepest);
// from a point of the egg, d outward along its normal: the distance is d, also far outside and just inside
let off = 0;
for (let i = 0; i < 2000; i++) {
  const radii = [0.02, 0.3, 1].map((r) => r * random(0.8, 1.2)), way = spot(1), l = Math.hypot(...way), p = way.map((v, k) => v / l * radii[k]);
  const n = p.map((v, k) => v / radii[k] ** 2), m = Math.hypot(...n), d = random(-0.0003, 1);
  off = Math.max(off, Math.abs(ball([0, 0, 0], radii)(...p.map((v, k) => v + n[k] / m * d)) - d));
}
out.push(off, ball([0, 0, 0], [0.5, 0.2, 0.4])(0, 0, 0));
""")
    assert steepest <= 1 + 1e-6
    assert farther < 1e-9 and nearest == pytest.approx(-0.2)


def test_a_join_that_leaves_out_far_shapes_gives_the_same_distances(tmp_path: Path) -> None:
    [different] = _run_in_node(tmp_path, CASES + """
const shapes = ["egg", "wedge", "sharp", "ring", "cut", "both", "mirror", "place", "nested"].map((k) => place(cases[k][0], {at: [0.4, 0.2, -0.3], turn: [1, 2, 3]}));
const all = join(0.2, ...shapes), plain = join(0.2, ...shapes.map((s) => (x, y, z) => s(x, y, z)));
let different = 0;
for (let i = 0; i < 4000; i++) { const p = [12.9, 78.2, 37.7].map((k) => { const s = Math.sin((i + 1) * k) * 43758.5; return 5 * (s - Math.floor(s)) - 2.5; }); if (all(...p) !== plain(...p)) different++; }
out.push(different);
""")
    assert different == 0


def test_mirror_place_and_melt(tmp_path: Path) -> None:
    [lonely, placed, melts, shades, extra] = _run_in_node(tmp_path, """
const g = sculpt(mirror(rod([0.2, 0, 0], [0.9, 0.7, 0.3], 0.2, 0.1)), {box, cell: 0.1}), P = g.attributes.position;
let worst = 0;
for (let i = 0; i < P.count; i++) {
  let near = 9;
  for (let j = 0; j < P.count; j++) near = Math.min(near, Math.hypot(P.getX(i) + P.getX(j), P.getY(i) - P.getY(j), P.getZ(i) - P.getZ(j)));
  worst = Math.max(worst, near);
}
out.push(worst);
const o = new THREE.Object3D(); o.position.set(0.3, -0.2, 0.1); o.rotation.set(0.4, 1.1, -0.7); o.updateMatrix();
const inside = new THREE.Vector3(0.5, 0.2, 0.1), p = inside.clone().applyMatrix4(o.matrix), s = block([0, 0, 0], [0.6, 0.1, 0.3]);
out.push([place(s, {at: [0.3, -0.2, 0.1], turn: [0.4, 1.1, -0.7]})(...p) - s(...inside), place(s)(...p) - s(...p)]);
const a = () => 0.3, b = () => 0.3, far = () => 0.5;
out.push([join(0, a, b)(0, 0, 0), join(0.12, a, b)(0, 0, 0), join(0.12, a, far)(0, 0, 0), cut(0, a, () => -0.4)(0, 0, 0), both(0, a, far)(0, 0, 0)]);
const pair = join(0.03, ball([-0.5, 0, 0], 0.51), ball([0.5, 0, 0], 0.51)), q = sculpt(pair, {box, cell: 0.05}), shade = q.attributes.shade, X = q.attributes.position;
const mean = (test) => { let n = 0, sum = 0; for (let i = 0; i < X.count; i++) if (test(Math.abs(X.getX(i)))) { n++; sum += shade.getX(i); } return sum / n; };
out.push([mean((x) => x < 0.05), mean((x) => x > 0.6), Math.min(...sculpt(pair, {box, cell: 0.1, folds: 0}).attributes.shade.array)]);
const e = sculpt(ball([0, 0, 0], 0.5), {box, cell: 0.2, color: (x, y, z, n) => [n[0], y, 0.5], attributes: {hair: (x, y) => x + y}}), i = 7, A = e.attributes;
out.push([A.color.getX(i) - A.normal.getX(i), A.color.getY(i) - A.position.getY(i), A.color.getZ(i) - 0.5, A.hair.getX(i) - A.position.getX(i) - A.position.getY(i), A.hair.itemSize - 1]);
""")
    assert lonely < 1e-5
    assert placed == pytest.approx([0, 0], abs=1e-12)
    assert melts == pytest.approx([0.3, 0.28, 0.3, 0.4, 0.5])
    assert shades[0] < 0.4 and shades[1] > 0.97 and shades[2] == 1
    assert extra == pytest.approx([0] * 5, abs=1e-6)


def test_errors_say_what_to_change(tmp_path: Path) -> None:
    [*messages] = _run_in_node(tmp_path, """
const s = ball([0, 0, 0], 1), {abs} = Math;
for (const f of [
  () => sculpt(ball([0, 0.5, 0], 1), {box, cell: 0.1}), () => sculpt(ball([0, 0.5, -0.5], 1), {box, cell: 0.1}), () => sculpt(ball([9, 0, 0], 1), {box, cell: 0.1}),
  () => sculpt(s, {box, cell: 0.005}), () => sculpt(s, {box: [box[1], box[0]], cell: 0.1}), () => sculpt(s, {box}), () => sculpt((x) => NaN, {box, cell: 0.1}), () => sculpt(s, {box, cell: 0.2, folds: -1}),
  () => sculpt(s, {box, cell: 0.2, color: () => 1}), () => sculpt(s, {box, cell: 0.2, attributes: {uv: () => 1}}), () => sculpt(s, {box, cell: 0.2, attributes: {hair: () => undefined}}),
  () => join(s, s), () => cut(0.1, s), () => ball([0, 0], 1), () => ball([0, 0, 0], [1, 0, 1]), () => rod([0, 0, 0], [1, 0, 0]), () => block([0, 0, 0], [1, 1, 0.2], 0.3), () => ring([0, 0, 0], 1), () => place(s, {turn: 1}),
  () => sculpt((x, y, z) => (abs(s(x, y, z)) < 1e-6 ? NaN : s(x, y, z)), {box, cell: 0.21}), () => sculpt((x, y, z) => (x > 1.35 ? undefined : s(x, y, z)), {box, cell: 0.2, folds: 1}),
]) out.push(err(f));
out.push(err(() => sculpt(s, {box, cell: Number(/cell: ([0-9.]+)/.exec(out[3])[1]) * 1.5, skip: true, folds: 0})));
""")
    parts = ["reaches the box's +y side; make box larger", "reaches the box's +y, -z sides", "nothing inside the box", "141 million cells of 0.005, more than 20 million: use cell: 0.0096",
             "the low corner first", "cell must be a number above 0", "the shape gives NaN at [", "folds must be a length", "color must return [r, g, b]", "the name uv is taken", "hair must return a number",
             "join: the first argument is soft", "cut: every shape must be a function", "ball: center must be [x, y, z]", "ball: each of the radii", "rod: r0 must be", "smallest half size (0.2)", "ring: thick", "place: turn must be",
             "the shape gives NaN at [", "the shape gives undefined at [1."]         # only on the surface; only where shade looks
    for message, part in zip(messages, parts, strict=False):
        assert message is not None and message.startswith("vidgen/sculpt: ") and part in message, (part, message)
    assert len(messages) == len(parts) + 1 and messages[-1] is None     # the cell the message names is accepted


@pytest.mark.slow
@pytest.mark.render
def test_a_page_draws_a_sculpted_shape(tmp_path: Path) -> None:
    pytest.importorskip("playwright")
    from PIL import Image

    from vidgen.browser.chromium import missing_dependency
    from vidgen.render.ffmpeg import find_ffmpeg, run_ffmpeg
    from vidgen.theme import Theme
    from vidgen.web.clip import make_web_clip
    from vidgen.web.inputs import page_theme

    if missing_dependency() is not None:
        pytest.skip("no Chromium")
    (tmp_path / "clay.js").write_text("""
import * as THREE from "three";
import {ball, join, sculpt} from "vidgen/sculpt";
let renderer, scene, camera;
export function load(ctx) {
  renderer = new THREE.WebGLRenderer({canvas: ctx.canvas});
  renderer.setSize(ctx.width, ctx.height, false);
  scene = new THREE.Scene();
  camera = new THREE.OrthographicCamera(-1.6, 1.6, 0.9, -0.9, 0, 10);
  camera.position.z = 5;
  scene.add(new THREE.Mesh(sculpt(join(0.2, ball([-0.4, 0, 0], 0.5), ball([0.4, 0, 0], 0.5)), {box: [[-1, -0.6, -0.6], [1, 0.6, 0.6]], cell: 0.1}), new THREE.MeshBasicMaterial({color: 0xffffff})));
}
export function frame() { renderer.render(scene, camera); }
""", encoding="utf-8")
    clip = make_web_clip(tmp_path, tmp_path / "web", "s", {"script": "clay.js"}, size=(160, 90), fps=5, frames=1, theme=page_theme(Theme(), 1), beats=[])
    run_ffmpeg(find_ffmpeg(), ["-i", str(clip), "-frames:v", "1", str(tmp_path / "s.png")], "a frame")
    with Image.open(tmp_path / "s.png") as picture:
        grey = picture.convert("L")
        assert [grey.getpixel(at) > 200 for at in ((80, 45), (40, 45), (120, 45), (80, 10), (10, 45))] == [True, True, True, False, False]
