import * as THREE from 'three';
import { texture } from './airfield.mjs';
import { RUNWAY_Z } from './yard-glide.mjs';
import { PAD } from './yard-launch.mjs';

function deckPaint(ctx) {
  ctx.translate(512,512);
  ctx.fillStyle = '#505c68';
  ctx.fillRect(-512,-512,1024,1024);
  ctx.fillStyle = '#39454d';
  for (let n=-512;n<512;n+=64) {
    ctx.fillRect(n,-512,2,1024);
    ctx.fillRect(-512,n,1024,2);
  }
  function circle(r,width,color) {
    ctx.beginPath();
    ctx.arc(0,0,r,0,Math.PI*2);
    ctx.lineWidth = width;
    ctx.strokeStyle = color;
    ctx.stroke();
  }
  circle(484,56,'#202835');
  circle(446,6,'#f4f5db');
  circle(180,10,'#ffd063');
  circle(67,130,'#202835');
  ctx.fillStyle = '#879297';
  for (let i=-5;i<=5;i++) ctx.fillRect(i*21-4,-72,8,144);
  ctx.fillStyle = '#ffbf43';
  for (let i=0;i<96;i++) {
    ctx.rotate(Math.PI/48);
    ctx.fillRect(-8,-511,16,54);
    if (i%24===0) ctx.fillRect(-5,-269,10,115);
  }
  ctx.fillStyle = '#f4f5db';
  ctx.font = 'bold 76px monospace';
  ctx.textAlign = 'center';
  ctx.fillText('PAD 01',0,375);
}

/** Attach the launch stand to the airfield so the runway and pad share a floating origin. */
export function launchpad() {
  const stand = new THREE.Group();
  stand.position.set(PAD.x,0,PAD.z-RUNWAY_Z);
  const base = new THREE.Mesh(new THREE.CylinderGeometry(PAD.radius,PAD.radius+.4,PAD.height+.2,64),
    new THREE.MeshStandardMaterial({ color:0x5a626d }));
  base.position.y = (PAD.height-.2)/2;
  const deck = new THREE.Mesh(new THREE.CircleGeometry(PAD.radius,64),
    new THREE.MeshStandardMaterial({map:texture(1024,1024,deckPaint),roughness:.86}));
  deck.rotation.x = -Math.PI/2;
  deck.position.y = PAD.height+.01;
  stand.add(base,deck);

  const struts = [];
  function beam(color,x,y,z,w,h,d,angle=0) {
    const matrix = new THREE.Matrix4().makeRotationZ(angle).scale(new THREE.Vector3(w,h,d));
    struts.push({matrix:matrix.setPosition(x,PAD.height+y,z),color});
  }
  // Set the service tower behind the stand, clear of the launch axis.
  const steel = 0x465366, white = 0xd7e1e5, orange = 0xef6335;
  for (const z of [-7,-5]) {
    for (const x of [-12,-10]) beam(white,x,8,z,.24,16,.24);
    for (let i=0;i<8;i++) {
      beam(i%2 ? white : orange,-11,1+2*i,z,.18,2.8,.18,i%2 ? .785 : -.785);
      beam(steel,-11,2*i,z,2.4,.18,.24);
    }
  }
  for (const y of [0,4,8,12,16]) {
    beam(steel,-11,y,-6,3,.32,3);
    beam(orange,-11,y+.25,-6,3,.2,3);
  }
  beam(steel,-11,8,-6,.65,16,.65);
  beam(white,-11,18,-6,.13,4,.13);
  beam(orange,-11,20,-6,.45,.5,.45);
  for (const side of [-1,1]) {
    beam(steel,side*7,.4,-4,1.7,.8,1.7);
    beam(orange,side*7,1.2,-4,.7,.8,.7);
    beam(white,side*7,1.7,-4,.9,.2,.9);
  }
  const fittings = new THREE.InstancedMesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial(),struts.length);
  struts.forEach(({matrix,color},index) => {
    fittings.setMatrixAt(index,matrix);
    fittings.setColorAt(index,new THREE.Color(color));
  });
  stand.add(fittings);
  return stand;
}
