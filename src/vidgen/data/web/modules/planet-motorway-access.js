import {roadBatch} from "./planet-motorway-mesh.js";
import {signedMesh} from "./planet-motorway-signs.js";
import {ACCESS,LAMP,RAIL} from "./planet-motorway-material.js";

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
          panel(x,.43,x,.74,steel,RAIL);
          panel(x,.74,x+.13*k,.74,paint);
          if (bridge) panel(x,1.05,x,1.17,steel,RAIL);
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

// Local coordinates run along the parking row, out from the road, then up.
const charcoal = 0x21343a, wood = 0xbd7141, cream = 0xffecd0, mint = 0x22edaa;

function charger({box,quad},{along:z,outward:x}) {
  box(z,x,.12,1.52,1.13,.24,curb);
  box(z,x,1.34,1,.58,2.26,paint);
  box(z,x-.32,1.49,.83,.12,1.98,charcoal);
  box(z,x-.41,2.34,.7,.06,.07,mint,LAMP);
  box(z,x-.41,1.21,.52,.06,.31,0x16888b,LAMP);
  box(z,x-.41,.85,.27,.06,.06,cream,LAMP);
  function bolt(a,b,c,d) {
    quad(...[a,b,c,d].map(([dx,y]) => [z+dx,x-.42,y]),mint,LAMP);
  }
  bolt([.05,2.19],[-.17,2.19],[.05,1.82],[.25,1.82]);
  bolt([.13,1.97],[-.23,1.97],[.09,1.51],[.01,1.82]);
  // Loop the lead back up to its socket on the side of the pedestal.
  const cable = [[.47,2.08],[.73,1.94],[.79,.7],[.69,.42],[.52,.57],[.48,1.31]];
  for (let i = 1; i < cable.length; i++) {
    const [a,b] = cable[i-1], [c,d] = cable[i];
    quad([z+a,x-.1,b],[z+c,x-.1,d],[z+c+.062,x-.1,d-.03],[z+a+.062,x-.1,b-.03],charcoal);
  }
}

function parasol({box,quad},z,x,fabric) {
  box(z,x,1.57,.075,.075,2.83,steel);
  for (let i = 0; i < 12; i++) {
    const edge = (n,r,h) => [z+r*Math.cos(n*Math.PI/6),x+r*Math.sin(n*Math.PI/6),h];
    const color = i%2 ? cream : fabric;
    quad(edge(i,.04,3),edge(i+1,.04,3),edge(i+1,1.62,2.47),edge(i,1.62,2.47),color);
    quad(edge(i,1.62,2.47),edge(i+1,1.62,2.47),edge(i+1,1.62,2.33),edge(i,1.62,2.33),color);
  }
  box(z,x,3,.13,.13,.14,wood);
}

function terrace(parts,fabric) {
  const {box} = parts;
  for (const k of both) {
    const z = 8*k;
    parasol(parts,z,15.46,fabric);
    for (const d of [z,3.65*k]) {
      box(d,15.46,.54,.21,.21,.79,charcoal);
      box(d,15.46,.96,1.24,1.41,.11,wood);
      for (const side of both) {
        box(d+side*.93,15.46,.66,.48,1.41,.1,wood);
        for (const end of both) box(d+side*.93,15.46+end*.5,.38,.13,.14,.47,charcoal);
      }
      box(d+.3,15.2,1.11,.14,.14,.2,cream);
      box(d-.29,15.83,1.11,.14,.14,.2,cream);
    }
    for (const d of [z,3.65*k]) {
      box(d,13.28,.47,3.25,.78,.65,charcoal);
      box(d,13.28,.9,3.12,.67,.42,0x397349);
      for (let i = -4; i <= 4; i++) box(d+i*.33,13.22,1.13,.2,.33,i%2 ? .13 : .26,i%2 ? fabric : amber);
    }
    box(k*1.6,12.8,.44,.17,.17,.88,charcoal);
    box(k*1.6,12.8,.83,.19,.19,.16,cream,LAMP);
  }
}

function counter({box},label) {
  box(0,20.8,.61,9,.98,1.05,wood);
  box(0,20.8,1.18,9.24,1.18,.13,charcoal);
  box(0,20.29,1.04,8.9,.09,.05,amber,LAMP);
  label(0,23.68,2.63,4.1,1.32,"menu");
  for (const k of both) {
    const z = k*1.51;
    // Aprons, caps and rolled sleeves behind the bar.
    const skin = k > 0 ? 0xbd754b : 0xf1b987;
    box(z,21.68,1.29,.52,.34,.74,cream);
    box(z,21.49,1.34,.33,.07,.41,0x175249);
    box(z,21.63,1.82,.32,.29,.37,skin);
    box(z,21.6,2.03,.37,.41,.14,charcoal);
    for (const arm of both) {
      box(z+.3*arm,21.53,1.49,.13,.31,.24,cream);
      box(z+.3*arm,21.27,1.34,.12,.4,.14,skin);
      box(z+.079*arm,21.47,1.84,.036,.04,.045,charcoal);
    }
    for (const x of [1,2,3]) {
      box(3.65*k,23.52,x,2.7,.61,.11,wood);
      for (let i = -3; i <= 3; i++)
        box((3.65+i*.34)*k,23.52,x+.24,.17,.22,.4,i%2 ? 0x9b4327 : 0x20665c);
    }
    box(k*3.46,20.66,1.55,1.19,.86,.61,beam);
    box(k*3.46,20.2,1.61,1,.13,.22,steel);
    for (const d of [1,1.34,1.68]) box(k*d,20.44,1.36,.18,.18,.24,cream);
  }
}

