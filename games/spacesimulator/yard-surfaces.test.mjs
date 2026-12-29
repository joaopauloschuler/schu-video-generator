import test from 'node:test';
import assert from 'node:assert/strict';
import { Group, Mesh, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { CATALOG } from './yard-blueprint.mjs';
import { airframe, surfaceMotion } from './yard-sailplane.mjs';

// Build the real foil geometry without textures, a renderer or a GPU.
function section() {
  const extras = new Group();
  return {
    extras, section, rod() {},
    add(color,geometry) { extras.add(new Mesh(geometry)); },
    finish(name) { extras.name = name; return extras; },
  };
}

function panel(type,mirror=1) {
  const b = section();
  airframe(b,type,CATALOG[type]);
  const shell = b.finish(type).clone();
  shell.scale.x = mirror;
  const update = surfaceMotion(shell);
  return (name,controls) => {
    update(controls);
    const surfaces = shell.children.filter(child => child.name===name);
    assert.ok(surfaces.length,type+' '+name);
    return surfaces.map(pivot => {
      assert.ok(pivot.children[0].children[0].geometry.attributes.position.count);
      return pivot.localToWorld(new Vector3(0,0,1)).sub(pivot.getWorldPosition(new Vector3()));
    });
  };
}

test('right bank raises the right aileron and lowers the left on each wing design', () => {
  for (const type of ['longOuter','swiftPanel','gullOuter','swanSweep','swanWrist']) {
    for (const side of [-1,1]) {
      const move = panel(type,side);
      assert.ok(move('aileron',{roll:.3})[0].y*side>.3);
      assert.ok(move('aileron',{roll:-.3})[0].y*side<-.3);
      assert.equal(move('aileron',{})[0].y,0);
    }
  }
});

test('elevators lift together and mirrored rudders move to the same side', () => {
  for (const [type,side] of [['sailT',1],['twinFin',-1],['twinFin',1],['twinBridge',1]]) {
    const move = panel(type,side);
    assert.ok(move('elevator',{pitch:.3})[0].y>.3);
    if (type!=='twinBridge') assert.ok(move('rudder',{yaw:.3})[0].x>.3);
  }
});

test('V tails mix common elevator and differential rudder travel', () => {
  for (const type of ['sailV','swanTail']) {
    const move = panel(type);
    const pitch = move('ruddervator',{pitch:.3});
    assert.equal(pitch.length,2);
    assert.ok(pitch.every(v => v.y>.2));
    const yaw = move('ruddervator',{yaw:.3});
    assert.ok(yaw.every(v => v.x>.15) && yaw[0].y*yaw[1].y<0);
    const combined = move('ruddervator',{pitch:.3,yaw:.3});
    assert.ok(combined[0].y>0 && Math.abs(combined[1].y)<1e-10);
  }
});
