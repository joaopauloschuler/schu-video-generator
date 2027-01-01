import { MathUtils, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import {
  cameraKeys, cameraLook, cameraShortcut, orbitHome, pilotLook, rotateView, VIEW_NAMES,
} from './camera-controls.mjs';
import { pilotMode } from './mission-pilot.mjs';

const home = { name: 'chase', yaw: 0, pitch: 0, zoom: 1 };

function cameraStage(flight) {
  if (flight.stage === 'service') return 'service';
  const mode = pilotMode(flight);
  if (mode === 'orbit') return 'dock';
  if (mode || flight.stage === 'burn') return 'plane';
}

/** Camera events invalidate the current frame without starting the flight clock. */
export function missionCamera(orbit, select, redraw) {
  const keys = cameraKeys(orbit);
  let stage = null;
  select.replaceChildren(...['chase', 'pilot', 'orbit'].map(name => new Option(VIEW_NAMES[name], name)));
  function setView(name) {
    keys.clear();
    select.value = name;
    orbit.reset();
  }
  select.onchange = () => {
    setView(select.value);
    select.blur();
  };
  orbit.addEventListener('change', redraw);
  return {
    reset() { stage = null; },
    pause() { keys.clear(); orbit.enabled = false; },
    resume() { orbit.enabled = Boolean(stage); },
    release: keys.release, clear: keys.clear, advance: keys.advance,
    keydown(event) {
      return orbit.enabled && cameraShortcut(event, keys, select, setView);
    },
    look(flight, replay, blocked) {
      const next = replay ? undefined : cameraStage(flight);
      if (stage !== next) {
        stage = next;
        select.parentElement.hidden = !stage;
        setView('chase');
      }
      orbit.enabled = Boolean(stage) && !blocked;
      return stage ? { name: select.value, ...cameraLook(orbit) } : home;
    },
  };
}

const attitude = new Quaternion();

/** Aim in the same local metre frame as the aircraft. floor returns the terrain Y below the eye. */
export function aircraftCamera(camera, flight, look, mount, cockpit, length, floor) {
  const { position, up } = camera;
  const pilot = look.name === 'pilot';
  if (pilot) {
    position.copy(cockpit).applyQuaternion(mount.quaternion);
    pilotLook(camera, look.yaw, look.pitch, true);
    camera.quaternion.premultiply(mount.quaternion);
  } else {
    if (look.name === 'orbit') position.copy(orbitHome);
    else {
      // Swing clear of the plasma wake, then settle back on axis before final approach.
      const elevation = MathUtils.degToRad(11 - .35 * flight.pitch);
      const azimuth = -MathUtils.smoothstep(flight.heat ?? 0, 0, .75) * .85;
      position.setFromSphericalCoords(1, Math.PI / 2 - elevation, azimuth);
    }
    rotateView(position, up, look.yaw, look.pitch);
    position.multiplyScalar(1.63 * length);
  }
  const bottom = floor(position.x, position.z) + .75;
  if (position.y < bottom) {
    if (!pilot) {
      // Preserve the chase distance when dragging the camera under the aircraft.
      const radius = Math.sqrt(Math.max(0, position.lengthSq() - bottom ** 2));
      position.y = 0;
      position.setLength(radius);
    }
    position.y = floor(position.x, position.z) + .75;
  }
  if (!pilot) camera.lookAt(0, 0, 0);
}

/** The collar is the origin of the chase and pilot cameras. Free orbit frames the station. */
export function dockingCamera(camera, flight, look, pose) {
  const { position, up } = camera;
  if (look.name === 'orbit' || (flight.stage === 'service' && look.name !== 'pilot')) {
    position.set(look.name === 'orbit' ? -13 : 13, 6, 54);
    rotateView(position, up, look.yaw, look.pitch);
    position.z -= 6;
    camera.lookAt(0, 0, -6);
    return;
  }
  if (look.name === 'pilot') {
    position.set(0, 0, 1.5);
    pilotLook(camera, look.yaw, look.pitch, false);
  } else {
    position.set(0, 0, 1);
    rotateView(position, up, look.yaw, look.pitch);
    position.multiplyScalar(3.8);
    camera.lookAt(0, 0, 0);
  }
  if (pose) {
    attitude.fromArray(pose.quaternion);
    position.applyQuaternion(attitude);
    camera.quaternion.premultiply(attitude);
  }
  position.x += flight.x;
  position.y += flight.y;
  position.z += flight.range;
}

/** Project both the port and the pilot's current offset onto the active gate plane. */
export function dockingProjection(camera, flight, gate, width, height, offsetY) {
  const plane = gate?.range ?? 0;
  function project(x, y) {
    const p = new Vector3(x, y, plane).applyMatrix4(camera.matrixWorldInverse);
    if (-p.z < camera.near) return;
    const depth = -p.z;
    p.applyMatrix4(camera.projectionMatrix);
    return { x: p.x * width / 2, y: offsetY - p.y * height / 2, depth };
  }
  const target = project(gate?.x ?? 0, gate?.y ?? 0);
  if (!target) return;
  const sight = project(flight.x, flight.y);
  // The circular tolerance ring is exact only when looking squarely at the docking plane.
  const pixelsPerMetre = camera.matrixWorld.elements[10] > 1 - 1e-10 ?
    height * camera.projectionMatrix.elements[5] / (2 * target.depth) : 0;
  return { ...target, sight, pixelsPerMetre };
}
