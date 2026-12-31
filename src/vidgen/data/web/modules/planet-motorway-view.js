import * as THREE from "three";
import {settledWorld} from "./planet-settlements.js";
import {groundAt} from "./planet-surface.js";
import {mix,ramp,noise} from "./planet-noise.js";
import {junctionMesh} from "./planet-motorway-access.js";
import {roadChunk} from "./planet-motorway-mesh.js";
import {motorwayMaterial} from "./planet-motorway-material.js";
import {motorwayFleet} from "./planet-motorway-fleet.js";
import {motorwaySigns} from "./planet-motorway-signs.js";

function verge(world,up,d,out) {
  const [x,y,z] = up, r = world.radius;
  const stand = noise(x*r,y*r,z*r,86,world.seed);
  const rock = ramp(10,19,d)*ramp(24,15,d)*ramp(4,1,Math.abs(out.aboveDeck));
  const meadow = ramp(740,60,d);
  const shade = .88-.32*stand+.22*noise(x*r,y*r,z*r,14,world.seed);
  out.r = mix(out.r,(.094+.17*rock)*shade,meadow);
  out.g = mix(out.g,(.153+.07*rock)*shade,meadow);
  out.b = mix(out.b,(.047+.17*rock)*shade,meadow);
  out.forest = mix(out.forest,ramp(-.49,.53,stand)*.86,meadow);
  out.grass = mix(out.grass,.78,meadow);
  out.ice *= 1-meadow;
  out.rock = mix(out.rock,rock,meadow);
}

/** Wrap the terrain before createPlanet(). Query road.sample() for deck height and
 * world.height() for the valley under a viaduct or the hill above a tunnel. */
export function motorwayWorld(world,road,towns = road.towns) {
  const hit = {};
  const project = up => road.project(up,undefined,hit) && hit.distance < 1750;
  function height(up) {
    if (!project(up)) return world.height(up);
    return road.terrain(hit.s,hit.offset,hit.distance < 48 ? 0 : world.height(up),hit.distance);
  }
  function surface(up,out = {}) {
    world.surface(up,out);
    out.roadOffset = out.aboveDeck = out.onRoute = 0;
    if (!world.settlements) out.graded = false;
    if (!project(up)) return out;
    const {s,offset,distance} = hit;
    out.height = road.terrain(s,offset,out.height,distance,out);
    out.roadOffset = offset;
    out.aboveDeck = out.height-hit.height;
    out.onRoute = Number(s > 0 && s < road.length);
    if (world.liquid) {
      out.depth = 0;
      if (out.river) out.river = false;
    }
    if (world.id === "earth" && distance < 740) verge(world,up,distance,out);
    if (distance < 19 || !out.onRoute && distance < 44 || out.graded) {
      out.graded = true;
      out.grass = out.forest = 0;
    } else if (distance < 27) out.forest = 0;
    return out;
  }
  const depth = up => project(up) ? 0 : world.depth(up);
  const graded = {...world,motorway:road,height,surface,depth,isLiquid:up => depth(up) > 0,
    floor:up => height(up)-depth(up),
    ground:(up,reach = 1) => groundAt(up,reach,world.radius,surface(up),height),
    get sites() { return world.sites; },
  };
  return towns?.length ? settledWorld(graded,towns) : graded;
}

const chunk = 240, cacheLimit = 108;

/** Add object to the untransformed planet scene and update after aiming the camera.
 * Each gap {start,end,side} omits the outer rail on one side (+1 right, −1 left).
 * Pass {traffic} to update for moving vehicles. */
export function createMotorwayView(road,{air,gaps = []} = {}) {
  const object = new THREE.Group(), eye = new THREE.Vector3();
  const material = motorwayMaterial(road,air);
  const cache = new Map(), sections = [];
  gaps = gaps.concat(road.junctions.flatMap(j => j.gaps));
  const signs = motorwaySigns(road,gaps);
  let next = 0;
  for (let start = 0; start < road.length; start += chunk) {
    const end = Math.min(road.length,start+chunk), p = road.sample((start+end)/2);
    const first = next;
    while (next < signs.length && signs[next].s < end) next++;
    sections.push({start,end,signs:signs.slice(first,next),
      center:new THREE.Vector3(...p.up).multiplyScalar(road.radius+p.height)});
  }

  for (const junction of road.junctions) {
    const start = junction.stop.s, p = road.sample(start);
    sections.push({start,junction,center:new THREE.Vector3(...p.up).multiplyScalar(road.radius+p.height)});
  }

  let fleet;
  function update(camera,{sun = air?.sun,traffic} = {}) {
    camera.getWorldPosition(eye);
    if (sun) material.uniforms.uSun.value.copy(sun);
    else material.uniforms.uSun.value.copy(eye).normalize();
    let built = 0;
    object.clear();
    for (const {start,end,center,junction,signs} of sections) {
      const d = center.distanceToSquared(eye);
      if (d > 9300**2) continue;
      const detail = d < (junction ? 1150 : 450)**2 ? 0 : d < 1550**2 ? 1 : 2;
      const key = junction ? "junction/"+start+"/"+detail : start+detail;
      let mesh = cache.get(key);
      if (!mesh) {
        mesh = junction ? junctionMesh(road,junction,detail,material)
          : roadChunk(road,start,end,detail,material,gaps,signs);
        mesh.name = junction ? key : "motorway/"+start+"/"+detail;
        built++;
      } else cache.delete(key);
      cache.set(key,mesh);
      object.add(mesh);
    }
    for (const [key,mesh] of cache) {
      if (cache.size <= cacheLimit) break;
      mesh.geometry.dispose();
      cache.delete(key);
    }
    const visible = object.children.length;
    if (traffic?.cars?.length) {
      fleet ??= motorwayFleet(road,material);
      fleet.update(eye,traffic.cars);
      object.add(fleet.object);
    }
    return {visible,cached:cache.size,built};
  }
  function dispose() {
    object.removeFromParent();
    object.clear();
    for (const mesh of cache.values()) mesh.geometry.dispose();
    fleet?.dispose();
    material.dispose();
    cache.clear();
  }
  return {object,material,update,dispose};
}
