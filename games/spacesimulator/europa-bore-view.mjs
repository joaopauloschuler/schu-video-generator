import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { scaleUV, surfaceMaterial } from 'vidgen/surface-maps';
import { rng } from 'vidgen/music-time';
import { texture } from './airfield.mjs';
import { ICE_REACH, ICE_STEP, LENSES, SHELL_DEPTH, iceSlope } from './europa-bore.mjs';

const TAU = Math.PI * 2;
const { lerp } = THREE.MathUtils;

// One continuous, side-lit section through the shell, from daylight to dark water.
function strata(random) {
  const map = texture(768, 2048, ctx => {
    const gradient = ctx.createLinearGradient(0, 0, 0, 2048);
    for (const [stop, color] of [[0, '#dcffff'], [0.02, '#6bc6d6'], [0.1, '#226486'],
      [0.45, '#195277'], [0.85, '#103751'], [0.97, '#115878'], [1, '#83eee1']]) gradient.addColorStop(stop, color);
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, 768, 2048);
    for (let i = 0; i < 180; i++) {
      const level = i * 12;
      const tilt = 6 + random() * 35;
      ctx.beginPath();
      for (let x = 0; x <= 768; x += 8) {
        const y = level + tilt * Math.sin(TAU * x / 768 + level / 140) + 1.5 * random();
        ctx.lineTo(x, y);
      }
      ctx.lineWidth = random() ** 3 * 16 + 0.6;
      ctx.strokeStyle = i % 7 === 0 ? '#fac7a137' : i % 2 ? '#97e4ff24' : '#0323422e';
      ctx.stroke();
    }
    for (let i = 0; i < 450; i++) {
      const x = random() * 768, y = random() * 2048;
      const dx = (random() - 0.5) * 113;
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(x + dx, y + 39);
      ctx.lineTo(x + dx + 2, y + 47);
      ctx.lineTo(x + 1.6 * dx, y + 87);
      ctx.strokeStyle = '#c1ffff3a';
      ctx.lineWidth = random() * 1.3;
      ctx.stroke();
    }
    for (let i = 0; i < 11000; i++) {
      ctx.fillStyle = random() < 0.15 ? '#daffffad' : '#c7ffff35';
      ctx.fillRect(random() * 768, random() * 2048, 0.5 + 2 * random(), 1 + 3 * random());
    }
  });
  map.wrapS = THREE.RepeatWrapping;
  const width = 24200, tile = 800;
  map.repeat.set(11 * tile / width, tile / SHELL_DEPTH);
  const wall = new THREE.Mesh(scaleUV(new THREE.PlaneGeometry(width, SHELL_DEPTH), width / tile, SHELL_DEPTH / tile),
    surfaceMaterial('frost', { map, bumpMap: map, bumpScale: 12, roughness: 0.71 }));
  wall.position.set(0, -SHELL_DEPTH / 2, -74);
  return wall;
}

function rockLenses(scene, random) {
  const rim = new THREE.MeshBasicMaterial({ color: 0xff8c49 });
  const ring = new THREE.RingGeometry(0.975, 1, 80);
  const stone = new THREE.MeshStandardMaterial({ roughness: 0.91, flatShading: true, vertexColors: true });
  for (const { x, depth, rx, ry } of LENSES) {
    const geometry = new THREE.IcosahedronGeometry(1, 4);
    const { position } = geometry.attributes;
    const colors = new THREE.BufferAttribute(new Float32Array(3 * position.count), 3);
    const basalt = new THREE.Color(0x302c45), ore = new THREE.Color(0xf4793d);
    const color = new THREE.Color();
    for (let i = 0; i < position.count; i++) {
      const u = position.getX(i), v = position.getY(i), w = position.getZ(i);
      const vein = Math.sin(17 * v + 5 * u + Math.sin(u * 7));
      const edge = 1 - Math.abs(w);
      const mix = 0.04 + random() * 0.07 + 0.8 * edge ** 2 + 0.28 * vein ** 8;
      color.copy(basalt).lerp(ore, mix);
      colors.setXYZ(i, color.r, color.g, color.b);
      position.setZ(i, w * (0.9 + 0.13 * vein + 0.06 * Math.sin(16 * u)));
    }
    geometry.setAttribute('color', colors);
    geometry.computeVertexNormals();
    const lens = new THREE.Mesh(geometry, stone);
    lens.position.set(x, -depth, -43);
    lens.scale.set(rx, ry, 42);
    const outline = new THREE.Mesh(ring, rim);
    outline.position.set(x, -depth, 4);
    outline.scale.set(rx, ry, 1);
    scene.add(lens, outline);
  }
}

