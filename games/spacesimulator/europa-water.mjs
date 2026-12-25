import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { noiseTile } from 'vidgen/space-clouds';
import { CHIMNEYS } from './europa-ocean.mjs';
import { bathymetry } from './europa-bathymetry.mjs';

export const lighting = `
  uniform vec3 lamps[2], axes[2];
  uniform vec4 ping;
  float spot(vec3 delta, vec3 axis) {
    float z = dot(delta, axis);
    vec3 miss = delta - z * axis;
    float width = 0.13 + 0.175 * max(0., z);
    return exp(-dot(miss, miss) / (width * width)) * smoothstep(0., 0.3, z) / (1. + 0.0026*z*z);
  }
  float pulse(vec3 p) {
    return 1. - smoothstep(0., 1.35, abs(length(p - ping.xyz) - ping.w));
  }
`;

export const shaft = `
  // Minimize the distance between the eye ray and the beam axis, divided
  // by cone width. Stop the scattered light at the first piece of rock.
  float shaft(vec3 ray, float reach, vec3 source, vec3 axis) {
    vec3 q = source - cameraPosition;
    float u = dot(ray, q), b = dot(ray, axis);
    vec3 offset = q - u*ray, slope = axis - b*ray;
    float a = dot(offset, offset), c = dot(offset, slope);
    float z = clamp((a - 0.55*c) / max(0.0001, 0.55*dot(slope,slope) - c), 0., 46.);
    float t = u + b*z;
    float r = 0.11 + 0.18*z;
    vec3 miss = (offset + z*slope) / r;
    float light = exp(-1.6*dot(miss,miss));
    float path = smoothstep(-r,r,reach-t) * smoothstep(0.,r,t);
    return path * light * (1.-smoothstep(20.,46.,z)) / (1. + 0.086*z);
  }
`;

const rockFragment = lighting + shaft + `
  uniform sampler2D field;
  uniform float sampling;
  varying vec3 p;
  varying vec2 ground;

  void main() {
    vec3 look = p - cameraPosition;
    float d = length(look);
    vec3 ray = look/d;
    vec3 n = normalize(cross(dFdx(p), dFdy(p)));
    float tunnel = 1.-step(0.5,abs(ground.x-1.));
    float ice = 1.-step(0.5,abs(ground.x-2.));
    float smoker = step(2.5,ground.x);
    vec2 uv = p.xy + p.z * vec2(-0.74,0.51);
    vec4 stone = texture2D(field, uv * 0.061);
    vec4 grit = texture2D(field, uv * 0.41);
    float fold = p.y + p.x*0.26 + p.z*0.19 + stone.a * 2.4 + grit.g*0.28;
    float bed = sin(5.2*fold) * 0.12 + sin(15.9*fold) * 0.06;
    float grains = 0.52 + stone.r*0.40 + (grit.b-0.47)*0.43 + bed;
    float rim = pow(1.-clamp(dot(n,-ray),0.,1.),3.);
    float key = max(0.,dot(n,normalize(vec3(-0.54,0.73,0.41))));
    float edge = smoothstep(0.48,0.94,stone.g*grit.b);
    vec3 slate = mix(vec3(0.045,0.082,0.145),vec3(0.12,0.32,0.39),key);
    vec3 color = slate * (0.50 + 0.78*stone.g + 0.36*rim);
    color += vec3(0.04,0.16,0.17) * edge;
    color *= 1. - tunnel*0.33;
    color += tunnel * vec3(0.02,0.31,0.33) * pow(max(0.,1.-abs(stone.r-0.54)*30.),2.) * stone.g;
    color *= grains;
    if (ice > 0.5) {
      float cracks = smoothstep(0.6,1.,1.-abs(stone.a+0.12*grit.g-0.48)*7.);
      float bore = exp(-length(p.xz)*0.27);
      color = vec3(0.18,0.65,0.81) * (0.12+stone.g*0.65+0.19*key+0.21*grit.b+cracks*0.43);
      color += vec3(0.23,0.71,0.73) * bore;
    }

    float hot = ground.y * (0.4+stone.b) + 0.23*grit.g;
    float ember = smoothstep(0.61,1.33,hot) + ground.y*0.12;
    color += smoker * vec3(0.97,0.17+ember*0.22,0.02)*ember;
    float scatter = 0., pool = 0.;
    for (int i=0; i<2; i++) {
      scatter += shaft(ray,d,lamps[i],axes[i]);
      float diffuse = max(0.,-dot(n,axes[i]));
      pool += spot(p-lamps[i],axes[i])*(0.5+diffuse*0.72);
    }
    color += vec3(0.65,0.90,1.)*pool*grains*(1.-0.64*smoker);
    color += vec3(0.06,0.13,0.14)*grains*exp(-d*0.095);
    float sky = clamp(0.28 + ray.y*0.83 + cameraPosition.y*0.002,0.,1.);
    float rays = texture2D(field, vec2(ray.x+ray.z*0.56+0.27*ray.y,0.045*ray.y)).g;
    vec3 haze = mix(vec3(0.003,0.029,0.074),vec3(0.023,0.344,0.46), sky*(0.72+0.58*rays));
    color = mix(haze,color,exp(-d*0.026));
    color += vec3(0.15,0.66,0.85)*scatter*(1.-0.74*sampling);
    color += vec3(0.24,0.94,0.73)*pulse(p);
    gl_FragColor = vec4(color,1.);
  }
`;

