import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { texture } from './airfield.mjs';
import { PROXIMA_PAD, PROXIMA_STRIP } from './proxima-world.mjs';
import { outpostSite, obscuresRover } from './proxima-camera.mjs';
import { runningLight } from './titan-floatplane.mjs';

const { halfLength, halfWidth } = PROXIMA_STRIP;
const TAU = Math.PI*2;

function mount(parent,object,x,h,z,pitch=0,roll=0) {
  object.position.set(x,h,z);
  object.rotation.set(pitch,0,roll);
  parent.add(object);
  return object;
}

function power(kit,glow) {
  const plant = new THREE.Group();
  mount(plant,kit.container({ size:[3,2.5,3.5] }),0,1.31,0);
  mount(plant,kit.truss({ length:4.5, width:.88 }),0,4.78,0);
  const wings = [];
  for (const side of [-1,1]) {
    const wing = kit.solarWing({ panels:3,size:[3.2,5.1],track:false,deployable:true });
    mount(plant,wing,side*.42,5.51,0,-.58,side>0 ? 0 : Math.PI);
    wings.push(wing);
    runningLight(plant,glow,0x5bffff,2,side*1.2,2,1.86);
  }
  runningLight(plant,glow,0xff6039,3,0,7.1,0);
  return { object:plant, deploy(fraction) {
    for (const wing of wings) wing.userData.deploy(fraction);
  } };
}

export function shelter(kit,glow) {
  const habitat = new THREE.Group();
  mount(habitat,kit.hull({ radius:6.1, length:2.8, windows:{ count:22,lit:1,size:[.92,.63] },
    stripe:.36, greebles:.7 }),0,1.46,0);
  mount(habitat,kit.hull({ shape:'nose',radius:5.98,length:4.4,frames:false }),0,5.05,0);
  const ribs = kit.bins();
  for (let i=0;i<12;i++) {
    const rib = new THREE.TorusGeometry(6,.074,6,28,Math.PI/2).scale(1,.74,1);
    ribs.add('steel',rib.rotateY(i*TAU/12).translate(0,2.85,0));
  }
  habitat.add(ribs.group('Dome ribs'));
  mount(habitat,kit.cupola({ radius:1.9 }),0,7,0);
  mount(habitat,kit.airlock({ radius:1.41,length:3 }),0,1.48,7,Math.PI/2);
  mount(habitat,kit.antenna({ kind:'helix',length:2.33 }),3.8,5.88,0);
  for (const x of [-1.33,1.33]) runningLight(habitat,glow,0x64ffef,3,x,1.66,8.44);
  return { object:habitat };
}

function laboratory(kit,glow) {
  const lab = new THREE.Group();
  mount(lab,kit.hull({ radius:2.65,length:12, stripe:.84,bands:4,rails:8,
    windows:{ count:11,rows:3,lit:1 } }),0,2.81,0,0,Math.PI/2);
  mount(lab,kit.airlock({ radius:1.32,length:2.1 }),-2,1.46,3.14,Math.PI/2);
  mount(lab,kit.truss({ length:3,width:1.7 }),2.41,6.64,0);
  mount(lab,kit.dish({ diameter:7.25,gimbal:false }),2.41,8,0,.94,.42);
  mount(lab,kit.cupola({ radius:1.5 }),-3.7,5.12,0);
  runningLight(lab,glow,0xff3851,3,2.44,7.82,.91);
  return { object:lab };
}

function pavement() {
  const random = rng(621);
  const map = texture(512,2048,ctx => {
    ctx.translate(256,1024);
    ctx.scale(256/halfWidth,1024/halfLength);
    ctx.fillStyle = '#34364a';
    ctx.fillRect(-halfWidth,-halfLength,halfWidth*2,halfLength*2);
    ctx.fillStyle = '#ffffff35';
    for (let i=0;i<25000;i++) ctx.fillRect((random()-.5)*36,(random()-.5)*240,.08,.33);
    ctx.fillStyle = '#060e2985';
    for (let i=-4;i<=4;i++) ctx.fillRect(i*4,-halfLength,.07,halfLength*2);
    for (let z=-halfLength;z<halfLength;z+=12) ctx.fillRect(-halfWidth,z,halfWidth*2,.11);
    ctx.fillStyle = '#fffcea';
    for (let i=-6;i<=6;i++) ctx.fillRect(-.27,10*i-2.5,.54,5);
    for (const number of ['36','18']) {
      ctx.fillRect(-16.6,-halfLength,.49,halfLength*2);
      for (let i=-6;i<=6;i++) if (i) ctx.fillRect(2.3*i-.64,halfLength-13,1.28,10);
      ctx.font = 'bold 13px monospace';
      ctx.textAlign = 'center';
      ctx.fillText(number,0,85);
      ctx.rotate(Math.PI);
    }
  });
  const strip = new THREE.Mesh(new THREE.PlaneGeometry(2*halfWidth,2*halfLength),
    new THREE.MeshLambertMaterial({ map, emissiveMap:map, emissive:0x53597d }));
  strip.receiveShadow = true;
  return strip;
}

