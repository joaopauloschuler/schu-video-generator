import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { both,steel,white,ink,seam,gold,blue,amber,cyan,lamp,red } from './universe-cabin-art.mjs';
import { residence } from './universe-city-works.mjs';
import { BLOCK } from './universe-city-plan.mjs';

function avenue(art,x,z,vertical) {
  const {box,beacon,pool}=art;
  function paving(tint,along,across,w,h,d,y) {
    if (vertical) box(tint,x+across,y,z+along,d,h,w);
    else box(tint,x+along,y,z+across,w,h,d);
  }
  paving(0x364052,0,0,40,.12,7.9,vertical?.058:.083);
  for (let n=-3;n<=3;n++) paving(white,n*4.5,0,1.94,.023,.14,.158);
  for (const side of both) {
    paving(steel,0,side*3.4,32,.14,1.26,.159);
    paving(amber,0,side*2.74,31.9,.023,.085,.166);
    for (const d of [-13,9]) {
      const a=x+(vertical?3.55:d)*side,b=z+(vertical?d:3.55)*side;
      box(ink,a,2.28,b,.19,4.49,.19);
      box(white,a,1.1,b,.32,1.66,.32);
      const dx=vertical?-side:0,dz=vertical?0:-side;
      box(blue,a+dx*.59,4.52,b+dz*.59,.37+Math.abs(dx),.28,.37+Math.abs(dz));
      box(lamp,a+dx,4.38,b+dz,.4,.17,.4);
      beacon(amber,a+dx,4.31,b+dz);
      pool(amber,a+dx*1.61,.25,b+dz*1.61,12);
    }
  }
}

function streets(art,plan) {
  const {west,east,north,south}=plan;
  for (let x=west;x<=east;x+=BLOCK) for (let z=north;z<=south;z+=BLOCK) {
    if (x<east) avenue(art,x+20,z,false);
    if (z<south) avenue(art,x,z+20,true);
    art.box(0x394053,x,.105,z,8,.102,8);
    for (const s of both) for (let i=-2;i<=2;i++) {
      art.box(steel,x+i*.84,.169,z+s*3.24,.41,.023,.77);
      art.box(steel,x+s*3.24,.169,z+i*.84,.77,.023,.41);
    }
  }
}

function districts(art,plan) {
  const {box,beacon,pool,pine}=art;
  const random=rng(135);
  for (const {x,z,residents} of plan.homes) {
    const tint=random()>.25?white:gold;
    const floors=Math.ceil(residents/7)+Math.floor(random()*3);
    box(ink,x,.087,z,13.6,.33,13.6);
    residence(art,x,z-2,floors,tint);
    box(steel,x,1.52,z+3,6.9,2.85,3.9);
    box(ink,x,2.99,z+3,7.77,.29,4.6);
    box(cyan,x,2.23,z+4.99,5.9,.44,.13);
    box(blue,x,.98,z+5,1.29,1.8,.18);
    beacon(cyan,x+2,2.2,z+5.18);
    pool(cyan,x,.3,z+6,7);
    for (const s of both) {
      if (plan.report.phase>=3) pine(x+s*5,.23,z+4,3+random()*3,1);
      else box(s===1?gold:white,x+s*5,1,z+4,1.84,1.8,2.93);
    }
  }
  for (let x=plan.west+20;x<plan.east;x+=BLOCK) for (let z=plan.north+20;z<plan.south;z+=BLOCK) {
    if (plan.sites.some(b=>b.x===x&&b.z===z)) continue;
    for (let i=0;i<28;i++) {
      const px=x+29*(random()-.5),pz=z+29*(random()-.5);
      if (plan.homes.some(b=>Math.abs(b.x-px)<8 && Math.abs(b.z-pz)<8)) continue;
      if (plan.report.phase>=3) pine(px,0,pz,(2+random()*6)*(plan.report.phase===3?.18:1),i%3);
      else art.rock(px,0,pz,.21+1.1*random()**3,0x72554c);
    }
  }
}

// A convoy winds around the outside of the built-up area. Tangent along
// each rounded corner comes from the same curve that places the vehicles.
function traffic(scene,art,plan) {
  const {west,east,north,south}=plan;
  const path=new THREE.CurvePath();
  const v=(x,z)=>new THREE.Vector2(x,z);
  const points=[v(west+4,south),v(east-4,south),v(east,south-4),v(east,north+4),
    v(east-4,north),v(west+4,north),v(west,north+4),v(west,south-4)];
  for (let i=0;i<8;i+=2) {
    const a=points[i],b=points[i+1],c=points[(i+2)%8];
    path.add(new THREE.LineCurve(a,b));
    path.add(new THREE.QuadraticBezierCurve(b,i%4?v(b.x,c.y):v(c.x,b.y),c));
  }
  const kit=art.kit,bins=kit.bins();
  kit.materials.headlamp=new THREE.MeshBasicMaterial({vertexColors:true});
  function add(tint,geometry,x,y,z) {
    bins.add([lamp,red,cyan].includes(tint)?'headlamp':'paint',geometry.translate(x,y,z),
      {tint:new THREE.Color(tint).toArray()});
  }
  const box=(tint,x,y,z,w,h,d)=>add(tint,new THREE.BoxGeometry(w,h,d),x,y,z);
  box(ink,0,.51,0,1.55,.51,3.42);
  box(white,0,.94,0,1.69,.6,3.23);
  box(gold,0,1.47,-.67,1.48,.69,1.59);
  box(blue,0,1.43,.89,1.51,.62,1.24);
  box(steel,0,1.8,.86,1.69,.16,1.45);
  box(cyan,0,1.86,.92,.84,.15,.41);
  for (const s of both) {
    box(lamp,.59*s,.87,1.64,.41,.19,.09);
    box(red,.59*s,.87,-1.64,.41,.19,.09);
    for (const axle of [-1,0,1]) {
      add(seam,new THREE.CylinderGeometry(.39,.39,.29,12).rotateZ(Math.PI/2),.83*s,.43,1.13*axle);
      add(steel,new THREE.CylinderGeometry(.22,.22,.31,12).rotateZ(Math.PI/2),.83*s,.43,1.13*axle);
    }
  }
  const truck=bins.group('Local transport');
  const shine=new THREE.Mesh(new THREE.PlaneGeometry(5,7).rotateX(-Math.PI/2),
    new THREE.MeshBasicMaterial({color:0xffdd97,transparent:true,depthWrite:false,map:art.glow,blending:THREE.AdditiveBlending}));
  shine.position.z=2.4;
  truck.add(shine);
  const fleet=Array.from({length:Math.min(8,Math.ceil(plan.report.population/28))},()=>truck.clone());
  scene.add(...fleet);
  const length=path.getLength();
  return t=>fleet.forEach((truck,i)=>{
    const u=(t*6/length+i/fleet.length)%1;
    const p=path.getPoint(u),heading=path.getTangent(u);
    truck.position.set(p.x,.22,p.y);
    truck.rotation.y=Math.atan2(heading.x,heading.y);
  });
}

export function neighborhoods(scene,art,plan) {
  streets(art,plan);
  districts(art,plan);
  return traffic(scene,art,plan);
}
