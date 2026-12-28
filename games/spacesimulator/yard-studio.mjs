import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { PITCH } from './yard-blueprint.mjs';

// A stationary sky behind the open bay. World directions keep the dawn at the
// same bearing when orbiting, even for a ship far from the grid origin.
export function starDome() {
  const dome = new THREE.Mesh(new THREE.SphereGeometry(1900, 48, 24),
    new THREE.ShaderMaterial({
      side: THREE.BackSide, depthWrite: false,
      vertexShader: `
        varying vec3 bearing;
        void main() {
          bearing = position;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
        }`,
      fragmentShader: `
        varying vec3 bearing;
        void main() {
          vec3 ray = normalize(bearing);
          float haze = exp(-abs(ray.y + .18) * 4.5);
          float dawn = pow(max(0.,dot(ray,normalize(vec3(-.45,-.08,.9)))),9.);
          vec3 sky = vec3(.002,.005,.014) + vec3(.004,.010,.023) * haze;
          sky += vec3(.007,.027,.048) * dawn * haze;
          gl_FragColor = vec4(sky,1.);
          #include <colorspace_fragment>
        }`,
    }));
  const random = rng(5371);
  const points = [], colors = [];
  for (let i = 0; i < 15600; i++) {
    const y = random() * 2 - 1, azimuth = random() * 2 * Math.PI;
    const radius = Math.sqrt(1 - y * y);
    points.push(radius * Math.cos(azimuth), y, radius * Math.sin(azimuth));
    const light = .05 + .8 * random() ** 6;
    colors.push(light * (.5 + .5 * random()), light * .84, light);
  }
  const stars = new THREE.BufferGeometry();
  stars.setAttribute('position', new THREE.Float32BufferAttribute(points, 3));
  stars.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  const field = new THREE.Points(stars, new THREE.PointsMaterial({
    vertexColors: true, size: 1.25, sizeAttenuation: false, depthWrite: false,
  }));
  field.scale.setScalar(1800);
  field.renderOrder = -1;
  dome.renderOrder = -2;
  dome.add(field);
  return dome;
}

// Analytic grid keeps each line a pixel wide at grazing angles.
function serviceDeck() {
  const material = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false,
    uniforms: {
      radius: { value: 0 },
      pitch: { value: PITCH },
      footprint: { value: new THREE.Vector2() },
    },
    vertexShader: `
      varying vec2 metres;
      uniform float radius;
      void main() {
        metres = position.xy * (radius * 6.4);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
      }`,
    fragmentShader: `
      varying vec2 metres;
      uniform float radius, pitch;
      uniform vec2 footprint;
      float grid(vec2 uv) {
        vec2 width = fwidth(uv);
        vec2 edge = abs(fract(uv+.5)-.5)/width;
        vec2 strength = (1.-smoothstep(vec2(.05),vec2(.9),edge)) *
                        (1.-smoothstep(vec2(.08),vec2(.36),width));
        return max(strength.x,strength.y);
      }
      void main() {
        float r = length(metres) / radius;
        vec2 p = metres / pitch;
        float shadow = exp(-dot(metres/footprint,metres/footprint));
        float ring = 1.-smoothstep(.0,1.25,abs(r-1.) / max(.0001,fwidth(r)));
        float ticks = step(.83,fract(atan(metres.y,metres.x)*20.37));
        float marks = .16*grid(p) + .23*grid(p/4.) + ring*(.5+.48*ticks);
        vec3 base = mix(vec3(.018,.051,.088),vec3(.004,.011,.024),smoothstep(.35,1.9,r));
        vec3 color = (base + marks*vec3(.048,.099,.17)) * (1.-.91*shadow);
        gl_FragColor = vec4(color, 1.-smoothstep(.93,2.72,r));
        #include <colorspace_fragment>
      }`,
  });
  const plane = new THREE.Mesh(new THREE.PlaneGeometry(1,1), material);
  plane.rotation.x = -Math.PI / 2;
  plane.renderOrder = -1;
  return plane;
}

/** Hangar lighting and a scalable assembly deck. */
export function createStudio(scene) {
  const dome = starDome(), floor = serviceDeck();
  scene.add(dome, floor, new THREE.HemisphereLight(0xc9e0ff, 0x7288af, 1.1));
  function sun(tint, power, x,y,z) {
    const light = new THREE.DirectionalLight(tint, power);
    light.position.set(x,y,z);
    scene.add(light);
  }
  sun(0xffebd5, 2.6, 4,7,-3);
  sun(0x8edfff, 3.1, -3,2,6);
  sun(0xffb270, 1.25, 1,-1,4);
  return {
    fit(box) {
      const size = box.getSize(new THREE.Vector3());
      const radius = Math.max(2, .62 * Math.hypot(size.x, size.z), size.y * .64);
      box.getCenter(floor.position);
      floor.position.y = box.min.y - Math.max(1, radius * .17);
      floor.scale.setScalar(radius * 6.4);
      floor.material.uniforms.radius.value = radius;
      floor.material.uniforms.footprint.value.set(size.x * .42, size.z * .42);
    },
    update(camera) {
      dome.position.copy(camera.position);
    },
  };
}
