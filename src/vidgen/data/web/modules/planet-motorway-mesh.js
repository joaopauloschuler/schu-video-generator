// Coordinates are [station, offset right, lift above deck], all in metres.
import * as THREE from "three";
import {advance} from "./planet-surface.js";
import {PAVEMENT,LINING,LAMP,MERGE,ACCESS,SIGN,RAIL} from "./planet-motorway-material.js";
import {addSigns} from "./planet-motorway-signs.js";

const sides = [-1,1], steel = 0xa8b9bf, concrete = 0xb3b0a7, dark = 0x37444b, ivory = 0xe8ece4;
const amber = 0xff880f, red = 0xef3921;

/** Batch quads and extruded cross sections into one mesh. Station sets the local origin.
 * A motorwayMaterial reads the road and tint attributes. Plain panels use mode zero. */
export function roadBatch(road,station,material) {
  const frames = new Map(), rgb = new THREE.Color();
  const vertices = [], coords = [], colors = [], indices = [];
  const phase = Math.floor(station/480)*480;
  function frame(s) {
    if (frames.has(s)) return frames.get(s);
    const p = road.sample(s);
    if (s !== p.s) p.up = advance(p.up,p.forward,s-p.s,road.radius+p.height).up;
    p.center = new THREE.Vector3(...p.up).multiplyScalar(road.radius+p.height);
    p.inside = 0;
    if (p.structure === "tunnel" && s < road.length) {
      const bore = road.section(s);
      p.inside = Math.min(s-bore.start,bore.end-s);
    }
    frames.set(s,p);
    return p;
  }
  const origin = frame(station).center;
  function vertex([s,x,y],mode,r = rgb.r,g = rgb.g) {
    const {center,right,up,inside,height} = frame(s);
    y -= x*x/(2*(road.radius+height));
    vertices.push(center.x-origin.x+x*right[0]+y*up[0],center.y-origin.y+x*right[1]+y*up[1],
      center.z-origin.z+x*right[2]+y*up[2]);
    coords.push(x,y,s-phase,inside);
    colors.push(r,g,rgb.b,mode);
  }
  function quad(a,b,c,d,color,mode = 0) {
    const i = vertices.length/3;
    rgb.setHex(color);
    vertex(a,mode);
    vertex(b,mode);
    vertex(c,mode);
    vertex(d,mode);
    indices.push(i,i+1,i+2,i,i+2,i+3);
  }
  // Sign faces use two tint channels as texture coordinates.
  function sign(a,b,c,d,left,bottom,right,top) {
    const i = vertices.length/3;
    vertex(a,SIGN,left,bottom);
    vertex(b,SIGN,right,bottom);
    vertex(c,SIGN,right,top);
    vertex(d,SIGN,left,top);
    indices.push(i,i+1,i+2,i,i+2,i+3);
  }
  function mesh() {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position",new THREE.Float32BufferAttribute(vertices,3));
    g.setAttribute("road",new THREE.Float32BufferAttribute(coords,4));
    g.setAttribute("tint",new THREE.Float32BufferAttribute(colors,4));
    g.setIndex(indices);
    const object = new THREE.Mesh(g,material);
    object.position.copy(origin);
    return object;
  }
  // Keep horizontal foundations level when the motorway itself is on a grade.
  function local(point) {
    return primitives((a,b,c,d,color,mode) => quad(point(...a),point(...b),point(...c),point(...d),color,mode));
  }
  return {...primitives(quad),local,sign,mesh};
}

function primitives(quad) {
  function strip(start,end,profile,color,mode = 0) {
    let [x,y] = profile[0];
    for (let i = 1; i < profile.length; i++) {
      const [u,v] = profile[i];
      quad([start,x,y],[end,x,y],[end,u,v],[start,u,v],color,mode);
      x = u;
      y = v;
    }
  }
  function box(s,x,y,length,width,height,color,mode = 0) {
    const a = s-length/2, b = s+length/2, l = x-width/2, r = x+width/2, t = y+height/2, h = y-height/2;
    strip(a,b,[[l,h],[l,t],[r,t],[r,h],[l,h]],color,mode);
    for (const z of [a,b]) quad([z,l,h],[z,r,h],[z,r,t],[z,l,t],color,mode);
  }
  return {quad,strip,box};
}

