// vidgen/planet-flight · A time-compressed descent over planet-engine in body-fixed metres.
import * as THREE from "three";
import {clamp, mix, smoothstep} from "vidgen/music-time";
import {craft} from "vidgen/space-craft";
import {surfacePoint, sunAt} from "vidgen/planet-engine";
import {
  MARS, advance, distance, headingVector, latLon, onGlobe, tangentFrame,
} from "vidgen/planet-surface";

export const VERSION = 1;
export const DESCENT_SECONDS = 32, ASCENT_SECONDS = 16;
const ALIGN_SECONDS = 3;
const vector = a => new THREE.Vector3().fromArray(a);
const xAxis = new THREE.Vector3(1,0,0), yAxis = new THREE.Vector3(0,1,0), zAxis = new THREE.Vector3(0,0,1);

function basis(up, forward) {
  const z = vector(up), y = vector(forward), x = y.clone().cross(z);
  return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(x,y,z));
}

/** North-up orbital camera, with a continuous roll as latitude reaches either pole. */
export function orbitFrame(lat, lon) {
  const up = onGlobe(lat, lon);
  const north = Math.abs(lat) === 90 ? onGlobe(0, lon + (lat > 0 ? 180 : 0)) : tangentFrame(up).north;
  return basis(up, north);
}

/** Intersect a perspective view's normalized screen coordinates with the terrain. */
export function pickSite(camera, {x, y}, world = MARS) {
  // Unproject relative to the eye first. Subtracting two planet-scale positions
  // only a few near-plane widths apart loses centimetres at the pin.
  const direction = new THREE.Vector3(x,y,.5).applyMatrix4(camera.projectionMatrixInverse)
    .normalize().applyQuaternion(camera.quaternion);
  const ray = new THREE.Ray(camera.position, direction);
  const closest = -ray.origin.dot(ray.direction);
  if (closest <= 0) return null;
  const outer = world.radius + world.relief;
  const spanSq = outer*outer - ray.at(closest, new THREE.Vector3()).lengthSq();
  if (spanSq < 0) return null;
  const p = new THREE.Vector3();
  function clearance(t) {
    const radius = ray.at(t, p).length();
    return radius - world.radius - world.height(p.normalize().toArray());
  }
  let a = closest - Math.sqrt(spanSq);
  for (let i = 0; i < 200 && a < closest; i++) {
    let b = Math.min(closest, a + Math.max(world.radius*.0003, clearance(a)*.65));
    if (clearance(b) <= 0) {
      for (let j = 0; j < 26; j++) {
        const mid = (a+b)/2;
        if (clearance(mid) > 0) a = mid;
        else b = mid;
      }
      const [lat, lon] = latLon(ray.at(b, p).normalize().toArray());
      return {id: "pin", name: "Custom landing", lat, lon, heading: 80};
    }
    a = b;
  }
  return null;
}

// Ease both ends of a logarithmic descent, reserving the first seconds for orbital alignment.
function heightAt(t, initial) {
  const duration = DESCENT_SECONDS - ALIGN_SECONDS, remaining = clamp(DESCENT_SECONDS-t, 0, duration);
  const logTime = remaining < 1 ? .5*remaining**2 : remaining > duration-1 ?
    duration - 1 - .5*(duration-remaining)**2 : remaining - .5;
  return 2.5 * Math.expm1(Math.log1p(initial/2.5)*logTime/(duration-1));
}

function approach(up, forward, h, radius) {
  const range = 2*h * (h/(40+h)) / (1+h/(radius*.295));
  return advance(up, forward, -range, radius);
}

/** Guided flight. Call descend with the current orbit frame and camera distance to centre.
 * step accepts elapsed seconds and signed stick axes. sample also supports absolute seeks in a leg. */
