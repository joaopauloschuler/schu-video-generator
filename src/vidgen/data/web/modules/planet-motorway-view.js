import * as THREE from "three";
import {settledWorld} from "./planet-settlements.js";
import {groundAt} from "./planet-surface.js";
import {mix,ramp,noise} from "./planet-noise.js";
import {hubMesh} from "./planet-network-hub-mesh.js";
import {junctionMesh} from "./planet-motorway-access.js";
import {roadChunk} from "./planet-motorway-mesh.js";
import {motorwayMaterial} from "./planet-motorway-material.js";
import {motorwayFleet} from "./planet-motorway-fleet.js";
import {motorwaySigns} from "./planet-motorway-signs.js";

function verge(world,up,d,out,reclaimed) {
  const x = up[0]*world.radius, y = up[1]*world.radius, z = up[2]*world.radius;
  const wash = noise(x,y,z,8,world.seed), grit = noise(x,y,z,1.4,world.seed+1);
  const gravel = reclaimed ? 1 : ramp(24,15,d+4*wash+2*grit)*ramp(5,1,Math.abs(out.aboveDeck));
  const shade = .89+.29*wash+.43*grit;
  out.r = mix(out.r,.215*shade,gravel);
  out.g = mix(out.g,.184*shade,gravel);
  out.b = mix(out.b,.144*shade,gravel);
  out.rock = mix(out.rock,.84,gravel);
  out.grass *= 1-gravel;
  out.forest *= 1-gravel;
  out.ice *= 1-gravel;
  out.sand *= 1-gravel;
}

/** Wrap the terrain before createPlanet(). Query road.sample() for deck height and
 * world.height() for the valley under a viaduct or the hill above a tunnel. */
export function motorwayWorld(world,road,towns = road?.towns,network) {
  const hit = {}, sample = {};
  function grade(up,route,raw,out) {
    const {s,offset,distance,height} = hit;
    let ground = route.terrain(s,offset,raw,distance,out);
    if (out) {
      out.roadOffset = offset;
      out.aboveDeck = ground-height;
      out.onRoute = Number(s > 0 && s < route.length);
      // Reclaim embankments and service islands. Leave water beneath spans intact.
      const wet = out.depth > 0;
      if (world.liquid && (!route.edge || ground > raw)) {
        out.depth = 0;
        out.river = false;
      }
      if (!out.depth && world.id === "earth" && (wet || distance < 30)) verge(world,up,distance,out,wet);
      if (distance < 19 || !out.onRoute && distance < 44 || out.graded) {
        out.graded = true;
        out.grass = out.forest = 0;
      } else if (distance < 27) out.forest = 0;
    }
    if (network && route.edge && (s < 1500 || s > route.length-1500)) {
      const id = s < 1500 ? route.edge.a : route.edge.b;
      ground = network.hub(network.graph.byId.get(id)).foundation(up,ground,out);
      if (out) out.aboveDeck = ground-height;
    }
    return ground;
  }
  function adjust(up,raw,out) {
    let ground = raw;
    if (network?.project(up,hit)) ground = grade(up,hit.road,raw,out);
    // The A7 crosses above the Paris–Rome tunnel. Keep its roadbed and shader mask.
    if (road?.project(up,undefined,hit) && hit.distance < 1750) ground = grade(up,road,ground,out);
    return ground;
  }
  const height = up => adjust(up,world.height(up));
  function surface(up,out = {}) {
    world.surface(up,out);
    out.roadOffset = out.aboveDeck = out.onRoute = 0;
    if (!world.settlements) out.graded = false;
    out.height = adjust(up,out.height,out);
    return out;
  }
  const depth = world.liquid ? up => surface(up,sample).depth : world.depth;
  const graded = {...world,motorway:road,network,graph:network?.graph,height,surface,depth,
    isLiquid:up => depth(up) > 0,
    floor:up => height(up)-depth(up),
    ground:(up,reach = 1) => groundAt(up,reach,world.radius,surface(up),height),
    get sites() { return world.sites; },
  };
  return towns?.length ? settledWorld(graded,towns) : graded;
}

const range = 9300, chunk = 240;
const nightSky = new THREE.Color(0xbed7ff), nightGround = new THREE.Color(0x586b87);

// Match the road shader's twilight fade on the car, buildings and aprons.
// The atmosphere resets this hemisphere light before each draw.
function lightDrive(sky,sun) {
  const minimum = 1.65*ramp(.14,-.1,sky.position.dot(sun));
  if (sky.intensity >= minimum) return;
  const share = 1-sky.intensity/minimum;
  sky.color.lerp(nightSky,share);
  sky.groundColor.lerp(nightGround,share);
  sky.intensity = minimum;
}

/** Stream the regional road, worldwide network or both. Each gap
 * {start,end,side} omits an outer rail (+1 right, −1 left). Pass {traffic,trafficRoad}
 * to update for moving vehicles and driving:true for night lighting after air.update. */
