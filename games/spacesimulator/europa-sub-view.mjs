import * as THREE from 'three';
import { texture } from './airfield.mjs';
import { CHIMNEYS, PING_SECONDS, VENT, sonarPulses } from './europa-ocean.mjs';
import { subEcho } from './europa-sub.mjs';
import { subCamera } from './europa-sub-camera.mjs';
import { createWater } from './europa-water.mjs';
import { createROV } from './europa-rov.mjs';
import { createSonarMap } from './europa-sonar.mjs';

const TAU = Math.PI * 2;

function halo(scene, glow, color, size, x, y, z) {
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: glow, color, transparent: true,
    blending: THREE.AdditiveBlending, depthWrite: false }));
  sprite.scale.setScalar(size);
  sprite.position.set(x, y, z);
  scene.add(sprite);
  return sprite;
}

function landmarks(scene, glow) {
  const bore = new THREE.Group();
  scene.add(bore);
  bore.rotation.x = TAU / 4;
  for (const [radius, thickness, color] of [[1.45, 0.21, 0x11223b], [1.32, 0.05, 0x73fff0], [1.61, 0.03, 0xffc448]]) {
    const ring = new THREE.Mesh(new THREE.TorusGeometry(radius, thickness, 10, 64),
      new THREE.MeshBasicMaterial({ color }));
    ring.position.z = 0.46;
    bore.add(ring);
  }
  for (let i = 0; i < 12; i++) {
    const angle = TAU * i / 12;
    const mount = new THREE.Mesh(new THREE.BoxGeometry(0.43, 0.145, 0.82),
      new THREE.MeshStandardMaterial({ color: i % 3 ? 0x3c6171 : 0xe9a32f }));
    mount.position.set(1.47 * Math.cos(angle), 1.47 * Math.sin(angle), 0.22);
    mount.rotation.z = angle;
    bore.add(mount);
  }
  const port = new THREE.Mesh(new THREE.CylinderGeometry(1.35, 1.12, 0.65, 36),
    new THREE.MeshStandardMaterial({ color: 0x155270 }));
  port.position.y = -0.07;
  scene.add(port);
  halo(scene, glow, 0x68fff9, 6, 0, -0.71, 0);
  const warm = new THREE.PointLight(0xff7822, 20, 10);
  warm.position.set(VENT.x, -VENT.depth + 0.6, -VENT.y);
  scene.add(warm);
  const smoke = CHIMNEYS.map(({ x, y, depth, radius }) =>
    halo(scene, glow, 0xff7025, radius * 3.8, x, -depth + 0.26, -y));
  return f => {
    for (const [i, sprite] of smoke.entries()) {
      sprite.material.opacity = f.stage === 'subArm' && !i ? 0.23 : 0.82 + 0.16 * Math.sin(i + f.elapsed * 2.4);
    }
  };
}

// A pulse has an expanding waterline and great circles. The water shader
// also draws its true spherical intersection with every surveyed surface.
export function wavefront(scene) {
  const pulse = new THREE.Group();
  const mat = new THREE.MeshBasicMaterial({ color: 0x58ffdc, transparent: true,
    blending: THREE.AdditiveBlending, depthWrite: false, fog: false });
  const geometry = new THREE.TorusGeometry(1, 0.003, 5, 96);
  for (const [x, y] of [[0, 0], [TAU / 4, 0], [0, TAU / 4]]) {
    const band = new THREE.Mesh(geometry, mat);
    band.rotation.set(x, y, 0);
    pulse.add(band);
  }
  scene.add(pulse);
  return wave => {
    pulse.visible = !!wave;
    if (!wave) return;
    pulse.position.set(wave.x, -wave.depth, -wave.y);
    pulse.scale.setScalar(wave.radius);
    mat.opacity = 0.84 * (1 - THREE.MathUtils.smoothstep(wave.radius, 33, 85));
  };
}

