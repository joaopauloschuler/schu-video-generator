import * as THREE from 'three';
import { lighting, shaft } from './europa-water.mjs';
import { titanHeight, titanSite, titanWeather } from './titan-world.mjs';

const vertexShader = `
  varying vec3 p;
  void main() {
    p = (modelMatrix * vec4(position,1.)).xyz;
    gl_Position = projectionMatrix * viewMatrix * vec4(p,1.);
  }`;

const water = lighting + shaft + `
  varying vec3 p;
  uniform sampler2D field;
  uniform float t, sun;
  vec3 scatter(vec3 ray, float reach) {
    float light = shaft(ray, reach, lamps[0], axes[0]) + shaft(ray, reach, lamps[1], axes[1]);
    return vec3(.24,.81,.94) * light;
  }
  vec3 haze(vec3 ray) {
    float depth = exp(cameraPosition.y * .009);
    float sky = smoothstep(-.8, .58, ray.y);
    float band = texture2D(field, vec2(ray.x*.64 + ray.y*.32 + .012*t, ray.z*.16)).b;
    vec3 glow = mix(vec3(.015,.07,.106), vec3(.026,.25,.27), sky);
    glow += vec3(.79,.34,.052)*depth*sun*sky*sky*(.52+band);
    return glow;
  }`;

const surface = water + `
  void main() {
    vec3 ray = normalize(p-cameraPosition);
    float d = -cameraPosition.y / max(.002,ray.y);
    vec2 uv = (cameraPosition.xz+d*ray.xz) * vec2(.015,.032);
    vec4 chop = texture2D(field, uv+vec2(.045*t,0.));
    float foam = texture2D(field, .65*uv-chop.ra*.13-.033*t).g;
    vec3 color = haze(ray);
    color += vec3(1.,.68,.22) * sun * (foam+.58*chop.b) * exp(-.016*d) * smoothstep(.02,.5,ray.y);
    gl_FragColor = vec4(color+scatter(ray,d),1.);
  }`;

const floorShader = water + `
  uniform vec2 rings, spires;
  void main() {
    vec3 v = p-cameraPosition;
    float d = length(v);
    vec3 ray = v/d;
    vec3 n = normalize(cross(dFdx(p),dFdy(p)));
    float rim = pow(1.-clamp(dot(n,-ray),0.,1.),3.);
    vec2 uv = p.xz + p.y*vec2(.51,-.22);
    vec4 silt = texture2D(field,.021*uv);
    vec4 grit = texture2D(field,.17*uv);
    float seam = p.y + .078*p.x + .124*p.z + silt.a*4.6 + grit.r;
    float strata = sin(seam*2.)*.13 + sin(seam*5.1)*.056;
    float grains = .45 + .62*silt.a + grit.b*.47 + strata;
    float key = max(0.,dot(n,normalize(vec3(-.72,.64,-.39))));
    vec3 stone = mix(vec3(.055,.078,.115),vec3(.225,.52,.45),key);
    stone += vec3(.04,.18,.23)*rim + vec3(.46,.19,.09)*smoothstep(.41,.89,silt.g);
    float r = length(p.xz-rings);
    float steppe = 1.-smoothstep(134.,200.,r);
    float crest = cos(r/7.+.16*silt.r);
    float fire = steppe*(.21*smoothstep(-.3,1.,crest) + .84*smoothstep(.91,1.,crest));
    stone += vec3(1.09,.45,.095)*fire*(.5+.81*silt.b);
    float shelf = 1.-smoothstep(94.,145.,length(p.xz-spires));
    float peak = shelf*smoothstep(-184.,-133.,p.y);
    float tier = smoothstep(.83,1.,cos(.69*p.y + .28*silt.r));
    stone += vec3(.92,.44,.82)*peak*(.59+.47*tier);
    float pool = spot(p-lamps[0],axes[0]) + spot(p-lamps[1],axes[1]);
    stone += vec3(.5,.83,.94)*pool;
    vec3 color = mix(haze(ray),stone*grains,(1.-smoothstep(118.,182.,d))*exp(-.007*d));
    color += vec3(.28,1.,.8)*pulse(p)*(1.-smoothstep(148.,182.,d));
    gl_FragColor = vec4(color+scatter(ray,d),1.);
  }`;

const TILE = 96, STEPS = 32, SIDE = 5;

function surveyTile(mesh, col, row, seed) {
  const geo = mesh.geometry;
  const { position } = geo.attributes;
  for (let i = 0; i < position.count; i++) {
    const x = TILE * (col + (i % (STEPS + 1)) / STEPS);
    const y = TILE * (row + 1 - Math.floor(i / (STEPS + 1)) / STEPS);
    position.setXYZ(i, x, titanHeight(x, y, seed), -y);
  }
  position.needsUpdate = true;
  geo.computeBoundingSphere();
}

// Recycle only the row or column crossing the fog boundary. The grid stays
// locked to the survey coordinates when the vehicle moves or playback seeks.
export function createTitanSeabed(scene, uniforms) {
  for (const id of ['rings', 'spires']) {
    const { x, y } = titanSite(id);
    uniforms[id] = { value: new THREE.Vector2(x, -y) };
  }
  uniforms.sun = { value: 1 };
  const sea = new THREE.Mesh(new THREE.SphereGeometry(550, 20, 12),
    new THREE.ShaderMaterial({ uniforms, vertexShader, fragmentShader: surface, side: THREE.BackSide }));
  sea.renderOrder = 10;
  scene.add(sea);
  const material = new THREE.ShaderMaterial({ uniforms, vertexShader, fragmentShader: floorShader });
  const tiles = Array.from({ length: SIDE ** 2 }, () => {
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(TILE, TILE, STEPS, STEPS), material);
    scene.add(mesh);
    return { mesh };
  });
  const index = i => (i % SIDE + SIDE) % SIDE;
  return f => {
    sea.position.set(f.subX, -f.subDepth, -f.subY);
    const air = titanWeather(f);
    uniforms.sun.value = .2 + .8 * air.daylight * (1 - .5 * air.rain);
    const x = Math.floor(f.subX / TILE), y = Math.floor(f.subY / TILE);
    for (let i = x - 2; i <= x + 2; i++) for (let j = y - 2; j <= y + 2; j++) {
      const tile = tiles[index(i) + SIDE * index(j)];
      if (tile.x === i && tile.y === j && tile.seed === f.titanSeed) continue;
      surveyTile(tile.mesh, i, j, f.titanSeed);
      Object.assign(tile, { x: i, y: j, seed: f.titanSeed });
    }
  };
}
