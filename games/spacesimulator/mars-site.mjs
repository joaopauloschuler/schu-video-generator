import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { texture } from './airfield.mjs';
import { SITE, terrainHeight } from './mars-flight.mjs';

const { smoothstep } = THREE.MathUtils;
const TAU = Math.PI * 2;
const SUN = new THREE.Vector3(-0.31, 0.23, -1).normalize();

function skyline() {
  const material = new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false,
    uniforms: { sun: { value: SUN }, air: { value: 1 } },
    vertexShader: `
      varying vec3 ray;
      void main() {
        ray = position;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
      }`,
    fragmentShader: `
      varying vec3 ray;
      uniform vec3 sun;
      uniform float air;
      void main() {
        vec3 dir = normalize(ray);
        float d = distance(dir, sun);
        float h = smoothstep(.0, .66, dir.y);
        vec3 zenith = mix(vec3(.026,.036,.086), vec3(.54,.235,.14), air);
        vec3 sky = mix(vec3(.935,.48,.235), zenith, h);
        sky = mix(sky, vec3(.28,.62,.98), exp(-14. * d * d));
        sky += (.002 / (.001 + d*d) + 2. * (1.-smoothstep(.013,.015,d))) * vec3(1.,.945,.84);
        gl_FragColor = vec4(sky,1.);
        #include <colorspace_fragment>
      }`,
  });
  const sky = new THREE.Mesh(new THREE.SphereGeometry(2900, 40, 20), material);
  sky.renderOrder = -1;
  return sky;
}

function regolith(random) {
  const sand = texture(512, 512, ctx => {
    ctx.fillStyle = '#e9dad0';
    ctx.fillRect(0, 0, 512, 512);
    for (let i = 0; i < 25000; i++) {
      const x = random() * 512, y = random() * 512;
      ctx.fillStyle = random() > 0.6 ? '#fff1de59' : '#53150e34';
      ctx.fillRect(x, y, 0.6 + 6 * random() ** 5, 0.7 + random());
    }
  });
  sand.wrapS = sand.wrapT = THREE.RepeatWrapping;
  const geometry = new THREE.PlaneGeometry(288, 288, 288, 288);
  const { position, uv } = geometry.attributes;
  const colors = new THREE.BufferAttribute(new Float32Array(position.count * 3), 3);
  const rust = new THREE.Color(0xcd6842), salt = new THREE.Color(0xffe6bc);
  const basalt = new THREE.Color(0x5d3633), clay = new THREE.Color(0xe38a61);
  const color = new THREE.Color();
  // Keep regular sampling through the drone's flight area. Let each axis
  // expand separately so distant triangles don't all radiate from the pad.
  const metres = u => u * 1.55 + Math.sign(u) * 1120 * (Math.max(0, Math.abs(u) - 83) / 61) ** 2.45;
  for (let i = 0; i < position.count; i++) {
    const x = metres(position.getX(i)), y = metres(position.getY(i)), r = Math.hypot(x, y);
    const fold = Math.sin(x / 57 + 1.6 * Math.sin(y / 71)) + 0.54 * Math.cos(y / 33 + x / 27);
    const detail = 1 - smoothstep(r, 145, 275);
    const bench = smoothstep(r + 28 * fold, 185, 282) * (23 + 13 * fold);
    const rim = smoothstep(r + 62 * fold, 345, 610) * (79 + 37 * Math.sin(x / 133 + y / 114) + 14 * fold);
    const h = terrainHeight(x, y) * detail + bench + rim;
    const seam = x - 0.47 * y + 6 * Math.sin(y / 8) + 1.4 * Math.cos(x / 2 + y / 5);
    const vein = 1 - smoothstep(Math.abs(Math.sin(seam / 13)), 0.04, 0.19);
    const band = Math.cos(h * 0.15 + 0.8 * fold);
    color.copy(rust).lerp(clay, 0.5 + 0.5 * detail * Math.sin(seam / 6 + y / 37));
    color.lerp(salt, vein * (1 - smoothstep(r, 108, 225)) * (0.5 + random() * 0.5));
    color.lerp(basalt, smoothstep(r, 110, 340) * (0.54 - 0.34 * band));
    color.multiplyScalar(0.94 + 0.25 * detail * (random() - 0.5) + 0.08 * fold);
    colors.setXYZ(i, color.r, color.g, color.b);
    position.setXYZ(i, x, h - 0.015, -y);
    uv.setXY(i, x / 12, y / 12);
  }
  geometry.setAttribute('color', colors);
  geometry.computeVertexNormals();
  const surface = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ map: sand, vertexColors: true }));
  surface.receiveShadow = true;
  const rocks = new THREE.InstancedMesh(new THREE.DodecahedronGeometry(1),
    new THREE.MeshStandardMaterial({ flatShading: true }), 1550);
  const stone = new THREE.Object3D();
  for (let i = 0; i < rocks.count; i++) {
    const angle = random() * TAU, r = 13 + 142 * random();
    const x = r * Math.cos(angle), y = r * Math.sin(angle);
    const size = 0.06 + random() ** 5 * (0.28 + 2.5 * smoothstep(r, 117, 155));
    stone.position.set(x, terrainHeight(x, y) - 0.05, -y);
    stone.rotation.set(random(), angle, random());
    stone.scale.set(size, size * 0.63, size * 0.81);
    stone.updateMatrix();
    rocks.setMatrixAt(i, stone.matrix);
    rocks.setColorAt(i, color.copy(basalt).lerp(rust, random() * 0.63));
  }
  rocks.castShadow = rocks.receiveShadow = true;
  surface.add(rocks);
  return surface;
}

