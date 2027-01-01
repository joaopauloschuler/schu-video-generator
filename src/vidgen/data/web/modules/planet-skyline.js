// Street-level detail for the motorway network. All structures use the same
// right/forward metres as the road survey, converted to Three's −Z here.
import * as THREE from "three";
import {mergeGeometries} from "three/addons/utils/BufferGeometryUtils.js";
import {surfaceMaterial} from "./surface-maps.js";
import {rng} from "vidgen/music-time";
import {texture,part} from "vidgen/space-fittings";
import {both,ink,steel,white,blue,gold,cyan,amber,red,lamp} from "vidgen/space-cabin";

const palettes = {
  brick:[0xad573d,0xd18f65,0x8a4841,0xe4c5a0,0x3d4753],
  stone:[0xe6d7ba,0xb5a38b,0xffedca,0xd1c6b8,0x4c6370],
  tile:[0xffecbd,0xe1a167,0xa7d2cd,0xf6e3d2,0xb34725],
  stucco:[0xffe8c7,0xffbd92,0xfff6dd,0xb2dbcd,0xcc6738],
  glass:[0xace1e2,0x5d839b,0x789da9,0xc3cddb,0x3e6776],
  concrete:[0xc1c8cc,0xb3a999,0xe3dac4,0x77939f,0x64646c],
  sandstone:[0xd59859,0xeeb270,0xffdea1,0xffefce,0xa15e3b],
  timber:[0xce3929,0xf3c278,0x94c0bd,0xe7c8a1,0x39434d],
};
const picks = [0x3583a2,0xcd473e,0xf6b643,0x2c9781,0xe27545];
const pick = (items,random) => items[Math.floor(random()*items.length)];

// A second, black-backed map emits only from occupied rooms.
function windows(glass,random) {
  const rooms = Array.from({length:128},() => random());
  function paint(night) {
    const map = texture(256,512,c => {
      c.fillStyle = night ? "#000" : "#fff";
      c.fillRect(0,0,256,512);
      rooms.forEach((u,i) => {
        const x = (i%8)*32, y = (i>>3)*32;
        const m = glass ? 1 : 6;
        if (!night) {
          c.fillStyle = glass ? "#243f5a" : "#aaa6a0";
          c.fillRect(x,y,32,3);
          c.fillStyle = "#243445";
          c.fillRect(x+m-1,y+m-1,34-m*2,33-m*2);
        }
        c.fillStyle = night ? u < .14 ? "#ffbe64" : u < .25 ? "#ffe8ae" : u < .32 ? "#9bd7f5" : "#000"
          : u < .45 ? "#668a9d" : u < .85 ? "#91b4c5" : "#466381";
        c.fillRect(x+m,y+m,31-m*2,29-m*2);
        c.fillStyle = night ? "#000" : "#354857";
        c.fillRect(x+15,y+m,1,29-m*2);
        c.fillRect(x+m,y+8,31-m*2,1);
        if (!night && !glass) {
          c.fillStyle = "#dcd7ca";
          c.fillRect(x+3,y+25,26,2);
        }
      });
    });
    map.wrapS = map.wrapT = THREE.RepeatWrapping;
    return map;
  }
  return surfaceMaterial("masonry",{map:paint(false),vertexColors:true,roughness:glass ? .47 : .92,
    emissiveMap:paint(true),emissive:0xc4bda8});
}

function facade(batch,x,y,z,w,h,d,tint,random) {
  const wall = new THREE.BoxGeometry(w,h,d).translate(x,y+h/2,-z);
  const {uv,normal} = wall.attributes;
  const colors = [], color = new THREE.Color(tint);
  const s = Math.floor(random()*8), t = Math.floor(random()*16);
  for (let i = 0; i < uv.count; i++) {
    const width = normal.getX(i) ? d : w;
    uv.setXY(i,(s+uv.getX(i)*Math.round(width/3))/8,(t+uv.getY(i)*Math.round(h/4))/16);
    const shade = uv.getY(i) === t/16 ? .67 : 1;
    colors.push(color.r*shade,color.g*shade,color.b*shade);
  }
  wall.setAttribute("color",new THREE.Float32BufferAttribute(colors,3));
  batch.push(wall);
}

function instances(group,geometry,material,items) {
  const mesh = new THREE.InstancedMesh(geometry,material,items.length);
  const at = new THREE.Matrix4(), tint = new THREE.Color();
  items.forEach(([color,x,y,z,w,h,d],i) => {
    mesh.setMatrixAt(i,at.makeScale(w,h,d).setPosition(x,y,-z));
    mesh.setColorAt(i,tint.setHex(color));
  });
  group.add(mesh);
  return mesh;
}

