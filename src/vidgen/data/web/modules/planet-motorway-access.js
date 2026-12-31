import {roadBatch} from "./planet-motorway-mesh.js";
import {ACCESS,LAMP} from "./planet-motorway-material.js";

const both = [-1,1], paint = 0xeaece4, asphalt = 0x50535a, curb = 0x979b9b;
const steel = 0xb4c9cf, beam = 0x364f5a, amber = 0xffab17;
const {abs,max,hypot} = Math;

// Build sections perpendicular to the tangent. The longitudinal station scale
// changes with the lateral distance around a bend.
function ribbon(road,batch,points,detail,side,link) {
  const {quad,box} = batch, near = detail === 0;
  let previous;
  points.forEach((p,i) => {
    if (detail && i%3 && i+1 < points.length) return;
    const a = points[i-1] ?? p, b = points[i+1] ?? p;
    const frame = road.sample(p.s), rate = 1-frame.curve*p.x;
    const dx = b.x-a.x, ds = (b.s-a.s)*rate, length = hypot(dx,ds);
    const w = link ? 5.9 : 3.28;
    const normal = link ? 1 : side*Math.sign(points[1].s-points[0].s);
    const across = -normal*dx/(length*rate), out = normal*ds/length;
    const offset = p.x*side, lift = p.height-frame.height;
    const height = lift+(link ? .006 : .019);
    const at = (x,h = 0) => [p.s+x*across,link ? p.x+x*out : side*max(12.8,offset+side*x*out),height+h];
    if (previous) {
      const panel = (x,y,u,v,color,mode) => quad(previous(x,y),at(x,y),at(u,v),previous(u,v),color,mode);
      panel(-w,0,w,0,asphalt,ACCESS);
      for (const k of both) panel(k*w,0,k*w,link ? -1.15 : -.68,curb);
      if (link && abs(offset) <= 53) {
        panel(-w,-1.15,w,-1.15,beam);
        for (const k of both) {
          panel(k*4.8,-1.15,k*4.8,-1.78,beam);
          panel(k*5.85,-.27,k*5.85,-.56,beam);
        }
      }
      // Join the two shoulders with a striped, tapered island before the rails resume.
      if (!link && offset > 15 && offset < 20) {
        const base = [p.s,side*12.82,.009], before = [a.s,side*12.82,.009];
        quad(before,base,at(-2.42,-.01),previous(-2.42,-.01),asphalt,ACCESS);
        const tip = at(-2.6,.021), foot = [a.s,side*12.87,.04];
        quad(foot,tip,[tip[0]+.57,tip[1],tip[2]],[foot[0]+.57,foot[1],foot[2]],paint);
      }
      if (detail < 2) {
        const stripe = x => panel(x-.09,.014,x+.09,.014,paint);
        if (link && i%4 === 1) stripe(0);
        for (const k of both) {
          const bridge = link && abs(offset) <= 60;
          const outer = offset > (k > 0 ? 11 : 20);
          const rail = link ? bridge || offset > 170 : outer && i < points.length-34;
          if (link ? bridge || offset > 137 : offset > (k > 0 ? 11 : 15) && i < points.length-9) stripe(k*(w-.91));
          if (!rail) continue;
          const x = k*(w-.24);
          panel(x,.43,x,.74,steel);
          panel(x,.74,x+.13*k,.74,paint);
          if (bridge) panel(x,1.05,x,1.17,steel);
          const [s,d,h] = at(x);
          if (near) box(s,d,h+.31,.14,.14,bridge ? 1.65 : 1.04,beam);
          if (i%6 === 0) {
            box(s,d,h+.43,.17,.17,1.24,paint);
            box(s,d,h+.92,.19,.19,.28,beam);
            box(s,d,h+.93,.21,.2,.12,amber,LAMP);
          }
        }
      }
    }
    previous = at;
  });
}

function bridge(road,junction,batch,detail) {
  const {stop,height,link} = junction, {box} = batch;
  const points = [];
  for (let z = -73; z <= 475; z += 4) points.push(link(z));
  ribbon(road,batch,points,detail,stop.side,true);
  const y = height-road.profile(stop.s).height;
  for (const side of both) {
    const x = side*19.5;
    box(stop.s,x,y-2,12.2,2.3,.84,curb);
    for (const k of both) {
      box(stop.s+k*3.85,x,y/2-1,1.38,1.88,y-.4,curb);
      box(stop.s+k*3.85,x,y-2.63,1.74,2.05,.67,beam);
    }
  }
  if (detail) return;
  for (let z = -47; z < 454; z += 48) {
    if (z > 57 && z < 174) continue;
    const p = link(z), side = z%96 < 12 ? 1 : -1;
    const s = p.s+side*5.86, h = p.height-road.profile(s).height;
    box(s,p.x,h+3.57,.15,.15,7.38,beam);
    box(s-side*1.1,p.x,h+7.2,2.36,.3,.2,beam);
    box(s-side*1.7,p.x,h+7.09,1,.29,.095,paint,LAMP);
  }
}

function service(road,junction,batch,detail,direction) {
  const {box,quad} = batch, {stop,height} = junction;
  const axis = junction.parking(direction).offset;
  const point = (along,out,h) => {
    const s = stop.s+direction*along;
    return [s,axis+direction*out,height-road.profile(s).height+h];
  };
  function rectangle(a,b,left,right,h,color,mode) {
    while (a < b) {
      const end = Math.min(a+6,b);
      quad(point(a,left,h),point(end,left,h),point(end,right,h),point(a,right,h),color,mode);
      a = end;
    }
  }
  rectangle(-75,75,-17,47,0,asphalt,ACCESS);
  for (const side of both) {
    const x = side < 0 ? -17 : 47;
    for (let d = -72; d <= 72; d += 6) {
      const [s,u,y] = point(d,x,-.24);
      box(s,u,y,6,.62,.87,curb);
    }
  }
  if (detail > 1) return;
  for (const side of both) {
    const start = side < 0 ? -15 : 8;
    rectangle(-57,57,start,start+.13,.02,paint);
    for (let i = -19; i <= 19; i++) {
      if (side > 0 && abs(i) < 4) continue;
      rectangle(3*i-.06,3*i+.06,start,start+5.7,.02,paint);
    }
    for (const d of [-59,-22,22,59]) {
      const [s,u,y] = point(d,side < 0 ? -16 : 15,0);
      box(s,u,y+4,.19,.19,8,beam);
      box(s,u,y+8,.52,4.1,.24,beam);
      box(s,u,y+7.83,.46,3.9,.14,paint,LAMP);
    }
  }
  rectangle(-8,8,3,3.18,.025,paint);
  rectangle(-8,8,7.8,8,.025,paint);
  for (const k of both) rectangle(k*8,k*8+.16,3,8,.025,paint);
}

/** One local mesh per interchange and detail level. */
export function junctionMesh(road,junction,detail,material) {
  const batch = roadBatch(road,junction.stop.s,material);
  if (junction.town) bridge(road,junction,batch,detail);
  for (const direction of both) {
    if (!junction.town) service(road,junction,batch,detail,direction);
    for (const leg of both) ribbon(road,batch,junction.slip(direction,leg),detail,direction,false);
  }
  return batch.mesh();
}
