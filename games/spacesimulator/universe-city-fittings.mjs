import * as THREE from 'three';
import { both,steel,white,ink,seam,gold,blue,amber,cyan,lamp,red } from './universe-cabin-art.mjs';
import { consoleBay } from './universe-fittings.mjs';

function cup({part,rod},x,y,z) {
  part(white,new THREE.CylinderGeometry(.096,.076,.159,16),[x,y+.086,z]);
  part(0x512620,new THREE.CylinderGeometry(.086,.086,.013,16),[x,y+.161,z]);
  part(white,new THREE.TorusGeometry(.056,.012,6,14),[x+.097,y+.089,z]);
  rod(amber,[x-.072,y+.061,z+.074],[x+.061,y+.061,z+.074],.006);
}

export function counter(b,plan) {
  const {part,box,sign,rod}=b;
  box(0x81442f,[6.73,.86,.76],[0,.88,8.45]);
  box(ink,[6.83,.11,.86],[0,1.32,8.45]);
  box(amber,[6.49,.028,.024],[0,1.2,8.84]);
  for (let i=-18;i<=18;i++) box(0xd58247,[.078,.57,.054],[i*.17,.84,8.84]);
  box(ink,[5.6,.67,.12],[0,3.22,6.21]);
  sign(plan.world==='mars'?'Tharsis roast  /  Mars':'Twin sunset tea  /  Proxima',5.24,.62,[0,3.22,6.28]);
  for (const s of both) {
    const x=s*2.52,z=10.9;
    rod(steel,[x,.49,z],[x,1.29,z],.083);
    part(ink,new THREE.CylinderGeometry(.61,.61,.105,36),[x,1.26,z]);
    part(0xc6804e,new THREE.CylinderGeometry(.64,.64,.046,36),[x,1.34,z]);
    cup(b,x+.14,1.365,z);
    for (const d of both) {
      const p=z+.87*d;
      box(blue,[.84,.46,.74],[x,.69,p]);
      box(0xb54632,[.86,.19,.76],[x,.97,p]);
      box(0xbb503f,[.86,.78,.18],[x,1.3,p+.35*d]);
      box(gold,[.87,.042,.2],[x,1.57,p+.35*d]);
    }
    for (const k of [0,1]) {
      const p=z+2.45*k;
      rod(steel,[x,4.58,p],[x,3.11,p],.023);
      part(gold,new THREE.CylinderGeometry(.11,.36,.35,20),[x,3.11,p]);
      part(lamp,new THREE.SphereGeometry(.213,16,10),[x,3,p]);
    }
  }
  for (let i=0;i<3;i++) {
    const x=1.72+i*.42;
    part(steel,new THREE.CylinderGeometry(.167,.167,.72,14),[x,1.76,8.33]);
    part(i===1?amber:cyan,new THREE.CylinderGeometry(.17,.17,.03,14),[x,1.97,8.33]);
    rod(steel,[x,1.71,8.33],[x,1.71,8.65],.039);
  }
  cup(b,0,1.378,8.62);
  for (let i=0;i<10;i++) {
    part([red,gold,0x8ac853][i%3],new THREE.SphereGeometry(.115,10,7),
      [-1.49+(i%5)*.235,1.49,8.58-.24*Math.floor(i/5)]);
  }
}

export function steam(art,group) {
  const rings=Array.from({length:4},(_,i)=>{
    const ring=art.build('Vapor',({part})=>part(white,new THREE.TorusGeometry(.061,.003,5,16),[0,0,0],[1.57,0,0]));
    group.add(ring);
    return ring;
  });
  return t=>rings.forEach((ring,i)=>{
    const f=(t*.66+i*.25)%1;
    ring.position.set(.035*Math.sin(6*f),1.58+f*.53,8.62);
    ring.scale.setScalar(Math.sin(Math.PI*f));
  });
}