function railing({strip,box},a,b,side,barrier,near,bridge) {
  const x = side*barrier;
  const beam = near ? [[x,.42],[x-side*.08,.49],[x,.58],[x-side*.08,.67],[x,.75],[x+side*.12,.75]]
    : [[x,.42],[x,.75]];
  strip(a,b,beam,steel,RAIL);
  if (bridge) strip(a,b,[[x+side*.1,1.07],[x+side*.1,1.16],[x+side*.2,1.16]],ivory);
  for (let s = Math.ceil(a/4)*4; s < b; s += 4) {
    if (near) box(s,x+side*.12,bridge ? .56 : .36,.12,.12,bridge ? 1.12 : .72,dark);
    if (s%24 === 0) {
      box(s,x+side*.105,.53,.17,.17,1.06,ivory);
      box(s,x+side*.105,.92,.18,.18,.3,0x172331);
      box(s,x+side*.105,.93,.2,.115,.12,amber,LAMP);
    }
  }
}

function pier({box,quad},road,s) {
  const drop = road.profile(s).height-road.footing(s);
  box(s,0,-3.1,4.6,24,1.8,concrete);
  for (const k of sides) {
    box(s,k*6,-drop/2-2,3.7,3.8,drop,concrete);
    box(s,k*6,-drop/2-2,3.78,1.3,drop,0x848783);
    for (const z of [s-1.8,s+1.8])
      quad([z,k*4,-4],[z,k*12,-4],[z,k*7.9,-10],[z,k*4,-10],concrete);
  }
}

// Two pylons support the longest spans. Each stay joins two deck frames directly.
function pylon({quad,box},s) {
  for (const k of sides) {
    const x = k*15.5;
    box(s,x,22,4,2.8,52,ivory);
    box(s,x-k*1.42,25,1.65,.12,42,0x477686);
    box(s,x,48.3,1.2,1.2,.6,red,LAMP);
    box(s,x,-1.35,6,5.6,2.6,concrete);
    for (const sign of sides) for (let i = 0; i < 6; i++) {
      const y = 24+i*4, z = s+sign*(16+i*11);
      const base = k*14.07;
      quad([s,x-.12,y],[z,base-.12,.35],[z,base+.12,.35],[s,x+.12,y],0xe6b75e);
      quad([s,x,y-.25],[z,base,.1],[z,base,.6],[s,x,y+.25],0xe6b75e);
      box(z,base,.51,1.7,.7,1.02,concrete);
    }
  }
  box(s,0,19,3,31,2,ivory);
  box(s,0,42,3,31,1.6,ivory);
  box(s,0,18,3.1,29,.33,0x477686);
}

function bridgeSpan(batch,road,span,a,b) {
  const {start,end} = span, length = end-start;
  batch.strip(a,b,[[-14.6,-.96],[-8,-2.55],[8,-2.55],[14.6,-.96]],0x697779);
  const bays = Math.round(length/60);
  const stayed = length >= 550;
  for (let i = Math.max(1,Math.floor((a-start)*bays/length)); i < bays; i++) {
    const s = start+length*i/bays;
    if (s >= b) break;
    if (s < a) continue;
    const separation = Math.min(i,bays-i)-Math.round(bays/3);
    if (stayed && Math.abs(separation) === 1) continue;
    pier(batch,road,s);
    if (stayed && !separation) pylon(batch,s);
  }
}

const arch = [[1.05,0],[1.05,3.6]];
for (let i = 1; i <= 12; i++) {
  const angle = Math.PI*i/12;
  arch.push([7.6-6.55*Math.cos(angle),3.6+5.66*Math.sin(angle)]);
}
arch.push([14.15,0]);

function portal({quad,strip,box},s,sign) {
  const back = s+sign*21;
  for (const k of sides) {
    const rim = arch.map(([x,y]) => [s,k*x,y]);
    const trim = arch.map(([x,y]) => [s,k*(7.6+(x-7.6)*1.083),y*1.063]);
    const edge = trim.map(([,x,y],i) => [s,i < 2 ? 0 : i >= arch.length-2 ? k*17 : x,
      i === 0 || i === arch.length-1 ? 0 : 11.5]);
    for (let i = 1; i < rim.length; i++) {
      quad(rim[i-1],rim[i],trim[i],trim[i-1],ivory);
      quad(trim[i-1],trim[i],edge[i],edge[i-1],0x738081);
    }
    strip(s,back,[[k*17,-1],[k*17,11.5],[0,11.5]],concrete);
    box(s,k*16,5.6,1,1.2,11.8,concrete);
    box(s-.57*sign,k*16,1.5,.2,.68,3,0xdd952a);
    for (let i = 0; i < 4; i++) box(s-.69*sign,k*16,.3+.73*i,.1,.7,.32,0x20212a);
  }
  box(s,0,11.55,1.2,34.8,.53,ivory);
}

