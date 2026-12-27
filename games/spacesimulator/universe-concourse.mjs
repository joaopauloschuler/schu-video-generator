import * as THREE from 'three';
import { both,cabinArt,steel,white,ink,seam,gold,blue,amber,cyan,lamp } from './universe-cabin-art.mjs';
import { rack } from './universe-fittings.mjs';
import { shipDisplay } from './universe-observation.mjs';
import { CONCOURSE, FRONT } from './universe-city-life.mjs';
import { counter, laboratory, gantry, specimens, steam } from './universe-city-fittings.mjs';

function storefront(art,{id,x,width,title}) {
  const {box,beacon,pool}=art;
  const hall=id==='hangar', cafe=id==='cafe';
  const h=hall?7.9:4.74,back=hall?.16:5.18;
  const len=FRONT-back,z=FRONT-len*.5,tint=cafe?amber:cyan;
  box(seam,x,h,z,width,.37,len);
  box(blue,x,h/2,back,width,h,.25);
  box(steel,x,.39,z,width,.09,len);
  const count=hall?10:5;
  for (let i=0;i<count;i++) {
    const a=x+width*((i+.5)/count-.5);
    box(i%2===0?blue:0x324e65,a,.445,z,width/count-.018,.04,len);
    box(blue,a,h-.21,z,width/count-.046,.14,len);
  }
  for (const side of both) {
    const edge=x+side*(width/2-.09);
    box(ink,edge,h/2,z,.19,h,len);
    for (let dz=0;dz<len;dz+=2.42) {
      box(blue,edge-side*.07,h/2,back+dz,.16,h,.28);
      box(white,edge-side*.08,.71,back+dz,.15,.37,.31);
    }
    box(tint,x+side*.95,.48,z,.028,.027,len);
    for (const y of [h-.52,h-.38]) box(lamp,x+side*width*.29,y,z,.17,.12,len);
    const span=width*.5-1.16,mid=x+side*(1.16+span/2);
    for (const y of [.69,3.18]) {
      box(blue,mid,y,FRONT,span,.53,.16);
      box(steel,mid,y+.21,FRONT,span,.083,.26);
    }
    const panes=hall?4:2;
    for (let i=1;i<=panes;i++) box(steel,x+side*(1.16+span*i/panes),1.96,FRONT,.085,2.87,.16);
    box(white,x+side*1.08,1.91,FRONT,.26,3.12,.36);
    box(tint,x+side*.976,1.91,FRONT+.2,.053,2.61,.04);
    box(gold,x+side*1.137,.98,FRONT+.187,.19,.44,.05);
    beacon(tint,x+side*1.17,2.97,FRONT+.24);
    box(steel,edge,h*.5,FRONT,.23,h,.42);
  }
  box(ink,x,(h+3.21)*.5,FRONT,width,h-3.21,.24);
  box(cafe?gold:white,x,3.84,FRONT+.17,width,.96,.32);
  box(seam,x,3.84,FRONT+.33,5.1,.92,.11);
  box(blue,x,4.46,FRONT+.39,width,.28,1.62);
  box(tint,x,4.41,FRONT+1.21,width-.24,.08,.061);
  box(lamp,x,4.28,FRONT+.96,4.87,.08,.21);
  art.sign(title,x,3.85,FRONT+.399,4.7);
  box(steel,x,.25,FRONT+.4,2.16,.22,1.38);
  pool(tint,x,.48,FRONT+.53,7);
}

function wing(art,s) {
  return art.build('Threshold '+s,({box})=>{
    box(steel,[.956,2.88,.125],[0,1.86,0]);
    box(blue,[.865,2.69,.162],[0,1.88,0]);
    box(ink,[.56,.73,.19],[0,2.13,0]);
    box(cyan,[.41,.04,.195],[0,2.43,0]);
    box(gold,[.086,.58,.2],[-s*.34,1.42,0]);
    for (let k=0;k<4;k++) box(ink,[.41,.038,.176],[0,.77+.085*k,0]);
  });
}

