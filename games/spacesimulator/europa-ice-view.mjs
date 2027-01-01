import * as THREE from 'three';
import { surfaceMaterial } from 'vidgen/surface-maps';
import { rng } from 'vidgen/music-time';
import { craft, rigEnvironment } from 'vidgen/space-craft';
import { spaceSky } from 'vidgen/space-sky';
import { texture } from './airfield.mjs';
import { frame, place } from './transfer-camera.mjs';
import { createEuropaGlobe, createJupiterGlobe } from './europa-transfer-view.mjs';
import { ICE_SITE, europaPower, iceFault, iceHeight, iceLanding } from './europa-ice.mjs';
import { createBoreView } from './europa-bore-view.mjs';

const { smoothstep, lerp } = THREE.MathUtils;
const TAU = Math.PI * 2;

function iceSheet(random) {
  const frost = texture(512, 512, ctx => {
    ctx.fillStyle = '#e9fbff';
    ctx.fillRect(0, 0, 512, 512);
    for (let i = 0; i < 18000; i++) {
      ctx.fillStyle = random() < 0.6 ? '#42649e35' : '#ffffffde';
      ctx.fillRect(random() * 512, random() * 512, 0.6 + 8 * random() ** 5, 1 + random());
    }
    for (let i = 0; i < 46; i++) {
      let x = random() * 512, y = random() * 512;
      const slope = random() - 0.5;
      ctx.beginPath();
      ctx.moveTo(x, y);
      for (let j = 0; j < 11; j++) {
        x += 2 + random() * 10;
        y += 14 * slope + 7 * (random() - 0.5);
        ctx.lineTo(x, y);
      }
      ctx.strokeStyle = '#31578550';
      ctx.stroke();
      ctx.translate(0, 1.8);
      ctx.strokeStyle = '#ffffff';
      ctx.stroke();
      ctx.resetTransform();
    }
  });
  frost.wrapS = frost.wrapT = THREE.RepeatWrapping;
  const geometry = new THREE.PlaneGeometry(264, 264, 264, 264);
  const { position, uv } = geometry.attributes;
  const colors = new THREE.BufferAttribute(new Float32Array(3 * position.count), 3);
  const pale = new THREE.Color(0xdffaff), blue = new THREE.Color(0x75b9e2);
  const rust = new THREE.Color(0xc85124), fissure = new THREE.Color(0x351b34), color = new THREE.Color();
  const axis = u => u * 0.72 + Math.sign(u) * 950 * (Math.max(0, Math.abs(u) - 103) / 29) ** 3;
  for (let i = 0; i < position.count; i++) {
    const x = axis(position.getX(i)), y = axis(position.getY(i)), r = Math.hypot(x, y);
    const fault = iceFault(x, y), detail = 1 - smoothstep(r, 88, 176);
    const fold = Math.sin(x / 38 + 1.2 * Math.cos(y / 54)) + 0.5 * Math.sin(x / 15 + y / 22);
    const far = (1 - detail) * (3 + Math.min(290, r) * (0.024 + 0.025 * fold));
    const h = iceHeight(x, y, fault) * detail + far;
    const seam = smoothstep(r, 10, 14) * detail;
    color.copy(blue).lerp(pale, 0.54 + 0.2 * Math.sin(x / 7 + y / 3) + 0.15 * fold);
    color.lerp(pale, seam * smoothstep(h, 0.5, 2));
    color.lerp(rust, seam * (1 - smoothstep(fault, 1.7, 3.8)) * (0.81 + 0.19 * random()));
    color.lerp(fissure, seam * (1 - smoothstep(fault, 0.24, 1.1)));
    color.multiplyScalar(0.89 + 0.18 * random());
    colors.setXYZ(i, color.r, color.g, color.b);
    position.setXYZ(i, x, h - 0.01, -y);
    uv.setXY(i, x / 15, y / 15);
  }
  geometry.setAttribute('color', colors);
  geometry.computeVertexNormals();
  const sheet = new THREE.Mesh(geometry, surfaceMaterial('frost', {
    map: frost, vertexColors: true, roughness: 0.65, bumpMap: frost, bumpScale: 0.025,
  }));
  sheet.receiveShadow = true;
  const blocks = new THREE.InstancedMesh(new THREE.BoxGeometry(),
    surfaceMaterial('frost', { roughness: 0.46 }), 920);
  const block = new THREE.Object3D();
  for (let i = 0; i < blocks.count; i++) {
    const angle = random() * TAU, r = 13 + random() * 81;
    const x = r * Math.cos(angle), y = r * Math.sin(angle), fault = iceFault(x, y);
    const size = 0.08 + random() ** 3 * (fault < 5 ? 2 : 0.48);
    block.position.set(x, iceHeight(x, y, fault), -y);
    block.rotation.set(random() - 0.5, angle, random() - 0.5);
    block.scale.set(1.4 * size, size * 0.45, size);
    block.updateMatrix();
    blocks.setMatrixAt(i, block.matrix);
    blocks.setColorAt(i, color.copy(pale).lerp(fault < 2 ? rust : blue, random()));
  }
  blocks.receiveShadow = blocks.castShadow = true;
  sheet.add(blocks);
  return sheet;
}