export function createFlight(site, world = MARS) {
  let origin, goal, start, initial, sunlight;
  let bank = 0, pitch = 0;
  function descend(rotation = orbitFrame(state.site.lat, state.site.lon), radius = world.radius*(1+6140000/MARS.radius)) {
    if (state.mode !== "orbit") return;
    const {lat, lon, heading = 80} = state.site;
    origin = onGlobe(lat, lon);
    goal = {up: origin, forward: headingVector(origin, heading)};
    start = rotation.clone();
    initial = radius - world.radius;
    sunlight = sunAt(origin, world.climate.elevation ?? 26, heading-68);
    state.mode = "descent";
    state.elapsed = 0;
  }

  function launch(radius = initial + world.radius) {
    if (state.mode !== "landed") return;
    initial = radius - world.radius;
    state.mode = "ascent";
    state.elapsed = 0;
  }

  function step(dt, {right = 0, forward = 0} = {}) {
    if (state.mode === "descent") {
      const t = state.elapsed = Math.min(DESCENT_SECONDS, state.elapsed + dt);
      const h = heightAt(t, initial);
      const control = smoothstep(0, 4, h) * smoothstep(ALIGN_SECONDS, ALIGN_SECONDS+1, t);
      const response = 1 - Math.exp(-6*dt);
      bank = mix(bank, right, response) * control;
      pitch = mix(pitch, forward, response) * control;
      if (bank || pitch) {
        const metres = dt * Math.min(160, 2 + h*.14) / Math.max(1, Math.hypot(bank, pitch));
        const across = vector(goal.forward).cross(vector(goal.up)).toArray();
        const side = advance(goal.up, across, bank*metres, world.radius);
        goal = advance(side.up, goal.forward, pitch*metres, world.radius);
      }
      if (t === DESCENT_SECONDS) state.mode = "landed";
    } else if (state.mode === "ascent") {
      state.elapsed = Math.min(ASCENT_SECONDS, state.elapsed + dt);
      if (state.elapsed === ASCENT_SECONDS) state.mode = "orbit";
    }
  }

  function sample(seconds = state.elapsed) {
    if (state.mode === "orbit") return null;
    const ascending = state.mode === "ascent";
    const t = ascending ? DESCENT_SECONDS*(1-seconds/ASCENT_SECONDS) : seconds;
    const altitude = heightAt(t, initial);
    const axis = approach(goal.up, goal.forward, altitude, world.radius);
    const align = smoothstep(0, ALIGN_SECONDS, t);
    const rotation = start.clone().slerp(basis(axis.up, axis.forward), align);
    const up = zAxis.clone().applyQuaternion(rotation).toArray();
    const forward = yAxis.clone().applyQuaternion(rotation).toArray();
    const sun = orbitSun(rotation).lerp(sunlight, smoothstep(ALIGN_SECONDS,5,t)).normalize();
    const phase = ascending ? "Ascent" : !altitude ? "Touchdown" : t < ALIGN_SECONDS ? "Aligning" :
      altitude > 115000 ? "Deorbit" : altitude > 4000 && world.climate.air ? "Atmospheric entry" :
      altitude > 40 ? "Powered descent" : "Final approach";
    return {up: align === 1 ? axis.up : up, forward: align === 1 ? axis.forward : forward,
      altitude, rotation, sun, t, phase, ascending, bank, pitch, offset: distance(origin, goal.up, world.radius),
      remaining: (ascending ? ASCENT_SECONDS : DESCENT_SECONDS) - seconds};
  }

  /** Resume at an actual touchdown, retaining the selected site as the orbit destination. */
  function restoreTouchdown({up, forward}) {
    if (state.mode !== "orbit") return;
    descend();
    goal = {up, forward};
    step(DESCENT_SECONDS);
  }

  const state = {mode: "orbit", elapsed: 0, site: site ?? world.sites[0], descend, launch, step, sample, restoreTouchdown};
  return state;
}

export function orbitSun(rotation) {
  return new THREE.Vector3(-.8,.4,.49).normalize().applyQuaternion(rotation);
}