export function createMotorwayView(road,{air,gaps = [],network} = {}) {
  const object = new THREE.Group(), eye = new THREE.Vector3(), center = new THREE.Vector3();
  const source = road ?? network, material = motorwayMaterial(source,air);
  const cache = new Map(), plans = new WeakMap();
  const cacheLimit = network ? 160 : 108;
  let fleet, activeRoad, built, bytes = 0;
  function position(route,s) {
    const p = route.sample(s);
    return center.fromArray(p.up).multiplyScalar(route.radius+p.height);
  }
  // Regional routes bend too much to cull with great-circle station alone.
  const blocks = [], stride = 24*chunk;
  for (let start = 0; road && start < road.length; start += stride) {
    const end = Math.min(road.length,start+stride);
    blocks.push({start,end,center:position(road,(start+end)/2).clone()});
  }
  function show(key,build) {
    let mesh = cache.get(key);
    if (mesh) cache.delete(key);
    else {
      mesh = build();
      mesh.name = key;
      const {index,attributes} = mesh.geometry;
      mesh.userData.bytes = Object.values(attributes).reduce((sum,a) => sum+a.array.byteLength,index.array.byteLength);
      bytes += mesh.userData.bytes;
      built++;
    }
    object.add(mesh);
    cache.set(key,mesh);
  }
  function stream(route,first,last,step,trim) {
    let plan = plans.get(route);
    if (!plan) {
      const openings = route.junctions.flatMap(j => j.gaps);
      plan = {gaps:route === road ? gaps.concat(openings) : openings};
      plans.set(route,plan);
    }
    const prefix = route === road ? "" : route.id+"/";
    for (let s = first; s < last; s += step) {
      const start = Math.max(s,trim), end = Math.min(s+step,route.length-trim);
      if (end <= start) continue;
      const d = position(route,(start+end)/2).distanceToSquared(eye);
      if (d > range**2) continue;
      const detail = d < (330+step/2)**2 ? 0 : d < 1550**2 ? 1 : 2;
      show(prefix+"motorway/"+start+"/"+detail,() => {
        let signs;
        if (detail < 2) {
          plan.signs ??= motorwaySigns(route,plan.gaps);
          signs = plan.signs.filter(sign => sign.s >= start && sign.s < end);
        }
        return roadChunk(route,start,end,detail,material,plan.gaps,signs);
      });
    }
    for (const junction of route.junctions) {
      const s = junction.stop.s;
      if (s < first || s >= last) continue;
      const d = position(route,s).distanceToSquared(eye);
      if (d > range**2) continue;
      const detail = d < 1150**2 ? 0 : d < 1550**2 ? 1 : 2;
      show(prefix+"junction/"+s+"/"+detail,() => junctionMesh(route,junction,detail,material));
    }
  }
  function streamNetwork() {
    const up = center.copy(eye).normalize().toArray(), hubs = new Set();
    const step = chunk*2, pad = range+step+100;
    for (const edge of network.nearby(up,pad)) {
      const s = network.station(edge,up);
      const first = Math.max(0,Math.floor((s-pad)/step)*step);
      stream(network.edgeRoad(edge),first,Math.min(edge.length,s+pad),step,network.trim);
      if (s < pad) hubs.add(edge.a);
      if (edge.length-s < pad) hubs.add(edge.b);
    }
    for (const id of hubs) {
      const hub = network.hub(network.graph.byId.get(id));
      const d = position(hub,0).distanceToSquared(eye);
      if (d > range**2) continue;
      const detail = d < 1000**2 ? 0 : d < 2000**2 ? 1 : 2;
      show("hub/"+id+"/"+detail,() => hubMesh(hub,detail,material));
    }
  }
  function update(camera,{sun = air?.sun,traffic,trafficRoad = road,driving = false} = {}) {
    camera.getWorldPosition(eye);
    if (driving && air) lightDrive(air.light.sky,sun);
    if (sun) material.uniforms.uSun.value.copy(sun);
    else material.uniforms.uSun.value.copy(eye).normalize();
    built = 0;
    object.clear();
    for (const block of blocks) {
      if (block.center.distanceToSquared(eye) <= (range+stride/2)**2)
        stream(road,block.start,block.end,chunk,0);
    }
    if (network && Math.abs(eye.length()-source.radius) < range+network.relief) streamNetwork();
    for (const [key,mesh] of cache) {
      if (cache.size <= cacheLimit && bytes <= 32*1024**2 || mesh.parent === object) break;
      mesh.geometry.dispose();
      bytes -= mesh.userData.bytes;
      cache.delete(key);
    }
    const visible = object.children.length;
    if (traffic?.cars?.length) {
      if (activeRoad !== trafficRoad) {
        fleet?.dispose();
        fleet = motorwayFleet(trafficRoad,material,air);
        activeRoad = trafficRoad;
      }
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