// Ribbons share a centreline. The dark channel stays behind the vial on the way up.
function ribbon(scene, radius, z, color) {
  const count = SHELL_DEPTH / ICE_STEP;
  const geometry = new THREE.PlaneGeometry(1, 1, 1, count);
  const position = geometry.attributes.position;
  position.setUsage(THREE.DynamicDrawUsage);
  const mesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color }));
  mesh.frustumCulled = false;
  scene.add(mesh);
  return { material: mesh.material, trace(path, depth) {
    const end = Math.ceil(depth / ICE_STEP);
    let x = 0;
    for (let i = 0; i <= end; i++) {
      const y = -Math.min(depth, i * ICE_STEP);
      if (i) x += iceSlope(path[i - 1]) * (-y - (i - 1) * ICE_STEP);
      position.setXYZ(i * 2, x - radius, y, z);
      position.setXYZ(i * 2 + 1, x + radius, y, z);
    }
    position.needsUpdate = true;
    geometry.setDrawRange(0, end * 6);
  } };
}

function cryobot(scene) {
  const body = new THREE.Group();
  const metal = color => surfaceMaterial('alloy', { color, metalness: 0.31, roughness: 0.46 });
  const steel = metal(0xbfdce2), graphite = metal(0x1a3242), gold = metal(0xffad27);
  const tip = new THREE.MeshBasicMaterial({ color: 0xffba57 });
  const mint = new THREE.MeshBasicMaterial({ color: 0x68ffdc });
  function barrel(r, bottom, height, y, material) {
    const part = new THREE.Mesh(new THREE.CylinderGeometry(r, bottom, height, 24), material);
    part.position.y = y;
    body.add(part);
    return part;
  }
  barrel(26, 4, 33, 16.5, tip);
  barrel(29, 26, 12, 39, graphite);
  barrel(27, 27, 76, 82, gold);
  barrel(28, 28, 18, 123, steel);
  barrel(10, 25, 30, 147, graphite);
  barrel(12, 12, 9, 164, mint);
  for (const y of [51, 101, 110, 125]) barrel(29, 29, 5, y, graphite);
  for (const x of [-23, 23]) {
    const rail = barrel(3.2, 3.2, 66, 81, steel);
    rail.position.set(x, 81, 16);
  }
  const window = barrel(12, 12, 39, 78, graphite);
  window.position.z = 23;
  const vial = barrel(7, 7, 31, 78, mint);
  vial.position.z = 30;
  const aura = texture(128, 128, ctx => {
    const light = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
    light.addColorStop(0, '#fff');
    light.addColorStop(0.3, '#ffffff5e');
    light.addColorStop(1, '#ffffff00');
    ctx.fillStyle = light;
    ctx.fillRect(0, 0, 128, 128);
  });
  const glare = new THREE.Sprite(new THREE.SpriteMaterial({ map: aura, transparent: true,
    blending: THREE.AdditiveBlending, depthWrite: false }));
  glare.position.set(0, 12, 52);
  body.add(glare);
  const light = new THREE.PointLight(0xffbb60, 170000, 660);
  light.position.set(0, 12, 96);
  body.add(light);
  scene.add(body);
  return flight => {
    const { iceDepth, icePath, iceX, vialAttached, probeHeat, elapsed, melting } = flight;
    const index = Math.max(0, Math.ceil(iceDepth / ICE_STEP) - 1);
    const slope = iceSlope(icePath[index]);
    body.position.set(iceX, -iceDepth, 65);
    body.rotation.z = Math.atan(slope);
    vial.visible = vialAttached;
    const flare = melting ? 1 + 0.08 * Math.sin(17 * elapsed) : 0.48;
    tip.color.setHex(vialAttached ? 0x5affea : probeHeat > 0.75 ? 0xff4937 : 0xffc749);
    glare.material.color.copy(tip.color);
    glare.scale.setScalar(238 * flare);
    light.color.copy(tip.color);
    light.intensity = 140000 * flare;
  };
}