function fit(art,group,type,x,z,scale=1.85) {
  const unit=art.build(type,b=>rack(b,type));
  unit.scale.setScalar(scale);
  unit.position.set(x-.69*scale,.46+.75*scale,z+.695*scale);
  group.add(unit);
}

function interior(art,place,plan,ship,blueprint) {
  const group=new THREE.Group();
  group.position.x=place.x;
  const doors=both.map(s=>wing(art,s));
  const hall=place.id==='hangar',cafe=place.id==='cafe';
  const light=new THREE.PointLight(cafe?0xffc889:0xb2e8ff,hall?100:37,hall?16:10);
  light.position.set(0,hall?5.2:3.48,hall?9.37:10.82);
  group.add(...doors,light);
  let animate;
  if (hall) {
    const craft=shipDisplay(ship,blueprint,9.3,5.15);
    craft.position.set(0,3.46,5.97);
    craft.rotation.y=2.43;
    group.add(craft,art.build(place.id,b=>gantry(b,blueprint.name.split(' • ')[0])));
    for (const s of both) {
      fit(art,group,'cargo',5.9*s,9.1);
      fit(art,group,'airlock',5.9*s,7.91);
    }
  } else if (cafe) {
    group.add(art.build(place.id,b=>counter(b,plan)));
    for (const x of [-2.4,-1.42,1.42,2.4]) fit(art,group,'greenhouse',x,5.93,2.1);
    animate=steam(art,group);
  } else {
    group.add(art.build(place.id,b=>laboratory(b,plan)));
    for (const x of [-2.68,-1.45,1.45,2.68]) fit(art,group,'science',x,6.22,2.38);
    animate=specimens(art,group,plan);
  }
  let open=0,previous;
  return {group,update(pose,camera,t) {
    const dx=camera.position.x-place.x,dz=camera.position.z-FRONT;
    const entered=pose.room===place.id;
    group.visible=entered||(!pose.room && Math.hypot(dx,dz,camera.position.y)<26);
    if (!group.visible) return;
    const near=entered || (pose.view==='street' && Math.abs(dx)<1.9 && Math.abs(dz)<3.2);
    open=entered?1:THREE.MathUtils.damp(open,near?1:0,9,Math.min(.16,t-(previous??t)));
    previous=t;
    doors.forEach((door,i)=>door.position.set(both[i]*(.483+.93*open),0,FRONT-.09));
    animate?.(t);
  }};
}

export function concourse(scene,city,plan,ship,blueprint) {
  const art=cabinArt(),building=new THREE.Group();
  const rooms=CONCOURSE.map(place=>{
    storefront(city,place);
    const room=interior(art,place,plan,ship,blueprint);
    building.add(room.group);
    return room;
  });
  const lift=art.build('Glass lift',({box,rod})=>{
    for (const side of both) {
      box(steel,[.062,3.05,.13],[1.63*side,-.19,-1.33]);
      box(cyan,[.025,2.87,.021],[1.59*side,-.19,-1.26]);
      rod(gold,[1.63*side,-.76,-1.21],[1.63*side,-.76,.99],.036);
    }
    box(ink,[3.34,.13,2.81],[0,-1.59,0]);
    rod(steel,[-1.67,-.76,-1.22],[1.67,-.76,-1.22],.043);
    rod(lamp,[-1.67,1.06,-1.26],[1.67,1.06,-1.26],.049);
  });
  building.add(lift);
  scene.add(building);
  return {update(pose,camera,t) {
    lift.visible=!!pose.lift;
    if (lift.visible) {
      lift.position.copy(camera.position);
      lift.rotation.y=pose.yaw;
    }
    for (const room of rooms) room.update(pose,camera,t);
  },dispose() {
    building.removeFromParent();
    art.dispose();
  }};
}