function airfield(scene,glow) {
  const surface = mount(scene,pavement(),0,.025,0,-Math.PI/2);
  const rows = 25;
  const stakes = new THREE.InstancedMesh(new THREE.CylinderGeometry(.065,.12,1.16,8),
    new THREE.MeshLambertMaterial({ color:0xff9828 }),2*rows);
  const lamps = new THREE.InstancedMesh(new THREE.SphereGeometry(.18,8,6),
    new THREE.MeshBasicMaterial(),2*rows);
  const points = [], colors = [];
  for (let i=0;i<rows;i++) for (const side of [-1,1]) {
    const x = side*halfWidth, z = halfLength*(1-2*i/(rows-1));
    const color = new THREE.Color(i===0 || i===rows-1 ? 0xff503b : 0x86faff);
    const index = points.length/3;
    points.push(x,1.18,z);
    colors.push(...color.toArray());
    stakes.setMatrixAt(index,new THREE.Matrix4().makeTranslation(x,.58,z));
    lamps.setMatrixAt(index,new THREE.Matrix4().makeTranslation(x,1.18,z));
    lamps.setColorAt(index,color);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(points,3));
  geometry.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));
  stakes.frustumCulled = lamps.frustumCulled = false;
  const light = new THREE.Points(geometry,new THREE.PointsMaterial({ vertexColors:true, map:glow,
    size:4.6,depthWrite:false,transparent:true,blending:THREE.AdditiveBlending }));
  const survey = new THREE.Mesh(new THREE.PlaneGeometry(.43,1),new THREE.MeshBasicMaterial({ color:0x85ffca }));
  survey.rotation.x = -Math.PI/2;
  scene.add(lamps,stakes,light,survey);
  return f => {
    const length = f.surveyY+halfLength;
    surface.visible = f.base===5 || (f.base===4 && length===2*halfLength && f.work>0);
    const paved = f.base===5 ? 1 : f.work;
    surface.scale.y = paved;
    surface.position.z = halfLength*(1-paved);
    survey.visible = f.base===4 && length>0;
    survey.scale.y = length;
    survey.position.set(0,.012,halfLength-length/2);
    lamps.count = stakes.count = f.base>=4 ? 2*(1+Math.floor((rows-1)*length/(2*halfLength))) : 0;
    geometry.setDrawRange(0,lamps.count);
  };
}

/** Build to the north of each work point. Keep the work lane clear in both directions. */
export function proximaOutpost(scene,kit,glow,contact) {
  const { x,y,radius } = PROXIMA_PAD;
  const pad = new THREE.Mesh(new THREE.RingGeometry(radius-.41,radius,72),
    new THREE.MeshBasicMaterial({ color:0x61ffd7 }));
  mount(scene,pad,x,.056,-y,-Math.PI/2);
  for (let i=0;i<8;i++) runningLight(pad,glow,0x73ffdc,2.5,
    radius*Math.cos(i*TAU/8),radius*Math.sin(i*TAU/8),.14);
  const marker = new THREE.Mesh(new THREE.RingGeometry(.981,1,72),
    new THREE.MeshBasicMaterial({ color:0xffc355 }));
  mount(scene,marker,0,.093,0,-Math.PI/2);
  const works = [power,shelter,laboratory].map((build,i) => {
    const { x,y } = outpostSite(i);
    const { object,deploy } = build(kit,glow);
    mount(scene,object,x,0,-y);
    contact(object,i===0 ? 8 : 19,i===1 ? 19 : 11);
    return (f,shot) => {
      const built = f.base>i ? 1 : f.base===i ? f.work : 0;
      object.visible = built>0 && !obscuresRover(f,shot,x,y,9);
      if (!object.visible) return;
      object.scale.y = .08+.92*THREE.MathUtils.smoothstep(built,0,1);
      deploy?.(built);
    };
  });
  const pave = airfield(scene,glow);
  return (f,p,shot) => {
    for (const update of works) update(f,shot);
    pave(f);
    marker.visible = f.stage==='proximaRover';
    marker.position.set(p.x,.093,-p.y);
    marker.scale.setScalar(p.radius);
    marker.material.color.setHex(p.inside ? 0x71ffe3 : 0xffc355);
  };
}
