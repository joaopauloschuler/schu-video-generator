import * as THREE from 'three';
import { craft, rigEnvironment } from 'vidgen/space-craft';
import { blackHole, SHADOW } from 'vidgen/space-phenomena';
import { spaceSky } from 'vidgen/space-sky';
import { APERTURE, MAX_DIVE, RELAYS, images, offset } from './signal.mjs';

const MINT = 0x5fffe3;
const AMBER = 0xffc460;

// Draw apertures in the plane of the projected signal. Their radius is
// the tolerance used to deploy a probe or start tracking the observatory.
function reticle(scene) {
  const marker = new THREE.Group();
  const paint = new THREE.MeshBasicMaterial({ color: MINT, transparent: true, depthTest: false });
  const arc = new THREE.RingGeometry(0.94, 1, 16, 1, 0.14, Math.PI / 2 - 0.28);
  const tick = new THREE.BoxGeometry(0.26, 0.055, 0.01);
  for (let i = 0; i < 4; i++) {
    const quadrant = new THREE.Mesh(arc, paint);
    quadrant.rotation.z = i * Math.PI / 2;
    const bar = new THREE.Mesh(tick, paint);
    bar.position.x = 1.03;
    quadrant.add(bar);
    marker.add(quadrant);
  }
  marker.renderOrder = 8;
  scene.add(marker);
  return marker;
}

function vehicle(scene, kind, seed, options = {}) {
  const vessel = craft(kind, { seed, detail: 'far', occlusion: 0, ...options });
  for (const skin of ['foil', 'aluminium', 'steel']) vessel.materials[skin].metalness = 0.38;
  scene.add(vessel.object);
  return vessel;
}

function telemetryLink(scene, color) {
  const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(), new THREE.Vector3(),
  ]), new THREE.LineDashedMaterial({ color, transparent: true, opacity: 0.8, depthTest: false }));
  line.computeLineDistances();
  line.frustumCulled = false;
  scene.add(line);
  return (a, b, t) => {
    line.visible = Boolean(a && b);
    if (!line.visible) return;
    const position = line.geometry.attributes.position;
    position.setXYZ(0, a.x, a.y, a.z);
    position.setXYZ(1, b.x, b.y, b.z);
    position.needsUpdate = true;
    const span = a.distanceTo(b);
    line.material.dashSize = span * 0.02;
    line.material.gapSize = span * 0.03;
    const distances = line.geometry.attributes.lineDistance;
    distances.setX(0, span * (1 - (t % 1)) * 0.2);
    distances.setX(1, distances.getX(0) + span);
    distances.needsUpdate = true;
  };
}

export function createSignalView(renderer) {
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 20000);
  const sky = spaceSky(renderer, { size: 128, seed: 56, limit: 7.7, look: 'rich',
    center: [0.6, 0.22, -1], pole: [0.35, 1, 0], milkyWay: 0.75 });
  const hole = blackHole(renderer, { sky, quality: 'fast', seed: 962, lens: 55, brightness: 3.2,
    temperature: 5300, speed: 0.72, ring: 1.45 });
  const sun = new THREE.DirectionalLight(0xffc781, 5);
  sun.position.set(1, 0.4, -0.5);
  const fill = new THREE.DirectionalLight(0x9ebdff, 2.4);
  fill.position.set(-1, 0.8, 1);
  scene.add(sky.object, hole.object, sun, fill, new THREE.AmbientLight(0xb9cfff, 0.9));
  const ship = vehicle(scene, 'ship', 11, { ring: true, accent: 0x1fa8c9, engine: 'ion' });
  const channels = RELAYS.map((_, i) => ({
    ring: reticle(scene), relay: vehicle(scene, 'probe', i + 4),
    image: vehicle(scene, 'satellite', 17), link: telemetryLink(scene, MINT),
  }));
  const beam = telemetryLink(scene, AMBER);
  return (flight, view, width, height) => {
    const { x, y, elapsed, fleet, stage, dive, first, second, receiving } = flight;
    const zoom = dive / MAX_DIVE;
    // The chase camera pulls back relative to the pilot as the orbit shrinks,
    // keeping the shadow, both images and the three-dimensional craft in view.
    const unit = Math.min(width * 0.425, (view.up + view.down) * 0.64);
    const center = height / 2 - (view.centerY + (view.down - view.up) / 2);
    const focal = Math.min(width, height);
    camera.aspect = width / height;
    camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(0.5 * height / focal));
    camera.updateProjectionMatrix();
    function place(object, p, size, z) {
      object.position.set(p.x * unit * z / focal, (center + p.y * unit) * z / focal, -z);
      object.scale.setScalar(size * unit * z / focal);
    }
    const sight = (vessel, p, size, z, throttle = 0) => {
      place(vessel.object, p, size / (2 * vessel.size.radius), z);
      vessel.update(elapsed, { throttle });
    };
    place(hole.object, { x: 0, y: 0.05 + 0.14 * zoom }, (0.36 + zoom * 0.24) / SHADOW, 1000);
    hole.object.rotation.set(0.13 - 0.08 * y + 0.14 * zoom, 0, 0.19 + 0.09 * x - 0.42 * zoom);
    sky.object.rotation.set(y * 0.08, x * 0.09 + fleet * 0.012, -0.3 * zoom);
    hole.update(fleet);

    const player = { x: x * (1 - 0.64 * zoom), y: y * (1 - zoom) - zoom * 0.53 };
    ship.object.rotation.set(0.23 + zoom * 0.18, Math.PI - 0.69 - x * 0.25, 0.18 * x);
    sight(ship, player, 0.54, 45, 0.13 + 0.45 * zoom);
    const pair = second && images(flight);
    const probes = [first, second];
    channels.forEach(({ ring, relay, image, link }, i) => {
      const probe = probes[i];
      relay.object.visible = Boolean(probe);
      if (probe) {
        relay.object.rotation.set(0.34, 1.1 + elapsed * 0.15, 0.64);
        sight(relay, probe, 0.23, 85);
      }
      const target = pair ? pair[i] : RELAYS[i];
      const direct = pair && target.side === flight.direct;
      image.object.visible = Boolean(pair && (stage === 'trace' || direct));
      if (image.object.visible) {
        image.object.rotation.set(-0.2, 0.4 * target.side, 0.24 * Math.sin(elapsed * 0.32));
        sight(image, target, 0.29, 120);
      }
      ring.visible = pair ? image.object.visible : !first || target.x * first.x < 0;
      if (ring.visible) {
        place(ring, target, APERTURE, 48);
        const aligned = stage === 'skim' || offset(flight, target) <= APERTURE;
        ring.children[0].material.color.setHex(aligned ? MINT : AMBER);
        ring.rotation.z = 0.34 * elapsed;
      }
      link(receiving && relay.object.position, ship.object.position, elapsed);
    });
    const direct = channels[flight.direct === 1 ? 1 : 0].image.object;
    beam(receiving && direct.position, ship.object.position, elapsed);
    rigEnvironment(renderer, scene);
    renderer.render(scene, camera);
  };
}
