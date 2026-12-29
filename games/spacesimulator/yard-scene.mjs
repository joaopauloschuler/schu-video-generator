import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { planet } from 'vidgen/space-bodies';
import { createShip } from './yard-ship.mjs';
import { starDome } from './yard-studio.mjs';
import { flightCamera, flightViews } from './yard-camera.mjs';
import { airspace, oceanClouds } from './yard-airspace.mjs';
import { spacewalk } from './yard-spacewalk.mjs';
import { separatedStages } from './yard-separation.mjs';
import { EARTH_DIRECTION, EARTH_RADIUS_RATIO, SUN_DIRECTION } from './yard-solar.mjs';

export { VIEWS } from './yard-camera.mjs';

function orbitScene(scene,renderer,sun,ascent = false) {
  const sky = starDome();
  const weather = ascent && oceanClouds(sky);
  const earth = planet(renderer,'earth',{quality:'fast',size:256,light:1.14,
    ...(ascent && { tilt:90, land:0, clouds:0 }) });
  earth.object.scale.setScalar(19000*EARTH_RADIUS_RATIO);
  earth.mesh.renderOrder = -4;
  if (ascent) earth.material.depthWrite = false;
  earth.setSun(sun);
  const centre = EARTH_DIRECTION.clone().multiplyScalar(19000);
  scene.add(sky,earth.object);
  return {
    earth, sky,
    update(f,camera) {
      sky.position.copy(camera.position);
      if (ascent) {
        // Preserve Earth's apparent radius directly below the aircraft. Keep
        // the rendered surface behind nearby ships low in the transition.
        const ratio = 6371000 / (6371000 + f.position[1]);
        weather(ratio,f.position[0],f.skyZ ?? f.position[2]);
        const distance = Math.max(19000,300/(1-ratio));
        centre.set(0,-distance,0);
        earth.object.scale.setScalar(distance*ratio);
      }
      earth.object.position.copy(camera.position).add(centre);
      earth.spinner.rotation.y = 1.48 + (ascent ? 0 : f.elapsed*.0024) - (f.skyZ ?? f.position[2])/6371000;
    },
    dispose() {
      earth.dispose();
      sky.traverse(node => {
        node.geometry?.dispose();
        node.material?.dispose();
      });
    },
  };
}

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

/** Keep movie frames at their output resolution on every device. */
export function viewport(renderer,output) {
  const canvas = renderer.domElement;
  const width = output?.width ?? canvas.clientWidth, height = output?.height ?? canvas.clientHeight;
  const ratio = output ? 1 : Math.min(globalThis.devicePixelRatio ?? 1,1.65,Math.sqrt(1650000/(width*height)));
  if (width && height && (canvas.width!==Math.floor(width*ratio) || canvas.height!==Math.floor(height*ratio))) {
    renderer.setDrawingBufferSize(width,height,ratio);
  }
  return {width,height};
}

export function shipPicker(canvas,camera,ship) {
  const ray = new THREE.Raycaster(), cursor = new THREE.Vector2();
  return function pick(x,y) {
    const rect = canvas.getBoundingClientRect();
    cursor.set(2*(x-rect.left)/rect.width-1,1-2*(y-rect.top)/rect.height);
    if (Math.abs(cursor.x)>1 || Math.abs(cursor.y)>1) return null;
    ray.setFromCamera(cursor,camera);
    const hits = [];
    for (const group of ship.parts.values()) group.traverseVisible(node => {
      if (node.isMesh && !node.userData.plume) ray.intersectObject(node,false,hits);
    });
    let block = hits[0]?.object;
    while (block && !block.userData.partId) block = block.parent;
    return block ? {id:block.userData.partId} : null;
  };
}

/** Host owns the shared canvas, renderer and simulation clock. Distances in metres. */
export function createFlightScene(renderer,initial) {
  const canvas = renderer.domElement;
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(44,1,.08,44000);
  const ship = createShip(initial.blueprint), origin = new THREE.Vector3();
  const visitors = new Map(), stages = stageDisplay(scene);
  const targetBox = new THREE.Box3(), views = flightViews(initial);
  let aim = flightCamera(camera), replayAim = flightCamera(camera);
  const sun = new THREE.DirectionalLight(0xffe4bd,3.25);
  sun.position.copy(SUN_DIRECTION);
  const fill = new THREE.DirectionalLight(0x8ccfff,2.22);
  fill.position.set(.55,.12,1);
  const rim = new THREE.DirectionalLight(0xffac6f,1.4);
  rim.position.set(1,-.36,-.74);
  const light = new THREE.HemisphereLight(0xd9eaff,0x6893db,1.12);
  scene.add(ship.object,sun,fill,rim,light);
  const terrain = new Map();
  function environment(key) {
    if (!terrain.has(key)) {
      const root = new THREE.Scene();
      const world = key==='air' ? airspace(root,() => orbitScene(root,renderer,sun.position,true)) :
        orbitScene(root,renderer,sun.position);
      terrain.set(key,{root,world});
      scene.add(root);
    }
    for (const [name,{root}] of terrain) root.visible = name===key;
    const {root,world} = terrain.get(key);
    scene.fog = root.fog;
    light.groundColor.setHex(key==='air' ? 0xafa38b : 0x6893db);
    return world;
  }
  // Site tests keep the same moving horizon through ascent and reentry.
  const scenery = f => environment(f.site ? 'air' : f.environment);
  let world = scenery(initial);
  const previousTouch = canvas.style.touchAction, previousCursor = canvas.style.cursor;
  const manual = new THREE.PerspectiveCamera();
  manual.position.set(0,0,1);
  const controls = new OrbitControls(manual,canvas);
  controls.enablePan = false;
  controls.minDistance = .25;
  controls.maxDistance = 3;
  controls.minPolarAngle = .02;
  controls.maxPolarAngle = Math.PI-.02;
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
        scene.add(model.object);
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
    const look = options.output && name!==view ? {} : {
      yaw:controls.getAzimuthalAngle(), pitch:Math.PI/2-controls.getPolarAngle(),
      zoom:1/controls.getDistance(),
    };
    const frame = options.output ? replayAim : aim;
    frame(f,name,width,height,{...options,...look,nearby,targetBox});
    if (f.eva && !suit) {
      suit = spacewalk();
      scene.add(suit.rig);
    }
    if (suit) {
      suit.rig.visible = !!f.eva;
      if (f.eva) suit.update(f,input,ship,camera,options.output ? options.selected : selected);
    }
    sun.intensity = f.sun?.eclipse ? 0 : 3.25;
    world = scenery(f);
    if (f.altitudeGravity && f.position[1]>=58000) scene.fog = null;
    world.update(f,camera);
    if (options.output) renderClean();
    else renderer.render(scene,camera);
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
    scene, camera, renderer, controls, ship, visitors, origin, targetBox, views, draw, renderClean,
    pick(x,y) { return view==='map' ? null : pick(x,y); },
    separate:stages.separate,
    get view() { return view; },
    get earth() { return world.earth; },
    select(id) { selected=id; ship.select(id); },
    setView(name) {
      if (!views.includes(name)) throw new Error('Choose a flight camera.');
      view = name;
      controls.enabled = name!=='map';
      controls.reset();
      aim = flightCamera(camera);
    },
    resetReplay() { replayAim = flightCamera(camera); },
    zoom(scale) {
      manual.position.multiplyScalar(1/scale);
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
      for (const {world} of terrain.values()) world.dispose();
      for (const model of visitors.values()) model.dispose();
      ship.dispose();
      scene.clear();
    },
  };
}