function landingMarkers(scene) {
  const markings = texture(512, 512, ctx => {
    ctx.translate(256, 256);
    ctx.strokeStyle = '#003c56';
    ctx.lineWidth = 24;
    ctx.beginPath();
    ctx.arc(0, 0, 212, 0, TAU);
    ctx.stroke();
    ctx.fillStyle = '#04436352';
    ctx.fill();
    ctx.lineWidth = 12;
    ctx.strokeStyle = ctx.fillStyle = '#53ffe5';
    ctx.stroke();
    for (let i = 0; i < 32; i++) {
      const cardinal = i % 8 === 0;
      ctx.fillRect(cardinal ? 120 : 182, -4, cardinal ? 90 : 30, 8);
      ctx.rotate(TAU / 32);
    }
  });
  const size = ICE_SITE.offset * 512 / 212;
  const ring = new THREE.Mesh(new THREE.PlaneGeometry(size, size),
    new THREE.MeshBasicMaterial({ map: markings, transparent: true, depthWrite: false }));
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = 0.05;
  const diamond = new THREE.Group();
  for (const [inner, outer, color] of [[0.59, 2.08, 0x152642], [0.92, 1.76, 0xffc526]]) {
    const line = new THREE.Mesh(new THREE.RingGeometry(inner, outer, 4),
      new THREE.MeshBasicMaterial({ color, transparent: true, depthTest: false, depthWrite: false }));
    line.renderOrder = diamond.children.length + 4;
    diamond.add(line);
  }
  scene.add(ring, diamond);
  return { ring, diamond };
}

// Keep north up, and fit both the projected stop and the whole landing ring.
function descentCamera(camera, body, marker, view, focal) {
  const { x, y, z } = body.position;
  const high = smoothstep(y, 4, 42);
  const pitch = Math.atan((0.31 - 0.22 * high) * (view.up + view.down) / focal);
  const sin = Math.sin(pitch), cos = Math.cos(pitch);
  const halfWidth = Math.max(1, Math.min(view.left, view.right) * 0.92);
  const halfHeight = Math.max(1, (view.up + view.down) * 0.44);
  let range = 18;
  function include(east, height, south, size) {
    const u = east - x / 2, v = height - y / 2, w = south - z / 2;
    const reach = v * sin + w * cos + size;
    range = Math.max(range, reach + focal * Math.max((Math.abs(u) + size) / halfWidth,
      (Math.abs(v * cos - w * sin) + size) / halfHeight));
  }
  include(x, y, z, 4.5);
  include(marker.x, marker.y, marker.z, 2.1);
  for (const a of [-8, 8]) for (const b of [-8, 8]) include(a, 0, b, 0);
  camera.position.set(x / 2, y / 2 + sin * range, z / 2 + cos * range);
  camera.rotation.set(-pitch, 0, 0);
}

