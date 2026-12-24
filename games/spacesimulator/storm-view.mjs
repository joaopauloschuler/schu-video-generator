import * as THREE from 'three';
import { plane } from 'vidgen/space-plane';
import { flashLevel, noiseTile } from 'vidgen/space-clouds';
import { rng } from 'vidgen/music-time';
import { texture } from './airfield.mjs';
import { stormSky } from './storm-sky.mjs';
import { currents, LIFT_WIDTH } from './storm.mjs';

const { smoothstep, euclideanModulo } = THREE.MathUtils;
const tau = Math.PI * 2;

// Shade a scalloped cloud from its height field, once per site.
function billow() {
  const noise = noiseTile();
  return texture(256, 256, ctx => {
    const pixels = ctx.createImageData(256, 256);
    for (let j = 0; j < 256; j++) for (let i = 0; i < 256; i++) {
      const x = i / 128 - 1, y = j / 128 - 1;
      const [broad, puff, fray] = noise.at(i / 340, j / 340);
      const detail = noise.at(i / 91, j / 91)[2];
      const edge = 0.53 + 0.33 * puff + 0.13 * fray + 0.04 * detail - Math.hypot(x, y);
      const light = 0.54 - y * 0.34 - x * 0.12 + 0.24 * puff + 0.16 * fray + 0.08 * detail - 0.16 * broad;
      const alpha = smoothstep(edge, 0, 0.19);
      pixels.data.set([light * 255, light * 253, light * 218 + 37, alpha * 242], (i + j * 256) * 4);
    }
    ctx.putImageData(pixels, 0, 0);
  });
}

function stormWall(scene, random) {
  const map = billow();
  const puffs = [];
  function place(x, y, z, width, height, tower) {
    const puff = new THREE.Sprite(new THREE.SpriteMaterial({ map, depthWrite: false }));
    puff.scale.set(width, height, 1);
    puff.material.rotation = (random() - 0.5) * 0.35;
    puffs.push({ puff, x, y, z, tower });
    scene.add(puff);
  }
  for (const sign of [-1, 1]) {
    for (let i = 0; i < 23; i++) {
      const y = random() * 460;
      place(sign * (360 + 260 * random()), y - 270, -800 - 550 * random(),
        510 - 0.4 * y, 320, true);
    }
  }
  for (let i = 0; i < 32; i++) {
    place(1300 * (random() - 0.5), 85 * random() - 155, -800 * random(),
      250 + 310 * random(), 95 + random() * 85, false);
  }
  const warm = [new THREE.Color(0xff9f74), new THREE.Color(0xffe6af)];
  const dark = [new THREE.Color(0x9e4947), new THREE.Color(0xb39472)];
  return (flight, deep, flash) => {
    const { elapsed, x, depth, saturn } = flight;
    for (const { puff, x: east, y, z, tower } of puffs) {
      // The deep and upper decks shear past one another in opposite directions.
      const distance = tower ? -z : euclideanModulo(-z - elapsed * 86, 800);
      const shear = (saturn ? (y < -100 ? 1 : -1) : 0.5) * 45;
      const drift = shear * Math.sin(elapsed * 0.35 + z / 200);
      puff.position.set(east - x + drift, y + depth * (tower ? 305 : 65), -distance);
      puff.material.color.copy(warm[+saturn]).lerp(dark[+saturn], deep).multiplyScalar(1 + flash);
      puff.material.opacity = tower ? 0.92 : 0.85 * smoothstep(distance, 0, 125) *
        (1 - smoothstep(distance, 590, 800));
    }
  };
}

