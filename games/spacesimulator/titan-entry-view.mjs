import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { effects, hash } from 'vidgen/space-effects';
import { frame } from './transfer-camera.mjs';

const { smoothstep, degToRad, lerp } = THREE.MathUtils;

// Streaks in two layers move at different speeds as the capsule descends.
// Use one small seeded noise tile for both haze and the distant shoreline.
function haze() {
  const values = Uint8Array.from({ length: 128 ** 2 }, (_, i) => 255 * hash(i));
  const noise = new THREE.DataTexture(values, 128, 128, THREE.RedFormat);
  noise.magFilter = noise.minFilter = THREE.LinearFilter;
  noise.wrapS = noise.wrapT = THREE.RepeatWrapping;
  noise.needsUpdate = true;
  const uniforms = { noiseMap: { value: noise }, altitude: { value: 0 }, time: { value: 0 }, aspect: { value: 1 } };
  const layer = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({
    uniforms, depthTest: false, depthWrite: false,
    vertexShader: `varying vec2 point;
      void main() { point = position.xy; gl_Position = vec4(point, 0.99, 1.); }`,
    fragmentShader: `varying vec2 point;
      uniform sampler2D noiseMap;
      uniform float altitude, time, aspect;
      float cloud(vec2 p) {
        return texture2D(noiseMap, p).r * .62 + texture2D(noiseMap, 2.4*p).r * .26
          + texture2D(noiseMap, 6.*p).r * .12;
      }
      void main() {
        vec2 p = vec2(point.x * aspect, point.y);
        float high = smoothstep(90., 370., altitude);
        float limb = p.y + .09*p.x*p.x + high*.38;
        vec2 drift = vec2(.003*time, -.001*time);
        float mist = cloud(p*vec2(.03,.16)+drift) + .42*cloud(p*vec2(.09,.29)+3.*drift);
        vec3 amber = mix(vec3(.39,.086,.025), vec3(1.,.51,.13), .7*mist + .25*p.y);
        vec3 night = vec3(.005,.009,.05) + vec3(.10,.23,.49)*exp(-6.*abs(limb));
        vec3 color = mix(amber, night, high*smoothstep(-.06,.22,limb));
        float sun = length(p - vec2(.46,.29));
        color += vec3(1.,.65,.32) * (.09/(.12+sun) + .72*(1.-smoothstep(.032,.039,sun)));
        float shore = cloud(vec2(.07*p.x, .09*p.y) + .16);
        float lake = (1.-smoothstep(.41,.44,shore)) * (1.-smoothstep(-.8,-.25,p.y));
        color = mix(color, vec3(.08,.07,.07), .78*lake*(1.-smoothstep(4.,24.,altitude)));
        gl_FragColor = vec4(color,1.);
        #include <colorspace_fragment>
      }`,
  }));
  layer.frustumCulled = false;
  layer.renderOrder = -10;
  return layer;
}

function capsule() {
  const body = new THREE.Group();
  function hull(profile, color, emissive = 0) {
    const geometry = new THREE.LatheGeometry(profile.map(([r, y]) => new THREE.Vector2(r, y)), 48);
    const skin = new THREE.MeshStandardMaterial({ color, emissive, metalness: 0.26, roughness: 0.48 });
    body.add(new THREE.Mesh(geometry, skin));
  }
  hull([[0, -1.67], [1.4, -1.55], [2.83, -1.06], [3, -0.75], [2.98, -0.59]], 0x332a28);
  hull([[2.98, -0.59], [2.91, -0.38], [2.73, -0.32], [1.15, 1.37], [0, 1.37]], 0xe9ece8);
  hull([[2.69, -0.25], [2.44, 0.02]], 0xff5322);
  hull([[1.74, 0.77], [1.35, 1.19]], 0x17304e, 0x08203d);
  hull([[1.16, 1.37], [0.83, 1.57], [0, 1.57]], 0x495d74);
  const tile = new THREE.MeshStandardMaterial({ color: 0x687889, metalness: 0.32 });
  const strut = new THREE.BoxGeometry(0.06, 2.29, 0.085);
  for (let i = 0; i < 10; i++) {
    const angle = i * Math.PI / 5;
    const bar = new THREE.Mesh(strut, tile);
    bar.position.set(1.95 * Math.sin(angle), 0.52, 1.95 * Math.cos(angle));
    bar.rotation.set(-0.75, angle, 0, 'YXZ');
    body.add(bar);
  }
  return body;
}

