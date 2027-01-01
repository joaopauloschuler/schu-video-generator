import * as THREE from 'three';
import { noiseTile } from 'vidgen/space-clouds';
import { rng } from 'vidgen/music-time';
import { TITAN_SEED } from './titan-world.mjs';
import { starryNight, vapor } from './titan-vapor.mjs';

export const atmosphere = `
  uniform sampler2D field;
  uniform float t, day, storm, cloud, high;
  uniform vec3 lightDir, horizon;
  uniform vec2 drift;

  vec3 sunlight(vec3 ray) {
    float angle = length(ray - lightDir);
    float disc = 1. - smoothstep(.016, .020, angle);
    return vec3(1.,.72,.35) * day * (1.-.8*storm) *
      (.45*exp(-4.2*angle) + .67*exp(-15.*angle) + 2.3*exp(-54.*angle) + 3.*disc);
  }

  vec3 sky(vec3 ray) {
    float elev = max(ray.y, 0.);
    vec3 zenith = mix(vec3(.004,.006,.034), vec3(.32,.048,.019), day);
    zenith = mix(zenith, vec3(.008,.015,.057), .59*storm);
    vec3 winter = mix(vec3(.002,.003,.022), vec3(.012,.083,.167), day);
    winter *= .1 + .9 * exp(-4.8*elev);
    float cover = exp(-elev * (4.8 + 14.*high));
    return mix(mix(zenith, winter, high), horizon, cover) + sunlight(ray);
  }

  vec3 bank(vec3 ray, vec2 uv, float lit) {
    vec4 lump = texture2D(field, uv);
    vec4 veil = texture2D(field, 3.2*uv + .083*lump.ar + t*.00031);
    vec4 edge = texture2D(field, uv + .018*lightDir.xz);
    float body = dot(lump.grb, vec3(.52,.61,.18)) + .29*veil.g + .13*veil.b;
    float relief = clamp(.51 + 1.4*(lump.g-edge.g) + 1.1*(lump.r-edge.r)
                         + .54*(veil.g-.5) + .9*(body-.82), 0., 1.);
    float forward = pow(max(0.,dot(ray,lightDir)), 6.);
    vec3 shadow = mix(vec3(.097,.024,.021), vec3(.115,.05,.077), lit);
    vec3 glow = mix(vec3(1.09,.39,.066), vec3(1.,.63,.32), lit);
    vec3 glowEdge = vec3(.92,.44,.13) * forward * (.34 + .8*relief);
    vec3 color = mix(shadow, glow, relief*relief) + glowEdge;
    color = mix(color, vec3(.044,.045,.089) + .23*color, storm*.81);
    return mix(vec3(.01,.014,.046) + .12*color, color, day);
  }

  vec3 cloudLayer(vec3 d) {
    vec2 p = d.xz + d.y*vec2(.55,-.83);
    vec2 farUV = (drift+cameraPosition.y*vec2(-.3,.57)) / 3900. + p*.29;
    vec2 nearUV = (drift+cameraPosition.y*vec2(.49,-.7)) / 970. + p*.21;
    vec3 billows = bank(d,farUV,.28);
    vec4 strands = texture2D(field,nearUV+.024*t*.1);
    float scatter = .34 + .61*strands.g + .35*strands.a;
    vec3 haze = mix(horizon*.62,billows*scatter,.75);
    return haze + sunlight(d)*.78;
  }`;

// Light the rolling edge of each bank from a second sample toward the sun.
// The distant deck follows a curved horizon, the near banks cross the eye.
const skyShader = atmosphere + `
  varying vec3 direction;
  void main() {
    vec3 d = normalize(direction);
    float above = max(d.y,0.);
    vec3 tint = sky(d);
    float distanceScale = .085 + abs(cameraPosition.y-mix(2050.,4570.,high))*.000093;
    vec2 deck = drift/8600. + d.xz*distanceScale/sqrt(.008+d.y*d.y);
    vec3 sheet = bank(d, deck, high);
    float shelf = smoothstep(.004, .18, mix(d.y,-d.y,high));
    tint = mix(tint, sheet + sunlight(d)*.45, shelf*(.78+.22*high));

    if (cloud > 0.) tint = mix(tint, cloudLayer(d), cloud);
    // Leave the actual globe and its ring shadows behind the thin upper haze.
    float clear = high * smoothstep(.004,.19,above);
    float alpha = 1. - .94*clear;
    gl_FragColor = vec4(tint / max(alpha*alpha,.05),alpha);
    #include <colorspace_fragment>
  }`;

