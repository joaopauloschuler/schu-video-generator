import * as THREE from 'three';
import { craftKit } from 'vidgen/space-craft';
import { modulePose } from './proxima-framing.mjs';
import { lightSail } from './proxima-sail.mjs';

export function mount(parent, part, x, y, z = 0, pitch = 0, roll = 0) {
  part.position.set(x, y, z);
  part.rotation.set(pitch, 0, roll, 'ZXY');
  parent.add(part);
  return part;
}

function spine(kit) {
  const hub = kit.hull({ length: 7.4, radius: 1.65, rails: 6, bands: 4, greebles: 1,
    windows: { count: 12, rows: 2 }, stripe: .43 });
  for (const sign of [-1, 1]) {
    mount(hub, kit.dockingPort({ radius: 1.2 }), 0, sign * 3.7, 0, 0, sign < 0 ? Math.PI : 0);
    mount(hub, kit.truss({ length: 3.5, width: .8 }), sign * 3, 0, 0, 0, Math.PI / 2);
    for (const y of [-1.27, 1.27]) {
      mount(hub, kit.solarWing({ size: [2.25, 2.2], panels: 3, yoke: .65, track: false }),
        sign * 4.1, y, 0, .13, sign < 0 ? Math.PI : 0);
    }
    mount(hub, kit.light({ kind: sign < 0 ? 'port' : 'starboard', size: .35 }), sign * 4.2, 0, .48);
  }
  mount(hub, kit.cupola({ radius: .91 }), 0, 1.55, 1.42, Math.PI / 2);
  mount(hub, kit.airlock({ radius: .95, length: 1.2 }), 0, -1.24, 1.42, Math.PI / 2);
  return hub;
}

function drive(kit, group) {
  mount(group, kit.dockingPort({ radius: 1.2 }), 0, -4.7);
  mount(group, kit.tankCluster({ radius: .83, ring: 1.8, length: 5.5, count: 6 }), 0, -7.45);
  mount(group, kit.hull({ length: 1.05, radius: 2.75, bands: 2, stripe: .6, greebles: 1 }), 0, -10.45);
  for (let i = 0; i < 4; i++) {
    const angle = Math.PI * (.25 + i / 2);
    mount(group, kit.engine({ kind: 'vacuum', exit: 1.05, length: 2.8 }), 1.58 * Math.cos(angle),
      -10.98, 1.58 * Math.sin(angle));
  }
}

function habitat(kit, group) {
  mount(group, kit.dockingPort({ radius: 1.2 }), 0, 4.7, 0, Math.PI);
  mount(group, kit.ringHabitat({ radius: 6.5, tube: 1.15, spokes: 6, hub: 2.15, rate: .22 }), 0, 6.2);
  mount(group, kit.dockingPort({ radius: 1.2 }), 0, 7.7);
}

function lab(kit, group) {
  mount(group, kit.dockingPort({ radius: 1.2 }), 0, 8.7, 0, Math.PI);
  mount(group, kit.hull({ radius: 2, length: 5, rails: 8, bands: 3, greebles: 1, stripe: .7,
    windows: { count: 14, rows: 3 } }), 0, 11.2);
  for (const side of [-1, 1]) {
    mount(group, kit.instrument({ kind: 'platform', size: 1.05 }), side * 1.84, 11.25, 0, 0, -side * Math.PI / 2);
  }
  mount(group, kit.dish({ diameter: 3.4 }), 0, 11.4, 1.83, 1.25, -.16);
  mount(group, kit.hull({ shape: 'taper', radius: 3.3, radius2: 2.6, length: .96,
    skin: 'tiles', stripe: .16 }), 0, 14.18);
}

/** One set of surfaces and engines throughout assembly, launch and braking. */
export function crossingShip() {
  const kit = craftKit({ seed: 761, accent: 0xff682b, foil: 'gold', lit: .85 });
  for (const skin of ['steel', 'aluminium', 'foil']) kit.materials[skin].metalness = .4;
  kit.materials.cells.emissive.setHex(0x0a2662);
  const hub = spine(kit);
  const modules = [drive, habitat, lab].map(build => {
    const part = new THREE.Group();
    part.userData.moving = true;
    build(kit, part);
    hub.add(part);
    return part;
  });
  // Keep each docking plane in the build coordinates after batching the static parts.
  const ship = kit.craft(hub, { occlusion: 0 });
  hub.rotation.set(0, 0, 0);
  hub.position.set(0, 0, 0);
  const lamp = new THREE.PointLight(0x75ffe0, 15, 7);
  const sail = lightSail();
  ship.object.add(lamp, sail.object);
  return { kit, object: ship.object, update(f, p) {
    modules.forEach((part, index) => {
      const pose = modulePose(f, index);
      part.visible = pose.visible;
      part.position.set(pose.x, pose.y, pose.z);
      part.rotation.y = pose.roll;
      if (pose.moving) lamp.position.set(0, [-4.2, 4.2, 8.2][index], 1.7);
    });
    lamp.visible = !!p.module;
    lamp.color.setHex(p.ready ? 0x60ffe1 : 0xff8a29);
    sail.object.visible = f.stage === 'proximaSail' || f.stage === 'proximaBeam';
    if (sail.object.visible) sail.update(f, p);
    ship.update(f.elapsed, { spin: p.module ? 0 : 1, throttle: f.brakeRange ? 1 - p.progress ** 9 : 0 });
  } };
}
