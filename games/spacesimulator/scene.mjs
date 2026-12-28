import { mountain } from './mountain.mjs';
import { createMountainView } from './mountain-view.mjs';
import { signal } from './signal.mjs';
import { createSignalView } from './signal-view.mjs';
import { storm } from './storm.mjs';
import { createStormView } from './storm-view.mjs';
import * as THREE from 'three';
import { assembly, dockingCollar, gateDisplay, station } from './kestrel.mjs';
export { station };
import { planet } from 'vidgen/space-bodies';
import { rng } from 'vidgen/music-time';
import { rescuing } from './rescue.mjs';
import { drawOrbitMap } from './orbit-map.mjs';
import { activeGate } from './flight.mjs';
import { returning } from './return.mjs';
import { departing } from './departure.mjs';
import { createDepartureView } from './airfield.mjs';
import { createLunarView } from './lunar-site.mjs';
import { lunarGlobe, lunarVisit } from './odyssey-lunar.mjs';
import { landerDocking } from './odyssey-flight.mjs';
import { createLunarOrbitView } from './odyssey-lunar-view.mjs';
import { transferring } from './odyssey-transfer.mjs';
import { createTransferView } from './odyssey-transfer-view.mjs';
import { marsTransferring } from './mars-transfer.mjs';
import { createMarsGlobe, createMarsOrbiter, createMarsTransferView } from './mars-transfer-view.mjs';
import { marsFlying } from './mars-flight.mjs';
import { createMarsFlightView } from './mars-flight-view.mjs';
import { marsDroning } from './mars-drone.mjs';
import { createDroneView } from './mars-drone-view.mjs';
import { europaTransferring } from './europa-transfer.mjs';
import { createEuropaGlobe, createEuropaOrbiter, createEuropaTransferView, createJupiterGlobe } from './europa-transfer-view.mjs';
import { europaOnIce } from './europa-ice.mjs';
import { createEuropaIceView } from './europa-ice-view.mjs';
import { europaDiving } from './europa-sub.mjs';
import { createEuropaSubView } from './europa-sub-view.mjs';
import { titanTransferring } from './titan-transfer.mjs';
import { createSaturnGlobe, createTitanGlobe, createTitanOrbiter, createTitanTransferView } from './titan-transfer-view.mjs';
import { titanFlying } from './titan-flight.mjs';
import { createTitanFlightView } from './titan-flight-view.mjs';
import { titanDiving } from './titan-sub.mjs';
import { createTitanSubView } from './titan-sub-view.mjs';
import { proximaTransferring } from './proxima-transfer.mjs';
import { createProximaTransferView } from './proxima-transfer-view.mjs';
import { proximaSurface } from './proxima-surface.mjs';
import { createProximaSurfaceView } from './proxima-surface-view.mjs';

const SUN = [-0.85, 0.9, 0.75];
const CAMERA_SETBACK = 3.8;

