import * as THREE from 'three';
import { texture } from 'vidgen/space-fittings';
import { effects } from 'vidgen/space-effects';
import { plane } from 'vidgen/space-plane';
import { rng } from 'vidgen/music-time';
import { runway } from '../../src/vidgen/data/web/modules/planet-airfield.js';
import { chaseFrame } from './sights.mjs';

const { smoothstep, degToRad } = THREE.MathUtils;

export { texture, runway };

export function atmosphere() {
  // A low sun and blue zenith, fading into the orbital scene as the air thins.
  const sky = new THREE.Mesh(new THREE.SphereGeometry(2350, 48, 24), new THREE.ShaderMaterial({
    side: THREE.BackSide, transparent: true, depthWrite: false,
    uniforms: { air: { value: 1 } },
    vertexShader: `
      varying vec3 direction;
      void main() {
        direction = position;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
      }`,
    fragmentShader: `
      varying vec3 direction;
      uniform float air;
      void main() {
        vec3 ray = normalize(direction);
        float y = max(ray.y, 0.);
        float d = distance(ray, normalize(vec3(-.32, .095, -1.)));
        vec3 horizon = mix(vec3(.47,.67,.91), vec3(1.,.52,.23), exp(-d * 2.8));
        vec3 color = mix(horizon, vec3(.022,.18,.51), smoothstep(0., .45, y));
        color = mix(color, vec3(.07,.22,.38), smoothstep(.0, .28, -ray.y));
        color += vec3(1.,.65,.32) * (.033 / (.012 + d * d * 6.) + 3. * (1. - smoothstep(.021,.023,d)));
        gl_FragColor = vec4(color, air);
        #include <colorspace_fragment>
      }`,
  }));
  sky.renderOrder = -1;
  return sky;
}

export function cloudDeck(environment) {
  const random = rng(245);
  const map = texture(256, 100, ctx => {
    for (let i = 0; i < 100; i++) {
      const x = 36 + random() * 184;
      const r = 8 + random() * 22;
      const y = 55 + random() * 16 - 32 * Math.sin(x * Math.PI / 256) * random();
      const puff = ctx.createRadialGradient(x, y, 0, x, y, r);
      puff.addColorStop(0, '#fff3e5b0');
      puff.addColorStop(0.6, '#fae8de86');
      puff.addColorStop(1, '#e0dae300');
      ctx.fillStyle = puff;
      ctx.fillRect(x - r, y - r, 2 * r, 2 * r);
    }
  });
  const material = new THREE.SpriteMaterial({ map, depthWrite: false, fog: false });
  const clouds = new THREE.Group();
  for (let i = 0; i < 46; i++) {
    const cloud = new THREE.Sprite(material);
    const width = 300 + random() * 730;
    cloud.scale.set(width, width * 0.25, 1);
    cloud.userData.start = new THREE.Vector3(random() * 3600, 210 + random() * 380, random() * 2500);
    clouds.add(cloud);
  }
  environment.add(clouds);
  return flight => {
    clouds.visible = flight.altitude < 18000;
    if (!clouds.visible) return;
    material.opacity = 0.88 * (1 - smoothstep(flight.altitude, 6500, 18000));
    for (const cloud of clouds.children) {
      const start = cloud.userData.start;
      const x = THREE.MathUtils.euclideanModulo(start.x - flight.crossTrack * 0.15, 3600) - 1800;
      const z = THREE.MathUtils.euclideanModulo(start.z + flight.distance * 0.15, 2500) - 2200;
      cloud.position.set(x, start.y - flight.altitude * 0.12, z);
    }
  };
}

