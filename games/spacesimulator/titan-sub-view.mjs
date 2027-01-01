import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { createDiveROV } from './europa-rov.mjs';
import { frameSub, lampTexture, wavefront } from './europa-sub-view.mjs';
import { marineSnow, waterOptics } from './europa-water.mjs';
import { createTitanSeabed } from './titan-seabed.mjs';
import { createTitanSonar } from './titan-sonar.mjs';
import { titanSubCamera } from './titan-sub-camera.mjs';
import { titanPulse } from './titan-sub.mjs';

function floatplane(scene, glow) {
  const floats = new THREE.Group();
  scene.add(floats);
  for (const side of [-1, 1]) {
    const skid = new THREE.Mesh(new THREE.SphereGeometry(1, 24, 16),
      new THREE.MeshStandardMaterial({ color: 0x324563, metalness: 0.4 }));
    skid.scale.set(.55, .81, 3.8);
    skid.position.set(side * 1.65, 0, 0);
    floats.add(skid);
  }
  const hatch = new THREE.Mesh(new THREE.CylinderGeometry(1.1, 1, .9, 28),
    new THREE.MeshStandardMaterial({ color: 0xdc7709 }));
  const rim = new THREE.Mesh(new THREE.TorusGeometry(.92, .068, 8, 40),
    new THREE.MeshBasicMaterial({ color: 0x6fffdb }));
  rim.rotation.x = Math.PI / 2;
  rim.position.y = -.48;
  const beacon = new THREE.Sprite(new THREE.SpriteMaterial({ map: glow, color: 0x3cfff7,
    blending: THREE.AdditiveBlending, transparent: true, depthWrite: false }));
  beacon.position.y = -.59;
  floats.add(hatch, rim, beacon);
  return f => {
    floats.position.set(f.anchorX, .07 * Math.cos(2.4 * f.elapsed), -f.anchorY);
    floats.rotation.y = -THREE.MathUtils.degToRad(f.heading);
    beacon.scale.setScalar(5 + .93 * Math.sin(4 * f.elapsed));
  };
}

/** The live dive and recorder share one rolling patch of the Kraken Mare survey. */
export function createTitanSubView(renderer, orbitCanvas) {
  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x134140, .012);
  const camera = new THREE.PerspectiveCamera(60, 1, .04, 750);
  const key = new THREE.DirectionalLight(0xffdfaa, 3.6);
  key.position.set(.5, .76, .58);
  const rim = new THREE.DirectionalLight(0x66fffc, 3.25);
  rim.position.set(-.65, .42, -.82);
  scene.add(key, rim, new THREE.HemisphereLight(0xffedcd, 0x4d83a4, 1.6));
  const chart = createTitanSonar(orbitCanvas);
  const glow = lampTexture();
  const rov = createDiveROV(scene, glow, 'T–01');
  const optics = waterOptics(rov.lamps, rov.axes);
  const seabed = createTitanSeabed(scene, optics.uniforms);
  marineSnow(scene, optics.uniforms, rng(1379));
  const boat = floatplane(scene, glow), pulse = wavefront(scene);
  return (f, view, width, height) => {
    renderer.shadowMap.enabled = false;
    const pose = titanSubCamera(f, view, width, height);
    frameSub(camera, pose, width, height);
    const wave = titanPulse(f);
    rov.update(f, pose);
    optics.update(f, pose.focal * renderer.getPixelRatio(), wave);
    seabed(f);
    pulse(wave);
    boat(f);
    rigEnvironment(renderer, scene);
    renderer.render(scene, camera);
    chart(f, view, wave);
  };
}
