import * as THREE from '../../src/vidgen/data/three/three.core.js';
import { rng } from '../../src/vidgen/data/web/modules/music-time.js';
import { BEAMS } from './universe-stellar.mjs';

const vector=(x,y,z)=>new THREE.Vector3(x,y,z);
const TAU=2*Math.PI;
const cyan=0x8cf4ff, gold=0xffc565;
const scatter={transparent:true,blending:THREE.AdditiveBlending,depthWrite:false};

function mesh(parent,geometry,material,position) {
  const object=new THREE.Mesh(geometry,material);
  if (position) object.position.copy(position);
  parent.add(object);
  return object;
}

function glow(parent,map,color,size,position) {
  const light=new THREE.Sprite(new THREE.SpriteMaterial({...scatter,map,color}));
  light.scale.setScalar(size);
  light.position.copy(position);
  parent.add(light);
  return light;
}

function trace(parent,path,color,radius,opacity) {
  mesh(parent,new THREE.TubeGeometry(path,90,radius,6,false),
    new THREE.MeshBasicMaterial({...scatter,color,opacity}));
}

function copies(parent,geometry,material,n,place) {
  const batch=new THREE.InstancedMesh(geometry,material,n);
  const piece=new THREE.Object3D();
  for (let i=0;i<n;i++) {
    place(piece,i);
    piece.updateMatrix();
    batch.setMatrixAt(i,piece.matrix);
  }
  parent.add(batch);
  return batch;
}

// Equal radial scale throughout the planetary cutaway. Local sites are spread for legibility.
const site=target=>({
  city:vector(.55,-.08,1),lake:vector(.03,.68,1),grove:vector(-.66,.24,1),
})[target].setLength(59);

function reticle(parent,map,point,color) {
  glow(parent,map,color,37,point);
  for (const radius of [4,7]) {
    const hoop=mesh(parent,new THREE.TorusGeometry(radius,.35,6,44),
      new THREE.MeshBasicMaterial({color}),point);
    hoop.lookAt(point.clone().multiplyScalar(2));
  }
}

function intercept(parent,map,plan,animate) {
  const high=plan.type==='ring',burn=plan.course==='burn';
  const start=vector(119,82,24),stop=high?vector(70,0,54):site('lake');
  const path=new THREE.CubicBezierCurve3(start,
    burn?vector(64,72,48):vector(171,13,84),
    high?vector(104,0,15):vector(86,11,101),stop);
  trace(parent,path,cyan,.34,.85);
  trace(parent,path,cyan,1.35,.14);
  reticle(parent,map,stop,cyan);
  const progress=plan.progress??0;
  const ice=new THREE.Group(),p=path.getPointAt(progress);
  ice.position.copy(p);
  ice.quaternion.setFromUnitVectors(vector(1,0,0),path.getTangentAt(progress).negate());
  parent.add(ice);
  const nucleus=cometIce(ice,map);
  const tracer=glow(parent,map,0xe1ffff,19,p);
  animate.push(t=>{
    nucleus.rotation.x=t*.7;
    path.getPointAt(progress+(1-progress)*(t*.31%1),tracer.position);
  });
}

/** Comet nucleus and dust tail along local +X. */
export function cometIce(ice,map) {
  const nucleus=mesh(ice,new THREE.IcosahedronGeometry(7,1),
    new THREE.MeshStandardMaterial({color:0xb7e5ff,flatShading:true,roughness:.8}));
  nucleus.scale.set(1.34,.84,1);
  const random=rng(819);
  const pos=nucleus.geometry.attributes.position;
  for (let i=0;i<pos.count;i++) {
    const v=vector(pos.getX(i),pos.getY(i),pos.getZ(i));
    v.multiplyScalar(1+.19*Math.sin(v.x+v.z)*Math.cos(v.y));
    pos.setXYZ(i,v.x,v.y,v.z);
  }
  const tail=[];
  for (let i=0;i<780;i++) {
    const k=random(),d=k*57;
    tail.push(d,(random()-.5)*(6+16*k),d*.21+(random()-.5)*(8+14*k));
  }
  const plume=new THREE.BufferGeometry();
  plume.setAttribute('position',new THREE.Float32BufferAttribute(tail,3));
  ice.add(new THREE.Points(plume,new THREE.PointsMaterial({...scatter,size:2.8,map,color:cyan,opacity:.61})));
  glow(ice,map,cyan,74,vector(0,0,0));
  return nucleus;
}

function iceRing(parent,solid,animate) {
  const random=rng(321),width=17;
  const cloud=new THREE.Group();
  parent.add(cloud);
  for (const [r,w,color,opacity] of [[76,2,0x7197ba,.45],[78.4,6.2,0x86b9d4,.77],
    [85.6,2,0xd9ffff,.97],[87.9,4.6,0x7394b1,.58],[94,1,cyan,.66]]) {
    mesh(cloud,new THREE.RingGeometry(r,r+w,160),
      new THREE.MeshBasicMaterial({side:THREE.DoubleSide,color,transparent:true,opacity:solid?opacity:opacity*.2,depthWrite:false})).rotation.x=-Math.PI/2;
  }
  if (!solid) return;
  copies(cloud,new THREE.DodecahedronGeometry(1),new THREE.MeshStandardMaterial({
    color:0xbbdeff,flatShading:true,
  }),1050,(p,i)=>{
    const a=i*2.4,r=76+width*random();
    p.position.set(Math.cos(a)*r,(random()-.5)*2,Math.sin(a)*r);
    p.rotation.set(a,i,0);
    p.scale.setScalar(.17+random()**4*1.36);
  });
  animate.push(t=>{ cloud.rotation.y=t*.052; });
}

