import * as THREE from 'three';
import { craft } from 'vidgen/space-craft';
import { rng } from 'vidgen/music-time';
import { texture } from './airfield.mjs';
import { PAD, terrainHeight } from './lunar.mjs';
import { roving } from './odyssey-lunar.mjs';
import { createRoverView } from './odyssey-rover-view.mjs';

const TAU = 2 * Math.PI;
const { degToRad, smoothstep } = THREE.MathUtils;

function regolith(random) {
  const grit = texture(512, 512, ctx => {
    ctx.fillStyle = '#aaa9ab';
    ctx.fillRect(0, 0, 512, 512);
    for (let i = 0; i < 38000; i++) {
      ctx.fillStyle = random() < 0.6 ? '#46404c48' : '#fef8e543';
      ctx.fillRect(random() * 512, random() * 512, 1 + random() ** 8 * 5, 1.5);
    }
  });
  grit.wrapS = grit.wrapT = THREE.RepeatWrapping;
  const geometry = new THREE.PlaneGeometry(224, 224, 224, 224);
  const { position, uv } = geometry.attributes;
  const colors = new THREE.BufferAttribute(new Float32Array(position.count * 3), 3);
  for (let i = 0; i < position.count; i++) {
    // Expand both axes together to avoid thin triangles along the sightline.
    const u = position.getX(i), v = position.getY(i);
    const edge = Math.max(Math.abs(u), Math.abs(v));
    // Keep the 0.75 m landing grid, then 1.25 m cells out to 87.5 m.
    // Wider cells can put the rover's wheels a metre above a missing crater rim.
    const outer = Math.max(0, edge - 65);
    const horizon = Math.max(0, edge - 96) / 16;
    const scale = 0.75 + (0.5 * outer + 1096.5 * horizon ** 3) / Math.max(1, edge);
    const x = u * scale, y = v * scale;
    const r = Math.hypot(x, y);
    // Outside the landing site, fade fine detail into broad, connected ridges.
    const detail = 1 - smoothstep(r, 120, 245);
    const h = detail * terrainHeight(x, y);
    const ridge = smoothstep(r, 130, 750) * r * (0.047
      + 0.023 * Math.sin(x / 97 + Math.cos(y / 138))
      + 0.017 * Math.cos((y - x * 0.65) / 104)
      + 0.009 * Math.sin(x / 35 + y / 71));
    position.setXYZ(i, x, h + ridge - 0.025, -y);
    uv.setXY(i, x / 10, y / 10);
    const shade = 0.7 + detail * 0.32 * (random() - 0.5) + 0.22 * Math.tanh(h);
    colors.setXYZ(i, shade * 0.91, shade * 0.94, shade);
  }
  geometry.setAttribute('color', colors);
  geometry.computeVertexNormals();
  const surface = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ map: grit, vertexColors: true }));
  surface.receiveShadow = true;
  const rocks = new THREE.InstancedMesh(new THREE.DodecahedronGeometry(1),
    new THREE.MeshStandardMaterial({ color: 0x76737b, flatShading: true }), 1300);
  const rock = new THREE.Object3D();
  for (let i = 0; i < rocks.count; i++) {
    const angle = random() * TAU, r = 12 + random() * 108;
    const x = r * Math.cos(angle), y = r * Math.sin(angle), s = 0.05 + random() ** 6 * r * 0.019;
    rock.position.set(x, terrainHeight(x, y), -y);
    rock.rotation.set(random(), angle, random());
    rock.scale.set(s, s * 0.62, s * 0.81);
    rock.updateMatrix();
    rocks.setMatrixAt(i, rock.matrix);
  }
  rocks.castShadow = rocks.receiveShadow = true;
  surface.add(rocks);
  return surface;
}