// space-craft uses standard depth. Include Three's matching logarithmic chunks for the
// engine and running lights, and keep the plume's eye in local, metre-scale coordinates.
export function flightLights(ship) {
  ship.object.traverse(node => {
    if (!node.material?.isShaderMaterial) return;
    node.material.onBeforeCompile = shader => {
      shader.vertexShader = "#include <common>\n#include <logdepthbuf_pars_vertex>\n" +
        shader.vertexShader.replace("(inverse(modelMatrix) * vec4(cameraPosition, 1.0)).xyz",
          "inverse(modelViewMatrix)[3].xyz").replace(/}\s*$/, "\n#include <logdepthbuf_vertex>\n}");
      shader.fragmentShader = "#include <logdepthbuf_pars_fragment>\n" +
        shader.fragmentShader.replace(/}\s*$/, "\n#include <logdepthbuf_fragment>\n}");
    };
  });
}

// Follow the terrain with a soft contact patch. Its small local coordinates retain
// centimetres even on the far side of the globe.
export function contactShadow(world) {
  const geometry = new THREE.PlaneGeometry(12, 12, 24, 24);
  const {position, uv} = geometry.attributes;
  const color = new THREE.BufferAttribute(new Float32Array(position.count*4), 4);
  const material = new THREE.MeshBasicMaterial({transparent: true, depthWrite: false, vertexColors: true,
    color: world.climate.air ? 0x200f11 : 0x040609, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -1});
  geometry.setAttribute("color", color);
  const mesh = new THREE.Mesh(geometry, material);
  mesh.frustumCulled = false;
  function update(frame, ground, right, forward) {
    const {altitude, sun, up} = frame;
    mesh.visible = altitude < 7;
    if (!mesh.visible) return;
    mesh.position.copy(ground);
    const away = sun.clone().projectOnPlane(vector(up)).normalize().negate();
    const p = new THREE.Vector3();
    for (let i = 0; i < position.count; i++) {
      const x = (uv.getX(i)-.5)*12, y = (uv.getY(i)-.5)*12;
      const unit = p.copy(ground).addScaledVector(right,x).addScaledVector(forward,y)
        .addScaledVector(away, altitude*1.4).normalize().toArray();
      p.multiplyScalar(world.radius + world.height(unit) + .036).sub(ground);
      position.setXYZ(i, p.x,p.y,p.z);
      const d = Math.hypot(x,y), u = p.dot(away)-altitude*1.4;
      const shade = Math.exp(-d*d/10) + .65*Math.exp(-((u-2)**2/10 + (d*d-u*u)/5));
      color.setXYZW(i, 1,1,1, Math.min(.82, shade)*smoothstep(6,4.5,d));
    }
    material.opacity = smoothstep(7,0,altitude);
    position.needsUpdate = color.needsUpdate = true;
  }
  return {mesh, update, dispose() { geometry.dispose(); material.dispose(); }};
}

function settleFeet(ship, ground, up, world) {
  // The four pad centres are on the local X and Y axes, 3.81 m from the mast.
  const pads = [], heights = [];
  for (let i = 0; i < 4; i++) {
    const angle = i*Math.PI/2;
    const point = new THREE.Vector3(Math.cos(angle)*3.81, Math.sin(angle)*3.81, 0)
      .applyQuaternion(ship.object.quaternion);
    pads.push(point);
    const dir = point.clone().add(ground).normalize().toArray();
    heights.push(world.radius + world.height(dir) - ground.length());
  }
  const slope = up.clone(), tilt = new THREE.Quaternion();
  for (let i = 0; i < 2; i++) slope.addScaledVector(pads[i], (heights[i+2]-heights[i])/(2*3.81**2));
  tilt.setFromUnitVectors(up, slope.normalize());
  ship.object.quaternion.premultiply(tilt);
  const rise = Math.max(...pads.map((p,i) => heights[i]-p.applyQuaternion(tilt).dot(up)));
  return slope.multiplyScalar(ship.size.length/2).addScaledVector(up, rise);
}

/** Reusable vehicle and chase camera. Pass a flight sample and a perspective camera.
 * Optional yaw and pitch are radians, zoom is a magnification. Add object to the scene once. */
