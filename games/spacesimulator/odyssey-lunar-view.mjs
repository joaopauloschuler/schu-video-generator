import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { planet } from 'vidgen/space-bodies';
import { spaceSky } from 'vidgen/space-sky';
import { texture } from './airfield.mjs';
import { lunarLander } from './lunar-site.mjs';
import { LUNAR_SITES, climbProfile } from './odyssey-lunar.mjs';

const { smoothstep, radToDeg } = THREE.MathUtils;

function sitePin(site, index) {
  const pin = new THREE.Group();
  const color = new THREE.MeshBasicMaterial({ color: 0x7affdb });
  const point = new THREE.Mesh(new THREE.SphereGeometry(0.038, 16, 8), color);
  const pulse = new THREE.Mesh(new THREE.TorusGeometry(0.09, 0.012, 8, 36), color);
  pin.add(point, pulse);
  const map = texture(384, 88, ctx => {
    ctx.fillStyle = '#091324ed';
    ctx.fillRect(0, 0, 384, 88);
    ctx.strokeStyle = ctx.fillStyle = '#ffffff';
    ctx.lineWidth = 5;
    ctx.strokeRect(2, 2, 380, 84);
    ctx.font = 'bold 47px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText((index ? 'D' : 'A') + '  ' + site.name, 192, 60);
  });
  const label = new THREE.Sprite(new THREE.SpriteMaterial({ map, depthTest: false, depthWrite: false }));
  label.renderOrder = 8;
  pin.add(label);
  const sign = index ? 1 : -1;
  pin.position.set(sign * 0.41, -sign * 0.16, 0.91);
  return { pin, update(selected, time, size) {
    color.color.setHex(selected ? 0x77ffe0 : 0xe7eeff);
    pulse.scale.setScalar(selected ? 1.18 + 0.24 * Math.sin(time * 4) : 0.82);
    label.material.color.copy(color.color);
    label.material.opacity = selected ? 1 : 0.78;
    label.scale.set(size, size * 88 / 384, 1);
    label.position.y = -sign * (0.18 + size * 0.12);
  } };
}

/** A local orbit plot with landing pins, then an exterior ascent shot. */
export function createLunarOrbitView(renderer, earth) {
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 4000);
  const sky = spaceSky(renderer, { seed: 128, look: 'rich', size: 128, limit: 7.5,
    center: [-0.31, 0.12, -1], pole: [-0.46, 1, 0], milkyWay: 0.74 });
  const globe = new THREE.Group();
  const sun = new THREE.DirectionalLight(0xffe7c9, 4.7);
  sun.position.set(-0.88, 0.56, 0.49);
  const rim = new THREE.DirectionalLight(0x9addee, 3.5);
  rim.position.set(1, 0.1, -0.5);
  const moon = planet(renderer, 'moon', { quality: 'fast', size: 512 });
  moon.update(0, { sun: sun.position });
  const orbit = new THREE.Mesh(new THREE.TorusGeometry(1.16, 0.0045, 6, 160),
    new THREE.MeshBasicMaterial({ color: 0xffc466 }));
  orbit.rotation.set(1.13, 0, 0.4, 'ZXY');
  const sites = LUNAR_SITES.map(sitePin);
  const markers = new THREE.Group();
  markers.add(orbit, ...sites.map(site => site.pin));
  globe.add(moon.object, markers);
  const ship = lunarLander();
  scene.add(sky.object, globe, ship.object, sun, rim, new THREE.HemisphereLight(0xc9dfff, 0x517dc0, 1.3));
  return (flight, view, width, height) => {
    renderer.shadowMap.enabled = false;
    if (earth.object.parent !== scene) scene.add(earth.object);
    earth.object.visible = true;
    earth.setSun(sun.position);
    earth.spinner.rotation.y = -0.54 + flight.missionTime * Math.PI * 2 / 86164;
    const plotting = flight.stage === 'moonSite';
    const { power } = climbProfile(flight.climbTime);
    const span = Math.max(1, Math.min(width, view.up + view.down));
    const focal = Math.max(width, height) * 1.35;
    const center = view.centerY + (view.down - view.up) / 2;
    camera.fov = radToDeg(2 * Math.atan(0.5 * height / focal));
    camera.setViewOffset(width, height, 0, height / 2 - center, width, height);
    const scale = span / focal;
    markers.visible = plotting;
    sky.object.rotation.y = -0.2 * power;
    globe.rotation.y = plotting ? 0.055 * Math.sin(flight.elapsed * 0.37) : -flight.climbTime * 0.2;
    moon.spinner.rotation.y = 1.41;
    const radius = plotting ? 0.41 : 1.55 - power * 0.6;
    globe.scale.setScalar(500 * scale * radius);
    globe.position.set(0, plotting ? 0 : -500 * scale * (radius + 0.08 + 0.21 * power), -500);
    earth.object.scale.setScalar(1900 * scale * (plotting ? 0.061 : 0.102));
    earth.object.position.set(1900 * scale * 0.34, 1900 * scale * 0.326, -1900);
    sites.forEach((site, i) => site.update(flight.lunarSite === i, flight.elapsed,
      THREE.MathUtils.clamp(250 / span, 0.55, 1.45)));
    const pitch = plotting ? 0.68 : 1.48 * smoothstep(power, 0, 0.81);
    ship.object.rotation.set(-1.22, 0.21, -pitch, 'ZXY');
    ship.object.scale.setScalar(100 * scale * (plotting ? 0.115 : 0.33) / ship.size.length);
    ship.object.position.set(100 * scale * (plotting ? -0.34 : -0.09 + 0.15 * power),
      100 * scale * (plotting ? -0.318 + 0.025 * Math.sin(flight.elapsed) : 0.04), -100);
    ship.update(flight.elapsed, { throttle: plotting ? 0 : flight.throttle });
    rigEnvironment(renderer, scene);
    renderer.render(scene, camera);
  };
}