function lightning(scene, random) {
  const storm = new THREE.Group();
  const points = [];
  function branch(x, y, steps, drift) {
    for (let i = 0; i < steps; i++) {
      points.push(x, y, 0);
      x += drift + (random() - 0.5) * 29;
      y -= 11;
      points.push(x, y, 0);
      if (steps > 12 && i % 7 === 5) branch(x, y, 7, (random() - 0.5) * 28);
    }
  }
  branch(0, 180, 34, 1);
  const bolt = new THREE.BufferGeometry();
  bolt.setAttribute('position', new THREE.Float32BufferAttribute(points, 3));
  const white = new THREE.LineBasicMaterial({ color: 0xf6fbff, transparent: true });
  const halo = texture(128, 128, ctx => {
    const gradient = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
    gradient.addColorStop(0, '#f4ffff');
    gradient.addColorStop(0.24, '#aacaff92');
    gradient.addColorStop(1, '#beafff00');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, 128, 128);
  });
  const glow = new THREE.Sprite(new THREE.SpriteMaterial({
    map: halo, depthWrite: false, blending: THREE.AdditiveBlending,
  }));
  glow.scale.set(380, 540, 1);
  storm.add(glow, new THREE.LineSegments(bolt, white));
  scene.add(storm);
  return t => {
    const age = t % 3.9;
    const flash = flashLevel(age, 2);
    storm.visible = flash > 0;
    storm.position.set(Math.floor(t / 3.9) % 2 ? -217 : 217, 8, -565);
    white.opacity = glow.material.opacity = Math.min(1, flash * 1.65);
    return flash;
  };
}

function airTrails(scene, random) {
  const drops = Array.from({ length: 170 }, () => [random(), random(), random()]);
  const geometry = new THREE.BufferGeometry();
  const vertices = new THREE.BufferAttribute(new Float32Array(6 * drops.length), 3);
  geometry.setAttribute('position', vertices);
  const trails = new THREE.LineSegments(geometry, new THREE.LineBasicMaterial({
    color: 0xfff1d4, transparent: true, depthWrite: false,
  }));
  trails.frustumCulled = false;
  scene.add(trails);
  return ({ elapsed, sink, depth, x, vx, windTravel }, wind) => {
    trails.material.opacity = 0.18 + depth * 0.25;
    drops.forEach(([a, b, c], i) => {
      const east = euclideanModulo(a * 300 - x + windTravel, 300) - 150;
      const up = euclideanModulo(b * 175 + depth * 300, 175) - 87;
      const z = -euclideanModulo(c * 180 - elapsed * 115, 180);
      vertices.setXYZ(i * 2, east, up, z);
      vertices.setXYZ(i * 2 + 1, east + (wind - vx) * 0.08, up + sink * 25, z + 10);
    });
    vertices.needsUpdate = true;
  };
}

function updraft(scene) {
  const lift = new THREE.Group();
  const material = new THREE.MeshBasicMaterial({ color: 0x70ffe5, side: THREE.DoubleSide });
  const shape = new THREE.Shape();
  shape.moveTo(-14, 0);
  for (const [x, y] of [[0, 9], [14, 0], [14, -5], [0, 4], [-14, -5]]) shape.lineTo(x, y);
  const arrow = new THREE.ShapeGeometry(shape);
  for (const x of [-LIFT_WIDTH, 0, LIFT_WIDTH]) {
    for (let i = 0; i < 3; i++) {
      const chevron = new THREE.Mesh(arrow, material);
      chevron.position.x = x;
      lift.add(chevron);
    }
  }
  scene.add(lift);
  return (flight, air) => {
    lift.visible = flight.sample === 1 && !flight.breakout;
    lift.position.set(air.gap, 0, -460);
    material.color.setHex(air.aligned ? 0x63ffe1 : 0xffc762);
    lift.children.forEach((item, i) => {
      const height = (i / 3 + flight.elapsed * 0.65) % 1;
      item.position.y = height * 105 - 22;
      item.scale.setScalar(Math.sin(height * Math.PI) * (item.position.x ? 0.65 : 1));
    });
  };
}

