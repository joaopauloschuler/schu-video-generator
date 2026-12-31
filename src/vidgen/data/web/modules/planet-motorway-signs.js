// All offsets and distances on a board are in the approaching driver's frame.
import {texture} from "vidgen/space-fittings";
import {LAMP} from "./planet-motorway-material.js";

const steel = 0x9eb0b5, frame = 0x475968, concrete = 0xc2beb4;
const green = "#00633c", blue = "#004695", white = "#ffffff", black = "#07101a";

/** Survey both carriageways once. Distances end at the start of the slip road. */
export function motorwaySigns(road,gaps = road.junctions.flatMap(j => j.gaps)) {
  const signs = [];
  for (const direction of [-1,1]) {
    const end = direction > 0 ? road.length : 0;
    const destination = road.stops.find(stop => stop.s === end && stop.kind === "terminal")?.name;
    const route = road.number ?? road.name;
    const entry = span => direction > 0 ? span.start : span.end;
    const clear = s => s > 1 && s < road.length-1 &&
      !["tunnel","viaduct"].includes(road.profile(s).structure) &&
      !gaps.some(g => g.side === direction && s >= g.start-1 && s <= g.end+1) &&
      !road.junctions.some(j => s > j.exitS(1) && s < j.exitS(-1));
    function add(s,kind,data) {
      if (s > 0 && s < road.length) signs.push({s,direction,route,destination,kind,...data});
    }
    for (const j of road.junctions) {
      const {name,number,kind,cafe,charge} = j.stop;
      const advance = clear(j.exitS(direction)-500*direction) ? 500 : 400;
      for (const distance of [1000,advance,0]) {
        const s = j.exitS(direction)-distance*direction;
        if (clear(s)) add(s,kind,{name,number,cafe,charge,distance});
      }
    }
    for (const span of road.structures) {
      const {name,kind,start,end} = span;
      if (kind !== "viaduct" && kind !== "tunnel") continue;
      const boundary = entry(span), length = Math.round(end-start);
      if (kind === "tunnel") {
        add(boundary-1.1*direction,kind,{name,length});
      } else {
        const lead = direction*(boundary-road.showcase);
        const s = lead > 100 && lead < 400 ? road.showcase+direction*26 : boundary-85*direction;
        if (clear(s)) add(s,kind,{name,length});
      }
    }
    for (const zone of road.limits) {
      const at = entry(zone), approach = road.profile(at-direction).structure;
      const portal = road.profile(at+direction).structure === "tunnel";
      const shift = at === 0 || at === road.length ? 100 : portal ? -1.1 : approach === "tunnel" ? 5 : 0;
      const s = at+direction*shift;
      if (!gaps.some(g => g.side === direction && s >= g.start && s <= g.end))
        add(s,"limit",{limit:zone.limit,portal});
    }
    if (destination) {
      for (const s of [road.length-end+35*direction,...road.junctions.map(j => j.stop.s+direction*970)]) {
        if (clear(s)) add(s,"confirm",{name:destination,distance:Math.abs(end-s)});
      }
    }
  }
  return signs.sort((a,b) => a.s-b.s);
}

function label(c,text,x,y,width,size,color = white) {
  c.fillStyle = color;
  c.font = "bold "+size+"px Arial, sans-serif";
  c.textAlign = "center";
  c.textBaseline = "middle";
  c.fillText(text,x,y+size*.045,width);
}

function plate(c,x,y,w,h,r,color,border = 0) {
  c.beginPath();
  c.roundRect(x,y,w,h,r);
  c.fillStyle = color;
  c.fill();
  if (border) {
    c.strokeStyle = white;
    c.lineWidth = border;
    c.stroke();
  }
}

function arrow(c,x,y,angle) {
  c.save();
  c.translate(x,y);
  c.rotate(angle);
  c.fillStyle = white;
  c.fill(new Path2D("M-6 28V-7L-21 4V-9L0-30L21-9V4L6-7V28Z"));
  c.restore();
}