function starfield() {
  const random = rng(763);
  const positions = [];
  const colors = [];
  for (let i = 0; i < 5800; i++) {
    positions.push((random() - 0.5) * 68000, (random() - 0.5) * 46000, -30000);
    const brightness = 0.03 + random() ** 5;
    colors.push(brightness * 0.74, brightness * 0.86, brightness);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  return new THREE.Points(geometry, new THREE.PointsMaterial({
    size: 1.3, sizeAttenuation: false, vertexColors: true,
  }));
}

function disabledShip() {
  const { kit, structure, place } = assembly({ seed: 56, accent: 0xe63220, wear: 2, lit: 0 }, -0.32);
  place(kit.hull({ shape: 'taper', radius: 3.8, radius2: 2, length: 3.2,
    stripe: 0.42, rails: 6, bands: 3 }), 0, 0, -2.6, 0, Math.PI / 2);
  place(kit.hull({ radius: 3.8, length: 9, bands: 4, greebles: 1, stripe: 0.8 }),
    0, 0, -8.7, 0, Math.PI / 2);
  for (const sign of [-1, 1]) {
    place(kit.hull({ radius: 1.65, length: 6.5, bands: 2, rails: 4, stripe: 0.87,
      windows: { count: 6, rows: 1 } }), 0, sign * 4.85, -6.2, 0, Math.PI / 2);
    place(kit.cupola({ radius: 1.3 }), 0, sign * 4.85, -2.95, 0, Math.PI / 2);
  }
  // One array sheared at the hinge. Only a folded pair of panels remains.
  const array = { size: [3.7, 5.2], yoke: 1.4, track: false };
  place(kit.solarWing({ ...array, panels: 4 }), 3.7, 0, -8);
  place(kit.solarWing({ ...array, panels: 2, deploy: 0.46 }), -3.7, 0, -8, Math.PI - 0.55, 0.43);
  place(kit.dish({ diameter: 2.8 }), 0, 6.35, -6, -0.4, 0.74);
  const beacon = kit.light({ kind: 'beacon', size: 0.4 });
  place(beacon, -2.55, 2.4, -4.1, 0.7);
  const alert = new THREE.PointLight(0xff2915, 0, 9);
  place(alert, -2.65, 2.65, -1.5);
  return { structure, flash(t) {
    const lit = t % 1.25 < 0.35;
    alert.intensity = lit ? 65 : 0;
    beacon.userData.light.glow.visible = lit;
  } };
}

/** Reuse the transfer ship at full scale, with its nose against the standard collar. */
function orbiterDock(ship) {
  const dock = dockingCollar(ship.kit);
  dock.rotation.z = -0.22;
  return { dock, update(time) {
    if (ship.object.parent !== dock) {
      dock.add(ship.object);
      ship.object.rotation.set(0, 0, 0);
      ship.object.position.set(0, 0, -0.9 - ship.size.length / 2);
      ship.object.scale.setScalar(1);
    }
    ship.object.visible = true;
    ship.update(time, { sun: SUN, throttle: 0, rcs: 0 });
  } };
}

/** Transfer, surface and docking cameras can borrow these models in any replay order. */
function rendezvous(scene, renderer, createGlobe, createOrbiter) {
  let globe, orbiter, port;
  const getGlobe = () => globe ??= createGlobe(renderer);
  const getOrbiter = (width, height) => orbiter ??= createOrbiter(width, height);
  function show(active, time, width, height) {
    if (active) {
      if (getGlobe().object.parent !== scene) {
        scene.add(globe.object);
        globe.setSun(SUN);
        globe.object.position.set(-5700, -13500, -8600);
        globe.object.scale.setScalar(14700);
      }
      globe.spinner.rotation.y = 1.7 + time * 0.006;
      if (!port) {
        port = orbiterDock(getOrbiter(width, height));
        scene.add(port.dock);
      }
      port.update(time);
    }
    if (port) port.dock.visible = active;
    if (globe?.object.parent === scene) globe.object.visible = active;
  }
  return { getGlobe, getOrbiter, show };
}

/** Share one renderer between flight, docking and survey cameras. */
export function createView(canvas, orbitCanvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  const pixelRatio = Math.min(devicePixelRatio, 1.5);
  renderer.setPixelRatio(pixelRatio);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x030914);
  const camera = new THREE.PerspectiveCamera(49, 1, 0.5, 50000);
  const sunlight = new THREE.DirectionalLight(0xfff1dc, 3.9);
  sunlight.position.set(...SUN);
  const earth = planet(renderer, 'earth', { quality: 'fast', size: 256 });
  earth.update(0, { sun: SUN });
  const stars = starfield();
  const mapCamera = new THREE.PerspectiveCamera(49, 1, 1, 1000000);
  const mapStars = stars.clone();
  mapStars.position.set(5500, -14840, -8600);
  mapStars.scale.setScalar(5);
  scene.add(mapStars);
  let lark, lunarSite, stormView, signalView, mountainView, transferView, lunarOrbitView;
  let marsTransferView, marsFlightView, jupiter, europaTransferView, europaIceView, europaSubView;
  let saturn, carrier, titanTransferView, titanFlightView, titanSubView;
  let proximaTransferView, proximaSurfaceView;
  const titanOrbiter = (width, height) => carrier ??= createTitanOrbiter(width, height);
  const mars = rendezvous(scene, renderer, createMarsGlobe, createMarsOrbiter);
  const europa = rendezvous(scene, renderer, createEuropaGlobe, createEuropaOrbiter);
  const kestrel = station();
  const departure = createDepartureView(scene, renderer);
  earth.object.traverse(child => { child.renderOrder = -2; });
  scene.add(earth.object, stars, kestrel, sunlight, new THREE.HemisphereLight(0xc1dbff, 0x71adff, 1.5));
  const showGates = gateDisplay(scene);
  const target = new THREE.Vector3();
  return (flight, view, orbit, touchdown) => {
    const { clientWidth: width, clientHeight: height } = canvas;
    // Keep the per-pixel lens calculation affordable on large/high-DPI displays.
    const surface = proximaSurface(flight);
    const budget = signal(flight) ? 480000 : titanFlying(flight) || titanDiving(flight) || surface ? 1280000 : Infinity;
    const ratio = Math.min(pixelRatio, Math.sqrt(budget / (width * height)));
    if (renderer.getPixelRatio() !== ratio) renderer.setPixelRatio(ratio);
    if (canvas.width !== Math.floor(width * ratio) || canvas.height !== Math.floor(height * ratio)) {
      renderer.setSize(width, height, false);
    }
    if (surface) {
      proximaSurfaceView ??= createProximaSurfaceView(renderer, orbitCanvas);
      return proximaSurfaceView(flight, view, width, height);
    }
    if (proximaTransferring(flight)) {
      proximaTransferView ??= createProximaTransferView(renderer, orbitCanvas, earth);
      return proximaTransferView(flight, view, width, height);
    }
    if (titanDiving(flight)) {
      titanSubView ??= createTitanSubView(renderer, orbitCanvas);
      return titanSubView(flight, view, width, height);
    }
    if (titanFlying(flight)) {
      saturn ??= createSaturnGlobe(renderer);
      titanFlightView ??= createTitanFlightView(renderer, orbitCanvas, saturn, titanOrbiter);
      return titanFlightView(flight, view, width, height);
    }
    if (titanTransferring(flight)) {
      saturn ??= createSaturnGlobe(renderer);
      titanTransferView ??= createTitanTransferView(renderer, orbitCanvas, earth, saturn, createTitanGlobe(renderer), titanOrbiter);
      return titanTransferView(flight, view, width, height);
    }
    if (europaDiving(flight)) {
      europaSubView ??= createEuropaSubView(renderer, orbitCanvas);
      return europaSubView(flight, view, width, height);
    }
    if (europaTransferring(flight)) {
      jupiter ??= createJupiterGlobe(renderer);
      europaTransferView ??= createEuropaTransferView(renderer, orbitCanvas, earth, jupiter, europa.getGlobe(), europa.getOrbiter);
      return europaTransferView(flight, view, width, height);
    }
    if (europaOnIce(flight)) {
      jupiter ??= createJupiterGlobe(renderer);
      europaIceView ??= createEuropaIceView(renderer, jupiter, europa.getGlobe());
      return europaIceView(flight, view, width, height);
    }
    if (marsTransferring(flight)) {
      marsTransferView ??= createMarsTransferView(renderer, orbitCanvas, earth, mars.getGlobe(), mars.getOrbiter);
      return marsTransferView(flight, view, width, height);
    }
    if (marsFlying(flight) || marsDroning(flight)) {
      marsFlightView ??= createMarsFlightView(renderer, mars.getGlobe(), createDroneView);
      return marsFlightView(flight, view, width, height);
    }
    if (transferring(flight)) {
      transferView ??= createTransferView(renderer, orbitCanvas, earth);
      return transferView(flight, view, width, height);
    }
    if (lunarGlobe(flight)) {
      lunarOrbitView ??= createLunarOrbitView(renderer, earth);
      return lunarOrbitView(flight, view, width, height);
    }
    if (mountain(flight)) {
      renderer.shadowMap.enabled = false;
      earth.object.visible = true;
      mountainView ??= createMountainView(renderer, orbitCanvas, earth);
      mountainView(flight, view, width, height);
      return;
    }
    if (earth.object.parent !== scene) {
      scene.add(earth.object);
      earth.setSun(SUN);
    }
    if (signal(flight)) {
      renderer.shadowMap.enabled = false;
      signalView ??= createSignalView(renderer);
      signalView(flight, view, width, height);
      return;
    }
    const resized = camera.view?.width !== width || camera.view.height !== height;
    if (resized) {
      camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(0.456 / Math.min(1, width / height)));
    }
    if (storm(flight)) {
      stormView ??= createStormView();
      const center = view.centerY - view.up + 0.62 * (view.up + view.down);
      camera.zoom = 1;
      camera.setViewOffset(width, height, 0, height / 2 - center, width, height);
      renderer.shadowMap.enabled = false;
      renderer.render(stormView(flight, camera), camera);
      return;
    }
    const chase = departing(flight) || (returning(flight) && flight.stage !== 'undock');
    const moon = Boolean(touchdown) || lunarVisit(flight);
    const docking = landerDocking(flight);
    mars.show(flight.stage === 'marsDock', flight.elapsed, width, height);
    europa.show(flight.stage === 'europaDock', flight.elapsed, width, height);
    if (moon && !lunarSite) {
      lunarSite = createLunarView();
      scene.add(lunarSite.environment);
    }
    if (lunarSite) lunarSite.environment.visible = moon;
    renderer.shadowMap.enabled = moon;
    sunlight.visible = !moon;
    if (moon) {
      earth.object.scale.setScalar(1000);
      earth.object.position.set(3900, 1520, -18000);
    } else {
      earth.object.scale.setScalar(15000);
      earth.object.position.copy(mapStars.position);
    }
    const framing = moon ? lunarSite.follow(flight, camera, view, height, touchdown) :
      chase ? departure.follow(flight, camera, view, height) : null;
    const offsetY = height / 2 - view.centerY + (framing?.shift ?? 0);
    const zoom = framing?.zoom ?? 1;
    if (resized || camera.view.offsetY !== offsetY || camera.zoom !== zoom) {
      camera.zoom = zoom;
      camera.setViewOffset(width, height, 0, offsetY, width, height);
    }
    departure.environment.visible = chase;
    earth.object.visible = !docking && (!chase || flight.altitude > 3000);
    stars.visible = !orbit && (earth.object.visible || docking);
    mapStars.visible = Boolean(orbit);
    kestrel.visible = !moon && !chase && !docking && !rescuing(flight);
    const rescueDock = rescuing(flight) && !orbit;
    if (rescueDock && !lark) {
      lark = disabledShip();
      scene.add(lark.structure);
    }
    if (lark) lark.structure.visible = rescueDock;
    if (rescueDock) lark.flash(flight.elapsed);
    if (moon) {
      scene.fog = null;
      earth.spinner.rotation.y = -0.5;
      showGates({});
      renderer.render(scene, camera);
      return;
    }
    if (orbit) {
      const { centerY, earthRadius } = drawOrbitMap(orbitCanvas, orbit, view);
      mapCamera.setViewOffset(width, height, 0, height / 2 - centerY, width, height);
      // A sphere's apparent edge is tangent to the view ray.
      const focal = height * mapCamera.projectionMatrix.elements[5] / 2;
      mapCamera.position.copy(earth.object.position);
      mapCamera.position.z += earth.object.scale.x * Math.hypot(1, focal / earthRadius);
      earth.spinner.rotation.y = orbit.time * 2 * Math.PI / 86164;
      scene.fog = null;
      showGates({});
      renderer.render(scene, mapCamera);
      return;
    }
    // Scroll Earth's surface with downrange travel, including accelerated orbit.
    const arc = flight.stage && !rescueDock ? flight.distance +
      (chase ? 0 : (flight.elapsed - flight.orbitTime) * flight.speed * 12) : 0;
    earth.spinner.rotation.y = arc / 6371000;
    if (chase) {
      showGates({});
      renderer.render(scene, camera);
      return;
    }
    scene.fog = null;
    if (flight.stage === 'service') {
      // Pull back from the port so the crew can see Kestrel during refueling.
      camera.position.set(13, 6, 48);
      camera.lookAt(0, 0, -6);
      showGates({});
      renderer.render(scene, camera);
      return;
    }
    camera.rotation.set(0, 0, 0);
    camera.position.set(flight.x, flight.y, flight.range + CAMERA_SETBACK);
    showGates(flight);
    renderer.render(scene, camera);
    const gate = activeGate(flight);
    const plane = gate?.range ?? 0;
    target.set(gate?.x ?? 0, gate?.y ?? 0, plane).project(camera);
    // CSS pixels per metre at the active target plane.
    const pixelsPerMetre = height * camera.projectionMatrix.elements[5] / (2 * (camera.position.z - plane));
    return { x: target.x * width / 2, y: offsetY - target.y * height / 2, pixelsPerMetre };
  };
}
