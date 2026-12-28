import * as THREE from 'three';
import { RADIUS,OMEGA } from './universe-walk.mjs';
import { ink,steel,white,blue,gold,cyan,amber,lamp,both } from './universe-cabin-art.mjs';

const turn=Math.PI*2, segments=64;
const floor=RADIUS+.81;
const stride=turn/segments;

function section({box,rod},railing) {
  const length=r => 2*r*Math.tan(stride/2);
  box(ink,[2.3,.18,length(floor+.19)],[0,-floor-.1,0]);
  box(blue,[1.79,.048,length(floor)-.021],[0,-floor,.0]);
  for (const s of both) {
    box(steel,[.16,.118,.96],[s*1.04,-floor+.049,0]);
    box(amber,[.034,.023,length(floor)],[s*.902,-floor+.027,0]);
    box(white,[.081,1.96,.065],[s*1.085,-floor+.997,0]);
    box(blue,[.125,.146,length(floor-1.86)],[s*1.061,-floor+1.858,0]);
    rod(gold,[s*.917,-floor+.59,-.443],[s*.917,-floor+.59,.443],.023);
    rod(steel,[s*1.074,-floor+.462,0],[s*.917,-floor+.59,0],.03);
    rod(steel,[s*1.073,-floor+1.428,0],[s*.679,-floor+1.869,0],.035);
    box(lamp,[.028,.351,.02],[s*1.039,-floor+1.092,0]);
    box(white,[.015,.005,.723],[s*.487,-floor+.028,0]);
  }
  if (railing) {
    box(ink,[2.172,.118,length(floor-1.94)+.017],[0,-floor+1.956,0]);
    box(cyan,[1.233,.032,.048],[0,-floor+1.884,0]);
  }
}

function lift({box,rod}) {
  for (const s of both) {
    for (const t of both) {
      rod(steel,[s*.72,-.55,t*.617],[s*.72,-floor+1.86,t*.617],.092);
      rod(cyan,[s*.62,-.55,t*.611],[s*.62,-floor+1.86,t*.611],.013);
    }
    for (let i=0;i<11;i++) {
      box(i%3 ? blue:gold,[.087,.111,1.32],[s*.7,-.78-i*.642,0]);
    }
  }
  box(steel,[1.46,.073,1.45],[0,-floor+.015,0]);
  box(ink,[1.38,.048,1.36],[0,-floor+.056,0]);
  for (const s of both) box(amber,[1.11,.018,.041],[0,-floor+.085,s*.54]);
}

function hub({part,box}) {
  part(blue,new THREE.CylinderGeometry(.54,.54,3.28,32),[0,0,0],[0,Math.PI/2,Math.PI/2]);
  for (const s of both) {
    for (let i=0;i<12;i++) {
      const a=turn*i/12;
      box(i%3 ? white:gold,[1.56,.147,.154],[s*.843,.565*Math.cos(a),.565*Math.sin(a)],[a,0,0]);
    }
    for (const x of [.63,.8,1.41]) {
      part(x===.63?cyan:steel,new THREE.TorusGeometry(.621,.047,8,36),[s*x,0,0],[0,Math.PI/2,0]);
    }
  }
}

export function buildWheel(art,room) {
  const object=new THREE.Group(), rotor=new THREE.Group();
  const axis=new THREE.Vector3(...room.forward), up=new THREE.Vector3(...room.up);
  object.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(axis,up,new THREE.Vector3().crossVectors(axis,up)));
  object.add(rotor,art.build('hub axle',hub));
  for (let i=0;i<segments;i++) {
    const bay=i%16, enclosed=bay>1 && bay<15;
    const arc=art.build('track '+enclosed,b => section(b,enclosed));
    arc.rotation.x=i*stride;
    rotor.add(arc);
    if (!bay) {
      const shaft=art.build('spoke',lift);
      shaft.rotation.x=arc.rotation.x;
      rotor.add(shaft);
    }
    if (bay===3 || bay===12) {
      const text=bay===3?'Habitat   /   0.34 G':'Spoke   /   0'+(1+Math.floor((i+4)/16)%4);
      const sign=art.build(text,({box,sign}) => {
        box(blue,[1.63,.275,.112],[0,-RADIUS+.851,0]);
        sign(text,1.427,.208,[0,-RADIUS+.851,.058]);
        sign(text,1.427,.208,[0,-RADIUS+.851,-.058],[0,Math.PI,0]);
      });
      sign.rotation.x=arc.rotation.x;
      rotor.add(sign);
    }
  }
  const phase=new THREE.Quaternion(), x=new THREE.Vector3(1,0,0);
  function update(p,time,camera) {
    rotor.rotation.x=time*OMEGA;
    const [span,height,arc]=p.offset;
    phase.setFromAxisAngle(x,rotor.rotation.x+arc/RADIUS).premultiply(object.quaternion);
    camera.position.set(span,height-RADIUS,0).applyQuaternion(phase);
    camera.quaternion.premultiply(phase);
  }
  return {object,update};
}
