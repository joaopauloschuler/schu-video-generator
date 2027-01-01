import * as THREE from 'three';
import { scaleUV, surfaceMaterial } from './surface-maps.js';
import { texture } from 'vidgen/space-fittings';
import { rng } from 'vidgen/music-time';
import { RUNWAY, RUNWAY_WIDTH, RUNWAY_LEAD_IN, RUNWAY_Z, PAD } from './planet-shipyard.js';

// Logarithmic depth bypasses polygon offset. Bias by an eighth of a pixel
// of depth slope to keep pavement ahead of terrain on a shallow approach.
function runwayDepth(shader) {
  shader.fragmentShader = shader.fragmentShader.replace('#include <logdepthbuf_fragment>', `
    #include <logdepthbuf_fragment>
    #ifdef USE_LOGARITHMIC_DEPTH_BUFFER
      gl_FragDepth -= min(.0002, .125 * fwidth(gl_FragDepth));
    #endif`);
}

/** Runway 36 in threshold metres. Omit the surrounding scenery on surveyed terrain. */
export function runway({ terrain = true, buildings = true } = {}) {
  const ground = new THREE.Group();
  ground.name = 'Runway 36';
  const random = rng(963);
  const surface = texture(512, 512, ctx => {
    ctx.fillStyle = '#505464';
    ctx.fillRect(0, 0, 512, 512);
    for (let i = 0; i < 22000; i++) {
      ctx.fillStyle = random() < 0.5 ? '#1a1d2c40' : '#dcdeef2a';
      ctx.fillRect(random() * 512, random() * 512, 1, 3);
    }
    ctx.fillStyle = '#171c2b66';
    for (let i = 0; i < 8; i++) ctx.fillRect(i * 64, 0, 1, 512);
    for (let i = 0; i < 4; i++) ctx.fillRect(0, i * 128, 512, 1);
    ctx.fillStyle = '#221b2f48';
    for (let i = 0; i < 36; i++) ctx.fillRect(256 + (random() - 0.5) * 90, random() * 512, 3, 280);
  });
  surface.wrapT = THREE.RepeatWrapping;
  const depth = RUNWAY + RUNWAY_LEAD_IN, center = RUNWAY_LEAD_IN - depth / 2;
  surface.repeat.setScalar(1 / RUNWAY_WIDTH);
  const strip = new THREE.Mesh(scaleUV(new THREE.PlaneGeometry(RUNWAY_WIDTH, depth), RUNWAY_WIDTH, depth),
    surfaceMaterial('asphalt', { map: surface }));
  strip.rotation.x = -Math.PI / 2;
  strip.position.z = center;
  ground.add(strip);

  for (const [label, end, direction] of [['36', 0, 1], ['18', RUNWAY, -1]]) {
    const number = texture(256, 200, ctx => {
      ctx.fillStyle = '#faf9e9';
      ctx.font = 'bold 205px monospace';
      ctx.textAlign = 'center';
      ctx.fillText(label, 128, 175);
    });
    const sign = new THREE.Mesh(new THREE.PlaneGeometry(14, 18),
      new THREE.MeshBasicMaterial({ map: number, alphaTest: 0.5 }));
    sign.rotation.x = -Math.PI / 2;
    if (direction < 0) sign.rotateZ(Math.PI);
    sign.position.set(0, 0.045, -end - direction * 54);
    ground.add(sign);
  }

  // Batch markings, lights and buildings. Coordinates run north along -Z.
  const solid = [], lamps = [];
  function box(color, x, y, z, w, h, d, lit = false) {
    (lit ? lamps : solid).push({ color, matrix: new THREE.Matrix4().makeScale(w, h, d).setPosition(x, y, z) });
  }
  if (terrain) box(0x596c51, 0, -0.65, -2000, 7000, 1, 9000);
  for (let d = 80; d <= RUNWAY - 80; d += 35) box(0xfafbe8, 0, 0.03, -d, 0.65, 0.04, 19);
  for (const side of [-1, 1]) {
    box(0x333949, side * 29, -0.1, center, 10, 0.16, depth);
    box(0xf8f8e9, side * 22, 0.02, center, 0.48, 0.05, depth);
    box(0xffbf55, side * 24, 0.02, center, 0.26, 0.05, depth);
    for (const z of [0, 12.5 - RUNWAY]) {
      for (let i = 0; i < 6; i++) box(0xf9f8ea, side * (4 + 3 * i), 0.02, z, 1.65, 0.04, 25);
    }
    for (let d = -15; d < RUNWAY; d += 15) {
      box(0x283349, side * 23, 0.14, -d, 0.5, 0.28, 0.5);
      box(d > RUNWAY - 250 ? 0xff5140 : 0x89ffff, side * 23, 0.38, -d, 0.38, 0.28, 0.38, true);
    }
    for (let d = 95; d < 1700; d += 200) {
      box(0xfffce4, side * 11, 0.03, -d, 3, 0.05, 24);
      box(0xfffce4, side * 11, 0.03, d - RUNWAY, 3, 0.05, 24);
      if (!buildings) continue;
      box(0x646677, side * 88, -0.12, -d, 90, 0.15, 110);
      box(0xa6b6c4, side * 110, 7, -d, 38, 14, 54);
      box(0x405065, side * 110, 14, -d, 40, 2, 56);
      box(0x344256, side * 90, 5, -d, 2, 10, 42);
      box(0xfaba67, side * 90, 10, -d, 2, 0.7, 42, true);
      for (let k = -2; k <= 2; k++) box(0xc3cfda, side * 110 + k * 7, 8, 28 - d, 4, 2, 1, true);
    }
  }
  if (buildings) {
    box(0xa0b0ba, 61, 13, -138, 8, 26, 8);
    box(0x314054, 61, 26, -138, 16, 2, 14);
    box(0x336781, 61, 29, -138, 13, 5, 12);
    box(0xf9f3dd, 61, 32, -138, 17, 1, 15);
    for (let i = -3; i <= 3; i++) box(0xdce9ee, 61 + i * 2, 29, -132, 0.2, 5, 0.2);
    box(0xff6f42, 61, 36, -138, 0.6, 8, 0.6);
    box(0xff512d, 61, 40, -138, 1, 1, 1, true);
  }
  const cube = new THREE.BoxGeometry();
  for (const batch of [solid, lamps]) {
    const material = batch === lamps ? new THREE.MeshBasicMaterial() : new THREE.MeshStandardMaterial();
    const parts = new THREE.InstancedMesh(cube, material, batch.length);
    batch.forEach(({ color, matrix }, i) => {
      parts.setMatrixAt(i, matrix);
      parts.setColorAt(i, new THREE.Color(color));
    });
    ground.add(parts);
  }

  if (!terrain) {
    for (const part of ground.children) part.material.onBeforeCompile = runwayDepth;
    return ground;
  }
  // Seeded mountain folds leave the runway and its extension clear.
  const hills = new THREE.PlaneGeometry(5800, 7500, 120, 140);
  hills.rotateX(-Math.PI / 2);
  hills.translate(0, 0, -2400);
  const vertices = hills.attributes.position;
  const colors = [];
  for (let i = 0; i < vertices.count; i++) {
    const x = vertices.getX(i), z = vertices.getZ(i);
    const ridge = THREE.MathUtils.smoothstep(Math.abs(x), 240, 1500);
    const height = ridge * (280 + 100 * Math.sin(x / 180 + z / 280) + 60 * Math.cos(z / 85) + random() * 65);
    vertices.setY(i, height - 2);
    const color = height > 400 ? 0xffecdf : height > 130 ? 0x596078 : 0x475c59;
    colors.push(...new THREE.Color(color).toArray());
  }
  hills.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  hills.computeVertexNormals();
  ground.add(new THREE.Mesh(hills, new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true })));
  return ground;
}

