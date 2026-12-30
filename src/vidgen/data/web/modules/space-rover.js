import * as THREE from 'three';
import { cabinArt,both,ink,steel,white,gold,blue,cyan,seam,red,lamp,amber } from 'vidgen/space-cabin';
import { lampTexture,span } from 'vidgen/space-fittings';

function cabin({box,rod,part,sign},serial) {
  box(ink,[2.03,.48,4.08],[0,0,0]);
  box(white,[2.12,.24,4.25],[0,.23,0]);
  box(gold,[1.94,.76,2.14],[0,.63,-.81]);
  box(blue,[1.83,.66,1.9],[0,1.21,-.72]);
  box(ink,[1.75,.74,.13],[0,1.21,-1.78],[-.38,0,0]);
  box(white,[2.04,.13,2.04],[0,1.59,-.77]);
  box(ink,[1.62,.19,1.44],[0,1.73,-.73]);
  for (let i=0;i<7;i++) box(0x345da1,[1.55,.04,.18],[0,1.84,-1.32+.197*i]);
  box(steel,[1.69,.69,1.54],[0,.63,1.12]);
  box(gold,[1.75,.16,1.58],[0,1.02,1.12]);
  box(ink,[1.67,.49,.17],[0,.66,1.92]);
  sign(serial,1.13,.21,[0,.7,2.013]);
  box(ink,[2.31,.18,.26],[0,-.06,2.16]);
  for (const s of both) {
    const x=s*1.01;
    box(white,[.11,.86,2.01],[x,.73,-.8]);
    box(blue,[.07,.57,1.4],[1.08*x,1.08,-.78]);
    box(gold,[.16,.32,1.93],[x,.53,-.74]);
    box(steel,[.06,.04,.27],[1.1*x,.77,-.19]);
    rod(ink,[x,1.65,.19],[x,.61,.65],.083);
    rod(ink,[x,.61,.65],[x,.61,2.02],.083);
    box(red,[.31,.15,.095],[x*.84,.23,2.15]);
    box(lamp,[.46,.19,.074],[x*.72,.24,-2.15]);
    box(lamp,[.24,.14,.15],[x*.79,1.65,-1.8]);
    for (const z of [-1.47,0,1.47]) box(gold,[.81,.095,1.22],[x*1.24,.15,z]);
    for (let i=0;i<3;i++) box(white,[.84,.12,.26],[x,.12,.43+i*.34]);
    box(cyan,[.1,.09,1.2],[x,.9,1.29]);
  }
  rod(steel,[-.77,.92,1.65],[-.77,2.41,1.65],.046);
  part(amber,new THREE.CylinderGeometry(.09,.09,.2,12),[-.77,2.43,1.65]);
  box(white,[.69,.17,.15],[.12,1.85,.32]);
  box(cyan,[.36,.074,.09],[.12,1.87,.419]);
}
function tire({part,box}) {
  for (const [color,r,d] of [[seam,.568,.52],[steel,.395,.57],[ink,.303,.59],[gold,.207,.637]]) {
    part(color,new THREE.CylinderGeometry(r,r,d,22),[0,0,0],[0,0,Math.PI/2]);
  }
  for (let k=0;k<18;k++) {
    const a=k*Math.PI/9;
    const at=r=>[0,r*Math.cos(a),r*Math.sin(a)];
    box(0x233041,[.59,.08,.114],at(.57),[a,.2,0]);
    if (k%3===0) box(white,[.615,.06,.069],at(.257),[a,0,0]);
  }
}

/**
 * Six-wheel rover facing -Z, Y up. height(x,z) gives the ground elevation in metres.
 * Add object to the scene. update(seconds,{x,z,yaw,steer,speed,travel}) sets an absolute
 * pose. Yaw in radians, steering -1..1, signed travel in metres (default speed in m/s × time).
 */
export function createRover({height=()=>0,glow,serial='NORTH • 06'}={}) {
  const kit=cabinArt(),body=kit.build('Trail cabin',parts=>cabin(parts,serial)),root=new THREE.Group();
  root.add(body);
  const axle=new THREE.Mesh(new THREE.CylinderGeometry(.125,.125,1,8),new THREE.MeshPhongMaterial({color:steel}));
  const shade=new THREE.Mesh(new THREE.PlaneGeometry(5.6,8).rotateX(-Math.PI/2),
    new THREE.MeshBasicMaterial({map:glow??lampTexture(),color:0x000000,depthWrite:false,transparent:true}));
  root.add(shade);
  const wheels=[];
  for (const s of both) for (const z of [-1.47,0,1.47]) {
    const wheel=kit.build('Cleated wheel',tire),arm=axle.clone();
    root.add(wheel,arm);
    wheels.push({wheel,arm,x:1.36*s,z});
  }
  const link=new THREE.Vector3();
  function update(t=0,{x=0,z=0,yaw=0,steer=0,speed=0,travel=speed*t}={}) {
    const sin=Math.sin(yaw),cos=Math.cos(yaw);
    root.position.set(x,0,z);
    root.rotation.y=yaw;
    // Six independent hub heights determine the pitch and roll of the cabin.
    let y=0,pitch=0,roll=0;
    for (const w of wheels) {
      const h=height(x+w.x*cos+w.z*sin,z+w.z*cos-w.x*sin);
      y+=h/6;
      pitch-=Math.sign(w.z)*h/(4*1.47);
      roll+=Math.sign(w.x)*h/(6*1.36);
      w.wheel.position.set(w.x,h+.61,w.z);
      w.wheel.rotation.set(-travel/.61,steer*w.z*.266,0,'YXZ');
    }
    body.position.y=y+1.25;
    body.rotation.set(Math.atan(pitch),0,Math.atan(roll)+steer*speed*.00145);
    shade.position.y=y+.066;
    shade.rotation.set(Math.atan(pitch),0,Math.atan(roll));
    for (const {x,z,arm,wheel} of wheels) {
      link.set(x*.49,-.14,z*.73).applyQuaternion(body.quaternion).add(body.position);
      span(arm,wheel.position,link);
    }
  }
  function dispose() {
    kit.dispose();
    axle.geometry.dispose();
    axle.material.dispose();
    shade.geometry.dispose();
    if (!glow) shade.material.map.dispose();
    shade.material.dispose();
  }
  update();
  return {object:root,update,dispose};
}