function showers(scene) {
  const random = rng(TITAN_SEED + 7);
  const position = [];
  for (let i = 0; i < 870; i++) {
    const x = random(), y = random(), z = random();
    position.push(x, y, z, x, y, z);
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(position, 3));
  const uniforms = { drift3: { value: new THREE.Vector3() }, trail: { value: new THREE.Vector3() }, rain: { value: 0 } };
  const rain = new THREE.LineSegments(geo, new THREE.ShaderMaterial({
    uniforms, transparent: true, depthWrite: false,
    vertexShader: `
      varying float strength;
      uniform vec3 drift3, trail;
      uniform float rain;
      void main() {
        vec3 p = (fract(position+drift3/54.)-.5)*54.;
        float tail = mod(float(gl_VertexID), 2.);
        strength = rain * (.47-.41*tail) * (1.-smoothstep(15.,26.,length(p))) * smoothstep(1.,4.,length(p));
        gl_Position = projectionMatrix * vec4(mat3(viewMatrix)*(p+tail*trail),1.);
      }`,
    fragmentShader: `
      varying float strength;
      void main() { gl_FragColor = vec4(.96,.91,.85,strength); }`,
  }));
  rain.frustumCulled = false;
  rain.renderOrder = 9;
  scene.add(rain);
  return (f, air, camera) => {
    rain.visible = air.rain > .01;
    uniforms.rain.value = air.rain;
    uniforms.drift3.value.set(-air.cloudX, -camera.position.y - 12*f.titanTime, air.cloudY);
    uniforms.trail.value.set(13-f.vx, -12-f.climb, 2.5+f.vy).multiplyScalar(.023);
  };
}

export function createTitanSky(scene, saturn) {
  const { data, size } = noiseTile();
  const field = new THREE.DataTexture(data, size, size);
  field.magFilter = THREE.LinearFilter;
  field.minFilter = THREE.LinearMipmapLinearFilter;
  field.generateMipmaps = true;
  field.wrapS = field.wrapT = THREE.RepeatWrapping;
  field.needsUpdate = true;
  const sun = new THREE.DirectionalLight(0xffe6c6);
  const bounce = new THREE.HemisphereLight(0xffe0bb, 0xae7798);
  const rim = new THREE.DirectionalLight(0x87ceff, 2.1);
  rim.position.set(-.86, .52, .43);
  const uniforms = {
    field: { value: field }, t: { value: 0 }, cloud: { value: 0 }, storm: { value: 0 },
    high: { value: 0 }, day: { value: 0 }, lightDir: { value: sun.position },
    drift: { value: new THREE.Vector2() }, horizon: { value: new THREE.Color() },
  };
  const dome = new THREE.Mesh(new THREE.SphereGeometry(17300, 32, 24), new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, transparent: true, uniforms, fragmentShader: skyShader,
    vertexShader: `
      varying vec3 direction;
      void main() {
        direction = position;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
      }`,
  }));
  dome.renderOrder = 2;
  scene.add(dome, sun, bounce, rim);
  scene.fog = new THREE.FogExp2();
  const rain = showers(scene), stars = starryNight(scene), mist = vapor(scene, uniforms);
  function update(f, air, camera, pose) {
    const { daylight, phase, cloud, sun: elevation } = air;
    const storm = air.storm * (1 - pose.breakout);
    uniforms.t.value = f.titanTime;
    uniforms.drift.value.set(air.cloudX, -air.cloudY);
    uniforms.high.value = pose.breakout;
    uniforms.day.value = daylight;
    uniforms.cloud.value = cloud;
    uniforms.storm.value = storm;
    const tint = uniforms.horizon.value;
    tint.setHex(0x394467).lerp(new THREE.Color(0xffae51), daylight)
      .lerp(new THREE.Color(0x8e473a), 1 - Math.abs(elevation))
      .lerp(new THREE.Color(0x534559), .67 * storm);
    scene.fog.color.copy(tint);
    scene.fog.density = .000135 + .00019 * storm + .0021 * cloud;
    sun.position.set(-.63 * Math.sin(phase), .202 * elevation, -1).normalize();
    sun.intensity = daylight * (4.6 - 2.2 * storm);
    bounce.intensity = .67 + 1.31 * daylight;
    dome.position.copy(camera.position);
    if (pose.breakout > 0) {
      if (saturn.object.parent !== scene) scene.add(saturn.object);
      saturn.object.visible = true;
      saturn.object.rotation.set(.65, 0, -.26, 'ZXY');
      saturn.object.position.set(-2990, 9320, -34300).add(camera.position);
      saturn.object.scale.setScalar(5030);
      saturn.setSun([.91, .54, .71]);
      saturn.spinner.rotation.y = 1.2 + .0013 * f.titanTime;
    } else if (saturn.object.parent === scene) saturn.object.visible = false;
    rain(f, air, camera);
    stars(pose, air, camera);
    mist(f);
  }
  return { uniforms, update, dome };
}