function symbol(c,x,kind) {
  plate(c,x-24,79,48,48,4,white);
  c.save();
  c.translate(x,103);
  c.fillStyle = black;
  if (kind === "cafe") {
    c.fill(new Path2D("M-18-10H8V-7H17Q24 6 7 7Q4 12-5 12Q-18 12-18-10M8-3V3Q15 3 14-3Z"));
    c.fillRect(-19,13,35,4);
    c.fillRect(-11,-19,3,7);
    c.fillRect(-3,-19,3,7);
  } else if (kind === "charge") {
    c.fill(new Path2D("M-5-19H8L1-5H13L-6 20L-2 4H-14Z"));
  } else if (kind === "tunnel") {
    c.fill(new Path2D("M-20 16V-6Q0-32 20-6V16H11V0A11 11 0 0 0-11 0V16Z"));
  } else if (kind === "viaduct") {
    c.fillRect(-21,-10,42,6);
    for (const u of [-13,7]) c.fillRect(u,-4,6,17);
  } else label(c,"P",0,0,36,44,blue);
  c.restore();
}

// Faces use a common 384 × 144 drawing grid, including the retroreflective rim.
function paint(c,{kind,route,destination,name,number,distance,length,limit,cafe,charge}) {
  if (kind === "cafe") {
    plate(c,0,0,384,144,0,"#142731");
    label(c,"Café "+name,192,73,367,101,"#ffe0a6");
    return;
  }
  if (kind === "menu") {
    plate(c,0,0,384,144,0,"#10252b");
    label(c,"ESPRESSO    •    LATTE",192,43,350,36);
    label(c,"Fresh croissants",192,102,346,39,"#ffc381");
    return;
  }
  if (kind === "limit") {
    plate(c,1,1,142,142,71,white);
    plate(c,3,3,138,138,69,"#df0014");
    plate(c,21,21,102,102,51,white);
    label(c,limit,72,72,94,64,black);
    return;
  }
  const service = kind === "service", landmark = kind === "viaduct" || kind === "tunnel";
  plate(c,0,0,384,144,7,black);
  plate(c,6,6,372,132,8,service || landmark ? blue : green,5);
  label(c,name ?? destination ?? route ?? "",192,43,342,63);
  if (kind === "roundabout") {
    c.fillStyle = white;
    c.fill(new Path2D("M95 80A23 23 0 1 0 107 115L115 120L116 99L96 109L102 112A15 15 0 1 1 95 89Z"));
    label(c,distance+" m",237,102,176,48);
  } else if (kind === "through" || kind === "confirm") {
    if (route) {
      const x = kind === "through" ? 192 : 65;
      plate(c,x-38,79,76,48,10,"#cf101a",3);
      label(c,route,x,103,66,43);
    }
    if (kind === "through") arrow(c,64,103,0);
    else label(c,Math.round(distance/1000)+" km",207,103,168,46);
    arrow(c,320,103,0);
  } else if (landmark) {
    symbol(c,72,kind);
    label(c,length+" m",227,103,213,49);
  } else {
    if (service) {
      symbol(c,45,"parking");
      if (cafe) symbol(c,100,"cafe");
      if (charge) symbol(c,155,"charge");
    } else if (number != null) {
      plate(c,23,79,114,48,8,black,3);
      label(c,number,100,103,55,43);
      c.fill(new Path2D("M35 121V86H42V105L56 91L51 86H69V104L64 99L42 121Z"));
    }
    if (distance) label(c,distance+" m",service ? 241 : 219,103,service ? 110 : 147,44);
    arrow(c,335,103,Math.PI/4);
  }
}

