import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { distantPort } from './universe-tether.mjs';
import { planetWorks } from './universe-heavens.mjs';
import { cityPlan,BLOCK } from './universe-city-plan.mjs';

// Project at the scale of the planet pass. The landing beacons and orbital
// works are exaggerated to stay legible even through a ship window.
function foundry() {
  const parts=[];
  function block(tint,x,y,z,w,h,d) {
    const g=new THREE.BoxGeometry(w,h,d).translate(x,y,z);
    const color=new THREE.Color(tint),count=g.attributes.position.count;
    const rgb=new THREE.Float32BufferAttribute(new Float32Array(count*3),3);
    for (let i=0;i<count;i++) {
      const side=g.attributes.normal.getX(i);
      color.setHex(tint).multiplyScalar(1-.63*Math.abs(side));
      rgb.setXYZ(i,color.r,color.g,color.b);
    }
    g.setAttribute('color',rgb);
    parts.push(g);
  }
  block(0xb4d6ec,0,0,0,1.9,.11,.17);
  block(0x425067,0,0,0,.73,.78,.51);
  block(0xff9237,-.21,.14,0,.18,1.03,.54);
  block(0xfdc068,.09,.59,0,.77,.14,.21);
  block(0x9dfdff,.12,0,.27,.32,.23,.11);
  for (const side of [-1,1]) {
    for (let i=0;i<3;i++) block(0x3576ba,(.57+i*.27)*side,0,0,.23,.81,.1);
    block(0x81ffff,side*1.21,0,0,.086,.34,.14);
  }
  const factory=new THREE.Mesh(mergeGeometries(parts),new THREE.MeshBasicMaterial({vertexColors:true}));
  factory.scale.setScalar(.089);
  return factory;
}

function landingLights() {
  const geometry=new THREE.BufferGeometry();
  const pos=[],colors=[];
  for (let i=0;i<192;i++) {
    pos.push(0,0,1);
    colors.push(...new THREE.Color(i%4?0xffb85b:0xa7fff8).toArray());
  }
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(pos,3));
  geometry.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));
  const lights=new THREE.Points(geometry,new THREE.ShaderMaterial({
    vertexColors:true,transparent:true,blending:THREE.AdditiveBlending,depthWrite:false,
    vertexShader:`
      varying vec3 rgb;
      void main(){
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
        gl_PointSize=clamp(16.*length(modelMatrix[0].xyz)/gl_Position.w,1.,6.);
        rgb=color;
      }`,
    fragmentShader:`
      varying vec3 rgb;
      void main(){
        vec2 p=gl_PointCoord-.5;
        gl_FragColor=vec4(rgb,exp(-17.*dot(p,p)));
        #include <colorspace_fragment>
      }`,
  }));
  lights.scale.setScalar(1.015);
  lights.renderOrder=3;
  return lights;
}

// Draw streets at planet scale, retaining the settled plots and their neighbours.
function mapLights(lights,plan) {
  const pos=lights.geometry.attributes.position;
  let count=0;
  function add(x,z) {
    const u=.045*x/BLOCK,v=-.045*z/BLOCK;
    if (count<pos.count) pos.setXYZ(count++,u,v,Math.sqrt(1-u*u-v*v));
  }
  for (const {x,z} of plan.sites) {
    for (const side of [-18,18]) for (const step of [-18,0,18]) {
      add(x+step,z+side);
      if (!step) add(x+side,z);
    }
  }
  for (const {x,z} of plan.homes) add(x,z);
  pos.needsUpdate=true;
  lights.geometry.setDrawRange(0,count);
  lights.geometry.computeBoundingSphere();
}

export function orbitalCity(scene,flare) {
  const frame=new THREE.Group(),lights=landingLights(),dock=foundry();
  const beacon=new THREE.Sprite(new THREE.SpriteMaterial({
    map:flare(),depthWrite:false,transparent:true,color:0x74faff,blending:THREE.AdditiveBlending,
  }));
  beacon.position.z=1.019;
  beacon.renderOrder=4;
  const spot=new THREE.Group();
  spot.add(lights,beacon);
  const factories=Array.from({length:4},()=>dock.clone());
  frame.add(spot,...factories);
  scene.add(frame);
  const basis=new THREE.Matrix4(),untwist=new THREE.Quaternion();
  const axis=new THREE.Vector3(-.32,1,.36).normalize();
  let last,colonyKey,port,projects,contract;
  return (colony,world,right,up,toward,t,genesis,here,showPort=true,stellar)=>{
    frame.visible=!!colony && world.object.visible;
    if (!frame.visible) return;
    frame.position.copy(world.object.position);
    frame.scale.copy(world.object.scale);
    frame.quaternion.setFromRotationMatrix(basis.makeBasis(right,up,toward));
    // Keep the landing site just on the night side of the terminator.
    const offset=world.spinner.rotation.y-1.45;
    spot.rotation.set(['borealis','dawn'].includes(colony.site)?.08:.24,.48,0);
    spot.quaternion.premultiply(untwist.setFromAxisAngle(axis,offset));
    const key=genesis.month+' '+colony.port.map(j=>j.type+j.slot).join()+' '+colony.population+' '+colony.buildings.map(b=>b.plot).join();
    if (last!==colony || key!==colonyKey) {
      last=colony;
      colonyKey=key;
      const plan=cityPlan(genesis,here);
      mapLights(lights,plan);
      port?.dispose();
      port=distantPort(spot,plan.report.port,true);
    }
    if (stellar!==contract) {
      contract=stellar;
      projects?.dispose();
      projects=planetWorks(spot,stellar,beacon.material.map,true);
    }
    projects?.turn(t);
    if (port) {
      port.frame.visible=showPort;
      if (showPort) port.update(t);
    }
    beacon.scale.setScalar(.24+.13*Math.sin(t*2.61)**12);
    factories.forEach((mesh,i)=>{
      mesh.visible=colony.buildings.some(b=>b.plot===25+i);
      if (!mesh.visible) return;
      const a=.49+.015*t+i*1.57, r=1.26+.04*i;
      mesh.position.set(-Math.cos(a)*r,.38*Math.sin(a)*r,.925*Math.sin(a)*r);
      mesh.rotation.set(.17,.45*Math.sin(t*.12+i),-.3);
    });
    return beacon;
  };
}
