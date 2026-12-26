import * as THREE from '../../src/vidgen/data/three/three.core.js';
import { frameCamera } from './yard-spatial.mjs';
import { PITCH } from './yard-blueprint.mjs';
import { resolveHatch, REACH, evaDistance } from './yard-flight.mjs';
import { route } from './universe-hull.mjs';
import { hullOf, repairTime, shipStatus } from './universe-voyage.mjs';

export function roomLabel(room) {
  return room.name+' · D'+room.deck+' / '+room.id;
}

export function accessible(v,to) {
  return !!route(hullOf(v),v.player.room,to,{closed:new Set(v.closed)}).length;
}

export function exitPlan(v,preferred) {
  const hull=hullOf(v), f=v.flight;
  const exit=resolveHatch(f,preferred);
  if (!exit || accessible(v,exit.id)) return exit;
  return hull.hatches.find(h => f.health[h.id]>0 && accessible(v,h.id)) ?? exit;
}

export function duty(v,c) {
  const hull=hullOf(v), room=hull.byId.get(c.room), target=hull.byId.get(c.target);
  const job={patrol:'Patrol',helm:'Helm',station:'Post',repair:'Repair'}[c.job];
  const walking=c.room!==c.target || c.next;
  if (c.job==='repair' && c.work>0) {
    return 'Repairing '+target.name+' · '+Math.floor(c.work/repairTime(c)*100)+'%';
  }
  if (walking && v.closed.length && c.job!=='repair' &&
      !route(hull,room.id,c.target,{closed:new Set(v.closed)}).length) return job+' · Blocked by seal';
  if (walking) return job+' → '+target.name;
  if (c.job==='helm' && shipStatus(v).navigator===c.id) return 'Helm · Crossings '+(c.id==='sol'?20:10)+'% faster';
  return job;
}

// A guided approach uses empty grid cells around the hull, within tether
// length. The Shipyard suit can still enter service bays of buried blocks.
const axes=[[0,1,0],[1,0,0],[-1,0,0],[0,-1,0],[0,0,1],[0,0,-1]];
const distance=(a,b)=>Math.hypot(...a.map((n,i) => n-b[i]));
export function approachPath(v,id) {
  const f=v.flight, {position,hatch,tetherM}=f.eva;
  const hull=hullOf(v), target=hull.byId.get(id).center;
  if (evaDistance(f,id)<=REACH) return [];
  const occupied=new Set(hull.rooms.map(r=>r.center.join()));
  const adjacent=point=>axes.map(d=>point.map((n,i)=>n+d[i]*PITCH));
  const origin=position.map(n=>Math.round(n/PITCH)*PITCH);
  const within=point=>!occupied.has(point.join()) && distance(point,hatch)<tetherM;
  const goals=new Map(adjacent(target).filter(within).map(n=>[n.join(),null]));
  // A surrounded bay (such as Solstice's hold) may only expose its corners.
  // Follow a clear diagonal to reach a panel between the adjacent modules.
  if (!goals.size) {
    for (const x of [1,-1]) for (const y of [1,-1]) for (const z of [1,-1]) {
      const point=target.map((n,i)=>n+[x,y,z][i]*PITCH);
      if (!within(point)) continue;
      goals.set(point.join(),target.map((n,i)=>n+[x,y,z][i]*(REACH-.08)/Math.sqrt(3)));
    }
  }
  if (goals.size && within(origin)) {
    const seen=new Set([origin.join()]);
    const queue=[{point:origin}];
    // Bound search even for the longest custom designs and sealed cavities.
    for (const node of queue) {
      if (goals.has(node.point.join())) {
        const corner=goals.get(node.point.join());
        const path=corner?[corner]:[];
        for (let n=node;n;n=n.parent) path.unshift(n.point);
        return path;
      }
      if (seen.size>4096) break;
      for (const point of adjacent(node.point)) {
        const key=point.join();
        if (seen.has(key) || !within(point)) continue;
        seen.add(key);
        queue.push({point,parent:node});
      }
    }
  }
  // Fall back to a straight service run, stopping outside the block centre.
  const scale=(REACH-.23)/distance(target,position);
  return [target.map((n,i) => n+(position[i]-n)*scale)];
}

export function suitInput(input,yaw,position,path) {
  const {right=0,forward=0,up=0}=input;
  if (input.reel) return {reel:true};
  if (right || forward || up) {
    path.length=0;
    const x=Math.cos(yaw), z=Math.sin(yaw);
    return {right:x*right-z*forward,forward:x*forward+z*right,up};
  }
  while (path.length && distance(path[0],position)<.032) path.shift();
  if (!path.length) return {};
  const gap=distance(path[0],position);
  const [dx,dy,dz]=path[0].map((n,i)=>(n-position[i])/gap);
  return {right:dx,up:dy,forward:-dz};
}

// Frame the suit and the selected block instead of fitting the entire vessel.
export function frameSuit(camera,f,target,yaw,pitch,zoom,width,height,top,bottom) {
  const back=new THREE.Vector3(Math.sin(yaw)*Math.cos(pitch),Math.sin(pitch),Math.cos(yaw)*Math.cos(pitch));
  const center=new THREE.Vector3(), size=new THREE.Vector3(2.35,2.42,2.35);
  const suit=new THREE.Box3().setFromCenterAndSize(center.fromArray(f.eva.position),size);
  const module=new THREE.Box3().setFromCenterAndSize(center.fromArray(target),size);
  const tall=Math.max(height-top-bottom,height*.27);
  camera.fov=THREE.MathUtils.clamp(52*height/width,52,79);
  camera.aspect=width/tall;
  camera.zoom=height/tall;
  frameCamera(camera,center,suit,back,[suit,module]);
  camera.position.sub(center).multiplyScalar(zoom).add(center);
  const attitude=new THREE.Quaternion(...f.quaternion);
  camera.position.applyQuaternion(attitude);
  camera.quaternion.premultiply(attitude);
  camera.zoom=1;
  camera.setViewOffset(width,height,0,(bottom-top)/2,width,height);
  camera.updateMatrixWorld();
}
