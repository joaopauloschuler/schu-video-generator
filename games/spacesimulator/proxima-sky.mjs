import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { spaceSky } from 'vidgen/space-sky';
import { shiftSky } from './proxima-framing.mjs';

/** Shift both classes of stars and the diffuse Milky Way from their original
 * directions on every speed change. The sky texture stays in the solar frame. */
export function crossingSky(renderer) {
  const sky = spaceSky(renderer, { seed: 157, look: 'rich', size: 128, limit: 7.35, brightness: 1.16,
    center: [.5, .18, -1], pole: [-.45, 1, 0] });
  const dome = new THREE.SphereGeometry(1, 72, 40);
  dome.setAttribute('rest', dome.attributes.position.clone());
  sky.object.children.find(child => child.material === sky.skyMaterial).geometry = dome;
  sky.skyMaterial.vertexShader = `
    attribute vec3 rest; varying vec3 vD;
    void main() {
      vD = rest;
      gl_Position = projectionMatrix * vec4(mat3(modelViewMatrix) * position, 1.);
      gl_Position.z = 0.;
    }`;
  const blocks = [sky.pointGeometry, sky.quadGeometry, dome].map(({ attributes }) => {
    const dirs = attributes.aDir ?? attributes.position, colors = attributes.aStar;
    const rest = dirs.array.slice(), light = colors?.array.slice();
    return beta => {
      shiftSky(beta, rest, dirs.array, light, colors?.array);
      dirs.needsUpdate = true;
      if (colors) colors.needsUpdate = true;
    };
  });
  let previous = 0;
  return { object: sky.object, update(beta) {
    if (previous === beta) return;
    for (const shift of blocks) shift(beta);
    previous = beta;
  } };
}

/** Dust crosses the sight in perspective. Only the amber volley hits the grid. */
export function dustStream() {
  const random = rng(6029);
  const count = 540, motes = [], geometry = new THREE.BufferGeometry();
  const ends = new THREE.BufferAttribute(new Float32Array(6 * count), 3);
  const colors = new THREE.BufferAttribute(new Float32Array(6 * count), 3);
  geometry.setAttribute('position', ends.setUsage(THREE.DynamicDrawUsage));
  geometry.setAttribute('color', colors);
  const object = new THREE.LineSegments(geometry, new THREE.LineBasicMaterial({
    vertexColors: true, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false,
  }));
  object.frustumCulled = false;
  for (let i = 0; i < count; i++) {
    const hit = i < 86;
    const a = random() * Math.PI * 2, r = random() ** .6;
    motes.push({ hit, x: r * Math.cos(a), y: r * Math.sin(a), phase: random(), speed: .4 + random() * .7 });
    const c = new THREE.Color(hit ? 0xffab55 : 0x89dfff).multiplyScalar(.09 + random() ** 2);
    colors.setXYZ(i * 2, c.r, c.g, c.b);
  }
  return { object, update(f, p, { grid, span }, focal) {
    const hitTime = 1 - p.secondsLeft / 5;
    motes.forEach(({ hit, x, y, phase, speed }, i) => {
      const t = hit ? hitTime * .8 + .2 * phase : (phase + speed * f.elapsed) % 1;
      const depth = 100 + (1 - t) * (hit ? 135 : 720);
      const impact = hit ? THREE.MathUtils.smoothstep(t, .927, 1) : 0;
      const spread = grid.step * (.4 + impact * speed * 1.6);
      const u = hit ? grid.dust.x + x * spread : x * span * 2;
      const v = hit ? grid.dust.y + y * spread : y * span * 2;
      ends.setXYZ(i * 2, u * 100 / focal, -v * 100 / focal, -depth);
      ends.setXYZ(i * 2 + 1, (u - impact * x * grid.step) * 100 / focal,
        -(v - impact * y * grid.step) * 100 / focal, -depth - 22 * speed);
    });
    ends.needsUpdate = true;
  } };
}