// Keep the identity of the echo unresolved. Three translucent filaments
// bend around a moving bright core, briefly silhouetted against the ice.
function contact(scene, glow) {
  const echo = new THREE.Group();
  scene.add(echo);
  const core = halo(echo, glow, 0xd890ff, 1.9, 0, 0, 0);
  const strands = [];
  for (let j = 0; j < 3; j++) {
    const geometry = new THREE.BufferGeometry();
    const points = new THREE.BufferAttribute(new Float32Array(40 * 3), 3);
    geometry.setAttribute('position', points);
    const line = new THREE.Line(geometry, new THREE.LineBasicMaterial({ color: 0xb69bff }));
    const lights = new THREE.Points(geometry, new THREE.PointsMaterial({ size: 0.19, map: glow,
      transparent: true, color: 0xe8a3ff, depthWrite: false, blending: THREE.AdditiveBlending }));
    line.frustumCulled = lights.frustumCulled = false;
    echo.add(line, lights);
    strands.push(points);
  }
  return f => {
    const point = subEcho(f);
    echo.visible = !!point;
    if (!point) return;
    echo.position.set(point.x, -point.depth, -point.y);
    echo.lookAt(f.subX, -f.subDepth, -f.subY);
    core.scale.setScalar(1.85 + 0.26 * Math.sin(f.subTime * 4));
    for (const [j, points] of strands.entries()) {
      for (let i = 0; i < points.count; i++) {
        const s = i / points.count, a = TAU * (j / 3 + s) - 2 * f.subTime;
        const r = 0.33 * Math.sin(s * 2.5 * Math.PI) * (1 - s);
        points.setXYZ(i, r * Math.cos(a) + s * 0.46 * Math.sin(a - TAU * j / 3), r * Math.sin(a), -1.68 * s);
      }
      points.needsUpdate = true;
    }
  };
}

export function lampTexture() {
  return texture(96, 96, ctx => {
    const gradient = ctx.createRadialGradient(48, 48, 0, 48, 48, 48);
    for (const [offset, color] of [[0, '#fff'], [0.09, '#ffffffae'], [0.39, '#ffffff34'], [1, '#ffffff00']]) {
      gradient.addColorStop(offset, color);
    }
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, 96, 96);
  });
}

export function frameSub(camera, pose, width, height) {
  const { eye, focus, focal, centerX, centerY } = pose;
  camera.position.set(eye.x, -eye.depth, -eye.y);
  camera.lookAt(focus.x, -focus.depth, -focus.y);
  camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(0.5 * height / focal));
  camera.setViewOffset(width, height, width / 2 - centerX, height / 2 - centerY, width, height);
}

/** Lazily built underwater view, shared by piloting, sampling and recorder playback. */
export function createEuropaSubView(renderer, orbitCanvas) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x021124);
  scene.fog = new THREE.FogExp2(0x041e32, 0.025);
  const camera = new THREE.PerspectiveCamera(61, 1, 0.04, 850);
  const key = new THREE.DirectionalLight(0xfff2d4, 3.26);
  key.position.set(0.64, 0.78, 0.52);
  const rim = new THREE.DirectionalLight(0x77deff, 3.5);
  rim.position.set(-0.4, 0.28, -0.92);
  scene.add(key, rim, new THREE.HemisphereLight(0xd0f5ff, 0x436493, 1.32));
  const glow = lampTexture();
  const chart = createSonarMap(orbitCanvas);
  const rov = createROV(scene, glow);
  const water = createWater(scene, rov.lamps, rov.axes);
  const light = landmarks(scene, glow), pulse = wavefront(scene), echo = contact(scene, glow);
  return (flight, view, width, height) => {
    renderer.shadowMap.enabled = false;
    const pose = subCamera(flight, view, width, height);
    frameSub(camera, pose, width, height);
    const pings = sonarPulses(flight);
    const wave = flight.subPulse < PING_SECONDS && pings.at(-1);
    rov.update(flight, pose);
    water(flight, pose.focal * renderer.getPixelRatio(), wave);
    pulse(wave);
    echo(flight);
    light(flight);
    renderer.render(scene, camera);
    chart(flight, view, pings, wave);
  };
}
