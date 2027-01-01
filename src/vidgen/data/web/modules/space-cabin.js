import * as THREE from 'three';
import { bake, texture } from 'vidgen/space-fittings';
import { surfaceMaterial } from './surface-maps.js';
import { craftKit } from 'vidgen/space-craft';

export const alloy=0xc2cbd0, ink=0x121f30, seam=0x070f19, steel=0x658197, white=0xb7c8d4, blue=0x284866;
export const gold=0xf98e22, cyan=0x79ffff, amber=0xffbd5a, lamp=0xffefd5, red=0xff6047;
export const both=[-1,1];
const lamps=new Set([cyan,amber,lamp,red]);

// Shared painted metal, strip lights and screen graphics. Bake repeated
// fittings to a few draw calls, retaining a single copy of each mesh.
export function cabinArt({batchSigns=false,plating=true}={}) {
  const kit=craftKit({seed:84});
  const m=kit.materials;
  if (plating) {
    m.enamel=m.paint.clone();
    m.enamel.color.set(0xffffff);
    m.enamel.metalness=.26;
    m.enamel.roughness=.68;
  } else {
    m.alloy=surfaceMaterial('alloy',{vertexColors:true,metalness:.82,roughness:.38});
    m.enamel=surfaceMaterial('lacquer',{vertexColors:true,metalness:.055,roughness:.435});
  }
  m.glazing=new THREE.MeshStandardMaterial({name:'glazing',vertexColors:true,metalness:.12,roughness:.22});
  m.lit=new THREE.MeshBasicMaterial({vertexColors:true});
  const finish=color=>lamps.has(color)?'lit':!plating && color===alloy?'alloy':'enamel';
  const groups=new Map(), decals=new Map();
  function build(name,draw) {
    if (!groups.has(name)) {
      const bins=kit.bins(), extras=[];
      function part(color,geometry,position,rotation=[],skin=finish(color)) {
        const at=new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(...rotation)).setPosition(...position);
        if (!m[skin]) m[skin]=surfaceMaterial(skin,{vertexColors:true});
        bins.add(skin,geometry,{at,tint:new THREE.Color(color).toArray()});
      }
      function box(color,size,position,rotation,skin) {
        part(color,new THREE.BoxGeometry(...size),position,rotation,skin);
      }
      function rod(color,a,b,r=.015) {
        bins.rod(finish(color),new THREE.Vector3(...a),new THREE.Vector3(...b),r,10,
          {tint:new THREE.Color(color).toArray()});
      }
      function hoop(color,r,z,thick=.014) {
        part(color,new THREE.TorusGeometry(r,thick,8,48),[0,0,z]);
      }
      function sign(text,w,h,pos,rotation=[],screen=false) {
        const key=(screen?'display':'label')+text;
        if (!decals.has(key)) decals.set(key,display(text,screen));
        const mesh=new THREE.Mesh(new THREE.PlaneGeometry(w,h),decals.get(key));
        mesh.position.set(...pos);
        mesh.rotation.set(...(rotation.length ? rotation : [0,0,0]));
        extras.push(mesh);
      }
      draw({part,box,rod,hoop,sign});
      const group=bins.group(name);
      if (batchSigns && extras.length) {
        const signs=new THREE.Group();
        signs.add(...extras);
        bake(signs);
        group.add(...signs.children);
      } else if (extras.length) group.add(...extras);
      groups.set(name,group);
    }
    return groups.get(name).clone();
  }
  function dispose() {
    for (const group of groups.values()) group.traverse(obj => obj.geometry?.dispose());
    for (const material of Object.values(m)) material.dispose();
    for (const material of decals.values()) {
      material.map.dispose();
      material.dispose();
    }
  }
  function dim(blackout) {
    m.lit.color.setScalar(blackout?.048:1);
    for (const decal of decals.values()) decal.color.setScalar(blackout?.13:1);
  }
  return {build,dim,dispose};
}

function display(text,instrument) {
  const map=texture(512,instrument?268:80,g=>paintDisplay(g,text,instrument));
  return new THREE.MeshBasicMaterial({map});
}

function paintDisplay(g,text,instrument) {
  const c=g.canvas;
  const aqua='#75f5ef', warm='#ffb650';
  const panel=g.createLinearGradient(0,0,0,c.height);
  panel.addColorStop(0,'#173b51'); panel.addColorStop(1,'#04101c');
  g.fillStyle=panel;
  g.fillRect(0,0,c.width,c.height);
  g.fillStyle=aqua;
  g.fillRect(0,0,8,c.height);
  g.fillStyle='#effffa';
  if (!instrument) {
    g.font='bold 43px Arial';
    g.textAlign='center';
    g.fillText(text.toUpperCase(),256,55,465);
  } else {
    g.font='bold 22px monospace';
    g.fillText('SCHU   /   '+text.toUpperCase(),24,33,445);
    g.strokeStyle='#30566a'; g.lineWidth=1;
    for (let i=0;i<20;i++) {
      g.strokeRect(17+i*24,49,24,204);
      if (i<8) g.strokeRect(17,49+i*25.5,480,25.5);
    }
    g.lineWidth=2;
    for (let i=0;i<5;i++) {
      g.strokeStyle=i===4?warm:aqua;
      g.beginPath();
      g.ellipse(142,149,24+i*22,15+i*15,-.38,0,Math.PI*2);
      g.stroke();
      g.fillStyle=warm;
      g.fillRect(172+13*i,126+i*7,9,9);
    }
    g.fillStyle='#ecffff';
    g.beginPath(); g.arc(142,149,12,0,Math.PI*2); g.fill();
    for (let k=0;k<2;k++) {
      g.strokeStyle=k?warm:aqua;
      g.beginPath();
      for (let x=0;x<194;x++) g.lineTo(289+x,95+82*k-26*Math.sin(.113*x)*Math.cos(.054*x+k));
      g.stroke();
    }
    for (let i=0;i<21;i++) {
      g.fillStyle=i%6? aqua:warm;
      g.fillRect(289+i*9,224,6,17);
    }
  }
}
