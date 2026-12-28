import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { amber,cyan,ink,steel,gold,white,both } from './universe-cabin-art.mjs';
import { meadow } from './universe-forest.mjs';
import { FORK,STOPS,VENT,INLET,WATER,garage,nearTrail,range } from './universe-surface.mjs';

function wayposts(art,plan,field) {
  const dock=garage(plan);
  for (const b of [dock,...Object.values(STOPS)]) {
    const n=Math.ceil(range(b,FORK)/27);
    const angle=Math.atan2(b.x-FORK.x,b.z-FORK.z);
    for (let i=1;i<=n;i++) for (const side of both) {
      const x=FORK.x+(b.x-FORK.x)*i/n+side*5.7*Math.cos(angle);
      const z=FORK.z+(b.z-FORK.z)*i/n-side*5.7*Math.sin(angle);
      const y=field.height(x,z);
      const h=i===n?3.3:1.13;
      art.box(ink,x,y+h*.43,z,.22,h*1.23,.22);
      art.box(i===n?gold:white,x,y+h*.75,z,.26,h*.38,.26);
      const color=i===n?amber:cyan;
      art.box(color,x,y+h,z,.35,.28,.35);
      art.beacon(color,x,y+h,z);
    }
  }
  const {x,z}=STOPS.pass,y=field.height(x-8,z);
  for (const s of both) art.box(steel,x-8+s*.58,y+4,z,.15,9,.15,0,0,s*.11);
  art.hoop(cyan,x-8,y+8,z,1.51);
  art.beacon(amber,x-8,y+9.51,z);
}

function grove(art,field,random,forest) {
  const p=STOPS.grove;
  for (let i=0;i<forest.plants;i++) {
    const a=i*2.4,r=7+random()*49;
    const x=p.x+Math.cos(a)*r,z=p.z+Math.sin(a)*r;
    if (meadow({x,z})||nearTrail({x,z})||field.wet(x,z)) continue;
    const y=field.bed(x,z),h=4+random()**2*11;
    field.obstacle(x,z,.063*h);
    art.part('pine',0x263146,x,y+.43*h,z,h*.073,h,h*.073);
    const glow=i%4?forest.tint:cyan;
    const w=.16*h*forest.spread;
    for (let j=0;j<6;j++) {
      const yaw=j*1.047+a,dx=Math.sin(yaw),dz=Math.cos(yaw);
      const u=x+w*dx,v=z+w*dz;
      art.part('rock',j%2?0x296675:0x52468b,u,y+.83*h,v,w*.45,w*1.75,w*.37,.78,yaw);
      art.beacon(glow,u+dx*w,y+.99*h,v+dz*w);
    }
    for (let j=0;j<3;j++) {
      const k=h*(.53+.18*j);
      const dx=Math.sin(2.1*j+a),dz=Math.cos(2.1*j+a);
      const u=x+dx*k*.13,v=z+dz*k*.13;
      art.part('rock',j===1?0x247985:0x464588,u,y+k,v,k*.31,k*.111,k*.29,-dz*.26,0,dx*.26);
      art.part('dome',i%4?cyan:amber,u,y+k*.965,v,k*.252,k*.062,k*.27,-dz*.26,0,dx*.26);
      art.beacon(glow,u,y+k*.94,v);
    }
    art.pool(glow,x,y+.13,z,h);
  }
}

// Cyan collection basins float clear of the rover approach on the south shore.
function reservoir(art,field) {
  for (let i=0;i<9;i++) {
    const a=(i-4)*.56;
    const x=INLET.x+35*Math.sin(a),z=INLET.z-35*Math.cos(a);
    const y=WATER,r=i===4?6:3.65;
    field.obstacle(x,z,r);
    art.drum(steel,x,y+.4,z,r,1.35);
    art.drum(white,x,y+1.16,z,r*.92,.33);
    art.drum(ink,x,y+1.36,z,r*.8,.13);
    art.hoop(cyan,x,y+1.48,z,r*.68,true);
    art.drum(gold,x,y+1.79,z,r*.29,1.4);
    art.part('dome',white,x,y+2.45,z,r*.29,r*.25,r*.29);
    const h=i===4?14:4.5;
    art.drum(steel,x,y+h*.5,z,.19,h);
    art.drum(cyan,x,y+h,z,.36,1.73);
    art.beacon(cyan,x,y+h,z);
    art.pool(cyan,x,y+.1,z,r*5);
  }
}

function steam(scene,art,field,random) {
  const {x,z}=VENT,y=field.height(x,z);
  field.obstacle(x,z,3.32);
  for (let i=0;i<22;i++) {
    const a=i*2.4,r=1.85+random()*1.39;
    art.rock(x+Math.sin(a)*r,y+.44,z+Math.cos(a)*r,.58+random()*.93,i%2?0x7f4634:0x382f46);
  }
  art.drum(amber,x,y+.68,z,1.98,.86);
  art.beacon(amber,x,y+1.25,z);
  const steam=new THREE.BufferGeometry();
  const pos=new THREE.BufferAttribute(new Float32Array(84*3),3);
  steam.setAttribute('position',pos);
  const cloud=new THREE.Points(steam,new THREE.PointsMaterial({
    map:art.glow,size:16,color:0xd1f4ff,opacity:.42,depthWrite:false,transparent:true,
  }));
  cloud.frustumCulled=false;
  scene.add(cloud);
  return t=>{
    for (let i=0;i<pos.count;i++) {
      const k=(i/pos.count+t*.23)%1;
      pos.setXYZ(i,x+Math.sin(7*i+t)*k*3.6+k*k*9,y+1+24*k,z+Math.cos(4*i+t)*k*4.72);
    }
    pos.needsUpdate=true;
  };
}

export function trailLandmarks(scene,art,plan,field,forest) {
  const bins=new Map(),key=(x,z)=>Math.floor(x/9)+Math.floor(z/9)*512;
  field.obstacle=(x,z,r)=>{
    for (let a=-9;a<=9;a+=9) for (let b=-9;b<=9;b+=9) {
      const id=key(x+a,z+b);
      if (!bins.has(id)) bins.set(id,[]);
      bins.get(id).push({x,z,r});
    }
  };
  field.blocked=(x,z,r)=>bins.get(key(x,z))?.some(p=>(x-p.x)**2+(z-p.z)**2<(r+p.r)**2);
  const random=rng(plan.world==='mars'?641:571);
  wayposts(art,plan,field);
  if (field.reservoir) reservoir(art,field);
  grove(art,field,random,forest);
  return steam(scene,art,field,random);
}