function rock(scene, uniforms) {
  const mesh = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.ShaderMaterial({
    uniforms, side: THREE.DoubleSide, fragmentShader: rockFragment,
    vertexShader: `
      attribute vec2 surface;
      varying vec3 p;
      varying vec2 ground;
      void main() {
        p = position;
        ground = surface;
        gl_Position = projectionMatrix * viewMatrix * vec4(p,1.);
      }
    `,
  }));
  scene.add(mesh);
  let seed;
  return f => {
    if (seed === f.subSeed) return;
    seed = f.subSeed;
    const { positions, indices, surface } = bathymetry(seed);
    mesh.geometry.dispose();
    mesh.geometry = new THREE.BufferGeometry();
    mesh.geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    mesh.geometry.setAttribute('surface', new THREE.Float32BufferAttribute(surface, 2));
    mesh.geometry.setIndex(indices);
  };
}

function particles(scene, positions, uniforms, vertex, fragment, additive) {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  const points = new THREE.Points(geometry, new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, uniforms,
    blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
    vertexShader: vertex, fragmentShader: fragment,
  }));
  points.frustumCulled = false;
  scene.add(points);
}

// Integrate the oscillating currents at each mote's resting place. Wrap
// the volume around the camera so the same flecks survive a recorder seek.
export function marineSnow(scene, uniforms, random) {
  const positions = Array.from({ length: 5100 * 3 }, () => random() * 42);
  particles(scene, positions, uniforms, lighting + `
    uniform float t, focal;
    varying vec4 tint;
    void main() {
      vec3 p = position;
      float phase = t*0.6 - p.y/14.;
      p += vec3(-2.17*cos(phase-p.z/8.),-0.8*sin(phase-p.z/7.),-1.5*sin(phase-p.x/10.));
      p = cameraPosition + mod(p-cameraPosition+21.,42.) - 21.;
      vec4 q = viewMatrix * vec4(p,1.);
      float d = length(q.xyz);
      float lit = spot(p-lamps[0],axes[0])+spot(p-lamps[1],axes[1]);
      float sparkle = fract(position.x*37.);
      float opacity = smoothstep(0.6,3.,d) * (1.-smoothstep(11.,21.,d));
      tint = vec4(0.57+lit,0.9,1.,opacity*(0.12+0.63*sparkle+lit*1.8+pulse(p)));
      gl_Position = projectionMatrix*q;
      gl_PointSize = clamp(focal*(0.04+0.066*sparkle+0.036*lit)/d,1.5,14.);
    }
  `, `
    varying vec4 tint;
    void main() {
      float a = max(0.,1.-2.*length(gl_PointCoord-0.5));
      gl_FragColor = vec4(tint.rgb,tint.a*a*a);
    }
  `, true);
}

