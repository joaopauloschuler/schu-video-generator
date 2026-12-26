import * as THREE from 'three';
import { texture } from './airfield.mjs';
import { GLYPH_PATHS } from './universe-signal.mjs';
import { carving, BRASS, BONE, ICE, IRON, STONE } from './universe-ring.mjs';

const tau=2*Math.PI;
const ink=0x0c1828;

// The same carved mark appears in the radio log and on the face of a
// drum. The brass edge and cog teeth turn independently of the writing.
function seal(glyph) {
  const map=texture(256,256,c=>{
    c.scale(8,8);
    c.lineJoin=c.lineCap='round';
    c.shadowColor=c.strokeStyle='white';
    c.shadowBlur=17;
    c.lineWidth=1.55;
    c.stroke(new Path2D(GLYPH_PATHS[glyph]));
  });
  return new THREE.Mesh(new THREE.PlaneGeometry(.77,.77),new THREE.MeshBasicMaterial({
    map,transparent:true,depthWrite:false,
  }));
}

function drum(glyph) {
  const {add,finish}=carving();
  for (let i=0;i<32;i++) {
    const a=i*tau/32;
    const tooth=(r,w,h,d,z,color,material)=>add(color,-Math.sin(a)*r,Math.cos(a)*r,z,w,h,d,a,material);
    tooth(.54,.118,.12,.36,0,i%4?BRASS:BONE);
    tooth(.612,.065,i%4?.054:.186,.16,0,i%4?IRON:BRASS);
    tooth(.48,.098,.024,.03,.19,ICE,'lamp');
    if (i%4===0) tooth(.545,.04,.074,.03,.19,BONE,'lamp');
  }
  const face=seal(glyph);
  const rotor=finish();
  const disc=new THREE.Mesh(new THREE.CylinderGeometry(.5,.5,.3,48).rotateX(Math.PI/2),
    new THREE.MeshStandardMaterial({color:ink,roughness:.34}));
  face.position.z=.21;
  disc.add(face,rotor.root);
  return {disc,update(active,locked,t) {
    rotor.root.rotation.z=(active && !locked?.38:.048)*t;
    rotor.light.color.setScalar(locked?1.6:active?.53:.06);
    face.material.color.setHex(locked?ICE:active?BONE:IRON);
    disc.position.z=locked?.28:0;
  }};
}

export function gear(count,r,broken=false) {
  const {add,finish}=carving();
  const size=tau*r/count;
  for (let i=0;i<count;i++) {
    if (broken && i%27<5) continue;
    const a=i*tau/count;
    const block=(tint,radius,z,w,h,d,kind)=>add(tint,-radius*Math.sin(a),radius*Math.cos(a),z,w,h,d,a,kind);
    block(STONE,r,0,size*.992,.11*r,.17*r);
    block(BRASS,r*1.037,0,size*.97,.023*r,.192*r);
    block(IRON,r*.997,0,size*.57,.039*r,.191*r);
    block(i%4?ICE:BONE,r*.966,0,size*.82,.009*r,.207*r,'lamp');
    if (!(i%4)) {
      block(BRASS,r*.968,0,size*.43,.26*r,.21*r);
      block(BONE,r*.975,0,size*.13,.21*r,.216*r,'lamp');
    }
  }
  return finish();
}

export function orrery(scene,m,index) {
  const mount=new THREE.Group();
  mount.rotation.y=m.yaw;
  scene.add(mount);
  const {add,finish}=carving();
  const frame=new THREE.Group();
  frame.position.set(0,2.21,-17.35);
  mount.add(frame);
  const ring=gear(64,3.27,index===0);
  ring.root.position.z=-1.12;
  frame.add(ring.root);
  const drums=m.faces.map((n,i)=>{
    const x=(i-1)*1.52,y=m.heights[i];
    const {disc,update}=drum(n);
    disc.position.set(x,y,0);
    frame.add(disc);
    add(STONE,x,y,-.75,.78,2.72,.49);
    for (const side of [-1,1]) {
      add(BRASS,x+side*.39,y,-.72,.061,2.9,.57);
      add(IRON,x,y+side*.96,-.44,.7,.4,.32);
      add(BRASS,x,y+side*1.4,-.55,.25,.25,.41,Math.PI/4);
      for (let j=0;j<n;j++) add(ICE,x+(j-(n-1)/2)*.15,y+.96*side,-.267,.08,.24,.05,0,'lamp');
    }
    return update;
  });
  for (const s of [-1,1]) {
    add(IRON,s*2.65,0,-.76,.55,3.82,1);
    add(BRASS,s*2.65,0,-.27,.34,4.14,.37);
    add(BONE,s*2.65,0,-.075,.074,3.75,.09,0,'lamp');
    add(STONE,s*1.26,0,-1.52,3.15,1.3,.66);
    for (let j=0;j<5;j++) {
      add(j%2?BRASS:IRON,s*(3.95+.36*j),0,-1.32,.26,8.2-j,1.41,-s*.17);
    }
  }
  const spindles=finish();
  frame.add(spindles.root);
  // One luminous pair of tracks for the gallery with power.
  const tracks=carving();
  for (let i=0;i<14;i++) for (const s of [-1,1]) {
    const at=new THREE.Matrix4().makeRotationY(-s*.41).setPosition(s*.31,.022,-3.6-.78*i);
    tracks.add(ICE,0,0,0,.69,.04,.083,0,'lamp',at);
  }
  const lane=tracks.finish();
  mount.add(lane.root);
  return (a,t,dt)=>{
    const open=a.stage>index;
    const active=a.stage===index;
    lane.light.color.setScalar(active?.78+.21*Math.sin(3*t):.033);
    spindles.light.color.setScalar(open?.85:active?.91:.22);
    ring.light.color.setScalar(active?.93:open?.47:.09);
    ring.root.rotation.z=t*(index===1?-.1:.083);
    for (const [i,update] of drums.entries()) update(active,open || active && m.order.indexOf(i)<a.stroke,t);
    // Raise the instrument out of the line of sight when its seals release.
    frame.position.y=THREE.MathUtils.damp(frame.position.y,open?8.6:2.21,2.15,dt);
  };
}
