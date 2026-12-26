import * as THREE from 'three';
import { button,el } from './yard-ui.mjs';
import { bounds } from './yard-spatial.mjs';
import { ICE, BONE } from './universe-ring.mjs';

function wake(app) {
  const root=new THREE.Group();
  const box=bounds(app.v.flight.blueprint);
  const radius=.58*box.getSize(new THREE.Vector3()).length();
  const center=box.getCenter(new THREE.Vector3());
  const arc=new THREE.TorusGeometry(1,.016,7,84);
  for (const tint of [ICE,BONE,ICE]) {
    const ring=new THREE.Mesh(arc,new THREE.MeshBasicMaterial({
      color:tint,blending:THREE.AdditiveBlending,transparent:true,depthWrite:false,
    }));
    root.add(ring);
  }
  app.view.scene.add(root);
  return {
    update(age) {
      root.quaternion.copy(app.view.ship.object.quaternion);
      root.position.copy(center).applyQuaternion(root.quaternion);
      root.children.forEach((ring,i)=>{
        const t=Math.max(0,Math.min(1,age-i*.12));
        ring.position.z=(2.7*t-1)*radius;
        ring.scale.setScalar((.7+t)*radius);
        ring.material.opacity=Math.sin(Math.PI*t);
      });
    },
    dispose() {
      root.removeFromParent();
      for (const ring of root.children) ring.material.dispose();
      arc.dispose();
    },
  };
}

export function installPulse(app) {
  let start=-Infinity,effect;
  const pulse=button('Mirror',()=>{
    if (!app.blocked && app.mode==='flight' && app.act('mirrorPulse')) {
      start=app.v.flight.elapsed;
      app.notice('Mirror pulse · 60 m/s forward',false,1600);
    }
  },'mirror','Mirror pulse · 60 m/s forward in manual flight (M)');
  pulse.id='mirrorPulse';
  pulse.hidden=true;
  el('cameraBar').insertBefore(pulse,el('cameraBar').querySelector('.tools'));
  document.addEventListener('keydown',e=>{
    if (app.blocked || e.defaultPrevented || e.repeat || e.altKey || e.ctrlKey || e.metaKey || e.isComposing ||
        e.code!=='KeyM' || app.mode!=='flight' || pulse.hidden || e.target.closest('input,select,textarea')) return;
    pulse.click();
  });
  app.on('frame',()=>{
    const {v}=app;
    pulse.hidden=!v.upgrades.mirror || !!v.transit || !!v.incident;
    const age=v.transit?.drive==='mirror'?v.flight.elapsed%1.24:v.flight.elapsed-start;
    if (app.mode==='flight' && age>=0 && age<1.24 && v.upgrades.mirror) {
      effect??=wake(app);
      effect.update(age);
    } else if (effect) {
      effect.dispose();
      effect=null;
    }
  });
}
