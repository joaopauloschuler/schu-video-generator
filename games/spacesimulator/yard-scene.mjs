import * as THREE from 'three';
import { createPlanetMotion } from 'vidgen/planet-motion';
import { cameraLook } from './camera-controls.mjs';
import { createShip } from './yard-ship.mjs';
import { viewport, shipPicker, flightOrbit } from './yard-viewport.mjs';
import { flightCamera, flightViews } from './yard-camera.mjs';
import { airspace } from './yard-airspace.mjs';
import { spacewalk } from './yard-spacewalk.mjs';
import { separatedStages } from './yard-separation.mjs';

export { VIEWS } from './yard-camera.mjs';

function stageDisplay(scene) {
  const spent = new Set();
  return {
    separate(f,removed,health={},sweep=f.sweep) {
      for (const group of separatedStages(f,removed,sweep)) {
        const { blueprint } = group;
        const model = createShip(blueprint);
        const status = Object.fromEntries(blueprint.parts.map(({id}) => [id,health[id] ?? 1]));
        model.update({...f,blueprint,sweep,health:status,readings:null,chute:false});
        model.object.traverse(node => { if (node.isLight) node.visible = false; });
        scene.add(model.object);
        spent.add({ model, root:blueprint.root, place:group.place });
      }
    },
    update(f,origin) {
      for (const group of spent) {
        // Released blocks can come back into frame when scrubbing a replay.
        group.model.object.visible = !(group.root in f.health) && group.place(group.model.object,f.elapsed,origin);
      }
    },
    dispose() {
      for (const group of spent) group.model.dispose();
      spent.clear();
    },
  };
}

/** Host owns the shared canvas, renderer and simulation clock. Distances in metres. */
export function createFlightScene(renderer,initial,storage) {
  const canvas = renderer.domElement;
  const scene = new THREE.Scene(), local = new THREE.Group();
  const motion = createPlanetMotion(renderer);
  const planet = airspace(renderer,initial,local,storage);
  const camera = new THREE.PerspectiveCamera(44,1,.08,32*planet.world.radius);
  const ship = createShip(initial.blueprint), origin = new THREE.Vector3();
  const visitors = new Map(), stages = stageDisplay(local);
  const targetBox = new THREE.Box3(), views = flightViews(initial);
  const cameraRig = () => flightCamera(camera,planet.geography.floor);
  let aim = cameraRig(), replayAim = cameraRig();
  scene.add(planet.object,local);
  local.add(ship.object);
  const previousTouch = canvas.style.touchAction, previousCursor = canvas.style.cursor;
  const controls = flightOrbit(canvas);
  const pick = shipPicker(canvas,camera,ship);
  let view = 'chase', suit, selected, closed = false;
  const visible = new Set();
  function company(nearby,f) {
    visible.clear();
    for (const entry of nearby) {
      const {id,flight,mount} = entry;
      if (flight===f || mount?.kind==='cargo') continue;
      visible.add(id);
      if (!visitors.has(id)) {
        const model = createShip(flight.blueprint);
        local.add(model.object);
        visitors.set(id,model);
      }
      const model = visitors.get(id);
      model.update(flight,entry.controls);
      model.object.position.sub(origin);
    }
    for (const [id,model] of visitors) {
      if (visible.has(id)) continue;
      model.dispose();
      visitors.delete(id);
    }
  }
  function draw(f=initial,input={},nearby=[],options={}) {
    const name = options.view ?? view;
    if (closed || name==='map') return;
    const {width,height} = viewport(renderer,options.output);
    if (!width || !height) return;
    origin.fromArray(f.position);
    ship.update(f,input);
    ship.object.position.setScalar(0);
    company(nearby,f);
    stages.update(f,origin);
    const look = options.output && name!==view ? {} : cameraLook(controls);
    const frame = options.output ? replayAim : aim;
    frame(f,name,width,height,{...options,...look,nearby,targetBox});
    if (f.eva && !suit) {
      suit = spacewalk();
      local.add(suit.rig);
    }
    if (suit) {
      suit.rig.visible = !!f.eva;
      if (f.eva) suit.update(f,input,ship,camera,options.output ? options.selected : selected);
    }
    planet.update(f,camera,!!options.output);
    if (options.output) {
      motion.dispose();
      renderClean();
    } else motion.render(scene,camera,options.motionBlur && !f.eva && f.environment==='air' && f.position[1]<12000 ?
      {vehicle:ship,speed:Math.hypot(...f.velocity),seconds:f.elapsed} : null);
  }
  function renderClean() {
    const restore = ship.marker.visible;
    ship.marker.visible = false;
    if (suit) suit.locator.visible = false;
    try { renderer.render(scene,camera); }
    finally {
      ship.marker.visible = restore;
      if (suit) suit.locator.visible = true;
    }
  }
  return {
    scene, local, camera, renderer, controls, ship, visitors, origin, targetBox, views, draw, renderClean,
    pick(x,y) { return view==='map' ? null : pick(x,y); },
    separate:stages.separate,
    get view() { return view; },
    earth:planet.world, geography:planet.geography,
    select(id) { selected=id; ship.select(id); },
    setView(name) {
      if (!views.includes(name)) throw new Error('Choose a flight camera.');
      motion.dispose();
      view = name;
      controls.enabled = name!=='map';
      controls.reset();
      aim = cameraRig();
    },
    resetReplay() { replayAim = cameraRig(); },
    zoom(scale) {
      controls.object.position.multiplyScalar(1/scale);
      controls.update();
    },
    snapshot() {
      renderClean();
      return canvas.toDataURL('image/png');
    },
    dispose() {
      if (closed) return;
      closed = true;
      controls.dispose();
      canvas.style.touchAction = previousTouch;
      canvas.style.cursor = previousCursor;
      suit?.dispose();
      stages.dispose();
      motion.dispose();
      planet.dispose();
      for (const model of visitors.values()) model.dispose();
      ship.dispose();
      scene.clear();
    },
  };
}