function smokers(scene, uniforms, random) {
  const vents = CHIMNEYS.map(({ x, y, depth }) => new THREE.Vector3(x, -depth, -y));
  const positions = [];
  for (let i = 0; i < vents.length; i++) for (let k = 0; k < 72; k++) positions.push(i, k / 72, random());
  particles(scene, positions, { ...uniforms, vents: { value: vents } }, `
    uniform vec3 vents[${vents.length}];
    uniform float t, focal, sampling;
    varying vec4 tint;
    varying vec2 billow;
    void main() {
      float seed = position.z;
      float age = fract(position.y + t*(0.081 + 0.02*seed));
      float a = seed*62. + age*4.;
      float r = (0.28+age*3.1)*sqrt(seed);
      vec3 p = vents[int(position.x)] + vec3(r*cos(a)+age*2.7, age*23., r*sin(a)+sin(age*8.)*age);
      vec4 q = viewMatrix * vec4(p,1.);
      gl_Position = projectionMatrix*q;
      gl_PointSize = clamp(focal*(1.1 + age*7.5) / max(0.5,-q.z), 1., 190.);
      billow = vec2(seed, -t*0.024+position.y);
      float glow = exp(-age*8.);
      float alpha = (1.-age) * exp(q.z*0.032) * smoothstep(0.,2.,-q.z);
      if (position.x < 0.5) alpha *= 1.-0.89*sampling;
      tint = vec4(mix(vec3(0.05,0.18,0.23),vec3(1.35,0.62,0.22),glow),alpha);
    }
  `, `
    varying vec4 tint;
    varying vec2 billow;
    uniform sampler2D field;
    void main() {
      float radius = 2.*length(gl_PointCoord-0.5);
      float density = texture2D(field,billow+gl_PointCoord*0.23).g;
      gl_FragColor = vec4(tint.rgb, tint.a*density*(1.-smoothstep(0.2,1.,radius))*0.84);
    }
  `, false);
}

/** Common optical field and time-varying inputs for the two sonar views. */
export function waterOptics(lamps, axes) {
  const { size, data } = noiseTile();
  const field = new THREE.DataTexture(data, size, size);
  field.wrapS = field.wrapT = THREE.RepeatWrapping;
  field.magFilter = THREE.LinearFilter;
  field.minFilter = THREE.LinearMipmapLinearFilter;
  field.generateMipmaps = field.needsUpdate = true;
  const ping = new THREE.Vector4();
  const uniforms = { field: { value: field }, lamps: { value: lamps }, axes: { value: axes },
    ping: { value: ping }, t: { value: 0 }, focal: { value: 0 }, sampling: { value: 0 } };
  return { uniforms, update(f, focal, wave) {
    uniforms.t.value = f.elapsed;
    uniforms.focal.value = focal;
    uniforms.sampling.value = +(f.stage === 'subArm');
    if (wave) ping.set(wave.x, -wave.depth, -wave.y, wave.radius);
    else ping.w = -10;
  } };
}

/** Rock, suspended sediment and thermal plumes share the ROV's lamp and pulse coordinates. */
export function createWater(scene, lamps, axes) {
  const { uniforms, update } = waterOptics(lamps, axes);
  const relief = rock(scene, uniforms);
  const random = rng(2417);
  smokers(scene, uniforms, random);
  marineSnow(scene, uniforms, random);
  return (f, focal, wave) => {
    relief(f);
    update(f, focal, wave);
  };
}
