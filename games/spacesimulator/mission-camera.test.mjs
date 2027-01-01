import assert from 'node:assert/strict';
import test from 'node:test';
import { PerspectiveCamera, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { aircraftCamera, dockingCamera, dockingProjection, missionCamera } from './mission-camera.mjs';

const home = { name: 'chase', yaw: 0, pitch: 0, zoom: 1 };

test('parked and flying cameras redraw for taps, holds and view changes without touching flight time', t => {
  globalThis.Option = class {
    constructor(text, value) { this.value = value; }
  };
  t.after(() => { delete globalThis.Option; });
  const select = {
    parentElement: {},
    replaceChildren(...options) { this.options = options; },
    set value(value) { for (const option of this.options) option.selected = option.value === value; },
    get value() { return this.options.find(option => option.selected)?.value; },
  };
  let yaw = 0, pitch = 0, zoom = 1, draws = 0;
  const orbit = {
    addEventListener(name, listener) { this[name] = listener; },
    reset() { yaw = pitch = 0; zoom = 1; this.change(); },
    rotateLeft(n) { yaw -= n; this.change(); },
    rotateUp(n) { pitch += n; this.change(); },
    getAzimuthalAngle: () => yaw, getPolarAngle: () => Math.PI / 2 - pitch, getDistance: () => 1 / zoom,
  };
  const camera = missionCamera(orbit, select, () => draws++);
  const key = (code, repeat = false) => camera.keydown({ code, repeat, preventDefault() {} });
  const f = { stage: 'runway', elapsed: 0 };
  assert.deepEqual(camera.look(f), home);
  camera.advance(0);
  const before = draws;
  assert.ok(key('ArrowRight') && key('ArrowUp'));
  assert.ok(draws > before && yaw === .07 && pitch === .07);
  key('ArrowRight', true);
  assert.equal(yaw, .07);
  camera.advance(100);
  camera.release('ArrowRight');
  const angle = yaw;
  camera.advance(200);
  assert.ok(yaw === angle && pitch > yaw && yaw > .2);
  camera.pause();
  camera.advance(300);
  assert.ok(!key('ArrowLeft') && yaw === angle);
  camera.resume();
  zoom = 2;
  assert.equal(camera.look(f).zoom, 2);
  key('Home');
  assert.deepEqual(camera.look(f), home);
  key('KeyC');
  assert.equal(camera.look({ stage: 'climb' }).name, 'pilot');
  key('KeyV');
  assert.equal(camera.look({ stage: 'insertion' }).name, 'orbit');
  assert.equal(f.elapsed, 0);
  assert.deepEqual(camera.look({ stage: 'orbit' }), home);
  for (const stage of [undefined, 'undock', 'burn', 'entry', 'glide', 'rollout', 'service',
    'docking', 'marsDock', 'europaDock']) {
    camera.look({ stage });
    assert.ok(!select.parentElement.hidden && key('ArrowDown'));
  }
  for (const stage of ['phase', 'storm', 'lunar', 'moonCoast', 'titanFlight', 'proximaFlight']) {
    camera.look({ stage });
    assert.ok(select.parentElement.hidden && !key('KeyC') && !orbit.enabled);
  }
  camera.look(f, true);
  assert.ok(!key('ArrowRight') && !orbit.enabled);
});

test('external runway views stay above terrain and pilot view follows the canopy and attitude', () => {
  const camera = new PerspectiveCamera();
  const mount = { quaternion: new Quaternion().setFromAxisAngle(new Vector3(1, 0, 0), .25) };
  const cockpit = new Vector3(0, 2, -7);
  const aim = (look, floor) => aircraftCamera(camera, { pitch: 0 }, look, mount, cockpit, 24, floor);
  for (const name of ['chase', 'orbit']) {
    aim({ name, yaw: .4, pitch: -1.5 }, () => 2);
    assert.ok(camera.position.y > 2);
    assert.ok(Math.abs(camera.position.length() - 24 * 1.63) < 1e-9);
    camera.updateMatrixWorld();
    const center = new Vector3().project(camera);
    assert.ok(Math.hypot(center.x, center.y) < 1e-9);
  }
  aim({ name: 'pilot', yaw: .3, pitch: .09 }, () => -100);
  assert.ok(camera.position.distanceTo(cockpit.clone().applyQuaternion(mount.quaternion)) < 1e-9);
  const expected = mount.quaternion.clone().multiply(new Quaternion().setFromAxisAngle(new Vector3(0, 1, 0), -.3));
  assert.ok(camera.quaternion.angleTo(expected) < 1e-6);
});

test('the diamond and alignment sight follow separate points on a rotated gate plane', () => {
  const camera = new PerspectiveCamera(49, 1, .5, 50000);
  const flight = { x: -1, y: .6, range: 23 };
  const gate = { x: .2, y: -.4, range: 10 };
  camera.zoom = 1.2;
  camera.setViewOffset(800, 500, 0, 40, 800, 500);
  function aim(look, pose) {
    dockingCamera(camera, flight, look, pose);
    camera.updateMatrixWorld();
    return dockingProjection(camera, flight, gate, 800, 500, 40);
  }
  const straight = aim(home);
  assert.ok(Math.abs(straight.x - 1.2 * straight.pixelsPerMetre) < 1e-8);
  assert.ok(Math.hypot(straight.sight.x, straight.sight.y) < 1e-8);
  const angled = aim({ ...home, yaw: .12, pitch: -.1 });
  for (const [point, actual] of [[gate, angled], [flight, angled.sight]]) {
    const expected = new Vector3(point.x, point.y, gate.range).project(camera);
    assert.ok(Math.abs(actual.x - 400 * expected.x) < 1e-8);
    assert.ok(Math.abs(actual.y - (40 - 250 * expected.y)) < 1e-8);
  }
  assert.equal(angled.pixelsPerMetre, 0);
  assert.equal(aim({ ...home, yaw: Math.PI }), undefined);
  assert.equal(aim({ ...home, name: 'pilot' }, { quaternion: [0, 1, 0, 0] }), undefined);
  assert.deepEqual(aim(home), straight);
});
