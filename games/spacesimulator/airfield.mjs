import * as THREE from 'three';
import { texture } from 'vidgen/space-fittings';
import { effects } from 'vidgen/space-effects';
import { plane } from 'vidgen/space-plane';
import { chaseFrame } from './sights.mjs';

const { smoothstep, degToRad } = THREE.MathUtils;

export { texture };

/** Keep the glider and its shock layer in local metres for the chase camera. */
export function createDepartureView(scene, renderer) {
  const environment = new THREE.Group();
  const ship = plane('glider', { seed: 8, scheme: 'tiles', accent: 0xf4742c, registration: 'SKY 03', gear: 1 });
  const mount = new THREE.Group();
  ship.object.rotation.y = Math.PI;
  mount.add(ship.object);
  environment.add(mount);
  scene.add(environment);
  const { nose, tail, wingTips, finTips, nozzles } = ship.anchors;
  const outline = [nose, tail, ...wingTips, ...finTips, ...nozzles];
  const point = new THREE.Vector3();
  const toCamera = new THREE.Matrix4();

  let plasma;
  function follow(flight, camera, view, height) {
    const { altitude, pitch, bank, throttle, elapsed } = flight;
    mount.rotation.set(degToRad(pitch), flight.stage === 'burn' ? Math.PI : 0, -degToRad(bank), 'XYZ');
    ship.update(elapsed, {
      gear: 1 - (flight.stage === 'glide' ? smoothstep(altitude, 80, 200) : smoothstep(altitude, 2, 90)), throttle,
      controls: {
        brake: flight.airbrake ? 35 : 0, elevon: -pitch * 0.45,
        roll: bank * 0.35, flap: 16 * (1 - smoothstep(altitude, 0, 200)),
      },
    });
    const length = ship.spec.body.length;
    const elevation = degToRad(11 - 0.35 * pitch);
    const behind = 1.63 * length;
    // Swing clear of the plasma wake, then settle back on axis before final approach.
    const azimuth = -smoothstep(flight.heat ?? 0, 0, 0.75) * 0.85;
    const horizontal = behind * Math.cos(elevation);
    camera.position.set(horizontal * Math.sin(azimuth), behind * Math.sin(elevation), horizontal * Math.cos(azimuth));
    camera.lookAt(0, 0, 0);

    ship.object.updateWorldMatrix(true, false);
    if (flight.heat > 0 && !plasma) {
      // The windward shock layer uses a half-float render target. Keep the
      // heated tiles and wake even on hardware that cannot draw into one.
      const shock = renderer.extensions.has('EXT_color_buffer_float') ||
        renderer.extensions.has('EXT_color_buffer_half_float');
      plasma = effects(ship, { quality: 'standard', reentry: {
        shock, skin: true, wake: true, sparks: true, head: false, trail: false, length: 3, level: 2,
      } });
      // Vidgen stretches the wake cylinder along negative local Z. Restore
      // its winding so the chase camera sees the inside of the volume.
      plasma.parts.wake.geometry.index.array.reverse();
      environment.add(plasma.object);
    }
    if (plasma && (flight.heat || plasma.state.heat)) {
      plasma.update(elapsed, {
        heating: flight.heat ?? 0, height: altitude, velocity: [0, -(flight.sink ?? 0), -Math.max(1, flight.speed)],
      });
    }
    // Measure the airframe at unit zoom, independent of the previous frame's lens.
    camera.updateMatrixWorld();
    toCamera.multiplyMatrices(camera.matrixWorldInverse, ship.object.matrixWorld);
    const focal = height / (2 * Math.tan(degToRad(camera.fov) / 2));
    let above = 0, below = 0;
    for (const { p } of outline) {
      point.fromArray(p).applyMatrix4(toCamera);
      const y = focal * point.y / point.z;
      above = Math.max(above, -y);
      below = Math.max(below, y);
    }
    // Leave room around the anchor points for the fuselage and engine bells.
    return chaseFrame(view, above + focal * 0.045, below + focal * 0.085);
  }
  return { environment, follow, ground: ship.anchors.ground };
}