// Enclose the forecourt and counter on worlds without breathable air.
function habitat({box}) {
  box(0,12.8,2.7,23,.5,5.4,steel);
  box(0,15,5.36,24,5.3,.32,beam);
  for (const side of both) {
    box(side*11,18.5,2.7,1,11.6,5.4,steel);
    box(side*1.1,12.48,1.86,2.12,.2,3.42,beam);
    box(side*1.1,12.35,2.5,1.37,.08,.67,0x65bade,LAMP);
    for (const z of [4.6,7,9.4]) {
      box(side*z,12.48,2.31,2.08,.21,1.46,charcoal);
      box(side*z,12.34,2.31,1.75,.09,1.1,0xffba63,LAMP);
    }
  }
}

function cafe(parts,detail,stop,label,enclosed) {
  const {box} = parts;
  const fabric = [0xd44532,0x137f7b,0xe66f24,0x9c3056][Math.floor(stop.s/1000)%4];
  box(0,21,.04,23,17,.24,0xccbbae);
  box(0,26.7,2.28,22,5.6,4.4,wood);
  box(0,21.2,4.37,23,9,1.7,charcoal);
  box(0,23,5.36,24,13,.32,fabric);
  box(0,22.96,5.55,24.25,13.38,.13,charcoal);
  box(0,16.72,3.62,22.7,.13,.11,cream,LAMP);
  for (const side of both) {
    box(side*10.35,21.34,1.86,1.3,5.41,3.58,wood);
    box(side*7.38,18.67,1.86,4.62,.14,3.23,0xeaa759,LAMP);
  }
  if (enclosed) habitat(parts);
  if (detail) return;
  label(0,enclosed ? 12.47 : 16.62,4.43,11,1.4,"cafe",stop.name);
  box(0,23.81,1.86,10,.16,3.4,0xe9a560,LAMP);
  for (const side of both) {
    for (const d of [5,7.41,9.71]) box(d*side,18.5,1.89,.18,.47,3.52,charcoal);
    box(side*7.39,18.47,2.81,4.64,.38,.11,charcoal);
    box(side*7.39,18.41,.38,4.69,.61,.47,wood);
    for (let i = 0; i < 10; i++) box(side*(5.44+i*.55),16.67,4.39,.23,.23,1.51,wood);
    for (const d of [1,3,6,9]) {
      box(side*d,17.54,3.17,.037,.04,.78,charcoal);
      box(side*d,17.54,2.8,.43,.43,.23,fabric);
      box(side*d,17.54,2.65,.31,.31,.14,cream,LAMP);
    }
  }
  counter(parts,label);
  if (!enclosed) terrace(parts,fabric);
}

function service(road,junction,batch,detail,direction,faces) {
  const {stop,height} = junction;
  const axis = junction.parking(direction).offset;
  const point = (along,out,h) => {
    const s = stop.s+direction*along;
    return [s,axis+direction*out,height-road.profile(s).height+h];
  };
  const parts = batch.local(point), {box,quad} = parts;
  function label(z,x,y,w,h,kind,name) {
    const l = z+w/2, r = z-w/2, b = y-h/2, t = y+h/2;
    faces.push({data:{kind,name},points:[point(l,x,b),point(r,x,b),point(r,x,t),point(l,x,t)]});
  }
  function rectangle(a,b,left,right,h,color,mode) {
    while (a < b) {
      const end = Math.min(a+6,b);
      quad([a,left,h],[end,left,h],[end,right,h],[a,right,h],color,mode);
      a = end;
    }
  }
  rectangle(-75,75,-17,47,0,asphalt,ACCESS);
  for (const side of both) {
    const x = side < 0 ? -17 : 47;
    for (let d = -72; d <= 72; d += 6) {
      box(d,x,-.24,6,.62,.87,curb);
    }
  }
  if (stop.cafe) cafe(parts,detail,stop,label,road.enclosedCafe);
  if (detail > 1) return;
  if (stop.charge) {
    for (const pedestal of junction.chargers) charger(parts,pedestal);
    rectangle(-7.88,7.88,3.18,7.8,.012,0x246260,ACCESS);
  }
  for (const side of both) {
    const start = side < 0 ? -15 : 8;
    rectangle(-57,57,start,start+.13,.02,paint);
    for (let i = -19; i <= 19; i++) {
      if (side > 0 && abs(i) < 4) continue;
      rectangle(3*i-.06,3*i+.06,start,start+5.7,.02,paint);
    }
    for (const d of [-59,-22,22,59]) {
      const x = side < 0 ? -16 : 15;
      box(d,x,4,.19,.19,8,beam);
      box(d,x,8,.52,4.1,.24,beam);
      box(d,x,7.83,.46,3.9,.14,paint,LAMP);
    }
  }
  rectangle(-8,8,3,3.18,.025,paint);
  rectangle(-8,8,7.8,8,.025,paint);
  for (const k of both) rectangle(k*8,k*8+.16,3,8,.025,paint);
}

/** One local mesh per interchange and detail level. */
export function junctionMesh(road,junction,detail,material) {
  const batch = roadBatch(road,junction.stop.s,material), faces = [];
  if (junction.town) bridge(road,junction,batch,detail);
  for (const direction of both) {
    if (!junction.town) service(road,junction,batch,detail,direction,faces);
    for (const leg of both) ribbon(road,batch,junction.slip(direction,leg),detail,direction,false);
  }
  return signedMesh(batch,faces);
}
