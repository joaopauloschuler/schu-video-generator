import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { TITAN_SEED } from './titan-world.mjs';

export function starryNight(scene) {
  const pos = [], colors = [], random = rng(TITAN_SEED + 31);
  for (let i = 0; i < 4300; i++) {
    const bearing = 2*Math.PI*random(), y = random();
    const r = Math.sqrt(1-y*y), power = .028 + .89 * random()**5;
    pos.push(r*Math.sin(bearing), y, r*Math.cos(bearing));
    colors.push(.8*power,.92*power,power);
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos,3));
  geo.setAttribute('color', new THREE.Float32BufferAttribute(colors,3));
  const points = new THREE.Points(geo, new THREE.PointsMaterial({ size: 1.21, color: 0xffffff,
    vertexColors: true, depthWrite: false, sizeAttenuation: false, fog: false }));
  points.scale.setScalar(51000);
  points.renderOrder = -10;
  scene.add(points);
  return (pose, air, camera) => {
    points.visible = pose.breakout > 0;
    points.material.color.setScalar(.68 - .5 * air.daylight);
    points.position.copy(camera.position);
  };
}

// A single draw of soft sunlit puffs crossing the chase path. Rotate and
// light the texture in each puff's frame. Fade it before its cell wraps.
export function vapor(scene, uniforms) {
  const geometry = new THREE.InstancedBufferGeometry().copy(new THREE.PlaneGeometry(2,2));
  const random = rng(TITAN_SEED + 53);
  geometry.instanceCount = 118;
  const cells = Float32Array.from({ length: geometry.instanceCount*4 }, random);
  geometry.setAttribute('cell', new THREE.InstancedBufferAttribute(cells,4));
  const mist = new THREE.Mesh(geometry, new THREE.ShaderMaterial({
    uniforms, transparent: true, depthWrite: false,
    vertexShader: `
      attribute vec4 cell;
      uniform vec2 drift;
      uniform vec3 lightDir;
      varying vec2 offset, patchUV;
      varying float strength, back;
      void main() {
        vec2 delta = 4600.*(fract(cell.xz-drift/4600.)-.5);
        float deck = 2080. + 2490.*cell.y;
        vec3 p = vec3(delta.x,deck-cameraPosition.y,delta.y);
        vec3 eye = mat3(viewMatrix)*p;
        float size = mix(145.,630.,cell.w);
        eye.xy += position.xy * vec2(size,.68*size);
        offset = position.xy;
        patchUV = .32*offset+cell.xy;
        float dist = length(p);
        back = pow(max(0.,dot(normalize(p),lightDir)),4.);
        strength = smoothstep(.18*size,.84*size,-eye.z) * (1.-smoothstep(1280.,2260.,dist));
        gl_Position = projectionMatrix * vec4(eye,1.);
      }`,
    fragmentShader: `
      uniform sampler2D field;
      uniform float t, day, storm;
      varying vec2 offset, patchUV;
      varying float strength, back;
      void main() {
        vec4 n = texture2D(field,patchUV);
        vec4 folds = texture2D(field,3.8*patchUV+.09*n.ar+t*.00053);
        float wisp = .52*n.g + .22*n.b + .21*n.r + .27*folds.g;
        float body = strength*smoothstep(.03,.61,wisp-.77*dot(offset,offset));
        float rim = (1.-smoothstep(.18,.46,body))*back;
        vec3 shade = mix(vec3(.09,.03,.044),vec3(.99,.52,.153),
                         smoothstep(.01,.93,.46+.5*offset.y+.4*(n.g-.5)));
        vec3 light = shade + vec3(1.,.61,.26)*(.76*rim+.29*folds.g);
        light *= day*(1.-.7*storm);
        light += vec3(.022,.016,.047);
        gl_FragColor = vec4(light, .57*body);
        #include <colorspace_fragment>
      }`,
  }));
  mist.frustumCulled = false;
  mist.renderOrder = 3;
  scene.add(mist);
  return f => { mist.visible = f.altitude < 6850; };
}

export function spray(scene, uniforms) {
  const random = rng(TITAN_SEED + 22);
  const geo = new THREE.BufferGeometry();
  const drops = Float32Array.from({ length: 370*3 }, random);
  geo.setAttribute('position', new THREE.BufferAttribute(drops,3));
  const foam = new THREE.Points(geo, new THREE.ShaderMaterial({
    uniforms, transparent: true, depthWrite: false,
    vertexShader: `
      uniform float wake, t, reverse;
      uniform vec3 craft;
      uniform vec2 heading;
      varying float amount;
      void main() {
        float age = fract(position.x + t*(.37+.26*position.y));
        float side = sign(position.z-.5);
        float distance = abs(position.z-.5);
        float speed = wake*age;
        float x = side*(1.7 + .58*position.y + speed*(1.6+3.4*distance));
        float z = reverse*(position.y*4.-2. + speed*6.);
        vec3 p = vec3(craft.x, .06 + speed*(1.-age)*9.*distance, craft.z);
        p.xz += vec2(x*heading.y-z*heading.x,x*heading.x+z*heading.y);
        vec4 eye = viewMatrix*vec4(p,1.);
        gl_Position = projectionMatrix*eye;
        gl_PointSize = clamp((8.+position.y*49.)/-eye.z,1.,6.);
        amount = .78*wake*(1.-age);
      }`,
    fragmentShader: `
      varying float amount;
      void main() {
        gl_FragColor = vec4(.83,.94,1.,amount*(1.-smoothstep(.2,.5,length(gl_PointCoord-.5))));
      }`,
  }));
  foam.frustumCulled = false;
  foam.renderOrder = 7;
  scene.add(foam);
  return () => { foam.visible = uniforms.wake.value > .02; };
}
