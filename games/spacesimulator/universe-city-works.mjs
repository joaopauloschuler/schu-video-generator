import { shelter } from './proxima-outpost.mjs';
import { both,steel,white,ink,seam,gold,blue,amber,cyan,lamp,red } from './universe-cabin-art.mjs';

const tau=Math.PI*2;

function hub(scene,art,accent) {
  const {box,drum,beacon,part,glow,kit}=art;
  // Stacked dispatch floors and an overhanging glass control room.
  const x=-7,z=-4;
  for (const [tint,r,h,y] of [
    [steel,8,2,1.2],[ink,6.7,6,5],[white,6.91,.6,7.6],[gold,4.7,12,13],
    [blue,5.3,.7,17.2],[accent,4.9,.3,16.6],[ink,6.2,1.5,19.4],
    [white,6.65,.64,20.2],[seam,6,2.75,21.7],[white,6.78,.79,23.1],
    [steel,4.9,1.12,23.9],[ink,3.4,1,24.8],[gold,1.37,2,26],
    [white,.23,9,31],[red,.31,.69,35.6],
  ]) drum(tint,x,y,z,r,h);
  for (let i=0;i<24;i++) {
    const a=i*tau/24;
    const bay=(tint,r,y,w,h,d)=>box(tint,x+r*Math.sin(a),y,z+r*Math.cos(a),w,h,d,a);
    bay(i%4?lamp:accent,6,21.7,1.25,1.57,.16);
    bay(steel,6.76,5.1,1,5.2,.48);
    if (!(i%3)) {
      bay(white,4.75,12,.77,8.7,.53);
      bay(amber,6.6,20.25,.53,.31,.25);
    }
  }
  beacon(red,x,35.96,z);
  for (const s of both) {
    box(ink,x+s*1.65,27,z,.18,7,.26);
    box(cyan,x+s*1.65,30.61,z,.27,.33,.27);
  }
  // The same pressurised shelter used on the Proxima surface mission.
  const dome=shelter(kit,glow).object;
  dome.position.set(-7.7,4.92,9.9);
  dome.scale.setScalar(.81);
  scene.add(dome);
  box(steel,-7.7,4.98,3.7,4,2.7,7);
  // The vehicle lift terminates on the roof of the public hangar.
  drum(steel,7.7,8.14,7.6,7.65,.48);
  drum(ink,7.7,8.45,7.6,7.47,.16);
  for (let i=0;i<24;i++) {
    const a=i*tau/24;
    const dx=Math.sin(a),dz=Math.cos(a);
    box(i%3?white:accent,7.7+dx*6,8.57,7.6+dz*6,1.47,.08,.33,a);
    if (i%3===0) {
      drum(accent,7.7+7.32*dx,8.62,7.6+7.32*dz,.19,.38);
      beacon(accent,7.7+7.32*dx,8.88,7.6+7.32*dz);
    }
  }
  for (const s of both) box(white,7.7+1.3*s,8.58,7.6,.67,.11,5.5);
  box(white,7.7,8.58,7.6,2.3,.11,.59);
  for (const dx of [3.5,11]) for (const dz of [-5,-11]) {
    box(ink,dx,1.35,dz,.53,2.4,.53);
    for (let i=-2;i<=2;i++) box(i%2?0x2563ac:0x274e91,dx+i*1.39,2.5,dz,1.32,.18,5.1,0,.32);
  }
}

export function residence(art,x,z,floors,tint,lit=true) {
  const {box,beacon}=art;
  const h=3.08*floors;
  box(steel,x,h/2,z,9.3,h,7.2);
  for (let n=0;n<floors;n++) {
    const y=1.82+n*3.08;
    box(ink,x,y,z,9.58,1.56,7.48);
    box(tint,x,y+1.19,z,10.02,.48,7.89);
    for (const s of both) {
      for (let i=-1;i<=1;i++) {
        const window=(!lit || (x+n+z+i)%5===0)?blue:i?lamp:amber;
        box(window,x+i*2.63,y,z+s*3.76,2.19,1.04,.095);
      }
      box(lit?cyan:blue,x+s*4.81,y,z,.11,.76,4.7);
    }
  }
  for (const s of both) box(white,x+s*4.19,h*.5,z,.35,h,7.68);
  box(blue,x+1.7,h+.58,z-1,3.1,1.2,3.4);
  box(steel,x+1.7,h+1.21,z-1,3.52,.22,3.69);
  if (lit) beacon(amber,x,1.83,z+4);
}

function silos(art,type,x,z) {
  const {part,box,drum,beacon}=art;
  const tower=type==='reactor',hue=tower?gold:type==='life'?white:0x7c8cff;
  const light=tower?amber:cyan;
  for (const [dx,dz,h] of [[-6,-6,17],[6,-6,22],[0,5,12]]) {
    const px=x+dx,pz=z+dz;
    drum(ink,px,1.3,pz,5.2,2);
    drum(hue,px,h/2,pz,4.55,h);
    part('dome',steel,px,h,pz,4.55,2.7,4.55);
    drum(white,px,h,pz,4.79,.7);
    for (const y of [4,h-2]) {
      drum(ink,px,y,pz,4.7,1.9);
      drum(light,px,y,pz,4.81,.42);
    }
    for (const side of both) box(steel,px+side*4.5,h*.5,pz,.71,h,1.17);
    drum(red,px,h+2.85,pz,.27,.56);
    beacon(red,px,h+3.19,pz);
  }
}

