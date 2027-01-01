// From the landing heading into Three's Y-up convention. Keep meshes in local metres.
import * as THREE from "three";
import {surfaceMaterial} from "./surface-maps.js";
import {runway,launchpad} from "./planet-airfield.js";
import {skyline} from "./planet-skyline.js";
import {rng} from "vidgen/music-time";
import {texture, part} from "vidgen/space-fittings";
import {cabinArt, amber, both, cyan, lamp, red, ink, blue, white, steel, gold} from "vidgen/space-cabin";

function asphalt(random) {
  const map = texture(512,384,c => {
    c.fillStyle = "#454a54";
    c.fillRect(0,0,512,384);
    for (let i = 0; i < 18000; i++) {
      c.fillStyle = random() < .5 ? "#00061938" : "#e9f2ff25";
      c.fillRect(random()*512,random()*384,2,3);
    }
    for (const x of [6,500]) {
      c.fillStyle = "#edf5ef";
      c.fillRect(x,0,6,384);
    }
    c.fillStyle = "#ffcf62";
    c.fillRect(252,0,8,214);
  });
  map.wrapT = THREE.RepeatWrapping;
  map.repeat.setScalar(1/12);
  return map;
}

// Join bends at their angle bisectors to avoid gaps at full steering lock.
function streets(group,town,random) {
  const vertices = [], uv = [], indices = [];
  town.roads.forEach(({width,points},road) => {
    const line = (a,b) => new THREE.Vector2(b[0]-a[0],b[1]-a[1]).normalize();
    let length = 0;
    points.forEach(([x,z],i) => {
      const a = points[i-1], b = points[i+1];
      const incoming = a && line(a,points[i]), outgoing = b && line(points[i],b);
      const mid = incoming && outgoing ? incoming.clone().add(outgoing).normalize() : incoming || outgoing;
      mid.multiplyScalar(.5*width/mid.dot(incoming || outgoing));
      if (a) length += Math.hypot(x-a[0],z-a[1]);
      const k = vertices.length/3;
      for (const side of both) {
        const t = z-side*mid.x;
        vertices.push(x+side*mid.y,town.grade(t)+.026+(town.city ? .00045 : .003)*road,-t);
        uv.push(6*(1+side),length);
      }
      if (b) indices.push(k,k+1,k+2,k+2,k+1,k+3);
    });
  });
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position",new THREE.Float32BufferAttribute(vertices,3));
  geo.setAttribute("uv",new THREE.Float32BufferAttribute(uv,2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  part(group,geo,surfaceMaterial("asphalt",{map:asphalt(random)}));
}

function facade(index,random) {
  const colors = ["#b8c9d1","#a85439","#e6d6b3","#538da1"];
  const map = texture(512,1024,c => {
    c.fillStyle = colors[index];
    c.fillRect(0,0,512,1024);
    for (let i = 0; i < 20; i++) for (let j = 0; j < 10; j++) {
      const x = 51*j+(index === 3 ? 1 : 5), y = 51*i+8;
      c.fillStyle = "#24394b";
      c.fillRect(x,y,44,36);
      c.fillStyle = random() < .1 ? "#ffdfa6" : random() < .3 ? "#476479" : "#84a8b7";
      c.fillRect(x+3,y+4,38,25);
      c.fillStyle = "#2d425a";
      c.fillRect(x+20,y+1,2,33);
    }
  });
  return surfaceMaterial("masonry",{map,emissiveMap:map,emissive:0x313440});
}

function district(group,art,town,earth,random) {
  const {box,rod,sign,part:shape} = art;
  box(steel,[14,.036,22],[4,0,0],[],"concrete");
  shape(white,new THREE.RingGeometry(5.4,5.8,32),[2,.024,0],[-Math.PI/2,0,0]);
  for (const z of [84,104,208,228]) {
    for (let i = -4; i <= 4; i++) box(white,[.84,.02,3.3],[-10+i*1.8,.045,-z]);
  }
  if (town.city) {
    for (const z of [-66,31,94,218]) {
      box(0x454a54,[18,.018,13],[-10,.05,-z],[],"asphalt");
    }
  } else {
    settlementBlocks(group,art,town,earth,random);
  }
  function gantry(text,z,x = -10) {
    for (const side of both) rod(steel,[x+side*10,0,-z],[x+side*10,11,-z],.22);
    box(ink,[21,3,.4],[x,9.5,-z]);
    sign(text,18,2.8,[x,9.5,.24-z]);
  }
  gantry(town.site.name,town.city ? -144 : 41);
  if (!town.city) gantry(town.airport ? "↑ Airport     Loop ↗" : town.spaceport ? "↑ Port     Loop ↗" : "Circuit   ↗",207);
  if (town.shipyard) {
    gantry("Airport · Port →",402);
    gantry("↑ Port   Airport / Shipyard →",town.shipyard.entry-56,town.spaceport.x);
  } else if (town.spaceport) gantry(town.airport ? "↑ Runway    Port →" : "Spaceport →",402);
  if (town.city) return skyline(group,art,town,gantry);
}

function settlementBlocks(group,{box,rod,part:shape},town,earth,random) {
  const faces = earth ? [0,1,2,3].map(i => facade(i,random)) : [];
  for (const [i,{x,z,width:w,depth:d}] of town.blocks.entries()) {
    box(steel,[w+3,.14,d+3],[x,.04,-z],[],"concrete");
    const hue = i%3 ? blue : gold;
    if (earth) {
      const h = 15+Math.floor(18*random()**2)*4;
      const glass = new THREE.BoxGeometry(w-3,h,d-4);
      const uv = glass.attributes.uv;
      for (let j = 0; j < uv.count; j++) uv.setY(j,uv.getY(j)*Math.round(h/4)/20);
      part(group,glass,faces[i%4],x,4+h/2,-z);
      box(ink,[w-2,4,d-3],[x,2,-z]);
      box(white,[w,1,d],[x,4,-z]);
      box(white,[w-2,.9,d-2],[x,h+4,-z]);
      box(steel,[w*.53,3,12],[x,h+5.7,-z]);
      for (const side of both) {
        box(hue,[1,h,1],[x+side*(w-3)/2,h/2+4,-z+(d-4)/2]);
        for (let k = -2; k <= 2; k++)
          box(k ? blue : amber,[.3,2.5,4],[x+side*(w-2)/2,2,-z+6*k]);
      }
      if (h > 48) {
        rod(steel,[x,h+6,-z],[x,h+18,-z],.3);
        box(red,[.8,.8,.8],[x,h+18,-z]);
      }
    } else {
      const h = 5+3*(i%3);
      shape(white,new THREE.CylinderGeometry(14,15,h,16),[x,h/2,-z]);
      shape(blue,new THREE.CylinderGeometry(14.3,14.6,2.4,16),[x,h-1.5,-z]);
      shape(hue,new THREE.SphereGeometry(13,18,8,0,Math.PI*2,0,Math.PI/2),[x,h,-z]);
      for (const k of both) {
        box(white,[8,5,5],[x+12*k,2.5,-z]);
        box(cyan,[.5,1,5],[x+16*k,4,-z]);
      }
      rod(white,[x,h+12,-z],[x,h+22,-z],.28);
      box(red,[.8,.8,.8],[x,h+22,-z]);
    }
  }
  for (const side of both) for (const z of [32,74,116,158,200,333]) {
    const x = -10+side*11;
    rod(ink,[x,0,-z],[x,8,-z],.15);
    box(ink,[3,.22,.5],[x-side*1.4,8,-z]);
    box(lamp,[2,.1,.4],[x-side*1.8,7.8,-z]);
    if (earth) {
      const y = 5+random()*2;
      rod(0x694234,[x+side*5,0,-z],[x+side*5,y,-z],.28);
      shape(0x408044,new THREE.DodecahedronGeometry(3,0),[x+side*5,y,-z]);
    }
  }
}

function airport(art,town) {
  const {box,rod,sign,part:shape} = art;
  const {x,z,width:w,length:d} = town.runway;
  box(0x3e454e,[w,.04,d],[x,0,-z-d/2],[],"asphalt");
  box(steel,[125,.018,106],[x+80,0,-z+16],[],"concrete");
  for (let j = 65; j < d-30; j += 32) box(white,[1,.025,17],[x,.036,-z-j]);
  for (const side of both) {
    box(white,[.5,.025,d],[x+side*21,.036,-z-d/2]);
    for (let j = 0; j <= d; j += 20) box(j > d-160 ? red : cyan,[.55,.4,.55],[x+side*22,.24,-z-j]);
    for (let k = 2; k <= 6; k++) {
      for (const t of [14,d-14]) box(white,[1.6,.025,19],[x+side*k*3,.036,-z-t]);
    }
  }
  for (let i = 0; i < 4; i++) {
    const t = z+52+i*97;
    box(white,[58,19,60],[84,9.5,-t]);
    box(blue,[60,2,64],[84,20,-t]);
    box(ink,[1,13,50],[55,6.5,-t]);
    box(amber,[1,.8,50],[55,13,-t]);
  }
  box(white,[44,12,19],[53,6,-513]);
  box(blue,[45,6,20],[53,8,-513]);
  sign("Airport",27,4,[53,8,-502]);
  const tower = (r,h,y,color) => shape(color,new THREE.CylinderGeometry(r,r,h,12),[102,y,-509]);
  tower(5,38,19,white);
  tower(11,3,38,steel);
  tower(10,6,42,blue);
  tower(12,1,45,lamp);
  rod(gold,[102,45,-509],[102,56,-509],.55);
  tower(1,1,56,red);
}

function spaceport({box,sign,part:shape},town) {
  const {x:px,z:pz,radius:r} = town.spaceport;
  const y = town.grade(pz);
  shape(ink,new THREE.CylinderGeometry(r,r,.08,48),[px,y,-pz],[],"concrete");
  for (const size of [r*.6,r*.92]) {
    shape(cyan,new THREE.RingGeometry(size-1.2,size,56),[px,y+.06,-pz],[-Math.PI/2,0,0]);
  }
  for (const side of both) {
    const k = px+side*64;
    for (let j = 0; j < 8; j++) {
      box(j%2 ? white : gold,[9,10,9],[k,y+5+j*10,-pz]);
      box(ink,[12,.9,12],[k,y+j*10,-pz]);
    }
    box(red,[1.6,2,1.6],[k,y+81,-pz]);
    box(steel,[58,19,42],[k,y+9.5,-pz-79]);
    box(white,[62,1,46],[k,y+19,-pz-79]);
    sign("Spaceport",40,6,[k,y+12,-pz-57]);
  }
}

function shipyard(group,{box,sign},yard) {
  const {runway:strip,hangar,apron,parking,pavement} = yard;
  const field = runway({terrain:false,buildings:false});
  field.add(launchpad());
  field.position.set(strip.x,pavement,-strip.z);
  field.rotation.y = strip.angle;
  group.add(field);

  // Join the shoulder to the concrete apron with a marked taxiway.
  const taxi = (x,y) => [strip.x+x*Math.cos(strip.angle),y,-strip.z-x*Math.sin(strip.angle)];
  box(0x596473,[149,.024,26],taxi(108,.012),[0,strip.angle,0],"asphalt");
  box(amber,[149,.004,.28],taxi(108,.027),[0,strip.angle,0]);
  box(0x788792,[150,pavement,90],[apron.x+30,pavement/2,-apron.z+12],[],"concrete");
  for (const side of both) {
    for (let j = 0; j < 5; j++) {
      box(white,[10,.01,.2],[apron.x+side*30,.045,-apron.z-4+6*j]);
    }
    box(amber,[.25,.01,13],[parking.x+side*3,.045,-apron.z]);
  }
  box(amber,[6,.01,.35],[parking.x,.045,-apron.z-6.5]);

  const {x,z,width,depth} = hangar, front = depth/2-z;
  box(steel,[width,26,depth],[x,13,-z]);
  box(ink,[width+2,1,depth+3],[x,26,-z]);
  box(white,[width+1,.7,depth+2],[x,26.8,-z]);
  box(blue,[width,7,.6],[x,22,front+.32]);
  sign("Welcome to Shipyard",49,6,[x,22,front+.66]);
  box(ink,[52,18,.4],[x,9,front+.22]);
  for (let j = 0; j < 8; j++) {
    box(j === 5 ? blue : white,[50,2,.4],[x,1.2+j*2.1,front+.45]);
  }
  for (const side of both) {
    box(gold,[1,19,1],[x+side*26,9.5,front+.5]);
    box(cyan,[.38,18,.45],[x+side*27,9,front+.45]);
    box(red,[.8,.7,.8],[x+side*35,27.5,front]);
    for (let i = 0; i < 5; i++) {
      box(blue,[6,1.4,.45],[x+side*31.5,3+i*3,front+.28]);
      box(white,[1,26,1],[x+side*36,13,front-14*i]);
    }
  }
}

function placeTown(object,town) {
  object.position.copy(town.origin);
  object.quaternion.copy(town.quaternion);
}

/** Draw one surveyed plan. Dispose it when leaving the district or changing its level. */
export function createCity(world,town) {
  const object = new THREE.Group(), kit = cabinArt({batchSigns:!!town.shipyard});
  object.name = town.site.name;
  placeTown(object,town);
  const random = rng(world.seed ^ Math.round(town.site.lon*10000));
  streets(object,town,random);
  let detail;
  const structures = kit.build("Settlement",art => {
    detail = district(object,art,town,world.id === "earth",random);
    if (town.airport && !town.shipyard) airport(art,town);
    if (town.spaceport) spaceport(art,town);
    if (town.shipyard) shipyard(object,art,town.shipyard);
  });
  object.add(structures);
  function dispose() {
    object.removeFromParent();
    object.remove(structures);
    kit.dispose();
    const materials = new Set();
    object.traverse(mesh => {
      if (!mesh.geometry) return;
      if (mesh.isInstancedMesh) mesh.dispose();
      mesh.geometry.dispose();
      materials.add(mesh.material);
    });
    for (const material of materials) {
      material.map?.dispose();
      if (material.emissiveMap !== material.map) material.emissiveMap?.dispose();
      material.dispose();
    }
    object.clear();
  }
  function update(camera) {
    if (!detail) return;
    const near = camera.position.distanceToSquared(town.origin) < 2400**2;
    for (const mesh of detail) mesh.visible = near;
  }
  return {object,update,dispose};
}

/** Timing gates facing along the road's local tangents. Highlight the next crossing. */
export function createCircuit(town,gates) {
  const object = new THREE.Group(), kit = cabinArt();
  placeTown(object,town);
  const markers = gates.map(({x,z,dx,dz},i) => {
    const gate = kit.build("Gate "+i,({box,sign}) => {
      for (const side of both) {
        box(ink,[.48,6.6,.48],[9*side,3.3,0]);
        for (let j = 0; j < 5; j++) box(cyan,[.5,.6,.5],[9*side,.5+j*1.2,0]);
      }
      box(ink,[18.5,1.55,.45],[0,6.4,0]);
      sign(i+1 === gates.length ? "Finish" : "Gate "+(i+1),8,1.55,[0,6.4,.24]);
      if (i+1 === gates.length) for (let j = 0; j < 24; j++) {
        for (const k of [0,1]) box((k+j)%2 ? lamp : ink,[.75,.02,.75],[(j-11.5)*.75,.07,.75*k]);
      }
    });
    gate.position.set(x,0,-z);
    gate.rotation.y = -Math.atan2(dx,dz);
    object.add(gate);
    return gate;
  });
  const active = kit.build("Next gate",({box}) => {
    for (const side of both) {
      box(amber,[4.8,.3,.52],[side*6.5,6.8,0]);
      for (const slope of both) box(amber,[1.8,.4,.5],[side*8,3+slope*.6,0],[0,0,side*slope*.75]);
    }
    box(amber,[18,.02,.28],[0,.083,0]);
  });
  function update(next) {
    markers.forEach((gate,i) => { gate.visible = i >= next && (next > 0 || i+1 < gates.length); });
    if (markers[next] && active.parent !== markers[next]) markers[next].add(active);
  }
  return {object, update, dispose() { object.removeFromParent(); kit.dispose(); }};
}
