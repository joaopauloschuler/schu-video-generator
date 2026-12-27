import { PIGMENT_COLORS } from './universe-journal.mjs';
import * as THREE from '../../src/vidgen/data/three/three.core.js';
import { rng } from '../../src/vidgen/data/web/modules/music-time.js';
import { habitat,lanternPath,reply } from './universe-forest.mjs';
import { forestForms } from './universe-forest-forms.mjs';
import { INLET,STOPS,range } from './universe-surface.mjs';

const {sin,cos}=Math, {clamp,smoothstep}=THREE.MathUtils;
const cyan=0x45fff0;

function lights(scene,field,glow,forest) {
  const random=rng(204);
  const stems=[];
  for (let i=0;i<=68;i++) {
    const u=i/68,p=lanternPath(u);
    for (const side of [-1,1]) {
      stems.push({x:p.x+random()*.71,z:p.z+side*(1.62+random()*.78),u});
    }
  }
  for (const s of forest.subjects) {
    if (s.key!=='walker') continue;
    for (let i=0;i<9;i++) {
      stems.push({x:s.x+(1.62+.39*sin(i*2.4))*s.size,z:s.z+(1.82+.36*cos(i*2.4))*s.size,s});
    }
  }
  // Water crests break in a ring, echoing the travelling wave from the trees.
  for (let i=0;i<48;i++) {
    const a=i*Math.PI/24;
    stems.push({x:INLET.x+9*sin(a),z:INLET.z+9*cos(a),water:true});
  }
  const kit=new THREE.Object3D(),tint=new THREE.Color(),gold=new THREE.Color(0xff981c);
  const pods=new THREE.InstancedMesh(new THREE.SphereGeometry(1,6,4),new THREE.MeshBasicMaterial(),stems.length);
  const dots=new THREE.BufferGeometry();
  const positions=new THREE.BufferAttribute(new Float32Array(stems.length*3),3);
  const colors=new THREE.BufferAttribute(new Float32Array(stems.length*3),3);
  dots.setAttribute('position',positions);
  dots.setAttribute('color',colors);
  const mist=new THREE.Points(dots,new THREE.PointsMaterial({
    map:glow,vertexColors:true,transparent:true,depthWrite:false,blending:THREE.AdditiveBlending,size:3.6,
  }));
  pods.frustumCulled=mist.frustumCulled=false;
  scene.add(pods,mist);
  for (const s of stems) s.y=field.height(s.x,s.z);
  return (pose,t)=>{
    pods.visible=mist.visible=!!pose.stop && range(pose,INLET)<215;
    if (!pods.visible) return;
    const pulse=reply(t,forest.response);
    stems.forEach((p,i)=>{
      const wave=p.water?pulse:Math.max(0,cos(2.6*t-29*(p.u??0)))**8;
      const brush=1-smoothstep(range(p,pose),.6,4);
      const browsing=p.s?.behavior==='Browsing';
      const k=Math.max(brush,browsing?1:wave*.8);
      const h=p.water?.052+1.04*wave:p.s?p.s.size*(.27+.081*sin(i)-.16*Number(browsing)):
        .13+.12*randomHeight(i)+.21*k;
      const r=p.water?.17:.043+.033*k;
      kit.position.set(p.x,p.y+h,p.z);
      kit.scale.set(r,h*1.12,r);
      kit.rotation.z=p.water?0:.22*sin(i+t*1.6);
      kit.updateMatrix();
      pods.setMatrixAt(i,kit.matrix);
      tint.setHex(cyan).lerp(gold,Math.max(brush,Number(browsing),p.water?wave:0)).multiplyScalar(.35+1.82*k);
      pods.setColorAt(i,tint);
      positions.setXYZ(i,p.x,p.y+2*h,p.z);
      colors.setXYZ(i,tint.r,tint.g,tint.b);
    });
    pods.instanceMatrix.needsUpdate=pods.instanceColor.needsUpdate=true;
    positions.needsUpdate=colors.needsUpdate=true;
  };
}
const randomHeight=i=>.5+.5*sin(i*19.72);

export function forestView(scene,plan,field,art) {
  const forest=habitat(plan,field);
  forestForms(scene,field,forest.subjects);
  const groundShade=new THREE.MeshBasicMaterial({map:art.glow,color:0x000000,depthWrite:false,transparent:true});
  const shade=new THREE.PlaneGeometry(4.6,7.2).rotateX(-Math.PI/2);
  for (const s of forest.subjects) {
    if (s.key!=='walker') continue;
    s.shadow=new THREE.Mesh(shade,groundShade);
    s.shadow.scale.setScalar(s.size);
    scene.add(s.shadow);
  }
  const flicker=lights(scene,field,art.glow,forest);
  const orchid=forest.subjects.find(s=>s.key==='fern');
  forest.tint=PIGMENT_COLORS[orchid.traits.pigment];
  forest.spread=orchid.traits.span/100;
  forest.update=(pose,t)=>{
    for (const s of forest.subjects) {
      if (pose.stop) s.update(pose,t);
      else s.object.visible=false;
      if (!s.shadow) continue;
      s.shadow.visible=s.object.visible;
      if (!s.shadow.visible) continue;
      const {x,y,z}=s.object.position;
      s.shadow.position.set(x,y+.045,z);
      s.shadow.rotation.set(field.height(x,z-.5)-field.height(x,z+.5),s.object.rotation.y,
        field.height(x+.5,z)-field.height(x-.5,z),'ZXY');
    }
    flicker(pose,t);
  };
  const sample=new THREE.Vector3();
  forest.obstructed=(subject,origin)=>{
    const d=origin.distanceTo(subject.position);
    for (let k=.35;k<d-.33;k+=.36) {
      const {x,y,z}=sample.lerpVectors(origin,subject.position,k/d);
      if (field.height(x,z)>y || field.blocked?.(x,z,.02)) return true;
    }
    return false;
  };
  return forest;
}

/** Point a variable focal length lens from the roof mast or the hiker's eye. */
export function watchSubject(pose,camera,field) {
  const s=pose.watch;
  if (!s) return;
  if (!pose.parked) camera.position.set(pose.x,field.height(pose.x,pose.z)+3.68,pose.z);
  focusSubject(camera,s);
}

export function focusSubject(camera,s) {
  const distance=camera.position.distanceTo(s.position);
  const half=s.radius*Math.max(1.29,1.49/camera.aspect);
  camera.fov=clamp(360/Math.PI*Math.atan2(half,distance),4,98);
  camera.lookAt(s.position);
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld();
}
