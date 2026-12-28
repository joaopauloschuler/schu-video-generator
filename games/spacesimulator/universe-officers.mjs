import * as THREE from 'three';
import { ink, white, steel, gold, cyan, red, both } from './universe-cabin-art.mjs';

const uniforms={
  ana:[0xff881c,0xc58356,0x49211d],
  sol:[0x3699e6,0xf4b889,0x182035],
  teo:[0x26bda9,0x9c593a,0x221722],
};
const oval=(x,y,z)=>new THREE.SphereGeometry(1,18,12).scale(x,y,z);

function head({part,box,rod},c) {
  const [,skin,hair]=uniforms[c.id];
  part(skin,oval(.064,.079,.065),[0,0,0]);
  part(hair,oval(.069,.078,.065),[0,.015,-.019]);
  part(hair,oval(.067,.042,.065),[0,.051,.008],[.21,0,c.id==='ana'?.23:-.12]);
  if (c.id==='ana') part(hair,oval(.046,.048,.047),[0,.077,-.063]);
  if (c.id==='teo') part(hair,oval(.054,.036,.05),[0,-.045,.011]);
  for (const s of both) {
    part(skin,oval(.011,.02,.014),[s*.063,-.008,0]);
    part(ink,oval(.008,.008,.007),[s*.024,0,.058]);
    part(white,oval(.0025,.0025,.0025),[s*.024+.002,.003,.065]);
    rod(hair,[s*.013,.013,.065],[s*.037,.016,.054],.0036);
    part(ink,oval(.012,.026,.023),[s*.066,.002,-.003]);
    box(steel,[.006,.026,.02],[s*.078,.002,-.003]);
    box(cyan,[.007,.005,.012],[s*.079,.003,-.003]);
  }
  part(skin,oval(.01,.014,.015),[0,-.016,.059]);
  rod(0x652c26,[-.015,-.035,.055],[.015,-.035,.055],.003);
  rod(steel,[.067,-.004,0],[.042,-.039,.065],.003);
  part(ink,oval(.012,.006,.006),[.039,-.039,.065]);
}

function helmet({part,box,rod}) {
  part(white,oval(.109,.11,.105),[0,0,0]);
  part(ink,oval(.101,.087,.074),[0,0,.052]);
  part(0x9c5619,oval(.094,.078,.074),[0,0,.059]);
  for (const s of both) {
    box(steel,[.022,.053,.067],[.102*s,0,0]);
    box(cyan,[.013,.014,.018],[.103*s,.016,.034]);
  }
  rod(0xffda87,[-.052,.039,.104],[.036,.042,.117],.004);
}

function jacket({part,box,rod},c) {
  const stripe=uniforms[c.id][0];
  part(stripe,oval(.119,.165,.085),[0,.118,0]);
  box(ink,[.153,.212,.104],[0,.114,-.071]);
  for (const s of both) {
    box(white,[.025,.212,.035],[s*.067,.134,.052],[0,0,-s*.12]);
    box(steel,[.043,.068,.045],[s*.081,.018,.045]);
    box(white,[.027,.156,.044],[s*.072,.131,-.109]);
  }
  rod(ink,[0,.238,0],[0,.267,0],.072);
  rod(steel,[0,.229,0],[0,.245,0],.08);
  part(ink,oval(.112,.038,.081),[0,.019,0]);
  box(white,[.05,.034,.016],[0,.019,.078]);
  box(ink,[.109,.079,.036],[0,.142,.083]);
  box(cyan,[.069,.016,.007],[0,.161,.102]);
  if (c.id==='teo') {
    for (const w of [.016,.047]) box(red,[w,.063-w,.01],[0,.123,.101]);
  } else for (let i=-1;i<=1;i++) box(i?steel:gold,[.018,.016,.007],[i*.027,.125,.102]);
}

function limb(art,id,s,arm) {
  const r=arm?.035:.048, h=arm?.132:.175;
  function segment(tip) {
    return art.build(id+(arm?'arm':'leg')+tip,({part,box,rod})=>{
      part(ink,oval(r,r,r),[0,0,0]);
      rod(arm?white:0x31435c,[0,-.004,0],[0,-h,0],r);
      rod(uniforms[id][0],[0,-h*.35,0],[0,-h*.61,0],r+.002);
      if (!tip) return;
      rod(ink,[0,-h*.8,0],[0,-h,0],r+.003);
      part(white,oval(r,.047,r),[0,-h-.013,0]);
      if (arm) part(steel,oval(.015,.025,.016),[-.025,-h,.022]);
      else box(ink,[.091,.044,.157],[0,-h-.046,.021]);
    });
  }
  const top=segment(false), bend=segment(true);
  top.position.set((arm?.122:.053)*s,arm?.19:0,0);
  top.add(bend);
  bend.position.y=-h;
  return {top,bend};
}

function unit({part,box,rod}) {
  part(white,oval(.124,.116,.11),[0,0,0]);
  box(ink,[.136,.073,.067],[0,.015,.075]);
  for (const s of both) {
    part(cyan,oval(.014,.014,.008),[s*.028,.015,.109]);
    rod(gold,[s*.095,0,0],[s*.15,-.025,.022],.018);
    box(steel,[.024,.042,.05],[s*.15,-.025,.046]);
  }
}