function tunnel({strip,box},a,b,detail) {
  for (const k of sides) {
    strip(a,b,arch.map(([x,y]) => [x*k,y]),concrete,LINING);
    if (detail > 1) continue;
    for (const x of [1.36,13.64]) {
      strip(a,b,[[k*(x-.42),0],[k*(x-.42),.24],[k*(x+.42),.24],[k*(x+.42),0]],concrete);
    }
    for (let s = Math.ceil(a/12)*12; s < b; s += 12) {
      for (const x of [4.8,10.4]) {
        box(s,k*x,8.48,3.35,.49,.22,dark);
        box(s,k*x,8.32,3.1,.34,.12,0xffce80,LAMP);
      }
      for (const x of [1.08,14.12]) box(s,k*x,.55,.45,.09,.16,amber,LAMP);
      if (s%96 === 0) {
        box(s,k*14.08,1.55,1.75,.27,2.4,dark);
        box(s,k*13.89,1.55,1.52,.18,2.18,red);
        box(s,k*13.78,1.94,1.1,.07,.58,0x171c27);
        box(s,k*13.86,2.91,1.3,.24,.15,ivory,LAMP);
      }
    }
  }
}

// Continue the pavement into a turning apron beyond each signed route end.
function terminal({strip,box},s,direction) {
  const end = s+32*direction;
  strip(s,end,[[-17,-.6],[-17,0],[17,0],[17,-.6]],0x50535a,ACCESS);
  box(end,0,-.18,.55,34,.84,concrete);
  for (const k of sides) {
    strip(s,end,[[k*16.5,-.4],[k*16.5,.21],[k*17,.21],[k*17,-.4]],concrete);
    box(s+direction*1.5,k*6.25,.015,.32,7.5,.025,ivory);
  }
  for (let x = -15; x <= 15; x += 3) {
    box(end-direction*3,x,.02,5.64,.15,.025,ivory);
    box(end,x,.53,.16,.16,1.06,dark);
    box(end,x,.96,.18,.18,.16,amber,LAMP);
  }
}

/** Build one local mesh. Detail 0 includes the rail posts, 1 keeps reflectors, 2 the silhouette. */
export function roadChunk(road,start,end,detail,material,gaps,signs = []) {
  const batch = roadBatch(road,start,material), {strip} = batch;
  if (!start && road.stops[0]?.kind === "terminal") terminal(batch,0,-1);
  if (end === road.length && road.stops.at(-1)?.kind === "terminal") terminal(batch,end,1);
  const cuts = [start,end], step = [4,12,30][detail];
  const local = gaps.filter(g => start < g.end && end > g.start);
  for (let s = start+step; s < end; s += step) cuts.push(s);
  const spans = [];
  for (let span = road.section(start); ; span = road.section(span.end)) {
    spans.push(span);
    if (span.end >= end || span.end === road.length) break;
  }
  for (const span of [...spans,...local]) {
    if (span.start > start && span.start < end) cuts.push(span.start);
    if (span.end > start && span.end < end) cuts.push(span.end);
    if (span.kind !== "tunnel") continue;
    if (span.start >= start && span.start < end) portal(batch,span.start,1);
    if (span.end > start && span.end <= end) portal(batch,span.end,-1);
  }
  cuts.sort((a,b) => a-b);
  let span = spans[0];
  for (let i = 1; i < cuts.length; i++) {
    const a = cuts[i-1], b = cuts[i];
    if (a === b) continue;
    if (a >= span.end) span = road.section(a);
    const bridge = span.kind === "viaduct";
    const openings = local.filter(g => a >= g.start && a < g.end);
    for (const side of sides) {
      const x = side*14.6, gap = openings.find(g => g.side === side);
      strip(a,b,[[0,0],[x,0]],0x50535a,gap?.merge ? MERGE : PAVEMENT);
      strip(a,b,[[x,0],[x,-.96]],concrete);
      if (detail === 2 || span.kind === "tunnel") continue;
      strip(a,b,[[side*.64,0],[side*.4,.36],[side*.29,.96],[0,.96]],concrete);
      for (let s = Math.ceil(a/24)*24; s < b; s += 24) {
        batch.box(s,side*.36,.79,.15,.12,.28,dark);
        batch.box(s,side*.36,.8,.16,.1,.12,ivory,LAMP);
      }
      if (!gap)
        railing(batch,a,b,side,road.lanes.barrier,detail === 0,bridge);
    }
    if (bridge) bridgeSpan(batch,road,span,a,b);
    if (span.kind === "tunnel") tunnel(batch,a,b,detail);
  }
  if (detail < 2 && signs.length) return addSigns(batch,road.lanes,signs,detail);
  return batch.mesh();
}