// A steerable ram-air canopy. Cord anchors follow the scalloped lower skin.
function parafoil() {
  const group = new THREE.Group();
  const lines = [];
  const geometry = new THREE.PlaneGeometry(1, 1, 72, 12);
  const { position, uv } = geometry.attributes;
  const color = new THREE.Color();
  const colors = new THREE.BufferAttribute(new Float32Array(3 * position.count), 3);
  for (let i = 0; i < position.count; i++) {
    const u = uv.getX(i), v = uv.getY(i), x = 2 * u - 1, z = 2 * v - 1;
    const y = 11 - 3.3 * x * x - 1.5 * z * z + 0.34 * Math.abs(Math.sin(u * 12 * Math.PI));
    position.setXYZ(i, 8.8 * x, y, -3.2 * z);
    if ((v === 0 || v === 1) && i % 73 % 12 === 0) {
      lines.push(Math.sign(x) * 0.6, 1.4, -z * 0.48, 8.8 * x, y, -3.2 * z);
    }
    color.setHex(Math.abs(x) > 0.84 || Math.abs(x) < 0.15 ? 0x116c95 : Math.floor(12 * u) % 2 ? 0xfffaf0 : 0xf35422);
    colors.setXYZ(i, color.r, color.g, color.b);
  }
  geometry.setAttribute('color', colors);
  geometry.computeVertexNormals();
  const cords = new THREE.BufferGeometry();
  cords.setAttribute('position', new THREE.Float32BufferAttribute(lines, 3));
  group.add(new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ vertexColors: true, side: THREE.DoubleSide })),
    new THREE.LineSegments(cords, new THREE.LineBasicMaterial({ color: 0xffedcc })));
  return group;
}

export function createTitanEntryView(renderer) {
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 5000);
  const sky = haze(), body = capsule(), canopy = parafoil();
  const key = new THREE.DirectionalLight(0xffe6c6, 4.4);
  key.position.set(1.1, 0.86, 0.42);
  const shock = effects(body, { scaleHeight: 40000, shape: { center: [0, -0.25, 0], radii: [3, 1.8, 3] },
    reentry: { shock: renderer.extensions.has('EXT_color_buffer_float'), skin: true, level: 2,
      length: 1.7, head: false, trail: false } });
  shock.parts.wake.geometry.index.array.reverse();
  scene.add(sky, key, new THREE.HemisphereLight(0xe4eeff, 0xff8942, 1.85), body, shock.object, canopy);
  return (f, plan, view, width, height) => {
    const chute = f.stage === 'titanCanopy';
    const open = chute ? smoothstep(plan.progress, 0, 0.24) : 0;
    const span = Math.max(1, Math.min(view.up + view.down, view.left * 2, view.right * 2));
    const focal = Math.max(width, height) * 1.12;
    frame(camera, width, height, view.centerY + (view.down - view.up) / 2, focal);
    const { altitude, time, aspect } = sky.material.uniforms;
    altitude.value = plan.altitude / 1000;
    time.value = f.elapsed + (400000 - plan.altitude) / 4000;
    aspect.value = width / height;
    const roll = chute ? 0.11 * Math.sin(f.elapsed * 2) : degToRad(-f.shieldBank);
    body.position.set(f.titanOffset * open / 68, -0.9 - 5 * open, -lerp(14, 23, open) * focal / span);
    body.rotation.set(0.25, 0.6 + roll, lerp(1.18, 0, open) + roll * 0.37, 'ZXY');
    canopy.visible = chute;
    canopy.position.copy(body.position);
    canopy.scale.set(Math.max(0.01, open), 0.4 + open * 0.6, open);
    canopy.rotation.set(0.25, 0.32, roll * 0.37);
    shock.update(f.elapsed, { height: plan.altitude, heating: plan.heat ?? 0,
      velocity: [plan.speed, -plan.speed * 0.35, -0.1 * plan.speed] });
    rigEnvironment(renderer, scene);
    renderer.render(scene, camera);
  };
}
