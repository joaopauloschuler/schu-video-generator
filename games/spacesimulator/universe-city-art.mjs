import * as THREE from 'three';
import { texture } from './airfield.mjs';
import { craftKit } from 'vidgen/space-craft';
import { amber,cyan,lamp,red } from './universe-cabin-art.mjs';

const lights=new Set([amber,cyan,lamp,red]);

// Batch the entire town by profile and finish, including the lit windows.
// Local geometry and decals belong to this visit. Vidgen owns its shared maps.
export function cityArt(scene) {
  const kit=craftKit({seed:371,detail:'far',lit:1});
  const coat=new THREE.MeshPhongMaterial({shininess:24,specular:0x282d35});
  const foliage=new THREE.MeshLambertMaterial({flatShading:true});
  const lit=new THREE.MeshBasicMaterial();
  const glow=texture(64,64,c=>{
    const halo=c.createRadialGradient(32,32,0,32,32,32);
    for (const [x,a] of [[0,1],[.065,.77],[.26,.24],[.55,.075],[1,0]]) halo.addColorStop(x,'rgba(255,255,255,'+a+')');
    c.fillStyle=halo;
    c.fillRect(0,0,64,64);
  });
  const bloom=new THREE.MeshBasicMaterial({map:glow,transparent:true,blending:THREE.AdditiveBlending,depthWrite:false});
  const geometries={
    box:new THREE.BoxGeometry(),drum:new THREE.CylinderGeometry(1,1,1,24),
    arch:new THREE.TorusGeometry(1,.076,7,36),dome:new THREE.SphereGeometry(1,16,8),
    pool:new THREE.PlaneGeometry().rotateX(-Math.PI/2),pine:new THREE.ConeGeometry(1,1,7),
    rock:new THREE.DodecahedronGeometry(1),
  };
  const batches=new Map(), matrix=new THREE.Object3D(), textures=[glow];
  const positions=[],colors=[],color=new THREE.Color();
  function part(shape,tint,x,y,z,w,h,d,pitch=0,yaw=0,roll=0) {
    const material=shape==='pool'?bloom:shape==='pine'||shape==='rock'?foliage:lights.has(tint)?lit:coat;
    const key=shape+material.id;
    if (!batches.has(key)) batches.set(key,{shape,material,instances:[]});
    matrix.position.set(x,y,z);
    matrix.scale.set(w,h,d);
    matrix.rotation.set(pitch,yaw,roll,'YXZ');
    matrix.updateMatrix();
    batches.get(key).instances.push({at:matrix.matrix.clone(),tint});
  }
  function box(tint,x,y,z,w,h,d,yaw=0,pitch=0,roll=0) {
    part('box',tint,x,y,z,w,h,d,pitch,yaw,roll);
  }
  function drum(tint,x,y,z,r,h) { part('drum',tint,x,y,z,r,h,r); }
  function hoop(tint,x,y,z,r,flat=false) {
    part('arch',tint,x,y,z,r,r,r,flat?Math.PI/2:0);
  }
  function beacon(tint,x,y,z) {
    positions.push(x,y,z);
    colors.push(...color.setHex(tint).toArray());
  }
  function pine(x,y,z,s,variant) {
    const hue=[0x27735c,0x264b41,0x496932][variant];
    part('pine',0x352932,x,y+s*.24,z,s*.078,s*.7,s*.078);
    part('pine',hue,x,y+s*.515,z,s*.289,s*.75,s*.262,0,x);
    part('pine',variant===1?0x3a835b:0x629445,x,y+s*.77,z,s*.226,s*.625,s*.208,0,z);
  }
  function sign(text,x,y,z,width=7,yaw=0) {
    const map=texture(512,96,c=>{
      c.fillStyle='#0b1d32'; c.fillRect(0,0,512,96);
      c.fillStyle='#74fff8'; c.fillRect(4,5,12,86);
      c.fillStyle='#ecffff';
      c.font='bold 54px sans-serif';
      c.textAlign='center';
      c.fillText(text.toUpperCase(),261,66,458);
    });
    textures.push(map);
    const placard=new THREE.Mesh(new THREE.PlaneGeometry(width,width*96/512),new THREE.MeshBasicMaterial({map}));
    placard.position.set(x,y,z);
    placard.rotation.y=yaw;
    scene.add(placard);
  }
  function finish() {
    for (const {shape,instances,material} of batches.values()) {
      const mesh=new THREE.InstancedMesh(geometries[shape],material,instances.length);
      instances.forEach(({at,tint},i)=>{
        mesh.setMatrixAt(i,at);
        mesh.setColorAt(i,color.setHex(tint));
      });
      mesh.receiveShadow=mesh.castShadow=material===coat||material===foliage;
      scene.add(mesh);
    }
    batches.clear();
    const dots=new THREE.BufferGeometry();
    dots.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
    dots.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));
    const lights=new THREE.Points(dots,new THREE.PointsMaterial({
      size:7.2,vertexColors:true,map:glow,transparent:true,blending:THREE.AdditiveBlending,depthWrite:false,
    }));
    scene.add(lights);
    return day=>{
      lit.color.setScalar(1.66-.98*day);
      bloom.opacity=.66-.58*day;
      lights.material.opacity=1-.65*day;
    };
  }
  function dispose() {
    const materials=new Set(),buffers=new Set();
    scene.traverse(obj=>{
      if (obj.geometry && !obj.isSprite) buffers.add(obj.geometry);
      if (obj.material) materials.add(obj.material);
      if (obj.isInstancedMesh) obj.dispose();
    });
    for (const m of materials) m.dispose();
    for (const geo of buffers) geo.dispose();
    for (const map of textures) map.dispose();
  }
  return {
    part,box,drum,hoop,beacon,pine,sign,kit,glow,finish,dispose,
    rock:(x,y,z,w,tint)=>part('rock',tint,x,y,z,w,.74*w,.86*w,.2,x,.4),
    pool:(tint,x,y,z,w)=>part('pool',tint,x,y,z,w,1,w),
  };
}
