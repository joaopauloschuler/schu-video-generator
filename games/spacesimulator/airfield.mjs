import * as THREE from 'three';
import { effects } from 'vidgen/space-effects';
import { plane } from 'vidgen/space-plane';
import { rng } from 'vidgen/music-time';
import { RUNWAY } from './departure.mjs';
import { chaseFrame } from './sights.mjs';

const { smoothstep, degToRad } = THREE.MathUtils;

export function texture(width, height, paint) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  paint(canvas.getContext('2d'));
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  map.anisotropy = 4;
  return map;
}

export function runway({ terrain = true } = {}) {
  const ground = new THREE.Group();
  const random = rng(963);
  const surface = texture(512, 512, ctx => {
    ctx.fillStyle = '#505464';
    ctx.fillRect(0, 0, 512, 512);
    for (let i = 0; i < 22000; i++) {
      ctx.fillStyle = random() < 0.5 ? '#1a1d2c40' : '#dcdeef2a';
      ctx.fillRect(random() * 512, random() * 512, 1, 3);
    }
    ctx.fillStyle = '#171c2b66';
    for (let i = 0; i < 8; i++) ctx.fillRect(i * 64, 0, 1, 512);
    for (let i = 0; i < 4; i++) ctx.fillRect(0, i * 128, 512, 1);
    ctx.fillStyle = '#221b2f48';
    for (let i = 0; i < 36; i++) ctx.fillRect(256 + (random() - 0.5) * 90, random() * 512, 3, 280);
  });
  surface.wrapT = THREE.RepeatWrapping;
  surface.repeat.y = RUNWAY / 48;
  const strip = new THREE.Mesh(new THREE.PlaneGeometry(48, RUNWAY + 80),
    new THREE.MeshStandardMaterial({ map: surface, roughness: 0.85 }));
  strip.rotation.x = -Math.PI / 2;
  strip.position.z = 40 - RUNWAY / 2;
  ground.add(strip);

  const number = texture(256, 200, ctx => {
    ctx.fillStyle = '#faf9e9';
    ctx.font = 'bold 205px monospace';
    ctx.textAlign = 'center';
    ctx.fillText('36', 128, 175);
  });
  const sign = new THREE.Mesh(new THREE.PlaneGeometry(14, 18),
    new THREE.MeshBasicMaterial({ map: number, alphaTest: 0.5 }));
  sign.rotation.x = -Math.PI / 2;
  sign.position.set(0, 0.045, -54);
  ground.add(sign);

  // Batch markings, lights and buildings. Coordinates run north along -Z.
  const solid = [], lamps = [];
  function box(color, x, y, z, w, h, d, lit = false) {
    (lit ? lamps : solid).push({ color, matrix: new THREE.Matrix4().makeScale(w, h, d).setPosition(x, y, z) });
  }
  if (terrain) box(0x596c51, 0, -0.65, -2000, 7000, 1, 9000);
  for (let d = 80; d < RUNWAY; d += 35) box(0xfafbe8, 0, 0.03, -d, 0.65, 0.04, 19);
  for (const side of [-1, 1]) {
    box(0x333949, side * 29, -0.1, -960, 10, 0.16, 2080);
    box(0xf8f8e9, side * 22, 0.02, -960, 0.48, 0.05, 2080);
    box(0xffbf55, side * 24, 0.02, -960, 0.26, 0.05, 2080);
    for (let i = 0; i < 6; i++) box(0xf9f8ea, side * (4 + 3 * i), 0.02, 0, 1.65, 0.04, 25);
    for (let d = -15; d < RUNWAY; d += 15) {
      box(0x283349, side * 23, 0.14, -d, 0.5, 0.28, 0.5);
      box(d > RUNWAY - 250 ? 0xff5140 : 0x89ffff, side * 23, 0.38, -d, 0.38, 0.28, 0.38, true);
    }
    for (let d = 95; d < 1700; d += 200) {
      box(0xfffce4, side * 11, 0.03, -d, 3, 0.05, 24);
      box(0x646677, side * 88, -0.12, -d, 90, 0.15, 110);
      box(0xa6b6c4, side * 110, 7, -d, 38, 14, 54);
      box(0x405065, side * 110, 14, -d, 40, 2, 56);
      box(0x344256, side * 90, 5, -d, 2, 10, 42);
      box(0xfaba67, side * 90, 10, -d, 2, 0.7, 42, true);
      for (let k = -2; k <= 2; k++) box(0xc3cfda, side * 110 + k * 7, 8, 28 - d, 4, 2, 1, true);
    }
  }
  box(0xa0b0ba, 61, 13, -138, 8, 26, 8);
  box(0x314054, 61, 26, -138, 16, 2, 14);
  box(0x336781, 61, 29, -138, 13, 5, 12);
  box(0xf9f3dd, 61, 32, -138, 17, 1, 15);
  for (let i = -3; i <= 3; i++) box(0xdce9ee, 61 + i * 2, 29, -132, 0.2, 5, 0.2);
  box(0xff6f42, 61, 36, -138, 0.6, 8, 0.6);
  box(0xff512d, 61, 40, -138, 1, 1, 1, true);
  const cube = new THREE.BoxGeometry();
  for (const batch of [solid, lamps]) {
    const material = batch === lamps ? new THREE.MeshBasicMaterial() : new THREE.MeshStandardMaterial();
    const parts = new THREE.InstancedMesh(cube, material, batch.length);
    batch.forEach(({ color, matrix }, i) => {
      parts.setMatrixAt(i, matrix);
      parts.setColorAt(i, new THREE.Color(color));
    });
    ground.add(parts);
  }

  if (!terrain) return ground;
  // Seeded mountain folds leave the runway and its extension clear.
  const hills = new THREE.PlaneGeometry(5800, 7500, 120, 140);
  hills.rotateX(-Math.PI / 2);
  hills.translate(0, 0, -2400);
  const vertices = hills.attributes.position;
  const colors = [];
  for (let i = 0; i < vertices.count; i++) {
    const x = vertices.getX(i), z = vertices.getZ(i);
    const ridge = smoothstep(Math.abs(x), 240, 1500);
    const height = ridge * (280 + 100 * Math.sin(x / 180 + z / 280) + 60 * Math.cos(z / 85) + random() * 65);
    vertices.setY(i, height - 2);
    const color = height > 400 ? 0xffecdf : height > 130 ? 0x596078 : 0x475c59;
    colors.push(...new THREE.Color(color).toArray());
  }
  hills.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  hills.computeVertexNormals();
  ground.add(new THREE.Mesh(hills, new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true })));
  return ground;
}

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