function guideRails(scene) {
  const ticks = [];
  for (const side of [-1, 1]) {
    for (let d = 0; d <= SHELL_DEPTH; d += 100) {
      ticks.push(side * (ICE_REACH + 28), -d, 8, side * (ICE_REACH + (d % 500 ? 47 : 78)), -d, 8);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(ticks, 3));
  scene.add(new THREE.LineSegments(geometry, new THREE.LineBasicMaterial({ color: 0x75d4e5 })));
}

function surfaceWinch(scene, ship, random) {
  const lander = new THREE.Group();
  lander.scale.setScalar(33);
  lander.position.set(246, ship.size.length * 16.5, -280);
  const arm = new THREE.Mesh(new THREE.BoxGeometry(266, 21, 42),
    new THREE.MeshStandardMaterial({ color: 0x87a5b4 }));
  arm.position.set(120, 26, -76);
  const drum = new THREE.Mesh(new THREE.CylinderGeometry(33, 33, 72, 20),
    new THREE.MeshStandardMaterial({ color: 0xffaa24 }));
  drum.rotation.x = Math.PI / 2;
  drum.position.set(0, 29, -26);
  const points = [];
  for (let i = 0; i < 520; i++) {
    const y = random() * 2000;
    points.push((random() - 0.5) * 6700, i % 2 ? y : -SHELL_DEPTH - y, -20);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(points, 3));
  const flecks = new THREE.Points(geometry, new THREE.PointsMaterial({ size: 2, color: 0x98cce3, sizeAttenuation: false }));
  scene.add(lander, arm, drum, flecks);
  return flight => {
    if (ship.object.parent !== lander) lander.add(ship.object);
    ship.update(flight.elapsed, { throttle: 0 });
  };
}

/** An enlarged instrument cutaway. One world unit equals a metre along both axes. */
export function createBoreView(renderer, ship) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x04121e);
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 1, 2000);
  const random = rng(301);
  const rim = new THREE.DirectionalLight(0xdaf6ff, 2.45);
  rim.position.set(-0.55, 0.85, 0.68);
  scene.add(strata(random), rim, new THREE.HemisphereLight(0xbce9ff, 0x7493bd, 1.35));
  rockLenses(scene, random);
  guideRails(scene);
  const edge = ribbon(scene, 42, 12, 0x6acddc);
  const channel = ribbon(scene, 33, 13, 0x062233);
  const tether = ribbon(scene, 5, 14, 0xffd26e);
  const probe = cryobot(scene);
  const winch = surfaceWinch(scene, ship, random);
  const ocean = new THREE.Mesh(new THREE.PlaneGeometry(24200, 4800),
    new THREE.MeshBasicMaterial({ color: 0x032938 }));
  ocean.position.set(0, -SHELL_DEPTH - 2400, -70);
  scene.add(ocean);
  return (flight, view, width, height) => {
    renderer.shadowMap.enabled = false;
    const { iceDepth, icePath, vialAttached, tension } = flight;
    const scale = Math.max(0.01, Math.min((view.up + view.down) / 1600, Math.min(view.left, view.right) / 575));
    const center = view.centerY + (view.down - view.up) / 2;
    const lead = vialAttached ? -210 : 270;
    const target = THREE.MathUtils.clamp(iceDepth + lead, 365, SHELL_DEPTH - 365);
    camera.position.set(0, -target, 850);
    Object.assign(camera, { left: -width / (2 * scale), right: width / (2 * scale),
      top: center / scale, bottom: (center - height) / scale });
    camera.updateProjectionMatrix();
    const pathDepth = vialAttached ? SHELL_DEPTH : iceDepth;
    edge.trace(icePath, pathDepth);
    channel.trace(icePath, pathDepth);
    tether.trace(icePath, iceDepth);
    tether.material.color.setRGB(1, lerp(0.67, 0.05, tension), lerp(0.15, 0.02, tension));
    probe(flight);
    winch(flight);
    rigEnvironment(renderer, scene);
    renderer.render(scene, camera);
  };
}
