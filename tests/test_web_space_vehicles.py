"""The game pages and standalone web scenes share the rover and survey submersible."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from vidgen.web.loaded import vidgen_file

GAME = Path(__file__).resolve().parents[1] / "games" / "spacesimulator"


def test_vehicle_import_maps() -> None:
    for page, names in (("universe", ("cabin", "rover", "rov")), ("index", ("rov",)), ("shipyard", ())):
        html = (GAME / f"{page}.html").read_text(encoding="utf-8")
        imports = json.loads(html.split('<script type="importmap">')[1].split("</script>")[0])["imports"]
        for name in ("fittings", *names):
            assert (GAME / imports[f"vidgen/space-{name}"]).resolve() == vidgen_file(f"modules/space-{name}.js")


PAGE = """
import * as THREE from 'three';
import { createRover } from 'vidgen/space-rover';
import { createSurveyROV } from 'vidgen/space-rov';

const height = (x,z) => .1*x - .2*z;
const rover = createRover({height}), rov = createSurveyROV();
const wheels = rover.object.children.filter(o => o.name === 'Cleated wheel');
const rotors = rov.object.children.filter(o => o.name === 'Thruster rotor');
const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(38, 16/9);
let renderer;
export function load(ctx) {
  renderer = new THREE.WebGLRenderer({canvas:ctx.canvas});
  scene.add(rover.object, rov.object, new THREE.HemisphereLight(0xffffff,0xffffff,3));
  camera.position.set(0,4,8);
  camera.lookAt(0,1,0);
}
export function frame(t) {
  rover.update(t,{x:-2,z:1,yaw:.7,speed:3,steer:.5});
  rov.update(t,{x:2,y:1,z:2,yaw:Math.PI/2,pitch:.3});
  renderer.render(scene,camera);
  window.sample = {
    contacts:wheels.map(w => {
      const {x,y,z} = w.getWorldPosition(new THREE.Vector3());
      return y-height(x,z);
    }),
    spin:wheels[0].rotation.x,
    steering:wheels.map(w => w.rotation.y),
    rotors:rotors.map(r => r.rotation.z),
    lamps:rov.lamps.map(p => p.toArray()),
    axes:rov.axes.map(v => v.toArray())
  };
}
"""


@pytest.mark.render
@pytest.mark.slow
def test_vehicle_poses_in_chromium(needs_chromium: None, tmp_path: Path) -> None:
    from vidgen.web.entry import WebEntry
    from vidgen.web.page import WebPage

    (tmp_path / "vehicles.js").write_text(PAGE, encoding="utf-8")
    with WebPage(tmp_path, WebEntry("script", "vehicles.js"), scene_id="s", size=(160, 90), fps=5, frames=2) as page:
        page.advance(0)
        still = page._page.evaluate("window.sample")
        pixels = page.frame(1)
        moving = page._page.evaluate("window.sample")
        assert {f"__vidgen__/modules/space-{name}.js" for name in ("cabin", "fittings", "rover", "rov")} <= page.loaded.keys()
    assert (pixels[:, :80, 0] > 80).sum() > 100 and (pixels[:, 80:, 0] > 80).sum() > 100
    assert all(math.isclose(h, .61) for h in moving["contacts"]) and len(moving["contacts"]) == 6
    assert min(moving["steering"]) < 0 < max(moving["steering"])
    assert still["spin"] == 0 and math.isclose(moving["spin"], -.6 / .61)
    assert still["rotors"] == [0, 0] and all(math.isclose(r, a) for r, a in zip(moving["rotors"], [.6, -.6], strict=True))
    assert len(moving["lamps"]) == len(moving["axes"]) == 2
    for lamp, axis in zip(moving["lamps"], moving["axes"]):
        assert lamp[0] < 1.5 and lamp[1] > 1
        assert math.isclose(math.hypot(*axis), 1) and axis[0] < -.9 and axis[1] > .2
