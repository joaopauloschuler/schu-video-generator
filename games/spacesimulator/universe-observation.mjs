import * as THREE from 'three';
import { texture } from './airfield.mjs';
import { bounds } from './yard-spatial.mjs';
import { cabinArt, both, white, steel, blue, ink, seam, gold, amber, lamp, cyan } from './universe-cabin-art.mjs';
import { consoleBay, rack } from './universe-fittings.mjs';
import { OVERLOOK, deckLens } from './universe-city-plan.mjs';

// Machined lips step back towards the glass. The open centre is a sightline
// into the same scene used by Street, so the city and sky need only one pass.
function windowBay({part,rod,box}) {
  for (const [tint,margin,z,depth] of [
    [seam,0,-2.55,.09],[steel,.028,-2.45,.074],[ink,.079,-2.366,.093],
    [blue,.111,-2.263,.06],[seam,.17,-2.193,.082],
  ]) {
    const w=1.87+margin,h=.94+margin,cut=.32+margin*.58;
    const wall=new THREE.Shape();
    wall.moveTo(-2.25,-1.62).lineTo(-2.25,1.62).lineTo(2.25,1.62).lineTo(2.25,-1.62).closePath();
    const opening=new THREE.Path();
    opening.moveTo(w,h-cut).lineTo(w-cut,h).lineTo(cut-w,h).lineTo(-w,h-cut)
      .lineTo(-w,cut-h).lineTo(cut-w,-h).lineTo(w-cut,-h).lineTo(w,cut-h).closePath();
    wall.holes.push(opening);
    part(tint,new THREE.ExtrudeGeometry(wall,{depth,bevelThickness:.009,bevelSize:.009,bevelSegments:2}),[0,-.1,z]);
  }
  for (const s of both) {
    box(steel,[.115,2.83,.21],[s*2.14,-.1,-2.01]);
    box(ink,[.12,1.62,.07],[s*2.14,-.1,-1.9]);
    rod(gold,[s*2.05,-.78,-1.82],[s*2.05,.58,-1.82],.034);
    box(cyan,[.014,.7,.012],[s*1.95,-.1,-2.248]);
    box(steel,[1.8,.07,.083],[0,s*1.115-.1,-2.065]);
    box(lamp,[1.67,.02,.091],[0,s*1.115-.1,-2.056]);
    for (const end of both) {
      const y=end*.89-.1,x=s*1.83,tilt=[0,0,-s*end*Math.PI/4];
      box(steel,[.56,.096,.047],[x,y,-2.177],tilt);
      box(ink,[.49,.067,.052],[x,y,-2.163],tilt);
      box(amber,[.33,.016,.061],[x,y,-2.152],tilt);
      for (const d of both) {
        const a=x+s*d*.15,b=y-end*d*.15;
        rod(white,[a,b,-2.14],[a,b,-2.118],.019);
      }
      for (let j=0;j<5;j++) box(j===4?gold:steel,[.025,.125,.043],[s*1.97,end*(.39+j*.049)-.1,-2.229],[0,0,Math.PI/2]);
    }
  }
}

// Faint internal reflections and registration marks, kept off the suns.
function glazing() {
  const map=texture(1024,512,c=>{
    for (const s of both) {
      c.save();
      c.translate(s<0?1024:0,0);
      c.scale(s,1);
      const edge=c.createLinearGradient(0,0,171,0);
      edge.addColorStop(0,'#8ceeff5e');
      edge.addColorStop(.17,'#88dfff0c');
      edge.addColorStop(1,'#6bdfff00');
      c.fillStyle=edge;
      c.fillRect(0,0,171,512);
      c.fillStyle='#d5ffff80';
      for (let j=-12;j<=12;j++) c.fillRect(16,256+j*12,j%4?5:15,1.5);
      c.transform(1,0,-.33,1,0,0);
      c.fillStyle='#cdefff0a';
      c.fillRect(101,0,40,512);
      c.fillRect(147,0,6,512);
      c.restore();
    }
  });
  const pane=new THREE.Mesh(new THREE.PlaneGeometry(3.79,1.93),
    new THREE.MeshBasicMaterial({map,transparent:true,blending:THREE.AdditiveBlending,depthWrite:false}));
  pane.position.set(0,-.1,-2.56);
  pane.renderOrder=5;
  return pane;
}

export function pressureWindow(art) {
  const bay=new THREE.Group(),pane=glazing();
  bay.add(pane,art.build('Observation window',windowBay));
  return {bay,dispose() {
    pane.material.map.dispose();
    pane.material.dispose();
    pane.geometry.dispose();
  }};
}