function mirrors(parent,map,plan) {
  const p=site(plan.target);
  reticle(parent,map,p,gold);
  const progress=plan.progress??1;
  for (let j=0;j<3;j++) {
    const at=vector(62+j*28,83-j*28,66-j*7);
    const frame=new THREE.Group();
    frame.position.copy(at);
    frame.rotation.set(-.4,-.34,.25+j*.18);
    parent.add(frame);
    const built=progress*3>j;
    mirrorPetals(frame,map,built);
    const line=new THREE.LineCurve3(at,p);
    trace(parent,line,gold,.37,.9);
    trace(parent,line,gold,2,.11);
  }
}

/** Honeycomb reflector or empty mounting frame. */
export function mirrorPetals(frame,map,built) {
  const surface=new THREE.MeshStandardMaterial({
    color:built?0xffca65:0x456380,metalness:.36,roughness:.29,
    emissive:built?0x944612:0x0c2845,flatShading:true,
  });
  copies(frame,new THREE.CylinderGeometry(4.4,4,1.1,6),surface,7,(m,i)=>{
    const a=(i-1)*TAU/6;
    m.position.set(i?8.1*Math.cos(a):0,i?8.1*Math.sin(a):0,0);
    m.rotation.set(Math.PI/2,0,Math.PI/6);
  });
  mesh(frame,new THREE.TorusGeometry(13,.66,5,42),new THREE.MeshStandardMaterial({color:0xd9ebff}));
  glow(frame,map,built?gold:cyan,38,vector(3,3,1.1));
}

/** Populate each collector orbit in commissioning order. */
export function swarm(parent,map,plan,animate,distant=false) {
  if (!distant) glow(parent,map,gold,230,vector(0,0,0));
  plan.beams.forEach((role,i)=>{
    const lane=new THREE.Group(),orbit=new THREE.Group();
    if (distant) lane.rotation.set([.11,-.28,.36][i],0,[-.28,.52,-.79][i],'ZXY');
    else lane.rotation.set([.06,.51,-.73][i],0,[-.23,.73,-.92][i]);
    lane.add(orbit);
    parent.add(lane);
    const r=68+i*20,color=BEAMS[role].color,n=96+i*30;
    const assembling=distant && plan.progress*3>=i && plan.progress*3<i+1;
    if (!distant || assembling) mesh(lane,new THREE.TorusGeometry(r,distant?.4:.23,5,156),
      new THREE.MeshBasicMaterial({...scatter,color,opacity:.72,fog:false})).rotation.x=Math.PI/2;
    const built=Math.floor(n*THREE.MathUtils.clamp((plan.progress??1)*3-i,0,1));
    if (assembling) {
      const a=TAU*(built+.12)/n;
      const yard=mesh(orbit,new THREE.BoxGeometry(4.8,10,3),
        new THREE.MeshBasicMaterial({color:gold,fog:false,transparent:true}),
        vector(r*Math.sin(a),0,r*Math.cos(a)));
      yard.rotation.y=a;
    }
    if (built) {
      const material=distant?new THREE.MeshBasicMaterial({color:0x111e32,fog:false,transparent:true}):
        new THREE.MeshStandardMaterial({color:0x3e576f,metalness:.52,roughness:.36});
      const place=(p,j)=>{
        const a=TAU*(j+.12)/n;
        if (distant) p.scale.set(.84,.65,.85);
        p.rotation.set(0,a,0);
        p.position.set(r*Math.sin(a),0,r*Math.cos(a));
      };
      copies(orbit,new THREE.BoxGeometry(3.65,7,.95),material,built,place);
      const rim=new THREE.MeshBasicMaterial({color,fog:false,transparent:distant});
      copies(orbit,new THREE.BoxGeometry(3.5,distant?1.85:.96,1.21),rim,built,(p,j)=>{
        place(p,j); p.position.y=2.75*p.scale.y;
      });
      if (!distant) copies(orbit,new THREE.BoxGeometry(2.45,4.2,1.1),
        new THREE.MeshStandardMaterial({color,emissive:color,emissiveIntensity:.24}),built,place);
    }
    animate.push(t=>{orbit.rotation.y=t*(.115-i*.025);});
  });
}

/** Preview or animate a paid project. Resources belong to the returned model except the shared flare. */
export function engineeringModel(report,plan,map) {
  const object=new THREE.Group(),animate=[];
  const {stellar}=report;
  const solar=plan.type==='swarm';
  if (solar) swarm(object,map,plan,animate);
  else {
    const ring=plan.type==='ring'?plan:stellar.ring;
    if (ring) iceRing(object,ring.progress==null || ring.online,animate);
    if (plan.type==='mirror') mirrors(object,map,plan);
    if (plan.type==='reservoir' || plan.type==='ring') {
      if (!plan.online) intercept(object,map,plan,animate);
      else if (plan.type==='reservoir') reticle(object,map,site('lake'),cyan);
    }
  }
  return animation(object,animate);
}

/** Own the mesh buffers and materials, leaving the shared sprite, texture and flare alone. */
export function animation(object,animate) {
  return {
    object,turn(t) { for (const fn of animate) fn(t); },
    dispose() {
      object.removeFromParent();
      object.traverse(o=>{
        if (o.isInstancedMesh) o.dispose();
        if (!o.isSprite) o.geometry?.dispose();
        o.material?.dispose();
      });
    },
  };
}