function deckPaint(ctx) {
  ctx.translate(512,512);
  ctx.fillStyle = '#505c68';
  ctx.fillRect(-512,-512,1024,1024);
  ctx.fillStyle = '#39454d';
  for (let n=-512;n<512;n+=64) {
    ctx.fillRect(n,-512,2,1024);
    ctx.fillRect(-512,n,1024,2);
  }
  function circle(r,width,color) {
    ctx.beginPath();
    ctx.arc(0,0,r,0,Math.PI*2);
    ctx.lineWidth = width;
    ctx.strokeStyle = color;
    ctx.stroke();
  }
  circle(484,56,'#202835');
  circle(446,6,'#f4f5db');
  circle(180,10,'#ffd063');
  circle(67,130,'#202835');
  ctx.fillStyle = '#879297';
  for (let i=-5;i<=5;i++) ctx.fillRect(i*21-4,-72,8,144);
  ctx.fillStyle = '#ffbf43';
  for (let i=0;i<96;i++) {
    ctx.rotate(Math.PI/48);
    ctx.fillRect(-8,-511,16,54);
    if (i%24===0) ctx.fillRect(-5,-269,10,115);
  }
  ctx.fillStyle = '#f4f5db';
  ctx.font = 'bold 76px monospace';
  ctx.textAlign = 'center';
  ctx.fillText('PAD 01',0,375);
}