/** Chase view in the plane's local frame. The scenery moves under the wheels. */
export function createDepartureView(scene, renderer) {
  const environment = new THREE.Group();
  const sky = atmosphere();
  const clouds = cloudDeck(environment);
  const field = runway();
  const ship = plane('glider', { seed: 8, scheme: 'tiles', accent: 0xf4742c, registration: 'SKY 03', gear: 1 });
  const mount = new THREE.Group();
  ship.object.rotation.y = Math.PI;
  mount.add(ship.object);
  const shade = texture(128, 128, ctx => {
    const gradient = ctx.createRadialGradient(64, 64, 10, 64, 64, 64);
    gradient.addColorStop(0, '#030516bf');
    gradient.addColorStop(1, '#03051600');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, 128, 128);
  });
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(24, 34),
    new THREE.MeshBasicMaterial({ map: shade, transparent: true, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2;
  environment.add(field, shadow, sky, mount);
  scene.add(environment);
  const fog = new THREE.Fog(0xc3c7d6, 220, 2120);
  const { nose, tail, wingTips, finTips, nozzles } = ship.anchors;
  const outline = [nose, tail, ...wingTips, ...finTips, ...nozzles];
  const point = new THREE.Vector3();
  const toCamera = new THREE.Matrix4();

  let plasma;
  function follow(flight, camera, view, height) {
    const { altitude, pitch, bank, throttle, distance, crossTrack, elapsed } = flight;
    const air = 1 - smoothstep(altitude, 3500, 52000);
    scene.fog = altitude < 2800 ? fog : null;
    sky.material.uniforms.air.value = air;
    sky.visible = air > 0;
    field.visible = altitude < 2800;
    field.position.set(-crossTrack, ship.anchors.ground - altitude, distance);
    shadow.position.set(0, field.position.y + 0.09, 0);
    shadow.material.opacity = 1 - smoothstep(altitude, 0, 20);
    clouds(flight);
    mount.rotation.set(degToRad(pitch), flight.stage === 'burn' ? Math.PI : 0, -degToRad(bank), 'XYZ');
    ship.update(elapsed, {
      gear: 1 - (flight.stage === 'glide' ? smoothstep(altitude, 80, 200) : smoothstep(altitude, 2, 90)), throttle,
      controls: {
        brake: flight.airbrake ? 35 : 0, elevon: -pitch * 0.45,
        roll: bank * 0.35, flap: 16 * (1 - smoothstep(altitude, 0, 200)),
      },
    });
    const length = ship.spec.body.length;
    const elevation = degToRad(11 - 0.35 * pitch);
    const behind = 1.63 * length;
    // Swing clear of the plasma wake, then settle back on axis before final approach.
    const azimuth = -smoothstep(flight.heat ?? 0, 0, 0.75) * 0.85;
    const horizontal = behind * Math.cos(elevation);
    camera.position.set(horizontal * Math.sin(azimuth), behind * Math.sin(elevation), horizontal * Math.cos(azimuth));
    camera.lookAt(0, 0, 0);

    ship.object.updateWorldMatrix(true, false);
    if (flight.heat > 0 && !plasma) {
      // The windward shock layer uses a half-float render target. Keep the
      // heated tiles and wake even on hardware that cannot draw into one.
      const shock = renderer.extensions.has('EXT_color_buffer_float') ||
        renderer.extensions.has('EXT_color_buffer_half_float');
      plasma = effects(ship, { quality: 'standard', reentry: {
        shock, skin: true, wake: true, sparks: true, head: false, trail: false, length: 3, level: 2,
      } });
      // Vidgen stretches the wake cylinder along negative local Z. Restore
      // its winding so the chase camera sees the inside of the volume.
      plasma.parts.wake.geometry.index.array.reverse();
      environment.add(plasma.object);
    }
    if (plasma && (flight.heat || plasma.state.heat)) {
      plasma.update(elapsed, {
        heating: flight.heat ?? 0, height: altitude, velocity: [0, -(flight.sink ?? 0), -Math.max(1, flight.speed)],
      });
    }
    // Measure the airframe at unit zoom, independent of the previous frame's lens.
    camera.updateMatrixWorld();
    toCamera.multiplyMatrices(camera.matrixWorldInverse, ship.object.matrixWorld);
    const focal = height / (2 * Math.tan(degToRad(camera.fov) / 2));
    let above = 0, below = 0;
    for (const { p } of outline) {
      point.fromArray(p).applyMatrix4(toCamera);
      const y = focal * point.y / point.z;
      above = Math.max(above, -y);
      below = Math.max(below, y);
    }
    // Leave room around the anchor points for the fuselage and engine bells.
    return chaseFrame(view, above + focal * 0.045, below + focal * 0.085);
  }
  return { environment, follow };
}