function carrier(scene) {
  const craft = new THREE.Group();
  const silver = new THREE.MeshStandardMaterial({ color: 0xf1eddf, roughness: 0.61 });
  const carbon = new THREE.MeshStandardMaterial({ color: 0x233141 });
  const orange = new THREE.MeshStandardMaterial({ color: 0xe36124 });
  const mint = new THREE.MeshBasicMaterial({ color: 0x63ffe1 });
  const sphere = new THREE.SphereGeometry(1, 36, 22);
  const box = new THREE.BoxGeometry(1, 1, 1);
  function part(geometry, skin, x, y, z, w, h, d) {
    const mesh = new THREE.Mesh(geometry, skin);
    mesh.scale.set(w, h, d);
    mesh.position.set(x, y, z);
    craft.add(mesh);
    return mesh;
  }
  // Twin lifting cells suspend the gondola and a luminous retrieval hoop.
  for (const sign of [-1, 1]) {
    const x = sign * 27;
    part(sphere, silver, x, 47, 0, 21, 21, 63);
    for (const z of [-32, 0, 32]) {
      const radius = 21 * Math.sqrt(1 - (z / 63) ** 2);
      part(new THREE.TorusGeometry(radius, 1.35, 6, 40), orange, x, 47, z, 1, 1, 1);
    }
    part(box, carbon, x, 31, 0, 3, 29, 6);
    part(box, orange, x, 55, 53, 2, 22, 14);
    part(sphere, carbon, x, 20, 6, 7, 7, 13);
    part(sphere, mint, x, 20, 18, 4, 4, 2);
    part(box, carbon, sign * 10, 4, 18, 0.95, 29, 1);
  }
  part(box, carbon, 0, 18, 0, 65, 5, 23);
  part(box, silver, 0, 23, 0, 34, 13, 42);
  part(box, carbon, 0, 25, 21, 29, 4, 1);
  part(box, mint, 0, 20, 21, 25, 1, 1);
  part(new THREE.TorusGeometry(15, 1.7, 8, 44), mint, 0, -17, 18, 1, 1, 1);
  scene.add(craft);
  return ({ breakout, sample, depth, hook, x }, { carrier, aligned }) => {
    craft.visible = breakout || (sample === 1 && depth < 0.18);
    const range = 490 + depth * 1200 - hook * 346;
    craft.position.set((carrier - x) * (1 - hook), 19 + depth * 375, -range);
    mint.color.setHex(breakout && aligned ? 0x68ffe4 : 0xffbb39);
  };
}

export function createStormView() {
  const scene = new THREE.Scene();
  const random = rng(442);
  const sky = stormSky(scene);
  const clouds = stormWall(scene, random);
  const flash = lightning(scene, random);
  const streaks = airTrails(scene, random);
  const lift = updraft(scene);
  const hook = carrier(scene);
  const sun = new THREE.DirectionalLight(0xffe6c6, 3.6);
  sun.position.set(-5, 6, -2);
  const fill = new THREE.HemisphereLight(0xb2d9ff, 0xef9465, 1.45);
  const glider = plane('glider', { seed: 26, scheme: 'paint', accent: 0x1688a2, registration: 'JET 05', gear: 0 });
  glider.object.rotation.y = Math.PI;
  const mount = new THREE.Group();
  mount.add(glider.object);
  scene.add(sun, fill, mount);
  return (flight, camera) => {
    const { depth, elapsed, bank, sink, scooping } = flight;
    const deep = smoothstep(depth, 0.12, 0.7);
    const air = currents(flight);
    const light = flash(elapsed);
    sun.intensity = 3.6 - 2 * deep;
    fill.intensity = 1.45 + light * 2;
    const pitch = 0.12 + sink * 0.42;
    const range = glider.spec.body.length * 2.08;
    camera.position.set(0, range * Math.sin(pitch), range * Math.cos(pitch));
    camera.lookAt(0, 0, 0);
    mount.rotation.set(-sink * 1.32, -bank * 0.002, -bank * 0.009 + 0.021 * Math.sin(elapsed * 4));
    glider.update(elapsed, { gear: 0, bay: scooping ? 1 : 0,
      controls: { elevon: sink * 99, roll: bank * 0.31, brake: flight.trimming ? 26 : 0 } });
    sky(flight, camera, deep, light);
    clouds(flight, deep, light);
    streaks(flight, air.wind);
    lift(flight, air);
    hook(flight, air);
    return scene;
  };
}