function garden(art,x,z) {
  const {box,drum,part,beacon}=art;
  for (const dx of both) for (const dz of both) {
    const px=x+dx*7,pz=z+dz*6.3;
    drum(white,px,1.55,pz,5.88,3);
    drum(cyan,px,2.5,pz,5.96,.3);
    part('dome',0x7ad793,px,3,pz,5.64,4.28,5.64);
    for (let i=0;i<4;i++) part('arch',steel,px,3,pz,5.63,4.24,1.41,0,i*tau/8);
    beacon(cyan,px,2.5,pz+6);
  }
  box(ink,x,1.81,z,4.9,3.32,24);
}

function quarry(art,x,z) {
  const {box,drum,beacon}=art;
  drum(seam,x,1.33,z,9.6,2.1);
  for (let i=0;i<3;i++) drum(i===2?seam:steel,x,2.4+.15*i,z,8.8-i,.13);
  box(gold,x-11,10,z,2.5,20,3.4);
  box(blue,x-11,17,z,4,3,4.2);
  box(amber,x-11,17.3,z+2.12,3.5,1.1,.2);
  box(gold,x-2,20,z,26,1.76,3);
  for (const s of both) box(ink,x+4+s,13.9,z,.16,11.4,.16);
  box(steel,x+4,8,z,4.37,2.4,3);
  beacon(red,x+11,21,z);
}

// The landing hub remains in every city plan, even when all plots are full.
// The agreement changes the silhouette above its aerials.
function landmark({box,hoop,part,beacon,drum},accord) {
  const x=-7,z=-4,y=48;
  if (accord==='exchange') {
    for (const r of [9.3,11,12]) hoop(r===11?gold:r>11?cyan:amber,x,y,z,r);
    for (let i=0;i<16;i++) {
      const a=i*tau/16,dx=Math.sin(a),dy=Math.cos(a);
      box(ink,x+11*dx,y+11*dy,z,1.2,4.1,3.4,0,0,-a);
      box(lamp,x+11*dx,y+11*dy,z+1.76,.49,3.72,.21,0,0,-a);
      beacon(amber,x+10*dx,y+10*dy,z+2);
    }
  } else if (accord==='stewardship') {
    for (const s of [-1,0,1]) {
      const cx=x+10*s,cy=y-Math.abs(s)*6;
      drum(gold,cx,cy,z,5.42,1.5);
      part('dome',0x469b7b,cx,cy,z,5,7.81,5);
      hoop(cyan,cx,cy+1,z,5.11,true);
      for (let i=0;i<8;i++) {
        const a=i*tau/8,px=cx+5*Math.sin(a),pz=z+5*Math.cos(a);
        box(ink,px,cy-1,pz,.37,6,.37);
        beacon(lamp,px,cy-4,pz);
      }
      for (const t of both) part('arch',gold,cx,cy,z,5.15,8.1,1.25,0,t*.68);
    }
  } else if (accord==='autonomy') {
    for (const s of both) for (const t of both) {
      box(gold,x+4*s,y+6*t,z,.91,15,1.87,0,0,s*t*.588);
      box(lamp,x+4*s,y+6*t,z+1.01,.36,15,.14,0,0,s*t*.588);
    }
    for (let i=-3;i<=3;i++) {
      const r=5-Math.abs(i);
      drum(steel,x,y+i*1.7,z,r,1.32);
      drum(cyan,x,y+i*1.7,z,r+.14,.23);
      beacon(cyan,x,y+i*1.7,z+r);
    }
  }
}

export function facilities(scene,art,plan) {
  const {box,drum,hoop,beacon,kit}=art;
  const accent=({exchange:amber,stewardship:0x67ec94,autonomy:lamp})[plan.accord]??cyan;
  if (plan.world==='proxima') landmark(art,plan.accord);
  let dish;
  for (const {type,x,z,name} of plan.sites) {
    box(blue,x,.16,z,31,.34,31);
    box(steel,x,.33,z,30,.13,30);
    if (type==='hub') hub(scene,art,accent);
    else if (type==='observatory') {
      drum(steel,x,5.4,z,4.3,10);
      drum(cyan,x,9,z,4.37,.5);
      dish=kit.dish({diameter:24});
      dish.position.set(x,10.3,z);
      dish.userData.aim.el.rotation.x=.81;
      scene.add(dish);
    } else if (type==='climate') {
      for (const dx of [-9,0,9]) {
        const h=dx?19:27;
        drum(steel,x+dx,h*.5,z,1.9,h);
        for (let j=0;j<4;j++) drum(j%2?cyan:ink,x+dx,h-8+2*j,z,2.15,.9);
        hoop(blue,x+dx,h,z,4.29);
        hoop(plan.report.climate?cyan:lamp,x+dx,h,z,3.65);
        beacon(cyan,x+dx,h+3.64,z);
      }
    } else if (type==='habitat') {
      for (const s of both) residence(art,x+6*s,z-6,7+s,white);
      residence(art,x,z+6,4,gold);
    } else if (type==='farm') garden(art,x,z);
    else if (type==='mine') quarry(art,x,z);
    else silos(art,type,x,z);
    if (type==='hub') {
      box(ink,7.7,6.43,15.7,7.45,1.75,.37);
      art.sign(name,7.7,6.43,15.91);
      continue;
    }
    box(ink,x,1.86,z+15.6,7.45,1.75,.37);
    for (const s of both) box(steel,x+3*s,.83,z+15.6,.19,1.7,.21);
    art.sign(name,x,1.86,z+15.81);
  }
  return t=>{ if (dish) dish.userData.aim.az.rotation.y=-.4+Math.sin(.21*t)*.57; };
}
