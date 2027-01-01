// One local draw call for the rotary, its approaches and the city feeder.
import {lanes} from "./planet-motorway.js";
import {ramp} from "./planet-noise.js";
import {roadBatch} from "./planet-motorway-mesh.js";
import {ACCESS,LAMP} from "./planet-motorway-material.js";
import {signedMesh} from "./planet-motorway-signs.js";

const {sin,cos,PI,ceil} = Math;
const asphalt = 0x4a5059, white = 0xf1f0df, amber = 0xffb943, concrete = 0xbebcaf;
const slate = 0x314351, metal = 0x9baeb4, lawn = 0x587338, both = [-1,1];
const polar = (angle,r,h) => [r*cos(angle),r*sin(angle),h];

function light({box},s,x,side,h = 0) {
  box(s,x,h+3.9,.18,.18,8.85,slate);
  box(s,x,h+.42,.36,.36,1.54,metal);
  box(s,x-side*1.52,h+8.35,.4,3.4,.22,slate);
  box(s,x-side*2.41,h+8.18,.38,1.58,.12,white,LAMP);
}

function board(batch,faces,map,z,x,side,data) {
  const round = data.kind === "limit", w = round ? 2 : 11.8, h = round ? 2 : 3.95;
  const y = round ? 2 : 6.15, {box} = batch.local(map);
  const post = round ? x : x+(data.kind === "exit" ? -7.3 : 7.3*side);
  box(z,post,y/2,.34,.31,y+1.39,metal);
  if (!round) {
    box(z,post,y+1.23,.47,.43,3.9,slate);
    box(z,(post+x)/2,y+.42,.39,7.74,.4,slate);
    box(z,x,y+h/2,.4,w,h,slate);
    box(z-side*.46,x,y+h,.74,w,.14,metal);
    box(z-side*.65,x,y+h-.09,.18,w-.55,.05,white,LAMP);
  }
  const at = (dx,dy) => map(z-side*.22,x+side*dx,y+dy);
  faces.push({data,round,points:[at(-w/2,0),at(w/2,0),at(w/2,h),at(-w/2,h)]});
}

function signs(batch,faces,{ring,node,town},arm) {
  const {map,edge,angle,delta,name,number} = arm;
  // On the circle the right axis points outwards. Cantilever from the
  // inner verge so even the closest pair of exits has a clear merge.
  const bearing = angle+delta+.095;
  const tangent = (z,x,h) => [x*cos(bearing)+z*sin(bearing),x*sin(bearing)-z*cos(bearing),h];
  const feeder = town?.airport ? "City · Airport · Spaceport" : "City · Spaceport";
  board(batch,faces,tangent,0,ring,1,{kind:"exit",name:name ?? feeder,number});
  board(batch,faces,map,535,edge ? -arm.lane : -3,-1,{kind:"roundabout",name:node.name,distance:300});
  board(batch,faces,map,248,edge ? -15 : -7.7,-1,{kind:"limit",limit:35});
  if (edge) {
    board(batch,faces,map,418,-15,-1,{kind:"limit",limit:90});
    board(batch,faces,map,418,15,1,{kind:"limit",limit:130});
    board(batch,faces,map,502,arm.lane,1,{kind:"confirm",name,route:number,distance:edge.length});
  } else {
    board(batch,faces,map,815,3,1,{kind:"through",name:node.name});
  }
}

