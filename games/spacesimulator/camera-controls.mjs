import { MathUtils, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { cameraArrow, cameraAxes, flightKeys } from './flight-keys.mjs';

export const VIEW_NAMES = Object.freeze({
  chase:'Chase', pilot:'Pilot cockpit', orbit:'Free orbit', cinematic:'Cinematic',
  formation:'Formation', flyby:'Flyby', ground:'Ground tracking', map:'Orbital map',
});

export const orbitHome = new Vector3(1,.65,-1.12).normalize();
const axis = new Vector3();

/** Turn an external view about the vehicle without crossing either pole. */
export function rotateView(back, up, yaw, pitch) {
  if (!yaw && !pitch) return;
  back.applyAxisAngle(up,yaw);
  const elevation = Math.asin(MathUtils.clamp(back.dot(up)/back.length(),-1,1));
  const limit = Math.PI/2-.02;
  const tilt = MathUtils.clamp(elevation+pitch,-limit,limit)-elevation;
  back.applyAxisAngle(axis.crossVectors(up,back).normalize(),-tilt);
}

export function pilotLook(camera, yaw, pitch, air) {
  camera.rotation.set(pitch - (air ? .09 : 0), -yaw, 0, 'YXZ');
}

export function cameraLook(orbit) {
  return {
    yaw: orbit.getAzimuthalAngle(), pitch: Math.PI / 2 - orbit.getPolarAngle(),
    zoom: 1 / orbit.getDistance(),
  };
}

/** OrbitControls listens on document during a drag. Keep other fingers on the flight controls. */
export function bindCameraOverlay(deck) {
  const isolate = event => {
    if (event.pointerType === 'touch') event.stopPropagation();
  };
  deck.addEventListener('pointermove', isolate);
  deck.addEventListener('pointerup', isolate);
}

/** Give taps a visible step and holds a real-time rate, even with the simulation paused. */
export function cameraKeys(orbit) {
  const held = new Set();
  let previous;
  function turn(keys,angle) {
    const {lookRight,lookUp} = cameraAxes(code => keys.has(code));
    if (lookRight) orbit.rotateLeft(-lookRight*angle);
    if (lookUp) orbit.rotateUp(lookUp*angle);
  }
  return {
    press(code) {
      if (!orbit.enabled) return;
      turn(new Set([code]),.07);
      held.add(code);
    },
    release(code) { held.delete(code); },
    clear() { held.clear(); previous=undefined; },
    advance(now) {
      if (held.size) turn(held,Math.min(.1,(now-(previous ?? now))/1000)*1.7);
      previous=now;
    },
  };
}

/** Cycle the available views and reset the current one, including its zoom. */
export function cameraShortcut(event, keys, select, setView) {
  const { code } = event;
  if (!cameraArrow(code) && !['KeyC', 'KeyV', flightKeys.home].includes(code)) return false;
  event.preventDefault();
  if (event.repeat) return true;
  if (cameraArrow(code)) keys.press(code);
  else {
    const views = [...select.options].filter(option => !option.disabled);
    const index = views.findIndex(option => option.selected);
    const next = code === flightKeys.home ? views[index] : views[(index + 1) % views.length];
    if (next) setView(next.value);
  }
  return true;
}