function landmark(art,{x,z,landmark:kind},city) {
  const {box,rod,part:shape} = art;
  const point = (a,y,b = 0) => [x+a,y,-z+b];
  const deck = (color,y,w,h,d = w,a = 0) => box(color,[w,h,d],point(a,y));
  const round = (color,y,r,h,top = r,a = 0) =>
    shape(color,new THREE.CylinderGeometry(top,r,h,20),point(a,y));
  const mast = (y,h) => {
    round(white,y+h/2,.85,h,.38);
    round(red,y+h,1,1.5);
  };
  deck(ink,.55,52,1,52);
  deck(amber,1,51,.16,51);
  deck(steel,1.15,50,.25,50);
  if (kind === "lattice") {
    const color = city.id === "tokyo" ? 0xd74934 : 0x8e6453;
    const levels = [[1,21],[23,11],[42,5],[73,2],[91,.65]];
    for (const [i,[y,r]] of levels.entries()) {
      deck(i%2 ? amber : white,y,2*r+3,1.4);
      if (!i) continue;
      const [low,l] = levels[i-1];
      for (const s of both) for (const k of both) {
        const a = point(s*l,low,k*l);
        rod(city.id === "tokyo" && i%2 ? red : color,a,point(s*r,y,k*r),1.2);
        rod(color,a,point(s*r,y,-k*r),.54);
        rod(color,a,point(-s*r,y,k*r),.54);
      }
    }
    mast(91,12);
  } else if (kind === "clock") {
    deck(0xc69f5c,33,16,64);
    for (const s of both) for (const k of both) box(white,[1,70,1],point(s*8,35,k*8));
    for (const y of [19,39,55,68]) deck(amber,y,19,1.4);
    for (const s of both) for (const u of [-4,0,4]) {
      box(0x493734,[1.5,46,.3],point(u,30,8*s));
      box(0x493734,[.3,46,1.5],point(8*s,30,u));
    }
    for (let i = 0; i < 4; i++) {
      const angle = i*Math.PI/2, a = Math.sin(angle), b = Math.cos(angle);
      const face = (dx,dy) => point(8.2*a+dx*b,61+dy,8.2*b-dx*a);
      shape(lamp,new THREE.CircleGeometry(5,24),point(8.1*a,61,8.1*b),[0,angle,0]);
      for (const [dx,dy] of [[-2.4,1.7],[1.4,4]]) rod(ink,face(0,0),face(dx,dy),.32);
    }
    shape(0x37716c,new THREE.ConeGeometry(14,24,4),point(0,81),[0,Math.PI/4,0]);
    mast(93,8);
  } else if (kind === "pearl" || kind === "needle") {
    round(white,42,6,82,2);
    for (const y of kind === "pearl" ? [27,72] : [70]) {
      const ball = kind === "pearl";
      shape(ball ? 0xe54974 : steel,new THREE.SphereGeometry(14,18,12).scale(1,ball ? 1 : .56,1),point(0,y));
      round(cyan,y,14.2,1.4);
      round(ink,y+2,14,2);
    }
    mast(83,22);
  } else if (kind === "cranes" || kind === "works") {
    for (const s of both) {
      if (kind === "cranes") {
        for (const k of both) rod(gold,point(14*s,1,15*k),point(14*s,49),1.8);
        rod(gold,point(14*s,46,-22),point(14*s,46,24),1.3);
        for (const k of both) rod(steel,point(14*s,62),point(14*s,46,22*k),.42);
        box(gold,[2,17,2],point(14*s,54));
        box(red,[2,1,2],point(14*s,63));
        rod(ink,point(14*s,46,20),point(14*s,12,20),.24);
        box(blue,[13,6,5],point(14*s,10,20));
      } else {
        for (let i = 0; i < 7; i++) round(i%2 ? white : 0xaf4239,6+9*i,6-i*.42,9,5.58-i*.42,14*s);
        round(red,65,3.1,1,3.1,14*s);
      }
    }
    deck(steel,6,44,10,25);
  } else if (kind === "spire" || kind === "terrace" || kind === "twins") {
    const spire = kind === "spire", park = kind === "terrace";
    const n = spire ? 7 : 5;
    for (const a of spire ? [0] : park ? [-16,0,16] : [-12,12]) {
      for (let i = 0; i < n; i++) {
        const w = spire ? 35-i*4 : park ? 10 : 19-1.5*i;
        const y = 1+i*(spire ? 12 : 14);
        deck(blue,y+7,w,14,w+6,a);
        for (let j = 0; j < 4; j++) deck(j ? steel : cyan,y+3.5*j,w+.5,.65,w+6.5,a);
        for (const side of both) deck(amber,y+7,.43,14,w+6.5,a+side*w*.43);
        deck(white,y+7,2,14,w+7,a);
      }
    }
    if (park) {
      deck(white,72,51,4,23);
      deck(0x468844,75,49,2,20);
    } else {
      if (!spire) deck(cyan,47,24,4,9);
      for (const a of spire ? [0] : [-12,12]) round(white,spire ? 94 : 83,4,22,.3,a);
    }
  } else if (kind === "pyramid" || kind === "pagoda") {
    const pyramid = kind === "pyramid";
    for (let j = 0; j < 6; j++) {
      const r = 34-j*5;
      const y = j*(pyramid ? 6 : 12)+4;
      if (!pyramid) deck(0xad3621,y,r,10);
      const roof = new THREE.CylinderGeometry(Math.max(0,r-5),r,6,4);
      shape(pyramid ? 0xf7cd7b : 0x31554d,roof,point(0,y+(pyramid ? .3 : 6)),[0,Math.PI/4,0]);
      deck(amber,y-2,r,1);
    }
    if (pyramid) shape(amber,new THREE.ConeGeometry(4,5,4),point(0,39),[0,Math.PI/4,0]);
    else mast(73,10);
  } else {
    const bazaar = kind === "bazaar";
    deck(0xf2d9ac,12,46,22,36);
    for (const s of both) for (let j = -4; j <= 4; j++) {
      shape(white,new THREE.CylinderGeometry(1.24,1.55,19,8),point(j*5,11,s*20));
    }
    deck(white,22,49,3,45);
    round(0xdaaf78,29,16,12);
    round(amber,35,17,1.5);
    shape(bazaar ? gold : 0x42857c,new THREE.SphereGeometry(16,24,12),point(0,35));
    mast(50,10);
    if (bazaar) for (const s of both) {
      round(white,30,3,58,2.2,s*21);
      round(amber,52,4,1.5,4,s*21);
      round(gold,64,3.7,11,.2,s*21);
    }
  }
}