/** Attach the launch stand to the airfield so the runway and pad share a floating origin. */
export function launchpad() {
  const stand = new THREE.Group();
  stand.name = 'Pad 01';
  stand.position.set(PAD.x,0,PAD.z-RUNWAY_Z);
  const diameter = 2*PAD.radius;
  const wall = new THREE.CylinderGeometry(PAD.radius,PAD.radius+.4,PAD.height+.2,64);
  const base = new THREE.Mesh(scaleUV(wall,Math.PI*diameter,PAD.height+.2),
    surfaceMaterial('concrete',{color:0x5a626d}));
  base.position.y = (PAD.height-.2)/2-.01;
  const map = texture(1024,1024,deckPaint);
  map.repeat.setScalar(1/diameter);
  const deck = new THREE.Mesh(scaleUV(new THREE.CircleGeometry(PAD.radius,64),diameter,diameter),
    surfaceMaterial('concrete',{map}));
  deck.rotation.x = -Math.PI/2;
  deck.position.y = PAD.height;
  stand.add(base,deck);

  const struts = [];
  function beam(color,x,y,z,w,h,d,angle=0) {
    const matrix = new THREE.Matrix4().makeRotationZ(angle).scale(new THREE.Vector3(w,h,d));
    struts.push({matrix:matrix.setPosition(x,PAD.height+y,z),color});
  }
  // Set the service tower behind the stand, clear of the launch axis.
  const steel = 0x465366, white = 0xd7e1e5, orange = 0xef6335;
  for (const z of [-7,-5]) {
    for (const x of [-12,-10]) beam(white,x,8,z,.24,16,.24);
    for (let i=0;i<8;i++) {
      beam(i%2 ? white : orange,-11,1+2*i,z,.18,2.8,.18,i%2 ? .785 : -.785);
      beam(steel,-11,2*i,z,2.4,.18,.24);
    }
  }
  for (const y of [0,4,8,12,16]) {
    beam(steel,-11,y,-6,3,.32,3);
    beam(orange,-11,y+.25,-6,3,.2,3);
  }
  beam(steel,-11,8,-6,.65,16,.65);
  beam(white,-11,18,-6,.13,4,.13);
  beam(orange,-11,20,-6,.45,.5,.45);
  for (const side of [-1,1]) {
    beam(steel,side*7,.4,-4,1.7,.8,1.7);
    beam(orange,side*7,1.2,-4,.7,.8,.7);
    beam(white,side*7,1.7,-4,.9,.2,.9);
  }
  const fittings = new THREE.InstancedMesh(new THREE.BoxGeometry(),surfaceMaterial('alloy'),struts.length);
  struts.forEach(({matrix,color},index) => {
    fittings.setMatrixAt(index,matrix);
    fittings.setColorAt(index,new THREE.Color(color));
  });
  stand.add(fittings);
  return stand;
}