function lounge({part,rod,box}) {
  for (const side of both) {
    box(ink,[4.5,.08,5.1],[0,side*1.57-.1,0]);
    for (let i=-4;i<=4;i++) {
      box(side<0?blue:steel,[.477,.054,5.06],[.49*i,side*1.51-.1,0]);
    }
    for (const end of both) {
      box(seam,[.11,.097,4.31],[end*1.7,side*1.46-.1,0]);
      box(side<0?cyan:lamp,[.053,.105,4.25],[end*1.7,side*1.445-.1,0]);
    }
    // Handrail and sockets supporting the inclined instrument cases.
    const x=side*1.21;
    rod(steel,[x,-1.58,-1.85],[x,-.73,-1.85],.087);
    rod(gold,[x,-1.11,-1.85],[x,-1.022,-1.85],.092);
    box(blue,[.79,.134,.465],[x,-.85,-1.86],[0,-side*.38,0]);
    box(steel,[.82,.058,.481],[x,-.784,-1.86],[0,-side*.38,0]);
    rod(steel,[side*.47,-.795,-1.99],[side*.47,-1.58,-1.99],.039);
    rod(gold,[side*.415,-.795,-1.99],[side*.52,-.795,-1.99],.053);
  }
  rod(ink,[-2.14,-.795,-1.99],[2.14,-.795,-1.99],.047);
  rod(steel,[-2.14,-.763,-1.974],[2.14,-.763,-1.974],.022);
  box(ink,[4.5,3.22,.15],[0,-.1,2.46]);
  // A backlit recess for the founding ship.
  for (const [tint,r] of [[steel,.91],[cyan,.85],[blue,.78]]) {
    part(tint,new THREE.TorusGeometry(r,.02,8,72),[0,-.12,2.365]);
  }
  for (const [tint,r,y,h] of [[blue,.51,-1.195,.81],[gold,.54,-.91,.04],[steel,.61,-.79,.09],[cyan,.57,-.73,.03]]) {
    part(tint,new THREE.CylinderGeometry(r,r,h,40),[0,y,1.66]);
  }
}

// Borrow the actual flight meshes for a scale model. No second flight state,
// no material edits, and remove it before the city releases its own buffers.
export function shipDisplay(ship,blueprint,diameter,maxHeight=Infinity) {
  const hull=ship.object.clone();
  const box=bounds(blueprint);
  hull.position.copy(box.getCenter(new THREE.Vector3())).negate();
  hull.quaternion.identity();
  hull.traverse(o=>{
    if (o.isLight||o.isSprite||o.userData.plume) o.visible=false;
    o.castShadow=o.receiveShadow=false;
  });
  const pivot=new THREE.Group();
  pivot.add(hull);
  const extent=box.getSize(new THREE.Vector3());
  pivot.scale.setScalar(Math.min(diameter/extent.length(),maxHeight/extent.y));
  return pivot;
}

export function observationDeck(scene,ship,blueprint) {
  const art=cabinArt(),room=new THREE.Group(),bay=new THREE.Group();
  const window=pressureWindow(art),name=blueprint.name.split(' • ')[0];
  const model=shipDisplay(ship,blueprint,1.36);
  model.position.set(0,0,1.65);
  const fill=new THREE.PointLight(0xb5e9ff,2,4);
  fill.position.set(0,.36,-.71);
  room.position.set(OVERLOOK.x,OVERLOOK.y,OVERLOOK.z);
  room.rotation.y=OVERLOOK.yaw;
  room.add(bay,fill,model);
  scene.add(room);
  bay.add(window.bay,art.build('Gallery',lounge));
  const plate=art.build('Nameplate',({box,sign})=>{
    box(blue,[.83,.176,.083],[0,-.828,-1.945]);
    sign(name,.753,.126,[0,-.823,-1.90]);
  });
  const lift=art.build('Street lift',({box,sign})=>{
    box(steel,[1.18,2.49,.1],[1.53,-.35,2.32]);
    for (const side of both) {
      box(blue,[.5,2.35,.1],[1.53+side*.26,-.35,2.24]);
      box(cyan,[.018,1.76,.025],[1.53+side*.05,-.34,2.18]);
      box(ink,[.31,.47,.05],[1.53+side*.27,.04,2.17]);
    }
    sign('Street  ↓',.95,.18,[1.53,.63,2.15],[0,Math.PI,0]);
  });
  bay.add(plate,lift);
  for (const side of both) {
    const wall=art.build('Observation window',windowBay);
    wall.rotation.y=side*Math.PI/2;
    wall.scale.set(1.14,1,.89);
    bay.add(wall);
    const label=side<0?'Orbit':'Telemetry';
    const console=art.build(label,b=>consoleBay(b,label,0,0,0));
    console.scale.setScalar(1.71);
    console.rotation.y=-side*.38;
    console.position.set(side*1.21,-.611,-1.93);
    bay.add(console);
    if (side>0) continue;
    const garden=art.build('Nursery',b=>rack(b,'greenhouse'));
    garden.rotation.y=Math.PI;
    garden.scale.setScalar(1.77);
    garden.position.set(side*1.49+1.22,-.13,.72);
    bay.add(garden);
  }
  room.traverse(o=>{ o.castShadow=o.receiveShadow=false; });
  return {
    update(pose,aspect,day,t) {
      room.visible=pose.view==='deck';
      if (!room.visible) return;
      const {width,height}=deckLens(aspect);
      bay.scale.set(width,height,1);
      plate.scale.x=Math.min(1.36,height/width);
      fill.intensity=2.65-1.32*day;
      model.rotation.set(.25,t*.24,0);
    },
    dispose() {
      room.removeFromParent();
      window.dispose();
      art.dispose();
    },
  };
}