export function createLander(world = MARS) {
  const ship = craft("lander", {seed: 136, foil: "pale", accent: 0xe94c26, legs: 4});
  for (const skin of ["aluminium", "foil", "foil-silver", "steel"]) ship.materials[skin].metalness = .36;
  flightLights(ship);
  const object = new THREE.Group(), shadow = contactShadow(world);
  const fill = world.climate.air ? new THREE.HemisphereLight(0xc9deff,0xffad7a,1.35)
    : new THREE.HemisphereLight(0xc9deff,0xd7d4d3,.74);
  object.add(ship.object, shadow.mesh, fill);

  function update(frame, camera, {yaw = 0, pitch = 0, zoom = 1} = {}) {
    const {t, altitude, rotation, ascending, bank} = frame;
    const up = vector(frame.up), forward = vector(frame.forward), right = forward.clone().cross(up);
    const ground = surfacePoint(frame.up, 0, world);
    const approach = smoothstep(2, 5.5, t);
    const high = smoothstep(1, 13, altitude);
    const center = ship.object.position;
    ship.object.quaternion.copy(rotation);
    ship.object.rotateZ(.7 + .3*smoothstep(10, 30000, altitude));
    const support = high === 1 ? up.clone().multiplyScalar(ship.size.length/2) :
      settleFeet(ship, ground, up, world).lerp(up.clone().multiplyScalar(ship.size.length/2), high);
    const bankAngle = -.16*bank;
    const tilt = (ascending ? -.41 : .57)*smoothstep(8, 2400, altitude) + frame.pitch*.11;
    ship.object.quaternion.slerp(rotation.clone().multiply(new THREE.Quaternion().setFromAxisAngle(xAxis, tilt))
      .multiply(new THREE.Quaternion().setFromAxisAngle(yAxis, bankAngle))
      .multiply(new THREE.Quaternion().setFromAxisAngle(zAxis, 1)), high);
    center.copy(ground).addScaledVector(up, altitude).add(support);
    shadow.update(frame, ground, right, forward);
    fill.position.copy(up);
    ship.update(t, {throttle: smoothstep(0, 1, altitude)*(ascending ? 1 : .94-.45*smoothstep(1000, 80000, altitude))});

    const horizon = Math.acos(world.radius/(world.radius+altitude));
    const sweep = smoothstep(0, 500, altitude)*.45 + .12 + .57*smoothstep(500, 42000, altitude);
    const down = clamp(horizon+.088+.17*high + pitch, -.43, 1.42);
    const aim = rotation.clone().multiply(new THREE.Quaternion().setFromAxisAngle(zAxis, (yaw-sweep)*approach))
      .multiply(new THREE.Quaternion().setFromAxisAngle(xAxis, (Math.PI/2-down)*approach));
    const portrait = Math.max(1, .88/camera.aspect);
    const boom = (18 + high*5)*portrait / zoom * Math.exp(4.8*(1-approach));
    camera.position.copy(center).addScaledVector(zAxis.clone().applyQuaternion(aim), boom);
    // Return to the exact map pose, even after looking around or zooming.
    camera.position.lerp(up.clone().multiplyScalar(world.radius+altitude), 1-smoothstep(0, 2, t));
    camera.quaternion.copy(aim);
    if (altitude < 300) {
      const foot = camera.position.clone().normalize().toArray();
      const floor = world.radius + world.height(foot) + 1.15;
      if (camera.position.length() < floor) {
        camera.position.setLength(floor);
        camera.up.copy(up);
        camera.lookAt(center);
      }
    }
    object.visible = approach > .01;
    ship.object.visible = true;
  }

  /** Keep a parked lander's lighting local to the rover. Hide it if it obstructs the camera. */
  function parkedView(camera, roverPosition) {
    fill.position.copy(roverPosition).normalize();
    const sight = new THREE.Line3(camera.position,roverPosition);
    const center = ship.object.position;
    const near = sight.closestPointToPoint(center,true,new THREE.Vector3());
    ship.object.visible = shadow.mesh.visible = near.distanceTo(center) > 4.5;
  }
  function dispose() {
    ship.dispose();
    shadow.dispose();
    fill.dispose();
    object.removeFromParent();
  }
  return {object, update, parkedView, dispose};
}