export function createLanderView(renderer, jupiter, europa, ship, scene = new THREE.Scene()) {
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 5200);
  const sky = spaceSky(renderer, { seed: 214, look: 'rich', size: 128, limit: 7.5,
    center: [-0.05, 0.35, -1], pole: [-0.42, 1, 0], milkyWay: 0.8 });
  const body = new THREE.Group();
  const sun = new THREE.DirectionalLight(0xffeed6, 4.3);
  sun.castShadow = true;
  Object.assign(sun.shadow.camera, { left: -51, right: 51, top: 51, bottom: -51, far: 270 });
  sun.shadow.camera.updateProjectionMatrix();
  sun.shadow.mapSize.set(1024, 1024);
  sun.shadow.normalBias = 0.055;
  sun.shadow.bias = -0.00025;
  const rim = new THREE.DirectionalLight(0x6acaff, 2.3);
  rim.position.set(1, 0.2, -0.45);
  const direction = new THREE.Vector3();
  const glow = new THREE.PointLight(0x8ddfff, 0, 12);
  const surface = iceSheet(rng(347));
  const { ring, diamond } = landingMarkers(scene);
  scene.add(sky.object, surface, body, sun, sun.target, rim, glow,
    new THREE.HemisphereLight(0xbfdfff, 0x49749e, 1.35));
  return (flight, view, width, height) => {
    const { x, y, altitude, ax, ay, stage, throttle, elapsed } = flight;
    if (ship.object.parent !== body) body.add(ship.object);
    const descent = stage === 'europaDescent';
    const orbit = stage === 'europaClimb' || stage === 'europaOrbit';
    renderer.shadowMap.enabled = !orbit && altitude < 80;
    surface.visible = !orbit;
    diamond.visible = ring.visible = descent;
    const span = Math.max(1, Math.min(2 * view.left, 2 * view.right, view.up + view.down));
    const focal = orbit ? Math.max(width, height) * 1.54 : Math.max(0.76 * height, 0.88 * Math.min(width, height));
    frame(camera, width, height, view.centerY + (view.down - view.up) / 2, focal);
    if (jupiter.object.parent !== scene) scene.add(jupiter.object);
    jupiter.object.visible = true;
    jupiter.setSun([-1.2, 0.86, 0.62]);
    jupiter.spinner.rotation.y = 1.1 + elapsed * 0.023;
    if (europa?.object.parent === scene) europa.object.visible = orbit;
    sun.target.position.set(x, 0, -y);
    sun.position.copy(sun.target.position).add(new THREE.Vector3(-86, 51, 37));
    glow.intensity = !orbit && altitude < 12 ? throttle * 140 : 0;
    glow.position.set(x, altitude + 1, -y);
    if (orbit) {
      const power = europaPower(flight), high = smoothstep(altitude, 0, 100000);
      if (europa.object.parent !== scene) scene.add(europa.object);
      europa.object.visible = true;
      europa.setSun([-1.2, 0.86, 0.62]);
      europa.spinner.rotation.y = 1.4 + flight.climbTime * 0.2;
      const radius = span * lerp(1.9, 0.9, high);
      place(europa.object, focal, { radius, x: -0.22 * span, y: radius + span * (0.09 + 0.14 * high) });
      place(jupiter.object, focal, { radius: 0.31 * span, x: 0.34 * span, y: -0.22 * span });
      jupiter.object.position.multiplyScalar(1.95);
      jupiter.object.scale.multiplyScalar(1.95);
      camera.position.set(0, 0, 0);
      camera.rotation.set(0, 0, 0);
      body.position.set(-2.2 + 3.4 * power, 1.1, -21 * focal / span);
      body.rotation.set(-0.2, 0.31 + power * 0.68, -1.53 * smoothstep(power, 0, 0.86), 'ZXY');
    } else {
      body.position.set(x, altitude + ship.size.length / 2, -y);
      body.rotation.set(-ay * 0.046, 0, -ax * 0.046);
      if (descent) {
        const { stopX, stopY } = iceLanding(flight);
        diamond.position.set(stopX, iceHeight(stopX, stopY) + 0.38, -stopY);
        descentCamera(camera, body, diamond.position, view, focal);
        diamond.quaternion.copy(camera.quaternion);
      } else {
        const pitch = 0.075 - 0.24 * smoothstep(altitude, 2, 70);
        const range = 16 * focal / span;
        camera.position.set(x + 1.5, body.position.y + range * Math.sin(pitch), -y + range * Math.cos(pitch));
        camera.rotation.set(-pitch, 0, 0);
      }
      // Set Jupiter on the horizon, well behind the most distant ridge.
      const scale = 2100 * span / focal;
      jupiter.object.position.copy(camera.position);
      jupiter.object.position.add(new THREE.Vector3(0.24 * scale, 0.13 * scale, -2100));
      jupiter.object.scale.setScalar(0.28 * scale);
    }
    body.updateMatrixWorld(true);
    ship.update(elapsed, { throttle, rcs: (t, i, j) => {
      if (!ax && !ay) return 0;
      direction.set(0, -1, 0).transformDirection(ship.thrusters[i][j].matrixWorld);
      return Math.max(0, (direction.z * ay - direction.x * ax) / 2.4);
    } });
    rigEnvironment(renderer, scene);
    renderer.render(scene, camera);
  };
}

/** Pass the transfer view’s globes so both views can reuse their baked textures. */
export function createEuropaIceView(renderer, jupiter = createJupiterGlobe(renderer), europa = createEuropaGlobe(renderer)) {
  const ship = craft('lander', { seed: 223, foil: 'gold', accent: 0x0fbfca, legs: 4, engine: 'vacuum' });
  for (const skin of ['foil', 'foil-silver', 'aluminium', 'steel']) ship.materials[skin].metalness = 0.39;
  ship.object.rotation.set(-Math.PI / 2, 0, 0.65);
  let lander, bore;
  return (flight, view, width, height) => {
    if (flight.stage === 'iceMelt' || flight.stage === 'iceWinch') {
      bore ??= createBoreView(renderer, ship);
      bore(flight, view, width, height);
    } else {
      lander ??= createLanderView(renderer, jupiter, europa, ship);
      lander(flight, view, width, height);
    }
  };
}