function landingZone() {
  const markings = texture(512, 512, ctx => {
    ctx.translate(256, 256);
    ctx.strokeStyle = ctx.fillStyle = '#63ffe8';
    ctx.lineWidth = 12;
    ctx.beginPath();
    ctx.arc(0, 0, 221, 0, TAU);
    ctx.stroke();
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.arc(0, 0, 200, 0, TAU);
    ctx.stroke();
    for (let i = 0; i < 16; i++) {
      ctx.fillRect(233, -4, 20, 8);
      if (!(i % 4)) ctx.fillRect(35, -4, 74, 8);
      ctx.rotate(TAU / 16);
    }
  });
  const size = SITE.offset * 512 / 227;
  const pad = new THREE.Mesh(new THREE.PlaneGeometry(size, size),
    new THREE.MeshBasicMaterial({ map: markings, transparent: true, depthWrite: false }));
  pad.rotation.x = -Math.PI / 2;
  pad.position.y = 0.06;
  return pad;
}

function exhaustDust(scene) {
  const map = texture(128, 128, ctx => {
    const gradient = ctx.createRadialGradient(64, 64, 4, 64, 64, 64);
    gradient.addColorStop(0, '#ffb36b92');
    gradient.addColorStop(1, '#e78c5200');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, 128, 128);
  });
  const material = new THREE.SpriteMaterial({ map, depthWrite: false });
  const cloud = new THREE.Group();
  for (let i = 0; i < 19; i++) cloud.add(new THREE.Sprite(material));
  scene.add(cloud);
  return ({ x, y, altitude, throttle, elapsed }) => {
    cloud.visible = throttle > 0 && altitude < 14;
    if (!cloud.visible) return;
    material.opacity = (1 - smoothstep(altitude, 1, 14)) * Math.sqrt(throttle);
    cloud.children.forEach((puff, i) => {
      const phase = (elapsed * 0.95 + i / 19) % 1;
      const r = 1 + phase * 7, angle = i * 2.4;
      puff.scale.set(8 * Math.sin(phase * Math.PI), 0.6 + Math.sin(phase * Math.PI), 1);
      puff.position.set(x + r * Math.cos(angle), 0.26 + phase ** 2, -y + r * Math.sin(angle));
    });
  };
}

/** A single scene shared by descent, drone and liftoff. World axes are (east, height, −north). */
export function createMarsSite() {
  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0xf4b787, 0.00155);
  const sky = skyline();
  const sun = new THREE.DirectionalLight(0xffe0b0, 4.1);
  sun.castShadow = true;
  Object.assign(sun.shadow.camera, { left: -39, right: 39, top: 39, bottom: -39, far: 200 });
  sun.shadow.camera.updateProjectionMatrix();
  sun.shadow.mapSize.set(1024, 1024);
  sun.shadow.normalBias = 0.05;
  sun.shadow.bias = -0.0003;
  const blue = new THREE.DirectionalLight(0x99ccff, 1.9);
  blue.position.set(1, 0.6, 0.5);
  const glow = new THREE.PointLight(0xffb565, 0, 13);
  const pad = landingZone();
  scene.add(sky, regolith(rng(764)), pad, sun, sun.target, glow, blue,
    new THREE.HemisphereLight(0xffe6cf, 0xdf814d, 1.6));
  const dust = exhaustDust(scene);
  return { scene, update(flight, camera, focusX, focusY) {
    const { altitude, throttle, x, y } = flight;
    sky.position.copy(camera.position);
    sky.material.uniforms.air.value = 1 - smoothstep(altitude, 200, 9500);
    scene.fog.density = 0.00155 - 0.00099 * smoothstep(altitude, 140, 1800);
    sun.target.position.set(focusX, 0, -focusY);
    sun.position.copy(sun.target.position).addScaledVector(SUN, 95);
    glow.position.set(x, altitude + 1, -y);
    glow.intensity = altitude < 15 ? throttle * 90 : 0;
    pad.visible = altitude < 200;
    dust(flight);
  } };
}