function badge(c) {
  const canvas=document.createElement('canvas');
  canvas.width=384;
  canvas.height=72;
  const g=canvas.getContext('2d');
  g.fillStyle='#07182df0';
  g.fillRect(0,0,384,72);
  g.fillStyle='#'+uniforms[c.id][0].toString(16);
  g.fillRect(0,0,10,72);
  g.fillStyle='#eef8ff';
  g.font='bold 39px Arial';
  g.textAlign='center';
  g.fillText(c.name+(c.remote?' · Link':''),192,50,346);
  const map=new THREE.CanvasTexture(canvas);
  map.colorSpace=THREE.SRGBColorSpace;
  return new THREE.Sprite(new THREE.SpriteMaterial({map,depthWrite:false}));
}

export function avatar(art,c,badged=true) {
  const rig=new THREE.Group(), label=badged?badge(c):null, {id}=c;
  if (c.remote) {
    rig.add(art.build('unit',unit));
    return {rig,label,animate:t=>rig.rotation.z=Math.sin(t*2)*.14};
  }
  const body=art.build('body '+id,b=>jacket(b,c));
  const face=art.build('head '+id,b=>head(b,c));
  const mask=art.build('helmet',helmet);
  body.add(face,mask);
  face.position.y=mask.position.y=.33;
  rig.add(body);
  const joints=both.map(side=>{
    const arm=limb(art,id,side,true), leg=limb(art,id,side,false);
    body.add(arm.top);
    rig.add(leg.top);
    return {side,arm,leg};
  });
  function animate(t,seated,suited,moving) {
    const working=c.job==='repair' && c.work>0, angle=Math.sin(t*(working?6:2.5));
    body.rotation.x=(working?.36:.03)+.045*angle;
    mask.visible=suited;
    face.visible=!suited;
    face.rotation.y=mask.rotation.y=.26*Math.sin(t*1.73);
    face.rotation.x=mask.rotation.x=.095*angle;
    for (const {side,arm,leg} of joints) {
      arm.top.rotation.set((working?-.92:seated?-.51:-.13)+side*angle*.26,0,side*(seated?.11:.32));
      arm.bend.rotation.x=working?-.58:-.89+.21*angle;
      leg.top.rotation.set(seated?-1.51:-.33+side*angle*(moving?.55:.16),0,side*.09);
      leg.bend.rotation.x=seated?1.54:.57+.13*angle;
    }
  }
  function walk(distance,t,suited) {
    animate(t,false,suited,false);
    const phase=distance*4.45;
    body.rotation.y=.13*Math.cos(phase);
    body.rotation.z=.036*Math.sin(phase);
    for (const {side,arm,leg} of joints) {
      const stride=side*Math.sin(phase);
      arm.top.rotation.set(.41*stride+.1,0,side*.18);
      arm.bend.rotation.x=-.49-.16*stride;
      const bend=.13+.65*Math.max(0,side*Math.cos(phase))**2;
      leg.top.rotation.set(-.41*stride-.5*bend,0,side*.035);
      leg.bend.rotation.x=bend;
    }
  }
  return {rig,label,animate,walk};
}

const forward=new THREE.Vector3(0,0,-1), mount=new THREE.Quaternion();
function station(room,c,at) {
  const glass=room.windows[0];
  if (c.id==='sol' && room.id===c.target && c.job==='helm' && glass) {
    mount.setFromUnitVectors(forward,new THREE.Vector3(...glass.normal));
    return at.set(.675,-.084,.56).applyQuaternion(mount);
  }
  const [x,z]={ana:[-.41,.25],sol:[.41,.25],teo:[.34,-.35]}[c.id];
  return at.set(x,c.remote?.034:-.255,z);
}

export function officers(view,hull,crew) {
  const art=view.art, actors=new Map(), delta=new THREE.Vector3(), position=new THREE.Vector3();
  for (const c of crew) {
    const actor=avatar(art,c);
    actors.set(c.id,actor);
    view.deck.add(actor.rig,actor.label);
  }
  function update(v) {
    for (const [i,c] of crew.entries()) {
      const {rig,label,animate}=actors.get(c.id), room=hull.byId.get(c.room);
      const t=v.flight.elapsed+i*7;
      const next=hull.byId.get(c.next), progress=c.progress;
      const seated=!next && c.id==='sol' && c.job==='helm' && c.room===hull.root && room.windows.length;
      const home=progress<.5?room:next;
      station(home,c,position);
      if (next) {
        delta.fromArray(next.center).sub(rig.position.fromArray(room.center));
        rig.position.addScaledVector(delta,progress);
        position.multiplyScalar((1-2*progress)**2);
        if (!c.remote) position.y-=.056*(1-(1-2*progress)**2);
        rig.rotation.y=Math.atan2(delta.x,delta.z);
      } else {
        rig.position.fromArray(room.center);
        rig.rotation.y=Math.atan2(-position.x,-position.z);
        if (seated) rig.quaternion.copy(mount).multiply(new THREE.Quaternion(0,1,0,0));
      }
      rig.position.add(position);
      if (!seated) rig.position.y+=.026*Math.sin(t*1.57);
      delta.subVectors(view.camera.position,rig.position);
      const suited=v.incident?.vacuum.some(id=>id===c.room || id===c.next);
      animate(t,seated,suited,!!next);
      const near=Math.hypot(delta.x,delta.z)<.254 && Math.abs(delta.y)<.58;
      rig.visible=!near && view.cells.has(home.id);
      label.visible=rig.visible && delta.length()<3;
      if (label.visible) {
        label.position.copy(rig.position);
        label.position.y+=c.remote?.23:.522;
        const width=THREE.MathUtils.clamp(delta.length()*.44,.215,.59);
        label.scale.set(width,width*.1875,1);
      }
    }
  }
  return {update,actors,dispose() {
    for (const {label} of actors.values()) {
      label.material.map.dispose();
      label.material.dispose();
    }
  }};
}
