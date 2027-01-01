"""Earth's cirrus layer has the same altitude with standard and logarithmic depth."""

from pathlib import Path

import pytest

PAGE = """
import * as T from 'three';
import {air} from 'vidgen/space-air';
import {createClouds} from 'vidgen/planet-clouds';
import {EARTH} from 'vidgen/planet-earth';

const scene = new T.Scene(), camera = new T.PerspectiveCamera(.01,1,1,32*EARTH.radius);
const wall = new T.Mesh(new T.PlaneGeometry(100,100),new T.MeshBasicMaterial({color:0}));
let sky, renderer;
export function load(ctx) {
  renderer = new T.WebGLRenderer({canvas:ctx.canvas,logarithmicDepthBuffer:ctx.data.log});
  sky = air(renderer,'earth',{sun:[1,0,0],light:.3,ground:false,shadows:false});
  // A constant field makes the whole deck visible for the depth and lighting checks.
  const soil = new T.DataTexture(new Uint8Array([255,255,255,255]),1,1);
  soil.needsUpdate = true;
  const clouds = createClouds({...sky.uniforms,uSoil:{value:soil},uRadius:{value:EARTH.radius},
    uTime:{value:0},uDisplay:{value:1}},EARTH);
  scene.add(clouds.object,wall);
}
export function frame(t,ctx) {
  const [height,pitch,range] = ctx.data.views[Math.round(t*ctx.fps)];
  const angle = pitch*Math.PI/180;
  camera.position.set(EARTH.radius+height,0,0);
  camera.lookAt(camera.position.clone().add(new T.Vector3(Math.sin(angle),0,-Math.cos(angle))));
  sky.update(0,{camera,center:[0,0,0]});
  wall.visible = !!range;
  if (range) {
    wall.position.set(0,0,-range).applyQuaternion(camera.quaternion).add(camera.position);
    wall.quaternion.copy(camera.quaternion);
  }
  renderer.render(scene,camera);
}
"""


@pytest.mark.render
@pytest.mark.slow
@pytest.mark.parametrize("log", [False, True])
def test_earth_cirrus_in_chromium(needs_chromium: None, tmp_path: Path, log: bool) -> None:
    from vidgen.web.entry import WebEntry
    from vidgen.web.page import WebPage

    (tmp_path / "cirrus.js").write_text(PAGE, encoding="utf-8")
    # A black wall 10 m either side of the 9,800 m sample, then a view each side of the horizon.
    views = [[9400, 90, 390], [9400, 90, 410], [10200, -90, 390], [10200, -90, 410],
             [9400, -90], [10200, 90], [9800, 90], [9800, -90], [14000, -1.95], [14000, -2.05]]
    with WebPage(tmp_path, WebEntry("script", "cirrus.js"), scene_id="s", size=(16, 16),
                 fps=5, frames=len(views), data={"log": log, "views": views}, baked=False) as page:
        light = [page.frame(i)[..., :3].mean() for i in range(len(views))]
    below_wall, base, above_wall, top, ground, space, up, down, miss, graze = light
    assert below_wall == above_wall == ground == space == miss == 0
    assert top > base > 10
    assert 0 < up < base and 0 < down < top
    assert graze > 0
