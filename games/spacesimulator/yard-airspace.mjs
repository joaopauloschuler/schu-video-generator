import * as THREE from 'three';
import { texture } from 'vidgen/space-fittings';
import { motorwayFor } from 'vidgen/planet-motorway';
import { createPlanetView } from 'vidgen/planet-network-view';
import { EARTH } from '../../src/vidgen/data/web/modules/planet-earth.js';
import { createSettlements } from './mars-explorer-settlements.mjs';
import { bounds } from './yard-spatial.mjs';
import { setFlightSurface } from './yard-launch.mjs';
import { flightGeography } from './yard-geography.mjs';
import { EARTH_DIRECTION, EARTH_RADIUS_RATIO } from './yard-solar.mjs';
import { ION_MU } from './yard-earth.mjs';

export function groundShadow() {
  const shade = texture(96,96,ctx => {
    const ring = ctx.createRadialGradient(48,48,5,48,48,48);
    ring.addColorStop(0,'#091224c4');
    ring.addColorStop(1,'#09122400');
    ctx.fillStyle = ring;
    ctx.fillRect(0,0,96,96);
  });
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1,1).rotateX(-Math.PI/2),
    new THREE.MeshBasicMaterial({map:shade,transparent:true,depthWrite:false}));
  let blueprint, box;
  const size = new THREE.Vector3(), heading = new THREE.Vector3(), q = new THREE.Quaternion();
  function align(f) {
    if (blueprint!==f.blueprint) {
      blueprint = f.blueprint;
      box = bounds(blueprint);
      box.getSize(size);
      shadow.scale.set(size.x*1.3,1,size.z*1.3);
    }
    box.getCenter(shadow.position).applyQuaternion(q.fromArray(f.quaternion));
    heading.set(0,0,1).applyQuaternion(q);
    shadow.rotation.y = Math.atan2(heading.x,heading.z);
  }
  function update(clearance,f) {
    shadow.visible = clearance<38;
    if (!shadow.visible) return;
    if (f) align(f);
    shadow.position.y = .08-clearance;
    shadow.material.opacity = 1-THREE.MathUtils.smoothstep(clearance,1,38);
  }
  function dispose() {
    shadow.geometry.dispose();
    shadow.material.dispose();
    shade.dispose();
  }
  return {object:shadow,update,dispose};
}

/** Load the same player towns and permanent infrastructure as Planet Explorer. */
export function flightEarth(storage) {
  return createSettlements(EARTH,storage,motorwayFor(EARTH)).world;
}

/** Place the flight's local metre frame and camera on one Earth throughout ascent and return. */
export function flightPlanet(renderer,local,storage) {
  const world = flightEarth(storage);
  const geography = flightGeography(world);
  const planet = createPlanetView(renderer,world);
  // Docking trials give positions relative to a freely falling station.
  const stationRadius = world.radius/EARTH_RADIUS_RATIO;
  const stationRate = Math.sqrt(ION_MU/stationRadius**3);
  const station = new THREE.Quaternion().setFromUnitVectors(EARTH_DIRECTION,new THREE.Vector3(0,-1,0));
  const previous = new THREE.Vector3(), offset = new THREE.Vector3();
  function update(f,camera,replay) {
    if (!f.site && f.environment==='orbit') {
      geography.pose([0,stationRadius-world.radius,-world.radius*stationRate*f.elapsed],local);
      local.quaternion.multiply(station);
      local.position.add(offset.fromArray(f.position).applyQuaternion(local.quaternion));
    } else geography.pose(f.position,local);
    camera.position.applyQuaternion(local.quaternion).add(local.position);
    camera.quaternion.premultiply(local.quaternion);
    camera.updateMatrixWorld();
    const settle = replay || previous.distanceToSquared(camera.position)>5000**2;
    previous.copy(camera.position);
    planet.update(camera,{seconds:f.elapsed,solarSeconds:f.elapsed,settle});
    if (f.sun?.eclipse) planet.air.light.sun.intensity = 0;
  }
  return {world,geography,object:planet.object,update,dispose:planet.dispose};
}

/** Give Shipyard's physics and shadow the same terrain heights as the camera. */
export function airspace(renderer,initial,local,storage) {
  const planet = flightPlanet(renderer,local,storage);
  const {world,geography} = planet;
  const shadow = groundShadow();
  local.add(shadow.object);
  setFlightSurface(initial,(f,x,z) => f.position[1]>world.relief+1000 ? 0 : geography.floor(f,x,z));

  function update(f,camera,replay) {
    shadow.update(f.environment==='air' ? f.position[1]-geography.floor(f) : Infinity,f);
    planet.update(f,camera,replay);
  }
  function dispose() {
    setFlightSurface(initial,null);
    shadow.dispose();
    planet.dispose();
  }
  return {...planet,update,dispose};
}