function pad() {
  const markings = texture(1024, 1024, ctx => {
    ctx.translate(512, 512);
    ctx.scale(512 / 10.5, 512 / 10.5);
    ctx.fillStyle = '#273244';
    ctx.fillRect(-11, -11, 22, 22);
    function arc(radius, width, color, start = 0, end = TAU) {
      ctx.beginPath();
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      ctx.arc(0, 0, radius, start, end);
      ctx.stroke();
    }
    for (let i = 0; i < 24; i++) {
      arc(8.15, 3.75, i % 2 ? '#566573' : '#49586d', 0.01, TAU / 24 - 0.01);
      arc(9.45, 0.32, '#fbae46', 0.02, TAU / 24 - 0.02);
      ctx.fillStyle = '#c9deeb';
      ctx.fillRect(6.7, -0.07, i % 6 ? 0.56 : 2.45, 0.14);
      ctx.rotate(TAU / 24);
    }
    arc(5.5, 0.06, '#70869b');
    arc(2.4, 0.12, '#aabcd1');
    ctx.fillStyle = '#d8e6e9';
    ctx.fillRect(-1.3, -0.16, 2.6, 0.32);
    ctx.fillRect(-0.16, -1.3, 0.32, 2.6);
    ctx.font = 'bold 1.55px monospace';
    ctx.textAlign = 'center';
    ctx.fillText('04', 0, -3.2);
  });
  const deck = new THREE.Mesh(new THREE.CircleGeometry(10.5, 64),
    new THREE.MeshStandardMaterial({ map: markings }));
  deck.rotation.x = -Math.PI / 2;
  deck.receiveShadow = true;
  const lamps = new THREE.MeshBasicMaterial({ color: 0x64ffe1 });
  const target = new THREE.Mesh(new THREE.RingGeometry(PAD.offset - 0.28, PAD.offset, 80), lamps);
  target.position.z = 0.025;
  deck.add(target);
  const post = new THREE.BoxGeometry(0.35, 0.6, 0.7);
  const metal = new THREE.MeshStandardMaterial({ color: 0x42546c });
  for (let i = 0; i < 12; i++) {
    const angle = i * TAU / 12;
    const beacon = new THREE.Mesh(post, metal);
    beacon.rotation.z = angle;
    beacon.position.set(10.2 * Math.cos(angle), 10.2 * Math.sin(angle), 0.35);
    const lamp = new THREE.Mesh(post, lamps);
    lamp.scale.set(1.05, 0.96, 0.46);
    lamp.position.z = 0.42;
    beacon.add(lamp);
    deck.add(beacon);
  }
  return deck;
}

function predictionMarker() {
  const symbol = new THREE.Group();
  const material = new THREE.MeshBasicMaterial({ color: 0xffbb39, depthTest: false, transparent: true });
  const cross = new THREE.BoxGeometry(4, 0.25, 0.25);
  const ring = new THREE.Mesh(new THREE.RingGeometry(1.25, 1.55, 36), material);
  ring.rotation.x = -Math.PI / 2;
  const bar = new THREE.Mesh(cross, material);
  const other = bar.clone();
  other.rotation.y = Math.PI / 2;
  symbol.add(ring, bar, other);
  symbol.renderOrder = 8;
  return { symbol, material };
}

// Fit the deck and lander inside the clear area above the instruments. The
// camera faces north throughout the descent so the WASD axes stay consistent.
function frame(camera, view, height, ship, marker) {
  const { x, y, z } = ship.position;
  const pitch = degToRad(22 - 13 * smoothstep(y, 4, 42));
  const sin = Math.sin(pitch), cos = Math.cos(pitch);
  const centerY = (view.down - view.up) / 2;
  const focal = height / (2 * Math.tan(degToRad(camera.fov) / 2));
  const horizontal = focal / Math.max(1, view.left - 10);
  const vertical = focal / Math.max(1, (view.up + view.down) / 2 - 7);
  let distance = 15;
  function fit(east, up, south) {
    const u = east - x / 2, v = up - y / 2, w = south - z / 2;
    const depth = v * sin + w * cos;
    distance = Math.max(distance, depth + Math.max(Math.abs(u) * horizontal,
      Math.abs(v * cos - w * sin) * vertical));
  }
  for (const sign of [-1, 1]) {
    fit(sign * 11, 0, 0);
    fit(0, 0, sign * 11);
    for (const corner of [-4, 4]) fit(x + corner, y + sign * 4, z + corner);
  }
  if (Math.hypot(marker.x, marker.z) < 85) fit(marker.x, marker.y, marker.z);
  camera.position.set(x / 2, y / 2 + sin * distance, z / 2 + cos * distance);
  camera.rotation.set(-pitch, 0, 0);
  return { shift: -centerY };
}