function approach(batch,arm,detail) {
  const {map,edge,lane,start,end,bend,lift} = arm;
  const w = edge ? 14.6 : 6.5, count = ceil((end-start)/(detail === 2 ? 38 : 8));
  const local = batch.local((z,x,h) => map(z,x,lift(z)+h));
  const halfLane = lanes.laneWidth/2, divider = lane-halfLane;
  const inner = z => divider-lanes.laneWidth*ramp(304,432,z);
  for (let i = 0; i < count; i++) {
    const a = start+(end-start)*i/count, b = start+(end-start)*(i+1)/count;
    local.strip(a,b,[[-w,0],[w,0]],asphalt,ACCESS);
    for (const side of both) {
      local.strip(a,b,[[w*side,-.65],[w*side,.15],[(w-.32)*side,.15]],concrete);
      if (detail === 2) continue;
      const stripe = (x,y,color) => local.quad([a,x-.1,.014],[b,y-.1,.014],
        [b,y+.1,.014],[a,x+.1,.014],color);
      const outside = side*(edge ? lane+halfLane : 5.25);
      stripe(outside,outside,white);
      if (edge) {
        stripe(side*inner(a),side*inner(b),white);
        if (a > 432 && i%2) stripe(side*divider,side*divider,white);
        if (a < 408) {
          local.quad([a,side*1,.014],[a+4,side*(inner(a)-.21),.014],
            [a+4.7,side*(inner(a)-.21),.014],[a+.7,side*1,.014],white);
        }
      } else if (side === 1 && i%2) stripe(0,0,amber);
    }
    if (edge && detail < 2) local.strip(a,b,[[-.6,0],[-.33,.94],[.33,.94],[.6,0]],concrete);
    if (!detail && i%6 === 2) {
      const side = i%12 < 6 ? 1 : -1;
      light(local,a,side*(w+.26),side);
    }
  }

  for (const side of both) {
    const n = detail === 2 ? 7 : 20;
    const arc = batch.local((t,x,h) => bend(t,side,x,h+.009*t));
    const half = t => edge ? 4.7 : lane+(4.7-lane)*ramp(0,.43,t);
    for (let i = 0; i < n; i++) {
      const a = i/n, b = (i+1)/n;
      arc.quad([a,-half(a),0],[a,half(a),0],[b,half(b),0],[b,-half(b),0],asphalt,ACCESS);
      if (detail === 2 || a > .53) continue;
      for (const k of both) {
        const x = k*halfLane;
        arc.strip(a,b,[[x-.1,.017],[x+.1,.017]],white);
      }
    }
    if (detail < 2 && side < 0) {
      for (let i = -2; i <= 2; i++) {
        const x = i*.72;
        arc.quad([.16,x-.31,.02],[.16,x+.31,.02],[.19,x+.025,.02],[.19,x-.025,.02],white);
      }
    }
  }
}

function garden(batch,{ring,arms},detail) {
  const radial = batch.local(polar), count = [240,144,80][detail];
  for (let i = 0; i < count; i++) {
    const a = 2*PI*i/count, b = 2*PI*(i+1)/count;
    const band = (profile,color,mode) => radial.strip(a,b,profile,color,mode);
    band([[ring-6,0],[ring+6,0],[ring+6,-.67]],asphalt,ACCESS);
    band([[ring-6,-.42],[ring-6,.22],[ring-7.4,.22]],concrete);
    band([[ring-7.4,.2],[ring-21,1],[ring-100,1],[39,1]],lawn);
    band([[39,1],[39,1.8],[36,1.8],[36,1]],concrete);
    band([[36,1.15],[0,1.15]],0x338f93);
    if (detail === 2) continue;
    band([[ring-4.4,.019],[ring-4.1,.019]],white);
    const merge = arms.some(arm => cos((a+b)/2-arm.angle) > cos(arm.delta));
    if (!merge) band([[ring+4.1,.018],[ring+4.35,.018]],white);
    band([[ring-10,.47],[ring-13,.71]],i%20 < 10 ? 0xe99139 : 0xac4940);
    band([[ring-30,1.05],[ring-37,1.05]],0xd7c89e);
    if (i%12 === 0) light(batch.local((z,x,h) => polar(a+z/ring,x,h)),0,ring-7,-1);
    if (detail || i%3) continue;
    const r = i%2 ? ring-24 : ring-44, height = 8+3*cos(i);
    const [z,x] = polar(a,r);
    batch.box(z,x,2.5,.62,.62,4,0x633d22);
    for (let j = 0; j < 7; j++) {
      const at = (k,w,h) => [z+w*cos(k*2*PI/7),x+w*sin(k*2*PI/7),h];
      batch.quad(at(j,3.55,3.5),at(j+1,3.55,3.5),at(j+1,.32,height+4),at(j,.32,height+4),
        j%2 ? 0x28603c : 0x3c7440);
    }
  }
  // Four stainless arches lift an illuminated crown above the reflecting pool.
  for (let j = 0; j < 4; j++) {
    const a = j*PI/2;
    const arch = batch.local((t,x,h) => {
      const r = 26*cos(t)+x;
      return [r*cos(a)-h*sin(a),r*sin(a)+h*cos(a),1+44*sin(t)];
    });
    for (let i = 0; i < 16; i++) {
      const u = PI*i/32, v = PI*(i+1)/32;
      arch.strip(u,v,[[-1,-1],[1,-1],[1,1],[-1,1],[-1,-1]],metal);
      arch.strip(u,v,[[1.02,-.25],[1.02,.25]],amber,LAMP);
    }
  }
  batch.box(0,0,46,4,4,4,amber,LAMP);
}

/** Detail 0 for driving, 1 for approaches, 2 for the aerial silhouette.
 * Dispose mesh.geometry when evicted to free the shared sign atlas too. */
export function hubMesh(hub,detail,material) {
  const batch = roadBatch(hub,0,material), faces = [];
  garden(batch,hub,detail);
  for (const arm of hub.arms) {
    approach(batch,arm,detail);
    if (detail < 2) signs(batch,faces,hub,arm);
  }
  return signedMesh(batch,faces);
}
