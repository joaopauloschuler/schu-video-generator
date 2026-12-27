import * as THREE from 'three';
import { rng } from 'vidgen/music-time';

function lightning(random) {
  const points=[];
  function fork(start,dx,n) {
    let p=start;
    for (let i=0;i<n;i++) {
      const q=p.clone().add(new THREE.Vector3(dx+12*(random()-.5),-5,10*(random()-.5)));
      points.push(p,q);
      if (n>20 && i%9===7) fork(q,-3+random()*6,8);
      p=q;
    }
  }
  fork(new THREE.Vector3(0,163,0),.38,35);
  return new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(points),
    new THREE.LineBasicMaterial({color:0xedfcff,transparent:true,depthWrite:false}));
}

export function cityWeather(scene,sky,field) {
  const random=rng(217);
  const count=752,drops=new THREE.BufferGeometry();
  const pos=new THREE.BufferAttribute(new Float32Array(count*6),3);
  drops.setAttribute('position',pos);
  const rain=new THREE.LineSegments(drops,new THREE.LineBasicMaterial({
    transparent:true,color:0xc6e3ff,opacity:.41,depthWrite:false,
  }));
  const snow=new THREE.Points(drops,new THREE.PointsMaterial({
    transparent:true,color:0xf6faff,opacity:.84,depthWrite:false,size:.076,
  }));
  rain.frustumCulled=snow.frustumCulled=false;
  const bolt=lightning(random);
  scene.add(rain,snow,bolt);
  const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
  const offset=new THREE.Vector3(),wrap=n=>((n+16)%32+32)%32-16;
  return (camera,t,outdoors)=>{
    const {x,y,z}=camera.position;
    const weather=outdoors?field.air(x,y,z).weather:'Clear';
    const storm=weather==='Storm',phase=t%8.7;
    snow.visible=weather==='Snow';
    rain.visible=storm||weather==='Rain';
    bolt.visible=storm && phase<.57;
    if (bolt.visible) {
      offset.set(Math.sin(Math.floor(t/8.7)*3.8+1)*.54,0,-1).applyQuaternion(camera.quaternion);
      offset.y=0;
      offset.setLength(158);
      bolt.position.set(x+offset.x,field.height(x+offset.x,z+offset.z),z+offset.z);
      bolt.material.opacity=1-phase/.57;
    }
    const flash=bolt.visible && !reduced?bolt.material.opacity**2:0;
    const cover=storm?1:snow.visible?.52:rain.visible?.74:0;
    sky.uniforms.storm.value=cover;
    sky.uniforms.flash.value=flash;
    scene.fog.density=.00192+cover*.0036;
    scene.fog.color.multiplyScalar(1-cover*.35).addScalar(.17*flash);
    if (!cover) return;
    for (let i=0;i<count;i++) {
      const drift=snow.visible?Math.sin(i+t):0;
      const a=x+wrap(13.576*i-x+2.7*t+drift);
      const b=y+wrap(9.937*i-y-(snow.visible?2.3:18)*t);
      const c=z+wrap(3.372*i-z+t*.29);
      pos.setXYZ(i*2,a,b,c);
      pos.setXYZ(i*2+1,a+.078,b-.58,c);
    }
    pos.needsUpdate=true;
  };
}
