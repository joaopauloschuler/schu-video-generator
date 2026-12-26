import * as THREE from 'three';
import { craftKit } from 'vidgen/space-craft';
import { planet } from 'vidgen/space-bodies';
import { bounds } from './yard-spatial.mjs';
import { createShip } from './yard-ship.mjs';
import { createTitanFlightView } from './titan-flight-view.mjs';
import { createSaturnGlobe } from './titan-transfer-view.mjs';
import { createJupiterGlobe } from './europa-transfer-view.mjs';
import { createLanderView } from './europa-ice-view.mjs';
import { europaDiving } from './europa-sub.mjs';
import { createEuropaSubView } from './europa-sub-view.mjs';
import { lightSail } from './proxima-sail.mjs';
import { createProximaTransferView } from './proxima-transfer-view.mjs';

// Fit the existing chase cameras to an arbitrary blueprint. The yard's
// nose is −Z, the lander and transfer rig both point up along +Y.
function rig(ship,f) {
  const box = bounds(f.blueprint), center = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3()), object = new THREE.Group();
  const air = f.destination==='titan', ice = f.destination==='europa';
  const span = air ? 16 : ice ? 8 : 28;
  const scale = span / Math.max(size.x,size.y,size.z);
  const hull = new THREE.Group();
  hull.scale.setScalar(scale);
  if (!air) hull.rotation.set(Math.PI/2,ice ? .52 : .28,0,'YXZ');
  object.add(hull);
  hull.add(ship.object);
  function update() {
    ship.update(f);
    ship.object.position.copy(center).negate();
  }
  if (air) return scene => {
    scene.add(object);
    return (flight,pose) => {
      object.position.set(flight.x,flight.altitude+1.35,-flight.y);
      object.rotation.set(pose.pitch,-pose.heading,-pose.bank,'YXZ');
      update();
    };
  };
  if (ice) {
    ship.object.traverse(node => { if (node.isMesh && !node.userData.plume) node.castShadow = true; });
    return {object,size:{length:size.z*scale},update};
  }
  const sail = lightSail();
  object.add(sail.object);
  const kit = craftKit({seed:761,accent:0xff682b,foil:'gold',lit:.85});
  return {object,kit,update(flight,plan) {
    sail.object.visible = flight.stage==='proximaSail' || flight.stage==='proximaBeam';
    if (sail.object.visible) sail.update(flight,plan);
    update();
  }};
}

// After detaching the shared yard kit, free the one-use worlds including
// reflection targets, baked globe maps, instancing and shadow buffers.
function release(scene) {
  const resources = new Set();
  scene.traverse(node => {
    if (node.isInstancedMesh) resources.add(node);
    if (node.shadow) resources.add(node.shadow);
    if (node.geometry) resources.add(node.geometry);
    if (!node.material) return;
    for (const mat of [node.material].flat()) {
      if (resources.has(mat)) continue;
      resources.add(mat);
      const uniforms = Object.values(mat.uniforms??{}).map(u => u.value);
      for (const item of [...Object.values(mat),...uniforms]) {
        if (item?.isTexture) resources.add(item.renderTarget??item);
      }
    }
  });
  for (const item of resources) item.dispose();
  scene.clear();
}

/** The flight deck owns the renderer, timing and capture events. The
 * transparent instrument layer stays out of snapshots and recordings. */
export function createExpeditionView(renderer,f) {
  const canvas = renderer.domElement, overlay = document.createElement('canvas');
  overlay.id = 'expeditionMap';
  overlay.setAttribute('aria-hidden','true');
  const scene = new THREE.Scene(), ocean = new THREE.Scene();
  const shadows = renderer.shadowMap.enabled;
  const ship = createShip(f.blueprint), model = rig(ship,f);
  let globe, exterior, sub, last;
  function setup() {
    if (f.destination==='titan') {
      globe = createSaturnGlobe(renderer);
      return createTitanFlightView(renderer,overlay,globe,undefined,{scene,plane:model});
    }
    if (f.destination==='europa') {
      globe = createJupiterGlobe(renderer);
      return createLanderView(renderer,globe,null,model,scene);
    }
    globe = planet(renderer,'earth',{quality:'fast',size:256});
    return createProximaTransferView(renderer,overlay,globe,{scene,ship:model});
  }

  function draw(f,input,nearby,insets) {
    const {clientWidth:w,clientHeight:h} = canvas;
    if (!w || !h) return;
    const ratio = Math.min(devicePixelRatio,1.65,Math.sqrt(1650000/(w*h)));
    if (canvas.width!==Math.floor(w*ratio) || canvas.height!==Math.floor(h*ratio)) {
      renderer.setDrawingBufferSize(w,h,ratio);
    }
    const room = Math.max(1,h-insets.top-insets.bottom);
    const view = {centerY:insets.top+room/2,up:room/2,down:room/2,left:w/2-12,right:w/2-12};
    const diving = europaDiving(f);
    overlay.hidden = f.destination==='europa' && !diving;
    const paint = diving ? sub ??= createEuropaSubView(renderer,overlay,ocean) : exterior ??= setup();
    last = () => paint(f,view,w,h);
    last();
  }
  canvas.after(overlay);
  return {
    renderer,ship,draw,
    view:'expedition',
    setView() {}, pick() { return null; },
    renderClean() { last?.(); },
    snapshot() { last?.(); return canvas.toDataURL('image/png'); },
    dispose() {
      renderer.shadowMap.enabled = shadows;
      overlay.remove();
      ship.dispose();
      globe?.object.removeFromParent();
      globe?.dispose();
      release(scene);
      release(ocean);
    },
  };
}
