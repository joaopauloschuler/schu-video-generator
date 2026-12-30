import * as THREE from 'three';
import { journey } from 'vidgen/journey';
import { rng, smoothstep } from 'vidgen/music-time';
import { lampTexture } from 'vidgen/space-fittings';
import { createSurveyROV } from 'vidgen/space-rov';
import { cavern, marineSnow, waterOptics } from 'vidgen/space-water';
import { createSeaCity } from 'vidgen/space-sea-city';
import { shore } from './shore.js';

let trip, land, dive, camera, renderer;

export async function load(ctx) {
  const response = await fetch('trip.json');
  if (!response.ok) throw new Error('Place a Glass Lake recording named trip.json beside crossing.js');
  trip = journey(await response.json());
  renderer = new THREE.WebGLRenderer({canvas: ctx.canvas, antialias: true});
  renderer.setSize(ctx.width, ctx.height, false);
  camera = new THREE.PerspectiveCamera(44, ctx.width / ctx.height, .08, 2400);
  const glow = lampTexture();
  const rov = createSurveyROV({glow, serial: 'L-02'});
  const optics = waterOptics(rov.lamps, rov.axes);
  land = shore(renderer, glow, optics.uniforms.field);
  dive = underwater(glow, rov, optics, ctx.height);
}

export function frame(t, ctx) {
  const p = trip.at(t * (trip.duration / ctx.end));
  const chase = ctx.data.camera === 'chase';
  const cut = trip.frames.findLastIndex(f => f.cut && f.time <= p.time);
  const elapsed = p.time - (trip.frames[cut]?.time ?? 0);
  const scene = p.dive ? dive(p, camera, chase)
    : land(p, camera, chase, elapsed, trip.frames[cut - 1]?.mode === 'sub');
  camera.updateProjectionMatrix();
  renderer.render(scene, camera);
}

function underwater(glow, rov, optics, pixels) {
  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x032a4c, .023);
  const {uniforms} = optics;
  uniforms.ice = {value: 0};
  uniforms.survey = {value: 0};
  cavern(scene, uniforms);
  marineSnow(scene, uniforms, rng(1905));
  const sun = new THREE.DirectionalLight(0xb2f8ff, 2.5);
  sun.position.set(-.48, 1, .27);
  const rim = new THREE.DirectionalLight(0x52fcff, 3.7);
  rim.position.set(.34, .14, -1);
  const torch = new THREE.PointLight(0xffac53, 0, 24, 1.35);
  torch.position.set(0, -27, -13);
  scene.add(rov.object, sun, rim, torch, new THREE.HemisphereLight(0x74e3ff, 0x9774fa, 1.2));
  const districts = new Map();
  return (p, camera, chase) => {
    const {dive, x, y, z, yaw, greeting} = p;
    const {seconds, districtCount} = dive;
    if (!districts.has(districtCount)) {
      const group = new THREE.Group();
      scene.add(group);
      const update = createSeaCity(THREE, group, {world: 'mars', districtCount, overhang: false}, glow);
      districts.set(districtCount, {group, update});
    }
    for (const [n, city] of districts) city.group.visible = n === districtCount;
    districts.get(districtCount).update(dive, greeting, seconds, greeting ? 0xffad55 : 0x4dffff);
    torch.intensity = greeting ? 55 + 12 * Math.sin(3 * seconds) : 5;
    rov.update(seconds, p);
    const reveal = smoothstep(.1, 4.8, seconds);
    const approach = smoothstep(4.2, 8.5, seconds);
    const angle = yaw + (chase ? 0 : -.86 + 1.12 * reveal + .15 * approach);
    const distance = chase ? 4.6 : 4.38 + .83 * reveal - 1.27 * approach;
    const lift = chase ? .92 : 1.37 - .28 * reveal - .78 * approach;
    camera.position.set(x + distance * Math.sin(angle), y + lift, z + distance * Math.cos(angle));
    const ahead = chase ? 2 : 1.36 + 1.05 * reveal;
    camera.lookAt(x - ahead * Math.sin(yaw), y - .38 + 1.27 * reveal, z - ahead * Math.cos(yaw));
    camera.fov = 51 - 2 * reveal;
    uniforms.ice.value = Number(p.frozen);
    optics.update({elapsed: seconds}, pixels / (2 * Math.tan(camera.fov * Math.PI / 360)));
    return scene;
  };
}