function gantry({box,quad},s,side,post,detail) {
  for (const x of [0,post]) {
    box(s,x,.72,.86,.58,1.6,concrete);
    box(s,x,4.92,.54,.39,7.12,steel);
    if (!detail) {
      box(s-.28*side,x,4.68,.04,.15,6.22,frame);
      box(s,x,1.55,.64,.51,.16,frame);
    }
  }
  for (const y of [6.4,8.45]) box(s,8.9*side,y,.42,18.3,.23,steel);
  if (detail) return;
  for (let i = 0; i < 14; i++) {
    const x = side*i*1.28, y = i%2 ? 8.45 : 6.4, h = 14.85-y;
    quad([s,x,y],[s,x+.14*side,y],[s,x+1.42*side,h],[s,x+1.28*side,h],steel);
  }
}

/** Add a chunk's supports and faces to the same draw call as the road.
 * Paint one small texture on first sight and release it with the chunk. */
export function addSigns(batch,lanes,signs,detail) {
  const faces = [], {box} = batch;
  for (const sign of signs) {
    const {s,direction:side,kind} = sign, post = side*(lanes.barrier+.67);
    function face(x,y,w,h,data) {
      const round = data.kind === "limit", d = s-side*(round ? .08 : .42);
      const point = (dx,dy) => [d,(x+dx)*side,y+dy];
      faces.push({data,round,points:[point(0,0),point(w,0),point(w,h),point(0,h)]});
      if (round) return;
      box(d+.18*side,side*(x+w/2),y+h/2,.32,w,h,frame);
      if (data.kind === "tunnel") {
        box(s+.42*side,side*(x+w/2),y+.75,1.18,w-.2,1.14,steel);
      }
      if (!detail) for (const k of [.24,.76]) {
        box(d-.22*side,side*(x+k*w),y+h+.06,.81,.12,.13,steel);
        box(d-.54*side,side*(x+k*w),y+h,.24,1.2,.15,frame);
        box(d-.55*side,side*(x+k*w),y+h-.08,.19,1.08,.043,0xffefca,LAMP);
      }
    }
    if (kind === "limit") {
      const x = sign.portal ? lanes.barrier+2.5 : Math.abs(post);
      if (sign.portal) box(s+.48*side,side*x,4.45,1.08,.28,.58,frame);
      else box(s,side*x,1.66,.14,.16,3.55,steel);
      face(x-1.2,sign.portal ? 3.25 : 1.93,2.4,2.4,sign);
    } else if (kind === "tunnel") {
      face(2,9.95,11.2,3.55,sign);
    } else if (kind === "confirm" || sign.distance === 1000) {
      for (const x of [post,post+4.4*side]) box(s,side*.64+x,2.14,.23,.23,5.42,steel);
      face(Math.abs(post),2.06,7.5,3,sign);
    } else {
      gantry(batch,s,side,post,detail);
      face(.36,5.95,7.52,3.23,{...sign,kind:"through",name:sign.destination});
      face(8.14,5.95,9.68,3.23,sign);
    }
  }
  return signedMesh(batch,faces);
}

/** Draw front-facing labels in one lazy atlas shared by the fixtures in a batch. */
export function signedMesh(batch,faces) {
  if (!faces.length) return batch.mesh();
  const width = faces.every(f => f.round) ? 144 : 384, height = 144*faces.length;
  faces.forEach(({points,round},i) => {
    batch.sign(...points,0,1-(i+1)/faces.length,(round ? 144 : 384)/width,1-i/faces.length);
  });
  return withTexture(batch.mesh(),faces,width,height);
}

function withTexture(mesh,faces,width,height) {
  let map;
  mesh.onBeforeRender = () => {
    map ??= texture(width,height,c => {
      for (const {data} of faces) {
        paint(c,data);
        c.translate(0,144);
      }
    });
    mesh.material.uniforms.uSigns.value = map;
    mesh.material.uniformsNeedUpdate = true;
  };
  mesh.geometry.addEventListener("dispose",() => {
    if (map && mesh.material.uniforms.uSigns.value === map) mesh.material.uniforms.uSigns.value = null;
    map?.dispose();
    map = null;
  });
  return mesh;
}