/** Draw the district plan in the town's frame. Return the street furniture
 * so a distant viewer can cull it without replacing the whole city. */
export function skyline(group,art,town,gantry) {
  const {city} = town, {architecture,climate} = city;
  const random = rng(city.seed), palette = palettes[architecture];
  const arid = climate === "arid", cold = climate === "subarctic";
  const palm = arid || climate === "tropical";
  const solid = [], lights = [], fittings = [], trees = [], roofs = [], lanterns = [];
  const glass = [], stone = [];
  const accent = pick(picks,random);
  const sign = {
    finance:"Exchange", market:"Market", resort:"Promenade", port:"Docks",
    industry:"Works", culture:"Museum", civic:"City Hall",
  }[city.district];
  const side = Math.sign(town.blocks.find(b => b.landmark).x+10);
  const direction = side < 0 ? "← "+sign : sign+" →";
  gantry((town.airport ? "↑ Airport     " : "↑ Spaceport     ")+direction,66);
  solid.push([0x979c9e,6.5,.05,49,15,.1,76],[0x979c9e,6.5,.05,-43.5,15,.1,65]);
  function tree(x,z) {
    const h = (palm ? 7 : 4)+3*random();
    fittings.push([0x745032,x,h/2,z,.52,h,.52]);
    const green = pick(cold ? [0x244630,0x246052] : [0x4e8243,0x65963e,0x356739],random);
    const radius = 2.3+random();
    trees.push([green,x,h,z,radius,cold ? 5 : palm ? 1.3 : 3.6,radius]);
  }
  function streetlight(x,z,side) {
    fittings.push([ink,x,3.7,z,.23,7.4,.23],[steel,x+side,7.4,z,2.6,.32,.75]);
    lanterns.push([lamp,x+side*1.5,7.17,z,1.4,.18,.6]);
  }
  for (const z of [-49,-23,19,46,78]) {
    streetlight(.8,z,-1);
    tree(5,z);
  }
  for (const {x,z,width:w,depth:d,use} of town.districts) {
    solid.push([arid ? 0xd2b487 : 0x979c9e,x,.07,z,w,.14,d]);
    const park = use === "park";
    if (park) {
      solid.push([arid ? 0x9a9e54 : 0x629447,x,.15,z,w-4,.08,d-4]);
      solid.push([0xe4cca4,x,.2,z,3,.04,d-4],[0xe4cca4,x,.2,z,w-4,.05,3]);
      solid.push([white,x,.36,z,15,.42,15],[0x44aabb,x,.59,z,14,.1,14]);
      for (const a of both) for (const b of both)
        lights.push([cyan,x+a*7,.8,z+b*7,.68,.7,.68]);
    }
    for (const side of both) {
      const edge = x+side*(w/2-1.5);
      const count = Math.floor(d/(park ? 11 : 27));
      for (let i = 0; i < count; i++) {
        const at = z+d*((i+.5)/count-.5);
        if (Math.abs(edge) < 16 && Math.abs(at) < 16) continue;
        if (park || use === "square" || random() < .48) tree(edge,at);
        if (park) tree(x+side*(10+random()*(w/2-17)),at);
      }
      streetlight(edge,z-d/2+2,side);
    }
  }
  for (const block of town.blocks) {
    const {x,z,width:w,depth:d,height:h,use} = block;
    if (block.landmark) {
      landmark(art,block,city);
      art.box(ink,[1,5,22],[x-side*31,2.5,-z]);
      art.sign(sign,20,3,[x-side*31.6,3,-z],[0,-side*Math.PI/2,0]);
      continue;
    }
    const tower = h > 40;
    const home = use === "housing";
    const glassTint = arid ? [0xe8b35b,0xffdc88,0x9ceafa] : [0xc9f0ff,0xbedfe5,0x9cb1ca,0xe6f2f5];
    const tint = pick(block.glass ? glassTint : palette,random);
    const awning = home ? palette[4] : random() < .5 ? accent : pick(picks,random);
    solid.push([ink,x,2,z,w-.5,4,d-.5],[awning,x,3.95,z,w,.52,d]);
    const inset = tower && random() < .65 ? 5 : 0;
    const split = inset ? 4*Math.round(h*.16) : h;
    const batch = block.glass ? glass : stone;
    facade(batch,x,4,z,w-1,split-4,d-1,tint,random);
    if (inset) {
      facade(batch,x,split,z,w-1-inset,h-split,d-1-inset,tint,random);
      solid.push([white,x,split,z,w,.8,d]);
    }
    if (block.pitched) roofs.push([palette[4],x,h+2,z,w,4,d]);
    else {
      solid.push([home ? palette[4] : white,x,h,z,w-inset,.84,d-inset]);
      solid.push([steel,x,h+1.4,z,w*.46,2.1,d*.4]);
    }
    if (tower) {
      lights.push([city.seed%2 ? cyan : amber,x,h-.54,z,w-inset,.27,d-inset]);
      if (random() < .32) {
        solid.push([steel,x,h+5,z,.43,10,.43]);
        lights.push([red,x,h+10,z,.72,.93,.72]);
      }
    }
    for (const s of both) {
      const a = x+s*(w/2-.21);
      const light = home ? amber : random() < .5 ? 0x84c0d1 : 0xffd395;
      lights.push([light,a,1.95,z,.15,2.42,home ? 2 : d*.68]);
      fittings.push([awning,a+s*.56,3.24,z,1.35,.28,home ? 3 : d*.74]);
      if (Math.abs(a+10) < 33 && z > -60 && z < 87 && s*(x+10) < 0) {
        const text = z < -24 ? "Cafe" : z < 30 ? city.name : sign;
        art.sign(text,Math.min(d*.67,14),1.95,[a+s*.26,4.4,-z],[0,s*Math.PI/2,0]);
        fittings.push([ink,a+s*.14,4.4,z,.18,2,d*.76]);
      }
      if (!home) for (let i = -2; i <= 2; i++)
        fittings.push([ink,a+s*.08,1.95,z+i*d*.13,.18,2.6,.27]);
      if (tower) solid.push([white,x+s*(w-1)/2,split/2,z-d/2+.55,.76,split,.76]);
    }
    lights.push([home ? lamp : 0x89aabe,x,1.95,z-d/2+.22,w*.6,2.2,.16]);
    fittings.push([awning,x,3.22,z-d/2,w*.7,.33,1.7]);
  }

  const material = surfaceMaterial("masonry");
  for (const walls of [glass,stone]) if (walls.length)
    part(group,mergeGeometries(walls),windows(walls === glass,random));
  instances(group,new THREE.BoxGeometry(),material,solid);
  const lit = new THREE.MeshBasicMaterial();
  instances(group,new THREE.BoxGeometry(),lit,lights);
  if (roofs.length) instances(group,new THREE.CylinderGeometry(.17,.71,1,4).rotateY(Math.PI/4),material,roofs);
  const leaves = cold ? new THREE.ConeGeometry(1,2,7) : new THREE.IcosahedronGeometry(1);
  return [instances(group,new THREE.BoxGeometry(),material,fittings),instances(group,leaves,new THREE.MeshLambertMaterial(),trees),
    instances(group,new THREE.BoxGeometry(),lit,lanterns)];
}