export function laboratory(b,plan) {
  const {box,part,sign,rod}=b;
  for (const [tint,y,r,h] of [[steel,.92,.76,.88],[ink,1.41,.87,.17],[cyan,1.504,.67,.03],[blue,1.535,.58,.05]]) {
    part(tint,new THREE.CylinderGeometry(r,r,h,32),[0,y,8.56]);
  }
  for (const s of both) {
    box(white,[1.02,.86,4.2],[s*2.98,.89,10.41]);
    box(ink,[1.12,.11,4.31],[s*2.98,1.37,10.41]);
    box(cyan,[.05,.056,4.25],[s*2.42,1.22,10.41]);
    for (let j=0;j<3;j++) {
      const x=s*2.98,z=9.15+j*1.24;
      rod(steel,[x,1.37,z],[x,2.07,z],.064);
      consoleBay(b,['Growth','Pressure','Climate'][j],x,2.05,z+.081);
    }
  }
  sign(plan.report.stage,4.61,.59,[0,3.43,6.07]);
}

export function specimens(art,group,plan) {
  const globe=art.build('Atmosphere',({part})=>{
    const rock=plan.world==='mars'?0xcd5731:0x695070;
    part(plan.report.phase>=2?0x3577d0:rock,new THREE.SphereGeometry(.66,32,24),[0,0,0]);
    for (let i=0;i<47;i++) {
      const a=i*2.4,b=Math.sin(i*.46)*1.26;
      const r=.642*Math.cos(b);
      const land=plan.report.phase>=3?0x5cd386:0xf4ae61;
      part(i%4?land:white,new THREE.DodecahedronGeometry(.127),[r*Math.sin(a),.642*Math.sin(b),r*Math.cos(a)]);
    }
    for (const s of both) {
      part(cyan,new THREE.TorusGeometry(.95,.012,6,64),[0,0,0],[1.28,0,s*.35]);
      part(lamp,new THREE.SphereGeometry(.066,12,8),[s*.95,0,0]);
    }
  });
  group.add(globe);
  globe.position.set(0,2.59,8.56);
  return t=>globe.rotation.set(.22,.37*t,.33);
}

export function gantry({part,box,rod,sign},name) {
  const z=5.97;
  for (const [tint,y,r,h] of [[seam,.53,4.97,.16],[steel,.62,4.86,.14],[blue,.71,4.76,.098]]) {
    part(tint,new THREE.CylinderGeometry(r,r,h,64),[0,y,z]);
  }
  for (const r of [3.45,4.45]) part(cyan,new THREE.TorusGeometry(r,.035,6,88),[0,.78,z],[1.57,0,0]);
  for (let i=0;i<28;i++) {
    const a=i*Math.PI/14;
    box(i%4?white:amber,[.6,.063,.16],[4.65*Math.sin(a),.802,z+4.65*Math.cos(a)],[0,a,0]);
  }
  for (const s of both) {
    box(gold,[.38,.49,13.1],[5.36*s,6.58,7.39]);
    for (const p of [2,6,10.87]) {
      const x=5.36*s;
      for (const k of both) rod(steel,[x+k*.31,.52,p],[x+k*.31,6.55,p],.11);
      for (let j=0;j<7;j++) {
        const y=.64+.82*j;
        rod(white,[x-.32,y,p],[x+.32,y+.82,p],.058);
        rod(gold,[x+.32,y,p],[x-.32,y+.82,p],.053);
      }
      box(lamp,[.21,3.96,.19],[x-.33*s,3.54,p+.29]);
    }
    box(gold,[3.1,.26,.31],[3.68*s,6.47,z]);
    rod(steel,[2.25*s,6.42,z],[2.25*s,5.65,z],.044);
    box(amber,[.46,.18,.4],[2.25*s,5.59,z]);
  }
  sign(name,6.68,.99,[0,6.29,.32]);
  sign(name,3.5,.51,[0,1.06,10.99]);
  box(ink,[3.68,.62,.11],[0,1.06,10.92]);
}