export function lunarLander() {
  const ship = craft('lander', { seed: 17, foil: 'gold', accent: 0xdb5621, legs: 4 });
  for (const skin of ['foil', 'foil-silver', 'aluminium', 'steel']) ship.materials[skin].metalness = 0.36;
  return ship;
}

export function createLunarView() {
  const environment = new THREE.Group();
  const ship = lunarLander();
  ship.object.rotation.set(-Math.PI / 2, 0, 0.66);
  const sun = new THREE.DirectionalLight(0xffefd9, 4.1);
  sun.position.set(-65, 36, 24);
  sun.castShadow = true;
  Object.assign(sun.shadow.camera, { left: -44, right: 44, top: 44, bottom: -44, far: 160 });
  sun.shadow.camera.updateProjectionMatrix();
  sun.shadow.mapSize.set(1024, 1024);
  sun.shadow.normalBias = 0.08;
  sun.shadow.bias = -0.0004;
  const flame = new THREE.PointLight(0xff9f49, 0, 10);
  const { symbol, material } = predictionMarker();
  environment.add(regolith(rng(331)), pad(), sun, sun.target, ship.object, flame, symbol);
  let rover;
  function follow(flight, camera, view, height, prediction) {
    const { x, y, altitude, throttle, elapsed, ax, ay } = flight;
    const driving = roving(flight);
    const launching = flight.stage === 'moonLift';
    const rim = flight.lunarSite === 1;
    sun.target.position.set(driving ? flight.roverX : 0, 0, driving ? -flight.roverY : 0);
    if (rim) sun.position.set(65, 17, -11);
    else sun.position.set(-65, 36, 24);
    sun.position.add(sun.target.position);
    sun.color.setHex(rim ? 0xffc399 : 0xffefd9);
    ship.object.position.set(x, altitude + ship.size.length / 2, -y);
    ship.update(elapsed, { throttle, rcs: (t, i, j) => {
      if (!ax && !ay) return 0;
      const direction = new THREE.Vector3(0, -1, 0).transformDirection(ship.thrusters[i][j].matrixWorld);
      return Math.max(0, (direction.z * ay - direction.x * ax) / 2);
    } });
    flame.position.set(x, altitude + 1, -y);
    flame.intensity = throttle * 48;
    symbol.visible = Boolean(prediction) && !flight.result;
    if (prediction) {
      symbol.position.set(prediction.x, prediction.altitude + 0.15, -prediction.y);
      material.color.setHex(Math.hypot(prediction.x, prediction.y) <= PAD.offset ? 0x50ffe0 : 0xffb538);
    } else symbol.position.set(0, 0, 0);
    if (driving || launching) rover ??= createRoverView(environment);
    if (rover) rover.group.visible = driving || launching;
    if (driving || launching) {
      const framing = rover.follow(flight, camera, view, height);
      if (driving) return framing;
      const focal = height / (2 * Math.tan(degToRad(camera.fov) / 2));
      const range = 19 * focal / Math.max(1, Math.min(view.up + view.down, view.left * 1.8));
      const pitch = degToRad(16 - 26 * smoothstep(altitude, 1, 38));
      camera.position.copy(ship.object.position);
      camera.position.y += range * Math.sin(pitch);
      camera.position.z += range * Math.cos(pitch);
      camera.rotation.set(-pitch, 0, 0);
      return { shift: (view.up - view.down) / 2 };
    }
    return frame(camera, view, height, ship.object, symbol.position);
  }
  return { environment, follow };
}
